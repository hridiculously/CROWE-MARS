"""User table."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlmodel import Field, SQLModel


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(SQLModel, table=True):
    __tablename__ = "user"

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True, max_length=64)
    password_hash: str = Field(max_length=255)
    display_name: str | None = Field(default=None, max_length=128)
    created_at: datetime = Field(default_factory=_utcnow)
    disabled_at: datetime | None = Field(default=None)
