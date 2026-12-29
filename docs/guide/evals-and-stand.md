# Mini-ERP Testbed & Eval Harness (`pydantic-evals`)

## 1. Mini-ERP Test Database (`evals/schema.sql` + `evals/seed_db.py`)

A realistic legacy-style "Orders, Warehouse & Contragents" database for Firebird 5.0 (ODS 13.1, UTF8, `page_size=16384`):
- **17 tables** (`REF_*`, `REG_*`, `DOC_*`, `SYS_AUDIT_LOG`) documented with `RDB$DESCRIPTION`.
- **9 domains**, **4 sequences/generators**, **2 exceptions**, **3 views**, **6 stored procedures** (3 selectable with `SUSPEND`, 3 executable), **4 triggers**, and **1 package (`PKG_ORDERS`)**.
- **142,841 rows** (deterministic `random.seed(42)`, `SET STATISTICS INDEX` across all 65 active user indexes — full seed takes ~30 s).
- **Deliberate legacy traps:**
  - `CHAR` trailing-space padding (`CONTRAGENT_CODE CHAR(10)`, `SKU CHAR(12)`, `MOVE_TYPE = 'IN '`);
  - composite indexes with fixed leading columns (`IDX_ORDERS_STATUS_DATE`);
  - expression indexes (`IDX_CONTRAGENTS_UPPER_NAME`, `IDX_PRODUCTS_UPPER_NAME`);
  - hidden recalculation of `DOC_ORDERS.TOTAL_AMOUNT` inside `TRG_ORDER_ITEMS_AIUD_RECALC` gated by context variable `SKIP_ORDER_RECALC`;
  - sensitive PII columns (`REF_CONTRAGENTS.INN`, `REF_MANAGERS.API_TOKEN_HASH`) to verify automatic masking.

## 2. 16 Benchmark Tasks (`evals/tasks/*.yaml`)

- **Dialect traps (`dialect`, 4):** pagination, case-insensitive search + `CHAR` padding, `LIST()`, `DATEADD`/`DATEDIFF`.
- **Complex analytics (`analytics`, 4):** top-10 overdue contragents, monthly revenue by branch (4 tables + `REF_STATUSES`), window running total, recursive category tree (`WITH RECURSIVE`).
- **Optimization & plans (`optimization`, 3):** rewriting `EXTRACT(YEAR ...)` to range predicates, `NOT IN` -> `NOT EXISTS`, hitting expression index `UPPER(NAME)`.
- **PSQL (`psql`, 3):** selectable procedure with `SUSPEND`, executable procedure with `EX_ORDER_LOCKED` and `IN AUTONOMOUS TRANSACTION`, `RECREATE PACKAGE BODY PKG_ORDERS`.
- **Discovery & Impact Analysis (`impact`, 2):** `RDB$DEPENDENCIES` graph for `SP_RECALC_ORDER_TOTAL` and finding hidden trigger logic on `DOC_ORDER_ITEMS`.

## 3. Runner (`evals/runner.py`) & Report Generator (`evals/report.py`)

Built on **`pydantic-evals`** (`Dataset`, `Case`, 5 custom `Evaluator` classes):
- `PreparePassEvaluator` — checks live `PREPARE` (or `dev` rollback compilation for PSQL/DDL);
- `ResultMatchEvaluator` — normalized result-set comparison against `reference_sql`;
- `NoNaturalScanEvaluator` — verifies zero forbidden `NATURAL` scans on large fact tables;
- `LintCleanEvaluator` — 0 error-level static linter findings + required tokens;
- `IoEfficiencyEvaluator` — `ref_page_fetches / cand_page_fetches` ratio via `MON$IO_STATS`.

### Evaluation Modes (`--mode`)
1. `baseline` — task prompt + minimal list of table names (no skills, no tools).
2. `skills` — task prompt + `skills/firebird-*` in system prompt (no tools).
3. `minimal` — 8 compact tools + ultra-short prompt block (~80 tokens, for frontier models).
4. `guided` — 8 tools + `skills/firebird-*` + step-by-step protocol (for open-weight models such as `Qwen/Qwen3.8-27B-FP8`).
5. `reference` — built-in oracle self-check (validates all 16 `reference_sql` queries with zero external LLM calls).

### Failure Classification & Artifacts
Every run saves `evals/results/<timestamp>_<model>_<mode>.json` with full tool-call trajectories and structured failure categories (`dialect_error`, `schema_hallucination`, `natural_scan`, `logic_mismatch`, `timeout`, `empty_or_parse_error`). Build a Markdown summary via:
```bash
uv run fb-harness report --output BENCHMARKS.md
```
See live benchmark tables and charts in [`../../BENCHMARKS.md`](../../BENCHMARKS.md).
