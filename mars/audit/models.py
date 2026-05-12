"""Audit log table.

Append-only. Each row's `content_hash = sha256(prev_hash || payload_canonical)`,
where `payload_canonical` is canonical JSON (sorted keys, separators=(",",":"),
ensure_ascii=False, UTF-8 encoded). The first row has `prev_hash = NULL` and is
chained from the literal empty-string prev.

Tampering with any payload breaks the chain at and after that row; `mars audit verify`
reports the first divergence.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AuditEntry(SQLModel, table=True):
    __tablename__ = "audit_entry"

    id: int | None = Field(default=None, primary_key=True)
    actor_user_id: int | None = Field(default=None, foreign_key="user.id", index=True)
    action: str = Field(index=True, max_length=64)
    case_id: int | None = Field(default=None, foreign_key="case_session.id", index=True)
    result_id: int | None = Field(default=None, foreign_key="result.id", index=True)
    payload_canonical: str = Field()  # canonical JSON
    prev_hash: str | None = Field(default=None, max_length=64)
    content_hash: str = Field(unique=True, max_length=64)
    created_at: datetime = Field(default_factory=_utcnow)
    code_version: str = Field(max_length=32)
    model_versions_json: str | None = Field(default=None)
