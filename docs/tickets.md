# Ticket Tracker — `firebird-agent-harness`

Requirements source: [`./TZ.md`](./TZ.md) (`main` branch).

## Status Legend
- `TODO` — planned
- `IN_PROGRESS` — in progress
- `READY_FOR_TEST` — implementation complete, awaiting live test
- `DONE` — implemented and verified

---

## Stage 1. Core Infrastructure & Testbed

| ID | Ticket | Status | Artifacts / Files | Session |
|---|---|---|---|---|
| `T1.1` | Initialize Python project (`pyproject.toml`, `uv`, Python 3.12, `hatchling` + bundled `skills/`, `ruff`, `pytest`, `.env.example`, `.gitignore`) | `DONE` | `pyproject.toml`, `.python-version`, `.env.example`, `.gitignore`, `skills/.gitkeep` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.2` | Firebird 5.0 Docker stand + dev container with native `libfbclient` (`docker-compose.yml`, `Dockerfile.dev`) | `DONE` | `docker-compose.yml`, `Dockerfile.dev` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.3` | Realistic mini-ERP schema (`evals/schema.sql`) and deterministic seeder (`evals/seed_db.py`) with 140k+ rows + `SET STATISTICS` | `DONE` | `evals/schema.sql`, `evals/seed_db.py`, `evals/__init__.py` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.4` | Package skeleton (`config.py`, CLI `fb-harness seed` / `smoke`) and live connection smoke tests (`firebird-driver` + `firebird-lib`) | `DONE` | `src/fb_harness/__init__.py`, `src/fb_harness/config.py`, `src/fb_harness/cli.py`, `tests/test_smoke_stage1.py` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.5` | Create `docs/` knowledge base for session logs and ticket tracking | `DONE` | `docs/README.md`, `docs/tickets.md`, `docs/sessions/2026-12-29-session-01-stage-1-infra.md` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |

---

## Stage 2. DB Core, Guardrails, Static Linter & MCP Server

| ID | Ticket | Status | Artifacts / Files | Session |
|---|---|---|---|---|
| `T2.1` | `db.py` (`READ ONLY` TPB, `SET STATEMENT TIMEOUT`, `PREPARE`, `MON$IO_STATS` / `MON$RECORD_STATS` via `firebird.lib.monitor`) | `DONE` | `src/fb_harness/db.py`, `Dockerfile.dev` (native `libfbclient.so.5.0.4`) | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.2` | `metadata.py` over `firebird.lib.schema` + targeted search and `RDB$DEPENDENCIES` | `DONE` | `src/fb_harness/metadata.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.3` | `guardrails.py` (`sqlparse`, `restricted`/`dev`/`write`, `dry_run`/`confirm_token` via `.fb-harness-pending.json`, PII masking, `audit.jsonl`) | `DONE` | `src/fb_harness/guardrails.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.4` | `linter.py` (token-based static linter for Firebird/PSQL antipatterns `FB001`–`FB010`) | `DONE` | `src/fb_harness/linter.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.5` | `mcp_server.py` (`MCPServer` / `mcp 2.x`: 8 read/dev `fb_*` tools + 9th `fb_apply_sql`, `stdio` + `streamable-http` `/mcp` & `/health`) | `DONE` | `src/fb_harness/mcp_server.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.6` | Unit and integration tests for Stage 2 | `DONE` | `tests/test_linter.py`, `tests/test_guardrails.py`, `tests/test_metadata_integration.py`, `tests/test_mcp_tools.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |

---

## Stage 3. CLI Mirror, Installer (`init`/`uninstall`) & Integrations

