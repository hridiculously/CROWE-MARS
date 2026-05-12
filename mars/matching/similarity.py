"""String-similarity primitives used by the scorer."""

from __future__ import annotations

import jellyfish
from rapidfuzz import fuzz

from mars.matching.normalise import normalise_name, tokens


def double_metaphone_keys(value: str) -> tuple[str, str | None]:
    """Return (primary, alternate) phonetic keys for blocking.

    jellyfish 1.x ships `metaphone` (single-key) but not Double Metaphone proper.
    We approximate DM by pairing Metaphone (primary) with Soundex (alternate)
    to widen recall — Metaphone is stricter, Soundex is more permissive, so the
    union does close to what DM's two keys do in practice.

    Empty / non-alphabetic inputs return ("", None).
    """
    norm = normalise_name(value)
    if not norm:
        return ("", None)
    try:
        primary = jellyfish.metaphone(norm)
        alternate: str | None = jellyfish.soundex(norm) or None
        if alternate == primary:
            alternate = None
    except (UnicodeError, ValueError):
        return ("", None)
    return (primary, alternate)


def jaro_winkler(a: str, b: str) -> float:
    """[0, 1]. Operates on normalised forms."""
    na, nb = normalise_name(a), normalise_name(b)
    if not na or not nb:
        return 0.0
    return float(jellyfish.jaro_winkler_similarity(na, nb))


def token_jaccard(a: str, b: str) -> float:
    """[0, 1]. Jaccard over normalised tokens (set intersection / set union).

    Handles word-order changes ("García Juan" vs "Juan García") and ignores
    insertions/deletions of whole tokens. Doesn't help with intra-token typos —
    that's what jaro_winkler is for.
    """
    sa, sb = set(tokens(a)), set(tokens(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def best_name_similarity(query: str, candidate: str) -> float:
    """Combined name-similarity score, ∈ [0, 1].

    Strategy:
      * Compute Jaro-Winkler over the full normalised strings — handles intra-token
        edits like "Garcia" vs "Garsia".
      * Compute token Jaccard — handles word-order swaps and aliasing.
      * If both strings have multiple tokens AND they share no tokens at all, the
        Jaro-Winkler "noise floor" (~0.45 for unrelated length-similar strings)
        is misleading — we deliberately discount it to keep the score below the
        Low bucket. Single-token comparisons retain full JW (e.g. surname-only
        screens).

    rapidfuzz's ``token_set_ratio`` is intentionally NOT used here: it gives
    permissive scores even when zero tokens overlap, which inflates false
    positives in compliance screening.
    """
    na, nb = normalise_name(query), normalise_name(candidate)
    if not na or not nb:
        return 0.0
    jw = float(jellyfish.jaro_winkler_similarity(na, nb))
    sa, sb = set(na.split()), set(nb.split())
    jaccard = (len(sa & sb) / len(sa | sb)) if (sa or sb) else 0.0
    multi_token = len(sa) >= 2 and len(sb) >= 2
    if multi_token and not (sa & sb):
        # Both sides have ≥2 tokens with no overlap — almost certainly different
        # entities. Discount JW heavily so the score lands in `drop`.
        jw *= 0.4
    return max(jw, jaccard)


def phonetic_match(a: str, b: str) -> float:
    """[0, 1]. 1.0 if metaphone keys match exactly, else 0.5 if soundex matches, else 0.0."""
    na, nb = normalise_name(a), normalise_name(b)
    if not na or not nb:
        return 0.0
    if jellyfish.metaphone(na) == jellyfish.metaphone(nb):
        return 1.0
    if jellyfish.soundex(na) == jellyfish.soundex(nb):
        return 0.5
    return 0.0


def token_overlap(a: str, b: str) -> float:
    """[0, 1]. Jaccard over normalised tokens. Useful for company name overlap."""
    sa, sb = set(tokens(a)), set(tokens(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)
