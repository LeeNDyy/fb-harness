"""Integration tests for `metadata.py` and `db.py` against live Firebird 5.0 mini-ERP DB."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fb_harness.config import AccessMode, HarnessSettings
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

pytestmark = pytest.mark.integration


def _settings(
    mode: AccessMode = AccessMode.RESTRICTED,
    allow_write: bool = False,
    max_affected_rows: int = 100,
) -> HarnessSettings:
    base = HarnessSettings()
    return base.model_copy(
        update={
            "access_mode": mode,
            "allow_write": allow_write,
            "max_affected_rows": max_affected_rows,
        }
    )


def test_get_db_info_and_search_objects() -> None:
    cfg = _settings()
    info = get_db_info(cfg)
    assert info["ok"] is True
    assert info["engine_version"].startswith("5.")
    assert info["sql_dialect"] == 3
    assert info["default_charset"] == "UTF8"
    assert info["object_counts"]["tables"] == 17
    assert info["object_counts"]["views"] == 3
    assert info["object_counts"]["procedures"] == 6
    assert info["object_counts"]["triggers"] == 4
    assert info["object_counts"]["packages"] == 1
    assert info["object_counts"]["generators"] == 4

    found = search_objects(cfg, "order", object_types=["table", "package"])
    assert found["ok"] is True
    names = {obj["name"] for obj in found["objects"]}
    assert "DOC_ORDERS" in names
    assert "DOC_ORDER_ITEMS" in names
    assert "PKG_ORDERS" in names

    # Search by RDB$DESCRIPTION text
    by_desc = search_objects(cfg, "hidden side effect", object_types=["trigger"])
    assert by_desc["ok"] is True
    assert any(obj["name"] == "TRG_ORDER_ITEMS_AIUD_RECALC" for obj in by_desc["objects"])


def test_get_table_schema_and_expression_index_stats() -> None:
    cfg = _settings()
    orders = get_table_schema(cfg, "DOC_ORDERS")
    assert orders["ok"] is True
    assert orders["object_type"] == "table"
    assert orders["primary_key"] == ["ID"]
    assert any(fk["ref_table"] == "REF_CONTRAGENTS" for fk in orders["foreign_keys"])
    assert any(t["name"] == "TRG_ORDERS_AU_AUDIT" for t in orders["triggers"])

    idx_by_name = {idx["name"]: idx for idx in orders["indexes"]}
    assert "IDX_ORDERS_STATUS_DATE" in idx_by_name
    assert idx_by_name["IDX_ORDERS_STATUS_DATE"]["columns"] == ["STATUS_CODE", "ORDER_DATE"]
    assert idx_by_name["IDX_ORDERS_STATUS_DATE"]["statistics"] is not None
    assert idx_by_name["IDX_ORDERS_STATUS_DATE"]["statistics"] > 0

    contragents = get_table_schema(cfg, "REF_CONTRAGENTS")
    expr_idx = next(
        idx for idx in contragents["indexes"] if idx["name"] == "IDX_CONTRAGENTS_UPPER_NAME"
    )
    assert expr_idx["expression_source"] is not None
    assert "UPPER" in expr_idx["expression_source"].upper()

    # Also works for views
    view = get_table_schema(cfg, "V_OVERDUE_ORDERS")
    assert view["ok"] is True
    assert view["object_type"] == "view"
    assert len(view["columns"]) >= 10


def test_get_object_source_for_all_object_kinds() -> None:
    cfg = _settings()

    proc = get_object_source(cfg, "SP_GET_CONTRAGENT_TURNOVER", object_type="procedure")
    assert proc["ok"] is True
    assert proc["procedure_type"] == "selectable"
    assert any(p["name"] == "P_CONTRAGENT_ID" for p in proc["input_params"])
    assert any(p["name"] == "TOTAL_DEBT" for p in proc["output_params"])
    assert "SUSPEND" in (proc["source"] or "").upper()

    trg = get_object_source(cfg, "TRG_ORDER_ITEMS_AIUD_RECALC", object_type="trigger")
    assert trg["ok"] is True
    assert trg["table"] == "DOC_ORDER_ITEMS"
    assert trg["active"] is True
    assert "SP_RECALC_ORDER_TOTAL" in (trg["source"] or "").upper()

    view = get_object_source(cfg, "V_ACTIVE_ORDERS", object_type="view")
    assert view["ok"] is True
    assert "DOC_ORDERS" in (view["source"] or "").upper()

    pkg = get_object_source(cfg, "PKG_ORDERS", object_type="package")
    assert pkg["ok"] is True
    assert "CALC_LINE_NET" in (pkg["header_source"] or "").upper()
    assert "GET_ORDER_SUMMARY" in (pkg["body_source"] or "").upper()


def test_get_dependencies_bidirectional() -> None:
    cfg = _settings()
    deps = get_dependencies(cfg, "SP_RECALC_ORDER_TOTAL")
    assert deps["ok"] is True
    depends_on_names = {d["name"] for d in deps["depends_on"]}
    depended_by_names = {d["name"] for d in deps["depended_by"]}
    assert "DOC_ORDERS" in depends_on_names
    assert "DOC_ORDER_ITEMS" in depends_on_names
    assert "TRG_ORDER_ITEMS_AIUD_RECALC" in depended_by_names
    assert "PKG_ORDERS" in depended_by_names


def test_validate_and_explain_indexed_natural_error_and_dev_rollback() -> None:
    cfg_ro = _settings(AccessMode.RESTRICTED)

    # 1. Indexed query
    ok_res = validate_and_explain(
        "SELECT FIRST 10 ID, ORDER_NO FROM DOC_ORDERS "
        "WHERE STATUS_CODE = 'CNF' AND ORDER_DATE >= '2025-01-01'",
        cfg_ro,
    )
    assert ok_res["ok"] is True
    assert "IDX_ORDERS_STATUS_DATE" in (ok_res["plan"] or "")
    assert ok_res["warnings"] == []
    assert len(ok_res["columns"]) == 2

    # 2. Full-table NATURAL scan warning
    nat_res = validate_and_explain(
        "SELECT ID FROM DOC_ORDERS WHERE NOTE CONTAINING 'Priority'",
        cfg_ro,
    )
    assert nat_res["ok"] is True
    assert any(w["table"] == "DOC_ORDERS" for w in nat_res["warnings"])

    # 3. Dialect error (LIMIT) -> PREPARE fails + lint warning + hint
    bad_res = validate_and_explain("SELECT ID FROM DOC_ORDERS LIMIT 5", cfg_ro)
    assert bad_res["ok"] is False
    assert any(w["code"] == "FB001" for w in bad_res["lint_warnings"])
    assert bad_res["error"]["hint"] is not None

    # 4. DDL rollback compilation blocked in restricted, allowed & rolled back in dev
    ddl = (
        "CREATE OR ALTER PROCEDURE SP_TMP_STAGE2_TEST "
        "RETURNS (X INTEGER) AS BEGIN X = 1; SUSPEND; END"
    )
    ddl_ro = validate_and_explain(ddl, cfg_ro)
    assert ddl_ro["ok"] is False

    cfg_dev = _settings(AccessMode.DEV)
    ddl_dev = validate_and_explain(ddl, cfg_dev)
    assert ddl_dev["ok"] is True
    assert ddl_dev["rolled_back"] is True

    # Verify rollback actually left no SP_TMP_STAGE2_TEST behind
    assert get_object_source(cfg_ro, "SP_TMP_STAGE2_TEST")["ok"] is False


def test_sample_query_masking_io_stats_and_readonly_block() -> None:
    cfg = _settings(AccessMode.RESTRICTED)

    res = sample_query(
        "SELECT FIRST 5 ID, NAME, INN AS TAX_ID FROM REF_CONTRAGENTS ORDER BY ID",
        cfg,
        limit=5,
    )
    assert res["ok"] is True
    assert res["row_count"] == 5
    # Aliasing INN -> TAX_ID must still be masked via underlying column name!
    assert res["masked_columns"] == ["TAX_ID"]
    assert all(row[2] == "***MASKED***" for row in res["rows"])
    assert res["io_stats"] is not None
    assert res["io_stats"]["page_fetches"] >= 0

    # Write & sequence mutation attempts blocked before reaching DB
    blocked = sample_query("DELETE FROM DOC_ORDERS WHERE ID = 1", cfg)
    assert blocked["ok"] is False
    seq_blocked = sample_query("SELECT NEXT VALUE FOR GEN_ORDER_NO FROM RDB$DATABASE", cfg)
    assert seq_blocked["ok"] is False


def test_health_snapshot() -> None:
    cfg = _settings(AccessMode.RESTRICTED)
    snap = get_health_snapshot(cfg)
    assert snap["ok"] is True
    tx = snap["transactions"]
    assert tx["next_transaction"] >= tx["oldest_active"] >= tx["oldest_transaction"]
    assert tx["oat_oit_gap"] >= 0
    assert snap["attachments"]["total"] >= 1


def test_apply_sql_restricted_vs_write_two_phase_and_row_cap(tmp_path: Path) -> None:
    pending = tmp_path / ".fb-harness-pending.json"
    audit = tmp_path / "audit.jsonl"

    # 1. Refused in restricted and dev modes
    for mode in (AccessMode.RESTRICTED, AccessMode.DEV):
        res = apply_sql(
            "UPDATE DOC_ORDERS SET NOTE = 'blocked' WHERE ID = 1",
            _settings(mode, allow_write=False),
            pending_path=pending,
            audit_path=audit,
        )
        assert res == {"ok": False, "error": "Write mode is disabled"}

    # 2. Refused in write mode without FB_ALLOW_WRITE=true
    res_no_flag = apply_sql(
        "UPDATE DOC_ORDERS SET NOTE = 'blocked' WHERE ID = 1",
        _settings(AccessMode.WRITE, allow_write=False),
        pending_path=pending,
        audit_path=audit,
    )
    assert res_no_flag == {"ok": False, "error": "Write mode is disabled"}

    cfg_write = _settings(AccessMode.WRITE, allow_write=True, max_affected_rows=5)

    # 3. Unfiltered UPDATE blocked even in write mode
    unfiltered = apply_sql(
        "UPDATE DOC_ORDERS SET NOTE = 'oops'",
        cfg_write,
        dry_run=True,
        pending_path=pending,
        audit_path=audit,
    )
    assert unfiltered["ok"] is False

    # 4. Safe two-phase UPDATE on a single non-destructive row (and restore original value)
    orig = sample_query("SELECT NOTE FROM DOC_ORDERS WHERE ID = 1", cfg_write, limit=1)
    orig_note = orig["rows"][0][0]
    sql_update = "UPDATE DOC_ORDERS SET NOTE = 'stage2_write_test' WHERE ID = 1"

    phase1 = apply_sql(
        sql_update,
        cfg_write,
        dry_run=True,
        pending_path=pending,
        audit_path=audit,
    )
    assert phase1["ok"] is True
    assert phase1["dry_run"] is True
    token = phase1["confirm_token"]

    phase2 = apply_sql(
        sql_update,
        cfg_write,
        dry_run=False,
        confirm_token=token,
        pending_path=pending,
        audit_path=audit,
    )
    assert phase2["ok"] is True
    assert phase2["committed"] is True
    assert phase2["affected_rows"] == 1

    # Restore original NOTE on ID=1
    restore_sql = (
        "UPDATE DOC_ORDERS SET NOTE = NULL WHERE ID = 1"
        if orig_note is None
        else f"UPDATE DOC_ORDERS SET NOTE = '{orig_note}' WHERE ID = 1"
    )
    r1 = apply_sql(restore_sql, cfg_write, dry_run=True, pending_path=pending, audit_path=audit)
    assert apply_sql(
        restore_sql,
        cfg_write,
        dry_run=False,
        confirm_token=r1["confirm_token"],
        pending_path=pending,
        audit_path=audit,
    )["committed"] is True

    # 5. Exceeding FB_MAX_AFFECTED_ROWS triggers automatic ROLLBACK
    big_sql = "UPDATE DOC_ORDERS SET NOTE = 'rolled_back_test' WHERE ID <= 20"
    b1 = apply_sql(big_sql, cfg_write, dry_run=True, pending_path=pending, audit_path=audit)
    b2 = apply_sql(
        big_sql,
        cfg_write,
        dry_run=False,
        confirm_token=b1["confirm_token"],
        pending_path=pending,
        audit_path=audit,
    )
    assert b2["ok"] is False
    assert b2["committed"] is False
    assert b2["affected_rows"] == 20

    # Verify audit.jsonl recorded all write events
    audit_entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()]
    statuses = [e["status"] for e in audit_entries]
    assert "blocked" in statuses
    assert "dry_run_ok" in statuses
    assert "committed" in statuses
    assert "rolled_back_max_rows" in statuses
