# `firebird-agent-harness`

**Обвязка (MCP + CLI + Agent Skills + линтер + Eval-стенд), которая делает Firebird 5.0 / РЕД База Данных 5 родной СУБД для AI-агентов.**

LLM привыкли к PostgreSQL и MySQL — на Firebird они путают синтаксис (`LIMIT`, `ILIKE`, `IFNULL`), угадывают имена таблиц и пишут запросы с `NATURAL` scan. `fb-harness` даёт любому агенту ровно **8 компактных инструментов** (реальная схема, `PREPARE`/`EXPLAIN PLAN`, `MON$IO_STATS`), шпаргалки диалекта Firebird 5.0 и защиту по умолчанию (`restricted` read-only).

## Установка и подключение к агенту

```bash
uv tool install firebird-agent-harness
```

Подключить к своему агенту одной короткой командой (профиль подбирается автоматически: `guided` для RedCode, `minimal` для frontier-агентов; чужие скиллы и конфиги не затрагиваются):

```bash
fb-harness init redcode           # в проект (guided) → затем `redcode reload`
fb-harness init claude            # в проект (minimal)
fb-harness init codex -g          # глобально на компьютер (--scope user)
fb-harness init grok              # в проект (minimal)
```

Полезные короткие флаги:
- `-n` (`--dry-run`) — посмотреть план изменений без записи на диск;
- `-p minimal|guided` — сменить профиль в любой момент (`fb-harness init redcode -p minimal`);
- `fb-harness uninstall redcode` — убрать только файлы и записи `fb-harness`.

Проверить любой SQL-файл или запрос через линтер + `PREPARE`:
```bash
fb-harness check query.sql --fail-on-natural
```

## Подробная документация

- **[Локальный стенд и быстрая проверка в Docker](docs/guide/local-dev-stand.md)** — как поднять Firebird 5.0, наполнить мини-ERP БД и прогнать тесты.
- **[Архитектура и 8+1 тулов](docs/guide/architecture.md)** — принцип AAA, Token Budget, карта модулей и CLI-зеркало `--json`.
- **[Безопасность и режимы доступа](docs/guide/security-and-modes.md)** — `restricted` / `dev` / `write`, двухфазная запись, маскирование PII, `audit.jsonl`.
- **[Установка и профили агентов](docs/guide/installation-and-agents.md)** — подробности `init`/`uninstall`, RedCode, Claude, Codex, Grok.
- **[Скиллы и статический линтер](docs/guide/skills-and-linter.md)** — 5 `SKILL.md` и правила `FB001`–`FB010`.
- **[Стенд и Eval Harness](docs/guide/evals-and-stand.md)** и **[BENCHMARKS.md](BENCHMARKS.md)** — 16 задач, `pydantic-evals`, метрики и воспроизведение.
- **[Интеграции: RedCode](integrations/redcode/README.md)** · **[Hooks / CI](integrations/hooks/README.md)** · **[База правды Firebird 5.0](docs/firebird-5-official-reference.md)** · **[Полное ТЗ и журнал (`docs/`)](docs/README.md)**.

## Лицензия
MIT
