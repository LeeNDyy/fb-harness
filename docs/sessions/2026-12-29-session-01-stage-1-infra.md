# Сессия 01 — Реализация Этапа 1 (Базовая инфраструктура и стенд)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Изучить `TZ.md`, развернуть структуру `docs/` для журналирования сессий и тикетов, полностью подготовить артефакты Этапа 1 без запуска контейнеров и тестов (до разрешения пользователя).
- **Затронутые тикеты:** `T1.1`, `T1.2`, `T1.3`, `T1.4`, `T1.5` — все закрыты (`DONE`).

---

## Что сделано

### 1. Каркас проекта и зависимости (`T1.1`)
- Созданы:
  - `pyproject.toml` — сборка через `hatchling`, Python `>=3.11,<3.14`, core-зависимости (`firebird-driver>=2.1.2`, `firebird-lib>=2.1.0`, `sqlparse>=0.6.1`, `tomlkit>=0.13.0`, `mcp>=1.6.0`, `pydantic`, `pydantic-settings`, `typer`, `rich`), optional groups `eval` (`pydantic-evals>=2.85.0`, `openai`, `pyyaml`) и `dev` (`pytest`, `ruff`), упаковка `skills/` в `fb_harness/bundled_skills` через `force-include`.
  - `.python-version` (`3.12`).
  - `.env.example` — все переменные подключения (совместимые с `rdb-mcp-server`: `FIREBIRD_HOST`, `FIREBIRD_PORT`, `FIREBIRD_DATABASE`, `FIREBIRD_USER`, `FIREBIRD_PASSWORD`), `FB_CLIENT_LIBRARY`, режимы доступа и лимиты безопасности.
  - `.gitignore` и `skills/.gitkeep` (чтобы сборка wheel работала уже на Этапе 1 до наполнения скиллов в Этапе 4).

### 2. Docker-стенд Firebird 5.0 + dev-профиль (`T1.2`)
- Созданы:
  - `docker-compose.yml`:
    - сервис `firebird` на официальном multi-arch образе `firebirdsql/firebird:5.0` (работает нативной архитектурой `arm64` на Apple Silicon и `amd64`), создаёт UTF8-базу `/var/lib/firebird/data/erp_eval.fdb` (`page_size=16384`), включает `healthcheck` через `/opt/firebird/bin/isql`.
    - опциональный сервис `dev` (`profiles: ["dev"]`) на базе `Dockerfile.dev` для запуска `fb-harness` и `pytest` внутри контейнера с `libfbclient2`, если на хосте не установлен `Firebird.framework`.
  - `Dockerfile.dev` — `python:3.12-slim-bookworm` + `uv` + `libfbclient2` (с авто-симлинком `libfbclient.so` под `arm64`/`amd64`).

### 3. Мини-ERP схема БД и детерминированный сидер (`T1.3`)
- Создана `evals/schema.sql` (100% валидный синтаксис Firebird 5.0, совместим и с `isql`, и с `seed_db.py`):
  - **9 доменов:** `D_ID`, `D_MONEY`, `D_QTY`, `D_PCT`, `D_FLAG`, `D_CODE`, `D_SHORT_CODE`, `D_NAME`, `D_NOTE`.
  - **4 генератора (sequences):** `GEN_ORDER_NO`, `GEN_AUDIT_ID`, `GEN_PAYMENT_ID`, `GEN_RETURN_ID`.
  - **2 исключения:** `EX_INVALID_PAYMENT`, `EX_ORDER_LOCKED`.
  - **17 таблиц:** `REF_BRANCHES`, `REF_WAREHOUSES`, `REF_MANAGERS`, `REF_CONTRAGENTS`, `REF_PRODUCT_GROUPS`, `REF_PRODUCTS`, `REF_STATUSES`, `REF_PAYMENT_METHODS`, `REG_PRICES`, `DOC_ORDERS`, `DOC_ORDER_ITEMS`, `DOC_PAYMENTS`, `DOC_SHIPMENTS`, `REG_STOCK_MOVES`, `REG_STOCK_BALANCES`, `DOC_RETURNS`, `SYS_AUDIT_LOG`.
  - **Специальные legacy-кейсы и «ловушки» из ТЗ:**
    - `CHAR` с пробелами (`REF_CONTRAGENTS.CONTRAGENT_CODE CHAR(10)`, `REF_PRODUCTS.SKU CHAR(12)`, `REG_STOCK_MOVES.MOVE_TYPE CHAR(3)` с `'IN '`);
    - составные индексы с фиксированным порядком колонок (`IDX_ORDERS_STATUS_DATE`, `IDX_ORDERS_CONTR_DATE`, `IDX_ORDERS_DUE_STATUS`, `IDX_STOCK_MOVES_WH_PROD_DATE`);
    - expression-индексы (`COMPUTED BY (UPPER(NAME))`, `COMPUTED BY (UPPER(PRODUCT_NAME))`);
    - чувствительные колонки для будущих тестов маскирования (`REF_CONTRAGENTS.INN`, `REF_MANAGERS.API_TOKEN_HASH`);
    - комментарии `COMMENT ON ...` (`RDB$DESCRIPTION`) на таблицах, ключевых колонках, вьюхах, процедурах, триггерах и пакете.
  - **3 view:** `V_ACTIVE_ORDERS`, `V_WAREHOUSE_STOCK`, `V_OVERDUE_ORDERS`.
  - **6 хранимых процедур:** 3 selectable (`SP_GET_CONTRAGENT_TURNOVER`, `SP_GET_LOW_STOCK_PRODUCTS`, `SP_GET_CATEGORY_TREE` с `WITH RECURSIVE`) и 3 executable (`SP_RECALC_ORDER_TOTAL`, `SP_REGISTER_PAYMENT` с `IN AUTONOMOUS TRANSACTION`, `SP_CLOSE_PAID_ORDERS`).
  - **4 триггера:** расчёт `LINE_TOTAL`, скрытый пересчёт `DOC_ORDERS.TOTAL_AMOUNT` (`TRG_ORDER_ITEMS_AIUD_RECALC`), аудит изменений (`TRG_ORDERS_AU_AUDIT`) и запрет заказов заблокированным контрагентам (`TRG_ORDERS_BI_CHECK_BLOCKED`).
  - **1 пакет:** `PKG_ORDERS` (`CALC_LINE_NET`, `GET_ORDER_SUMMARY`, `APPLY_ORDER_DISCOUNT`).
