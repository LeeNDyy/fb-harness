# Architecture of `firebird-agent-harness`

## Why a Harness Instead of "Just an MCP Server"

Most LLMs are trained heavily on PostgreSQL and MySQL, so when working with Firebird 5.0 / Red Database 5 they repeatedly hit 4 failure classes:
1. **Dialect hallucinations** (`LIMIT`, `ILIKE`, `IFNULL`, `STRING_AGG`, `NOW()`, `SERIAL`, `CREATE OR ALTER PACKAGE BODY`).
2. **Schema hallucinations** in large legacy databases (`REF_*`, `DOC_*`, `REG_*`, `CHAR(N)` trailing-space padding, hidden triggers).
3. **PSQL mistakes** (missing `SUSPEND`, wrong procedure parameter types, deprecated `WHEN SQLCODE`).
4. **Performance regressions** (`NATURAL` full-table scans on large fact tables).

A raw MCP server exposing 30–120 tools is not enough: on local and open-weight models (such as `Qwen/Qwen3.8-27B-FP8` in RedCode), a bloated tool list causes *context rot* and degraded tool selection.

## AAA Principle (Analyst -> Actor -> Auditor) & Token Budget

`firebird-agent-harness` separates concerns into three roles:
- **Analyst (LLM agent):** inspects only the needed slice of schema and drafts SQL/PSQL.
- **Actor (`mcp_server.py` + `cli.py` + `db.py`):** exposes exactly **8 compact read/dev tools** (plus a 9th `fb_apply_sql` only in `write` mode), built directly on the official Firebird Python stack (`firebird-driver` + `firebird.lib.schema` + `firebird.lib.monitor`).
- **Auditor (`linter.py` + `PREPARE`/`EXPLAIN PLAN` + `MON$IO_STATS` + `evals/`):** deterministically validates syntax, execution plans, real page/record I/O cost, and safety guardrails.

## Component Map

```text
src/fb_harness/
├── config.py        # HarnessSettings, restricted/dev/write modes, FB_CLIENT_LIBRARY
├── db.py            # READ ONLY TPB, SET STATEMENT TIMEOUT, PREPARE/EXPLAIN, MON$IO_STATS, Monitor
├── metadata.py      # Introspection over firebird.lib.schema (incl. partial/expression indexes) + RDB$DEPENDENCIES
├── guardrails.py    # sqlparse tokenization, read-only/write checks, confirm_token, PII masking, audit.jsonl
├── linter.py        # Static Firebird 5.0 / PSQL linter (FB001–FB010)
├── mcp_server.py    # MCPServer (mcp 2.x): 8+1 fb_* tools, stdio and streamable-http (/mcp + /health)
├── installer.py     # Non-destructive init/uninstall (project/user scope, minimal/guided profile, tomlkit)
└── cli.py           # Full CLI mirror of all 9 tools with --json + init, uninstall, mcp, seed, eval, report
```

## 8+1 Tools (Shared Core for MCP & `--json` CLI)

| # | MCP Tool | CLI Mirror | Purpose |
|---|---|---|---|
| 1 | `fb_get_db_info` | `fb-harness info --json` | Firebird version, ODS, dialect, charset, page size, object counts |
| 2 | `fb_search_objects` | `fb-harness search <q> --json` | Search objects by name (prioritized) and `RDB$DESCRIPTION` |
| 3 | `fb_get_table_schema` | `fb-harness schema <table> --json` | Columns, domains, PK, FK, indexes (`RDB$STATISTICS`, `expression_source`, `condition_source`), triggers |
| 4 | `fb_get_object_source` | `fb-harness source <obj> --json` | Source and signature of a procedure, trigger, view, or package (`header` + `body`) |
| 5 | `fb_get_dependencies` | `fb-harness deps <obj> --json` | Bidirectional `RDB$DEPENDENCIES` graph (`depends_on` / `depended_by`) |
| 6 | `fb_validate_and_explain` | `fb-harness check <sql> --json` | Linter + `PREPARE` (or rolled-back DDL in `dev`) + `PLAN` / `EXPLAINED PLAN` + `NATURAL` warnings |
| 7 | `fb_sample_query` | `fb-harness sample "<sql>" --json` | Safe read-only `SELECT` (up to 50 rows), PII masking + `MON$IO_STATS` / `MON$RECORD_STATS` deltas |
| 8 | `fb_get_health_snapshot` | `fb-harness health --json` | `MON$` snapshot: OIT/OAT gap, active sessions, top-5 transactions and statements |
| 9 | `fb_apply_sql` *(`write` only)* | `fb-harness apply <sql> [--confirm <tok>]` | Two-phase `dry_run` -> `confirm_token` write + `FB_MAX_AFFECTED_ROWS` guard + `audit.jsonl` |

## Why `firebird-driver` + `firebird-lib` (Reuse-First)
- Uses `firebird.lib.schema.Schema` instead of hand-parsing `RDB$FIELD_TYPE` / `RDB$FIELD_SCALE`.
- Uses `firebird.lib.monitor.Monitor` (with an automatic fallback to explicit `MON$` columns when running against an older system `libfbclient`).
- Uses `sqlparse` for SQL tokenization in `guardrails.py` and `linter.py`, and `tomlkit` for comment-preserving `config.toml` edits.
