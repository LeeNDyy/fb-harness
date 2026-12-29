# Firebird Agent Harness — Benchmarks

> Live benchmark of AI coding agents on **Firebird 5.0.4** (ODS 13.1, mini-ERP database: 17 tables, **142,841 rows**, 16 tasks across 5 categories).
> Testbed overview and how to run custom evaluations: [docs/guide/evals-and-stand.md](docs/guide/evals-and-stand.md).

## Summary Results

| Model | Mode | Tasks | PREPARE % | Exact Result % | Good Plan % | Lint Clean % | IO Eff | Avg Iters | Tokens | Avg Latency (s) | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `reference-oracle` | `reference` | 16 | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **1.00** | 1.00 | 0 | 0.00 | Verified on Firebird 5.0.4 |
| `gpt-6.2-sol` (Sol / Codex, `low`) | `baseline` | 16 | 56.2% | 50.0% | 56.2% | 93.8% | 0.688 | 1.00 | 81,309 | 9.83 | Measured (Firebird 5.0.4) |
| `gpt-6.2-sol` (Sol / Codex, `low`) | `minimal` | 16 | **100.0%** | **93.8%** | **100.0%** | **100.0%** | **1.103** | 5.44 | 133,822 | 21.57 | Measured (Firebird 5.0.4) |
| `gpt-6.3-astra` (Astra / Codex, `low`) | `baseline` | 16 | 62.5% | 62.5% | 62.5% | 100.0% | 0.750 | 1.00 | 103,353 | 9.43 | Measured (Firebird 5.0.4) |
| `gpt-6.3-astra` (Astra / Codex, `low`) | `minimal` | 16 | **100.0%** | **93.8%** | **100.0%** | **100.0%** | **1.086** | 4.94 | 107,366 | 25.98 | Measured (Firebird 5.0.4) |
| `Qwen/Qwen3.8-27B-FP8` (open-weight) | `baseline` | 16 | 43.8% | 37.5% | 43.8% | 93.8% | 0.438 | 1.00 | 48,015 | 70.15 | Measured (Firebird 5.0.4) |
| `Qwen/Qwen3.8-27B-FP8` (open-weight) | `guided` | 16 | **100.0%** | **93.8%** | **100.0%** | **100.0%** | **1.125** | 7.25 | 365,154 | 275.91 | Measured (Firebird 5.0.4) |

## Charts

### 1. Compilation & Accuracy: `PREPARE %` and `Exact Result %`
![PREPARE % and Exact Result %](docs/assets/benchmarks/01_accuracy_before_after.svg)

Without the harness, models only compile 43.8–62.5% of queries. With the harness, all three reach **100% `PREPARE`** and **93.8% `Exact Result`** — notably, open-weight **`Qwen3.8-27B` + harness (`93.8%`) beats unassisted frontier models (`50.0%`–`62.5%`)**, multiplying its own accuracy by **2.5x**.

### 2. Query Plans (`Good Plan %`) & Disk Efficiency (`IO Efficiency`)
![Good Plan % and IO Efficiency](docs/assets/benchmarks/02_plan_and_io_efficiency.svg)

With the harness, all models eliminate forbidden `NATURAL` table scans (**100% `Good Plan`**) and move from `0.44–0.75` to **`1.09–1.13` `IO Efficiency`** on `MON$IO_STATS` (`min(2.0, ref_page_fetches / cand_page_fetches)`, dashed `1.00` = reference SQL). On the system-table impact queries (`15`–`16`), all three models avoided wrapping indexed `RDB$` columns in `TRIM()`, fetching significantly fewer pages than the reference query.

### 3. Failure Breakdown Across 48 Runs
![Failures by Category](docs/assets/benchmarks/03_failure_elimination.svg)

Total failures drop by **8.3x** (`25 -> 3`): schema hallucinations (`12 -> 0`), dialect/PSQL syntax errors (`10 -> 0`), and linter violations (`1 -> 0`) are eliminated completely. Only 3 minor logic mismatches remain (2 of them are simply `','` vs `', '` separator spacing in `LIST()`).

### 4. Cost of Quality: `Exact Result %` vs Token Usage
![Exact Result % vs Tokens](docs/assets/benchmarks/04_accuracy_vs_cost.svg)

Each arrow traces `baseline` (hollow circle) to `harness` (solid circle): **`Astra`** jumps almost vertically (**`+31.3 pp`** for only **`+3.9%` extra tokens**), **`Sol`** gains `+43.8 pp` at `1.65x` tokens, and **`Qwen 27B`** achieves a **2.5x** accuracy leap across 7.25 self-verification steps.

*(Zero-dependency SVG generator: [scripts/generate_benchmark_charts.py](scripts/generate_benchmark_charts.py).)*

## How to Read Modes & Columns

### Evaluation Modes (`Mode`)
- **`baseline`** (unassisted model) — receives only the task prompt and the list of 17 table names, with no DB access, no column schemas, no skills, and no validation; answers in one shot from memory.
- **`minimal`** (for frontier models like Sol and Astra) — 8 compact `fb_*` MCP tools + a ~80-token `AGENTS.md` block, without long skill manuals.
- **`guided`** (for open-weight models like `Qwen/Qwen3.8-27B-FP8`) — 8 `fb_*` MCP tools + all 5 [`skills/firebird-*`](skills/) modules + a step-by-step `AGENTS.md` protocol (~250 tokens).
- **`reference`** — deterministic oracle self-check of all 16 `reference_sql` queries against live Firebird 5.0.4.

