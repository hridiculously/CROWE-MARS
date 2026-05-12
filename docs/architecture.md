# Architecture

MARS is a modular monolith. One Python package, one DB, one HTTP service, one scheduler.
The seams between modules are protocols — `SanctionsList`, `NewsAdapter`, `LLMBackend` —
so adapters can be added without touching callers.

```
                ┌──────────────────────────────────────────┐
                │              FastAPI service             │
                │   ┌───────────┐    ┌──────────────────┐  │
                │   │ Jinja+HTMX│    │  REST endpoints  │  │
                │   └─────┬─────┘    └────────┬─────────┘  │
                │         └──────────┬────────┘            │
                └────────────────────┼─────────────────────┘
                                     │
                ┌────────────────────┴─────────────────────┐
                │                Pipelines                 │
                │  variants → screening(SDN) → matching    │
                │     ↘ ingestion(news) → nlp → matching ↘ │
                │                            scoring/buckets│
                └────────────────────┬─────────────────────┘
                                     │
        ┌────────────┬───────────────┼────────────┬─────────────┐
        ▼            ▼               ▼            ▼             ▼
    SQLite      Sanctions cache   LLM cache   Article archive   Audit log
                (refreshed daily) (TTL)       (full text)       (hash chain,
                                                                 append-only)
```

## Modules

| Module | Responsibility |
|---|---|
| `mars.config` | Pydantic settings; YAML + env; weight/bucket validators; LLM auto-fallback |
| `mars.logging` | structlog setup; JSON-lines or human readable |
| `mars.db` | SQLModel engine, session scope, FK pragma on SQLite |
| `mars.auth` | `User` table, argon2id hashing, signed-cookie sessions, FastAPI dep |
| `mars.variants` | PyICU transliteration + BGN/PCGN, nickname dicts, misspellings, DM keys |
| `mars.screening` | `SanctionsList` Protocol; `OFACSDN` adapter; XML parser; refresh + screen |
| `mars.matching` | Normalisation, Jaro-Winkler, token-set, phonetic, weighted scorer, buckets |
| `mars.audit` | Append-only hash-chained log; verify; JSON/CSV/PDF case export |
| `mars.cases` | `Subject`, `CaseSession`, `ArticleArchive`, `Result`, `Verdict` tables |
| `mars.api` | FastAPI app factory; login/logout; health; analyst UI (Phase 2) |
| `mars.cli` | `mars` Typer CLI; one subcommand module per noun |
| `mars.ingestion` (Phase 2) | `NewsAdapter` Protocol; GDELT/Google News RSS/language RSS impls |
| `mars.nlp` (Phase 2) | `LLMBackend` Protocol; OpenAI/Anthropic/local impls; NER/translate/gist |
| `mars.ui` (Phase 2) | Jinja templates, HTMX partials, Tailwind |

## Data flow — sanctions screening (Phase 1)

```
Subject
  │
  ▼
generate_variants(name)          ┌────────────────────┐
  │   ───────────────────────────▶  Double-Metaphone   │ blocking
  │                               │  key index (SQL)   │
  │                               └────────┬───────────┘
  │                                        ▼
  │                              SanctionsEntry candidates
  │                                        │
  ▼                                        ▼
score_sanctions_hit(variants, entry, dob, country)
  │
  ▼
Result (rank, bucket, confidence, signals, why_matched)
  │
  ▼
audit.append_entry(action="screen", payload=…)
```

## Hash chain construction

```
content_hash = sha256(
   (prev_hash or "") || "\n" || action || "\n" || canonical_json(payload)
).hexdigest()
```

`canonical_json` uses `json.dumps(payload, sort_keys=True, separators=(",",":"), ensure_ascii=False)`.
Tampering with any past row breaks the chain at and after that row; `mars audit verify` reports the
first divergent id.

## Migration path

- **SQLite → Postgres**: change `storage.database_url`, run a JSONB-conversion Alembic migration, point
  full-text search at OpenSearch. Documented in `docs/deployment.md` — not implemented v1.
- **Single tenant → multi tenant**: add `tenant_id` to every domain table + an org-aware
  `require_user` dependency. Not in scope for v1.
- **Adding a new sanctions list**: implement `SanctionsList` Protocol, register in
  `screening.service._enabled_lists`, add a row in `config.yaml`. Walkthrough at
  `docs/adding-a-sanctions-list.md`.
