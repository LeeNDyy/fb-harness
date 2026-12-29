# Сессия 03 — Аудит по официальной документации Firebird 5.0 и реализация Этапа 3

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Сверить архитектуру с официальной документацией Firebird 5.0 (Language Reference + Release Notes + РЕД БД 5), добавить `condition_source` для частичных индексов Firebird 5.0 и полностью реализовать Этап 3 (неразрушающий установщик `init`/`uninstall`, полное CLI-зеркало всех 9 MCP-тулов, `AGENTS.md` и гайды интеграции).
- **Закрытые тикеты:** `T3.1`, `T3.2`, `T3.3` (`DONE`).

---

## Что сделано

1. **Официальная база правды Firebird 5.0:**
   - Создан `docs/firebird-5-official-reference.md` по итогам проверки официальных документов `firebirdsql.org` (Language Reference 5.0, Release Notes 5.0) и сопоставления с РЕД База Данных 5.
   - По итогам аудита в `src/fb_harness/metadata.py` (`get_table_schema`) добавлено поле **`condition_source`** (`idx.condition`) для частичных индексов Firebird 5.0 (`CREATE INDEX ... WHERE ...`).

2. **Неразрушающий установщик `src/fb_harness/installer.py` (`T3.1`):**
   - Поддерживает `--target codex|claude-code|cursor|redcode|all`, `--scope project|user`, `--profile minimal|guided`, `--dry-run`, `--force`.
   - Изоляция скиллов по префиксу `firebird-*`: чужие папки (`codex-review`, `reuse-first` и др.) никогда не читаются, не изменяются и не удаляются; изменённые пользователем `firebird-*` скиллы не перезаписываются без `--force`.
   - Обновление `AGENTS.md` / `CLAUDE.md` строго внутри маркеров `<!-- fb-harness:start profile=... --> ... <!-- fb-harness:end -->` (идемпотентно, чистое переключение профилей, сохранение 100% пользовательского текста).
   - Безопасный merge JSON (`.mcp.json`, `~/.claude.json`, `.cursor/mcp.json`, `redcode.json`) и TOML (`config.toml` через `tomlkit` с сохранением комментариев) — меняется только ключ `firebird-harness`, перед любым изменением создаётся `<file>.fb-harness.bak`.
   - Для `redcode` дополнительно ставятся управляемые команды `fb-check.md`, `fb-health.md` (с `` !`fb-harness health --json` ``), `fb-explain.md` и выводится подсказка `redcode reload`.
   - Покрыто `tests/test_installer.py` (3 комплексных сценария: `--dry-run`, project scope со всеми агентами + чужими скиллами/конфигами + переключение профилей + `uninstall`, user scope + `--force`).

3. **Полное CLI-зеркало `src/fb_harness/cli.py` (`T3.2`):**
   - Все 9 операций MCP доступны в CLI с `--json`: `info`, `search`, `schema`, `source`, `deps`, `check` (поддерживает файл, `-` stdin и inline SQL, `--no-db`, `--fail-on-natural`, exit code `0`/`1`), `sample`, `health`, `apply` (без `--confirm` всегда `dry-run`).
   - Также реализованы `init`, `uninstall`, `mcp [--transport stdio|http --port ...]`, `seed`, `smoke`, `version`.
   - Покрыто `tests/test_cli.py` (3 теста, включая живой прогон всех 9 CLI-зеркал против Firebird 5.0.4).

4. **Интеграционная документация (`T3.3`):**
   - `AGENTS.md` — корневые правила с управляемым `guided`-блоком.
   - `integrations/redcode/README.md` — подключение к RedCode (`stdio`, Docker `streamable-http`, CLI-fallback, совместимость с `rdb-mcp-server`, рекомендации под `Qwen/Qwen3.8-27B-FP8`).
   - `integrations/hooks/README.md` — готовые сниппеты для Claude Code, Cursor, `pre-commit` и CI.

---

## Итоговые проверки
- `uv run pytest`: **37 passed in 2.03s**
- `uv run ruff check`: **All checks passed!**
