# Technical Specification: `firebird-agent-harness`

> **Conference Talk Working Title (Firebird Conf 2027, Track 02 — Application Development):**
> *"Firebird Agent Harness: Making Firebird a First-Class Database for AI Coding Agents"*
>
> **Purpose:** Detailed technical specification for the open-source **Firebird Agent Harness** — an end-to-end harness (MCP server + CLI mirror + Agent Skills + static linter + eval suite) enabling safe, accurate AI-agent development on **Firebird 5.0 / Red Database 5**.
> Serves as the practical implementation and benchmark foundation for **Firebird Conf 2027**.

---

## 1. Goal & Core Idea

Modern LLMs know PostgreSQL and MySQL well, but struggle on Firebird:
- hallucinate foreign syntax (`LIMIT`, `ILIKE`, `IFNULL`, `SERIAL`, `AUTO_INCREMENT`);
- guess table and column names in large legacy schemas;
- miss PSQL specifics (`SUSPEND`, `RETURNS`, `EXECUTE BLOCK`, packages, `POST_EVENT`, domains);
- emit queries that trigger `NATURAL` full-table scans on large fact tables.

**Solution (`firebird-agent-harness`)** — an agent-agnostic harness built from 4 layers:
1. **MCP server + CLI mirror** ("eyes and safe compiler"): strictly read-only by default (`restricted`), exposing targeted metadata (`firebird.lib.schema`), procedure/trigger sources, dependencies, live `PREPARE` + `EXPLAIN PLAN`, real I/O cost (`MON$IO_STATS`), and opt-in two-phase writes (`write`).
2. **Agent Skills pack (`skills/firebird-*`) + `AGENTS.md`** ("dialect knowledge"): concise `SKILL.md` guides for Firebird 5.0 / PSQL and two deployment profiles (`minimal` for frontier models, `guided` for open-weight / `redcode`).
3. **Static linter, hooks & non-destructive installer (`fb-harness check` / `init` / `uninstall`)** ("seatbelts"): deterministic SQL/PSQL checks for hooks/CI and safe installation without touching unrelated user skills or configs.
4. **Eval Harness (`evals/`)** ("proving ground"): Docker Firebird 5.0 stand with a realistic mini-ERP database, 16 benchmark tasks, and a `pydantic-evals` runner comparing models across `baseline` / `skills` / `minimal` / `guided`.

**Non-Goals:**
- Do NOT build a custom chat UI or IDE from scratch. Integrate with existing AI coding agents via open protocols (**MCP**, **Agent Skills**, **CLI hooks**).
- `evals/` uses only a minimal headless tool-calling loop (OpenAI-compatible SDK) for reproducible evaluation.

### 1.1. Industry References & Borrowed Patterns

