# `firebird-agent-harness` — Agent Instructions

This repository develops `firebird-agent-harness`, an open-source MCP/CLI harness,
Firebird 5.0 / Red Database 5 skill pack, static SQL/PSQL linter, and `pydantic-evals`
benchmark suite.

- Branch workflow: work in `main`, keep session notes and ticket statuses up to date in `docs/`.
- Never enable `write` mode (`FB_ACCESS_MODE=write` + `FB_ALLOW_WRITE=true`) against production DBs.

<!-- fb-harness:start profile=guided -->
## Firebird Database Rules (`fb-harness`)
When working with Firebird / Red Database (`.fdb`, `.sql`, PSQL, query plans, `RDB$`/`MON$`):
- Do NOT guess table/column names or scan unrelated project files for DB schema.
- Follow Firebird 5.0 dialect (`FIRST/SKIP` or `OFFSET...FETCH` instead of `LIMIT`, `CONTAINING` instead of `ILIKE`, `COALESCE` instead of `IFNULL`, `LIST()` instead of `STRING_AGG`).
- Workflow:
  1. Discover objects via `fb_search_objects` / `fb_get_table_schema` (or `fb-harness search` / `schema --json`).
  2. Read procedures/triggers/dependencies via `fb_get_object_source` and `fb_get_dependencies` before editing legacy logic.
  3. Always verify generated SQL/PSQL via `fb_validate_and_explain` (or `fb-harness check`); fix `PREPARE` errors and unintended `NATURAL` scans (max 3 retries).
  4. Use `fb_sample_query` (read-only, max 20 rows) only when status codes/data formats are unclear.
  5. Never modify DB data unless explicitly asked AND `write` mode (`fb_apply_sql` with `dry_run` confirmation) is enabled.
<!-- fb-harness:end -->
