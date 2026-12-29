"""Tests for the full `fb-harness` CLI mirror (`cli.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from fb_harness.cli import app

runner = CliRunner()


def test_cli_version_and_offline_check() -> None:
    ver = runner.invoke(app, ["version"])
    assert ver.exit_code == 0
    assert "fb-harness" in ver.stdout

    ok = runner.invoke(
        app,
        ["check", "SELECT FIRST 5 ID FROM DOC_ORDERS", "--no-db", "--json"],
    )
    assert ok.exit_code == 0
    data_ok = json.loads(ok.stdout)
    assert data_ok["ok"] is True
    assert data_ok["lint_warnings"] == []

    bad = runner.invoke(
        app,
        ["check", "SELECT ID FROM DOC_ORDERS LIMIT 5", "--no-db", "--json"],
    )
    assert bad.exit_code == 1
    data_bad = json.loads(bad.stdout)
    assert data_bad["ok"] is False
    assert any(w["code"] == "FB001" for w in data_bad["lint_warnings"])


def test_cli_check_from_stdin_and_file(tmp_path: Path) -> None:
    stdin_res = runner.invoke(
        app,
        ["check", "-", "--no-db", "--json"],
        input="SELECT IFNULL(NOTE, '') FROM DOC_ORDERS",
    )
    assert stdin_res.exit_code == 1
    assert any(w["code"] == "FB003" for w in json.loads(stdin_res.stdout)["lint_warnings"])

    sql_file = tmp_path / "good.sql"
    sql_file.write_text("SELECT FIRST 1 ID FROM DOC_ORDERS", encoding="utf-8")
    file_res = runner.invoke(app, ["check", str(sql_file), "--no-db", "--json"])
    assert file_res.exit_code == 0

    # Long (>450 byte) inline SQL must not fail with ENAMETOOLONG
    long_sql = "SELECT FIRST 5 ID, ORDER_NO FROM DOC_ORDERS WHERE " + " AND ".join(
        f"ID <> {i}" for i in range(50)
    )
    assert len(long_sql) > 450
    long_res = runner.invoke(app, ["check", long_sql, "--no-db", "--json"])
    assert long_res.exit_code == 0


def test_cli_short_init_ergonomics() -> None:
    r_red = runner.invoke(app, ["init", "redcode", "-n", "--json"])
    assert r_red.exit_code == 0
    d_red = json.loads(r_red.stdout)
    assert d_red["target"] == "redcode"
    assert d_red["profile"] == "guided"
    assert d_red["scope"] == "project"
    assert d_red["dry_run"] is True

    r_claude = runner.invoke(app, ["init", "claude", "-g", "-n", "--json"])
    assert r_claude.exit_code == 0
    d_claude = json.loads(r_claude.stdout)
    assert d_claude["target"] == "claude"
    assert d_claude["profile"] == "minimal"
    assert d_claude["scope"] == "user"

    r_grok = runner.invoke(app, ["init", "grok", "-n", "--json"])
    assert r_grok.exit_code == 0
    d_grok = json.loads(r_grok.stdout)
    assert d_grok["target"] == "grok"
    assert d_grok["profile"] == "minimal"


@pytest.mark.integration
def test_cli_mirror_commands_against_live_firebird() -> None:
    # 1. info
    res_info = runner.invoke(app, ["info", "--json"])
    assert res_info.exit_code == 0
    info = json.loads(res_info.stdout)
    assert info["ok"] is True
    assert info["object_counts"]["tables"] == 17

    # 2. search
    res_search = runner.invoke(app, ["search", "orders", "--type", "table", "--json"])
    assert res_search.exit_code == 0
    search = json.loads(res_search.stdout)
    assert any(o["name"] == "DOC_ORDERS" for o in search["objects"])

    # 3. schema
    res_schema = runner.invoke(app, ["schema", "DOC_ORDERS", "--json"])
    assert res_schema.exit_code == 0
    sch = json.loads(res_schema.stdout)
    assert sch["primary_key"] == ["ID"]
    assert "condition_source" in sch["indexes"][0]

    # 4. source
    res_src = runner.invoke(app, ["source", "PKG_ORDERS", "--json"])
    assert res_src.exit_code == 0
    assert json.loads(res_src.stdout)["type"] == "package"

    # 5. deps
    res_deps = runner.invoke(app, ["deps", "SP_RECALC_ORDER_TOTAL", "--json"])
    assert res_deps.exit_code == 0
    deps = json.loads(res_deps.stdout)
    assert any(d["name"] == "TRG_ORDER_ITEMS_AIUD_RECALC" for d in deps["depended_by"])

    # 6. check (indexed OK vs --fail-on-natural fails)
    res_chk_ok = runner.invoke(
        app,
        [
            "check",
            "SELECT FIRST 5 ID FROM DOC_ORDERS WHERE STATUS_CODE = 'CNF'",
            "--fail-on-natural",
            "--json",
        ],
    )
    assert res_chk_ok.exit_code == 0

    res_chk_nat = runner.invoke(
        app,
        [
            "check",
            "SELECT ID FROM DOC_ORDERS WHERE NOTE CONTAINING 'Priority'",
            "--fail-on-natural",
            "--json",
        ],
    )
    assert res_chk_nat.exit_code == 1

    # 7. sample (with PII masking)
    res_sample = runner.invoke(
        app,
        [
            "sample",
            "SELECT FIRST 3 ID, INN FROM REF_CONTRAGENTS ORDER BY ID",
            "--limit",
            "3",
            "--json",
        ],
    )
    assert res_sample.exit_code == 0
    smp = json.loads(res_sample.stdout)
    assert smp["masked_columns"] == ["INN"]

    # 8. health
    res_health = runner.invoke(app, ["health", "--json"])
    assert res_health.exit_code == 0
    assert json.loads(res_health.stdout)["ok"] is True

    # 9. apply refused in default restricted mode
    res_apply = runner.invoke(
        app,
        ["apply", "UPDATE DOC_ORDERS SET NOTE = 'x' WHERE ID = 1", "--json"],
    )
    assert res_apply.exit_code == 1
    assert json.loads(res_apply.stdout)["error"] == "Write mode is disabled"
