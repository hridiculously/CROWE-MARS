"""Screening orchestrator.

`screen_subject` runs every configured sanctions list against a subject, persists
the ranked results into the `result` table, and returns them. Phase 2 will add
the adverse-media pipeline next to the sanctions pipeline; both write to `result`.
"""

from __future__ import annotations

import json

from sqlmodel import Session

from mars.cases.models import Result, Subject
from mars.logging import get_logger
from mars.screening.interface import SanctionsHit, SanctionsList
from mars.screening.ofac_sdn import OFACSDN
from mars.variants import generate_variants

log = get_logger(__name__)


def _enabled_lists() -> list[SanctionsList]:
    """v1: OFAC SDN only. Future: discover via config/plugins."""
    return [OFACSDN()]


def screen_subject(
    session: Session,
    *,
    subject: Subject,
    case_id: int,
) -> list[Result]:
    variants = generate_variants(subject.name)

    all_hits: list[SanctionsHit] = []
    for sl in _enabled_lists():
        all_hits.extend(
            sl.screen(
                session,
                variants=variants,
                dob=subject.dob,
                country=subject.country,
            )
        )

    all_hits.sort(key=lambda h: h.confidence, reverse=True)

    out: list[Result] = []
    for rank, hit in enumerate(all_hits, start=1):
        row = Result(
            case_id=case_id,
            rank=rank,
            bucket=hit.bucket,
            confidence=hit.confidence,
            why_matched=hit.why_matched,
            signals_json=json.dumps(hit.signals),
            sanctions_entry_id=hit.entry_id,
            article_archive_id=None,
            matched_snippet=hit.matched_alias,
            matched_snippet_offsets=None,
            english_gist=None,
            model_versions_json=json.dumps({"scorer": "v1"}),
        )
        session.add(row)
        out.append(row)
    session.flush()
    log.info("screen.complete", case_id=case_id, hits=len(out))
    return out
