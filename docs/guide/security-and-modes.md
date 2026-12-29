# Безопасность и режимы доступа (`restricted` / `dev` / `write`)

Безопасность в `firebird-agent-harness` заложена на уровне драйвера, SQL-токенизатора и транзакций — по умолчанию сервер полностью безопасен даже для подключения к read-only реплике.

## 1. Три явных режима доступа (`FB_ACCESS_MODE` / `--access-mode`)

| Режим | По умолчанию | Чтение и `PREPARE` | Проверка компиляции DDL/PSQL (`ROLLBACK`) | Запись (`fb_apply_sql`) |
|---|:---:|:---:|:---:|:---:|
| **`restricted`** | Да | `READ ONLY` TPB | Запрещена | Не регистрируется в MCP, явный отказ |
| **`dev`** | Нет | `READ ONLY` TPB | Разрешена (`ROLLBACK` в `finally`) | Не регистрируется в MCP, явный отказ |
| **`write`** *(+ `FB_ALLOW_WRITE=true`)* | Нет | `READ ONLY` TPB | Разрешена (`ROLLBACK` в `finally`) | Разрешена только через двухфазное подтверждение |

### Защита на уровне Firebird TPB
Все операции чтения, интроспекции и `fb_sample_query` выполняются в транзакции с явным TPB:
- `TraAccessMode.READ`
- `Isolation.READ_COMMITTED_READ_CONSISTENCY`

Даже если статическая проверка каким-либо образом была бы обойдена, сам движок Firebird на уровне транзакции отклонит любую попытку записи.

## 2. Статические Guardrails (`sqlparse`)

Токенизация через `sqlparse` игнорирует комментарии (`--`, `/* */`) и строковые литералы (`'...'`), исключая как ложные срабатывания, так и обход через comment-smuggling:
- **В `fb_sample_query` (`validate_readonly_select`):** разрешён только одиночный `SELECT` или `WITH ... SELECT`; блокируются множественные стейтменты через `;`, любые DML/DDL (`INSERT`, `UPDATE`, `DELETE`, `MERGE`, `EXECUTE`, `CREATE`, `ALTER`, `DROP`, `GRANT`, `REVOKE`, `SET`), а также блокирующие конструкции `FOR UPDATE` и `WITH LOCK`.
- **В `fb_apply_sql` (`validate_write_sql`):** даже в режиме `write` навсегда заблокированы `DROP DATABASE`, множественные стейтменты и `DELETE` / `UPDATE` без верхнеуровневого `WHERE` (если не передан явный флаг `--allow-unfiltered-dml`).

## 3. Двухфазная запись (`dry_run` → `confirm_token`) и Audit-лог

Включение записи требует **двойного подтверждения**:
```env
FB_ACCESS_MODE=write
FB_ALLOW_WRITE=true
```

Применение изменений всегда идёт в 2 шага:
1. **Фаза 1 (`dry_run=True`, по умолчанию):** прогоняет guardrails, статический линтер и `PREPARE` (или откатную компиляцию DDL), выдаёт предупреждения и одноразовый `confirm_token` (SHA-256 нормализованного SQL, TTL 5 минут, хранится в `.fb-harness-pending.json` — работает одинаково и в MCP, и между вызовами CLI `fb-harness apply`).
2. **Фаза 2 (`dry_run=False` + `confirm_token` / `--confirm <token>`):** проверяет совпадение SQL и погашает токен, выполняет запрос с `SET STATEMENT TIMEOUT`, проверяет `rowcount <= FB_MAX_AFFECTED_ROWS` (по умолчанию `100`; при превышении делает автоматический **`ROLLBACK`**!), и пишет структурированную запись в `audit.jsonl`.

## 4. Ограничение ресурсов и маскирование PII

- **Таймаут:** `FB_STATEMENT_TIMEOUT_SEC` (по умолчанию `5` секунд) передаётся в Firebird 4+/5+ через `SET STATEMENT TIMEOUT`.
- **Лимит строк и ячеек:** `fb_sample_query` ограничивает выборку максимум 50 строками (по умолчанию 20) и обрезает длинные строки/BLOB до 500 символов.
- **Маскирование чувствительных колонок:** regex `FB_MASK_COLUMN_PATTERNS` (по умолчанию `(?i)(pass|pwd|secret|token|hash|passport|snils|inn|card_num)`) автоматически заменяет значения таких колонок (например, `INN`, `API_TOKEN_HASH`) на `"***MASKED***"`.

## 5. Переменные окружения (совместимы с `rdb-mcp-server`)

Полный шаблон — в [`.env.example`](../../.env.example):
- `FIREBIRD_HOST`, `FIREBIRD_PORT` (`3050`), `FIREBIRD_DATABASE`, `FIREBIRD_USER`, `FIREBIRD_PASSWORD`, `FIREBIRD_CHARSET` (`UTF8`)
- `FB_CLIENT_LIBRARY` (опциональный путь к `libfbclient.so` / `libfbclient.dylib` / `fbclient.dll`)
- `FB_ACCESS_MODE`, `FB_ALLOW_WRITE`, `FB_STATEMENT_TIMEOUT_SEC`, `FB_MAX_AFFECTED_ROWS`, `FB_MASK_COLUMN_PATTERNS`
