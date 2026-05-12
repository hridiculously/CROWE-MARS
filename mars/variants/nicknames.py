"""Per-language nickname dictionaries.

Format: YAML mapping `canonical: [nick1, nick2, ...]` per file under data/nicknames/<lang>.yml.
Lookups are case-insensitive; the canonical key may itself be a Latin or local-script form.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "nicknames"


@lru_cache(maxsize=8)
def _load_for_lang(lang: str) -> dict[str, list[str]]:
    path = _DATA_DIR / f"{lang}.yml"
    if not path.is_file():
        return {}
    with path.open("rb") as f:
        raw = yaml.safe_load(f) or {}
    out: dict[str, list[str]] = {}
    for k, v in raw.items():
        if isinstance(v, list):
            out[str(k).lower()] = [str(x) for x in v]
    return out


def lookup_nicknames(name: str, *, langs: list[str]) -> list[str]:
    """Return all known nicknames for any token in `name`, across the requested languages.

    Tokens are whitespace-split. Each token is looked up in each language's dictionary.
    """
    tokens = [t.lower() for t in name.split()]
    found: list[str] = []
    for lang in langs:
        d = _load_for_lang(lang)
        for tok in tokens:
            found.extend(d.get(tok, []))
            # Reverse direction: input might already be a nickname, find canonical.
            for canonical, nicks in d.items():
                if tok in {n.lower() for n in nicks} and canonical not in found:
                    found.append(canonical)
    # De-dupe preserving order.
    seen: set[str] = set()
    out: list[str] = []
    for n in found:
        if n.lower() in seen:
            continue
        seen.add(n.lower())
        out.append(n)
    return out
