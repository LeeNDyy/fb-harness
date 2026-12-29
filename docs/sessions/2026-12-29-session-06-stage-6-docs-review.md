# Session 06 — Documentation Restructure, CLI Ergonomics & Final Review (`codex-review`)

- **Date:** 2026-12-29
- **Branch:** `main`
- **Goal:** Move `TZ.md` into `docs/TZ.md`, author concise `README.md`, detailed `docs/guide/*`, and root `BENCHMARKS.md`, improve `fb-harness init` ergonomics (`redcode`, `claude`, `codex`, `grok`), and run 2 rounds of security & code review via `codex-review` (`gpt-6.2-sol`).
- **Tickets Closed:** `T6.1`, `T6.2` (`DONE`).

---

## Completed Work

1. **Documentation & Navigation (`T6.1`):** moved `TZ.md` to `docs/TZ.md`, created concise `README.md`, root `BENCHMARKS.md`, and `docs/guide/*` (`local-dev-stand.md`, `architecture.md`, `security-and-modes.md`, `installation-and-agents.md`, `skills-and-linter.md`, `evals-and-stand.md`).
2. **CLI Ergonomics & Agent Targets:** removed `cursor`, renamed `claude-code` -> `claude`, added `grok` (`.grok/config.toml` / `~/.grok/config.toml` via `tomlkit`), added positional target + `-g`, `-n`, `-p` short flags with smart profile defaults (`guided` for `redcode`/`all`, `minimal` for `claude`/`codex`/`grok`).
3. **Two Rounds of `codex-review` (`gpt-6.2-sol`, `T6.2`):**
   - `guardrails.py`: blocked `NEXT VALUE FOR`, `GEN_ID`, `RDB$SET_CONTEXT` in read-only SELECTs; bound `confirm_token` to `(dsn, normalized_sql)`; added cross-process file locking (`fcntl.flock` / `msvcrt.locking`).
   - `db.py`: fail-closed active DDL trigger check (`BIN_AND(RDB$TRIGGER_TYPE, 16384)=16384`) before DDL rollback compile; alias + source-column (`_out_desc[i].field`) PII masking; `max(rowcount, MON$RECORD_STATS delta)` check in `apply_sql`; non-fatal post-commit `audit_warning`; UTF-8-safe `BlobReader` streaming.
   - `installer.py`: `.fb-harness-managed` + `MANAGED_SKILL_NAMES` removal guard; shared-target preservation on `uninstall`; preserved leading Markdown indentation when removing marker blocks.
   - `docker-compose.yml`, `pyproject.toml`, `cli.py`, `metadata.py`, `evals/`: loopback `127.0.0.1` port binding; pinned `mcp>=2.0.0,<3.0.0`; `ENAMETOOLONG` protection; case-sensitive quoted Firebird identifier lookup; full seed completeness check; strict truncation and `report.failures` handling in `evals/runner.py`.
4. **Two Firebird Engine-Level Trade-Offs (reviewed & accepted):** selectable procedures invoking generators inside `READ ONLY` transactions (mitigated by recommending RO replicas / `SELECT`-only DB users), and `prepare_only_ddl` warning when active DDL triggers exist.

## Verification
- `uv run pytest`: **46 passed in 4.09s**
- `uv run ruff check`: **All checks passed!**
