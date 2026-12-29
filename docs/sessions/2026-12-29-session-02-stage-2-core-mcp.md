# Сессия 02 — Реализация Этапа 2 (Ядро БД, Guardrails, Линтер и MCP-сервер)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Зафиксировать доступную модель в RedCode (`Qwen/Qwen3.8-27B-FP8`) для будущего бенчмарка, реализовать всё ядро Этапа 2 и подтвердить зелёными unit- и интеграционными тестами против Firebird 5.0.4.
- **Закрытые тикеты:** `T2.1`, `T2.2`, `T2.3`, `T2.4`, `T2.5`, `T2.6` (`DONE`).

---

## Что сделано

1. **Фиксация модели для будущих тестов:**
   - Создан `docs/eval-notes.md` с параметрами модели `Qwen/Qwen3.8-27B-FP8` (RedCode) и её связкой с профилем `guided` и Token Budget.

2. **Обновление `Dockerfile.dev` на нативный клиент Firebird 5.0.4:**
   - Вместо устаревшего Debian Bookworm `libfbclient2` (ветка 3.0, не знающая `TIMESTAMP WITH TIME ZONE` из `MON$DATABASE` в Firebird 5.0) копируем `libfbclient.so.5.0.4` напрямую из `firebirdsql/firebird:5` + `libtommath1`.
   - Это обеспечило нативную работу `firebird.lib.monitor.Monitor(con)` без ошибок `Data type unknown` (при этом в `db.py` также оставлен fallback на явные колонки `MON$` на случай подключения со старым системным клиентом).

3. **Реализованные модули ядра:**
   - `src/fb_harness/guardrails.py` (`T2.3`):
     - `validate_readonly_select()` на токенах `sqlparse` (только одиночный `SELECT` / `WITH ... SELECT`; блокировка multi-statement, DML/DDL, `FOR UPDATE`, `WITH LOCK`, игнорирование комментариев и строковых литералов);
     - `is_dev_rollback_ddl()` и `validate_write_sql()` (жёсткий запрет `DROP DATABASE`, `DELETE`/`UPDATE` без `WHERE`, multi-statement);
     - `ConfirmationStore` (`.fb-harness-pending.json`, детерминированный SHA-256 хэш нормализованного SQL, TTL 5 минут, одноразовое погашение — одинаково работает и в MCP, и в CLI);
     - `mask_rows()` (маскирование чувствительных колонок `***MASKED***`) и `append_audit_log()` (`audit.jsonl`).
   - `src/fb_harness/linter.py` (`T2.4`):
     - 10 детерминированных правил (`FB001`–`FB010`) на токенах `sqlparse`: `LIMIT`/нестандартный `OFFSET`, `ILIKE`, `IFNULL`/`NVL`/`ISNULL`, `AUTO_INCREMENT`/`SERIAL`/`BIGSERIAL`, `STRING_AGG`/`GROUP_CONCAT`, `NOW()`/`GETDATE()`, `RETURNS` без `SUSPEND`, функции над колонками в `WHERE`, `SELECT *` в процедурах/view, `CREATE OR ALTER PACKAGE BODY`.
   - `src/fb_harness/db.py` (`T2.1`):
     - `READONLY_TPB` (`TraAccessMode.READ` + `Isolation.READ_COMMITTED_READ_CONSISTENCY`), `SET STATEMENT TIMEOUT`, `PREPARE` + классический `plan` + `explained_plan` + описание результирующих колонок (`stmt._out_desc`) + автоматический разбор `NATURAL` scan;
     - откат DDL/PSQL в `dev`-режиме в блоке `finally`;
     - `sample_query()` с лимитом до 50 строк, обрезкой ячеек до 500 символов, маскированием PII и замером дельты `MON$IO_STATS` + `MON$RECORD_STATS`;
     - `get_health_snapshot()` поверх `firebird.lib.monitor.Monitor` (`OIT`, `OAT`, `oldest_snapshot`, `next_transaction`, `oat_oit_gap`, активные подключения, топ-5 транзакций/запросов);
     - `apply_sql()` с двойной защитой `restricted`/`dev` -> отказ, `write` + `FB_ALLOW_WRITE=true` -> двухфазный `dry_run`/`confirm_token`, авто-`ROLLBACK` при `affected_rows > FB_MAX_AFFECTED_ROWS` и записью в `audit.jsonl`.
   - `src/fb_harness/metadata.py` (`T2.2`):
     - поверх `firebird.lib.schema.Schema`: `get_db_info()`, `search_objects()` (с приоритетом совпадений по имени над совпадениями в `RDB$DESCRIPTION`), `get_table_schema()` (колонки, домены, PK, FK, индексы с `RDB$STATISTICS` и `expression_source`, триггеры — для таблиц и view), `get_object_source()` (процедуры, триггеры, view, пакеты), `get_dependencies()` (двунаправленный граф `RDB$DEPENDENCIES`).
   - `src/fb_harness/mcp_server.py` (`T2.5`):
     - построен на `mcp.server.mcpserver.MCPServer` (`mcp==2.4.1`, в `mcp 2.x` `FastMCP` переименован в `MCPServer`);
     - 8 базовых `fb_*` тулов в `restricted`/`dev` и 9-й `fb_apply_sql` только при `write_enabled=True`;
     - транспорты `stdio` и `streamable-http` (`/mcp` + `/health`).

4. **Тесты (`T2.6`):**
   - `tests/test_linter.py` (9 unit-тестов)
   - `tests/test_guardrails.py` (7 unit-тестов)
   - `tests/test_metadata_integration.py` (8 интеграционных тестов против Firebird 5.0.4, включая `dev` rollback-DDL, маскирование `INN`, `MON$IO_STATS`, блокировку записи в `restricted` и двухфазную запись + откат по `FB_MAX_AFFECTED_ROWS` в `write`)
   - `tests/test_mcp_tools.py` (3 теста: регистрация 8 vs 9 тулов, `/health` HTTP-роут, живой вызов всех 8 тулов через `MCPServer`)

---

## Технические находки (для доклада и скиллов)
1. В `mcp==2.4.1` (`mcp 2.x`) `FastMCP` переименован в `MCPServer` (`from mcp.server.mcpserver import MCPServer`).
2. В `firebird-lib==2.1.0` все булевы флаги на объектах схемы и монитора (`is_sys_object()`, `is_nullable()`, `is_domain_based()`, `is_unique()`, `is_expression()`, `is_packaged()`, `is_internal()`, `is_active()`, `is_readonly()`) являются **методами**, а не property (за исключением `Trigger.active` и `Procedure.proc_type`).
3. Когда Firebird получает `SELECT ID FROM DOC_ORDERS LIMIT 5`, парсер воспринимает `LIMIT` как алиас таблицы и возвращает `Token unknown - 5` (без слова `LIMIT`). Проброс подсказки линтера (`FB001`) в `error.hint` закрывает эту «слепую зону» нативных ошибок Firebird.

---

## Итоговые проверки
- `uv run pytest`: **31 passed in 1.67s**
- `uv run ruff check`: **All checks passed!**
