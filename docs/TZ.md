# Техническое задание: `firebird-agent-harness`

> **Рабочая тема доклада (Firebird Conf 2027, направление 02 — Прикладная разработка):**
> *«Firebird Agent Harness: делаем СУБД родной для AI-разработки»*
>
> **Назначение документа:** Подробное ТЗ для разработки open-source инструмента **Firebird Agent Harness** — комплексной обвязки (MCP-сервер + Agent Skills + детерминированный валидатор + Eval-стенд) для безопасной и безошибочной работы AI-агентов с СУБД **Firebird 5.0 / РЕД База Данных 5**.
> Проект служит практической и доказательной базой для доклада на **Firebird Conf 2027**.

---

## 1. Цель и ключевая идея проекта

Большинство современных LLM хорошо знают PostgreSQL и MySQL, но плохо работают с Firebird:
- галлюцинируют чужой синтаксис (`LIMIT`, `ILIKE`, `IFNULL`, `SERIAL`, `AUTO_INCREMENT`);
- путают имена таблиц и колонок в больших legacy-базах;
- забывают специфику PSQL (`SUSPEND`, `RETURNS`, `EXECUTE BLOCK`, пакеты, `POST_EVENT`, домены);
- генерируют запросы, приводящие к `NATURAL` scan на больших таблицах.

**Решение (`firebird-agent-harness`)** — агент-агностичная обвязка из 4 компонентов:
1. **MCP-сервер + CLI-зеркало** («глаза и безопасный компилятор»): по умолчанию строго Read-Only (`restricted`), даёт агенту точечный доступ к метаданным (`firebird.lib.schema`), исходникам процедур/триггеров, зависимостям, проверке через `PREPARE` + `EXPLAIN PLAN`, реальной I/O-цене (`MON$IO_STATS`) и опциональной двухфазной записи (`write`).
2. **Пакет Agent Skills (`skills/firebird-*`) + `AGENTS.md`** («знание диалекта»): компактные `SKILL.md` с правилами Firebird 5.0 / PSQL и два профиля внедрения (`minimal` для frontier-моделей, `guided` для open-weight / `redcode`).
3. **Статический линтер, хуки и неразрушающий установщик (`fb-harness check` / `init` / `uninstall`)** («ремни безопасности»): детерминированная проверка SQL/PSQL для hooks/CI и безопасное внедрение на компьютер пользователя без повреждения чужих скиллов и конфигов.
4. **Eval Harness (`evals/`)** («испытательный стенд»): Docker-среда с реалистичной тестовой БД Firebird 5.0, набором из 15–20 эталонных задач и раннером на `pydantic-evals` для сравнения моделей (OpenCode Go / локальные LLM vs frontier) в режимах `baseline` / `skills` / `minimal` / `guided`.

**Важное ограничение (Non-Goals):**
- НЕ писать собственный чат/IDE/полноценный UI-агент с нуля. Harness должен подключаться к любым существующим AI-агентам через стандартные протоколы (**MCP**, **Agent Skills**, **CLI hooks**).
- В `evals/` используется только минимальный headless tool-calling цикл (через OpenAI-compatible SDK) для воспроизводимых замеров.

### 1.1. Индустриальные ориентиры и заимствованные паттерны

Архитектура `firebird-agent-harness` опирается на проверенные практики из зрелых AI-обвязок для высоконагруженных СУБД (PostgreSQL, ClickHouse):

