"""initial schema — Phase 1 tables

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-12

Creates every Phase-1 table by calling SQLModel.metadata.create_all on the
target connection. Downgrade drops them in reverse-dependency order.

Subsequent revisions should be generated with `alembic revision --autogenerate`.
"""

from __future__ import annotations

from typing import Sequence

from alembic import op
from sqlmodel import SQLModel

# Importing the package side-effects every model into SQLModel.metadata.
import mars.audit.models  # noqa: F401
import mars.auth.models  # noqa: F401
import mars.cases.models  # noqa: F401
import mars.screening.models  # noqa: F401

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    SQLModel.metadata.create_all(bind)


def downgrade() -> None:
    bind = op.get_bind()
    SQLModel.metadata.drop_all(bind)
