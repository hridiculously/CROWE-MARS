"""Common typo + confusable-pair generation.

Heuristic; capped to a small number of variants to avoid blow-up. The goal is
to widen Double-Metaphone blocking, not to enumerate every possible spelling.
"""

from __future__ import annotations

_CONFUSABLES: list[tuple[str, str]] = [
    # Pairs we substitute in both directions. Latin-script focused.
    ("i", "y"), ("y", "i"),
    ("c", "k"), ("k", "c"),
    ("ph", "f"), ("f", "ph"),
    ("ee", "i"),
    ("oo", "u"),
    ("sh", "sch"),
    ("ck", "k"),
    ("z", "s"),
    ("v", "w"), ("w", "v"),
    ("kh", "h"),
]  # fmt: skip


def generate_misspellings(name: str, *, max_per_op: int = 8) -> list[str]:
    """Return a small set of plausible misspellings: confusables + transpositions + doublings."""
    name = name.strip()
    if not name:
        return []
    out: set[str] = set()

    # Confusable substitutions (left→right and right→left).
    for a, b in _CONFUSABLES:
        if a in name:
            out.add(name.replace(a, b, 1))
        if len(out) >= max_per_op:
            break

    # Adjacent transpositions on token-internal positions.
    for token in name.split():
        for i in range(1, len(token) - 1):
            swapped = token[:i] + token[i + 1] + token[i] + token[i + 2 :]
            out.add(name.replace(token, swapped, 1))
            if len(out) >= max_per_op * 2:
                break

    # Single-letter doublings on common consonants.
    for letter in ("l", "n", "s", "t", "r"):
        if letter in name and letter * 2 not in name:
            out.add(name.replace(letter, letter * 2, 1))

    # Single-letter drops on doubled consonants.
    for letter in ("l", "n", "s", "t", "r"):
        if letter * 2 in name:
            out.add(name.replace(letter * 2, letter, 1))

    out.discard(name)
    return sorted(out)
