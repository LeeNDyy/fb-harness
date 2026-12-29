# Security & Access Modes (`restricted` / `dev` / `write`)

Security in `firebird-agent-harness` is enforced across three layers — driver transactions, SQL tokenization, and explicit write confirmation — making the default configuration safe even against a read-only replica.

## 1. Three Explicit Access Modes (`FB_ACCESS_MODE` / `--access-mode`)

| Mode | Default | Read & `PREPARE` | DDL/PSQL Compile Check (`ROLLBACK`) | Writes (`fb_apply_sql`) |
|---|:---:|:---:|:---:|:---:|
| **`restricted`** | Yes | `READ ONLY` TPB | Blocked | Not registered in MCP; explicit denial |
| **`dev`** | No | `READ ONLY` TPB | Allowed (`ROLLBACK` in `finally`) | Not registered in MCP; explicit denial |
| **`write`** *(+ `FB_ALLOW_WRITE=true`)* | No | `READ ONLY` TPB | Allowed (`ROLLBACK` in `finally`) | Allowed only via two-phase confirmation |

### Firebird Engine-Level TPB Protection
Every read, metadata introspection, and `fb_sample_query` call runs inside an explicit Firebird transaction parameter block:
- `TraAccessMode.READ`
- `Isolation.READ_COMMITTED_READ_CONSISTENCY`

Even if a static check were somehow bypassed, the Firebird engine itself rejects write operations at the transaction layer.

## 2. Static Guardrails (`sqlparse`)

Token-level parsing via `sqlparse` strips comments (`--`, `/* */`) and string literals (`'...'`), preventing both false positives and comment-smuggling bypasses:
- **In `fb_sample_query` (`validate_readonly_select`):** allows only a single `SELECT` or `WITH ... SELECT`; blocks multi-statement `;` batches, DML/DDL (`INSERT`, `UPDATE`, `DELETE`, `MERGE`, `EXECUTE`, `CREATE`, `ALTER`, `DROP`, `GRANT`, `REVOKE`, `SET`), sequence-advancing/state-mutating calls (`NEXT VALUE FOR`, `GEN_ID`, `RDB$SET_CONTEXT`), and locking clauses (`FOR UPDATE`, `WITH LOCK`).
- **In `fb_apply_sql` (`validate_write_sql`):** even in `write` mode, permanently blocks `DROP DATABASE`, multi-statement batches, and `DELETE` / `UPDATE` without a top-level `WHERE` clause (unless `--allow-unfiltered-dml` is explicitly passed).

## 3. Two-Phase Writes (`dry_run` -> `confirm_token`) & Audit Log

Enabling writes requires **dual opt-in**:
```env
FB_ACCESS_MODE=write
FB_ALLOW_WRITE=true
```

Applying changes always runs in two phases:
1. **Phase 1 (`dry_run=True`, default):** runs guardrails, static linter, and `PREPARE` (or rolled-back DDL compile), returning warnings and a single-use `confirm_token` (SHA-256 bound to `(dsn, normalized_sql)`, 5-minute TTL, persisted with file locking in `.fb-harness-pending.json` so it works identically across MCP and CLI `fb-harness apply`).
2. **Phase 2 (`dry_run=False` + `confirm_token` / `--confirm <token>`):** verifies `(dsn, sql)` match, consumes the token, executes with `SET STATEMENT TIMEOUT`, verifies `max(rowcount, MON$RECORD_STATS delta) <= FB_MAX_AFFECTED_ROWS` (default `100`; automatically issues **`ROLLBACK`** on overflow), and appends a structured JSON entry to `audit.jsonl`.

## 4. Resource Caps & PII Masking

- **Timeout:** `FB_STATEMENT_TIMEOUT_SEC` (default `5` s) enforced via Firebird 4+/5+ `SET STATEMENT TIMEOUT`.
- **Row & cell limits:** `fb_sample_query` caps results at 50 rows (default 20) and truncates long strings/BLOBs at 500 characters.
- **PII column masking:** `FB_MASK_COLUMN_PATTERNS` (default `(?i)(pass|pwd|secret|token|hash|passport|snils|inn|card_num)`) checks both output aliases and underlying source column names (`statement._out_desc[i].field`) and replaces matching values (e.g. `INN`, `API_TOKEN_HASH`) with `"***MASKED***"`.

## 5. Environment Variables (`rdb-mcp-server` compatible)

See full template in [`.env.example`](../../.env.example):
- `FIREBIRD_HOST`, `FIREBIRD_PORT` (`3050`), `FIREBIRD_DATABASE`, `FIREBIRD_USER`, `FIREBIRD_PASSWORD`, `FIREBIRD_CHARSET` (`UTF8`)
- `FB_CLIENT_LIBRARY` (optional path to `libfbclient.so` / `libfbclient.dylib` / `fbclient.dll`)
- `FB_ACCESS_MODE`, `FB_ALLOW_WRITE`, `FB_STATEMENT_TIMEOUT_SEC`, `FB_MAX_AFFECTED_ROWS`, `FB_MASK_COLUMN_PATTERNS`
