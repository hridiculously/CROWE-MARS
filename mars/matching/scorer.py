"""Weighted-signal scoring.

For a sanctions hit:
  - name_similarity      : best of {JW, token-set} over every alias × every variant form
  - phonetic             : 1.0 if any DM key matches, 0.5 for Soundex, else 0.0
  - dob_match            : DOB exact / year-only / absent
  - country_or_company_overlap: country in nationality list, exact match → 1.0
  - source_tier          : 1.0 (sanctions list = Tier 1)
  - recency              : 1.0 (we just refreshed it)

Each signal lands in [0,1]; final score is `sum(weight[i] * signal[i])` so the
output is also in [0,1]. Then `bucket()` maps to High/Medium/Low/drop.

The Score also carries a 1-line `why_matched` rationale for UI display.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date as date_type
from typing import Any

from mars.config import get_settings
from mars.matching.buckets import bucket
from mars.matching.similarity import best_name_similarity, phonetic_match
from mars.variants import VariantSet


@dataclass(slots=True)
class Score:
    total: float
    bucket: str  # "high" | "medium" | "low" | "drop"
    signals: dict[str, float] = field(default_factory=dict)
    why_matched: str = ""
    matched_alias: str | None = None


def _dob_match(subject_dob: date_type | None, entry_dobs: list[dict[str, Any]]) -> float:
    if subject_dob is None or not entry_dobs:
        return 0.0
    best = 0.0
    for d in entry_dobs:
        y, m, day = d.get("year"), d.get("month"), d.get("day")
        if y == subject_dob.year and m == subject_dob.month and day == subject_dob.day:
            return 1.0
        if y == subject_dob.year and m == subject_dob.month:
            best = max(best, 0.75)
        elif y == subject_dob.year:
            best = max(best, 0.5)
    return best


def _country_match(subject_country: str | None, nationalities: list[str]) -> float:
    if not subject_country or not nationalities:
        return 0.0
    target = subject_country.upper()
    for n in nationalities:
        if not n:
            continue
        n_up = n.upper()
        if n_up == target:
            return 1.0
        # Permit "USA" vs "US" by checking startswith both ways.
        if n_up.startswith(target) or target.startswith(n_up):
            return 0.6
    return 0.0


def _best_name_signal(
    variants: VariantSet, aliases: list[dict[str, Any]], canonical: str
) -> tuple[float, float, str | None]:
    """Iterate variants × aliases. Returns (name_sim, phonetic, matched_alias)."""
    best_sim = 0.0
    best_phon = 0.0
    matched: str | None = None
    candidate_names: list[tuple[str, bool]] = [(canonical, False)]
    for a in aliases:
        name = a.get("name", "")
        low_quality = bool(a.get("low_quality", False))
        if name:
            candidate_names.append((name, low_quality))

    for query in variants.all_forms():
        if not query:
            continue
        for cand_name, low_quality in candidate_names:
            penalty = 0.9 if low_quality else 1.0
            sim = best_name_similarity(query, cand_name) * penalty
            phon = phonetic_match(query, cand_name)
            if sim > best_sim:
                best_sim = sim
                matched = cand_name
            if phon > best_phon:
                best_phon = phon
    return best_sim, best_phon, matched


def score_sanctions_hit(
    *,
    variants: VariantSet,
    entry: dict[str, Any],
    subject_dob: date_type | None,
    subject_country: str | None,
) -> Score:
    """Score one candidate sanctions entry against the subject variants."""
    settings = get_settings()
    w = settings.weights

    aliases: list[dict[str, Any]] = entry.get("aliases", []) or []
    canonical = entry.get("canonical_name", "") or ""
    sim, phon, matched = _best_name_signal(variants, aliases, canonical)
    dob_signal = _dob_match(subject_dob, entry.get("dobs", []) or [])
    country_signal = _country_match(subject_country, entry.get("nationalities", []) or [])
    # Sanctions = Tier 1, freshly refreshed.
    source_tier_signal = settings.scoring.source_tier_values.get(1, 1.0)
    recency_signal = 1.0

    signals = {
        "name_similarity": round(sim, 4),
        "phonetic": round(phon, 4),
        "dob_match": round(dob_signal, 4),
        "country_or_company_overlap": round(country_signal, 4),
        "source_tier": round(source_tier_signal, 4),
        "recency": round(recency_signal, 4),
    }

    # Name-signal gate. The source-tier and recency signals contribute a constant
    # ~0.15 baseline for any sanctions hit, which combined with the noise floor
    # of Jaro-Winkler (unrelated strings ~0.35) can push genuinely irrelevant
    # candidates past the Low threshold. We scale that baseline by the strength
    # of the name signal: full boost when name ≥ 0.5, zero boost when name = 0.
    # The intent is that an analyst screening "Maria Lopez" doesn't see every
    # sanctions row come back as Low just because the list is fresh.
    name_strength = max(sim, phon)
    name_gate = min(1.0, name_strength / 0.5)

    total = (
        w.name_similarity * sim
        + w.phonetic * phon
        + w.dob_match * dob_signal
        + w.country_or_company_overlap * country_signal
        + (w.source_tier * source_tier_signal + w.recency * recency_signal) * name_gate
    )
    total = max(0.0, min(1.0, total))

    return Score(
        total=round(total, 4),
        bucket=bucket(total, settings.buckets),
        signals=signals,
        why_matched=_why_matched(signals, matched),
        matched_alias=matched,
    )


def _why_matched(signals: dict[str, float], matched: str | None) -> str:
    """One-liner explaining which signals contributed."""
    parts: list[str] = []
    if signals["name_similarity"] >= 0.85:
        parts.append("strong name")
    elif signals["name_similarity"] >= 0.65:
        parts.append("partial name")
    elif signals["name_similarity"] > 0:
        parts.append("weak name")
    if signals["phonetic"] >= 0.99:
        parts.append("phonetic exact")
    elif signals["phonetic"] > 0:
        parts.append("phonetic partial")
    if signals["dob_match"] >= 0.99:
        parts.append("DOB exact")
    elif signals["dob_match"] >= 0.5:
        parts.append("DOB partial")
    if signals["country_or_company_overlap"] >= 0.6:
        parts.append("country match")
    body = " + ".join(parts) if parts else "no strong signal"
    if matched:
        return f"{body} (matched alias: {matched})"
    return body
