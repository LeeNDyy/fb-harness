# Integrating `firebird-agent-harness` with RedCode (RED SOFT)

`firebird-agent-harness` is designed for native operation with **RedCode** (including open-weight models such as **`Qwen/Qwen3.8-27B-FP8`**) and shares environment variable names with enterprise `rdb-mcp-server`.

## Recommended Profile
For 27B–32B open-weight models (such as `Qwen/Qwen3.8-27B-FP8` in RedCode), use the default **`guided`** profile — it connects the 8 compact MCP tools, concise `firebird-*` skills, `fb-*` commands, and a step-by-step `AGENTS.md` workflow.

---

## One-Command Setup

### Project Scope (default)
```bash
fb-harness init redcode
redcode reload
```
Non-destructively installs (without modifying unrelated user files or configs):
- `.redcode/skills/firebird-*/SKILL.md` — Firebird 5.0 / PSQL skills;
- `.redcode/commands/fb-check.md`, `fb-health.md`, `fb-explain.md` — custom RedCode commands;
- marker-bounded block `<!-- fb-harness:start ... --> ... <!-- fb-harness:end -->` in `./AGENTS.md`;
- `mcp.firebird-harness` entry in `redcode.json` (creating `redcode.json.fb-harness.bak` first).

### User / Global Scope (`-g` / `--scope user`)
```bash
fb-harness init redcode -g
redcode reload
```
Installs into `~/.config/redcode/skills/firebird-*`, `~/.config/redcode/commands/fb-*.md`, `~/.config/redcode/AGENTS.md`, and `~/.config/redcode/redcode.json`.

*(Add `-n` / `--dry-run` to preview changes; run `fb-harness uninstall redcode [-g]` to remove only `fb-harness` entries.)*

---

## MCP Connection Options

### Option 1: Local `stdio` (default, no open ports)
Configured automatically in `redcode.json` by `fb-harness init redcode`:
```json
{
  "mcp": {
    "firebird-harness": {
      "type": "local",
      "command": ["fb-harness", "mcp", "--access-mode", "restricted"],
      "enabled": true
    }
  }
}
```
Or manually via the RedCode CLI:
```bash
redcode mcp add firebird-harness -- fb-harness mcp --access-mode restricted
```

### Option 2: Remote / Docker HTTP (`streamable-http`: `/mcp` & `/health`)
When running `fb-harness` inside Docker (e.g. on a machine without host `libfbclient`):
```bash
fb-harness mcp --transport http --host 127.0.0.1 --port 3003 --access-mode restricted
```
Connect RedCode:
```bash
redcode mcp add firebird-harness --url http://127.0.0.1:3003/mcp
redcode reload
```
Health check: `GET http://127.0.0.1:3003/health`.

### Option 3: CLI Fallback (when MCP is disabled)
All 9 MCP operations have `--json` CLI mirrors:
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

## Compatibility with `rdb-mcp-server`
Uses the exact same environment variables:
```env
FIREBIRD_HOST=127.0.0.1
FIREBIRD_PORT=3050
FIREBIRD_DATABASE=/var/lib/firebird/data/erp_eval.fdb
FIREBIRD_USER=SYSDBA
FIREBIRD_PASSWORD=masterkey
```
`.redcode/skills/firebird-*` and `fb-harness check` work both with `firebird-harness` and alongside enterprise `rdb-mcp-server`.
