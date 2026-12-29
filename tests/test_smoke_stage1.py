"""Stage 1 smoke tests: script splitter, config, Firebird 5.0 connection, and schema introspection.

Integration tests require a running Firebird 5.0 instance seeded with `uv run fb-harness seed`.
Run unit tests only:        `uv run pytest -m "not integration"`
Run full Stage 1 smoke:     `uv run pytest tests/test_smoke_stage1.py`
"""

from __future__ import annotations

import pytest

from evals.seed_db import DEFAULT_SCHEMA_PATH, TABLE_NAMES, split_firebird_script
from fb_harness.config import AccessMode, HarnessSettings


def test_split_firebird_script_handles_set_term_comments_and_quotes() -> None:
    sample = """
    -- leading comment with ; and ^
    CREATE TABLE T1 (ID INT);
    /* block comment ; with SET TERM ^ ; inside */
    COMMENT ON TABLE T1 IS 'value with ; and ''escaped'' quotes';
    SET TERM ^ ;
    CREATE OR ALTER PROCEDURE P1 AS
    BEGIN
        /* inner ; comment */
        EXECUTE STATEMENT 'SELECT 1 FROM RDB$DATABASE;';
    END^
    SET TERM ; ^
    CREATE INDEX IDX_T1 ON T1 (ID);
    """
    stmts = split_firebird_script(sample)
    assert len(stmts) == 4
    assert stmts[0] == "CREATE TABLE T1 (ID INT)"
    assert stmts[1].startswith("COMMENT ON TABLE T1 IS")
    assert stmts[2].startswith("CREATE OR ALTER PROCEDURE P1")
    assert stmts[2].endswith("END")
    assert stmts[3] == "CREATE INDEX IDX_T1 ON T1 (ID)"


def test_eval_schema_sql_parses_cleanly() -> None:
    assert DEFAULT_SCHEMA_PATH.is_file()
    sql_text = DEFAULT_SCHEMA_PATH.read_text(encoding="utf-8")
    stmts = split_firebird_script(sql_text)
    assert len(stmts) >= 70
    assert any("CREATE TABLE DOC_ORDERS" in s for s in stmts)
    assert any("CREATE OR ALTER PACKAGE PKG_ORDERS" in s for s in stmts)
    assert any("RECREATE PACKAGE BODY PKG_ORDERS" in s for s in stmts)


def test_settings_defaults_and_safety_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "FIREBIRD_HOST",
        "FIREBIRD_PORT",
        "FIREBIRD_DATABASE",
        "FB_ACCESS_MODE",
        "FB_ALLOW_WRITE",
    ):
        monkeypatch.delenv(var, raising=False)
    cfg = HarnessSettings(_env_file=None)  # type: ignore[call-arg]
    assert cfg.access_mode is AccessMode.RESTRICTED
    assert cfg.write_enabled is False
    assert cfg.dsn == "127.0.0.1/3050:/var/lib/firebird/data/erp_eval.fdb"

    cfg_write_no_flag = HarnessSettings(
        _env_file=None,  # type: ignore[call-arg]
        FB_ACCESS_MODE="write",
        FB_ALLOW_WRITE="false",
    )
    assert cfg_write_no_flag.write_enabled is False

    cfg_write_both = HarnessSettings(
        _env_file=None,  # type: ignore[call-arg]
        FB_ACCESS_MODE="write",
        FB_ALLOW_WRITE="true",
    )
    assert cfg_write_both.write_enabled is True


@pytest.mark.integration
def test_firebird_5_connection_and_schema_introspection() -> None:
    from firebird.driver import connect
    from firebird.lib.schema import Schema

    cfg = HarnessSettings()
    cfg.configure_client_library()

    with connect(
        cfg.dsn,
        user=cfg.firebird_user,
        password=cfg.firebird_password,
        charset=cfg.firebird_charset,
    ) as con:
        with con.cursor() as cur:
            cur.execute("SELECT rdb$get_context('SYSTEM', 'ENGINE_VERSION') FROM rdb$database")
            engine_version = cur.fetchone()[0]
            assert str(engine_version).startswith("5.")

            cur.execute("SELECT COUNT(*) FROM DOC_ORDERS")
            orders_count = int(cur.fetchone()[0])
            assert orders_count >= 100

            cur.execute("SELECT COUNT(*) FROM DOC_ORDER_ITEMS")
            items_count = int(cur.fetchone()[0])
            assert items_count >= orders_count

            # Verify SET STATISTICS INDEX populated RDB$STATISTICS
            cur.execute(
                "SELECT RDB$STATISTICS FROM RDB$INDICES "
                "WHERE TRIM(RDB$INDEX_NAME) = 'IDX_ORDERS_CONTR_DATE'"
            )
            stats = cur.fetchone()[0]
            assert stats is not None and stats > 0

            # Verify package function & selectable procedure work
            cur.execute("SELECT PKG_ORDERS.CALC_LINE_NET(2, 100.00, 10.00) FROM RDB$DATABASE")
            assert float(cur.fetchone()[0]) == pytest.approx(180.00)

            cur.execute("SELECT FIRST 5 GROUP_CODE, TREE_DEPTH FROM SP_GET_CATEGORY_TREE(NULL)")
            cat_rows = cur.fetchall()
            assert len(cat_rows) == 5

        schema = Schema()
        schema.bind(con)
        try:
            table_names = {t.name.upper() for t in schema.tables}
            for expected in TABLE_NAMES:
                assert expected in table_names, f"Missing table {expected} in firebird.lib.schema"

            view_names = {v.name.upper() for v in schema.views}
            assert {"V_ACTIVE_ORDERS", "V_WAREHOUSE_STOCK", "V_OVERDUE_ORDERS"} <= view_names

            proc_names = {p.name.upper() for p in schema.procedures}
            assert {
                "SP_GET_CONTRAGENT_TURNOVER",
                "SP_GET_LOW_STOCK_PRODUCTS",
                "SP_GET_CATEGORY_TREE",
                "SP_RECALC_ORDER_TOTAL",
                "SP_REGISTER_PAYMENT",
                "SP_CLOSE_PAID_ORDERS",
            } <= proc_names

            pkg_names = {p.name.upper() for p in schema.packages}
            assert "PKG_ORDERS" in pkg_names
        finally:
            schema.close()
