# Session 08 — Живой бенчмарк `gpt-6.2-sol` (`baseline` vs `minimal`)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Тикет:** `T5.3` (`IN_PROGRESS`)
- **Стенд:** Firebird 5.0.4 (ODS 13.1, мини-ERP БД `142 841` строка) + `firebird-harness` MCP (`streamable-http`, `restricted` mode).
- **Модель и клиент:** Codex CLI (`codex exec -m gpt-6.2-sol -c model_reasoning_effort="low"`), подписка ChatGPT Plus (0 срабатываний rate-limit).

## Методика

1. **`baseline` (без харнеса):** изолированный временный каталог без MCP-серверов и `AGENTS.md`. В промпте — только имена таблиц и текст каждой из 16 эталонных задач `evals/tasks/*.yaml`.
2. **`minimal` (с харнесом):** подключён живой MCP `firebird-harness` (8 read-only `fb_*` тулов) + короткий системный блок (~80 токенов, без `skills/`).
3. Все 32 сгенерированных SQL/PSQL-запроса (16 + 16) прогнаны через штатный evaluator `evals/runner.py` против живого Firebird 5.0.4 (честный `PREPARE`, сравнение наборов строк с `reference_sql`, проверка планов, линтер, `MON$IO_STATS`).

## Сводные результаты

| Метрика | `baseline` | `minimal` | Дельта |
|---|---:|---:|---:|
| `PREPARE %` | 56.2% (9/16) | **100.0% (16/16)** | **+43.8 п.п.** |
| `Exact Result %` | 50.0% (8/16) | **93.8% (15/16)** | **+43.8 п.п.** |
| `Good Plan %` | 56.2% (9/16) | **100.0% (16/16)** | **+43.8 п.п.** |
| `Lint Clean %` | 93.8% (15/16) | **100.0% (16/16)** | **+6.2 п.п.** |
| `Avg IO Efficiency` | 0.688 | **1.103** | **+0.415** |
| `Avg Iterations` | 1.00 | 5.44 | +4.44 |
| `Total Tokens` | 81 309 | 133 822 | 1.65× |
| `Avg Latency (s)` | 9.83 | 21.57 | 2.19× |

## Разбор ошибок

### В `baseline` (8 ошибок из 16 задач):
- **`schema_hallucination` (3):** задачи `05`, `06`, `08` — `SQLCODE -206 Column unknown` (`C.CONTRAGENT_ID`, `B.BRANCH_ID`, `G.GROUP_ID` вместо фактического PK `ID`).
- **`dialect_error` (4):**
  - `09_opt_rewrite_extract_year` — `SQLCODE -104 Token unknown - SELECT` (мульти-стейтмент/обёртка).
  - `10_opt_rewrite_not_in_to_not_exists` — несуществующее имя индекса `IX_DOC_ORDERS_CONTRAGENT_DATE` в `PLAN (...)`.
  - `12_psql_selectable_branch_report`, `13_psql_executable_audit_guard` — `SET TERM ^ ;` (команда клиента `isql`, невалидна в DSQL `PREPARE`).
- **`lint_violation` (1):** `14_psql_package_body_recreate`.
- **`logic_mismatch` (1):** `03_dialect_list_aggregation` — `LIST(ORDER_NO, ',')` вместо `LIST(ORDER_NO, ', ')`.

### В `minimal` (1 расхождение из 16 задач):
- **`logic_mismatch` (1):** только `03_dialect_list_aggregation`. Запрос прошёл `PREPARE`, получил идентичный индексный план (`PLAN SORT (DOC_ORDERS ORDER FK_ORDERS_CONTRAGENT INDEX (IDX_ORDERS_STATUS_DATE))`) и `IO Eff = 1.0`, но использовал разделитель `','` без пробела вместо `', '` в `reference_sql` (формулировка промпта говорила просто *comma-separated*).
- Все остальные **15/16 задач** прошли на 100% по всем 5 критериям (`PREPARE`, `Exact Result`, `Good Plan`, `Lint Clean`, `IO Efficiency`).

## Артефакты
- [`BENCHMARKS.md`](../../BENCHMARKS.md) — обновлена сводная таблица и добавлены выводы по `gpt-6.2-sol`.
- `evals/results/20261229T111701Z_gpt-6.2-sol_baseline.json` (gitignored).
- `evals/results/20261229T111701Z_gpt-6.2-sol_minimal.json` (gitignored).
