# Session 07 — Live Verification in Codex CLI, RedCode & All Access Modes

- **Date:** 2026-12-29
- **Branch:** `main`
- **Goal:** Verify live compatibility with installed RedCode (`~/.redcode/bin/redcode`), run a live end-to-end OpenAI Codex CLI (`codex exec`) session against `firebird-harness` MCP, and verify all 4 HTTP access-mode states.

---

## Live Verification Results

1. **RedCode (`~/.redcode/bin/redcode`):**
   - Verified native `redcode mcp add` schema matches `fb-harness init redcode` byte-for-byte.
   - Confirmed available models: `redsoft-personal/Qwen/Qwen3.8-27B-FP8`, `redsoft/Qwen/Qwen3.8-27B-FP8`.
   - `redcode reload` + `redcode mcp list` showed **`✓ firebird-harness connected`** over `streamable-http` (`POST /mcp HTTP/1.1 200 OK`).
2. **OpenAI Codex CLI (`codex exec` v0.177.4, `gpt-6.2-sol`):**
   - Connected to live `firebird-harness` MCP (`http://127.0.0.1:3003/mcp`) and executed 8 MCP tool calls in 27 s (12,979 tokens) with zero errors, confirming `fb_get_db_info`, `fb_search_objects`, `fb_get_table_schema`, `fb_get_object_source`, `fb_get_dependencies`, `fb_validate_and_explain` (0 `NATURAL` scans), and `fb_sample_query` (`REF_CONTRAGENTS.INN` -> `***MASKED***`).
   - Added MCP `ToolAnnotations` (`read_only_hint=True, destructive_hint=False` on the 8 read-only tools; `destructive_hint=True` on `fb_apply_sql`).
3. **All Access Modes via `/health`:**
   - `restricted` -> `write_enabled: false` (8 tools)
   - `dev` -> `write_enabled: false` (8 tools + DDL rollback compile)
   - `write` without `FB_ALLOW_WRITE=true` -> `write_enabled: false` (dual opt-in enforced)
   - `write` + `FB_ALLOW_WRITE=true` -> `write_enabled: true` (9 tools)
