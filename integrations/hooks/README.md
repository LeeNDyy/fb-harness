# Integrating `fb-harness check` with Hooks & CI

`fb-harness check` exits with code **`0`** on success and **`1`** when:
- the Firebird 5.0 static linter reports an error (`FB001`–`FB010`, `severity="error"`),
- live Firebird `PREPARE` fails, or
- an unintended `NATURAL` table scan is detected (when `--fail-on-natural` is passed).

---

## 1. Claude Code (`PostToolUse` hook for `.sql` files)

Add to `.claude/settings.json` to lint every written/edited `.sql` file via `fb-harness check --no-db` (or drop `--no-db` when a dev database is running):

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

To validate against a live local database and reject `NATURAL` scans, replace `'--no-db'` with `'--fail-on-natural'`.

---

## 2. `pre-commit` (`.pre-commit-config.yaml`)

Fast offline lint across all `.sql` files before commit (no database connection needed):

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

Validate migrations and queries against a `firebirdsql/firebird:5` service container:

```bash
for f in sql/**/*.sql; do
  uv run fb-harness check "$f" --fail-on-natural --json
done
```
