"""Matching/scoring: weighted-signal aggregation + bucketing."""

from __future__ import annotations

from datetime import date

import pytest

from mars.matching.buckets import bucket
from mars.matching.scorer import score_sanctions_hit
from mars.variants import generate_variants


def _entry(**overrides) -> dict:
    base = {
        "id": 1,
        "list_name": "OFAC SDN",
        "list_uid": "X1",
        "canonical_name": "Ivan Testov",
        "entry_type": "individual",
        "program_codes": [],
        "nationalities": ["Russia"],
        "dobs": [{"year": 1956, "month": 4, "day": 15}],
        "aliases": [
            {"name": "Vanya Testov", "type": "aka", "primary": False, "low_quality": False}
        ],
        "ids": [],
        "addresses": [],
    }
    base.update(overrides)
    return base


def test_exact_name_dob_country_lands_high(tmp_db) -> None:
    variants = generate_variants("Ivan Testov")
    score = score_sanctions_hit(
        variants=variants,
        entry=_entry(),
        subject_dob=date(1956, 4, 15),
        subject_country="RU",
    )
    assert score.bucket == "high"
    assert score.signals["name_similarity"] > 0.9
    assert score.signals["dob_match"] == 1.0
    assert score.matched_alias is not None


def test_completely_different_name_drops(tmp_db) -> None:
    variants = generate_variants("Maria Lopez")
    score = score_sanctions_hit(
        variants=variants,
        entry=_entry(),
        subject_dob=None,
        subject_country=None,
    )
    assert score.bucket == "drop"


def test_phonetic_variant_lifts_low_into_low_or_medium(tmp_db) -> None:
    # "Testoff" is a plausible alternate transliteration of "Тестов".
    variants = generate_variants("Ivan Testoff")
    score = score_sanctions_hit(
        variants=variants,
        entry=_entry(),
        subject_dob=None,
        subject_country=None,
    )
    assert score.bucket in {"low", "medium", "high"}
    assert score.signals["name_similarity"] > 0.6


def test_low_quality_alias_is_penalised(tmp_db) -> None:
    variants = generate_variants("J. Garcia")
    entry = _entry(
        canonical_name="Juan Garcia",
        aliases=[{"name": "J. Garcia", "type": "aka", "primary": False, "low_quality": True}],
        dobs=[],
        nationalities=["Spain"],
    )
    score = score_sanctions_hit(
        variants=variants, entry=entry, subject_dob=None, subject_country=None
    )
    # Low quality should not boost the score above what a clean name alone gives.
    assert score.signals["name_similarity"] < 1.0


def test_year_only_dob_match_is_partial(tmp_db) -> None:
    variants = generate_variants("Ivan Testov")
    score = score_sanctions_hit(
        variants=variants,
        entry=_entry(),
        subject_dob=date(1956, 7, 1),  # right year, wrong month
        subject_country=None,
    )
    assert 0.4 < score.signals["dob_match"] < 0.8


def test_bucket_thresholds() -> None:
    from mars.config import BucketSettings

    t = BucketSettings(high_min=0.85, medium_min=0.60, low_min=0.30)
    assert bucket(0.92, t) == "high"
    assert bucket(0.85, t) == "high"
    assert bucket(0.70, t) == "medium"
    assert bucket(0.60, t) == "medium"
    assert bucket(0.45, t) == "low"
    assert bucket(0.30, t) == "low"
    assert bucket(0.25, t) == "drop"


@pytest.mark.parametrize(
    "subject, candidate, expected_min_sim",
    [
        ("Juan Garcia", "Juan García", 0.85),  # diacritics
        ("Juan Garcia", "Garcia Juan", 0.85),  # token order
        ("Aleksandr Ivanov", "Alexander Ivanov", 0.80),  # transliteration variant
    ],
)
def test_known_similar_pairs(tmp_db, subject: str, candidate: str, expected_min_sim: float) -> None:
    variants = generate_variants(subject)
    score = score_sanctions_hit(
        variants=variants,
        entry=_entry(canonical_name=candidate, aliases=[]),
        subject_dob=None,
        subject_country=None,
    )
    assert score.signals["name_similarity"] >= expected_min_sim, score
