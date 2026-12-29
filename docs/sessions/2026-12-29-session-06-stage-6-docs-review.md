# Сессия 06 — Реструктуризация документации, эргономика CLI и финальное ревью (`codex-review`)

- **Дата:** 2026-12-29
- **Ветка:** `main`
- **Цель сессии:** Перенести `TZ.md` в `docs/TZ.md`, создать краткий `README.md`, подробную документацию в `docs/guide/*`, корневой `BENCHMARKS.md`, улучшить эргономику `fb-harness init` (`redcode`, `claude`, `codex`, `grok`, без `cursor`), провести 2 раунда ревью безопасности и кода через `codex-review` (`gpt-6.2-sol`) и закрыть находки.
- **Закрытые тикеты:** `T6.1`, `T6.2` (`DONE`).

---

## Что сделано

### 1. Документация и навигация (`T6.1`)
- `TZ.md` перенесён в `docs/TZ.md`.
- Создан краткий, идейный `README.md` (суть + установка + короткие команды `fb-harness init` + навигация в `docs/`).
- Создан `BENCHMARKS.md` в корне проекта (методология, подтверждённый `reference-oracle` 100% на Firebird 5.0.4, матрица под `Qwen/Qwen3.8-27B-FP8` и frontier-модели, команды воспроизведения).
- Создан каталог `docs/guide/`:
  - `local-dev-stand.md` (вынесенный Docker-стенд Firebird 5.0 и команды проверки);
  - `architecture.md`, `security-and-modes.md`, `installation-and-agents.md`, `skills-and-linter.md`, `evals-and-stand.md`.
- Актуализирован `docs/README.md`.

### 2. Эргономика CLI и список агентов
- Убран `cursor`, `claude-code` переименован в `claude`, добавлен `grok` (`.grok/config.toml` / `~/.grok/config.toml` через `tomlkit` + `.agents/skills` + `AGENTS.md`).
- В `fb-harness init` / `uninstall` добавлен позиционный аргумент цели, короткие флаги `-g` (`--global` → `--scope user`), `-n` (`--dry-run`), `-p` (`--profile`), а профиль по умолчанию выбирается автоматически (`guided` для `redcode`/`all`, `minimal` для `claude`/`codex`/`grok`).

### 3. Два раунда `codex-review` (`gpt-6.2-sol`) и закрытые дефекты (`T6.2`)
- **Раунд 1 (`review-20261229-133030.md`, 4 blocker / 11 major / 3 minor) + Раунд 2 (`review-20261229-133914.md`) — исправлены:**
  1. В `guardrails.py`: запрещены `NEXT VALUE FOR`, `GEN_ID`, `RDB$SET_CONTEXT` в `validate_readonly_select`; токены подтверждения привязаны к `(dsn, normalized_sql)`; добавлена кросс-процессная файловая блокировка (`fcntl.flock` на POSIX + `msvcrt.locking` на Windows).
  2. В `db.py`:
     - перед откатной проверкой DDL проверяются активные DDL-триггеры (`BIN_AND(RDB$TRIGGER_TYPE, 16384) = 16384`) в режиме **fail-closed** (при наличии DDL-триггеров или ошибке чтения каталога выполняется `PREPARE`-only без запуска триггеров);
     - в `sample_query` маскирование PII проверяет **и** псевдоним (`cur.description`), **и** исходное имя колонки БД (`cur.statement._out_desc[i].field`, т.е. `SELECT INN AS TAX_ID` маскируется);
     - в `apply_sql` для не-DDL берётся `max(rowcount, MON$RECORD_STATS delta)` (ловит `EXECUTE PROCEDURE` и `INSERT ... SELECT ... RETURNING` до чтения курсора; если счётчик не проверяем — `ROLLBACK`);
     - сбой записи `audit.jsonl` после `COMMIT` больше не маскирует успешный коммит — возвращается `committed: True` + `audit_warning` (выводится и в CLI);
     - в `serialize_cell` поддержано безопасное чтение потокового `BlobReader` без обрыва многобайтовых UTF-8 символов.
  3. В `installer.py`:
     - `uninstall` удаляет каталог скилла **только** если имя входит в `MANAGED_SKILL_NAMES` **и** внутри есть маркер `.fb-harness-managed` (пользовательские `firebird-team` и изменённые пользовательские `firebird-workflow` не удаляются);
     - при удалении одного агента проверяется, не используют ли общие `.agents/skills` / `./AGENTS.md` другие активные цели (`codex`/`grok`/`redcode`);
     - удаление блока в `AGENTS.md` сохраняет ведущие отступы пользовательского Markdown (не обрезает 4-пробельные блоки кода).
  4. В `docker-compose.yml`: порт Firebird привязан к `127.0.0.1:${FIREBIRD_PORT:-3050}:3050`.
  5. В `pyproject.toml` и `cli.py`: зафиксировано `mcp>=2.0.0,<3.0.0`, импорт `mcp_server` сделан ленивым; `_read_sql_input` защищён от `ENAMETOOLONG` без ограничения длины валидных глубоких путей.
  6. В `metadata.py`: сохранение регистра кавычечных идентификаторов Firebird (`"Orders"` vs `ORDERS`) в `_find_by_name` и `get_dependencies` (с проверкой существования в системных каталогах `RDB$*`).
  7. В `evals/seed_db.py`, `evals/runner.py`, `evals/tasks/16_impact_hidden_trigger_logic.yaml`: полная проверка завершённости сидинга (включая `DOC_RETURNS`, `SYS_AUDIT_LOG` и `RDB$STATISTICS`); учёт `report.failures` и ошибок оценщиков без падения раннера; запрет засчитывать `Exact Result` при усечении выборки (лимит 500 строк); уточнён фильтр `RDB$TRIGGER_SOURCE CONTAINING 'SP_RECALC_ORDER_TOTAL'` в задаче 16.

### 4. Два архитектурных компромисса из Раунда 2 (вынесены на решение пользователя)
1. **Selectable-процедура, вызывающая генератор внутри `READ ONLY` транзакции Firebird (`restricted` mode):** Firebird на уровне движка допускает продвижение генератора внутри `SELECT * FROM sp(...)` на записываемой БД. Варианты: (A) оставить доступ к selectable-процедурам в `fb_sample_query` и задокументировать рекомендацию подключать `restricted` к RO-реплике / пользователю с правами только на `SELECT`, либо (B) запретить `SELECT` из любых хранимых процедур в `restricted`-режиме `fb_sample_query`.
2. **Семантическая проверка тела PSQL-процедуры при наличии активных DDL-триггеров:** Firebird компилирует тело процедуры только на `EXECUTE`, а не на `PREPARE`. Сейчас при наличии активных DDL-триггеров `dry_run` переходит в `prepare_only_ddl` с явным предупреждением (чтобы не вызвать автономные побочные эффекты триггера). При желании можно сделать `dry_run` жёстким отказом (`ok: False`) в этом редком случае.

---

## Итоговые проверки
- `uv run pytest`: **46 passed in 4.09s**
- `uv run ruff check`: **All checks passed!**
