# MARS — Multilingual Adverse Risk Scanner

> Smarter, faster discovery of adverse media and sanctions hits for KYC/AML analysts. Self-hosted, open-source, audit-defensible.

[![CI](https://github.com/hridiculously/mars/actions/workflows/ci.yml/badge.svg)](https://github.com/hridiculously/mars/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

---

## Honest scope (read this first)

- MARS **assists** analysts; it does **not** make compliance decisions.
- v1 ships **OFAC SDN screening only**. Broader sanctions (UN, EU, UK HMT, Interpol, India MHA) require additional adapters — the interface is in place, the implementations are not.
- v1 ships **free news sources only** (GDELT 2.0, Google News RSS, per-language RSS lists). Serious deployment needs licensed feeds (Factiva, World-Check, LexisNexis); the adapter interface is documented for that.
- **Machine translation introduces error.** The original-language snippet is always the source of truth in the audit log. The English gist is a convenience.
- **Multilingual NER quality varies sharply by language.** See [`docs/quality.md`](docs/quality.md) for expected per-language quality.
- **Cloud LLM mode sends entity names and article text to a third-party API.** Compliance teams with data-residency rules should run in **local mode**, which is the default when no API key is configured.
- **Name matching is probabilistic.** False positives and false negatives are unavoidable; the bucket thresholds in `config.yaml` trade them off and should be tuned per team.
- **MARS is not a substitute for OFAC-licensed screening software** for regulated entities. Use it as a triage tool, not a system of record for compliance decisions.

---

## What it does

Given one subject (person or company) — name, optional DOB, optional country, optional company registration number, optional aliases — MARS:

1. **Generates identity variants** across Latin ↔ Cyrillic ↔ Arabic ↔ Devanagari ↔ CJK scripts, plus nicknames, common misspellings, and surname-order swaps.
2. **Screens against the OFAC SDN list** with phonetic (Double Metaphone) blocking and weighted-signal scoring (name similarity, DOB match, country, alias quality).
3. **Scans multilingual adverse media** (English, Spanish, Hindi, Russian, Arabic, Mandarin) via free sources, with adapter slots for licensed feeds.
4. **Extracts entities and matches them** to the subject — using either a cloud LLM (OpenAI / Anthropic) or a fully local stack (`Davlan/xlm-roberta-ner-hrl` int8 + `ai4bharat/IndicNER` + NLLB-200-distilled-600M via `ctranslate2`).
5. **Scores and buckets** results into High / Medium / Low with per-bucket thresholds defined in YAML.
6. **Presents evidence** per the analyst prototype — original-language snippet with the matched span highlighted, an English gist alongside, source URL, publication date, source tier, and a "why matched" rationale.
7. **Records verdicts** (Confirm / Reject + free-text notes) in an append-only **SHA-256 hash-chained audit log**, with model versions and timestamps.

---

## Architecture (high level)

```mermaid
flowchart LR
    UI[Jinja+HTMX UI] --> API[FastAPI service]
    CLI[mars CLI] --> Pipelines
    API --> Pipelines
    subgraph Pipelines
        V[Variants generator] --> S[Screening: OFAC SDN]
        V --> I[News ingestion: GDELT, RSS]
        I --> N[NLP: NER, translate, gist]
        S --> M[Matching + scoring + buckets]
        N --> M
    end
    M --> DB[(SQLite)]
    M --> AL[(Audit log\nhash-chained)]
    M --> AA[(Article archive)]
    REFRESH[APScheduler\ndaily OFAC refresh] -.-> S
```

See [`docs/architecture.md`](docs/architecture.md) for the full picture.

---

## What works / what's stubbed

| Capability | Status |
|---|---|
| OFAC SDN download + parse + delta detection | **Phase 1** |
| Cross-script name variant generation | **Phase 1** |
| Sanctions screening with bucketed confidence + per-signal breakdown | **Phase 1** |
| Hash-chained append-only audit log | **Phase 1** |
| `mars` CLI (`screen`, `users`, `refresh-sanctions`, `audit verify`, `serve`) | **Phase 1** |
| Basic shared-instance login (argon2 + session cookies) | **Phase 1** |
| Docker Compose one-command run | **Phase 1** |
| GDELT 2.0 + Google News RSS + language-specific RSS adapters | **Phase 2** |
| Pluggable LLM backend (cloud + local) | **Phase 2** |
| News pipeline: NER → match → bucket | **Phase 2** |
| Three-panel HTMX/Tailwind UI matching the analyst prototype | **Phase 2** |
| Confirm/Reject verdicts + audit chain | **Phase 2** |
| Case export (PDF / CSV / JSON) | **Phase 3** |
| Daily scheduled OFAC refresh with UI delta banner | **Phase 3** |
| `mars fairness-report` per-language metrics | **Phase 3** |
| Full deployment docs + threshold-tuning guide + analyst handbook | **Phase 3** |
| **Sanctions lists beyond OFAC SDN (UN/EU/UK/Interpol/India)** | **NOT in v1** — adapter interface ready |
| **Licensed news feeds (Factiva/World-Check/LexisNexis)** | **NOT in v1** — adapter interface ready |
| **Postgres / OpenSearch backend** | **NOT in v1** — migration documented |
| **Multi-tenant RBAC** | **NOT in v1** — single shared instance |
| **Continuous re-screening** | **NOT in v1** — manual run only |

---

## Quick start (Phase 1)

> Requires: Docker + Docker Compose. No Python install needed.

```bash
git clone https://github.com/hridiculously/mars.git
cd mars
cp config.example.yaml config.yaml
# Edit config.yaml — at minimum, fill in sanctions.ofac_sdn_url (see docs/deployment.md)
docker compose up -d

# Create your first analyst account
docker compose exec mars mars users add analyst1

# Pull the OFAC SDN list
docker compose exec mars mars refresh-sanctions

# Screen a subject
docker compose exec mars mars screen --name "Some Person" --dob 1980-01-01 --country IR

# Verify the audit chain
docker compose exec mars mars audit verify
```

UI on `http://localhost:8000` from **Phase 2 onwards**.

### Local (without Docker)

```bash
python3.11 -m venv .venv
source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
# System libs for PyICU: apt-get install libicu-dev pkg-config  (Linux)
#                       brew install icu4c                        (macOS)
#                       see docs/deployment.md                    (Windows)
alembic upgrade head
mars users add analyst1
mars refresh-sanctions
mars screen --name "Some Person"
```

---

## Configuration

A single `config.yaml` controls everything: thresholds, score weights, source lists, languages, LLM backend, bucket boundaries. See [`config.example.yaml`](config.example.yaml) for the full schema with comments.

**LLM backend.** Set `llm.backend: openai` (or `anthropic`) and the appropriate env var (`OPENAI_API_KEY` / `ANTHROPIC_API_KEY`). If no key is found at startup, MARS **auto-falls back to local mode** and logs an INFO line; nothing else changes.

**Bucket thresholds.** Defaults are `High ≥ 0.85`, `Medium 0.60–0.85`, `Low 0.30–0.60`, below `0.30` dropped. Tune in `config.yaml` and re-run `mars fairness-report` to measure the impact. See [`docs/threshold-tuning.md`](docs/threshold-tuning.md).

---

## Development

```bash
pip install -e ".[dev]"
pre-commit install
pytest                              # all tests
pytest -m "not slow"                # fast tests only
ruff check . && ruff format --check .
mypy mars
```

Coverage gate: ≥70% on `mars/matching/`, `mars/screening/`, `mars/audit/`. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

---

## Phase plan

The full plan lives at `~/.claude/plans/i-want-to-build-functional-pancake.md` (referenced as the project's contract during development).

| Phase | Theme | Acceptance gate |
|---|---|---|
| **1** | Foundation: OFAC SDN screening + variants + audit log + CLI + auth | `docker compose up`, `mars screen` against a known-SDN entity bucketed as High; clean name → no Med/High; `mars audit verify` OK |
| **2** | Adverse media + analyst UI | Subject with known adverse media → at least one Tier-2+ hit in High bucket; click-through to highlighted evidence; Confirm advances; audit chain extends |
| **3** | Polish, export, fairness | Full case → PDF export; week-later `mars audit verify` still OK; `mars fairness-report` produces per-language precision/recall |

---

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). New sanctions list adapters welcome — there's a walkthrough at [`docs/adding-a-sanctions-list.md`](docs/adding-a-sanctions-list.md).

---

## License

MIT. See [`LICENSE`](LICENSE).

---

## Disclaimer

MARS is provided "AS IS" without warranty of any kind. It is a triage tool for KYC/AML analysts and **must not** be used as a sole basis for compliance, sanctions, or legal decisions. Regulated entities should use OFAC-licensed screening software in addition.