- **Three access modes (`restricted` / `dev` / `write`)** — *inspired by [Crystal DBA `postgres-mcp`](https://github.com/crystaldba/postgres-mcp)*:
  `restricted` (default) is safe even on a read-only replica; `dev` unlocks rolled-back PSQL/DDL compile checks; `write` (dual opt-in) unlocks two-phase `fb_apply_sql` with `dry_run` and `audit.jsonl`.
- **AAA pattern (Analyst -> Actor -> Auditor) & isolated stands** — *from [PostgresAI](https://github.com/postgres-ai/postgresai) and [Database Lab Engine](https://github.com/postgres-ai/database-lab-engine)*:
  the agent proposes SQL (Analyst), the deterministic harness runs it on an isolated stand (Actor), and the linter + plan/IO analyzer delivers an objective verdict (Auditor).
- **Real query I/O cost (`EXPLAIN ANALYZE BUFFERS` equivalent)** — *adapted for Firebird*:
  Firebird `EXPLAIN PLAN` does not report actual page reads, so `sample_query` and `evals` capture before/after deltas of `MON$IO_STATS` (`page_reads`, `page_fetches`) and `MON$RECORD_STATS` (`seq_reads`, `idx_reads`).
- **Strict Token Budget** — *from [Bytebase `DBHub`](https://github.com/bytebase/dbhub) and PostgresAI Skills*:
  compact 8-tool MCP surface, concise JSON payloads, and short `SKILL.md` files (<= 250 lines) so smaller open-weight models (8B–32B) stay sharp without *context rot*.
- **Declarative YAML tools (Post-MVP)** — *from [Google MCP Toolbox](https://mcp-toolbox.dev)*.
- **Trajectories & failure taxonomy in evals** — *from [HarnessSQL](https://github.com/YangHaolin0526/HarnessSQL) and [PGAIBench](https://pgaibench.dev)*.
- **Additional references:** [ClickHouse `mcp-clickhouse`](https://github.com/ClickHouse/mcp-clickhouse), [OpenAI — Harness engineering](https://openai.com/index/harness-engineering-leveraging-codex-in-an-agent-first-world/), [Anthropic — Building effective agents](https://www.anthropic.com/engineering/building-effective-agents).

### 1.2. Firebird Ecosystem Audit & Reuse-First Strategy

| Project | Stack / License | Capabilities | Gaps vs Our Goal |
|---|---|---|---|
| [IBSurgeon/FirebirdConfCalcMCP](https://github.com/IBSurgeon/FirebirdConfCalcMCP) | Go · MIT · v1.0.1 | MCP wrapper for `cc.ib-aid.com` (`firebird.conf` / `databases.conf` generator) | Config-only utility; no SQL/PSQL, schema, plans, or evals |
| [PuroDelphi/mcpFirebird](https://github.com/PuroDelphi/mcpFirebird) | TypeScript · MIT · v2.13.0 | ~32 tools, pooling, `POST_EVENT`, prepare diagnostics | Bare Node.js MCP server; no PSQL skills, static linter, CLI mirror, `MON$IO_STATS`, or eval suite |
| [danieleteti/mcp-firebird](https://github.com/danieleteti/mcp-firebird) | Delphi · PolyForm Internal Use 1.0.0 | Native `fbclient`, `PLAN` analysis, index advice | Non-MIT internal-use license; Delphi stack; MCP-only without skills/CLI hooks/evals |
| [marcelofmatos/mcp-server-firebird](https://github.com/marcelofmatos/mcp-server-firebird) | Python · unlicensed | Basic Python MCP | Legacy `fdb` driver (outdated for Firebird 4/5); no license |
| [lucasgabriel0802/firebird-mcp](https://github.com/lucasgabriel0802/firebird-mcp) | MIT · v0.1.0 | Basic `PLAN` inspection, multi-DB | Early prototype; no skills, linter, or eval suite |

**Reuse / Compose / Build decisions:**
- **REUSE `firebird-driver` (`>=2.1.2`, MIT) + `firebird-lib` (`>=2.1.0`, MIT):** official Firebird Python stack (`firebird.lib.schema` and `firebird.lib.monitor`) instead of hand-decoding `RDB$FIELD_TYPE`/`SCALE`.
- **REUSE `sqlparse` (`>=0.6.1`, BSD-3-Clause):** safe token-level SQL parsing in `guardrails.py` and `linter.py` (live Firebird `PREPARE` remains the authoritative syntax judge).
- **REUSE `pydantic-evals` (`>=2.85.0`, MIT):** `Dataset` / `Case` / custom `Evaluator` framework.
- **REUSE `tomlkit` (`>=0.13.0`, MIT):** comment-preserving TOML merges for Codex / Grok configs.
- **BUILD:** compact `mcp_server.py` + `cli.py`, guardrails + two-phase writes, Firebird 5.0 linter (`FB001`–`FB010`), `skills/firebird-*`, non-destructive `installer.py`, mini-ERP stand, and 16 benchmark tasks.

---

## 2. Technology Stack

- **Language:** Python `>=3.11,<3.14` (Python 3.12 via `.python-version`)
- **Packaging:** `uv` + `pyproject.toml` (`hatchling`, bundling `skills/` inside the wheel)
- **Firebird stack:** `firebird-driver>=2.1.2`, `firebird-lib>=2.1.0`
- **Parsing & config:** `sqlparse>=0.6.1`, `tomlkit>=0.13.0`, `pydantic` v2, `pydantic-settings`
- **MCP server:** official Python `mcp` SDK (`MCPServer` / `mcp>=2.0.0,<3.0.0`, `stdio` + `streamable-http` `/mcp` and `/health`)
- **CLI:** `typer`, `rich`
- **Evals:** `pydantic-evals>=2.85.0`, `openai`, `pyyaml`
- **QA & containerization:** `pytest`, `ruff`, `docker-compose`, `firebirdsql/firebird:5`

### 2.1. Native `libfbclient` Support
- `config.py` supports optional `FB_CLIENT_LIBRARY` (passed to `driver_config.fb_client_library`) and auto-detects macOS `Firebird.framework`.
- `Dockerfile.dev` copies native `libfbclient.so.5.0.4` directly from `firebirdsql/firebird:5` so tests and CLI/MCP run cleanly even without host `Firebird.framework`.

---

## 3. Target Repository Layout

```text
firebird-agent-harness/
├── pyproject.toml
├── README.md
├── BENCHMARKS.md
├── AGENTS.md
├── .env.example
├── docker-compose.yml
├── Dockerfile.dev
├── src/fb_harness/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── metadata.py
│   ├── guardrails.py
│   ├── linter.py
│   ├── mcp_server.py
│   ├── installer.py
│   └── cli.py
├── skills/
│   ├── firebird-workflow/SKILL.md
│   ├── firebird-sql-dialect/SKILL.md
│   ├── firebird-psql-patterns/SKILL.md
│   ├── firebird-performance/SKILL.md
│   └── firebird-domain-glossary-template/SKILL.md
├── integrations/
│   ├── redcode/README.md
│   └── hooks/README.md
├── evals/
│   ├── schema.sql
│   ├── seed_db.py
│   ├── tasks/
│   ├── runner.py
│   └── report.py
├── scripts/
│   └── generate_benchmark_charts.py
├── docs/
│   ├── TZ.md
│   ├── tickets.md
│   ├── guide/
│   ├── assets/benchmarks/
│   └── sessions/
└── tests/
    ├── test_smoke_stage1.py
    ├── test_linter.py
    ├── test_guardrails.py
    ├── test_metadata_integration.py
    ├── test_mcp_tools.py
    ├── test_installer.py
    ├── test_cli.py
    ├── test_skills.py
    └── test_evals.py
```

---

## 4. Detailed Module Requirements

### 4.1. Security & Database Core (`config.py`, `db.py`, `guardrails.py`)
1. **Three access modes (`FB_ACCESS_MODE` / `--access-mode`):**
   - `restricted` *(default)*: `TraAccessMode.READ` + `Isolation.READ_COMMITTED_READ_CONSISTENCY`; static read-only `SELECT` validation (`sqlparse`); DDL rollback compile and write tool disabled.
   - `dev`: enables rolled-back DDL/PSQL compile checks in `fb_validate_and_explain` (guaranteed `ROLLBACK` in `finally`).
   - `write` *(requires both `--access-mode=write` and `FB_ALLOW_WRITE=true`)*: enables `fb_apply_sql` with two-phase `dry_run` -> `confirm_token` (`.fb-harness-pending.json`, 5-minute TTL), `FB_MAX_AFFECTED_ROWS` guard (automatic `ROLLBACK` on overflow), hard blocks (`DROP DATABASE`, unfiltered `DELETE`/`UPDATE`), and structured `audit.jsonl`.
2. **Resource caps & PII masking:** `FB_STATEMENT_TIMEOUT_SEC` (default `5`s via `SET STATEMENT TIMEOUT`), `sample_query` row cap (default 20, max 50) & 500-char cell truncation, regex column masking `FB_MASK_COLUMN_PATTERNS`.
3. **Environment variables (`rdb-mcp-server` compatible):** `FIREBIRD_HOST`, `FIREBIRD_PORT`, `FIREBIRD_DATABASE`, `FIREBIRD_USER`, `FIREBIRD_PASSWORD`, `FIREBIRD_CHARSET`, plus `FB_*` settings.

### 4.2. MCP Server (`mcp_server.py`, `metadata.py`)
Exposes **8 read/dev tools** (`fb_*`) plus a **9th write tool `fb_apply_sql`** (registered only when write mode is enabled):
1. `fb_get_db_info()` — version, ODS, dialect, charset, page size, object counts.
2. `fb_search_objects(query, object_types, limit)` — user object search by name & `RDB$DESCRIPTION`.
3. `fb_get_table_schema(table_name)` — columns, domains, PK, FK, indexes (`RDB$STATISTICS`, `expression_source`, `condition_source`), triggers.
4. `fb_get_object_source(object_name, object_type)` — source & signature for procedures, triggers, views, packages.
5. `fb_get_dependencies(object_name)` — bidirectional `RDB$DEPENDENCIES` graph.
6. `fb_validate_and_explain(sql)` — static lint + live `PREPARE` (or `dev` DDL rollback compile) + `PLAN` / `EXPLAINED PLAN` + `NATURAL` scan warnings.
7. `fb_sample_query(sql, limit)` — read-only `SELECT` + PII masking + `MON$IO_STATS` / `MON$RECORD_STATS` deltas.
8. `fb_get_health_snapshot()` — `MON$` OIT/OAT gap, active sessions, top-5 transactions & queries.
9. `fb_apply_sql(sql, dry_run, confirm_token)` *(write mode only)* — two-phase verified execution + `audit.jsonl`.

### 4.3. Static Linter & CLI Mirror (`linter.py`, `cli.py`)
- Token-based rules `FB001`–`FB010` returning `{code, severity, message, suggestion}`.
- Complete `--json` CLI mirror (`info`, `search`, `schema`, `source`, `deps`, `check`, `sample`, `health`, `apply`) plus `init`, `uninstall`, `mcp`, `seed`, `smoke`, `eval`, `report`.

### 4.4. Agent Skills Pack (`skills/firebird-*`)
5 compact `SKILL.md` files (<= 250 lines each, bundled into the wheel): `firebird-workflow`, `firebird-sql-dialect`, `firebird-psql-patterns`, `firebird-performance`, and `firebird-domain-glossary-template`.

### 4.5. Mini-ERP Testbed & Eval Harness (`evals/`)
- 17-table mini-ERP database (142,841 rows, `random.seed(42)`, `SET STATISTICS`), 16 YAML tasks across 5 categories (`dialect`, `analytics`, `optimization`, `psql`, `impact`), `pydantic-evals` runner with 5 custom evaluators (`PREPARE`, `Exact Result`, `No NATURAL`, `Lint Clean`, `IO Efficiency`), trajectory logs, and `report.py`.

### 4.6. Harness Profiles (`minimal` vs `guided`) & Non-Destructive Installer (`installer.py`)
- Two profiles: `minimal` (~80 tokens, for frontier models) and `guided` (~250 tokens + full skills, for open-weight models like `Qwen/Qwen3.8-27B-FP8` in RedCode).
- Supports targets `redcode`, `claude`, `codex`, `grok`, `all` across `--scope project|user`, with `--dry-run`, `.fb-harness-managed` skill isolation, HTML marker-bounded `AGENTS.md` / `CLAUDE.md` edits, `tomlkit` merges, and `.fb-harness.bak` backups.

---

## 5. Implementation Roadmap

- **Stage 1:** Project bootstrap, Firebird 5.0 Docker stand, mini-ERP schema/seeder, smoke tests.
- **Stage 2:** DB core, metadata, guardrails, static linter, MCP server (8+1 tools), Stage 2 tests.
- **Stage 3:** Non-destructive `init`/`uninstall`, full `--json` CLI mirror, `AGENTS.md`, integration guides.
- **Stage 4:** 5 Firebird 5.0 `SKILL.md` files verified live against Firebird 5.0.4.
- **Stage 5:** 16 YAML benchmark tasks, `pydantic-evals` runner/report, live LLM benchmark runs.
- **Stage 6:** Documentation, security & code review (`codex-review`), benchmark charts.

---

## 6. Definition of Done

1. `docker-compose up -d && uv run fb-harness seed` spins up Firebird 5.0 and seeds the mini-ERP DB cleanly.
2. All 8+1 MCP tools and `--json` CLI mirrors pass unit/integration tests; `restricted` blocks writes; `write` enforces `dry_run` -> `confirm_token`, row caps, and `audit.jsonl`.
3. `fb-harness check` catches dialect errors, prints `EXPLAIN PLAN`, and returns exit code `0`/`1`.
4. All 16 `reference_sql` tasks achieve 100% across all evaluators.
5. `pytest` and `ruff check` pass with zero errors.
6. Live compatibility verified with both MCP/Codex and RedCode (`Qwen/Qwen3.8-27B-FP8`).
7. `init`/`uninstall` are idempotent, non-destructive, and covered by `tests/test_installer.py`.

---

## 7. Post-MVP Backlog Ideas

1. **Artifact Offloading** for very large PSQL objects (1,000+ lines) or wide result sets to prevent context overflow.
2. **Semantic Schema Map (`fb-harness map`)** generating a compact 1–2k token index of table clusters for 300–1,000 table legacy databases.
3. **Error-to-Skill (`fb-harness learn`)** turning resolved DB-specific gotchas into persistent team rules.
4. **Harness CI/CD** running `fb-harness eval` on skill/prompt diffs.
5. **Declarative YAML tools (`--tools-file tools.yaml`)** for parameterized read-only analytics without arbitrary SQL.

**Inspiration links:**
- https://github.com/ai-boost/awesome-harness-engineering
- https://github.com/walkinglabs/learn-harness-engineering
- https://github.com/nexu-io/harness-engineering-guide
