"""Subject, CaseSession, ArticleArchive, Result, Verdict."""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Subject(SQLModel, table=True):
    __tablename__ = "subject"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, max_length=512)
    dob: date | None = Field(default=None)
    country: str | None = Field(default=None, max_length=8)
    company_no: str | None = Field(default=None, max_length=64)
    aliases_json: str | None = Field(default=None)
    submitted_by: int = Field(foreign_key="user.id", index=True)
    submitted_at: datetime = Field(default_factory=_utcnow)


class CaseSession(SQLModel, table=True):
    __tablename__ = "case_session"

    id: int | None = Field(default=None, primary_key=True)
    subject_id: int = Field(foreign_key="subject.id", index=True)
    opened_at: datetime = Field(default_factory=_utcnow)
    closed_at: datetime | None = Field(default=None)
    closed_by: int | None = Field(default=None, foreign_key="user.id")


class ArticleArchive(SQLModel, table=True):
    """Full-text archive — keeps audit reproducible offline even if the source 404s."""

    __tablename__ = "article_archive"

    id: int | None = Field(default=None, primary_key=True)
    url: str = Field(index=True, max_length=2048)
    canonical_url: str | None = Field(default=None, max_length=2048)
    publication: str | None = Field(default=None, max_length=255)
    country: str | None = Field(default=None, max_length=8)
    language: str = Field(index=True, max_length=8)
    published_at: datetime | None = Field(default=None)
    fetched_at: datetime = Field(default_factory=_utcnow)
    title: str | None = Field(default=None, max_length=1024)
    body_text: str = Field()  # full text per decision H
    body_sha256: str = Field(unique=True, index=True, max_length=64)
    source_tier: int = Field()  # 1 | 2 | 3
    raw_html: str | None = Field(default=None)


class Result(SQLModel, table=True):
    """One ranked result inside a case. Source is either a sanctions hit or an article."""

    __tablename__ = "result"

    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="case_session.id", index=True)
    rank: int = Field()
    bucket: str = Field(index=True, max_length=8)  # high | medium | low
    confidence: float = Field()
    why_matched: str = Field(max_length=512)
    signals_json: str = Field()
    sanctions_entry_id: int | None = Field(default=None, foreign_key="sanctions_entry.id")
    article_archive_id: int | None = Field(default=None, foreign_key="article_archive.id")
    matched_snippet: str | None = Field(default=None)
    matched_snippet_offsets: str | None = Field(default=None)  # JSON [start,end]
    english_gist: str | None = Field(default=None)
    model_versions_json: str | None = Field(default=None)
    created_at: datetime = Field(default_factory=_utcnow)


class Verdict(SQLModel, table=True):
    __tablename__ = "verdict"

    id: int | None = Field(default=None, primary_key=True)
    result_id: int = Field(foreign_key="result.id", unique=True, index=True)
    case_id: int = Field(foreign_key="case_session.id", index=True)
    analyst_user_id: int = Field(foreign_key="user.id", index=True)
    decision: str = Field(max_length=16)  # confirm | reject
    notes: str | None = Field(default=None)
    decided_at: datetime = Field(default_factory=_utcnow)
