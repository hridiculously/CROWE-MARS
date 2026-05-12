"""OFAC SDN XML parser against the synthetic fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from mars.screening.parser_sdn_advanced import parse

ADVANCED_SNIPPET = Path(__file__).resolve().parents[1] / "fixtures" / "ofac_advanced_snippet.xml"


def test_parse_legacy_fixture(ofac_fixture_path) -> None:
    xml_bytes = ofac_fixture_path.read_bytes()
    parsed = parse(xml_bytes)
    assert parsed.publish_date == "2026-05-12"
    assert parsed.record_count == 3
    assert len(parsed.entries) == 3


def test_parsed_entry_fields(ofac_fixture_path) -> None:
    parsed = parse(ofac_fixture_path.read_bytes())
    testov = next(e for e in parsed.entries if e.list_uid == "900001")
    assert testov.entry_type == "individual"
    assert testov.canonical_name.lower().startswith("ivan")
    assert "Russia" in testov.nationalities
    assert testov.dobs and testov.dobs[0].year == 1956
    assert any(a.name.lower().startswith("vanya") for a in testov.aliases)


def test_parsed_entity_type(ofac_fixture_path) -> None:
    parsed = parse(ofac_fixture_path.read_bytes())
    holdings = next(e for e in parsed.entries if e.list_uid == "900003")
    assert holdings.entry_type == "entity"


def test_weak_alias_flagged(ofac_fixture_path) -> None:
    parsed = parse(ofac_fixture_path.read_bytes())
    garcia = next(e for e in parsed.entries if e.list_uid == "900002")
    weak_aliases = [a for a in garcia.aliases if a.low_quality]
    assert weak_aliases  # the J. Garcia weak aka


# ---------- Advanced ("Sanctions") format — sample extracted 2026-05-12 ----------


@pytest.fixture()
def advanced_snippet_bytes() -> bytes:
    return ADVANCED_SNIPPET.read_bytes()


def test_parse_advanced_snippet(advanced_snippet_bytes: bytes) -> None:
    parsed = parse(advanced_snippet_bytes)
    assert parsed.publish_date is not None
    assert len(parsed.entries) == 2


def test_advanced_classifies_individual_vs_entity(advanced_snippet_bytes: bytes) -> None:
    parsed = parse(advanced_snippet_bytes)
    types = {e.list_uid: e.entry_type for e in parsed.entries}
    # PartyTypeID indirection: PartySubTypeID -> PartyType -> {Individual, Entity, …}
    assert types["35096"] == "individual"
    assert types["29848"] == "entity"


def test_advanced_extracts_canonical_and_aliases(advanced_snippet_bytes: bytes) -> None:
    parsed = parse(advanced_snippet_bytes)
    putin = next(e for e in parsed.entries if e.list_uid == "35096")
    assert "Putin" in putin.canonical_name and "Vladimir" in putin.canonical_name
    assert len(putin.aliases) >= 1


def test_advanced_extracts_dob(advanced_snippet_bytes: bytes) -> None:
    parsed = parse(advanced_snippet_bytes)
    putin = next(e for e in parsed.entries if e.list_uid == "35096")
    assert putin.dobs, "expected at least one DOB on the individual entry"
    assert all(d.year is not None for d in putin.dobs)
