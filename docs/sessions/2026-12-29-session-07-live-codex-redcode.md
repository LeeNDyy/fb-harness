# Сессия 07 — Живая проверка в Codex CLI, RedCode и всех режимах доступа

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Разбить историю коммитов на аккуратные английские коммиты в `main` (без push), проверить реальную совместимость с установленным RedCode (`~/.redcode/bin/redcode`), прогнать живой end-to-end сценарий в OpenAI Codex CLI (`codex exec`) против MCP-сервера `firebird-harness`, а также проверить все режимы доступа (`restricted`, `dev`, `write`).

---

## Что проверено вживую

### 1. Реальный RedCode (`~/.redcode/bin/redcode`)
- Проверена схема, которую генерирует нативный `redcode mcp add`:
  - `{"mcp": {"servers": {"<name>": {"type": "local", "command": [...]}}}}` и `{"type": "remote", "url": "..."}` — **100% байт-в-байт совпадает** с тем, что записывает наш `fb-harness init redcode`.
- Доступные модели в RedCode: `redsoft-personal/Qwen/Qwen3.8-27B-FP8`, `redsoft/Qwen/Qwen3.8-27B-FP8`.
- После `redcode reload` RedCode подключился к живому `fb-harness mcp --transport http` (`http://127.0.0.1:3003/mcp`) со статусом:
  - **`✓ firebird-harness  connected`** (`POST /mcp HTTP/1.1 200 OK`).

### 2. Реальный OpenAI Codex CLI (`codex exec` v0.177.4, `gpt-6.2-sol`)
- Подключился к живому `firebird-harness` MCP (`http://127.0.0.1:3003/mcp`) с нашими `AGENTS.md` и `skills/firebird-*`.
- За 27 секунд (12 979 токенов) выполнил полную цепочку из 8 MCP-вызовов без единой ошибки:
  - `fb_get_db_info` → Firebird 5.0.4, 17 таблиц;
  - `fb_search_objects` + `fb_get_table_schema` + `fb_get_object_source`;
  - `fb_get_dependencies` → нашёл `PKG_ORDERS` и `TRG_ORDER_ITEMS_AIUD_RECALC` для `SP_RECALC_ORDER_TOTAL`;
  - `fb_validate_and_explain` → валидный Firebird 5.0 SQL (`FIRST 5`, `IDX_ORDERS_STATUS_DATE`, 0 `NATURAL` scan, 0 предупреждений);
  - `fb_sample_query` → подтвердил маскирование `REF_CONTRAGENTS.INN` → `***MASKED***`.
- **Улучшение по итогам живого прогона Codex:** добавлены MCP `ToolAnnotations` (`readOnlyHint=True, destructiveHint=False` на 8 read-only тулов и `destructiveHint=True` на `fb_apply_sql`), чтобы MCP-клиенты (Codex / RedCode / Claude) знали о безопасности read-only инструментов на уровне протокола.

### 3. Проверка всех режимов доступа по HTTP (`/health`)
- `--access-mode restricted` → `{"access_mode": "restricted", "write_enabled": false}` (8 тулов).
- `--access-mode dev` → `{"access_mode": "dev", "write_enabled": false}` (8 тулов + откат DDL).
- `--access-mode write` без `FB_ALLOW_WRITE=true` → `{"access_mode": "write", "write_enabled": false}` (двойное подтверждение работает).
- `--access-mode write` + `FB_ALLOW_WRITE=true` → `{"access_mode": "write", "write_enabled": true}` (9 тулов).
