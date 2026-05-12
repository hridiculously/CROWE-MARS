"""Wire the refresh + screen path together against the fixture."""

from __future__ import annotations

from datetime import date

from mars.screening.ofac_sdn import OFACSDN
from mars.variants import generate_variants


def test_refresh_populates_tables(session, ofac_fixture_path) -> None:
    sdn = OFACSDN()
    result = sdn.refresh(session, from_fixture=True)
    session.commit()
    assert result.record_count == 3
    assert result.added_count == 3
    assert result.removed_count == 0


def test_screen_finds_high_for_known_subject(session, ofac_fixture_path) -> None:
    sdn = OFACSDN()
    sdn.refresh(session, from_fixture=True)
    session.commit()
    variants = generate_variants("Ivan Testov")
    hits = sdn.screen(session, variants=variants, dob=date(1956, 4, 15), country="RU")
    assert hits
    assert hits[0].bucket == "high"
    assert "Testov" in hits[0].canonical_name


def test_screen_returns_nothing_for_clean_subject(session, ofac_fixture_path) -> None:
    sdn = OFACSDN()
    sdn.refresh(session, from_fixture=True)
    session.commit()
    variants = generate_variants("Zaphod Beeblebrox")
    hits = sdn.screen(session, variants=variants, dob=None, country=None)
    high_or_med = [h for h in hits if h.bucket in {"high", "medium"}]
    assert high_or_med == []


def test_delta_detection_across_refreshes(session, ofac_fixture_path) -> None:
    sdn = OFACSDN()
    first = sdn.refresh(session, from_fixture=True)
    session.commit()
    second = sdn.refresh(session, from_fixture=True)
    session.commit()
    assert first.snapshot_id != second.snapshot_id
    # Same fixture, so the second refresh should report 0 added.
    assert second.added_count == 0
