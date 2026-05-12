# Per-language expected quality

Compliance teams need calibrated expectations. This page is the source of truth — refresh
it whenever `mars fairness-report` produces new numbers, and link the run in PR descriptions.

| Language | NER quality (local) | NER quality (cloud) | MT quality (→ EN) | Notes |
|---|---|---|---|---|
| English (en) | High | High | n/a | XLM-R baseline; no MT needed |
| Spanish (es) | High | High | High | Strong coverage in both backends |
| Russian (ru) | Medium-High | High | Medium-High | NER OK on Cyrillic; OFAC names use BGN/PCGN — generated alongside ICU forms |
| Arabic (ar) | Medium | Medium-High | Medium | Diacritic stripping + alef/ya normalisation important; cloud noticeably better |
| Hindi (hi) | Low-Medium (XLM-R) → Medium (IndicNER fallback) | Medium-High | Medium | XLM-R-ner-hrl does not cover Hindi; pipeline auto-routes to IndicNER |
| Mandarin (zh) | Medium | Medium-High | Medium | Tokenisation quality dominates; the entity boundary heuristic matters |

## How quality is measured

`mars fairness-report` (Phase 3) reads `data/fairness/labelled.jsonl` — a labelled fixture
of (subject, article, true_match) triples per language — and reports:

- Per-bucket precision and recall.
- Per-language false-positive rate at the configured thresholds.
- Confusion matrices per language.

The fixture should grow to ≥50 cases per language before regulatory teams rely on the metrics.

## Known parser limitations (advanced OFAC XML)

- **Nationality / Citizenship country signal is currently 0** for entries that
  encode it via `<VersionLocation LocationID="…"/>` (feature types 10 and 11).
  The advanced schema stores the actual country code in the top-level
  `<Locations>` table, accessed by ID; resolving that indirection is a Phase 2
  follow-up. Until then, country-overlap signal is only populated for legacy
  `<sdn.xml>` snapshots. **Workaround**: the analyst should always pass
  `--country` to MARS, but be aware the country signal will not fire against
  advanced-format entries.
- **Program codes** (sanctions program lists like "RUSSIA-EO14024") live behind
  another ID indirection through the `<SanctionsEntries>` element; v1 parser
  punts on this. Programs surface for legacy-format entries only.

## Other limitations

- **Highlight alignment** can fail when an LLM backend returns entities without character offsets.
  The UI surfaces an "alignment unavailable" badge and highlights only the English gist.
- **Right-to-left rendering** (Arabic) requires explicit `dir="rtl"` on the snippet element.
- **CJK tokenisation** without segmenters degrades entity boundaries. The local backend uses
  XLM-R's built-in subword segmentation, which is workable but not best-in-class.
- **BGN/PCGN tables** are currently provided for Russian only. Arabic / Devanagari / CJK use ICU
  defaults; the gap is tracked in [docs/threshold-tuning.md](threshold-tuning.md).
