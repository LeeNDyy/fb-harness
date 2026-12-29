# Архитектура `firebird-agent-harness`

## Зачем нужен harness, а не «просто MCP-сервер»

Большинство LLM обучены на PostgreSQL и MySQL, поэтому при работе с Firebird 5.0 / РЕД База Данных 5 они регулярно допускают 4 класса ошибок:
1. **Диалектные галлюцинации** (`LIMIT`, `ILIKE`, `IFNULL`, `STRING_AGG`, `NOW()`, `SERIAL`, `CREATE OR ALTER PACKAGE BODY`).
2. **Галлюцинации схемы** в больших legacy-базах (`REF_*`, `DOC_*`, `REG_*`, `CHAR(N)` с хвостовыми пробелами, скрытые триггеры).
3. **Ошибки PSQL** (забытый `SUSPEND`, неправильные типы параметров процедур, deprecated `WHEN SQLCODE`).
4. **Провалы производительности** (`NATURAL` full-table scan на больших таблицах).

Голого MCP-сервера с 30–120 инструментами недостаточно: у локальных и open-weight моделей (например, `Qwen/Qwen3.8-27B-FP8` в RedCode) раздутый список инструментов вызывает *context rot* и деградацию выбора тулов.

## Принцип AAA (Analyst → Actor → Auditor) и Token Budget

`firebird-agent-harness` разделяет роли:
- **Analyst (LLM-агент):** читает только нужную часть схемы, генерирует SQL/PSQL.
- **Actor (`mcp_server.py` + `cli.py` + `db.py`):** даёт ровно **8 компактных read/dev инструментов** (плюс 9-й `fb_apply_sql` только в режиме `write`), работая поверх официального стека Firebird Python (`firebird-driver` + `firebird.lib.schema` + `firebird.lib.monitor`).
- **Auditor (`linter.py` + `PREPARE`/`EXPLAIN PLAN` + `MON$IO_STATS` + `evals/`):** детерминированно проверяет синтаксис, план выполнения, реальную цену по страницам/чтениям и безопасность.

## Карта компонентов

```text
src/fb_harness/
├── config.py        # HarnessSettings, режимы restricted/dev/write, FB_CLIENT_LIBRARY
├── db.py            # READ ONLY TPB, SET STATEMENT TIMEOUT, PREPARE/EXPLAIN, MON$IO_STATS, Monitor
├── metadata.py      # Интроспекция поверх firebird.lib.schema (в т.ч. partial/expression indexes) + RDB$DEPENDENCIES
├── guardrails.py    # Токенизация sqlparse, read-only/write проверки, confirm_token, маскирование, audit.jsonl
├── linter.py        # Статический линтер Firebird 5.0 / PSQL (FB001–FB010)
├── mcp_server.py    # MCPServer (mcp 2.x): 8+1 fb_* тулов, stdio и streamable-http (/mcp + /health)
├── installer.py     # Неразрушающий init/uninstall (project/user scope, minimal/guided profile, tomlkit)
└── cli.py           # Полное CLI-зеркало всех 9 тулов с --json + init, uninstall, mcp, seed, eval, report
```

## 8+1 инструментов (единое ядро MCP и CLI `--json`)

| # | MCP-инструмент | CLI-зеркало | Назначение |
|---|---|---|---|
| 1 | `fb_get_db_info` | `fb-harness info --json` | Версия Firebird, ODS, диалект, кодировка, page size, счётчики объектов |
| 2 | `fb_search_objects` | `fb-harness search <q> --json` | Поиск объектов по имени (приоритет) и `RDB$DESCRIPTION` |
| 3 | `fb_get_table_schema` | `fb-harness schema <table> --json` | Колонки, домены, PK, FK, индексы (`RDB$STATISTICS`, `expression_source`, `condition_source`), триггеры |
| 4 | `fb_get_object_source` | `fb-harness source <obj> --json` | Исходник и сигнатура процедуры, триггера, view или пакета (`header` + `body`) |
| 5 | `fb_get_dependencies` | `fb-harness deps <obj> --json` | Двунаправленный граф `RDB$DEPENDENCIES` (`depends_on` / `depended_by`) |
| 6 | `fb_validate_and_explain` | `fb-harness check <sql> --json` | Линтер + `PREPARE` (или откат DDL в `dev`) + `PLAN` / `EXPLAINED PLAN` + предупреждения о `NATURAL` |
| 7 | `fb_sample_query` | `fb-harness sample "<sql>" --json` | Безопасный read-only `SELECT` (до 50 строк), маскирование PII + дельта `MON$IO_STATS` / `MON$RECORD_STATS` |
| 8 | `fb_get_health_snapshot` | `fb-harness health --json` | Срез `MON$`: OIT/OAT gap, активные подключения, топ-5 транзакций и запросов |
| 9 | `fb_apply_sql` *(только `write`)* | `fb-harness apply <sql> [--confirm <tok>]` | Двухфазная запись `dry_run` → `confirm_token` + контроль `FB_MAX_AFFECTED_ROWS` + `audit.jsonl` |

## Почему `firebird-driver` + `firebird-lib` (Reuse-First)
- Вместо ручного парсинга `RDB$FIELD_TYPE` / `RDB$FIELD_SCALE` используется `firebird.lib.schema.Schema`.
- Вместо сырых скриптов мониторинга используется `firebird.lib.monitor.Monitor` (с автоматическим fallback на явные колонки `MON$` при работе со старым системным `libfbclient`).
- Для токенизации SQL в `guardrails.py` и `linter.py` используется `sqlparse`, а для безопасного редактирования `config.toml` без потери комментариев — `tomlkit`.
