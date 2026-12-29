# Session 08 — Live Benchmark `gpt-6.2-sol` (`baseline` vs `minimal`)

- **Date:** 2026-12-29
- **Branch:** `main`
- **Ticket:** `T5.3`
- **Stand:** Firebird 5.0.4 (ODS 13.1, mini-ERP DB 142,841 rows) + `firebird-harness` MCP (`streamable-http`).
- **Model & Client:** Codex CLI (`codex exec -m gpt-6.2-sol -c model_reasoning_effort="low"`), ChatGPT Plus (0 rate-limit hits).

## Summary Results

| Metric | `baseline` | `minimal` | Delta |
|---|---:|---:|---:|
| `PREPARE %` | 56.2% (9/16) | **100.0% (16/16)** | **+43.8 pp** |
| `Exact Result %` | 50.0% (8/16) | **93.8% (15/16)** | **+43.8 pp** |
| `Good Plan %` | 56.2% (9/16) | **100.0% (16/16)** | **+43.8 pp** |
| `Lint Clean %` | 93.8% (15/16) | **100.0% (16/16)** | **+6.2 pp** |
| `Avg IO Efficiency` | 0.688 | **1.103** | **+0.415** |
| `Avg Iterations` | 1.00 | 5.44 | +4.44 |
| `Total Tokens` | 81,309 | 133,822 | 1.65x |
| `Avg Latency (s)` | 9.83 | 21.57 | 2.19x |

## Failure Analysis
- **`baseline` (8 failures):** 3x `schema_hallucination` (`SQLCODE -206`: `C.CONTRAGENT_ID`, `B.BRANCH_ID`, `G.GROUP_ID`), 4x `dialect_error` (`SQLCODE -104`, fabricated index name in `PLAN`, `SET TERM ^ ;` in DSQL), 1x `lint_violation` (`14_psql_package_body_recreate`), 1x `logic_mismatch` (`03_dialect_list_aggregation`).
- **`minimal` (1 mismatch):** only `03_dialect_list_aggregation` — passed `PREPARE`, identical index plan and `IO Eff = 1.0`, differing only on `LIST(ORDER_NO, ',')` vs `LIST(ORDER_NO, ', ')`. All other 15/16 tasks passed 100%.

## Artifacts
- [`BENCHMARKS.md`](../../BENCHMARKS.md)
- `evals/results/20261229T111701Z_gpt-6.2-sol_baseline.json` (gitignored)
- `evals/results/20261229T111701Z_gpt-6.2-sol_minimal.json` (gitignored)