- Создан `evals/seed_db.py`:
  - парсер `split_firebird_script()` с поддержкой `SET TERM`, комментариев и строковых литералов;
  - идемпотентный запуск + флаг `--reset` (пересоздание БД с нуля);
  - детерминированная генерация (`random.seed(42)`): при дефолтных `--orders 20000` создаётся ~140 000+ строк (~20k заказов, ~56k строк заказов, ~40k+ движений склада, ~15k платежей, ~14k отгрузок и справочники);
  - во время bulk-вставки используется контекст транзакции (`RDB$SET_CONTEXT('USER_TRANSACTION', ...)`), чтобы не гонять построчный пересчёт триггеров и уложиться в < 60 сек;
  - в конце сдвигает все последовательности и `IDENTITY` и выполняет `SET STATISTICS INDEX` для каждого активного пользовательского индекса.

### 4. Базовый каркас `fb_harness` и smoke-тесты (`T1.4`)
- `src/fb_harness/config.py`: `HarnessSettings` (`pydantic-settings`), `AccessMode`, свойство `dsn`, двойная проверка `write_enabled`, автоподхват `FB_CLIENT_LIBRARY` (включая стандартный путь `Firebird.framework` на macOS).
- `src/fb_harness/cli.py`: команды `fb-harness version`, `fb-harness seed [--reset] [--orders N] [--json]`, `fb-harness smoke [--json]`.
- `tests/test_smoke_stage1.py`: unit-тесты парсера `schema.sql` и конфигурации + `@pytest.mark.integration` smoke-тест на подключение Firebird 5.0, проверку `firebird.lib.schema.Schema`, `RDB$STATISTICS`, `PKG_ORDERS` и `SP_GET_CATEGORY_TREE`.

---

## Архитектурные и диалектные заметки (Firebird 5.0)
1. В Firebird нельзя совмещать `DOMAIN` и `GENERATED BY DEFAULT AS IDENTITY` в одном объявлении колонки — для identity-PK использован нативный `BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL`.
2. В `RDB$SET_CONTEXT('USER_TRANSACTION', ?, ?)` параметры обёрнуты в `CAST(? AS VARCHAR(...))`, чтобы избежать ошибки Firebird `-804 Data type unknown`.
3. В `cli.py` проверка системных объектов в `firebird.lib.schema.Schema` сделана устойчивой к версиям `firebird-lib` (`_is_system_object` + fallback `generators`/`sequences`).

---

## Результаты практического теста (после разрешения пользователя)

- **Среда запуска:** macOS `darwin/arm64` + Colima (`linux/arm64`) + `docker-compose` v5.3.1, запуск через `dev`-контейнер (без локального `Firebird.framework` и `uv` на хосте).
- **Пойманные и исправленные реальные нюансы:**
  1. Официальный тег Docker Hub — `firebirdsql/firebird:5` (тега `:5.0` не существует); контейнер поднял **Firebird 5.0.4 (ODS 13.1, dialect 3, page_size 16384)** и прошёл `isql` healthcheck.
  2. В Firebird 5.0 для тела пакета нельзя использовать `CREATE OR ALTER PACKAGE BODY` — нужен `RECREATE PACKAGE BODY` (или `CREATE PACKAGE BODY`). Зафиксировано в `evals/schema.sql` и пойдёт в `skills/firebird-psql-patterns` на Этапе 4.
  3. Для контейнера `dev` добавлен именованный volume `dev_venv:/opt/venv` (`UV_PROJECT_ENVIRONMENT=/opt/venv`), чтобы Linux-окружение не смешивалось с хостовым каталогом macOS и повторные запуски были мгновенными.
  4. `firebird.lib.schema.Schema.procedures` включает также пакетные процедуры (`procedures=8`: 6 самостоятельных + 2 из `PKG_ORDERS`) — учтём при реализации `metadata.py` на Этапе 2.
- **Итоговые замеры и проверки:**
  - `uv run fb-harness seed` (с нуля): **142 841 строка** по 17 таблицам + **65 индексов** обновлены через `SET STATISTICS INDEX` за **29.72 сек** (уложились в критерий `< 60 сек`).
  - Повторный `uv run fb-harness seed` (идемпотентность): корректный пропуск за **0.10 сек**.
  - `uv run fb-harness smoke --json`: `ok: true`, `Firebird 5.0.4`, `tables=17, views=3, procedures=8, triggers=4, packages=1, domains=9, generators=4`.
  - `uv run pytest tests/test_smoke_stage1.py`: **4 passed in 0.39s**.
  - `uv run ruff check`: **All checks passed!**

### Закрытые тикеты
- `T1.1` → `DONE`
- `T1.2` → `DONE`
- `T1.3` → `DONE`
- `T1.4` → `DONE`
- `T1.5` → `DONE`
