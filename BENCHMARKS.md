# Firebird Agent Harness — Benchmarks

> Бенчмарк качества работы AI-агентов с **Firebird 5.0.4** (ODS 13.1, мини-ERP БД: 17 таблиц, **142 841 строка**, 16 эталонных задач по 5 категориям).
> Описание стенда, метрик и инструкция запуска прогонов: [docs/guide/evals-and-stand.md](docs/guide/evals-and-stand.md).

## Режимы сравнения

- **`baseline`** — без харнеса (только имена таблиц и промпт задачи).
- **`skills`** — промпт + пакет [`skills/firebird-*`](skills/) (без MCP-инструментов).
- **`minimal`** — 8 компактных MCP-тулов `fb_*` + короткий блок `AGENTS.md` (~80 токенов, для frontier-моделей).
- **`guided`** — 8 MCP-тулов + `skills/firebird-*` + пошаговый протокол (~250 токенов, для open-weight моделей).
- **`reference`** — детерминированный oracle self-check всех 16 эталонных `reference_sql` против живого Firebird 5.0.4.

## Сводная таблица результатов

| Model | Mode | Tasks | PREPARE % | Exact Result % | Good Plan % | Lint Clean % | IO Eff | Avg Iters | Tokens | Avg Latency (s) | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `reference-oracle` | `reference` | 16 | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **1.00** | 1.00 | 0 | 0.00 | Verified on Firebird 5.0.4 |
| `gpt-6.2-sol` (Sol / Codex, `low`) | `baseline` | 16 | 56.2% | 50.0% | 56.2% | 93.8% | 0.688 | 1.00 | 81 309 | 9.83 | Measured (Firebird 5.0.4) |
| `gpt-6.2-sol` (Sol / Codex, `low`) | `minimal` | 16 | **100.0%** | **93.8%** | **100.0%** | **100.0%** | **1.103** | 5.44 | 133 822 | 21.57 | Measured (Firebird 5.0.4) |
| `gpt-6.3-astra` (Astra / Codex, `low`) | `baseline` | 16 | 62.5% | 62.5% | 62.5% | 100.0% | 0.750 | 1.00 | 103 353 | 9.43 | Measured (Firebird 5.0.4) |
| `gpt-6.3-astra` (Astra / Codex, `low`) | `minimal` | 16 | **100.0%** | **93.8%** | **100.0%** | **100.0%** | **1.086** | 4.94 | 107 366 | 25.98 | Measured (Firebird 5.0.4) |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `baseline` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `skills` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `Qwen/Qwen3.8-27B-FP8` (RedCode) | `guided` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |
| `OpenCode Go` (DeepSeek / GLM / Kimi) | `baseline` vs `guided` | 16 | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | _TBD_ | Planned |

## Ключевые наблюдения (`gpt-6.2-sol` и `gpt-6.3-astra`: `baseline` vs `minimal`)

Все прогоны выполнены на одном стенде Firebird 5.0.4 (`reasoning_effort = low`, все 16 задач):

- **100% валидация и планы на обеих frontier-моделях:** с профилем `minimal` обе модели вышли на **100.0% `PREPARE`** (+43.8 п.п. на Sol и +37.5 п.п. на Astra), **100.0% `Good Plan`**, **100.0% `Lint Clean`** и **93.8% `Exact Result`** (15/16 строго, `IO Eff` > 1.08).
- **Полное устранение галлюцинаций схемы (`3 → 0` на Sol, `4 → 0` на Astra):** без харнеса даже флагманские модели выдумывают имена колонок (`O.STATUS_ID`, `C.CONTRAGENT_ID`, `B.BRANCH_ID`, `G.GROUP_ID` вместо `ID`, `SQLCODE -206`). Через `fb_get_table_schema` класс ошибок исчез полностью.
- **Полное устранение ошибок диалекта (`4 → 0` на Sol, `2 → 0` на Astra):** в `baseline` обе модели вставляют клиентскую команду `isql` `SET TERM ^ ;` в DSQL-процедуры (Sol также придумывал несуществующее имя индекса в `PLAN`). Проверка через `fb_validate_and_explain` закрыла 100% таких сбоев.
- **Единственное расхождение в `minimal` у обеих моделей (1/16):** задача `03_dialect_list_aggregation` — запрос прошёл `PREPARE`, получил идентичный индексный план и `IO Eff = 1.0`, но использовал `LIST(ORDER_NO, ',')` вместо `LIST(ORDER_NO, ', ')` (без пробела после запятой).
- **Низкий накладной расход:** в среднем **4.94–5.44** тул-вызова на задачу; на `gpt-6.3-astra` расход токенов вырос всего на **+3.9%** (`103k → 107k`), на `gpt-6.2-sol` — в **1.65×** (`81k → 134k`).
