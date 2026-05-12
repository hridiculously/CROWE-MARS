"""Database engine + session factory.

All SQLModel tables are registered when `mars.db` is imported because this module
re-imports every model module. Other code should import from here, not from
the individual `*_models` modules, so the import order is deterministic.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from mars.config import get_settings
from mars.logging import get_logger

log = get_logger(__name__)


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    # SQLite doesn't enforce FKs by default.
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
    finally:
        cursor.close()


def make_engine(url: str | None = None) -> Engine:
    settings = get_settings()
    resolved_url = url or settings.storage.database_url
    connect_args: dict[str, Any] = {}
    if resolved_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    engine = create_engine(resolved_url, echo=False, connect_args=connect_args, future=True)
    if resolved_url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine()
    return _engine


def reset_engine(url: str | None = None) -> Engine:
    """Test helper — drop the cached engine and rebuild."""
    global _engine
    _engine = make_engine(url)
    return _engine


@contextmanager
def session_scope() -> Iterator[Session]:
    """Yield a Session and commit on success / rollback on failure."""
    engine = get_engine()
    with Session(engine) as s:
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise


def init_db_for_tests() -> None:
    """Create every registered table on the current engine. Use only in tests/migrations."""
    # Import model modules so their classes are registered with SQLModel.metadata.
    from mars.audit import models as _audit_models  # noqa: F401
    from mars.auth import models as _auth_models  # noqa: F401
    from mars.cases import models as _case_models  # noqa: F401
    from mars.screening import models as _sanc_models  # noqa: F401

    SQLModel.metadata.create_all(get_engine())
    log.info("init_db_for_tests: tables created")
