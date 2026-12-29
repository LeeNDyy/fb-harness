# Local Firebird 5.0 Docker Stand for Testing & Development

Spin up Firebird 5.0, populate the realistic mini-ERP database (17 tables, **142,841 rows**), and run the test suite or live MCP server without installing a local `Firebird.framework`:

## 1. Start Firebird 5.0 and the MCP Server (loopback `127.0.0.1` only)
```bash
docker-compose up -d
```
Services exposed locally:
- Firebird 5.0: `127.0.0.1:3050`
- MCP server (`streamable-http`): `http://127.0.0.1:3003/mcp` and `http://127.0.0.1:3003/health`

## 2. Seed the Mini-ERP Database (once) and Connect Codex / RedCode
```bash
docker-compose --profile dev run --rm dev uv run fb-harness seed

# Connect Codex CLI:
codex mcp add firebird-harness --url http://127.0.0.1:3003/mcp

# Or connect RedCode:
redcode mcp add firebird-harness --url http://127.0.0.1:3003/mcp
redcode reload
```
Then open a terminal in the project folder, start `codex` (or `redcode`), and ask: *"Let's work with the database — what can you inspect?"*.

## 3. Run Unit/Integration Tests, Linter, and Oracle Benchmark
```bash
docker-compose --profile dev run --rm dev uv run pytest
docker-compose --profile dev run --rm dev uv run ruff check
docker-compose --profile dev run --rm dev uv run fb-harness eval --mode reference --no-save
```

## 4. Run the HTTP MCP Server Directly (Docker / RedCode)
```bash
fb-harness mcp --transport http --host 127.0.0.1 --port 3003 --access-mode restricted
```
Endpoints: `http://127.0.0.1:3003/mcp` and `http://127.0.0.1:3003/health`.
