"""Cross-script transliteration via PyICU + a small hand-coded BGN/PCGN table for Russian.

Why both: ICU's `Any-Latin` is excellent and handles every script we target, but it uses
the UN/ISO defaults. The U.S. BGN and the U.K. PCGN published a joint romanization that
OFAC uses for Russian names; recall is meaningfully better when we generate *both* the
ICU form and the BGN/PCGN form and screen on the union.

For Arabic/Devanagari/CJK, ICU defaults are used. BGN/PCGN tables for those scripts are a
known TODO — see docs/quality.md.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

try:
    import icu  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    icu = None  # noqa: N816 — sentinel for env without PyICU


SCRIPT_CYRILLIC = "Cyrl"
SCRIPT_ARABIC = "Arab"
SCRIPT_DEVANAGARI = "Deva"
SCRIPT_HAN = "Hani"
SCRIPT_LATIN = "Latn"
ALL_SCRIPTS = (SCRIPT_LATIN, SCRIPT_CYRILLIC, SCRIPT_ARABIC, SCRIPT_DEVANAGARI, SCRIPT_HAN)


# Joint BGN/PCGN 1947 Russian Cyrillic → Latin (compact form).
# Source: BGN/PCGN 1947 Romanization System for Russian, agreed 2019 revision.
# Lower-case mapping; we lower-case the input before applying.
_BGN_PCGN_RU: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "ye", "ё": "yo",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "ʺ", "ы": "y", "ь": "ʹ", "э": "e", "ю": "yu", "я": "ya",
}  # fmt: skip


@lru_cache(maxsize=8)
def _icu_transliterator(rule: str) -> "icu.Transliterator | None":
    if icu is None:  # pragma: no cover
        return None
    return icu.Transliterator.createInstance(rule)


def detect_primary_script(text: str) -> str:
    """Return the dominant script code (Latn/Cyrl/Arab/Deva/Hani) by codepoint count."""
    counts: dict[str, int] = {s: 0 for s in ALL_SCRIPTS}
    for ch in text:
        if ch.isspace() or not ch.isalpha():
            continue
        try:
            name = unicodedata.name(ch)
        except ValueError:
            continue
        if "CYRILLIC" in name:
            counts[SCRIPT_CYRILLIC] += 1
        elif "ARABIC" in name:
            counts[SCRIPT_ARABIC] += 1
        elif "DEVANAGARI" in name:
            counts[SCRIPT_DEVANAGARI] += 1
        elif "CJK" in name or "HANGUL" in name or "HIRAGANA" in name or "KATAKANA" in name:
            counts[SCRIPT_HAN] += 1
        elif "LATIN" in name:
            counts[SCRIPT_LATIN] += 1
    return max(counts, key=lambda k: counts[k]) or SCRIPT_LATIN


def to_latin_icu(text: str) -> str:
    """ICU `Any-Latin; Latin-ASCII; NFC` — generic, lossy on diacritics by design."""
    tr = _icu_transliterator("Any-Latin; Latin-ASCII; NFC")
    if tr is None:  # pragma: no cover
        return _ascii_fold(text)
    return str(tr.transliterate(text))


def to_latin_bgn_pcgn_ru(text: str) -> str:
    """BGN/PCGN 1947 romanization for Russian Cyrillic. Char-by-char; ASCII output."""
    out = []
    for ch in text.lower():
        out.append(_BGN_PCGN_RU.get(ch, ch))
    return _ascii_fold("".join(out))


def to_script(text: str, target_script: str) -> str | None:
    """ICU round-trip Latin → target script. Returns None if unsupported."""
    if icu is None or target_script == SCRIPT_LATIN:
        return None
    rule_by_target = {
        SCRIPT_CYRILLIC: "Latin-Cyrillic",
        SCRIPT_ARABIC: "Latin-Arabic",
        SCRIPT_DEVANAGARI: "Latin-Devanagari",
        SCRIPT_HAN: "Latin-Han",
    }
    rule = rule_by_target.get(target_script)
    if rule is None:
        return None
    tr = _icu_transliterator(rule)
    if tr is None:  # pragma: no cover
        return None
    try:
        return str(tr.transliterate(text))
    except Exception:  # pragma: no cover
        return None


def _ascii_fold(text: str) -> str:
    """NFKD-decompose then strip combining marks; lower-case; collapse whitespace."""
    normalised = unicodedata.normalize("NFKD", text)
    stripped = "".join(c for c in normalised if not unicodedata.combining(c))
    return " ".join(stripped.lower().split())


def normalise_for_compare(text: str) -> str:
    """One pipeline-canonical form: ASCII-fold + lowercase + collapse whitespace."""
    return _ascii_fold(text)
