# Session 03 — Official Firebird 5.0 Audit & Stage 3 Implementation

- **Date:** 2026-12-29
- **Branch:** `main`
- **Goal:** Audit implementation against official Firebird 5.0 docs, add `condition_source` for partial indexes, and implement Stage 3 (non-destructive installer, full `--json` CLI mirror, `AGENTS.md`, integration guides).
- **Tickets Closed:** `T3.1`, `T3.2`, `T3.3` (`DONE`).

---

## Completed Work

1. **Official Firebird 5.0 Reference:** created `docs/firebird-5-official-reference.md` and added `condition_source` (`idx.condition`) for Firebird 5.0 partial indexes in `metadata.py`.
2. **Non-destructive Installer (`src/fb_harness/installer.py`, `T3.1`):**
   - Supports `init` / `uninstall`, `--scope project|user`, `--profile minimal|guided`, `--dry-run`, `--force`.
   - Skill isolation via managed list + `.fb-harness-managed` marker; never touches unrelated user skills.
   - Marker-bounded `AGENTS.md` / `CLAUDE.md` updates; surgical JSON/TOML (`tomlkit`) MCP merges with `.fb-harness.bak` backups.
   - RedCode slash commands (`fb-check.md`, `fb-health.md`, `fb-explain.md`) and `redcode reload` hint.
   - Covered by `tests/test_installer.py`.
3. **Full CLI Mirror (`src/fb_harness/cli.py`, `T3.2`):**
   - All 9 MCP operations mirrored with `--json`: `info`, `search`, `schema`, `source`, `deps`, `check`, `sample`, `health`, `apply`, plus `init`, `uninstall`, `mcp`, `seed`, `smoke`, `version`.
   - Covered by `tests/test_cli.py`.
4. **Integration docs (`T3.3`):** `AGENTS.md`, `integrations/redcode/README.md`, `integrations/hooks/README.md`.

## Verification
- `uv run pytest`: **37 passed in 2.03s**
- `uv run ruff check`: **All checks passed!**
