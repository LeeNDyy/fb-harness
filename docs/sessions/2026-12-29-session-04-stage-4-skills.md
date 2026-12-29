# Сессия 04 — Реализация Этапа 4 (Пакет Agent Skills `skills/firebird-*`)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Написать 4 рабочих скилла и шаблон доменного глоссария по официальной спецификации Firebird 5.0 (`docs/firebird-5-official-reference.md`), соблюдая строгий Token Budget, проверить упаковку скиллов в wheel и прогнать каждый SQL/PSQL-пример из скиллов через живой Firebird 5.0.4.
- **Закрытые тикеты:** `T4.1` (`DONE`).

---

## Что сделано

### 1. Пакет из 5 компактных `SKILL.md` (всего 438 строк — идеально для `Qwen/Qwen3.8-27B-FP8`)
- `skills/firebird-workflow/SKILL.md` (63 строки) — главный протокол работы агента (разведка метаданных → проверка legacy-зависимостей/исходников → точечный `sample_query` → обязательная петля `PREPARE`/`EXPLAIN` до 3 итераций → режимы доступа и таблица соответствия MCP ↔ CLI `--json`).
- `skills/firebird-sql-dialect/SKILL.md` (123 строки) — таблица «Postgres/MySQL/MSSQL → Firebird 5.0», 3 формы пагинации, `CONTAINING`/`STARTING WITH`/`SIMILAR TO`, ловушка `CHAR(N)` padding, `DATEADD`/`DATEDIFF`, `LIST()` (с ограничением в `OVER (... ORDER BY ...)`), `WITH RECURSIVE`, `WINDOW`, `LATERAL`, новинки FB 5.0 (`IN` до 65 535, многострочный `RETURNING`, `SKIP LOCKED`, `MERGE ... WHEN NOT MATCHED BY SOURCE`), порядок `NULL` в `ORDER BY`.
- `skills/firebird-psql-patterns/SKILL.md` (119 строк) — `SELECTABLE` (`SUSPEND`) vs `EXECUTABLE`, `RECREATE PACKAGE BODY` (запрет `CREATE OR ALTER PACKAGE BODY`), триггеры (`INSERTING`/`UPDATING`/`DELETING`, `IS DISTINCT FROM`, `RDB$GET_CONTEXT`), обработка ошибок `WHEN SQLSTATE` (и пометка `WHEN SQLCODE` как deprecated), `IN AUTONOMOUS TRANSACTION`, `EXECUTE BLOCK`, избегание `SELECT *` и непараметризованного `EXECUTE STATEMENT`.
- `skills/firebird-performance/SKILL.md` (89 строк) — чтение `PLAN` / `EXPLAIN PLAN` (в т.ч. `Filter (preliminary)`), селективность `RDB$STATISTICS` и `SET STATISTICS INDEX`, составные/expression/частичные (`WHERE`, FB 5.0) индексы, переписывание `EXTRACT(...)` → диапазоны, `NOT IN` → `NOT EXISTS`, `OR` → `UNION ALL`, влияние `NULLS LAST/FIRST` на сортировку по индексу, замер реального I/O (`MON$IO_STATS`, `MON$RECORD_STATS`, `MON$STAT_GROUP=1`), OIT–OAT gap и `RDB$PROFILER` / `MON$COMPILED_STATEMENTS`.
- `skills/firebird-domain-glossary-template/SKILL.md` (44 строки) — готовый шаблон доменного глоссария под конкретную БД команды.
- Удалён временный `skills/.gitkeep`.

### 2. Автоматическая валидация скиллов и упаковки (`tests/test_skills.py`)
- Проверка frontmatter (`name`, `description`) и лимита Token Budget (`<= 250` строк на файл).
- Проверка деплоя всех 5 реальных скиллов через `install_harness(target=REDCODE)`.
- Извлечение **всех** блоков ```` ```sql ```` из всех `SKILL.md` и прогон каждого через `lint_sql` (0 ошибок) и `validate_and_explain(..., access_mode=DEV)` против живого Firebird 5.0.4.
- Проверена сборка wheel (`uv build --wheel`): все 5 `fb_harness/bundled_skills/firebird-*/SKILL.md` корректно упакованы внутрь `firebird_agent_harness-0.1.0-py3-none-any.whl`.

---

## Итоговые проверки
- `uv run pytest`: **41 passed in 2.30s**
- `uv run ruff check`: **All checks passed!**
- `uv build --wheel`: все 5 скиллов присутствуют в `fb_harness/bundled_skills/`.
