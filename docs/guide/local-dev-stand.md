# Локальный стенд Firebird 5.0 (Docker) для проверки и разработки

Если хотите прямо сейчас поднять тестовую БД Firebird 5.0, наполнить её реалистичной мини-ERP схемой (17 таблиц, **142 841 строка**) и прогнать тесты/бенчмарк без установки локального `Firebird.framework`:

## 1. Поднять Firebird 5.0 (слушает только `127.0.0.1:3050`)
```bash
docker-compose up -d firebird --wait
```

## 2. Наполнить мини-ERP БД и проверить подключение
Контейнер `dev` (`Dockerfile.dev`) уже содержит `uv`, Python 3.12 и нативный `libfbclient.so.5.0.4` из образа `firebirdsql/firebird:5`:
```bash
docker-compose --profile dev run --rm dev uv sync --extra dev --extra eval
docker-compose --profile dev run --rm dev uv run fb-harness seed
docker-compose --profile dev run --rm dev uv run fb-harness smoke
```
*(Если на хосте уже установлены `uv` и `libfbclient` / `Firebird.framework`, можно запускать `uv run fb-harness ...` напрямую без `--profile dev`.)*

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