### Metric Definitions
- **`PREPARE %`** (*Does it even compile in Firebird?*) — share of queries/PSQL units passing live Firebird 5.0.4 `PREPARE` (or rolled-back DDL compilation). Catches column hallucinations (`SQLCODE -206`) and non-Firebird syntax (`LIMIT`, `ILIKE`, `SET TERM` in DSQL).
- **`Exact Result %`** (*Are the returned data right?*) — share of tasks whose live result set on the 142,841-row database matches `reference_sql`. Primary measure of business correctness.
- **`Good Plan %`** (*Will it avoid killing production?*) — share of tasks whose live Firebird `EXPLAIN PLAN` avoids forbidden `NATURAL` full-table scans on large fact tables (`DOC_ORDERS`, `DOC_ORDER_ITEMS`, etc.).
- **`Lint Clean %`** (*Free of Firebird antipatterns?*) — share of outputs with zero error-level static linter findings (`FB001`–`FB010`: `LIMIT`, `ILIKE`, `CREATE OR ALTER PACKAGE BODY`, functions wrapping indexed columns, etc.).
- **`IO Eff`** (*How gentle is it on disk I/O?*) — ratio of reference to candidate page fetches, **`min(2.0, ref_page_fetches / cand_page_fetches)`**, measured via `MON$IO_STATS` (`1.0` for DDL-only tasks, `0.0` for failed tasks). `1.0` = matches reference; **`> 1.0`** = fetches fewer pages than the reference SQL.
- **`Avg Iters`** (*How many steps did it take?*) — average number of reasoning/tool steps per task (`1.00` in `baseline`; `4.9–7.3` with the harness).
- **`Tokens` & `Avg Latency (s)`** — total token usage across all 16 tasks and mean wall-clock latency per task.

## Key Takeaways (Sol, Astra, `Qwen3.8-27B-FP8`)

All 6 live runs (96 evaluated SQL/PSQL solutions) ran on the same **Firebird 5.0.4** stand (17 tables, 142,841 rows, 16 tasks):

- **Headline finding: 27B open-weight + harness > unassisted frontier LLM.** `Qwen/Qwen3.8-27B-FP8` (`guided`) scored **100.0% `PREPARE`** and **93.8% `Exact Result`** — beating unassisted `gpt-6.3-astra` (62.5%) and `gpt-6.2-sol` (50.0%) by **+31.3 to +43.8 pp**, tying frontier models with the harness, and posting the highest `IO Efficiency` (**1.125**).
- **Biggest lift on open-weight models:** on `Qwen/Qwen3.8-27B-FP8`, the harness lifted `PREPARE %` from **43.8% -> 100.0%** (+56.2 pp), `Exact Result %` from **37.5% -> 93.8%** (**2.5x**, +56.3 pp), `Good Plan %` from **43.8% -> 100.0%**, and `IO Eff` from **0.438 -> 1.125**.
- **Schema hallucinations wiped out (`12 -> 0`):** without the harness, every model invented columns (Sol: 3, Astra: 4, Qwen: 5 — including non-existent system fields `RDB$DEPENDENCY_NAME` and `RDB$TRIGGER_RELATION`). `fb_get_table_schema` and `fb_get_dependencies` eliminated this failure class entirely.
- **Dialect & PSQL errors wiped out (`10 -> 0`):** unassisted models emitted client-only `SET TERM ^ ;` in DSQL, invalid `CREATE OR ALTER PACKAGE BODY` (caught by lint rule `FB010`), and fabricated index names inside `PLAN (...)`. `fb_validate_and_explain` caught 100% before final output.
- **Only remaining mismatches (1/16 per model):**
  - `gpt-6.2-sol` & `gpt-6.3-astra` (`minimal`): only separator spacing `','` vs `', '` inside `LIST(ORDER_NO, ...)` on `03_dialect_list_aggregation` (16/16 semantically correct).
  - `Qwen/Qwen3.8-27B-FP8` (`guided`): passed `03_dialect_list_aggregation` cleanly; its only mismatch was placing `DOC_ORDERS` filters inside a `LEFT JOIN` instead of an `INNER JOIN` on `08_analytics_recursive_category_revenue`.
- **Low overhead:** frontier models (`minimal`) averaged ~5 tool calls (`gpt-6.3-astra` used just **+3.9%** more tokens than `baseline`); the 27B open-weight model (`guided`) used 7.25 verification steps to jump from 37.5% to 93.8%.

## Methodology & Limitations

- **Why `baseline` receives table names only (not full DDL):** `baseline` mirrors asking an agent about an unfamiliar Firebird database without a schema-discovery harness, and separates *schema hallucinations* (`-206`) from *dialect/PSQL errors* (`-104`, `SET TERM`, `FB010`). Even ignoring all schema hallucinations, `baseline` still had **10 dialect/PSQL errors** across 48 runs (`4` Sol, `2` Astra, `4` Qwen), all reduced to **`0`** with the harness.
- **Model & runner settings:** `gpt-6.2-sol` and `gpt-6.3-astra` ran via Codex CLI (`reasoning_effort = low`, `minimal` profile); `Qwen/Qwen3.8-27B-FP8` ran with the `guided` profile (MCP + 5 skills + `AGENTS.md`).
- **Why `Avg IO Eff > 1.0`:** per-task `IO Eff` is `min(2.0, ref_page_fetches / cand_page_fetches)` (`1.0` for DDL tasks). On tasks `15`–`16`, all three models queried indexed `RDB$` columns without `TRIM()` (hitting the `2.0` cap), while on task `05` Sol beat the reference (`1.293`) and on task `06` Qwen matched it (`0.993`) while Sol/Astra fetched more pages (`0.370`).
- **Scope:** 16 tasks across 5 categories on one 17-table mini-ERP schema (`142,841` rows) — intended as a transparent, reproducible benchmark rather than an exhaustive enterprise suite.
