"""Tests for `fb_harness.mcp_server` (tool registration, health route, live tool calls)."""

from __future__ import annotations

import asyncio
import json

import pytest
from starlette.testclient import TestClient

from fb_harness.config import AccessMode, HarnessSettings
from fb_harness.mcp_server import create_mcp_server

EXPECTED_CORE_TOOLS = {
    "fb_get_db_info",
    "fb_search_objects",
    "fb_get_table_schema",
    "fb_get_object_source",
    "fb_get_dependencies",
    "fb_validate_and_explain",
    "fb_sample_query",
    "fb_get_health_snapshot",
}


def test_mcp_registers_8_tools_in_restricted_and_9_in_write() -> None:
    cfg_ro = HarnessSettings(_env_file=None).model_copy(  # type: ignore[call-arg]
        update={"access_mode": AccessMode.RESTRICTED, "allow_write": False}
    )
    server_ro = create_mcp_server(cfg_ro)
    ro_list = asyncio.run(server_ro.list_tools())
    ro_tools = {t.name for t in ro_list}
    assert ro_tools == EXPECTED_CORE_TOOLS
    assert all(t.annotations and t.annotations.read_only_hint is True for t in ro_list)

    cfg_write = cfg_ro.model_copy(
        update={"access_mode": AccessMode.WRITE, "allow_write": True}
    )
    server_w = create_mcp_server(cfg_write)
    w_list = asyncio.run(server_w.list_tools())
    w_tools = {t.name for t in w_list}
    assert w_tools == EXPECTED_CORE_TOOLS | {"fb_apply_sql"}
    apply_tool = next(t for t in w_list if t.name == "fb_apply_sql")
    assert apply_tool.annotations and apply_tool.annotations.destructive_hint is True


def test_mcp_http_health_route() -> None:
    cfg = HarnessSettings(_env_file=None).model_copy(  # type: ignore[call-arg]
        update={"access_mode": AccessMode.RESTRICTED, "allow_write": False}
    )
    server = create_mcp_server(cfg)
    app = server.streamable_http_app(streamable_http_path="/mcp")
    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["service"] == "firebird-harness"
        assert body["access_mode"] == "restricted"
        assert body["write_enabled"] is False


@pytest.mark.integration
def test_mcp_tools_live_calls() -> None:
    cfg = HarnessSettings().model_copy(
        update={"access_mode": AccessMode.RESTRICTED, "allow_write": False}
    )
    server = create_mcp_server(cfg)

    def call(name: str, args: dict | None = None) -> dict:
        result = asyncio.run(server.call_tool(name, args or {}))
        # mcp 2.x returns CallToolResult or (content, structured)
        if hasattr(result, "structuredContent") and result.structuredContent:
            return result.structuredContent
        if isinstance(result, tuple) and len(result) == 2 and isinstance(result[1], dict):
            return result[1]
        content = result.content if hasattr(result, "content") else result
        return json.loads(content[0].text)

    info = call("fb_get_db_info")
    assert info["ok"] is True
    assert info["object_counts"]["tables"] == 17

    found = call("fb_search_objects", {"query": "CONTRAGENTS", "object_types": ["table"]})
    assert found["ok"] is True
    assert found["objects"][0]["name"] == "REF_CONTRAGENTS"

    schema = call("fb_get_table_schema", {"table_name": "REF_CONTRAGENTS"})
    assert schema["ok"] is True

    src = call("fb_get_object_source", {"object_name": "PKG_ORDERS"})
    assert src["ok"] is True

    deps = call("fb_get_dependencies", {"object_name": "DOC_ORDERS"})
    assert deps["ok"] is True

    plan = call(
        "fb_validate_and_explain",
        {"sql": "SELECT FIRST 5 ID FROM DOC_ORDERS WHERE STATUS_CODE = 'CNF'"},
    )
    assert plan["ok"] is True

    sample = call(
        "fb_sample_query",
        {"sql": "SELECT FIRST 3 ID, INN FROM REF_CONTRAGENTS ORDER BY ID", "limit": 3},
    )
    assert sample["ok"] is True
    assert sample["masked_columns"] == ["INN"]

    health = call("fb_get_health_snapshot")
    assert health["ok"] is True
