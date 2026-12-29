"""MCP server exposing 8 compact read/dev Firebird tools (+ 9th `fb_apply_sql` in write mode).

Built on official Python `mcp` SDK (`MCPServer` in mcp 2.x; compatible with `stdio`
and `streamable-http` at `/mcp` + `/health` for RedCode and Docker deployments).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse

from fb_harness import __version__
from fb_harness.config import HarnessSettings
from fb_harness.db import (
    apply_sql,
    get_health_snapshot,
    sample_query,
    validate_and_explain,
)
from fb_harness.metadata import (
    get_db_info,
    get_dependencies,
    get_object_source,
    get_table_schema,
    search_objects,
)

SERVER_INSTRUCTIONS = (
    "Firebird 5.0 / Red Database 5 harness. Always inspect real metadata via "
    "`fb_search_objects` / `fb_get_table_schema` before writing SQL, check legacy "
    "procedures/triggers via `fb_get_object_source` / `fb_get_dependencies`, and verify "
    "generated SQL/PSQL with `fb_validate_and_explain` before replying."
)


def create_mcp_server(
    settings: HarnessSettings | None = None,
    *,
    pending_path: Path | str = Path(".fb-harness-pending.json"),
    audit_path: Path | str = Path("audit.jsonl"),
) -> MCPServer:
    """Create and configure the `firebird-harness` MCPServer instance."""
    cfg = settings or HarnessSettings()
    server = MCPServer(
        name="firebird-harness",
        version=__version__,
        instructions=SERVER_INSTRUCTIONS,
    )

    @server.custom_route("/health", methods=["GET"])
    async def health_route(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "service": "firebird-harness",
                "version": __version__,
                "access_mode": cfg.access_mode.value,
                "write_enabled": cfg.write_enabled,
            }
        )

    ro_annotations = ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=False,
    )
    write_annotations = ToolAnnotations(
        read_only_hint=False,
        destructive_hint=True,
        idempotent_hint=False,
        open_world_hint=False,
    )

    @server.tool(annotations=ro_annotations)
    def fb_get_db_info() -> dict[str, Any]:
        """Return Firebird version, ODS, SQL dialect, charset, page size, and object counts."""
        return get_db_info(cfg)

    @server.tool(annotations=ro_annotations)
    def fb_search_objects(
        query: str,
        object_types: list[str] | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """Search user DB objects by substring in name or RDB$DESCRIPTION.

        Supported `object_types`: table, view, procedure, trigger, package, generator.
        """
        return search_objects(cfg, query, object_types=object_types, limit=limit)

    @server.tool(annotations=ro_annotations)
    def fb_get_table_schema(table_name: str) -> dict[str, Any]:
        """Return columns, domains, PK, FKs, indexes (with RDB$STATISTICS), and triggers."""
        return get_table_schema(cfg, table_name)

    @server.tool(annotations=ro_annotations)
    def fb_get_object_source(
        object_name: str,
        object_type: str | None = None,
    ) -> dict[str, Any]:
        """Return source code and signature of a procedure, trigger, view, or package."""
        return get_object_source(cfg, object_name, object_type=object_type)

    @server.tool(annotations=ro_annotations)
    def fb_get_dependencies(object_name: str) -> dict[str, Any]:
        """Return bidirectional RDB$DEPENDENCIES graph (`depends_on` and `depended_by`)."""
        return get_dependencies(cfg, object_name)

    @server.tool(annotations=ro_annotations)
    def fb_validate_and_explain(sql: str) -> dict[str, Any]:
        """Lint + PREPARE SQL (or rollback-compile DDL in dev mode) and return EXPLAIN PLAN."""
        return validate_and_explain(sql, cfg)

    @server.tool(annotations=ro_annotations)
    def fb_sample_query(sql: str, limit: int = 20) -> dict[str, Any]:
        """Execute a read-only SELECT (max 50 rows) with PII masking and MON$ I/O stats."""
        return sample_query(sql, cfg, limit=limit)

    @server.tool(annotations=ro_annotations)
    def fb_get_health_snapshot() -> dict[str, Any]:
        """Return MON$ health snapshot: OIT/OAT gap, active attachments, top-5 queries/txs."""
        return get_health_snapshot(cfg)

    if cfg.write_enabled:

        @server.tool(annotations=write_annotations)
        def fb_apply_sql(
            sql: str,
            dry_run: bool = True,
            confirm_token: str | None = None,
        ) -> dict[str, Any]:
            """Apply DML/DDL with two-phase confirmation (`dry_run` -> `confirm_token`) + audit."""
            return apply_sql(
                sql,
                cfg,
                dry_run=dry_run,
                confirm_token=confirm_token,
                pending_path=pending_path,
                audit_path=audit_path,
            )

    return server


def run_mcp_server(
    settings: HarnessSettings | None = None,
    *,
    transport: Literal["stdio", "http", "streamable-http"] = "stdio",
    host: str = "127.0.0.1",
    port: int = 8000,
) -> None:
    """Run the MCP server over stdio (default) or streamable-http (`/mcp` + `/health`)."""
    server = create_mcp_server(settings)
    if transport == "stdio":
        server.run(transport="stdio")
        return

    import uvicorn

    app = server.streamable_http_app(streamable_http_path="/mcp", host=host)
    uvicorn.run(app, host=host, port=port)
