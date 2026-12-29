# Session 07 — Live Verification in Codex CLI & All Access Modes

- **Date:** 2026-12-29
- **Branch:** `main`
- **Goal:** Run a live end-to-end OpenAI Codex CLI (`codex exec`) session against `firebird-harness` MCP and verify all 4 HTTP access-mode states.

---

## Live Verification Results

1. **OpenAI Codex CLI (`codex exec` v0.177.4, `gpt-6.2-sol`):**
   - Connected to live `firebird-harness` MCP (`http://127.0.0.1:3003/mcp`) and executed 8 MCP tool calls in 27 s (12,979 tokens) with zero errors, confirming `fb_get_db_info`, `fb_search_objects`, `fb_get_table_schema`, `fb_get_object_source`, `fb_get_dependencies`, `fb_validate_and_explain` (0 `NATURAL` scans), and `fb_sample_query` (`REF_CONTRAGENTS.INN` -> `***MASKED***`).
   - Added MCP `ToolAnnotations` (`read_only_hint=True, destructive_hint=False` on the 8 read-only tools; `destructive_hint=True` on `fb_apply_sql`).
2. **All Access Modes via `/health`:**
   - `restricted` -> `write_enabled: false` (8 tools)
   - `dev` -> `write_enabled: false` (8 tools + DDL rollback compile)
   - `write` without `FB_ALLOW_WRITE=true` -> `write_enabled: false` (dual opt-in enforced)
   - `write` + `FB_ALLOW_WRITE=true` -> `write_enabled: true` (9 tools)
