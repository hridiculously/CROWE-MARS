"""`SanctionsList` Protocol — every sanctions adapter implements this.

v1 ships `OFACSDN` only. UN, EU, UK HMT, Interpol, India MHA adapters can be added
later without touching callers; see docs/adding-a-sanctions-list.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol, runtime_checkable

from sqlmodel import Session

from mars.variants import VariantSet


@dataclass(slots=True)
class RefreshResult:
    """What `SanctionsList.refresh` returns to the caller / CLI."""

    snapshot_id: int
    record_count: int
    added_count: int
    removed_count: int
    changed_count: int
    fetched_at: datetime
    source_url: str
    content_sha256: str | None


@dataclass(slots=True)
class SanctionsHit:
    """One ranked candidate produced by `SanctionsList.screen`."""

    entry_id: int
    list_name: str
    list_uid: str
    canonical_name: str
    program_codes: list[str]
    confidence: float
    bucket: str  # "high" | "medium" | "low"
    why_matched: str
    signals: dict[str, float]
    matched_alias: str | None = None
    raw_entry: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class SanctionsList(Protocol):
    """A pluggable sanctions data source.

    Implementations:
      - persist refreshed entries in the `sanctions_entry` (+ `sanctions_phonetic_key`) tables.
      - return ranked hits — the caller decides what to do with them.
    """

    name: str
    issuer: str
    last_refreshed: datetime | None

    def refresh(self, session: Session, *, from_fixture: bool = False) -> RefreshResult: ...

    def screen(
        self,
        session: Session,
        *,
        variants: VariantSet,
        dob: date | None,
        country: str | None,
    ) -> list[SanctionsHit]: ...
