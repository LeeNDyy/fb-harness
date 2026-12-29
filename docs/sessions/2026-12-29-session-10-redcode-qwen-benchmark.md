# Session 10 — Live Benchmark RedCode (`redsoft/Qwen/Qwen3.8-27B-FP8`, `baseline` vs `guided`)

- **Date:** 2026-12-29
- **Branch:** `main`
- **Ticket:** `T5.3` (`DONE` — all 6 stages and all tickets complete)
- **Stand:** Firebird 5.0.4 (ODS 13.1, mini-ERP DB 142,841 rows) + `firebird-harness` MCP (`streamable-http`, `dev` mode).
- **Model & Client:** RedCode CLI (`redcode run --standalone --archived --auto --format json -m redsoft/Qwen/Qwen3.8-27B-FP8`), 3 concurrent workers (`baseline` 7m46s, `guided` 29m37s; 32/32 `rc=0`, 0 timeouts).

## Summary Results

| Metric | `baseline` | `guided` | Delta |
|---|---:|---:|---:|
| `PREPARE %` | 43.8% (7/16) | **100.0% (16/16)** | **+56.2 pp** |
| `Exact Result %` | 37.5% (6/16) | **93.8% (15/16)** | **+56.3 pp** |
| `Good Plan %` | 43.8% (7/16) | **100.0% (16/16)** | **+56.2 pp** |
| `Lint Clean %` | 93.8% (15/16) | **100.0% (16/16)** | **+6.2 pp** |
| `Avg IO Efficiency` | 0.438 | **1.125** | **+0.687** |
| `Avg Steps` | 1.00 | 7.25 | +6.25 |
| `Total Tokens` | 48,015 | 365,154 | 7.60x |
| `Avg Latency (s)` | 70.15 | 275.91 | 3.93x |

## Failure Analysis
- **`baseline` (10 failures):** 5x `schema_hallucination` (`O.BRANCH_REF_ID`, `G.PARENT_GROUP_CODE`, `B.BRANCH_ID`, plus fabricated system columns `RDB$DEPENDENCY_NAME` and `RDB$TRIGGER_RELATION`), 4x `dialect_error` / PSQL syntax (including `CREATE OR ALTER PACKAGE BODY` caught by lint rule `FB010`), and 1x `logic_mismatch` (`03_dialect_list_aggregation`).
- **`guided` (1 mismatch):** only `08_analytics_recursive_category_revenue` — valid `WITH RECURSIVE` and index plan (`IO Eff = 1.0`), but `DOC_ORDERS` predicates were placed in a `LEFT JOIN` instead of an `INNER JOIN`. All other 15/16 tasks (including `03`, all PSQL procedures/packages, and `RDB$` impact analysis) passed 100%.

## Key Takeaway
Open-weight 27B **`Qwen/Qwen3.8-27B-FP8` in RedCode with `guided` harness (`93.8%` Exact, `100%` PREPARE, `IO Eff 1.125`)** beat unassisted frontier models (`gpt-6.2-sol`: `50.0%`, `gpt-6.3-astra`: `62.5%`) by **+31.3 to +43.8 pp** and matched their harnessed accuracy.

## Artifacts
- [`BENCHMARKS.md`](../../BENCHMARKS.md) & [`docs/assets/benchmarks/*.svg`](../assets/benchmarks/)
- `evals/results/20261229T122219Z_Qwen3.8-27B-FP8_baseline.json` (gitignored)
- `evals/results/20261229T125212Z_Qwen3.8-27B-FP8_guided.json` (gitignored)
