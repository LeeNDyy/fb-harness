# Трекер тикетов `firebird-agent-harness`

Источник требований: [`./TZ.md`](./TZ.md) (ветка `main`).

## Легенда статусов
- `TODO` — запланировано
- `IN_PROGRESS` — в работе
- `READY_FOR_TEST` — реализация завершена, ожидает разрешения пользователя на практический тест
- `DONE` — реализовано и подтверждено тестами

---

## Этап 1. Базовая инфраструктура и стенд

| ID | Тикет | Статус | Артефакты / файлы | Сессия |
|---|---|---|---|---|
| `T1.1` | Инициализация Python-проекта (`pyproject.toml`, `uv`, Python 3.12, `hatchling` + упаковка `skills/`, `ruff`, `pytest`, `.env.example`, `.gitignore`) | `DONE` | `pyproject.toml`, `.python-version`, `.env.example`, `.gitignore`, `skills/.gitkeep` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.2` | Docker-стенд Firebird 5.0 + dev-контейнер с `libfbclient2` (`docker-compose.yml`, `Dockerfile.dev`) | `DONE` | `docker-compose.yml`, `Dockerfile.dev` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.3` | Реалистичная мини-ERP схема БД (`evals/schema.sql`) и детерминированный сидер (`evals/seed_db.py`) на 140k+ строк + `SET STATISTICS` | `DONE` | `evals/schema.sql`, `evals/seed_db.py`, `evals/__init__.py` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.4` | Базовый каркас пакета (`config.py`, CLI `fb-harness seed` / `smoke`) и smoke-тесты подключения (`firebird-driver` + `firebird-lib`) | `DONE` | `src/fb_harness/__init__.py`, `src/fb_harness/config.py`, `src/fb_harness/cli.py`, `tests/test_smoke_stage1.py` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |
| `T1.5` | Создание каталога `docs/` для заметок по сессиям и учёта тикетов | `DONE` | `docs/README.md`, `docs/tickets.md`, `docs/sessions/2026-12-29-session-01-stage-1-infra.md` | [Session 01](./sessions/2026-12-29-session-01-stage-1-infra.md) |

---

## Этап 2. Ядро БД, Guardrails, Линтер и MCP-сервер

| ID | Тикет | Статус | Артефакты / файлы | Сессия |
|---|---|---|---|---|
| `T2.1` | `db.py` (TPB `READ ONLY`, таймауты `SET STATEMENT TIMEOUT`, `PREPARE`, `MON$IO_STATS` / `MON$RECORD_STATS` через `firebird.lib.monitor`) | `DONE` | `src/fb_harness/db.py`, `Dockerfile.dev` (нативный `libfbclient.so.5.0.4`) | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.2` | `metadata.py` поверх `firebird.lib.schema` + точечный поиск и `RDB$DEPENDENCIES` | `DONE` | `src/fb_harness/metadata.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.3` | `guardrails.py` (`sqlparse`, `restricted`/`dev`/`write`, `dry_run`/`confirm_token` через `.fb-harness-pending.json`, маскирование, `audit.jsonl`) | `DONE` | `src/fb_harness/guardrails.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.4` | `linter.py` (статический линтер Firebird/PSQL антипаттернов на токенах `sqlparse`) | `DONE` | `src/fb_harness/linter.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.5` | `mcp_server.py` (`MCPServer` / `mcp 2.x`: 8 read/dev тулов `fb_*` + 9-й `fb_apply_sql`, `stdio` + `streamable-http` `/mcp` + `/health`) | `DONE` | `src/fb_harness/mcp_server.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |
| `T2.6` | Unit- и интеграционные тесты Этапа 2 | `DONE` | `tests/test_linter.py`, `tests/test_guardrails.py`, `tests/test_metadata_integration.py`, `tests/test_mcp_tools.py` | [Session 02](./sessions/2026-12-29-session-02-stage-2-core-mcp.md) |

---

## Этап 3. CLI-зеркало, установщик (`init`/`uninstall`) и интеграции

| ID | Тикет | Статус | Артефакты / файлы | Сессия |
|---|---|---|---|---|
| `T3.1` | `installer.py` (неразрушающий `init`/`uninstall`, `--scope project|user`, `--profile minimal|guided`, `tomlkit`, `.bak`, маркеры `AGENTS.md`, префикс `firebird-*`) | `DONE` | `src/fb_harness/installer.py`, `tests/test_installer.py` | [Session 03](./sessions/2026-12-29-session-03-stage-3-cli-installer.md) |
| `T3.2` | Полное CLI-зеркало всех 9 тулов в `cli.py` (`--json`, `check`, `apply`, `mcp`, `init`, `uninstall`) + `condition_source` для частичных индексов Firebird 5.0 | `DONE` | `src/fb_harness/cli.py`, `src/fb_harness/metadata.py`, `tests/test_cli.py` | [Session 03](./sessions/2026-12-29-session-03-stage-3-cli-installer.md) |
| `T3.3` | `AGENTS.md`, `integrations/redcode/README.md`, `integrations/hooks/README.md` | `DONE` | `AGENTS.md`, `integrations/redcode/README.md`, `integrations/hooks/README.md` | [Session 03](./sessions/2026-12-29-session-03-stage-3-cli-installer.md) |

---

## Этап 4. Пакет Agent Skills (`skills/firebird-*`)

| ID | Тикет | Статус | Артефакты / файлы | Сессия |
|---|---|---|---|---|
| `T4.1` | Написать 4 рабочих скилла + шаблон глоссария (Token Budget <= 250 строк на файл), проверить упаковку в wheel и прогнать все SQL/PSQL-примеры через Firebird 5.0.4 | `DONE` | `skills/firebird-*/SKILL.md`, `tests/test_skills.py` | [Session 04](./sessions/2026-12-29-session-04-stage-4-skills.md) |

---

## Этап 5. Eval Harness (`pydantic-evals`)

| ID | Тикет | Статус | Артефакты / файлы | Сессия |
|---|---|---|---|---|
| `T5.1` | 16 эталонных YAML-задач в `evals/tasks/` по всем 5 категориям и 100% валидация всех `reference_sql` на Firebird 5.0.4 | `DONE` | `evals/tasks/01_*.yaml`..`16_*.yaml`, `tests/test_evals.py` | [Session 05](./sessions/2026-12-29-session-05-stage-5-evals.md) |
| `T5.2` | Раннер `evals/runner.py` на `pydantic-evals` (5 кастомных Evaluator'ов, режимы `baseline`/`skills`/`minimal`/`guided`/`reference`, траектории, классификация ошибок), генератор отчётов `evals/report.py` и CLI-команды `fb-harness eval` / `report` | `DONE` | `evals/runner.py`, `evals/report.py`, `src/fb_harness/cli.py`, `tests/test_evals.py` | [Session 05](./sessions/2026-12-29-session-05-stage-5-evals.md) |
| `T5.3` | Контрольные LLM-прогоны (`baseline` vs `minimal` / `guided`): `reference` = 100%, `gpt-6.2-sol`, `gpt-6.3-astra` и `Qwen/Qwen3.8-27B-FP8` (RedCode) измерены на Firebird 5.0.4 и записаны в `BENCHMARKS.md` | `DONE` | `BENCHMARKS.md`, `evals/results/` | [Session 05](./sessions/2026-12-29-session-05-stage-5-evals.md), [Session 08](./sessions/2026-12-29-session-08-sol-benchmark.md), [Session 09](./sessions/2026-12-29-session-09-astra-benchmark.md), [Session 10](./sessions/2026-12-29-session-10-redcode-qwen-benchmark.md) |

---

## Этап 6. Финализация, ревью и документация

| ID | Тикет | Статус | Артефакты / файлы | Сессия |
|---|---|---|---|---|
| `T6.1` | Краткий `README.md`, перенос `TZ.md` в `docs/TZ.md`, подробная документация `docs/guide/*` (вкл. `local-dev-stand.md`) и `BENCHMARKS.md` в корне | `DONE` | `README.md`, `BENCHMARKS.md`, `docs/TZ.md`, `docs/guide/*.md`, `docs/README.md` | [Session 06](./sessions/2026-12-29-session-06-stage-6-docs-review.md) |
| `T6.2` | Финальное ревью безопасности и кода (`codex-review` — 2 раунда на `gpt-6.2-sol`), закрытие всех находок и эргономика CLI (`claude`, `grok`, `-g`, `-n`, `-p`) | `DONE` | `src/fb_harness/*.py`, `evals/*.py`, `docker-compose.yml`, `pyproject.toml`, `tests/*.py` | [Session 06](./sessions/2026-12-29-session-06-stage-6-docs-review.md) |
