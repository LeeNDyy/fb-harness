# Документация проекта `firebird-agent-harness` (`docs/`)

Единая база знаний, спецификации и журнал разработки проекта (ветка `main`).

## Навигация

### Спецификация и справочники
- [`TZ.md`](./TZ.md) — полное техническое задание проекта (`firebird-agent-harness`, Firebird Conf 2027).
- [`firebird-5-official-reference.md`](./firebird-5-official-reference.md) — выжимка из официальной документации Firebird 5.0 Language Reference, Release Notes и сверка с РЕД База Данных 5.
- [`eval-notes.md`](./eval-notes.md) — зафиксированные модели и параметры окружения для бенчмарков (в т.ч. `Qwen/Qwen3.8-27B-FP8` в RedCode).

### Подробное руководство (`guide/`)
- [`guide/local-dev-stand.md`](./guide/local-dev-stand.md) — локальный Docker-стенд Firebird 5.0, сидирование мини-ERP БД и запуск тестов.
- [`guide/architecture.md`](./guide/architecture.md) — архитектура, принцип AAA, Token Budget, карта модулей и 8+1 инструментов MCP/CLI.
- [`guide/security-and-modes.md`](./guide/security-and-modes.md) — режимы `restricted`/`dev`/`write`, `READ ONLY` TPB, `sqlparse`-guardrails, двухфазная запись `dry_run` → `confirm_token`, маскирование PII и `audit.jsonl`.
- [`guide/installation-and-agents.md`](./guide/installation-and-agents.md) — установка (`uv` / Docker `dev`), профили `minimal` vs `guided`, гарантии неразрушающего `init`/`uninstall`.
- [`guide/skills-and-linter.md`](./guide/skills-and-linter.md) — пакет `skills/firebird-*` (5 файлов, 438 строк) и правила статического линтера `FB001`–`FB010`.
- [`guide/evals-and-stand.md`](./guide/evals-and-stand.md) — мини-ERP БД (17 таблиц, 142 841 строка), 16 эталонных задач, раннер на `pydantic-evals` и отчёты (см. также [`../BENCHMARKS.md`](../BENCHMARKS.md)).

### Журнал разработки и тикеты
- [`tickets.md`](./tickets.md) — реестр всех тикетов по этапам 1–6 со статусами и ссылками на артефакты.
- [`sessions/`](./sessions/) — подробные заметки по каждой сессии разработки (`YYYY-MM-DD-session-NN-<slug>.md`).
