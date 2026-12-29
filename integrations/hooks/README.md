# Интеграция `fb-harness check` в Hooks и CI

Команда `fb-harness check` возвращает exit code **`0`** при успешной проверке и **`1`** при:
- ошибке статического линтера Firebird 5.0 (`FB001`–`FB010`, `severity="error"`),
- ошибке `PREPARE` на живом сервере Firebird,
- наличии `NATURAL` scan (если передан флаг `--fail-on-natural`).

---

## 1. Claude Code (`PostToolUse` hook для `.sql` файлов)

Добавьте в `.claude/settings.json` (проверяет любой сохранённый/отредактированный `.sql`-файл через `fb-harness check --no-db`, либо без `--no-db` при наличии тестовой БД):

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Write|Edit",
        "hooks": [
          {
            "type": "command",
            "command": "python3 -c \"import json,subprocess,sys; d=json.load(sys.stdin); p=d.get('tool_input',{}).get('file_path',''); sys.exit(subprocess.call(['fb-harness','check',p,'--no-db']) if p.endswith('.sql') else 0)\""
          }
        ]
      }
    ]
  }
}
```

Для проверки против локальной тестовой БД с запретом `NATURAL` scan замените `'--no-db'` на `'--fail-on-natural'`.

---

## 2. `pre-commit` (`.pre-commit-config.yaml`)

Быстрая офлайн-проверка всех `.sql`-файлов перед коммитом (без подключения к БД):

```yaml
repos:
  - repo: local
    hooks:
      - id: fb-harness-sql-lint
        name: Firebird 5.0 SQL/PSQL lint (fb-harness)
        entry: fb-harness check --no-db
        language: system
        files: \.sql$
        pass_filenames: true
```

---

## 3. CI (GitHub Actions / GitLab CI)

Проверка миграций и SQL-запросов против поднятого контейнера `firebirdsql/firebird:5`:

```bash
for f in sql/**/*.sql; do
  uv run fb-harness check "$f" --fail-on-natural --json
done
```
