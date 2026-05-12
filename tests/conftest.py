"""Shared pytest fixtures."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlmodel import Session

from mars.config import clear_settings_cache
from mars.db import init_db_for_tests, reset_engine

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reset config cache between tests so env-var overrides take effect."""
    clear_settings_cache()
    monkeypatch.setenv("MARS_CONFIG", "")  # no file — use pydantic defaults
    monkeypatch.setenv(
        "MARS_SESSION_SECRET",
        "tests-only-not-a-real-secret-aaaaaaaaaaaaaa",
    )
    clear_settings_cache()


@pytest.fixture()
def tmp_db(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Spin up an isolated SQLite DB for one test.

    Windows holds file locks on the SQLite file until the engine is disposed, so
    we explicitly dispose() before the TemporaryDirectory's __exit__ runs cleanup.
    """
    from mars.db import get_engine

    tmpdir = tempfile.mkdtemp()
    try:
        url = f"sqlite:///{Path(tmpdir) / 'test.db'}"
        monkeypatch.setenv("MARS_STORAGE__DATABASE_URL", url)
        clear_settings_cache()
        reset_engine(url)
        init_db_for_tests()
        try:
            yield
        finally:
            get_engine().dispose()
            reset_engine("sqlite:///:memory:")
    finally:
        # Retry rmtree — on Windows, brief races between dispose() and file close.
        import shutil
        import time

        for _ in range(5):
            try:
                shutil.rmtree(tmpdir)
                break
            except PermissionError:
                time.sleep(0.05)


@pytest.fixture()
def session(tmp_db: None) -> Iterator[Session]:
    from mars.db import get_engine

    with Session(get_engine()) as s:
        yield s


@pytest.fixture()
def ofac_fixture_path(monkeypatch: pytest.MonkeyPatch) -> Path:
    path = FIXTURE_DIR / "ofac_sdn_snapshot.xml"
    monkeypatch.setenv("MARS_OFAC_FIXTURE", str(path))
    return path
