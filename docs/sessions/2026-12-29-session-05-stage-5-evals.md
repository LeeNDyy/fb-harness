# Сессия 05 — Реализация Этапа 5 (Eval Harness на `pydantic-evals`)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Создать набор из 16 эталонных YAML-задач по всем 5 категориям из ТЗ, реализовать бенчмарк-раннер `evals/runner.py` поверх `pydantic-evals`, генератор Markdown-отчётов `evals/report.py`, команды `fb-harness eval` / `report` и подтвердить 100% прохождение всех `reference_sql` против Firebird 5.0.4.
- **Закрытые тикеты:** `T5.1`, `T5.2` (`DONE`); `T5.3` (`READY_FOR_TEST` — oracle `reference` пройден 100%, готово к прогону на `Qwen/Qwen3.8-27B-FP8` / OpenCode Go / frontier-моделях).

---

## Что сделано

### 1. 16 эталонных задач в `evals/tasks/` (`T5.1`)
- **Диалектные ловушки (`dialect`, 4 задачи):**
  - `01_dialect_pagination.yaml` (`FIRST 10 SKIP 20`, запрет `NATURAL` на `DOC_ORDERS`)
  - `02_dialect_case_insensitive_search.yaml` (`CONTAINING` + `TRIM` для `CHAR(10)`)
  - `03_dialect_list_aggregation.yaml` (`LIST(ORDER_NO, ', ')`, индексный доступ по `DOC_ORDERS`)
  - `04_dialect_date_intervals.yaml` (`DATEADD`, `DATEDIFF`, фиксированная опорная дата `2026-12-01` для воспроизводимости)
- **Сложная аналитика (`analytics`, 4 задачи):**
  - `05_analytics_top_overdue_contragents.yaml` (топ-10 должников по просроченным заказам 2025)
  - `06_analytics_branch_monthly_revenue.yaml` (джойн `DOC_ORDERS` + `REF_BRANCHES` + `REF_STATUSES`, Q1 2025)
  - `07_analytics_window_running_total.yaml` (оконная функция `SUM(...) OVER (...)`)
  - `08_analytics_recursive_category_revenue.yaml` (`WITH RECURSIVE` по `REF_PRODUCT_GROUPS` + джойн 4 таблиц)
- **Оптимизация и планы (`optimization`, 3 задачи):**
  - `09_opt_rewrite_extract_year.yaml` (переписывание `EXTRACT(YEAR FROM ORDER_DATE)` → sargable диапазон)
  - `10_opt_rewrite_not_in_to_not_exists.yaml` (`NOT EXISTS` вместо `NOT IN`)
  - `11_opt_expression_index_lookup.yaml` (попадание в expression-индекс `IDX_CONTRAGENTS_UPPER_NAME`)
- **PSQL (`psql`, 3 задачи — компиляция через `dev` rollback-транзакцию):**
  - `12_psql_selectable_branch_report.yaml` (`CREATE OR ALTER PROCEDURE ... RETURNS ... SUSPEND`)
  - `13_psql_executable_audit_guard.yaml` (`EX_ORDER_LOCKED` + `IN AUTONOMOUS TRANSACTION`)
  - `14_psql_package_body_recreate.yaml` (`RECREATE PACKAGE BODY PKG_ORDERS`)
- **Разведка и Impact Analysis (`impact`, 2 задачи):**
  - `15_impact_dependencies_recalc.yaml` (`RDB$DEPENDENCIES` для `SP_RECALC_ORDER_TOTAL`)
  - `16_impact_hidden_trigger_logic.yaml` (скрытый пересчёт суммы в `TRG_ORDER_ITEMS_AIUD_RECALC`)

### 2. Раннер на `pydantic-evals` и генератор отчётов (`T5.2`)
- `evals/runner.py`:
  - `Dataset` + `Case` + 5 кастомных `Evaluator`'ов (`PreparePassEvaluator`, `ResultMatchEvaluator`, `NoNaturalScanEvaluator`, `LintCleanEvaluator`, `IoEfficiencyEvaluator`);
  - 4 боевых режима (`baseline`, `skills`, `minimal`, `guided`) через `openai.OpenAI` (поддержка `--base-url` / `--api-key` для OpenCode Go, Ollama, vLLM, OpenRouter, OpenAI) + встроенный детерминированный режим `reference` (oracle self-check);
  - сохранение полных траекторий tool-вызовов, токенов, латентности и автоматической классификации провалов (`dialect_error`, `schema_hallucination`, `natural_scan`, `logic_mismatch`, `timeout`, `empty_or_parse_error`) в `evals/results/<timestamp>_<model>_<mode>.json`.
- `evals/report.py`: сводная Markdown-таблица сравнения моделей/режимов и разбивка провалов по категориям.
- `src/fb_harness/cli.py`: добавлены команды `fb-harness eval` и `fb-harness report`; исправлен загрузчик `_load_eval_module` (использует `importlib.import_module` с регистрацией в `sys.modules` для совместимости с Python 3.12 `@dataclass`).
- `tests/test_evals.py`: проверка загрузки всех 16 задач, 100% прохождение всех 16 `reference_sql` через `pydantic-evals`, проверка классификатора ошибок и генератора отчётов.

---

## Итоговые проверки
- `uv run fb-harness eval --mode reference --no-save`: `tasks=16 | PREPARE=100.0% | Exact=100.0% | GoodPlan=100.0% | LintClean=100.0% | IOEff=1.0`
- `uv run pytest`: **45 passed in 4.06s**
- `uv run ruff check`: **All checks passed!**
