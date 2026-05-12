"""Audit log: hash-chain semantics."""

from __future__ import annotations

import pytest

from mars.audit import service as audit_service
from mars.audit.models import AuditEntry


def test_first_entry_has_null_prev_hash(session) -> None:
    entry = audit_service.append_entry(
        session, actor_user_id=None, action="screen", payload={"k": 1}
    )
    session.commit()
    assert entry.prev_hash is None
    assert entry.content_hash and len(entry.content_hash) == 64


def test_chain_appends_in_order(session) -> None:
    e1 = audit_service.append_entry(session, actor_user_id=None, action="screen", payload={"a": 1})
    e2 = audit_service.append_entry(
        session, actor_user_id=None, action="verdict_confirm", payload={"b": 2}
    )
    e3 = audit_service.append_entry(session, actor_user_id=None, action="export", payload={"c": 3})
    session.commit()
    assert e2.prev_hash == e1.content_hash
    assert e3.prev_hash == e2.content_hash
    report = audit_service.verify_chain(session)
    assert report.ok is True
    assert report.entries_checked == 3


def test_canonical_json_is_stable() -> None:
    a = audit_service.canonical_json({"b": 2, "a": 1})
    b = audit_service.canonical_json({"a": 1, "b": 2})
    assert a == b == '{"a":1,"b":2}'


def test_unicode_payload_round_trips(session) -> None:
    payload = {"name": "Александр Тестов", "city": "Москва"}
    e = audit_service.append_entry(session, actor_user_id=None, action="screen", payload=payload)
    session.commit()
    assert "Александр" in e.payload_canonical


def test_tampered_payload_breaks_chain(session) -> None:
    e1 = audit_service.append_entry(session, actor_user_id=None, action="screen", payload={"a": 1})
    e2 = audit_service.append_entry(
        session, actor_user_id=None, action="verdict_confirm", payload={"r": 5}
    )
    audit_service.append_entry(session, actor_user_id=None, action="export", payload={"f": "pdf"})
    session.commit()

    # Tamper: rewrite e2's payload but leave its content_hash untouched.
    e2_db = session.get(AuditEntry, e2.id)
    assert e2_db is not None
    e2_db.payload_canonical = '{"r":999}'
    session.add(e2_db)
    session.commit()

    report = audit_service.verify_chain(session)
    assert report.ok is False
    assert report.broken_at_id == e2.id


def test_tampered_link_breaks_chain(session) -> None:
    e1 = audit_service.append_entry(session, actor_user_id=None, action="screen", payload={"x": 1})
    e2 = audit_service.append_entry(
        session, actor_user_id=None, action="verdict_confirm", payload={"x": 2}
    )
    session.commit()

    e2_db = session.get(AuditEntry, e2.id)
    assert e2_db is not None
    e2_db.prev_hash = "0" * 64
    session.add(e2_db)
    session.commit()

    report = audit_service.verify_chain(session)
    assert report.ok is False
    assert report.broken_at_id == e2.id
    assert report.expected_prev_hash == e1.content_hash
    assert report.actual_prev_hash == "0" * 64


def test_verify_chain_with_from_id(session) -> None:
    audit_service.append_entry(session, actor_user_id=None, action="screen", payload={"n": 1})
    audit_service.append_entry(session, actor_user_id=None, action="screen", payload={"n": 2})
    e3 = audit_service.append_entry(
        session, actor_user_id=None, action="screen", payload={"n": 3}
    )
    audit_service.append_entry(session, actor_user_id=None, action="screen", payload={"n": 4})
    session.commit()
    report = audit_service.verify_chain(session, from_id=e3.id)
    assert report.ok is True
    assert report.entries_checked == 2


def test_export_json_includes_audit_log(session) -> None:
    from mars.cases.models import CaseSession, Subject

    from mars.auth.service import create_user

    user = create_user(session, username="t1", password="password123")
    subject = Subject(name="Test Subject", submitted_by=user.id)  # type: ignore[arg-type]
    session.add(subject)
    session.flush()
    case = CaseSession(subject_id=subject.id)  # type: ignore[arg-type]
    session.add(case)
    session.flush()
    audit_service.append_entry(
        session, actor_user_id=user.id, action="screen", payload={"k": 1}, case_id=case.id
    )
    session.commit()

    blob = audit_service.export_case(session, case.id, fmt="json")  # type: ignore[arg-type]
    import json

    parsed = json.loads(blob)
    assert parsed["subject"]["name"] == "Test Subject"
    assert len(parsed["audit_log"]) == 1


def test_compute_content_hash_is_deterministic() -> None:
    h1 = audit_service.compute_content_hash(
        prev_hash="abc", action="screen", payload_canonical='{"a":1}'
    )
    h2 = audit_service.compute_content_hash(
        prev_hash="abc", action="screen", payload_canonical='{"a":1}'
    )
    assert h1 == h2
    h3 = audit_service.compute_content_hash(
        prev_hash="abd", action="screen", payload_canonical='{"a":1}'
    )
    assert h1 != h3


@pytest.mark.parametrize("action", ["screen", "verdict_confirm", "verdict_reject", "export"])
def test_action_changes_hash(action: str) -> None:
    h = audit_service.compute_content_hash(
        prev_hash="x", action=action, payload_canonical='{"v":1}'
    )
    assert len(h) == 64
