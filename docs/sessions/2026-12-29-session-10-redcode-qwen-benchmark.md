# Session 10 — Живой бенчмарк RedCode (`redsoft/Qwen/Qwen3.8-27B-FP8`, `baseline` vs `guided`)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Тикет:** `T5.3` (`DONE` — все 6 этапов и все тикеты проекта закрыты!)
- **Стенд:** Firebird 5.0.4 (ODS 13.1, мини-ERP БД `142 841` строка) + `firebird-harness` MCP (`streamable-http`, `dev` mode на временном порту `3004`, удалён после прогона).
- **Модель и клиент:** RedCode CLI (`redcode run --standalone --archived --auto --format json -m redsoft/Qwen/Qwen3.8-27B-FP8`), 3 параллельных воркера (`baseline` — 7m46s, `guided` — 29m37s; 32/32 `rc=0`, 0 таймаутов).

## Методика

1. **`baseline` (без харнеса):** изолированный каталог без `redcode.json`, `.redcode/skills/` и `AGENTS.md` — только список 17 имён таблиц и текст задачи.
2. **`guided` (полный харнес для open-weight):** `redcode.json` с живым `firebird-harness` MCP (8 тулов `fb_*`) + все 5 скиллов `.redcode/skills/firebird-*` + `AGENTS.md` (`profile=guided`).
3. Все 32 ответа оценены штатным evaluator `evals/runner.py` против живого Firebird 5.0.4.

## Сводные результаты

| Метрика | `baseline` | `guided` | Дельта |
|---|---:|---:|---:|
| `PREPARE %` | 43.8% (7/16) | **100.0% (16/16)** | **+56.2 п.п.** |
| `Exact Result %` | 37.5% (6/16) | **93.8% (15/16)** | **+56.3 п.п.** |
| `Good Plan %` | 43.8% (7/16) | **100.0% (16/16)** | **+56.2 п.п.** |
| `Lint Clean %` | 93.8% (15/16) | **100.0% (16/16)** | **+6.2 п.п.** |
| `Avg IO Efficiency` | 0.438 | **1.125** | **+0.687** |
| `Avg Steps` | 1.00 | 7.25 | +6.25 |
| `Total Tokens` | 48 015 | 365 154 | 7.60× |
| `Avg Latency (s)` | 70.15 | 275.91 | 3.93× |

## Разбор ошибок

### В `baseline` (10 ошибок из 16 задач):
- **`schema_hallucination` (5):** задачи `06`, `08`, `12`, `15`, `16` — `SQLCODE -206` (`O.BRANCH_REF_ID`, `G.PARENT_GROUP_CODE`, `B.BRANCH_ID`, а также выдуманные системные поля `RDB$DEPENDENCY_NAME` и `RDB$TRIGGER_RELATION`).
- **`dialect_error` / PSQL syntax (4):**
  - `04_dialect_date_intervals`, `05_analytics_top_overdue_contragents`, `13_psql_executable_audit_guard` (`SQLCODE -104`).
  - `14_psql_package_body_recreate` — `CREATE OR ALTER PACKAGE BODY` (дополнительно поймано правилом линтера `FB010`).
- **`logic_mismatch` (1):** `03_dialect_list_aggregation`.

### В `guided` (1 расхождение из 16 задач):
- **`logic_mismatch` (1):** только `08_analytics_recursive_category_revenue` — `WITH RECURSIVE` и план были корректны (`PREPARE` ok, без `NATURAL`, `IO Eff = 1.0`), но фильтры по `DOC_ORDERS` оказались в `ON`-условии `LEFT JOIN` вместо `INNER JOIN`, из-за чего в `SUM(I.LINE_TOTAL)` попали строки заказов вне января/`CLS`.
- Все остальные **15/16 задач** (включая `03_dialect_list_aggregation`, все PSQL-процедуры/пакеты и impact-анализ системных таблиц/триггеров!) прошли **100% идеально**.

## Главный вывод
Открытая 27B-модель **`Qwen/Qwen3.8-27B-FP8` в RedCode с харнесом (`guided`: 93.8% Exact, 100% PREPARE, IO Eff 1.125)** превзошла флагманские frontier-модели **без харнеса** (`gpt-6.2-sol`: 50.0%, `gpt-6.3-astra`: 62.5%) на **+31.3…+43.8 п.п.** и полностью сравнялась с ними по точности в режиме с харнесом.

## Артефакты
- [`BENCHMARKS.md`](../../BENCHMARKS.md) — таблица полностью заполнена реальными замерами (0 строк `_TBD_`).
- `evals/results/20261229T122219Z_Qwen3.8-27B-FP8_baseline.json` (gitignored).
- `evals/results/20261229T125212Z_Qwen3.8-27B-FP8_guided.json` (gitignored).
