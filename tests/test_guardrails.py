"""Unit tests for SQL guardrails, confirm tokens, PII masking, and audit logging."""

from __future__ import annotations

import json
import time
from pathlib import Path

from fb_harness.guardrails import (
    ConfirmationStore,
    append_audit_log,
    is_dev_rollback_ddl,
    mask_rows,
    validate_readonly_select,
    validate_write_sql,
)


def test_readonly_select_allows_select_and_cte() -> None:
    assert validate_readonly_select("SELECT FIRST 5 ID FROM DOC_ORDERS").allowed is True
    assert validate_readonly_select("SELECT 1 FROM RDB$DATABASE;").allowed is True
    assert (
        validate_readonly_select(
            "WITH CTE AS (SELECT ID FROM DOC_ORDERS) SELECT * FROM CTE"
        ).allowed
        is True
    )


def test_readonly_select_ignores_keywords_in_comments_and_strings() -> None:
    sql = """
    -- DROP TABLE DOC_ORDERS; DELETE FROM DOC_ORDERS
    /* UPDATE DOC_ORDERS SET TOTAL_AMOUNT = 0 */
    SELECT ID, 'DELETE UPDATE INSERT DROP' AS TAG
    FROM DOC_ORDERS
    """
    assert validate_readonly_select(sql).allowed is True


def test_readonly_select_blocks_writes_locks_and_multistatement() -> None:
    forbidden = [
        "INSERT INTO DOC_ORDERS (ID) VALUES (1)",
        "UPDATE DOC_ORDERS SET NOTE = 'x' WHERE ID = 1",
        "DELETE FROM DOC_ORDERS WHERE ID = 1",
        "DROP TABLE DOC_ORDERS",
        "EXECUTE PROCEDURE SP_RECALC_ORDER_TOTAL(1)",
        "EXECUTE BLOCK AS BEGIN END",
        "SELECT 1 FROM RDB$DATABASE; DELETE FROM DOC_ORDERS WHERE ID = 1",
        "SELECT 1 FROM RDB$DATABASE; SELECT 2 FROM RDB$DATABASE",
        "SELECT ID FROM DOC_ORDERS WHERE ID = 1 FOR UPDATE",
        "SELECT ID FROM DOC_ORDERS WHERE ID = 1 WITH LOCK",
        "SELECT NEXT VALUE FOR GEN_ORDER_NO FROM RDB$DATABASE",
        "SELECT GEN_ID(GEN_ORDER_NO, 1) FROM RDB$DATABASE",
        "SELECT RDB$SET_CONTEXT('USER_SESSION', 'K', 'V') FROM RDB$DATABASE",
        "WITH X AS (SELECT 1 FROM RDB$DATABASE) DELETE FROM DOC_ORDERS WHERE ID = 1",
    ]
    for sql in forbidden:
        res = validate_readonly_select(sql)
        assert res.allowed is False, f"Expected blocked SQL: {sql}"


def test_dev_rollback_ddl_detection() -> None:
    assert is_dev_rollback_ddl("CREATE OR ALTER PROCEDURE SP_X AS BEGIN END") is True
    assert is_dev_rollback_ddl("CREATE OR ALTER TRIGGER TRG_X FOR DOC_ORDERS AS BEGIN END") is True
    assert is_dev_rollback_ddl("CREATE VIEW V_X AS SELECT 1 AS A FROM RDB$DATABASE") is True
    assert is_dev_rollback_ddl("RECREATE PACKAGE BODY PKG_ORDERS AS BEGIN END") is True
    assert is_dev_rollback_ddl("DROP DATABASE") is False
    assert is_dev_rollback_ddl("DELETE FROM DOC_ORDERS WHERE ID = 1") is False


def test_write_sql_guardrails() -> None:
    assert validate_write_sql("DROP DATABASE").allowed is False
    assert validate_write_sql("DELETE FROM DOC_ORDERS").allowed is False
    assert validate_write_sql("UPDATE DOC_ORDERS SET NOTE = 'x'").allowed is False
    assert validate_write_sql("DELETE FROM DOC_ORDERS WHERE ID = 999999").allowed is True
    assert validate_write_sql("UPDATE DOC_ORDERS SET NOTE = 'x' WHERE ID = 1").allowed is True
    assert (
        validate_write_sql("UPDATE DOC_ORDERS SET NOTE = 'x'", allow_unfiltered_dml=True).allowed
        is True
    )
    assert (
        validate_write_sql("UPDATE DOC_ORDERS SET NOTE = 'x' WHERE ID = 1; DROP TABLE X").allowed
        is False
    )


def test_confirmation_store_roundtrip_one_time_and_ttl(tmp_path: Path) -> None:
    pending = tmp_path / ".fb-harness-pending.json"
    store = ConfirmationStore(pending, ttl_sec=60)

    sql = "UPDATE DOC_ORDERS SET NOTE = 'test' WHERE ID = 1"
    dsn_a = "127.0.0.1/3050:/var/lib/firebird/data/db_a.fdb"
    dsn_b = "127.0.0.1/3050:/var/lib/firebird/data/db_b.fdb"
    token = store.issue(sql, dsn=dsn_a)
    assert len(token) == 24
    assert pending.exists()

    # Cross-database replay fails (token bound to DSN)
    wrong_db = store.consume(sql, token, dsn=dsn_b)
    assert wrong_db.allowed is False

    # Mismatched SQL fails
    bad = store.consume("UPDATE DOC_ORDERS SET NOTE = 'other' WHERE ID = 1", token, dsn=dsn_a)
    assert bad.allowed is False

    # Whitespace/case-equivalent SQL on same DSN succeeds (normalized hash)
    ok = store.consume("  update   DOC_ORDERS set note = 'test' where id = 1; ", token, dsn=dsn_a)
    assert ok.allowed is True

    # Second use of same token fails (one-time)
    replay = store.consume(sql, token, dsn=dsn_a)
    assert replay.allowed is False

    # Expired token fails
    expired_store = ConfirmationStore(pending, ttl_sec=0)
    exp_tok = expired_store.issue(sql, dsn=dsn_a)
    time.sleep(0.01)
    assert expired_store.consume(sql, exp_tok, dsn=dsn_a).allowed is False


def test_mask_rows_and_audit_log(tmp_path: Path) -> None:
    pattern = r"(?i)(pass|pwd|secret|token|hash|passport|snils|inn|card_num)"
    cols = ["ID", "NAME", "TAX_ID", "API_TOKEN_HASH"]
    rows = [[1, "OOO Sever", "7700000001", "abcdef1234"]]
    masked, masked_cols = mask_rows(
        cols,
        rows,
        pattern,
        source_fields=["ID", "NAME", "INN", "API_TOKEN_HASH"],
    )
    assert masked_cols == ["TAX_ID", "API_TOKEN_HASH"]
    assert masked == [[1, "OOO Sever", "***MASKED***", "***MASKED***"]]

    audit_file = tmp_path / "audit.jsonl"
    append_audit_log(
        audit_file,
        mode="write",
        sql="UPDATE DOC_ORDERS SET NOTE = 'x' WHERE ID = 1",
        dry_run=False,
        affected_rows=1,
        status="committed",
    )
    lines = audit_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["status"] == "committed"
    assert entry["affected_rows"] == 1
    assert "timestamp" in entry
