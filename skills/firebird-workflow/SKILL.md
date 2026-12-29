---
name: firebird-workflow
description: Main operating protocol for Firebird 5.0 / Red Database 5 tasks using fb-harness MCP tools or CLI --json mirror. Always follow this workflow before writing SQL, PSQL, or schema changes.
---

# Firebird Agent Workflow (`fb-harness`)

Follow this strict loop on every Firebird / Red Database task (`.fdb`, `.sql`, PSQL, query optimization, impact analysis, `RDB$`/`MON$` diagnostics).

## Core Principles

1. **Never guess schema names.** Legacy Firebird databases frequently use prefixed names (`REF_*`, `DOC_*`, `REG_*`, `SYS_*`), domains, and `CHAR(N)` codes. Always inspect metadata first.
2. **Never answer with unverified SQL.** Every generated query or PSQL unit must pass `fb_validate_and_explain` (or `fb-harness check`) before replying.
3. **Stay read-only by default.** Only use `fb_apply_sql` / `fb-harness apply` when the user explicitly requests a database mutation AND `write` mode is enabled (`FB_ACCESS_MODE=write` + `FB_ALLOW_WRITE=true`).

## Step-by-Step Protocol

### Step 1 — Discover Real Metadata
- Call `fb_get_db_info` once if you do not yet know the Firebird version, ODS, dialect, or charset.
- Call `fb_search_objects(query, object_types=...)` to find candidate tables, views, procedures, triggers, packages, or generators by name or `RDB$DESCRIPTION`.
- Call `fb_get_table_schema(table_name)` for every table or view you plan to query. Pay close attention to:
  - `columns` (exact SQL types, `CHAR(N)` lengths, `domain`, `nullable`, `description`);
  - `primary_key` and `foreign_keys`;
  - `indexes` (`columns`, `expression_source`, `condition_source` for Firebird 5.0 partial indexes, and `statistics` selectivity);
  - `triggers` (hidden business logic or side effects!).

### Step 2 — Inspect Legacy Logic & Impact Before Editing
- When debugging unexpected values or planning any schema/PSQL refactor:
  - Call `fb_get_dependencies(object_name)` to see both `depends_on` and `depended_by`.
  - Call `fb_get_object_source(object_name, object_type=...)` to read the real body of triggers, procedures, views, or packages (`header_source` + `body_source`).
- Check for hidden trigger side effects (e.g., automatic total recalculations, audit logging, `RDB$GET_CONTEXT` bypass flags, or validation exceptions).

### Step 3 — Sample Data Only When Needed
- If status codes, enum values, `CHAR` trailing spaces, or date ranges are ambiguous, run a targeted `fb_sample_query(sql, limit=10)`.
- `fb_sample_query` enforces `READ ONLY`, statement timeout, max 50 rows, PII column masking (`***MASKED***`), and returns real `MON$IO_STATS` / `MON$RECORD_STATS` deltas.

### Step 4 — Verify via `PREPARE` + `EXPLAIN PLAN` (Mandatory Loop)
- Run every candidate query through `fb_validate_and_explain(sql)` (CLI: `fb-harness check <file|-> --json`).
- Inspect:
  1. `ok`: if `false`, read `error.message`, `error.hint`, and `lint_warnings`, fix the SQL, and retry.
  2. `warnings`: if a high-volume table shows a `NATURAL` (`Full Scan`) warning, check `fb_get_table_schema` indexes and rewrite the query (see `firebird-performance`).
  3. `lint_warnings`: resolve all `error`-level dialect issues (`FB001`–`FB010`) and review `warning`-level PSQL/performance hints.
- Repeat up to **3 iterations** until `ok == true`, zero lint errors, and an index-backed execution plan is achieved.

### Step 5 — Diagnose Health or Apply Changes (Only If Requested)
- For slowdowns, lockups, or GC lag, call `fb_get_health_snapshot()` to inspect `OIT`, `OAT`, `oat_oit_gap`, active attachments, and top-5 active queries/transactions.
- For mutations in `write` mode, always use two-phase confirmation:
  1. Call `fb_apply_sql(sql, dry_run=True)` -> review warnings and obtain `confirm_token`.
  2. Show the planned change and call `fb_apply_sql(sql, dry_run=False, confirm_token=...)` only when confirmed.

## Tool Cheat-Sheet (MCP <-> CLI `--json`)

| Purpose | MCP Tool | CLI Equivalent |
|---|---|---|
| DB version, ODS, counts | `fb_get_db_info` | `fb-harness info --json` |
| Find objects by name/comment | `fb_search_objects` | `fb-harness search <q> --json` |
| Columns, FKs, indexes, stats | `fb_get_table_schema` | `fb-harness schema <table> --json` |
| Read PSQL / view / package | `fb_get_object_source` | `fb-harness source <obj> --json` |
| Bidirectional impact graph | `fb_get_dependencies` | `fb-harness deps <obj> --json` |
| Lint + `PREPARE` + `EXPLAIN` | `fb_validate_and_explain` | `fb-harness check <sql> --json` |
| Safe `SELECT` + `MON$` I/O | `fb_sample_query` | `fb-harness sample "<sql>" --json` |
| `MON$` OIT/OAT health | `fb_get_health_snapshot` | `fb-harness health --json` |
| Two-phase DML/DDL (`write`) | `fb_apply_sql` | `fb-harness apply <sql> [--confirm <tok>]` |
