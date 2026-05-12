"""Name normalisation. Uses `normality` (OpenSanctions' library) when available,
falls back to a hand-rolled ASCII fold otherwise so unit tests don't need normality.
"""

from __future__ import annotations

from mars.variants.transliterate import normalise_for_compare

try:
    from normality import slugify as _slugify
except ImportError:  # pragma: no cover
    _slugify = None  # type: ignore[assignment]


def normalise_name(name: str) -> str:
    """Lower-case, strip diacritics and punctuation, collapse whitespace.

    Output is suitable for direct comparison with other normalised forms.
    """
    if _slugify is not None:
        slug = _slugify(name, sep=" ")
        return slug or ""
    return normalise_for_compare(name)


def tokens(name: str) -> list[str]:
    return normalise_name(name).split()
