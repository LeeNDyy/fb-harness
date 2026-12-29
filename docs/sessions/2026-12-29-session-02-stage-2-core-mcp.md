# Session 02 — Stage 2 Implementation (DB Core, Guardrails, Linter & MCP Server)

- **Date:** 2026-12-29
- **Branch:** `main`
- **Goal:** Record target open-weight model (`Qwen/Qwen3.8-27B-FP8`), implement the full Stage 2 core, and verify against live Firebird 5.0.4.
- **Tickets Closed:** `T2.1`, `T2.2`, `T2.3`, `T2.4`, `T2.5`, `T2.6` (`DONE`).

---

## Completed Work

1. **Evaluation notes:** created `docs/eval-notes.md` recording open-weight `Qwen/Qwen3.8-27B-FP8` and its `guided` profile alignment.
2. **Native Firebird 5.0.4 client in `Dockerfile.dev`:** copied `libfbclient.so.5.0.4` directly from `firebirdsql/firebird:5` (+ `libtommath1`) so `firebird.lib.monitor.Monitor(con)` natively handles Firebird 5 `TIMESTAMP WITH TIME ZONE` (with a fallback SQL query retained in `db.py`).
3. **Core modules implemented:**
   - `src/fb_harness/guardrails.py` (`T2.3`): `sqlparse`-based `validate_readonly_select()`, `is_dev_rollback_ddl()`, `validate_write_sql()`, `ConfirmationStore` (`.fb-harness-pending.json`, SHA-256 token, 5-min TTL), `mask_rows()`, and `append_audit_log()` (`audit.jsonl`).
   - `src/fb_harness/linter.py` (`T2.4`): 10 token-based static lint rules (`FB001`–`FB010`).
   - `src/fb_harness/db.py` (`T2.1`): `READONLY_TPB`, `SET STATEMENT TIMEOUT`, `PREPARE` + `plan` / `explained_plan` + `NATURAL` detection, `dev` DDL rollback in `finally`, `sample_query()` with PII masking and `MON$IO_STATS`/`MON$RECORD_STATS` deltas, `get_health_snapshot()`, and two-phase `apply_sql()`.
   - `src/fb_harness/metadata.py` (`T2.2`): `get_db_info()`, `search_objects()`, `get_table_schema()`, `get_object_source()`, and bidirectional `get_dependencies()` over `firebird.lib.schema`.
   - `src/fb_harness/mcp_server.py` (`T2.5`): built on `MCPServer` (`mcp==2.4.1`), registering 8 read/dev `fb_*` tools + 9th `fb_apply_sql` in `write` mode, supporting `stdio` and `streamable-http` (`/mcp` & `/health`).
4. **Tests (`T2.6`):** `test_linter.py`, `test_guardrails.py`, `test_metadata_integration.py`, `test_mcp_tools.py`.

## Engineering Notes
- In `mcp 2.x`, `FastMCP` was renamed to `MCPServer` (`from mcp.server.mcpserver import MCPServer`).
- In `firebird-lib==2.1.0`, boolean flags on schema/monitor objects are methods (`()`), except `Trigger.active` and `Procedure.proc_type`.
- Firebird parses `SELECT ... LIMIT 5` as table alias `LIMIT` (`Token unknown - 5`); propagating linter hint `FB001` into `error.hint` makes errors immediately actionable.

## Verification
- `uv run pytest`: **31 passed in 1.67s**
- `uv run ruff check`: **All checks passed!**
