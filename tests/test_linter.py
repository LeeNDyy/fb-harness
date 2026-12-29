"""Unit tests for the static Firebird 5.0 / PSQL linter (`fb_harness.linter`)."""

from __future__ import annotations

from fb_harness.linter import lint_sql


def _codes(sql: str) -> set[str]:
    return {issue.code for issue in lint_sql(sql)}


def test_clean_firebird_query_has_zero_issues() -> None:
    sql = """
    SELECT FIRST 10 SKIP 5
        c.ID,
        COALESCE(c.SHORT_NAME, c.NAME) AS LABEL,
        LIST(o.ORDER_NO, ', ') AS ORDERS
    FROM REF_CONTRAGENTS c
    JOIN DOC_ORDERS o ON o.CONTRAGENT_ID = c.ID
    WHERE o.ORDER_DATE >= '2025-01-01'
      AND o.ORDER_DATE < '2026-01-01'
      AND c.NAME CONTAINING 'Sever'
    GROUP BY c.ID, c.SHORT_NAME, c.NAME
    """
    assert lint_sql(sql) == []


def test_standard_offset_fetch_pagination_is_valid() -> None:
    sql = """
    SELECT ID, ORDER_NO
    FROM DOC_ORDERS
    ORDER BY ORDER_DATE DESC
    OFFSET 10 ROWS FETCH NEXT 20 ROWS ONLY
    """
    assert "FB001" not in _codes(sql)


def test_catches_limit_and_bare_offset() -> None:
    assert "FB001" in _codes("SELECT * FROM DOC_ORDERS LIMIT 10")
    assert "FB001" in _codes("SELECT * FROM DOC_ORDERS OFFSET 10")


def test_catches_ilike_ifnull_auto_increment_string_agg_now() -> None:
    assert "FB002" in _codes("SELECT * FROM REF_CONTRAGENTS WHERE NAME ILIKE '%sever%'")
    assert "FB003" in _codes("SELECT IFNULL(NOTE, '') FROM DOC_ORDERS")
    assert "FB003" in _codes("SELECT NVL(NOTE, '') FROM DOC_ORDERS")
    assert "FB003" in _codes("SELECT ISNULL(NOTE, '') FROM DOC_ORDERS")
    assert "FB004" in _codes("CREATE TABLE T (ID INT AUTO_INCREMENT PRIMARY KEY)")
    assert "FB004" in _codes("CREATE TABLE T (ID SERIAL PRIMARY KEY)")
    assert "FB005" in _codes("SELECT STRING_AGG(ORDER_NO, ',') FROM DOC_ORDERS")
    assert "FB005" in _codes("SELECT GROUP_CONCAT(ORDER_NO) FROM DOC_ORDERS")
    assert "FB006" in _codes("SELECT NOW() FROM RDB$DATABASE")
    assert "FB006" in _codes("SELECT GETDATE() FROM RDB$DATABASE")


def test_catches_create_or_alter_package_body() -> None:
    sql = "CREATE OR ALTER PACKAGE BODY PKG_ORDERS AS BEGIN END"
    assert "FB010" in _codes(sql)
    assert "FB010" not in _codes("RECREATE PACKAGE BODY PKG_ORDERS AS BEGIN END")


def test_procedure_returns_without_suspend_and_select_star() -> None:
    sql = """
    CREATE OR ALTER PROCEDURE SP_BAD
    RETURNS (ID BIGINT)
    AS
    BEGIN
        FOR SELECT * FROM DOC_ORDERS INTO :ID DO
        BEGIN
        END
    END
    """
    codes = _codes(sql)
    assert "FB007" in codes
    assert "FB009" in codes


def test_procedure_with_suspend_has_no_fb007() -> None:
    sql = """
    CREATE OR ALTER PROCEDURE SP_GOOD
    RETURNS (ID BIGINT)
    AS
    BEGIN
        FOR SELECT ID FROM DOC_ORDERS INTO :ID DO
            SUSPEND;
    END
    """
    assert "FB007" not in _codes(sql)
    assert "FB009" not in _codes(sql)


def test_warns_on_function_over_column_in_where() -> None:
    assert "FB008" in _codes(
        "SELECT ID FROM DOC_ORDERS WHERE EXTRACT(YEAR FROM ORDER_DATE) = 2025"
    )
    assert "FB008" in _codes(
        "SELECT ID FROM REF_CONTRAGENTS WHERE UPPER(NAME) = 'OOO SEVER'"
    )


def test_ignores_keywords_inside_comments_and_string_literals() -> None:
    sql = """
    -- LIMIT 10 ILIKE IFNULL(a, b) NOW() STRING_AGG(x) SERIAL
    /* AUTO_INCREMENT GROUP_CONCAT GETDATE() */
    SELECT ID, 'LIMIT 10 ILIKE IFNULL(x, 0) NOW()' AS NOTE_TEXT
    FROM DOC_ORDERS
    WHERE ORDER_DATE >= '2025-01-01'
    """
    assert lint_sql(sql) == []
