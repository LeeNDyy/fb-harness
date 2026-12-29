# Установка, профили (`minimal` vs `guided`) и интеграция с агентами

## 1. Два варианта окружения (`libfbclient`)

`firebird-driver` использует нативную библиотеку `libfbclient`.

### Вариант A — Локально на хосте (если установлен Firebird / `Firebird.framework`)
```bash
uv sync --extra dev --extra eval
# или установка как глобальной CLI-утилиты:
uv tool install .
```
На macOS `fb-harness` автоматически подхватывает `/Library/Frameworks/Firebird.framework/Versions/A/Libraries/libfbclient.dylib`, либо путь можно задать через `FB_CLIENT_LIBRARY`.

### Вариант B — Без локального `libfbclient` (Docker `dev`-профиль)
[`Dockerfile.dev`](../../Dockerfile.dev) копирует нативный `libfbclient.so.5.0.4` напрямую из официального образа `firebirdsql/firebird:5` и содержит `uv` + Python 3.12:
```bash
docker-compose up -d firebird --wait
docker-compose --profile dev run --rm dev uv run fb-harness seed
docker-compose --profile dev run --rm dev uv run fb-harness smoke
```

## 2. Выбор профиля: `minimal` vs `guided`

Один и тот же тяжёлый harness неоптимален для всех классов моделей:
- **`--profile minimal`** (~80 токенов в `AGENTS.md`): для топовых frontier-моделей. Подключает инструменты (схема, `PREPARE`/`EXPLAIN`, `sample_query`, guardrails) без навязчивого микроменеджмента.
- **`--profile guided`** (~250 токенов в `AGENTS.md` + полный пакет `skills/firebird-*`): для open-weight и локальных моделей (например, `Qwen/Qwen3.8-27B-FP8` в RedCode или моделей OpenCode Go), которым явный алгоритм и шпаргалки диалекта дают кратный рост точности.

## 3. Неразрушающий установщик `fb-harness init` / `uninstall`

```bash
# Предпросмотр без записи на диск
fb-harness init redcode -n

# Установка в текущий проект (профиль подбирается автоматически: guided для redcode/all, minimal для claude/codex/grok)
fb-harness init redcode|claude|codex|grok|all [-g] [-p minimal|guided]

# Аккуратное удаление только артефактов fb-harness
fb-harness uninstall redcode [-g]
```

### Жёсткие гарантии безопасности установщика (покрыты `tests/test_installer.py`)
1. **Изоляция управляемых скиллов:** создаются/обновляются/удаляются только управляемые скиллы `fb-harness` (список + маркер `.fb-harness-managed`). Чужие пользовательские скиллы — в т.ч. внутренние скиллы команды вроде `firebird-team`, `codex-review`, `reuse-first` — никогда не затрагиваются. Изменённый пользователем управляемый скилл не перезаписывается без `--force`.
2. **Маркеры в `AGENTS.md` / `CLAUDE.md`:** обновляется строго содержимое между `<!-- fb-harness:start profile=... -->` и `<!-- fb-harness:end -->`. Повторный запуск идемпотентен, переключение `-p` меняет только этот блок, пользовательский текст и отступы сохранены на 100%.
3. **Бережный merge MCP-конфигов + бэкап:**
   - JSON (`.mcp.json`, `~/.claude.json`, `redcode.json`) и TOML (`.codex/config.toml`, `~/.codex/config.toml`, `.grok/config.toml`, `~/.grok/config.toml` через `tomlkit` с сохранением комментариев) обновляют **только ключ `firebird-harness`**.
   - Перед изменением любого существующего конфига создаётся `<file>.fb-harness.bak`.

## 4. Подробные инструкции под конкретные инструменты
- **RedCode (РЕД СОФТ):** [`integrations/redcode/README.md`](../../integrations/redcode/README.md) (`stdio`, Docker HTTP `/mcp` + `/health`, слэш-команды `fb-*`, `redcode reload`, совместимость с `rdb-mcp-server`).
- **Claude / `pre-commit` / CI hooks:** [`integrations/hooks/README.md`](../../integrations/hooks/README.md).
