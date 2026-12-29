# Installation, Profiles (`minimal` vs `guided`) & Agent Integration

## 1. Two Runtime Options (`libfbclient`)

`firebird-driver` requires the native `libfbclient` shared library.

### Option A — Directly on Host (when Firebird / `Firebird.framework` is installed)
```bash
uv sync --extra dev --extra eval
# or install globally as a CLI tool:
uv tool install .
```
On macOS, `fb-harness` automatically discovers `/Library/Frameworks/Firebird.framework/Versions/A/Libraries/libfbclient.dylib`, or you can point to any library via `FB_CLIENT_LIBRARY`.

### Option B — Without Host `libfbclient` (Docker `dev` profile)
[`Dockerfile.dev`](../../Dockerfile.dev) copies native `libfbclient.so.5.0.4` straight from the official `firebirdsql/firebird:5` image alongside `uv` and Python 3.12:
```bash
docker-compose up -d firebird --wait
docker-compose --profile dev run --rm dev uv run fb-harness seed
docker-compose --profile dev run --rm dev uv run fb-harness smoke
```

## 2. Choosing a Profile: `minimal` vs `guided`

A single heavy harness is suboptimal across different model tiers:
- **`--profile minimal`** (~80 tokens in `AGENTS.md`): built for frontier models (`gpt-6.2-sol`, `gpt-6.3-astra`, Claude). Provides live schema, `PREPARE`/`EXPLAIN`, `sample_query`, and guardrails without verbose micromanagement.
- **`--profile guided`** (~250 tokens in `AGENTS.md` + full `skills/firebird-*` pack): built for open-weight and local models (such as `Qwen/Qwen3.8-27B-FP8` in RedCode), where an explicit workflow and dialect cheat sheets deliver a 2.5x jump in accuracy.

## 3. Non-Destructive Installer (`fb-harness init` / `uninstall`)

```bash
# Dry-run preview without modifying disk
fb-harness init redcode -n

# Install into the current project (smart defaults: guided for redcode/all, minimal for claude/codex/grok)
fb-harness init redcode|claude|codex|grok|all [-g] [-p minimal|guided]

# Cleanly remove only fb-harness artifacts
fb-harness uninstall redcode [-g]
```

### Hard Safety Guarantees (verified by `tests/test_installer.py`)
1. **Managed skill isolation:** only `fb-harness`-managed skills (allowlist + `.fb-harness-managed` marker) are ever created, updated, or removed. Other user/team skills (such as `firebird-team`, `codex-review`, `reuse-first`) are never touched. User-edited managed skills are never overwritten without `--force`.
2. **Marker-bounded `AGENTS.md` / `CLAUDE.md` edits:** only the block between `<!-- fb-harness:start profile=... -->` and `<!-- fb-harness:end -->` is updated. Repeated runs are idempotent, switching `-p` replaces only that block, and all surrounding user prose and whitespace remain untouched.
3. **Surgical MCP config merge + backup:**
   - JSON (`.mcp.json`, `~/.claude.json`, `redcode.json`) and TOML (`.codex/config.toml`, `~/.codex/config.toml`, `.grok/config.toml`, `~/.grok/config.toml` via `tomlkit` preserving comments) modify **only the `firebird-harness` key**.
   - A `<file>.fb-harness.bak` backup is created before modifying any existing config file.

## 4. Tool-Specific Guides
- **RedCode (RED SOFT):** [`integrations/redcode/README.md`](../../integrations/redcode/README.md) (`stdio`, Docker HTTP `/mcp` + `/health`, `fb-*` commands, `redcode reload`, `rdb-mcp-server` env compatibility).
- **Claude / `pre-commit` / CI hooks:** [`integrations/hooks/README.md`](../../integrations/hooks/README.md).
