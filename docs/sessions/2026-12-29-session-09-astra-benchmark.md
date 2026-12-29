# Session 09 — Живой бенчмарк `gpt-6.3-astra` (`baseline` vs `minimal`)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Тикет:** `T5.3` (`IN_PROGRESS`)
- **Стенд:** Firebird 5.0.4 (ODS 13.1, мини-ERP БД `142 841` строка) + `firebird-harness` MCP (`streamable-http`, `dev` mode на временном порту `3004`, удалён после прогона).
- **Модель и клиент:** Codex CLI (`codex exec -m gpt-6.3-astra -c model_reasoning_effort="low"`), подписка ChatGPT Plus (0 срабатываний rate-limit, длительность 9m27s).

## Сводные результаты

| Метрика | `baseline` | `minimal` | Дельта |
|---|---:|---:|---:|
| `PREPARE %` | 62.5% (10/16) | **100.0% (16/16)** | **+37.5 п.п.** |
| `Exact Result %` | 62.5% (10/16) | **93.8% (15/16)** | **+31.3 п.п.** |
| `Good Plan %` | 62.5% (10/16) | **100.0% (16/16)** | **+37.5 п.п.** |
| `Lint Clean %` | 100.0% (16/16) | **100.0% (16/16)** | 0.0 п.п. |
| `Avg IO Efficiency` | 0.750 | **1.086** | **+0.336** |
| `Avg Iterations` | 1.00 | 4.94 | +3.94 |
| `Total Tokens` | 103 353 | 107 366 | **+3.9%** |
| `Avg Latency (s)` | 9.43 | 25.98 | 2.76× |

## Разбор ошибок

### В `baseline` (6 ошибок из 16 задач):
- **`schema_hallucination` (4):** задачи `03`, `05`, `06`, `08` — `SQLCODE -206 Column unknown` (`O.STATUS_ID`, `C.CONTRAGENT_ID`, `B.BRANCH_ID`, `G.GROUP_ID` вместо реальных имён колонок).
- **`dialect_error` (2):** задачи `12` и `13` — `SET TERM ^ ;` (`SQLCODE -104 Token unknown - TERM`).

### В `minimal` (1 расхождение из 16 задач):
- **`logic_mismatch` (1):** только `03_dialect_list_aggregation` — та же неоднозначность разделителя `LIST(ORDER_NO, ',')` vs `LIST(ORDER_NO, ', ')` при 100% валидном `PREPARE`, плане и `IO Eff = 1.0`.
- Остальные **15/16 задач** прошли на 100% по всем критериям, а расход токенов вырос всего на **+3.9%** относительно `baseline`.

## Артефакты
- [`BENCHMARKS.md`](../../BENCHMARKS.md) — добавлены результаты `gpt-6.3-astra` (`baseline` и `minimal`).
- `evals/results/20261229T113250Z_gpt-6.3-astra_baseline.json` (gitignored).
- `evals/results/20261229T113250Z_gpt-6.3-astra_minimal.json` (gitignored).
