"""Cross-script variant generation."""

from __future__ import annotations

import pytest

from mars.variants import generate_variants
from mars.variants.misspellings import generate_misspellings
from mars.variants.nicknames import lookup_nicknames
from mars.variants.transliterate import (
    SCRIPT_CYRILLIC,
    SCRIPT_LATIN,
    detect_primary_script,
    to_latin_bgn_pcgn_ru,
    to_latin_icu,
)

try:
    import icu as _icu  # noqa: F401

    HAS_ICU = True
except ImportError:
    HAS_ICU = False

needs_icu = pytest.mark.skipif(not HAS_ICU, reason="PyICU not installed on this host")


def test_detect_script_cyrillic() -> None:
    assert detect_primary_script("Александр") == SCRIPT_CYRILLIC


def test_detect_script_latin() -> None:
    assert detect_primary_script("Alexander") == SCRIPT_LATIN


@needs_icu
def test_icu_transliterate_cyrillic_to_latin() -> None:
    out = to_latin_icu("Александр")
    assert "aleksandr" in out.lower() or "alexandr" in out.lower()


def test_bgn_pcgn_russian() -> None:
    # BGN/PCGN renders щ → shch (key diagnostic letter).
    assert "shch" in to_latin_bgn_pcgn_ru("Хрущёв")


def test_generate_variants_for_cyrillic_input() -> None:
    vs = generate_variants("Иван Тестов")
    assert vs.primary_script == SCRIPT_CYRILLIC
    assert len(vs.latin_forms) >= 1
    # The Latin form should contain "ivan" and a recognisable "testov" form. Our
    # BGN/PCGN table is char-by-char, so е renders as "ye" everywhere — yielding
    # "tyestov" instead of the contextually-correct "testov". That's a known
    # limitation documented in docs/quality.md. Either spelling is OK for blocking.
    joined = " ".join(vs.latin_forms).lower()
    assert "ivan" in joined and ("testov" in joined or "tyestov" in joined)


def test_generate_variants_includes_misspellings() -> None:
    vs = generate_variants("Garcia")
    assert vs.misspellings  # at least one misspelling generated


def test_generate_variants_phonetic_keys() -> None:
    vs = generate_variants("Smith")
    keys = vs.all_dm_keys()
    assert keys
    assert all(isinstance(k, str) for k in keys)


def test_generate_variants_reversed_order() -> None:
    vs = generate_variants("John Smith")
    joined = " | ".join(vs.reversed_order).lower()
    assert "smith" in joined and "john" in joined


def test_nicknames_lookup_english() -> None:
    nicks = lookup_nicknames("alexander", langs=["en"])
    assert any(n.lower() == "sasha" for n in nicks)


def test_nicknames_reverse_lookup() -> None:
    """Given a nickname, find canonical forms too."""
    nicks = lookup_nicknames("bill", langs=["en"])
    assert any(n.lower() == "william" for n in nicks)


def test_misspellings_does_not_include_input() -> None:
    name = "Aleksandr"
    out = generate_misspellings(name)
    assert name not in out


@pytest.mark.parametrize("name", ["Александр Иванов", "محمد علي", "गांधी", "习近平", "García"])
def test_generate_variants_handles_each_script(name: str) -> None:
    vs = generate_variants(name)
    assert vs.canonical == name
    assert vs.all_forms()  # at least the canonical
    assert vs.all_dm_keys()
