"""Append-only audit log with a SHA-256 hash chain.

Hash construction:
    payload_canonical = canonical_json(payload)
                       = json.dumps(payload, sort_keys=True, separators=(",",":"),
                                    ensure_ascii=False)
    content_hash       = sha256(
                            (prev_hash or "") || "\\n" ||
                            action || "\\n" ||
                            payload_canonical
                         ).hexdigest()

The first entry has `prev_hash = NULL`. We hash with `""` (empty string) in that case
and document the convention here so verification stays deterministic.

`verify_chain` walks the log in id order and reports the first divergence. The
optional `from_id` lets ops re-verify only a tail after a known-good checkpoint.

`export_case` produces JSON / CSV / PDF bundles for one case. PDF requires
WeasyPrint to be installed (it is in core deps); the others are stdlib-only.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import desc as sa_desc
from sqlmodel import Session, select

from mars import __version__
from mars.audit.models import AuditEntry
from mars.cases.models import CaseSession, Result, Subject, Verdict
from mars.logging import get_logger

log = get_logger(__name__)

AuditAction = Literal[
    "screen",
    "verdict_confirm",
    "verdict_reject",
    "export",
    "login",
    "logout",
    "user_add",
    "sanctions_refresh",
]


class ChainBrokenError(Exception):
    """Raised when strict-mode append detects a chain inconsistency."""


@dataclass(slots=True)
class ChainReport:
    ok: bool
    entries_checked: int
    broken_at_id: int | None = None
    expected_prev_hash: str | None = None
    actual_prev_hash: str | None = None


def canonical_json(payload: Any) -> str:
    """Deterministic JSON for hashing: sorted keys, compact separators, UTF-8 safe."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compute_content_hash(*, prev_hash: str | None, action: str, payload_canonical: str) -> str:
    h = hashlib.sha256()
    h.update((prev_hash or "").encode("utf-8"))
    h.update(b"\n")
    h.update(action.encode("utf-8"))
    h.update(b"\n")
    h.update(payload_canonical.encode("utf-8"))
    return h.hexdigest()


def append_entry(
    session: Session,
    *,
    actor_user_id: int | None,
    action: AuditAction,
    payload: dict[str, Any],
    case_id: int | None = None,
    result_id: int | None = None,
    model_versions: dict[str, str] | None = None,
) -> AuditEntry:
    """Append one entry to the audit log, extending the hash chain."""
    last = session.exec(
        select(AuditEntry).order_by(sa_desc(AuditEntry.id))  # type: ignore[arg-type]
    ).first()
    prev_hash = last.content_hash if last is not None else None

    canonical = canonical_json(payload)
    content_hash = compute_content_hash(
        prev_hash=prev_hash, action=action, payload_canonical=canonical
    )

    entry = AuditEntry(
        actor_user_id=actor_user_id,
        action=action,
        case_id=case_id,
        result_id=result_id,
        payload_canonical=canonical,
        prev_hash=prev_hash,
        content_hash=content_hash,
        code_version=__version__,
        model_versions_json=json.dumps(model_versions) if model_versions else None,
    )
    session.add(entry)
    session.flush()
    log.info("audit.append", id=entry.id, action=action, hash=content_hash[:12])
    return entry


def verify_chain(session: Session, *, from_id: int | None = None) -> ChainReport:
    """Walk the chain in id order, recomputing each hash.

    Returns a `ChainReport`. The `from_id` parameter skips earlier rows but still
    requires the row at `from_id` to chain correctly to the row at `from_id - 1`
    (we read its prev_hash and use that as the starting state).
    """
    stmt = select(AuditEntry).order_by(AuditEntry.id)  # type: ignore[arg-type]
    if from_id is not None:
        stmt = stmt.where(AuditEntry.id >= from_id)  # type: ignore[arg-type]
    entries = list(session.exec(stmt).all())

    if from_id is not None and entries:
        # Need to know what prev_hash should be at the start of our walk.
        first_id = entries[0].id
        assert first_id is not None
        prev_row = session.exec(select(AuditEntry).where(AuditEntry.id == first_id - 1)).first()
        expected_prev = prev_row.content_hash if prev_row is not None else None
    else:
        expected_prev = None

    checked = 0
    for e in entries:
        if e.prev_hash != expected_prev:
            return ChainReport(
                ok=False,
                entries_checked=checked,
                broken_at_id=e.id,
                expected_prev_hash=expected_prev,
                actual_prev_hash=e.prev_hash,
            )
        recomputed = compute_content_hash(
            prev_hash=e.prev_hash,
            action=e.action,
            payload_canonical=e.payload_canonical,
        )
        if recomputed != e.content_hash:
            return ChainReport(
                ok=False,
                entries_checked=checked,
                broken_at_id=e.id,
                expected_prev_hash=e.content_hash,
                actual_prev_hash=recomputed,
            )
        expected_prev = e.content_hash
        checked += 1

    return ChainReport(ok=True, entries_checked=checked)


# -------------------- Export --------------------


