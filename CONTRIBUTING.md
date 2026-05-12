# Contributing to MARS

Thanks for your interest. MARS is a real tool used (or intended to be used) by compliance teams — that constrains how we accept changes. Please read this before opening a PR.

## Ground rules

1. **Honest scope.** If a change adds a capability that's only partially working, mark it in the README's "What works / what's stubbed" table as such. We'd rather ship a clearly-labelled stub than an implied promise.
2. **Audit log immutability.** Anything that touches `mars/audit/` requires extra review. The hash chain is the regulator value-prop; if it can break silently, the project loses its point.
3. **Probabilistic matching → reproducible tests.** Matching and scoring changes must come with a unit test that pins the new behaviour on a real-or-synthetic example. Don't change weights / thresholds without showing the impact on the fairness fixture.
4. **No fabricated endpoints.** If you need to use an external URL or API schema, verify it via a live fetch first. Code review will reject "trust me" URLs.
5. **Local mode must keep working.** Local-mode CI runs on every PR. If your change increases the Docker image past ~2.5 GB or breaks airgap operation, it needs a design discussion first.

## Development setup

```bash
git clone https://github.com/hridiculously/mars.git
cd mars
python3.11 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev,cloud,local]"
pre-commit install
```

System dependencies:

- **Linux**: `apt-get install libicu-dev pkg-config build-essential`
- **macOS**: `brew install icu4c pkg-config` (and follow the cellar/PKG_CONFIG_PATH hints)
- **Windows**: pre-built PyICU wheels via Christoph Gohlke (see `docs/deployment.md`)

## Testing

```bash
pytest                                # all tests
pytest -m "not slow"                  # fast suite (default in pre-commit)
pytest --cov=mars --cov-report=term-missing
pytest -m e2e                         # browser-based; requires playwright install
```

**Coverage gate**: ≥70% on `mars/matching/`, `mars/screening/`, `mars/audit/`. CI enforces this on every PR.

## Code style

- `ruff format` for formatting (Black-compatible).
- `ruff check` for linting.
- `mypy --strict` for type checking (excluding `alembic/versions/`).
- All three run in `pre-commit` and CI.

## Commit messages

Conventional commits preferred:
- `feat(screening): support EU consolidated list`
- `fix(audit): hash chain verification skips empty payloads`
- `docs(threshold-tuning): document weight sum invariant`
- `test(variants): cover Devanagari surname-first order`

## Pull requests

- Open against `main`. Squash-merge is the default.
- Reference the issue if there is one.
- Update the "What works / what's stubbed" table in the README if your change moves any line.
- Update `docs/quality.md` if your change affects per-language quality.
- If you change scoring weights or thresholds, paste the before/after of `mars fairness-report` in the PR description.

## Adding a new sanctions list

See [`docs/adding-a-sanctions-list.md`](docs/adding-a-sanctions-list.md) — the `SanctionsList` Protocol is designed for this. Roughly: implement `refresh()` and `screen()`, add an entry in `config.example.yaml`, and contribute test fixtures (a small snapshot file in `tests/fixtures/`).

## Adding a new news adapter

Similar pattern with the `NewsAdapter` Protocol. Licensed-feed adapters (Factiva, World-Check, LexisNexis) are welcome but their credential handling must be reviewed for secret hygiene before merge.

## Security

Please do not open public issues for security concerns. Email the maintainers privately (see `SECURITY.md` once published).
