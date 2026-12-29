# Локальный стенд Firebird 5.0 (Docker) для проверки и разработки

Если хотите прямо сейчас поднять тестовую БД Firebird 5.0, наполнить её реалистичной мини-ERP схемой (17 таблиц, **142 841 строка**) и прогнать тесты/бенчмарк без установки локального `Firebird.framework`:

## 1. Поднять Firebird 5.0 и MCP-сервер одной командой (слушают только `127.0.0.1`)
```bash
docker-compose up -d
```
После старта работают:
- Firebird 5.0: `127.0.0.1:3050`
- MCP-сервер (`streamable-http`): `http://127.0.0.1:3003/mcp` и `http://127.0.0.1:3003/health`

## 2. Наполнить мини-ERP БД (один раз) и подключить к Codex / RedCode
```bash
docker-compose --profile dev run --rm dev uv run fb-harness seed

# Подключить к Codex CLI:
codex mcp add firebird-harness --url http://127.0.0.1:3003/mcp

# Или подключить к RedCode:
redcode mcp add firebird-harness --url http://127.0.0.1:3003/mcp
redcode reload
```
После этого достаточно открыть терминал в папке проекта, запустить `codex` (или `redcode`) и просто написать: *«давай поработаем с базой, что ты умеешь?»*.

## 3. Прогнать тесты, линтер и oracle-бенчмарк
```bash
docker-compose --profile dev run --rm dev uv run pytest
docker-compose --profile dev run --rm dev uv run ruff check
docker-compose --profile dev run --rm dev uv run fb-harness eval --mode reference --no-save
```

## 4. Запустить MCP-сервер по HTTP (для Docker / RedCode)
```bash
fb-harness mcp --transport http --host 127.0.0.1 --port 3003 --access-mode restricted
```
Эндпоинты: `http://127.0.0.1:3003/mcp` и `http://127.0.0.1:3003/health`.
