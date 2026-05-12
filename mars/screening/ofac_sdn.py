"""OFAC SDN implementation of `SanctionsList`.

`refresh` downloads (or reads from a fixture in CI/tests) the SDN XML, parses it,
computes a delta vs the most recent snapshot, and upserts into the sanctions tables.

`screen` blocks on Double-Metaphone keys (cheap SQL join) then scores each candidate
with the matching layer.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from datetime import date as date_type
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import desc as sa_desc
from sqlmodel import Session, select

from mars.config import get_settings
from mars.logging import get_logger
from mars.matching.scorer import score_sanctions_hit
from mars.matching.similarity import double_metaphone_keys
from mars.screening.interface import RefreshResult, SanctionsHit, SanctionsList
from mars.screening.models import SanctionsEntry, SanctionsPhoneticKey, SanctionsSnapshot
from mars.screening.parser_sdn_advanced import ParsedEntry, parse
from mars.variants import VariantSet

log = get_logger(__name__)


def _utcnow() -> datetime:
    return datetime.now(UTC)


class OFACSDN(SanctionsList):
    name = "OFAC SDN"
    issuer = "OFAC"
    last_refreshed: datetime | None = None

    def refresh(self, session: Session, *, from_fixture: bool = False) -> RefreshResult:
        settings = get_settings()
        url = settings.sanctions.ofac_sdn_url

        if from_fixture:
            fixture_path_str = os.getenv("MARS_OFAC_FIXTURE")
            if not fixture_path_str:
                raise RuntimeError(
                    "--from-fixture set but MARS_OFAC_FIXTURE env var is empty. "
                    "Point it at a path to an OFAC SDN XML file."
                )
            fixture_path = Path(fixture_path_str)
            if not fixture_path.is_file():
                raise FileNotFoundError(f"OFAC fixture not found: {fixture_path}")
            xml_bytes = fixture_path.read_bytes()
            source_url = f"fixture://{fixture_path}"
        else:
            if "CHANGE_ME" in url:
                raise RuntimeError(
                    "sanctions.ofac_sdn_url is a placeholder. Set the live OFAC SDN URL in "
                    "config.yaml (Phase 1.0 task) or use --from-fixture."
                )
            xml_bytes = _download(url, timeout=settings.sanctions.http_timeout_seconds)
            source_url = url

        content_hash = hashlib.sha256(xml_bytes).hexdigest()
        parsed = parse(xml_bytes)
        log.info(
            "sdn.parsed",
            entries=len(parsed.entries),
            publish_date=parsed.publish_date,
            content_sha=content_hash[:12],
        )

        prev_snapshot = session.exec(
            select(SanctionsSnapshot)
            .where(SanctionsSnapshot.list_name == self.name)
            .order_by(sa_desc(SanctionsSnapshot.id))  # type: ignore[arg-type]
        ).first()
        prev_uids: dict[str, str] = {}
        if prev_snapshot is not None:
            prev_uids = {
                e.list_uid: (e.canonical_name or "")
                for e in session.exec(
                    select(SanctionsEntry).where(
                        SanctionsEntry.snapshot_id == prev_snapshot.id,
                        SanctionsEntry.list_name == self.name,
                    )
                ).all()
            }

        snapshot = SanctionsSnapshot(
            list_name=self.name,
            fetched_at=_utcnow(),
            source_url=source_url,
            content_sha256=content_hash,
            record_count=len(parsed.entries),
        )
        session.add(snapshot)
        session.flush()
        assert snapshot.id is not None

        added = removed = changed = 0
        new_uids: set[str] = set()
        for pe in parsed.entries:
            entry = SanctionsEntry(
                list_name=self.name,
                list_uid=pe.list_uid,
                canonical_name=pe.canonical_name,
                entry_type=pe.entry_type,
                program_codes=json.dumps(pe.program_codes),
                nationalities=json.dumps(pe.nationalities),
                dobs_json=json.dumps([_dob_to_dict(d) for d in pe.dobs]),
                aliases_json=json.dumps(
                    [
                        {
                            "name": a.name,
                            "type": a.alias_type,
                            "primary": a.primary,
                            "low_quality": a.low_quality,
                        }
                        for a in pe.aliases
                    ]
                ),
                ids_json=json.dumps(pe.ids),
                addresses_json=json.dumps(pe.addresses),
                raw_xml=pe.raw_xml,
                snapshot_id=snapshot.id,
            )
            session.add(entry)
            session.flush()
            assert entry.id is not None
            _index_phonetic_keys(session, entry, pe)
            new_uids.add(pe.list_uid)
            prev_name = prev_uids.get(pe.list_uid)
            if prev_name is None:
                added += 1
            elif prev_name != pe.canonical_name:
                changed += 1
        removed = len(set(prev_uids) - new_uids)

        snapshot.added_count = added
        snapshot.removed_count = removed
        snapshot.changed_count = changed
        session.add(snapshot)

        self.last_refreshed = snapshot.fetched_at
        log.info(
            "sdn.refresh_complete",
            snapshot_id=snapshot.id,
            added=added,
            removed=removed,
            changed=changed,
        )
        return RefreshResult(
            snapshot_id=snapshot.id,
            record_count=len(parsed.entries),
            added_count=added,
            removed_count=removed,
            changed_count=changed,
            fetched_at=snapshot.fetched_at,
            source_url=source_url,
            content_sha256=content_hash,
        )

    def screen(
        self,
        session: Session,
        *,
        variants: VariantSet,
        dob: date_type | None,
        country: str | None,
    ) -> list[SanctionsHit]:
        snapshot = session.exec(
            select(SanctionsSnapshot)
            .where(SanctionsSnapshot.list_name == self.name)
            .order_by(sa_desc(SanctionsSnapshot.id))  # type: ignore[arg-type]
        ).first()
        if snapshot is None:
            log.info("sdn.screen.no_snapshot")
            return []

        dm_keys = variants.all_dm_keys()
        if not dm_keys:
            return []

        candidate_ids: set[int] = set()
        candidate_rows = session.exec(
            select(SanctionsPhoneticKey).where(SanctionsPhoneticKey.dm_key.in_(dm_keys))  # type: ignore[attr-defined]
        ).all()
        for row in candidate_rows:
            candidate_ids.add(row.entry_id)

        if not candidate_ids:
            return []

        entries = session.exec(
            select(SanctionsEntry).where(
                SanctionsEntry.id.in_(candidate_ids),  # type: ignore[attr-defined]
                SanctionsEntry.snapshot_id == snapshot.id,
                SanctionsEntry.list_name == self.name,
            )
        ).all()

        hits: list[SanctionsHit] = []
        for entry in entries:
            assert entry.id is not None
            score = score_sanctions_hit(
                variants=variants,
                entry=_entry_to_dict(entry),
                subject_dob=dob,
                subject_country=country,
            )
            if score.bucket == "drop":
                continue
            hits.append(
                SanctionsHit(
                    entry_id=entry.id,
                    list_name=entry.list_name,
                    list_uid=entry.list_uid,
                    canonical_name=entry.canonical_name,
                    program_codes=json.loads(entry.program_codes or "[]"),
                    confidence=score.total,
                    bucket=score.bucket,
                    why_matched=score.why_matched,
                    signals=score.signals,
                    matched_alias=score.matched_alias,
                    raw_entry=_entry_to_dict(entry),
                )
            )
        hits.sort(key=lambda h: h.confidence, reverse=True)
        return hits


def _download(url: str, *, timeout: int) -> bytes:
    """Fetch the SDN XML over HTTPS.

    Endpoint last verified: 2026-05-12. The current canonical host is
    ``sanctionslistservice.ofac.treas.gov``; the historical ``www.treasury.gov``
    location 302-redirects here, so ``follow_redirects=True`` covers both.
    Schema: Treasury "Advanced" XML, ``Version="3"``, namespace
    ``…/exports/ADVANCED_XML``. Re-verify on any download error or unexpected
    parse failure — Treasury has moved this URL before.
    """
    settings = get_settings()
    headers = {"User-Agent": settings.news.http.user_agent}
    with httpx.Client(headers=headers, timeout=timeout, follow_redirects=True) as client:
        r = client.get(url)
        r.raise_for_status()
        return r.content


def _index_phonetic_keys(session: Session, entry: SanctionsEntry, pe: ParsedEntry) -> None:
    """Pre-compute DM keys for the canonical name and every alias for blocking."""
    forms = [pe.canonical_name, *(a.name for a in pe.aliases)]
    seen: set[tuple[str, str]] = set()
    for form in forms:
        if not form:
            continue
        primary, alternate = double_metaphone_keys(form)
        for key in (primary, alternate):
            if not key:
                continue
            sig = (key, form.lower())
            if sig in seen:
                continue
            seen.add(sig)
            session.add(
                SanctionsPhoneticKey(
                    entry_id=entry.id,  # type: ignore[arg-type]
                    dm_key=key,
                    name_form=form,
                )
            )


def _dob_to_dict(d: Any) -> dict[str, Any]:
    return {
        "year": d.year,
        "month": d.month,
        "day": d.day,
        "approx_from": d.approx_from,
        "approx_to": d.approx_to,
        "raw": d.raw,
    }


def _entry_to_dict(entry: SanctionsEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "list_name": entry.list_name,
        "list_uid": entry.list_uid,
        "canonical_name": entry.canonical_name,
        "entry_type": entry.entry_type,
        "program_codes": json.loads(entry.program_codes or "[]"),
        "nationalities": json.loads(entry.nationalities or "[]"),
        "dobs": json.loads(entry.dobs_json or "[]"),
        "aliases": json.loads(entry.aliases_json or "[]"),
        "ids": json.loads(entry.ids_json or "[]"),
        "addresses": json.loads(entry.addresses_json or "[]"),
    }
