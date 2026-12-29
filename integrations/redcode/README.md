# Интеграция `firebird-agent-harness` с RedCode (РЕД СОФТ)

`firebird-agent-harness` спроектирован для нативной работы с **RedCode** (включая open-weight модели, такие как **`Qwen/Qwen3.8-27B-FP8`**) и совместим по переменным окружения с корпоративным `rdb-mcp-server`.

## Рекомендуемый профиль
Для open-weight моделей класса 27B–32B (например, `Qwen/Qwen3.8-27B-FP8` в RedCode) используйте профиль **`--profile guided`** — он подключает компактный набор из 8 MCP-тулов, короткие скиллы `firebird-*`, слэш-команды `fb-*` и пошаговый блок `AGENTS.md`.

---

## Быстрая установка одной командой

### В текущий проект (`--scope project`, по умолчанию)
```bash
fb-harness init --target redcode --scope project --profile guided
redcode reload
```
Будут аккуратно добавлены (без повреждения чужих файлов и конфигов):
- `.redcode/skills/firebird-*/SKILL.md` — навыки диалекта Firebird 5.0 / PSQL (вызываются через `@firebird-workflow` или `/skills`);
- `.redcode/commands/fb-check.md`, `fb-health.md`, `fb-explain.md` — пользовательские команды RedCode;
- блок внутри маркеров `<!-- fb-harness:start ... --> ... <!-- fb-harness:end -->` в `./AGENTS.md`;
- запись `mcp.servers.firebird-harness` в `redcode.json` (с предварительным бэкапом `redcode.json.fb-harness.bak`).

### Глобально на компьютер пользователя (`--scope user`)
```bash
fb-harness init --target redcode --scope user --profile guided
redcode reload
```
Устанавливает в `~/.config/redcode/skills/firebird-*`, `~/.config/redcode/commands/fb-*.md`, `~/.config/redcode/AGENTS.md` и `~/.config/redcode/redcode.json`.

*(Для предпросмотра без записи на диск добавьте `--dry-run`; для чистого удаления — `fb-harness uninstall --target redcode [--scope project|user]`.)*

---

## Варианты подключения MCP

### Вариант 1: Локальный `stdio` (основной, без лишних портов)
Через `redcode.json` (прописывается автоматически командой `fb-harness init --target redcode`):
```json
{
  "mcp": {
    "servers": {
      "firebird-harness": {
        "type": "local",
        "command": ["fb-harness", "mcp", "--access-mode", "restricted"]
      }
    }
  }
}
```
Либо вручную через CLI RedCode:
```bash
redcode mcp add firebird-harness -- fb-harness mcp --access-mode restricted
```

### Вариант 2: Удалённый / Docker HTTP (`streamable-http`: `/mcp` и `/health`)
Если `fb-harness` запущен в Docker-контейнере (например, на машине без локального `libfbclient`):
```bash
fb-harness mcp --transport http --host 127.0.0.1 --port 3003 --access-mode restricted
```
Затем подключите в RedCode:
```bash
redcode mcp add firebird-harness --url http://127.0.0.1:3003/mcp
```
Проверка готовности сервиса: `GET http://127.0.0.1:3003/health`.

### Вариант 3: CLI-fallback (если MCP отключён)
Все 9 операций MCP доступны как CLI-команды с `--json`:
```bash
fb-harness info --json
fb-harness search orders --type table --json
fb-harness schema DOC_ORDERS --json
fb-harness source TRG_ORDER_ITEMS_AIUD_RECALC --json
fb-harness deps SP_RECALC_ORDER_TOTAL --json
fb-harness check query.sql --fail-on-natural --json
fb-harness sample "SELECT FIRST 10 ID, ORDER_NO FROM DOC_ORDERS" --json
fb-harness health --json
```

---

## Совместимость с `rdb-mcp-server`
Используются те же переменные окружения:
```env
FIREBIRD_HOST=127.0.0.1
FIREBIRD_PORT=3050
FIREBIRD_DATABASE=/var/lib/firebird/data/erp_eval.fdb
FIREBIRD_USER=SYSDBA
FIREBIRD_PASSWORD=masterkey
```
Навыки `.redcode/skills/firebird-*` и линтер `fb-harness check` работают как с `firebird-harness`, так и рядом с корпоративным `rdb-mcp-server`.