def export_case(session: Session, case_id: int, *, fmt: Literal["json", "csv", "pdf"]) -> bytes:
    case = session.get(CaseSession, case_id)
    if case is None:
        raise ValueError(f"Case {case_id} not found")
    subject = session.get(Subject, case.subject_id) if case.subject_id else None
    results = list(
        session.exec(
            select(Result).where(Result.case_id == case_id).order_by(Result.rank)  # type: ignore[arg-type]
        ).all()
    )
    verdicts = list(session.exec(select(Verdict).where(Verdict.case_id == case_id)).all())
    audit_entries = list(
        session.exec(
            select(AuditEntry).where(AuditEntry.case_id == case_id).order_by(AuditEntry.id)  # type: ignore[arg-type]
        ).all()
    )

    bundle = _build_bundle(case, subject, results, verdicts, audit_entries)

    if fmt == "json":
        return canonical_json(bundle).encode("utf-8")
    if fmt == "csv":
        return _to_csv(bundle).encode("utf-8")
    if fmt == "pdf":
        return _to_pdf(bundle)
    raise ValueError(f"unknown export format: {fmt!r}")


def _build_bundle(
    case: CaseSession,
    subject: Subject | None,
    results: list[Result],
    verdicts: list[Verdict],
    audit_entries: list[AuditEntry],
) -> dict[str, Any]:
    return {
        "case": {
            "id": case.id,
            "opened_at": _iso(case.opened_at),
            "closed_at": _iso(case.closed_at) if case.closed_at else None,
        },
        "subject": (
            {
                "name": subject.name,
                "dob": subject.dob.isoformat() if subject.dob else None,
                "country": subject.country,
                "company_no": subject.company_no,
                "aliases": json.loads(subject.aliases_json) if subject.aliases_json else [],
            }
            if subject
            else None
        ),
        "results": [
            {
                "rank": r.rank,
                "bucket": r.bucket,
                "confidence": r.confidence,
                "why_matched": r.why_matched,
                "signals": json.loads(r.signals_json),
                "sanctions_entry_id": r.sanctions_entry_id,
                "article_archive_id": r.article_archive_id,
                "matched_snippet": r.matched_snippet,
                "english_gist": r.english_gist,
                "created_at": _iso(r.created_at),
            }
            for r in results
        ],
        "verdicts": [
            {
                "result_id": v.result_id,
                "decision": v.decision,
                "notes": v.notes,
                "analyst_user_id": v.analyst_user_id,
                "decided_at": _iso(v.decided_at),
            }
            for v in verdicts
        ],
        "audit_log": [
            {
                "id": e.id,
                "action": e.action,
                "actor_user_id": e.actor_user_id,
                "prev_hash": e.prev_hash,
                "content_hash": e.content_hash,
                "created_at": _iso(e.created_at),
                "payload_canonical": e.payload_canonical,
                "code_version": e.code_version,
            }
            for e in audit_entries
        ],
        "mars_version": __version__,
    }


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _to_csv(bundle: dict[str, Any]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["rank", "bucket", "confidence", "why_matched", "verdict", "notes"])
    decision_by_result: dict[int, tuple[str, str | None]] = {}
    for v in bundle["verdicts"]:
        decision_by_result[v["result_id"]] = (v["decision"], v["notes"])
    for r in bundle["results"]:
        rid = r.get("sanctions_entry_id") or r.get("article_archive_id")  # use result_id once we
        decision, notes = decision_by_result.get(rid or 0, ("", ""))  # surface it in the bundle
        w.writerow(
            [
                r["rank"],
                r["bucket"],
                f"{r['confidence']:.4f}",
                r["why_matched"],
                decision,
                notes or "",
            ]
        )
    return buf.getvalue()


def _to_pdf(bundle: dict[str, Any]) -> bytes:
    # Lazy import — WeasyPrint pulls in heavy native libs and we want CLI/CI to start
    # cleanly even without pango installed.
    from weasyprint import HTML  # type: ignore[import-not-found]

    html = _render_case_html(bundle)
    return bytes(HTML(string=html).write_pdf())  # type: ignore[arg-type]


def _render_case_html(bundle: dict[str, Any]) -> str:
    subject = bundle["subject"] or {}
    rows = []
    for r in bundle["results"]:
        rows.append(
            f"<tr><td>{r['rank']}</td><td>{r['bucket']}</td>"
            f"<td>{r['confidence']:.2f}</td><td>{_escape(r['why_matched'])}</td></tr>"
        )
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>MARS case {bundle["case"]["id"]}</title>
<style>
 body {{ font-family: sans-serif; padding: 24pt; }}
 h1 {{ font-size: 18pt; }} h2 {{ font-size: 14pt; margin-top: 1em; }}
 table {{ border-collapse: collapse; width: 100%; }}
 th, td {{ border: 1pt solid #ccc; padding: 4pt 6pt; }}
 .footer {{ margin-top: 2em; font-size: 8pt; color: #555; }}
</style></head><body>
<h1>MARS case {bundle["case"]["id"]}</h1>
<h2>Subject</h2>
<p><strong>{_escape(subject.get("name", ""))}</strong>
DOB {_escape(subject.get("dob") or "?")} •
Country {_escape(subject.get("country") or "?")}</p>
<h2>Results</h2>
<table><tr><th>#</th><th>Bucket</th><th>Conf</th><th>Why matched</th></tr>
{"".join(rows)}
</table>
<div class="footer">
Generated by MARS {bundle["mars_version"]}. Audit chain anchors: first hash
{_escape(bundle["audit_log"][0]["content_hash"][:12] if bundle["audit_log"] else "n/a")} …
last {_escape(bundle["audit_log"][-1]["content_hash"][:12] if bundle["audit_log"] else "n/a")}.
This document is a triage artefact, not a compliance decision.
</div>
</body></html>"""


def _escape(s: Any) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