- **Три режима доступа (`restricted` / `dev` / `write`)** — *вдохновлено [Crystal DBA `postgres-mcp`](https://github.com/crystaldba/postgres-mcp)*:
  `restricted` (по умолчанию) безопасен даже для read-only реплики; `dev` открывает откатную проверку компиляции PSQL/DDL; `write` (только при двойном подтверждении) открывает двухфазную запись `fb_apply_sql` с `dry_run` и `audit.jsonl`.
- **Паттерн AAA (Analyst → Actor → Auditor) и изолированные копии БД** — *из [PostgresAI](https://github.com/postgres-ai/postgresai) и [Database Lab Engine](https://github.com/postgres-ai/database-lab-engine)*:
  агент не экспериментирует на боевой БД — он предлагает SQL (Analyst), детерминированная обвязка прогоняет его на изолированной копии/стенде (Actor), а линтер + анализатор планов и I/O-метрик выносят объективный вердикт (Auditor).
- **Реальная «цена» запроса (аналог `EXPLAIN ANALYZE BUFFERS`)** — *из PostgresAI / Crystal DBA, адаптировано под Firebird*:
  в Firebird сам `EXPLAIN PLAN` не показывает реальное число прочитанных страниц, поэтому `sample_query` и `evals` снимают дельту `MON$IO_STATS` (`page_reads`, `page_fetches`) и `MON$RECORD_STATS` (`seq_reads`, `idx_reads`) до и после запроса.
- **Строгий Token Budget (экономия контекста)** — *из [Bytebase `DBHub`](https://github.com/bytebase/dbhub) и PostgresAI Skills*:
  минималистичный набор MCP-тулов, компактные JSON-ответы без лишнего шума из `RDB$` и короткие `SKILL.md` (до ~200 строк на файл), чтобы стабильно работали даже небольшие локальные LLM (8B–32B).
- **Декларативные YAML-инструменты (опционально, Post-MVP)** — *из [Google MCP Toolbox](https://mcp-toolbox.dev)*:
  возможность описать в `tools.yaml` список заранее проверенных параметризованных `SELECT`-запросов для безопасной выдачи агентам без произвольного SQL.
- **Траектории и классификация ошибок в бенчмарке** — *из [HarnessSQL](https://github.com/YangHaolin0526/HarnessSQL) и [PGAIBench](https://pgaibench.dev)*:
  логирование всей цепочки tool-вызовов агента и автоматическая категоризация провалов (диалект, схема, план, логика).
- **Дополнительные референсы:** [ClickHouse `mcp-clickhouse`](https://github.com/ClickHouse/mcp-clickhouse), [OpenAI — Harness engineering](https://openai.com/index/harness-engineering-leveraging-codex-in-an-agent-first-world/), [Anthropic — Building effective agents](https://www.anthropic.com/engineering/building-effective-agents).

### 1.2. Аудит экосистемы Firebird и стратегия Reuse-First

Перед началом разработки проведён аудит готовых решений под Firebird (по методологии `reuse-first`), чтобы **не изобретать велосипед** и чётко определить нашу уникальную нишу для Firebird Conf 2027:

#### Что уже существует для Firebird (конкурентный ландшафт):
| Проект | Стек / Лицензия | Что уже умеет | Пробелы (почему не закрывает нашу задачу) |
|---|---|---|---|
| [IBSurgeon/FirebirdConfCalcMCP](https://github.com/IBSurgeon/FirebirdConfCalcMCP) | Go · MIT · v1.0.1 (2026-06) | MCP-обёртка к онлайн-калькулятору конфигов `cc.ib-aid.com` (генерация `firebird.conf` / `databases.conf`) | Узкая утилита только для генерации конфигов (не работает с SQL/PSQL, схемами и планами); у IBSurgeon также есть коммерческий/HQbird-инструмент `fbmcp` |
| [PuroDelphi/mcpFirebird](https://github.com/PuroDelphi/mcpFirebird) (`mcp-firebird`) | TypeScript · MIT · v2.13.0 (2026-10) | ~32 тула, connection pooling, `POST_EVENT`, prepare-only диагностика, EMA-авторизация | Именно голый MCP-сервер (Node.js), не harness: нет `SKILL.md` по PSQL, статического линтера, CLI-зеркала для `redcode`, `MON$IO_STATS` и eval-бенчмарка |
| [danieleteti/mcp-firebird](https://github.com/danieleteti/mcp-firebird) | Delphi · PolyForm Internal Use 1.0.0 · v0.7.1 (2026-12) | Нативный `fbclient`, анализ `PLAN`, советы по индексам, аудит таблиц | Лицензия только для внутреннего использования (не MIT/Apache); стек Delphi; только MCP-сервер без скиллов, CLI-хуков и eval-стенда |
| [marcelofmatos/mcp-server-firebird](https://github.com/marcelofmatos/mcp-server-firebird) | Python · без лицензии · v1.0.19 | Базовый MCP на Python | Устаревший драйвер `fdb` (не актуален для Firebird 4/5), нет лицензии |
| [lucasgabriel0802/firebird-mcp](https://github.com/lucasgabriel0802/firebird-mcp) | MIT · v0.1.0 (2026-10) | Базовая инспекция `PLAN`, multi-DB | Очень ранняя версия, нет скиллов, линтера и eval-стенда |

**Наша уникальная ниша (позиционирование на докладе):**
MCP-серверы для Firebird уже существуют, но **одного MCP мало** — особенно для слабых/локальных моделей (вроде Qwen в `redcode`). Никто в экосистеме Firebird пока не собрал **цельный, компактный Agent Harness**:
1. **Token-Budget ядро** (8+1 тул вместо 32–120+) с двойным интерфейсом **MCP + CLI `--json`**;
2. **Официальный стек Firebird Python** (`firebird-driver` + `firebird-lib`) вместо самодельных парсеров `RDB$` и `MON$`;
3. **Пакет `SKILL.md` + `AGENTS.md`** под Firebird 5.0 / РБД 5 и PSQL;
4. **Детерминированный линтер/хук** (`fb-harness check`) + безопасная двухфазная запись;
5. **Открытый Eval Harness** (стенд мини-ERP + 15–20 задач + честный бенчмарк моделей и сравнение компактного harness против «голой» LLM и опционально против тяжёлых MCP).

#### Карта решений Reuse / Compose / Build:
- **REUSE `firebird-driver` (`>=2.1.2`, MIT) + `firebird-lib` (`>=2.1.0`, MIT):** официальная библиотека команды Firebird уже содержит `firebird.lib.schema` (интроспекция таблиц, колонок, типов, доменов, индексов, констрейнтов, процедур, триггеров, DDL) и `firebird.lib.monitor` (объектная модель над `MON$`). **Не писать вручную декодирование `RDB$FIELD_TYPE`/`SCALE` и сырые запросы к `MON$`** там, где это закрывает `firebird-lib`! Сырой SQL оставляем только для точечного поиска, графа `RDB$DEPENDENCIES` (если не покрыто напрямую) и дельты `MON$IO_STATS`.
- **REUSE `sqlparse` (`>=0.6.1`, BSD-3-Clause):** проверено, что `sqlglot` и `sqlfluff` не поддерживают диалект Firebird из коробки (главный синтаксический судья — живой `PREPARE`). Для безопасной токенизации SQL в `guardrails.py` и `linter.py` (разделение стейтментов, игнорирование комментариев `--`/`/* */` и строковых литералов) используем `sqlparse`, а не хрупкие голые регулярки.
- **REUSE `pydantic-evals` (`>=2.85.0`, MIT):** вместо самописного движка бенчмарка и генератора отчётов используем `Dataset` / `Case` / кастомные `Evaluator`'ы из `pydantic-evals` (уже родная экосистема Pydantic).
- **COMPOSE (опционально для бенчмарка в докладе):** `skills/`, `fb-harness check` и `evals/` проектируются модульно, чтобы можно было сравнить наш компактный MCP (8 тулов) с внешним тяжёлым Firebird MCP (например, `PuroDelphi/mcpFirebird`) на модели Qwen.
- **BUILD (уникальное ядро):** компактный слой `mcp_server.py` + `cli.py` поверх `firebird-lib`, guardrails (`restricted`/`dev`/`write` + `dry_run`/`confirm_token` + `audit.jsonl`), Firebird-правила в `linter.py`, `skills/`, `AGENTS.md` (интеграция с `redcode`), тестовая мини-ERP БД и 15–20 эталонных задач.

---

## 2. Технологический стек (с зафиксированными базовыми версиями и лицензиями)

- **Язык:** Python `>=3.11,<3.14` (рекомендуемая версия разработки — **Python 3.12** через `.python-version`, чтобы все C/Rust-колёса ставились без сборки)
- **Управление зависимостями и сборка:** `uv` + `pyproject.toml` (`hatchling`, с включением `skills/` в wheel)
- **Firebird стек (REUSE):**
  - `firebird-driver>=2.1.2` (MIT) — официальный драйвер Firebird 3/4/5 и РБД
  - `firebird-lib>=2.1.0` (MIT) — официальные модули `firebird.lib.schema` (интроспекция `RDB$`, DDL) и `firebird.lib.monitor` (`MON$`-таблицы)
- **Токенизация SQL (REUSE):** `sqlparse>=0.6.1` (BSD-3-Clause) — безопасный разбор комментариев/литералов/стейтментов в `guardrails.py` и `linter.py`
- **Безопасное редактирование TOML-конфигов (REUSE):** `tomlkit>=0.13.0` (MIT) — сохраняет комментарии и форматирование при мерже `~/.codex/config.toml` в `installer.py`
- **MCP-сервер:** официальный Python SDK `mcp` (`FastMCP`, MIT; транспорт `stdio` по умолчанию + `streamable-http` с эндпоинтами `/mcp` и `/health` для нативной совместимости с RedCode)
- **Конфигурация и схемы:** `pydantic` v2, `pydantic-settings`
- **CLI:** `typer`, `rich`
- **Eval-раннер (REUSE):** `pydantic-evals>=2.85.0` (MIT) + `openai` (для любых OpenAI-compatible API: OpenCode Go, OpenAI, OpenRouter, Ollama, vLLM) + `pyyaml`
- **Тестирование и качество кода:** `pytest`, `ruff`
- **Контейнеризация тестовой БД:** `docker-compose` + образ `firebirdsql/firebird:5.0`

### 2.1. Требования к среде (macOS ARM64 / Linux / `libfbclient`)
- `firebird-driver` использует системную нативную библиотеку **`libfbclient`** (`libfbclient.so` на Linux, `libfbclient.dylib` / `Firebird.framework` на macOS, `fbclient.dll` на Windows).
- В `config.py` обязательно поддерживается опциональная переменная `FB_CLIENT_LIBRARY` (путь к библиотеке, передаваемый в `driver_config.fb_client_library`).
- В `docker-compose.yml` предусматриваются:
  1. сервис `firebird` (`firebirdsql/firebird:5.0`, с корректной работой на `arm64`/`amd64`);
  2. опциональный dev/test-контейнер (`Dockerfile.dev` с установленным `libfbclient2` + `uv`), чтобы интеграционные тесты и `fb-harness` можно было запускать даже на машине без локально установленного `Firebird.framework`.

---

## 3. Целевая структура репозитория

```text
firebird-agent-harness/
├── pyproject.toml
├── README.md
├── AGENTS.md                         # Универсальные правила для CLI-агентов (redcode, Codex, Qwen Code и др.)
├── .env.example
├── docker-compose.yml                # Firebird 5.0 для разработки и eval-стенда
├── src/
│   └── fb_harness/
│       ├── __init__.py
│       ├── config.py                 # Настройки подключения, режимы restricted/dev/write, маскирование
│       ├── db.py                     # Обёртка над firebird-driver + firebird.lib.monitor (TPB, таймауты, PREPARE, MON$)
│       ├── metadata.py               # Интроспекция схемы поверх firebird.lib.schema (+ точечный поиск/RDB$DEPENDENCIES)
│       ├── guardrails.py             # Проверка безопасности SQL (sqlparse), dry-run/confirm_token, маскирование, audit.jsonl
│       ├── linter.py                 # Статический линтер Firebird/PSQL антипаттернов (на базе токенов sqlparse)
│       ├── mcp_server.py             # FastMCP сервер (8 read/dev инструментов + 9-й `apply_sql` в режиме write)
│       ├── installer.py              # Безопасное внедрение `init` / `uninstall` (project & user scope, без затирания чужих файлов)
│       └── cli.py                    # CLI-зеркало всех тулов + `init`, `uninstall`, `mcp`, `check`, `eval`, `seed`
├── skills/                           # Упаковываются в wheel-пакет (hatch/setuptools), чтобы `fb-harness init` работал из любой папки
│   ├── firebird-workflow/
│   │   └── SKILL.md                  # Главный протокол: разведка -> генерация -> PREPARE/PLAN -> ответ
│   ├── firebird-sql-dialect/
│   │   └── SKILL.md                  # Диалект Firebird 5.0 (отличия от Postgres/MySQL, функции, даты)
│   ├── firebird-psql-patterns/
│   │   └── SKILL.md                  # Хранимки, SUSPEND, пакеты, триггеры, EXECUTE BLOCK, ошибки
│   ├── firebird-performance/
│   │   └── SKILL.md                  # Чтение PLAN/EXPLAIN, борьба с NATURAL, индексы, транзакции
│   └── firebird-domain-glossary-template/
│       └── SKILL.md                  # Шаблон бизнес-глоссария под конкретную БД команды
├── integrations/
│   ├── redcode/
│   │   └── README.md                 # Подключение harness к redcode (MCP и fallback CLI + AGENTS.md для Qwen)
│   └── hooks/
│       └── README.md                 # Примеры подключения `fb-harness check` в Claude Code / Cursor / pre-commit
├── evals/
│   ├── schema.sql                    # Схема реалистичной мини-ERP БД (15–20 таблиц, процедуры, триггеры, пакет)
│   ├── seed_db.py                    # Генератор тестовых данных (50k–100k+ строк для честных планов)
│   ├── tasks/                        # YAML-файлы с 15–20 эталонными задачами
│   ├── runner.py                     # Прогонщик на pydantic-evals: baseline / skills / minimal / guided
│   └── report.py                     # Генератор Markdown/JSON сводки и сравнительных таблиц
└── tests/
    ├── test_linter.py
    ├── test_guardrails.py
    ├── test_installer.py             # Тесты неразрушающего init/uninstall (сохранность чужих скиллов, AGENTS.md, MCP-конфигов)
    ├── test_metadata_integration.py  # Интеграционные тесты против Firebird в Docker
    └── test_mcp_tools.py
```

---

## 4. Детальные требования к модулям

### 4.1. Безопасность и работа с БД (`config.py`, `db.py`, `guardrails.py`)

Безопасность — **обязательное требование (P0)**. Сервер по умолчанию должен быть полностью безопасен для подключения к тестовым и read-only копиям продакшн-БД.

1. **Три явных режима доступа (`FB_ACCESS_MODE` / `--access-mode`):**
   - `restricted` *(по умолчанию — безопасен для read-only копий и прод-реплик)*:
     - Все подключения для инспекции и `sample_query` используют TPB с `AccessMode.READ` и `Isolation.READ_COMMITTED_READ_CONSISTENCY` (или `READ_COMMITTED_NO_RECORD_VERSION`).
     - Перед выполнением `sample_query` выполняется статическая проверка текста запроса: разрешены только `SELECT` и `WITH ... SELECT` (запрещены `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `EXECUTE`, `CREATE`, `ALTER`, `DROP`, `GRANT`, `REVOKE`, `SET`, множественные стейтменты через `;`).
     - Проверка компиляции DDL/PSQL через откатываемую транзакцию и инструмент записи отключены.
   - `dev` *(для изолированного стенда / Docker / CoW-клона БД — без сохранения изменений)*:
     - Дополнительно разрешает `fb_validate_and_explain` проверять компиляцию `CREATE OR ALTER PROCEDURE / TRIGGER / VIEW` в отдельной транзакции с **гарантированным `ROLLBACK` в блоке `finally`**.
   - `write` *(только для dev/stage/локальной БД — включается двойным подтверждением: `--access-mode=write` + `FB_ALLOW_WRITE=true` в `.env`)*:
     - Открывает отдельный инструмент **`fb_apply_sql`** для выполнения DDL/DML (создание индексов, процедур, миграций, тестовых вставок/обновлений).
     - **Двухфазная защита (`dry_run` → `confirm_token`):**
       - Фаза 1 (`dry_run=True`, по умолчанию): прогоняет статический линтер + `PREPARE` (или откатную проверку) + возвращает предупреждения и одноразовый `confirm_token` (детерминированный хэш нормализованного SQL с коротким TTL 5 минут, хранимый в локальном файле состояния `.fb-harness-pending.json` — чтобы токен одинаково работал и в долгоживущем MCP, и в отдельных вызовах CLI `fb-harness apply`).
       - Фаза 2 (`dry_run=False` + валидный `confirm_token`): проверяет и погашает токен, выполняет изменение в явной транзакции с таймаутом и лимитом `FB_MAX_AFFECTED_ROWS` (если затронуто больше лимита — автоматический `ROLLBACK`!).
     - **Жёсткие запреты (даже в режиме `write`):** блокировка `DROP DATABASE`, а также `DELETE` / `UPDATE` без `WHERE` (если не передан явный флаг разрешения).
     - **Audit-лог:** каждая попытка и выполненная операция записи фиксируется в локальном `audit.jsonl` (`timestamp`, `mode`, `sql`, `dry_run`, `affected_rows`, `status`, `error`).
2. **Ограничение ресурсов:**
   - Таймаут выполнения запроса (по умолчанию `5` секунд, настраивается через `FB_STATEMENT_TIMEOUT_SEC` и `SET STATEMENT TIMEOUT` в Firebird 4+/5+).
   - Жёсткий лимит строк в `sample_query` (по умолчанию `20`, максимум `50` — применяется на уровне fetch + при возможности обёртка `SELECT FIRST N * FROM (...)` или `fetchmany(limit)`).
   - Обрезка длинных строковых значений / BLOB (например, макс. 500 символов на ячейку).
3. **Маскирование чувствительных данных:**
   - Конфигурируемый список regex-паттернов имён колонок (`FB_MASK_COLUMN_PATTERNS`, по умолчанию: `(?i)(pass|pwd|secret|token|hash|passport|snils|inn|card_num)`).
   - Значения таких колонок в `fb_sample_query` автоматически заменяются на `"***MASKED***"`.
4. **Единые переменные окружения (совместимы с `rdb-mcp-server` от РЕД СОФТ):**
   - `FIREBIRD_HOST`, `FIREBIRD_PORT` (по умолчанию `3050`), `FIREBIRD_DATABASE`, `FIREBIRD_USER`, `FIREBIRD_PASSWORD`, а также опциональные `FB_CLIENT_LIBRARY`, `FB_ACCESS_MODE`, `FB_ALLOW_WRITE`, `FB_STATEMENT_TIMEOUT_SEC`, `FB_MAX_AFFECTED_ROWS`, `FB_MASK_COLUMN_PATTERNS`.

---

### 4.2. MCP-сервер (`mcp_server.py`, `metadata.py`)

Сервер реализуется на `FastMCP` и предоставляет агенту **8 базовых инструментов** (в режимах `restricted`/`dev`) плюс **9-й инструмент записи `fb_apply_sql`** (регистрируется/доступен только в режиме `write`). Все инструменты имеют единый префикс **`fb_`** (чтобы не конфликтовать с другими MCP-серверами в том же агенте). Минималистичный набор в духе DBHub не раздувает контекст и подталкивает агента к пошаговой разведке. Все ответы возвращаются в компактном структурированном JSON.

#### Инструмент 1: `fb_get_db_info()`
- **Описание:** Возвращает общую информацию о базе данных.
- **Выход:** версия Firebird (`MON$DATABASE` / engine version), ODS, SQL-диалект, кодировка по умолчанию (`RDB$CHARACTER_SET_NAME`), page size, количество пользовательских объектов (таблиц, view, процедур, триггеров, пакетов, генераторов).

#### Инструмент 2: `fb_search_objects(query: str, object_types: list[str] | None = None, limit: int = 20)`
- **Описание:** Поиск пользовательских объектов БД по подстроке в имени или описании (`RDB$DESCRIPTION`). Исключает системные объекты (`COALESCE(RDB$SYSTEM_FLAG, 0) = 0`).
- **Поддерживаемые `object_types`:** `table`, `view`, `procedure`, `trigger`, `package`, `generator`.
- **Выход:** список объектов `{name, type, description}` (не более `limit`).

#### Инструмент 3: `fb_get_table_schema(table_name: str)`
- **Описание:** Полный технический профиль таблицы или view (реализуется поверх `firebird.lib.schema.DatabaseSchema`, без ручного декодирования `RDB$FIELD_TYPE`/`SCALE`).
- **Выход:**
  - описание таблицы (`description`);
  - колонки: имя, SQL-тип (из `firebird.lib.schema`), домен, `nullable`, `default_source`, `computed_source`, комментарий;
  - `primary_key` (список колонок);
  - `foreign_keys` (имя ограничения, локальные колонки, целевая таблица и колонки, правила `ON UPDATE / ON DELETE`);
  - `indexes` (имя, колонки, `unique`, `active`, `expression_source`, **`statistics` — селективность из `RDB$STATISTICS`**);
  - `triggers` (имя, тип/событие, `active`, `position`).

#### Инструмент 4: `fb_get_object_source(object_name: str, object_type: str | None = None)`
- **Описание:** Возвращает исходный код и сигнатуру объекта (`procedure`, `trigger`, `view`, `package`).
- **Выход:**
  - для `procedure`: входные и выходные параметры (с типами), `procedure_type` (selectable/executable), `source`, описание;
  - для `trigger`: таблица, событие, активность, позиция, `source`;
  - для `view`: `source`;
  - для `package`: `header_source` и `body_source`.

#### Инструмент 5: `fb_get_dependencies(object_name: str)`
- **Описание:** Двунаправленный граф зависимостей из `RDB$DEPENDENCIES`.
- **Выход:**
  - `depends_on`: список объектов/полей, от которых зависит `object_name`;
  - `depended_by`: список объектов (процедур, триггеров, view и т.д.), которые зависят от `object_name`.

#### Инструмент 6: `fb_validate_and_explain(sql: str)` — *ключевой инструмент петли самопроверки*
- **Описание:** Проверяет синтаксис, существование объектов/колонок и план выполнения запроса **без его запуска** (через `PREPARE`).
- **Логика:**
  1. Запускает статический линтер (`linter.py`) и собирает `lint_warnings`.
  2. Выполняет `PREPARE` в `READ ONLY` транзакции (в режиме `dev`/`write` для DDL/PSQL `CREATE OR ALTER ...` допускает откатную проверку с гарантированным `ROLLBACK` в `finally`).
  3. Если ошибка Firebird — возвращает `{ok: false, error: {message, sqlcode, gdscode, hint}, lint_warnings}`.
  4. Если `PREPARE` успешен — извлекает:
     - классический `plan` и расширенный `explained_plan`;
     - список результирующих колонок (имена и типы);
     - автоматический разбор плана: `warnings` (например, список таблиц с `NATURAL` scan).
  5. Возвращает `{ok: true, plan, explained_plan, columns, warnings, lint_warnings}`.

#### Инструмент 7: `fb_sample_query(sql: str, limit: int = 20)`
- **Описание:** Безопасно выполняет `SELECT` в `READ ONLY` транзакции с таймаутом и лимитом строк, чтобы агент мог увидеть реальный формат данных **и реальную I/O-цену запроса**.
- **Замер реальной нагрузки (аналог `EXPLAIN ANALYZE BUFFERS`):** при наличии прав на `MON$`-таблицы до и после выполнения запроса снимается дельта по текущему `CURRENT_CONNECTION` из `MON$IO_STATS` (`page_reads`, `page_fetches`, `page_marks`) и `MON$RECORD_STATS` (`seq_reads`, `idx_reads`). Это позволяет агенту и eval-стенду видеть реальное количество чтений, а не только текст `PLAN`.
- **Выход:** `{ok, columns, rows, row_count, truncated, execution_ms, masked_columns, io_stats}`.
- Сериализация: корректно преобразует `Decimal`, `date`, `datetime`, `time`, `bytes` в JSON-совместимые типы.

#### Инструмент 8: `fb_get_health_snapshot()`
- **Описание:** Компактный диагностический срез состояния БД поверх `firebird.lib.monitor` (`MON$`-таблицы; аналог health-проверок в `postgres-mcp`).
- **Выход:** ключевые метрики транзакций (`oldest_transaction / OIT`, `oldest_active / OAT`, `oldest_snapshot`, `next_transaction` и вычисленный разрыв `oat_oit_gap`), число активных подключений (`MON$ATTACHMENTS`), топ-5 самых долгих активных запросов/транзакций (`MON$STATEMENTS` / `MON$TRANSACTIONS`) и простые флаги-предупреждения (например, большой разрыв OIT–OAT, тормозящий сборку мусора).

#### Инструмент 9 (только в режиме `write`): `fb_apply_sql(sql: str, dry_run: bool = True, confirm_token: str | None = None)`
- **Описание:** Безопасное применение DML/DDL-изменений (создание индекса, `CREATE OR ALTER PROCEDURE`, вставка/обновление тестовых данных) с двухфазным подтверждением и аудит-логом.
- **Поведение:**
  - В режимах `restricted` и `dev` возвращает явный отказ `{ok: false, error: "Write mode is disabled"}`.
  - При `dry_run=True` (по умолчанию): проверяет guardrails (запрет `DROP DATABASE`, `DELETE`/`UPDATE` без `WHERE`), прогоняет линтер и `PREPARE`/откатную проверку, выдаёт `{ok: true, dry_run: true, warnings, confirm_token}`.
  - При `dry_run=False`: проверяет `confirm_token`, выполняет SQL в транзакции с `STATEMENT TIMEOUT`, контролирует `rowcount <= FB_MAX_AFFECTED_ROWS` (иначе `ROLLBACK`), пишет запись в `audit.jsonl` и возвращает `{ok: true, committed: true, affected_rows, execution_ms}`.

*(Дополнительные Post-MVP расширения вроде YAML-инструментов см. в Разделе 7.)*

---

### 4.3. Статический линтер и CLI (`linter.py`, `cli.py`)

#### Статический линтер (`linter.py`)
Быстрая проверка текста SQL/PSQL без похода в БД (и в дополнение к `PREPARE`). Использует токенизацию `sqlparse`, чтобы не срабатывать ложно на слова внутри комментариев и строковых литералов. Должен ловить типовые ошибки LLM:
- Использование `LIMIT` / `OFFSET` в стиле MySQL/Postgres вместо `FIRST/SKIP` или стандартного `OFFSET ... ROWS FETCH NEXT ... ROWS ONLY`.
- Использование `ILIKE` вместо `CONTAINING` / `STARTING WITH`.
- Использование `IFNULL`, `NVL`, `ISNULL` вместо `COALESCE`.
- Использование `AUTO_INCREMENT` / `SERIAL` вместо `GENERATED BY DEFAULT AS IDENTITY` или `GENERATOR`/`SEQUENCE`.
- Использование `STRING_AGG` / `GROUP_CONCAT` вместо `LIST()`.
- Использование `NOW()` / `GETDATE()` вместо `CURRENT_TIMESTAMP`.
- Процедура с `RETURNS (...)`, но без `SUSPEND` (предупреждение, если ожидается selectable-процедура).
- Функции над колонками в `WHERE` (например, `UPPER(col) = ...`, `EXTRACT(YEAR FROM col) = ...`) — предупреждение о риске промаха мимо обычного индекса.
- Использование `SELECT *` в хранимых процедурах/вьюхах (warning).

Каждое правило возвращает: `{code, severity ("error"|"warning"), message, suggestion}`.

#### CLI (`fb-harness`) — единое ядро, два интерфейса (MCP + CLI-first)
Все 9 операций MCP должны дублироваться как обычные консольные команды с поддержкой флага `--json`. Это позволяет подключать harness **к любому CLI-агенту (включая `redcode`)**, даже если агент пока не поддерживает MCP и умеет только запускать shell-команды:
- `fb-harness init --target codex|claude-code|cursor|redcode|all [--scope project|user] [--profile minimal|guided] [--dry-run] [--force]` — безопасное неразрушающее внедрение скиллов, блока `AGENTS.md` и MCP-конфига в проект или глобально на компьютер пользователя (`minimal` — для топовых frontier-моделей, `guided` — для open-weight / бюджетных моделей вроде OpenCode Go).
- `fb-harness uninstall --target codex|claude-code|cursor|redcode|all [--scope project|user] [--dry-run]` — аккуратное удаление только файлов/блоков `fb-harness` без затрагивания чужих настроек.
- `fb-harness mcp [--access-mode restricted|dev|write] [--transport stdio|http] [--port 8000]` — запуск MCP-сервера.
- `fb-harness info [--json]` — общая информация о БД (`fb_get_db_info`).
- `fb-harness search <query> [--type ...] [--json]` — поиск объектов (`fb_search_objects`).
- `fb-harness schema <table_name> [--json]` — схема таблицы, индексы и `RDB$STATISTICS` (`fb_get_table_schema`).
- `fb-harness source <object_name> [--json]` — исходник процедуры/триггера/view/пакета (`fb_get_object_source`).
- `fb-harness deps <object_name> [--json]` — зависимости (`fb_get_dependencies`).
- `fb-harness check <path.sql | -> [--no-db] [--fail-on-natural] [--json]` — линтер + `fb_validate_and_explain` (exit code `0`/`1`, готово для hooks и CI).
- `fb-harness sample "<sql>" [--limit 20] [--json]` — безопасный `fb_sample_query` + `MON$` I/O-метрики.
- `fb-harness health [--json]` — диагностический срез `fb_get_health_snapshot`.
- `fb-harness apply <path.sql | -> [--confirm <token>] [--access-mode write]` — двухфазная запись `fb_apply_sql` (без `--confirm` всегда работает в `dry-run`).
- `fb-harness seed` — создание и наполнение тестовой БД для стенда.
- `fb-harness eval --mode baseline|skills|minimal|guided --model <name> [--base-url <url>]` — запуск бенчмарка.

---

### 4.4. Пакет Agent Skills (`skills/`)

Каждый файл оформляется в стандарте `SKILL.md` с YAML frontmatter (`name`, `description`) и максимально конкретными, компактными инструкциями без «воды». **Правило Token Budget:** каждый скилл должен укладываться примерно в **150–250 строк** (чтобы не перегружать контекстное окно и хорошо работать даже на локальных моделях 8B–32B):

1. **`skills/firebird-workflow/SKILL.md`** — главный оркестрирующий скилл:
   - Запрет угадывать имена таблиц/колонок — сначала `fb_search_objects` + `fb_get_table_schema`.
   - При работе с legacy-логикой проверять `fb_get_object_source` и `fb_get_dependencies`.
   - **Обязательный шаг:** любой сгенерированный запрос прогонять через `fb_validate_and_explain`. Если есть ошибка или неожиданный `NATURAL` scan — исправить до ответа пользователю (до 3 итераций).
   - При сомнениях в формате значений (статусы, коды) сделать точечный `fb_sample_query`.
2. **`skills/firebird-sql-dialect/SKILL.md`** — шпаргалка Firebird 5.0 / РБД 5:
   - Таблица «Postgres/MySQL → Firebird 5.0».
   - Пагинация (`FIRST/SKIP`, `ROWS`, `OFFSET ... FETCH`), `CONTAINING`, `STARTING WITH`, `SIMILAR TO`, `LIST()`, `MERGE`, `RETURNING`, оконные функции, рекурсивные CTE, работа с `CHAR` padding и `NULL`, `DATEADD`/`DATEDIFF`, `RDB$GET_CONTEXT`/`RDB$SET_CONTEXT`.
3. **`skills/firebird-psql-patterns/SKILL.md`** — паттерны PSQL:
   - Разница `SELECTABLE` (`SUSPEND`) vs `EXECUTABLE` процедур.
   - `EXECUTE BLOCK`, пакеты (`CREATE PACKAGE`), триггеры (`NEW`/`OLD`, `INSERTING`/`UPDATING`/`DELETING`), исключения (`WHEN SQLCODE / GDSCODE / ANY DO`), `IN AUTONOMOUS TRANSACTION DO`, избегание `EXECUTE STATEMENT` без нужды.
4. **`skills/firebird-performance/SKILL.md`** — производительность:
   - Как читать `PLAN` / `EXPLAIN PLAN` Firebird.
   - Индексы и `RDB$STATISTICS` (что означают числа селективности: чем меньше, тем лучше).
   - Как переписывать `OR` в `UNION ALL`, `NOT IN` в `NOT EXISTS`, диапазоны дат вместо `EXTRACT(...)` в `WHERE`, expression-индексы.
5. **`skills/firebird-domain-glossary-template/SKILL.md`** — шаблон, куда команда разработки вписывает доменные правила своей БД.

---

### 4.5. Тестовая БД и Eval Harness (`evals/`)

#### Тестовая БД (`evals/schema.sql` + `evals/seed_db.py`)
Реалистичная мини-ERP («Учёт заказов, склада и контрагентов»), имитирующая реальные legacy-особенности Firebird:
- **15–20 таблиц** с неочевидными, но реалистичными именами и `RDB$DESCRIPTION` (например: `DOC_ORDERS`, `DOC_ORDER_ITEMS`, `REF_CONTRAGENTS`, `REF_PRODUCTS`, `REF_WAREHOUSES`, `REG_STOCK_MOVES`, `DOC_PAYMENTS`, `REF_STATUSES`, `SYS_AUDIT_LOG`, `REF_MANAGERS`, `REF_BRANCHES` и др.).
- **Домены** (`D_ID`, `D_MONEY`, `D_FLAG`, `D_CODE`), PK, FK, составные индексы и намеренно 1–2 «подводных» кейса (например, `CHAR` с пробелами, составной индекс в определённом порядке колонок, expression-индекс).
- **Объекты PSQL:** 5–6 хранимых процедур (часть selectable с `SUSPEND`, часть executable), 3–4 триггера (в т.ч. аудит и скрытый пересчёт суммы заказа), 2–3 view, 1 пакет (`PKG_ORDERS`).
- **Объём данных (`seed_db.py`):** 50 000–100 000+ записей в `DOC_ORDERS` / `DOC_ORDER_ITEMS` / `REG_STOCK_MOVES` с детерминированным `random.seed(42)` — чтобы `NATURAL` scan и индексный доступ давали реальную разницу в плане и времени.
- Важно: после сидирования обязательно выполнить `SET STATISTICS INDEX ...` для всех индексов, чтобы `RDB$STATISTICS` была актуальной.

#### Набор эталонных задач (`evals/tasks/*.yaml`) — минимум 15 задач
Категории:
1. **Диалектные ловушки (4 задачи):** пагинация, регистронезависимый поиск подстроки, склейка строк (`LIST`), работа с датами/интервалами.
2. **Сложная аналитика по схеме (4 задачи):** CTE, оконные функции, джойны через 4–5 таблиц, правильная интерпретация статусов (нужно подсмотреть через `sample_query` или `RDB$DESCRIPTION`).
3. **Оптимизация / планы (3 задачи):** написать запрос или переписать медленный запрос так, чтобы убрать `NATURAL` scan по большой таблице.
4. **PSQL (2–3 задачи):** написать selectable-процедуру с `SUSPEND` или отрефакторить существующую процедуру из БД.
5. **Разведка и Impact Analysis (2 задачи):** найти все объекты, которые сломаются при изменении конкретной колонки/процедуры (`RDB$DEPENDENCIES`), или найти скрытую логику в триггере.

Формат каждой задачи (`YAML`):
```yaml
id: "01_top_overdue_orders"
category: "analytics"
difficulty: "medium"
prompt: "Выведи топ-10 контрагентов по сумме просроченных неоплаченных заказов за 2025 год..."
reference_sql: "SELECT FIRST 10 ..."
checks:
  must_prepare: true
  compare_result: true
  forbid_natural_on: ["DOC_ORDERS", "DOC_ORDER_ITEMS"]
  lint_zero_errors: true
```

#### Раннер и отчёт (`evals/runner.py`, `evals/report.py`)
Реализуется поверх **`pydantic-evals`** (`Dataset`, `Case`, кастомные `Evaluator`'ы: `PreparePassEvaluator`, `ResultMatchEvaluator`, `NoNaturalScanEvaluator`, `IoEfficiencyEvaluator`, `LintCleanEvaluator`) — без написания самописного фреймворка агрегации с нуля:
- Четыре базовых режима прогона одной и той же модели (+ опциональный 5-й для сравнения):
  1. `baseline` — только промпт задачи + минимальный список имён таблиц (имитация обычного чата с LLM).
  2. `skills` — промпт + загрузка `skills/` в системный промпт (без MCP).
  3. `minimal` *(профиль для frontier-моделей)* — только компактные MCP/CLI инструменты (8 тулов) + ультракороткий системный блок (~80 токенов), **без** навязанных пошаговых скриптов и тяжёлых скиллов в системном промпте.
  4. `guided` *(профиль для open-weight / бюджетных моделей)* — инструменты + `skills/` + пошаговый алгоритм `AGENTS.md` + строгие подсказки линтера в agentic loop (до `max_turns=10`).
  5. *(Опционально для доклада)* `heavy_mcp` — сравнение с внешним многоинструментальным Firebird MCP (например, `PuroDelphi/mcpFirebird`) на модели Qwen для демонстрации эффекта Token Budget.
- **Целевая матрица моделей для бенчмарка (через `--base-url` / OpenAI-compatible API):**
  - **OpenCode Go / open-weight линейка** (доступна через подписку OpenCode Go \$10/мес или локально через Ollama/vLLM): **Qwen** (Qwen3.8 Max / Flash), **DeepSeek** (V4 Pro / V4.1 Flash), **GLM** (5.4 / 5.3 Flash), **Kimi** (K3 / K3.2 Flash), **MiniMax** (M3 / M3.1 Flash).
  - **Frontier-модели** (топовые облачные модели): для честной проверки гипотезы *«для слабых/open-weight моделей выигрывает `guided`, а для frontier-моделей — урезанный `minimal` без перегруза контекста»*.
- Метрики по каждому прогону:
  - `prepare_pass_rate` (%)
  - `exact_result_rate` (%) — нормализованное сравнение результата выборки с `reference_sql`
  - `good_plan_rate` (%) — отсутствие запрещённых `NATURAL` scans
  - `io_efficiency` — среднее число `page_fetches` и `seq_reads` по сравнению с эталонным запросом (из `MON$IO_STATS` / `MON$RECORD_STATS`)
  - `lint_clean_rate` (%)
  - `avg_iterations`, `total_tokens`, `avg_latency_sec`
- **Траектории и разбор провалов:** для каждой задачи сохраняется полная цепочка вызовов инструментов (trajectory) и автоматическая категория ошибки (`dialect_error`, `schema_hallucination`, `natural_scan`, `logic_mismatch`, `timeout`) — готовая база для графиков и разбора фейлов на докладе.
- Выгрузка результатов в `evals/results/<timestamp>_<model>_<mode>.json` и сводная Markdown-таблица сравнения всех прогонов (`evals/report.py`).

---

### 4.6. Профили харнеса (`minimal` vs `guided`) и интеграция с `redcode` / OpenCode Go

Важный инженерный принцип проекта (и одна из центральных тем доклада): **одинаковый тяжёлый harness не оптимален для всех классов моделей**. Топовые frontier-модели страдают от избыточного микроменеджмента и раздутого контекста (*over-scaffolding / context rot*), тогда как open-weight / бюджетным моделям (в т.ч. из подписки **OpenCode Go** в `redcode`: Qwen, DeepSeek, GLM, Kimi, MiniMax) чёткая структура и шпаргалки диалекта дают кратный прирост качества.

Поэтому `firebird-agent-harness` поддерживает **два профиля внедрения (`--profile`)**:
1. **`minimal` (для топовых frontier-моделей):**
   - Подключаются только **инструменты** (MCP/CLI: схема, зависимости, `PREPARE`/`EXPLAIN`, `sample_query`, `health`, guardrails) + **ультракороткий блок `AGENTS.md` (~80 токенов)**.
   - Скиллы ставятся как опциональные справочники (читаются по запросу, не навязывая жёсткий скрипт рассуждений).
   - Модель сама планирует работу; harness даёт ей только то, чего она физически не может знать — живую схему, компилятор `PREPARE` и ремни безопасности.
2. **`guided` (для open-weight / локальных моделей и `redcode` на базе OpenCode Go):**
   - Полный пакет `skills/` (диалект Firebird 5.0, PSQL, производительность) + явный пошаговый алгоритм в `AGENTS.md` (~250 токенов) + статический линтер с подсказками замен и хук `fb-harness check`.
   - **Нативная интеграция с RedCode (РЕД СОФТ, `integrations/redcode/README.md`):**
     - **Навыки (`SKILL.md`):** `.redcode/skills/firebird-*/SKILL.md` (project) или `~/.config/redcode/skills/firebird-*/SKILL.md` (user, Linux/macOS); вызываются в RedCode через `@firebird-workflow` или `/skills`.
     - **Пользовательские команды RedCode (`commands/`):** `.redcode/commands/fb-check.md`, `fb-health.md` (с инъекцией вывода через `` !`fb-harness health --json` ``), `fb-explain.md` (project) или `~/.config/redcode/commands/` (user).
     - **Правила (`AGENTS.md`):** `./AGENTS.md` (project) или `~/.config/redcode/AGENTS.md` (user) — обновляются строго внутри маркеров.
     - **Подключение MCP (поддерживаются оба варианта):**
       - **Локальный `stdio` (основной, без лишних портов):** запись в `mcp.servers` файла `redcode.json`/`redcode.jsonc`: `{"firebird-harness": {"type": "local", "command": ["fb-harness", "mcp", "--access-mode", "restricted"]}}` или командой `redcode mcp add firebird-harness [--global] -- fb-harness mcp --access-mode restricted`.
       - **Удалённый / Docker HTTP:** `fb-harness mcp --transport http --port 3003` (`/mcp` и `/health`), затем `redcode mcp add firebird-harness --url http://127.0.0.1:3003/mcp [--global]`.
       - **CLI-fallback:** `fb-harness search / schema / check / sample --json` + `redcode reload`.
     - **Совместимость с `rdb-mcp-server`:** используем те же имена env-переменных (`FIREBIRD_HOST`, `FIREBIRD_PORT`, `FIREBIRD_DATABASE`, `FIREBIRD_USER`, `FIREBIRD_PASSWORD`), а наши навыки `firebird-*` работают и поверх `fb-harness`, и рядом с корпоративным `rdb-mcp-server`.

---

### 4.7. Внедрение на компьютер пользователя (`installer.py`: `init` / `uninstall`)

Утилита должна устанавливаться одной командой (`uv tool install firebird-agent-harness` / `pipx install`) и уметь внедряться как в конкретный проект, так и **глобально на компьютер пользователя**, **не повреждая существующие скиллы, `AGENTS.md` и MCP-конфиги**.

#### 1. Упаковка ресурсов в пакет
- Все файлы из `skills/firebird-*/SKILL.md` и шаблон блока `AGENTS.md` включаются внутрь Python wheel (через `pyproject.toml`), чтобы `fb-harness init` работал из любой директории без клонирования репозитория.

#### 2. Области установки (`--scope`)
- `--scope project` *(по умолчанию)*: ставит в текущий репозиторий (`.agents/skills/firebird-*`, `.claude/skills/firebird-*`, `.redcode/skills/firebird-*`, `.redcode/commands/fb-*.md`, `./AGENTS.md`, `.mcp.json`, `.env.fb-harness.example`).
- `--scope user` *(внедрение на компьютер пользователя глобально)*: ставит в пользовательские каталоги ОС (`~/.agents/skills/firebird-*`, `~/.claude/skills/firebird-*`, `~/.config/redcode/skills/firebird-*`, `~/.config/redcode/commands/fb-*.md`, `~/.config/redcode/AGENTS.md` и пользовательский MCP-конфиг выбранного агента). После `--target redcode` выводит подсказку выполнить `redcode reload`.

#### 3. Жёсткие гарантии безопасности (Non-Destructive & Idempotent)
1. **Изоляция скиллов по префиксу `firebird-*`:**
   - Установщик создаёт/обновляет **только** подпапки с префиксом `firebird-*` (например, `firebird-workflow`, `firebird-sql-dialect`, `firebird-psql-patterns`, `firebird-performance`).
   - Все остальные пользовательские скиллы в `~/.agents/skills/` или `~/.claude/skills/` (например, `codex-review`, `reuse-first` и др.) **никогда не читаются, не изменяются и не удаляются**.
   - Если папка `firebird-*` уже существует и отличается по хэшу от версии из пакета — без `--force` не перезаписывается (выводится предупреждение).
2. **Бережное обновление `AGENTS.md` (и `CLAUDE.md`) через маркеры:**
   - **Запрещено перезаписывать существующий `AGENTS.md` целиком!**
   - Наш компактный блок (~80 или ~250 токенов) всегда оборачивается в уникальные HTML-комментарии (парсер ищет регуляркой `<!-- fb-harness:start(?:\s+[^>]*)? --> ... <!-- fb-harness:end -->`):
     ```markdown
     <!-- fb-harness:start profile=minimal|guided -->
     ... правила работы с Firebird 5.0 через fb-harness ...
     <!-- fb-harness:end -->
     ```
   - Если файла нет — создаётся с этим блоком.
   - Если файл уже есть и маркеров нет — блок **дописывается в конец файла** с сохранением 100% пользовательского текста.
   - Если маркеры уже есть — обновляется **только текст между маркерами** (повторный `fb-harness init` идемпотентен и не создаёт дублей, а переключение `--profile` меняет только этот блок).
3. **Аккуратный merge MCP-конфигов (JSON / TOML через `tomlkit`):**
   - Парсит существующий конфиг агента, добавляет/обновляет **только запись `firebird-harness`** в секции MCP-серверов, сохраняя все остальные MCP-серверы и настройки пользователя.
   - Перед изменением любого существующего конфига создаёт резервную копию (`<file>.fb-harness.bak`).
4. **Режим предпросмотра (`--dry-run`) и чистый откат (`fb-harness uninstall`):**
   - `--dry-run` показывает точный список файлов/секций, которые будут затронуты, без записи на диск.
   - `fb-harness uninstall` удаляет **только** папки `firebird-*`, блок между `<!-- fb-harness:start --> ... <!-- fb-harness:end -->` и ключ `firebird-harness` из MCP-конфига (если после удаления блока `AGENTS.md` стал полностью пустым — сообщает об этом, не удаляя пользовательский контент).

#### 4. Базовые шаблоны блока для `AGENTS.md` (под два профиля)

**Профиль `minimal` (~80 токенов — для топовых frontier-моделей, минимум контекста, без микроменеджмента):**
```markdown
<!-- fb-harness:start profile=minimal -->
## Firebird Database (`fb-harness`)
This project uses **Firebird 5.0** (not Postgres/MySQL). For any DB/SQL/PSQL task, use `fb_*` MCP tools (or `fb-harness ... --json`) to inspect real schema/plans and verify SQL via `fb_validate_and_explain` before replying. Keep queries read-only unless write mode is explicitly requested.
<!-- fb-harness:end -->
```

**Профиль `guided` (~250 токенов — для open-weight / бюджетных моделей из OpenCode Go и `redcode`):**
```markdown
<!-- fb-harness:start profile=guided -->
## Firebird Database Rules (`fb-harness`)
When working with Firebird / Red Database (`.fdb`, `.sql`, PSQL, query plans, `RDB$`/`MON$`):
- Do NOT guess table/column names or scan unrelated project files for DB schema.
- Follow Firebird 5.0 dialect (`FIRST/SKIP` or `OFFSET...FETCH` instead of `LIMIT`, `CONTAINING` instead of `ILIKE`, `COALESCE` instead of `IFNULL`, `LIST()` instead of `STRING_AGG`).
- Workflow:
  1. Discover objects via `fb_search_objects` / `fb_get_table_schema` (or `fb-harness search` / `schema --json`).
  2. Read procedures/triggers/dependencies via `fb_get_object_source` and `fb_get_dependencies` before editing legacy logic.
  3. Always verify generated SQL/PSQL via `fb_validate_and_explain` (or `fb-harness check`); fix `PREPARE` errors and unintended `NATURAL` scans (max 3 retries).
  4. Use `fb_sample_query` (read-only, max 20 rows) only when status codes/data formats are unclear.
  5. Never modify DB data unless explicitly asked AND `write` mode (`fb_apply_sql` with `dry_run` confirmation) is enabled.
<!-- fb-harness:end -->
```

---

## 5. Поэтапный план реализации (Roadmap)

Агенту-разработчику рекомендуется идти строго последовательно, закрывая каждый этап тестами:

- **Этап 1. Базовая инфраструктура и стенд (делаем в первую очередь)**
  - Инициализация `pyproject.toml` (`uv`, Python 3.12, `hatchling` с упаковкой `skills/`), `.python-version`, конфиг `ruff` и `pytest`, `.env.example`.
  - `docker-compose.yml` с Firebird 5.0 (+ `Dockerfile.dev` / dev-профиль с `libfbclient2` для запуска тестов на любой ОС без локального `Firebird.framework`).
  - `evals/schema.sql` и `evals/seed_db.py` (детерминированное наполнение 50k–100k+ строк + `SET STATISTICS`).
  - Smoke-проверка: Firebird 5.0 поднимается, `firebird-driver` + `firebird-lib` успешно подключаются и читают схему.
- **Этап 2. Ядро БД, Guardrails, Линтер и MCP-сервер**
  - `config.py`, `db.py` (на базе `firebird-driver` + `firebird.lib.monitor`), `metadata.py` (на базе `firebird.lib.schema`).
  - `guardrails.py` (на базе `sqlparse`, включая `dry_run`/`confirm_token` через `.fb-harness-pending.json` и `audit.jsonl`) и `linter.py`.
  - `mcp_server.py` (8 read/dev инструментов `fb_*` + `fb_apply_sql` в режиме `write`).
  - Unit- и интеграционные тесты против поднятого контейнера Firebird 5.0 (включая блокировку записи в `restricted` и двухфазную запись в `write`).
- **Этап 3. CLI-зеркало, установщик (`init`/`uninstall`) и интеграции**
  - `installer.py` (на базе `tomlkit` для TOML и безопасного merge JSON/маркеров) + `tests/test_installer.py` (неразрушающий `init`/`uninstall` в `--scope project|user` и `--profile minimal|guided`, `--dry-run`, маркеры `AGENTS.md`, префикс `firebird-*`, `.bak`).
  - `cli.py` (полное CLI-зеркало всех 9 MCP-тулов с `--json` + `init`, `uninstall`, `mcp`, `check`, `apply`, `seed`).
  - `AGENTS.md`, `integrations/redcode/README.md` и `integrations/hooks/README.md`.
- **Этап 4. Пакет Agent Skills (`skills/firebird-*`)**
  - Написание 4 рабочих скиллов + шаблона доменного глоссария в `skills/firebird-*/SKILL.md` (соблюдая Token Budget 150–250 строк).
  - Проверка всех примеров SQL/PSQL внутри скиллов через `fb-harness check` против тестовой БД.
- **Этап 5. Eval Harness (`pydantic-evals`)**
  - Написание 15–20 эталонных задач в `evals/tasks/`, валидация всех `reference_sql` против тестовой БД.
  - Реализация `evals/runner.py` и `evals/report.py` поверх `pydantic-evals`.
  - Первый контрольный прогон (`baseline` / `skills` / `minimal` / `guided`) на OpenCode Go (Qwen/DeepSeek/GLM/Kimi/MiniMax) и frontier-модели.
- **Этап 6. Финализация, ревью и документация**
  - Подробный `README.md` (быстрый старт за 3 минуты, архитектура, примеры подключения к `redcode` / Codex / Claude Code / Cursor, таблица результатов бенчмарка).
  - Финальное ревью безопасности и кода (`codex-review`).

---

## 6. Критерии приёмки (Definition of Done)

1. `docker compose up -d && uv run fb-harness seed` с нуля поднимает Firebird 5.0 и создаёт реалистичную БД за < 60 секунд.
2. Все 8 read/dev MCP-инструментов (`fb_*`) и их CLI-аналоги (`--json`) работают без ошибок на тестовой БД; в режиме `restricted` любые попытки записи гарантированно блокируются, а в режиме `write` инструмент `fb_apply_sql` требует двухфазного подтверждения (`dry_run` → `confirm_token`), блокирует `DELETE`/`UPDATE` без `WHERE` и пишет `audit.jsonl`.
3. `uv run fb-harness check` корректно ловит диалектные ошибки (`LIMIT`, `ILIKE` и др.), показывает `EXPLAIN PLAN` и возвращает ненулевой exit code при ошибках.
4. Все `reference_sql` в `evals/tasks/` проходят проверку `must_prepare`, `forbid_natural_on` и `lint_zero_errors`.
5. `pytest` проходит полностью (зелёные unit- и интеграционные тесты), `ruff check` без ошибок.
6. Harness успешно работает как минимум в двух связках: с MCP-агентом (Claude Code / Cursor / Antigravity) и с CLI-агентом (`redcode` / Qwen CLI через MCP или CLI + `AGENTS.md`).
7. `fb-harness init` и `fb-harness uninstall` (в обоих режимах `--scope project|user` и `--profile minimal|guided`) полностью идемпотентны, работают с `--dry-run` и **не затрагивают** существующие пользовательские скиллы, остальной текст `AGENTS.md` и другие MCP-серверы в конфигах (покрыто `tests/test_installer.py`).


---

## 7. Идеи на будущее (Post-MVP / надстройки для усиления проекта и доклада)

> **Принцип:** эти фичи **не входят в обязательный MVP** (чтобы не раздуть объём до подачи заявки), но заложены как готовый бэклог расширений — если коллегам или программному комитету захочется больше инженерной глубины, любую из них можно быстро докрутить поверх готового ядра.

1. **Artifact Offloading для огромных объектов PSQL (защита от *context rot*):**
   - Если `get_object_source` возвращает legacy-процедуру на 1000+ строк или `sample_query` — таблицу на 60+ колонок, harness не сбрасывает весь объём в контекстное окно, а сохраняет вывод во временный файл-артефакт и отдаёт агенту компактное превью + путь (handle) для точечного чтения.
   - *Эффект:* спасает слабые/локальные модели (OpenCode Go) от переполнения контекста и потери точности.

2. **Авто-генерация семантической карты БД (`fb-harness map`):**
   - Однократное сканирование через `firebird.lib.schema` + граф FK + `RDB$DEPENDENCIES` с генерацией ультракомпактного индекса-оглавления (`schema-map.md`, ~1–2k токенов: кластеры связанных таблиц, ключевые сущности, описания `RDB$DESCRIPTION`).
   - *Эффект:* сокращает число итераций разведки и расход токенов на больших legacy-базах (300–1000 таблиц).

3. **Error-to-Skill / Самообучающаяся память граблей (`fb-harness learn`):**
   - Когда агент после нескольких итераций исправляет ошибку, связанную со спецификой конкретной БД (например, `CHAR` padding, скрытые статусы или триггеры), команда извлекает короткое правило (1–2 строки) и сохраняет его в локальный файл `firebird-learned-gotchas.md` (или доменный скилл) с проверкой через `evals/`.
   - *Эффект:* агент перестаёт повторять одни и те же ошибки между сессиями.

4. **Harness CI/CD («Юнит-тесты для скиллов и промптов»):**
   - Прогон `fb-harness eval` в CI при любой правке `SKILL.md` или `AGENTS.md` с выводом diff-отчёта: как изменение текста скилла повлияло на точность и расход токенов на frontier и open-weight моделях.
   - *Эффект:* научно-инженерное доказательство тезиса «удаляем лишний шум из контекста и проверяем эффект цифрами».

5. **Декларативные YAML-инструменты (`--tools-file tools.yaml`, в духе Google MCP Toolbox):**
   - Возможность описать набор заранее проверенных параметризованных `SELECT`-запросов для безопасной выдачи аналитикам и поддержке вообще без доступа к произвольному SQL.

**Ссылки-референсы для вдохновения:**
- https://github.com/ai-boost/awesome-harness-engineering
- https://github.com/walkinglabs/learn-harness-engineering
- https://github.com/nexu-io/harness-engineering-guide
