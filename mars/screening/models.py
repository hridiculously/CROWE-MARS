"""Sanctions list cache tables (write-many on refresh, read-heavy on screen)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SanctionsSnapshot(SQLModel, table=True):
    __tablename__ = "sanctions_snapshot"

    id: int | None = Field(default=None, primary_key=True)
    list_name: str = Field(index=True, max_length=64)
    fetched_at: datetime = Field(default_factory=_utcnow)
    source_url: str = Field(max_length=512)
    source_published_at: datetime | None = Field(default=None)
    record_count: int = Field(default=0)
    added_count: int = Field(default=0)
    removed_count: int = Field(default=0)
    changed_count: int = Field(default=0)
    content_sha256: str | None = Field(default=None, max_length=64)


class SanctionsEntry(SQLModel, table=True):
    """One row per (list, OFAC UID, snapshot) — keeps historical snapshots for audit reproducibility."""

    __tablename__ = "sanctions_entry"
    __table_args__ = (
        UniqueConstraint("list_name", "list_uid", "snapshot_id", name="uq_sanc_uid_snapshot"),
    )

    id: int | None = Field(default=None, primary_key=True)
    list_name: str = Field(index=True, max_length=64)
    list_uid: str = Field(index=True, max_length=64)
    canonical_name: str = Field(index=True, max_length=512)
    entry_type: str = Field(max_length=32)  # individual | entity | vessel | aircraft
    program_codes: str | None = Field(default=None)  # JSON array
    nationalities: str | None = Field(default=None)  # JSON array
    dobs_json: str | None = Field(default=None)  # JSON array
    aliases_json: str | None = Field(default=None)  # JSON array
    ids_json: str | None = Field(default=None)  # JSON array
    addresses_json: str | None = Field(default=None)  # JSON array
    raw_xml: str | None = Field(default=None)  # original element for audit
    snapshot_id: int = Field(foreign_key="sanctions_snapshot.id", index=True)


class SanctionsPhoneticKey(SQLModel, table=True):
    """Double-Metaphone keys precomputed per alias for blocking."""

    __tablename__ = "sanctions_phonetic_key"

    id: int | None = Field(default=None, primary_key=True)
    entry_id: int = Field(foreign_key="sanctions_entry.id", index=True)
    dm_key: str = Field(index=True, max_length=32)
    name_form: str = Field(max_length=512)
