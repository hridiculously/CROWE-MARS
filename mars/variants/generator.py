"""Public API: `generate_variants(name, ...) -> VariantSet`.

The output is the union of name forms that should all be screened against the
same candidate set. The matching layer then scores each against the candidate.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import jellyfish

from mars.variants.misspellings import generate_misspellings
from mars.variants.nicknames import lookup_nicknames
from mars.variants.transliterate import (
    ALL_SCRIPTS,
    SCRIPT_CYRILLIC,
    SCRIPT_LATIN,
    detect_primary_script,
    normalise_for_compare,
    to_latin_bgn_pcgn_ru,
    to_latin_icu,
    to_script,
)


@dataclass(slots=True)
class VariantSet:
    """All identity variants produced for one input name.

    Notes:
      - `canonical` is the input verbatim (whitespace-trimmed). Source of truth for display.
      - `phonetic_keys` map (variant_form → (primary_dm, alternate_dm_or_None)).
      - The matching layer treats the union of variants as a candidate-blocking pool.
    """

    canonical: str
    primary_script: str
    latin_forms: list[str] = field(default_factory=list)
    script_forms: dict[str, list[str]] = field(default_factory=dict)
    nicknames: list[str] = field(default_factory=list)
    misspellings: list[str] = field(default_factory=list)
    reversed_order: list[str] = field(default_factory=list)
    phonetic_keys: dict[str, tuple[str, str | None]] = field(default_factory=dict)

    def all_forms(self) -> set[str]:
        out: set[str] = {self.canonical}
        out.update(self.latin_forms)
        for forms in self.script_forms.values():
            out.update(forms)
        out.update(self.nicknames)
        out.update(self.misspellings)
        out.update(self.reversed_order)
        return {f for f in out if f}

    def all_dm_keys(self) -> set[str]:
        keys: set[str] = set()
        for primary, alt in self.phonetic_keys.values():
            if primary:
                keys.add(primary)
            if alt:
                keys.add(alt)
        return keys


def _reversed_order_forms(name: str) -> list[str]:
    tokens = name.split()
    if len(tokens) < 2:
        return []
    swapped = " ".join([tokens[-1], *tokens[:-1]])
    rev_full = " ".join(reversed(tokens))
    return list({swapped, rev_full})


def generate_variants(
    name: str,
    *,
    given_script: str | None = None,
    include_phonetic_keys: bool = True,
    nickname_languages: list[str] | None = None,
) -> VariantSet:
    """Produce a set of plausible identity variants for `name`.

    Args:
      name: input name in any script.
      given_script: override the auto-detected script (one of `ALL_SCRIPTS`).
      include_phonetic_keys: precompute Double-Metaphone-style keys for blocking.
      nickname_languages: languages whose nickname dicts to consult (default: en + detected).

    Returns:
      A `VariantSet` whose `all_forms()` is the union of name strings to screen, and
      whose `all_dm_keys()` is the union of phonetic blocking keys.
    """
    name = name.strip()
    if not name:
        return VariantSet(canonical="", primary_script=SCRIPT_LATIN)

    primary = given_script or detect_primary_script(name)
    vs = VariantSet(canonical=name, primary_script=primary)

    # Latin forms.
    latin_icu = to_latin_icu(name)
    if latin_icu:
        vs.latin_forms.append(latin_icu)
    if primary == SCRIPT_CYRILLIC:
        bgn = to_latin_bgn_pcgn_ru(name)
        if bgn and bgn != latin_icu:
            vs.latin_forms.append(bgn)
    # If input was already Latin, also ASCII-fold (strips diacritics).
    if primary == SCRIPT_LATIN:
        folded = normalise_for_compare(name)
        if folded and folded != latin_icu:
            vs.latin_forms.append(folded)

    # Cross-script forms — derived from the Latin form.
    seed = latin_icu or name
    for s in ALL_SCRIPTS:
        if s == primary or s == SCRIPT_LATIN:
            continue
        rendered = to_script(seed, s)
        if rendered:
            vs.script_forms.setdefault(s, []).append(rendered)

    # Nicknames.
    langs = nickname_languages or ["en"]
    vs.nicknames = lookup_nicknames(latin_icu or name, langs=langs)

    # Misspellings on the Latin form.
    vs.misspellings = generate_misspellings(latin_icu or name)

    # Surname-order swaps.
    vs.reversed_order = _reversed_order_forms(latin_icu or name)

    # Phonetic keys across all generated forms. Inlined (not imported from
    # mars.matching.similarity) to keep the variants module a strict lower layer
    # in the import graph — matching.* depends on variants.*, not the other way.
    if include_phonetic_keys:
        for form in vs.all_forms():
            if not form:
                continue
            norm = normalise_for_compare(form)
            if not norm:
                vs.phonetic_keys[form] = ("", None)
                continue
            try:
                primary = jellyfish.metaphone(norm)
                alternate: str | None = jellyfish.soundex(norm) or None
                if alternate == primary:
                    alternate = None
            except (UnicodeError, ValueError):
                primary, alternate = "", None
            vs.phonetic_keys[form] = (primary, alternate)

    return vs
