# Contributing

## Dev environment

```bash
git clone git@github.com:trishnadas7897/transcriber.git
cd transcriber
make install          # single .venv, [asr,tts,agent,dev] extras
pre-commit install    # hooks fire on every `git commit`
cp .env.example .env  # then fill in GEMINI_API_KEY etc.
```

Python 3.10–3.12. The `[asr]` extra pulls a generic CPU torch wheel —
for GPU work, follow the CUDA-specific install in
[README.md](README.md#quick-start).

## Day-to-day

| Task | Command |
|---|---|
| Run the stack | `make run` (or `docker compose -f docker/docker-compose.yml up`) |
| Unit tests | `pytest` |
| Integration tests (needs running stack) | `INTEGRATION=1 AUTH_DISABLED=true pytest tests/integration` |
| Lint | `make lint` (or `ruff check .`) |
| Format | `make fmt` (or `ruff format .`) |
| Type check | `mypy app/ scripts/` |
| Regenerate lockfile | `make lock` |
| Add a Postgres migration | drop a new `db/migrations/NNNN_*.sql`, then `python db/migrate.py up` |
| Read the on-call pages | [docs/runbooks/](docs/runbooks/README.md) |

## Pre-commit hooks

Configured in [.pre-commit-config.yaml](.pre-commit-config.yaml):

- **`ruff` + `ruff-format`** — lint + format, auto-fix on save.
- **`black`** — backstop formatter; idempotent against ruff-format
  output but catches a few edge cases ruff doesn't.
- **`mypy`** — type-checks `app/`, `scripts/`, and the benchmark
  loader / migration runner. Tests are excluded (they use dynamic
  patterns that produce noise).
- **`gitleaks`** — refuses to commit anything that looks like a secret.
  This exists specifically because we already had the Gemini key leak
  in `f67f73d` / `d4ee5d4`; never again.
- **Hygiene hooks** — trailing whitespace, EOF newlines, JSON/YAML/TOML
  syntax check, merge-conflict markers, files > 512 KB, private-key
  detection, LF line endings.

To run everything against the whole tree (CI does this too):

```bash
pre-commit run --all-files
```

## Branching + PRs

- Trunk-style. Cut feature branches off `develop`. `main` mirrors what's
  shipped (or what would ship if Phase 1 were live).
- Branch name: `<type>/<short-slug>` — e.g. `feat/silence-gate-adaptive`,
  `fix/run-agent-deadlock`. Skip the slug suffix that names the date
  or your handle; the commit history already has both.
- Keep PRs small. Anything > ~500 lines of diff should be split.
- Commit message convention:
  - First line: `<type>(<scope>): <short imperative>`
    — types: `feat`, `fix`, `chore`, `docs`, `test`, `refactor`, `ci`.
  - Body wrapped to ~80 cols; explain *why*, not *what* the diff
    already shows.
  - Co-author tags are fine (existing commits show the convention).

## What CI enforces

See [.github/workflows/ci.yml](.github/workflows/ci.yml). Every push +
PR runs:

1. `lint` — ruff check + format check, must be clean.
2. `unit-tests` — pytest excluding integration / GPU / Postgres-bound
   tests.
3. `integration-tests` — brings up TTS via `docker-compose.ci.yml`,
   runs `tests/integration` with `AUTH_DISABLED=true`. ASR-bound tests
   skip gracefully (no GPU on the runner).
4. `build-and-push` — builds the `asr` and `tts` images via Buildx with
   GHA cache. Pushes to `ghcr.io/<owner>/transcriber-{asr,tts}` only on
   pushes to `main`/`develop` (PRs build but don't push).

A red build blocks merge.

## Conventions worth knowing

- **Logging** — `from app.logging_config import get_logger; log = get_logger(__name__)`. Use structured key/values, not f-strings. Example:
  ```python
  log.info("tts_synthesis_ok", key_id=..., latency_ms=...)
  ```
  Interactive CLI output (the agent's `👤 You:` / `🤖 Agent:` lines)
  stays as `print()` — it's UX, not telemetry.

- **Metrics** — declare new metrics in `app/metrics.py`. If you reference
  one from a Grafana panel, also add its name to the parametrised list
  in `tests/integration/test_observability.py` so deleting it from the
  code breaks CI before the dashboard goes blank.

- **Database** — Phase 1 SQLite via `app/db.py` (per-process). Phase 2
  Postgres via `app/store/pg.py` with mandatory `tenant_tx(tenant_id)`
  for everything tenant-bound; RLS fails closed if you forget.

- **Secrets** — `.env` is gitignored; `gitleaks` is the second line of
  defence. The plaintext of a `tx_*` API key is shown by
  `scripts/manage_keys.py` once and never recoverable. Don't paste keys
  into PRs, tickets, or chats.

- **Comments** — default to writing none. Explain *why* when the why is
  non-obvious: a workaround for a specific bug, a hidden constraint, a
  surprising invariant. Don't restate what the code does.

- **Dependencies** — pin in `pyproject.toml`. Optional ML / observability
  / store dependencies live in extras (`[asr]`, `[tts]`, `[agent]`,
  `[obs]`, `[bench]`, `[store]`) so a thin install stays thin.

## Where decisions live

- **Phased plan**: [Documentation/HINGLISH_ASR_SAAS_RUNBOOK.md](Documentation/HINGLISH_ASR_SAAS_RUNBOOK.md)
- **Architecture reference**: [Documentation/voice transcription project context.md](Documentation/voice%20transcription%20project%20context.md)
- **API protocol**: [API.md](API.md)
- **Annotation conventions for benchmark data**: [benchmark/data/README.md](benchmark/data/README.md)
- **On-call**: [docs/runbooks/README.md](docs/runbooks/README.md)

If something contradicts itself across these documents, the source of
truth is whichever was edited most recently. File an issue rather than
guess.

## Reporting bugs / security

- **Bugs** — open a GitHub issue with reproduction steps. Include the
  output of `git rev-parse HEAD` and the JSON log lines around the
  failure if you have them.
- **Security** — do NOT open a public issue. Email the project owner
  (currently the only maintainer). A dedicated security contact will
  land when Phase 3 / SOC 2 work begins.