| ID | Ticket | Status | Artifacts / Files | Session |
|---|---|---|---|---|
| `T3.1` | `installer.py` (non-destructive `init`/`uninstall`, `--scope project|user`, `--profile minimal|guided`, `tomlkit`, `.bak`, `AGENTS.md` markers, managed skill guards) | `DONE` | `src/fb_harness/installer.py`, `tests/test_installer.py` | [Session 03](./sessions/2026-12-29-session-03-stage-3-cli-installer.md) |
| `T3.2` | Full CLI mirror of all 9 tools in `cli.py` (`--json`, `check`, `apply`, `mcp`, `init`, `uninstall`) + `condition_source` for Firebird 5.0 partial indexes | `DONE` | `src/fb_harness/cli.py`, `src/fb_harness/metadata.py`, `tests/test_cli.py` | [Session 03](./sessions/2026-12-29-session-03-stage-3-cli-installer.md) |
| `T3.3` | `AGENTS.md`, `integrations/redcode/README.md`, `integrations/hooks/README.md` | `DONE` | `AGENTS.md`, `integrations/redcode/README.md`, `integrations/hooks/README.md` | [Session 03](./sessions/2026-12-29-session-03-stage-3-cli-installer.md) |

---

## Stage 4. Agent Skills Pack (`skills/firebird-*`)

| ID | Ticket | Status | Artifacts / Files | Session |
|---|---|---|---|---|
| `T4.1` | Author 4 operational skills + domain glossary template (Token Budget <= 250 lines/file), verify wheel packaging and live Firebird 5.0.4 SQL/PSQL validation | `DONE` | `skills/firebird-*/SKILL.md`, `tests/test_skills.py` | [Session 04](./sessions/2026-12-29-session-04-stage-4-skills.md) |

---

## Stage 5. Eval Harness (`pydantic-evals`)

| ID | Ticket | Status | Artifacts / Files | Session |
|---|---|---|---|---|
| `T5.1` | 16 benchmark YAML tasks in `evals/tasks/` across all 5 categories with 100% live Firebird 5.0.4 validation of all `reference_sql` | `DONE` | `evals/tasks/01_*.yaml`..`16_*.yaml`, `tests/test_evals.py` | [Session 05](./sessions/2026-12-29-session-05-stage-5-evals.md) |
| `T5.2` | `evals/runner.py` on `pydantic-evals` (5 custom Evaluators, `baseline`/`skills`/`minimal`/`guided`/`reference` modes, trajectories, failure taxonomy), `evals/report.py`, and CLI `eval`/`report` | `DONE` | `evals/runner.py`, `evals/report.py`, `src/fb_harness/cli.py`, `tests/test_evals.py` | [Session 05](./sessions/2026-12-29-session-05-stage-5-evals.md) |
| `T5.3` | Live LLM benchmark runs (`baseline` vs `minimal` / `guided`): `reference` = 100%, `gpt-6.2-sol`, `gpt-6.3-astra`, and `Qwen/Qwen3.8-27B-FP8` (RedCode) measured on Firebird 5.0.4 and published in `BENCHMARKS.md` | `DONE` | `BENCHMARKS.md`, `docs/assets/benchmarks/*.svg`, `evals/results/` | [Session 05](./sessions/2026-12-29-session-05-stage-5-evals.md), [Session 08](./sessions/2026-12-29-session-08-sol-benchmark.md), [Session 09](./sessions/2026-12-29-session-09-astra-benchmark.md), [Session 10](./sessions/2026-12-29-session-10-redcode-qwen-benchmark.md) |

---

## Stage 6. Finalization, Security Review & Documentation

| ID | Ticket | Status | Artifacts / Files | Session |
|---|---|---|---|---|
| `T6.1` | Concise `README.md`, `docs/TZ.md`, detailed `docs/guide/*` (incl. `local-dev-stand.md`), `BENCHMARKS.md` + minimalist SVG charts | `DONE` | `README.md`, `BENCHMARKS.md`, `docs/TZ.md`, `docs/guide/*.md`, `docs/README.md`, `docs/assets/benchmarks/*.svg` | [Session 06](./sessions/2026-12-29-session-06-stage-6-docs-review.md) |
| `T6.2` | Final security & code audit (`codex-review` — 2 rounds on `gpt-6.2-sol`), all technical findings resolved, CLI ergonomics (`claude`, `grok`, `-g`, `-n`, `-p`) | `DONE` | `src/fb_harness/*.py`, `evals/*.py`, `docker-compose.yml`, `pyproject.toml`, `tests/*.py` | [Session 06](./sessions/2026-12-29-session-06-stage-6-docs-review.md) |
