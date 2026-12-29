# Session 09 — Live Benchmark `gpt-6.3-astra` (`baseline` vs `minimal`)

- **Date:** 2026-12-29
- **Branch:** `main`
- **Ticket:** `T5.3`
- **Stand:** Firebird 5.0.4 (ODS 13.1, mini-ERP DB 142,841 rows) + `firebird-harness` MCP (`streamable-http`, `dev` mode).
- **Model & Client:** Codex CLI (`codex exec -m gpt-6.3-astra -c model_reasoning_effort="low"`), ChatGPT Plus (0 rate-limit hits, 9m27s).

## Summary Results

| Metric | `baseline` | `minimal` | Delta |
|---|---:|---:|---:|
| `PREPARE %` | 62.5% (10/16) | **100.0% (16/16)** | **+37.5 pp** |
| `Exact Result %` | 62.5% (10/16) | **93.8% (15/16)** | **+31.3 pp** |
| `Good Plan %` | 62.5% (10/16) | **100.0% (16/16)** | **+37.5 pp** |
| `Lint Clean %` | 100.0% (16/16) | **100.0% (16/16)** | 0.0 pp |
| `Avg IO Efficiency` | 0.750 | **1.086** | **+0.336** |
| `Avg Iterations` | 1.00 | 4.94 | +3.94 |
| `Total Tokens` | 103,353 | 107,366 | **+3.9%** |
| `Avg Latency (s)` | 9.43 | 25.98 | 2.76x |

## Failure Analysis
- **`baseline` (6 failures):** 4x `schema_hallucination` (`SQLCODE -206`: `O.STATUS_ID`, `C.CONTRAGENT_ID`, `B.BRANCH_ID`, `G.GROUP_ID`) and 2x `dialect_error` (`SET TERM ^ ;` in DSQL on tasks 12 and 13).
- **`minimal` (1 mismatch):** only `03_dialect_list_aggregation` (`LIST(ORDER_NO, ',')` vs `', '`), with 100% valid `PREPARE`, optimal index plan, `IO Eff = 1.0`, and only **+3.9%** total token overhead vs `baseline`.

## Artifacts
- [`BENCHMARKS.md`](../../BENCHMARKS.md)
- `evals/results/20261229T113250Z_gpt-6.3-astra_baseline.json` (gitignored)
- `evals/results/20261229T113250Z_gpt-6.3-astra_minimal.json` (gitignored)
