# Тестовый стенд мини-ERP и Eval Harness (`pydantic-evals`)

## 1. Тестовая база данных мини-ERP (`evals/schema.sql` + `evals/seed_db.py`)

Реалистичная legacy-подобная БД «Учёт заказов, склада и контрагентов» для Firebird 5.0 (ODS 13.1, UTF8, `page_size=16384`):
- **17 таблиц** (`REF_*`, `REG_*`, `DOC_*`, `SYS_AUDIT_LOG`) с `RDB$DESCRIPTION` комментариями.
- **9 доменов**, **4 генератора**, **2 исключения**, **3 view**, **6 хранимых процедур** (3 selectable с `SUSPEND`, 3 executable), **4 триггера** и **1 пакет `PKG_ORDERS`**.
- **142 841 строка** (детерминированный `random.seed(42)`, `SET STATISTICS INDEX` для всех 65 активных пользовательских индексов — сидирование с нуля занимает ~30 сек).
- **Намеренные legacy-ловушки:**
  - `CHAR` с хвостовыми пробелами (`CONTRAGENT_CODE CHAR(10)`, `SKU CHAR(12)`, `MOVE_TYPE = 'IN '`);
  - составные индексы с фиксированным порядком колонок (`IDX_ORDERS_STATUS_DATE`);
  - expression-индексы (`IDX_CONTRAGENTS_UPPER_NAME`, `IDX_PRODUCTS_UPPER_NAME`);
  - скрытый пересчёт `DOC_ORDERS.TOTAL_AMOUNT` в триггере `TRG_ORDER_ITEMS_AIUD_RECALC` с флагом контекста `SKIP_ORDER_RECALC`;
  - чувствительные PII-колонки (`REF_CONTRAGENTS.INN`, `REF_MANAGERS.API_TOKEN_HASH`) для проверки маскирования.

## 2. Набор из 16 эталонных задач (`evals/tasks/*.yaml`)

- **Диалектные ловушки (`dialect`, 4):** пагинация, регистронезависимый поиск + `CHAR` padding, `LIST()`, `DATEADD`/`DATEDIFF`.
- **Сложная аналитика (`analytics`, 4):** топ-10 просроченных должников, выручка по филиалам (4 таблицы + `REF_STATUSES`), оконный нарастающий итог, рекурсивное дерево категорий `WITH RECURSIVE`.
- **Оптимизация и планы (`optimization`, 3):** переписывание `EXTRACT(YEAR ...)` в диапазон, `NOT IN` → `NOT EXISTS`, попадание в expression-индекс `UPPER(NAME)`.
- **PSQL (`psql`, 3):** selectable-процедура с `SUSPEND`, executable-процедура с `EX_ORDER_LOCKED` и `IN AUTONOMOUS TRANSACTION`, `RECREATE PACKAGE BODY PKG_ORDERS`.
- **Разведка и Impact Analysis (`impact`, 2):** граф `RDB$DEPENDENCIES` для `SP_RECALC_ORDER_TOTAL` и поиск скрытого триггера на `DOC_ORDER_ITEMS`.

## 3. Раннер (`evals/runner.py`) и отчёты (`evals/report.py`)

Построен поверх **`pydantic-evals`** (`Dataset`, `Case`, 5 кастомных `Evaluator`'ов):
- `PreparePassEvaluator` — проходит ли `PREPARE` (или `dev` rollback-компиляцию для PSQL);
- `ResultMatchEvaluator` — нормализованное совпадение выборки с `reference_sql`;
- `NoNaturalScanEvaluator` — отсутствие запрещённых `NATURAL` scans на больших таблицах;
- `LintCleanEvaluator` — 0 ошибок статического линтера + обязательные токены;
- `IoEfficiencyEvaluator` — отношение `ref_page_fetches / cand_page_fetches` по `MON$IO_STATS`.

### Режимы прогона (`--mode`)
1. `baseline` — промпт + минимальный список имён таблиц (без скиллов и тулов).
2. `skills` — промпт + `skills/firebird-*` в системном промпте (без тулов).
3. `minimal` — 8 компактных тулов + ультракороткий блок (~80 токенов, для frontier-моделей).
4. `guided` — 8 тулов + `skills/firebird-*` + пошаговый алгоритм (для open-weight моделей, в т.ч. `Qwen/Qwen3.8-27B-FP8`).
5. `reference` — встроенный oracle self-check (проверяет все 16 `reference_sql` без вызовов внешнего LLM).

### Автоматическая классификация провалов и артефакты
Каждый прогон сохраняется в `evals/results/<timestamp>_<model>_<mode>.json` с полной траекторией tool-вызовов и категорией ошибки (`dialect_error`, `schema_hallucination`, `natural_scan`, `logic_mismatch`, `timeout`, `empty_or_parse_error`). Сводка строится командой:
```bash
uv run fb-harness report --output BENCHMARKS.md
```
Подробная таблица результатов — в [`../../BENCHMARKS.md`](../../BENCHMARKS.md).
