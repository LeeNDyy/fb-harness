"""Firebird 5.0 database layer: read-only TPB, PREPARE/EXPLAIN, MON$ I/O stats, health, apply."""

from __future__ import annotations

import re
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import date, datetime
from datetime import time as dt_time
from decimal import Decimal
from pathlib import Path
from typing import Any

from firebird.driver import (
    DatabaseError,
    Isolation,
    TraAccessMode,
    connect,
    tpb,
)
from firebird.driver.types import SQLDataType
from firebird.lib.monitor import Monitor

from fb_harness.config import AccessMode, HarnessSettings
from fb_harness.guardrails import (
    ConfirmationStore,
    append_audit_log,
    is_ddl_statement,
    is_dev_rollback_ddl,
    mask_rows,
    validate_readonly_select,
    validate_write_sql,
)
from fb_harness.linter import lint_sql_dicts

READONLY_TPB = tpb(
    isolation=Isolation.READ_COMMITTED_READ_CONSISTENCY,
    access_mode=TraAccessMode.READ,
)
READWRITE_TPB = tpb(
    isolation=Isolation.READ_COMMITTED_READ_CONSISTENCY,
    access_mode=TraAccessMode.WRITE,
)

_PLAN_NATURAL_RE = re.compile(r"\b([A-Z0-9_$]+)\s+NATURAL\b")
_EXPLAIN_FULLSCAN_RE = re.compile(r'Table\s+"([^"]+)"\s+Full\s+Scan', re.IGNORECASE)

_SQL_TYPE_NAMES: dict[int, str] = {
    int(SQLDataType.TEXT): "CHAR",
    int(SQLDataType.VARYING): "VARCHAR",
    int(SQLDataType.SHORT): "SMALLINT",
    int(SQLDataType.LONG): "INTEGER",
    int(SQLDataType.FLOAT): "FLOAT",
    int(SQLDataType.DOUBLE): "DOUBLE PRECISION",
    int(SQLDataType.TIMESTAMP): "TIMESTAMP",
    int(SQLDataType.BLOB): "BLOB",
    int(SQLDataType.TIME): "TIME",
    int(SQLDataType.DATE): "DATE",
    int(SQLDataType.INT64): "BIGINT",
    int(SQLDataType.INT128): "INT128",
    int(SQLDataType.TIMESTAMP_TZ): "TIMESTAMP WITH TIME ZONE",
    int(SQLDataType.TIMESTAMP_TZ_EX): "TIMESTAMP WITH TIME ZONE",
    int(SQLDataType.TIME_TZ): "TIME WITH TIME ZONE",
    int(SQLDataType.TIME_TZ_EX): "TIME WITH TIME ZONE",
    int(SQLDataType.DEC16): "DECFLOAT(16)",
    int(SQLDataType.DEC34): "DECFLOAT(34)",
    int(SQLDataType.BOOLEAN): "BOOLEAN",
}


def _safe_rollback(tm: Any) -> None:
    """Roll back a TransactionManager only if a transaction is actually active."""
    if tm.is_active():
        tm.rollback()


def _call_bool(obj: Any, attr: str, default: bool = False) -> bool:
    """Read a boolean attribute or zero-arg method from firebird-lib objects."""
    val = getattr(obj, attr, default)
    return bool(val()) if callable(val) else bool(val)


@contextmanager
def open_connection(settings: HarnessSettings) -> Iterator[Any]:
    """Open a Firebird connection with configured `FB_CLIENT_LIBRARY`."""
    settings.configure_client_library()
    con = connect(
        settings.dsn,
        user=settings.firebird_user,
        password=settings.firebird_password,
        charset=settings.firebird_charset,
    )
    try:
        yield con
    finally:
        con.close()


def _apply_statement_timeout(cur: Any, timeout_sec: int) -> None:
    """Set Firebird 4+/5+ per-session statement timeout."""
    if timeout_sec <= 0:
        return
    with suppress(DatabaseError):
        # Older Firebird (< 4.0) does not support SET STATEMENT TIMEOUT
        cur.execute(f"SET STATEMENT TIMEOUT {int(timeout_sec)} SECOND")


def _infer_error_hint(message: str, gdscode: int | None = None) -> str | None:
    upper = message.upper()
    if "TOKEN UNKNOWN" in upper and "LIMIT" in upper:
        return "Firebird uses `SELECT FIRST N [SKIP M]` or `OFFSET M ROWS FETCH NEXT N ROWS ONLY`."
    if "TOKEN UNKNOWN" in upper and "ILIKE" in upper:
        return "Firebird uses `CONTAINING` or `STARTING WITH` instead of `ILIKE`."
    if "FUNCTION UNKNOWN" in upper:
        return (
            "Check Firebird built-in functions: `COALESCE` (not `IFNULL`), "
            "`LIST` (not `STRING_AGG`), `CURRENT_TIMESTAMP` (not `NOW()`)."
        )
    if "TABLE UNKNOWN" in upper or "COLUMN UNKNOWN" in upper:
        return "Inspect real schema via `fb_search_objects` and `fb_get_table_schema`."
    if "READ ONLY TRANSACTION" in upper:
        return "Connection is in read-only mode (`restricted`). Writes require `write` mode."
    if (
        gdscode == 335544794
        or "OPERATION WAS CANCELLED" in upper
        or "STATEMENT TIMEOUT" in upper
        or "TIMEOUT EXPIRED" in upper
    ):
        return "Query exceeded statement timeout; add selective WHERE filters or check indexes."
    return None


def format_db_error(
    exc: DatabaseError,
    lint_warnings: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Convert a `firebird.driver.DatabaseError` into a compact structured dict."""
    message = str(exc).strip()
    gds_codes = getattr(exc, "gds_codes", None) or ()
    gdscode = int(gds_codes[0]) if gds_codes else None
    sqlcode = getattr(exc, "sqlcode", None)
    hint = _infer_error_hint(message, gdscode=gdscode)
    if hint is None and lint_warnings:
        first_err = next((w for w in lint_warnings if w.get("severity") == "error"), None)
        if first_err is not None:
            hint = first_err.get("suggestion")
    return {
        "message": message,
        "sqlcode": int(sqlcode) if sqlcode is not None else None,
        "gdscode": gdscode,
        "hint": hint,
    }


def parse_plan_warnings(plan: str | None, explained_plan: str | None) -> list[dict[str, str]]:
    """Extract `NATURAL` / full-scan warnings from Firebird classic and explained plans."""
    tables: list[str] = []
    seen: set[str] = set()

    if plan:
        for match in _PLAN_NATURAL_RE.finditer(plan.upper()):
            tbl = match.group(1)
            if tbl not in seen:
                seen.add(tbl)
                tables.append(tbl)

    if explained_plan:
        for match in _EXPLAIN_FULLSCAN_RE.finditer(explained_plan):
            tbl = match.group(1).upper()
            if tbl not in seen:
                seen.add(tbl)
                tables.append(tbl)

    return [
        {
            "type": "natural_scan",
            "table": tbl,
            "message": f"Table `{tbl}` uses NATURAL (full table) scan.",
        }
        for tbl in tables
    ]


def _format_item_datatype(item: Any) -> str:
    """Format a prepared `ItemMetadata` descriptor into a readable SQL type string."""
    dtype = int(item.datatype)
    base = _SQL_TYPE_NAMES.get(dtype, getattr(item.datatype, "name", str(dtype)))
    scale = int(getattr(item, "scale", 0) or 0)
    subtype = int(getattr(item, "subtype", 0) or 0)
    length = int(getattr(item, "length", 0) or 0)

    if scale < 0 and dtype in (
        int(SQLDataType.SHORT),
        int(SQLDataType.LONG),
        int(SQLDataType.INT64),
    ):
        kind = "DECIMAL" if subtype == 2 else "NUMERIC"
        if dtype == int(SQLDataType.SHORT):
            prec = 4
        elif dtype == int(SQLDataType.LONG):
            prec = 9
        else:
            prec = 18
        return f"{kind}({prec}, {abs(scale)})"

    if dtype in (int(SQLDataType.TEXT), int(SQLDataType.VARYING)) and length > 0:
        # UTF8 stores up to 4 bytes per char in Firebird wire descriptor
        charset = int(getattr(item, "charset", 0) or 0)
        char_len = length // 4 if charset == 4 and length % 4 == 0 else length
        return f"{base}({char_len})"

    return base


def _describe_prepared_columns(stmt: Any) -> list[dict[str, Any]]:
    out_desc = getattr(stmt, "_out_desc", None) or []
    cols: list[dict[str, Any]] = []
    for item in out_desc:
        cols.append(
            {
                "name": item.alias or item.field,
                "field": item.field or None,
                "relation": item.relation or None,
                "type": _format_item_datatype(item),
                "nullable": bool(item.nullable),
            }
        )
    return cols


def serialize_cell(value: Any, *, max_len: int = 500) -> Any:
    """Convert a Firebird value (including streaming BlobReader) into JSON-safe scalar."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Decimal):
        return float(value) if value.is_finite() else str(value)
    if isinstance(value, (datetime, date, dt_time)):
        return value.isoformat()
    if hasattr(value, "read") and callable(value.read):
        try:
            chunk = value.read(max_len * 4 + 16)
        finally:
            close_fn = getattr(value, "close", None)
            if callable(close_fn):
                close_fn()
        if isinstance(chunk, (bytes, bytearray)):
            # Trim incomplete trailing UTF-8 sequence if chunk boundary split a multi-byte char
            trimmed = bytes(chunk)
            for trim_len in range(4):
                try:
                    text = trimmed[: len(trimmed) - trim_len or len(trimmed)].decode("utf-8")
                    return text if len(text) <= max_len else text[: max_len - 3] + "..."
                except UnicodeDecodeError:
                    continue
            return f"<BINARY {len(trimmed)} bytes>"
        value = chunk
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        try:
            text = value.decode("utf-8")
        except UnicodeDecodeError:
            return f"<BINARY {len(value)} bytes>"
        return text if len(text) <= max_len else text[: max_len - 3] + "..."
    text = str(value)
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


def _list_active_ddl_triggers(con: Any) -> list[str] | None:
    """Return active user DDL triggers, or None (fail-closed) if catalog query fails."""
    tm = con.transaction_manager(READONLY_TPB)
    try:
        with tm.cursor() as cur:
            cur.execute(
                "SELECT TRIM(RDB$TRIGGER_NAME) FROM RDB$TRIGGERS "
                "WHERE COALESCE(RDB$SYSTEM_FLAG, 0) = 0 "
                "  AND COALESCE(RDB$TRIGGER_INACTIVE, 0) = 0 "
                "  AND BIN_AND(RDB$TRIGGER_TYPE, 16384) = 16384"
            )
            return [row[0] for row in cur.fetchall()]
    except DatabaseError:
        return None
    finally:
        _safe_rollback(tm)
        tm.close()


def _read_connection_mutation_count(con: Any) -> int | None:
    """Read cumulative inserts + updates + deletes for CURRENT_CONNECTION from MON$RECORD_STATS."""
    tm = con.transaction_manager(READONLY_TPB)
    try:
        with tm.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COALESCE(rs.MON$RECORD_INSERTS, 0)
                    + COALESCE(rs.MON$RECORD_UPDATES, 0)
                    + COALESCE(rs.MON$RECORD_DELETES, 0)
                FROM MON$ATTACHMENTS a
                LEFT JOIN MON$RECORD_STATS rs
                  ON rs.MON$STAT_ID = a.MON$STAT_ID AND rs.MON$STAT_GROUP = 1
                WHERE a.MON$ATTACHMENT_ID = CURRENT_CONNECTION
                """
            )
            row = cur.fetchone()
            return int(row[0]) if row else None
    except DatabaseError:
        return None
    finally:
        _safe_rollback(tm)
        tm.close()


def _read_connection_io_stats(con: Any) -> dict[str, int] | None:
    """Read attachment-level `MON$IO_STATS` + `MON$RECORD_STATS` for `CURRENT_CONNECTION`."""
    tm = con.transaction_manager(READONLY_TPB)
    try:
        with tm.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COALESCE(io.MON$PAGE_READS, 0),
                    COALESCE(io.MON$PAGE_FETCHES, 0),
                    COALESCE(io.MON$PAGE_MARKS, 0),
                    COALESCE(rs.MON$RECORD_SEQ_READS, 0),
                    COALESCE(rs.MON$RECORD_IDX_READS, 0)
                FROM MON$ATTACHMENTS a
                LEFT JOIN MON$IO_STATS io
                  ON io.MON$STAT_ID = a.MON$STAT_ID AND io.MON$STAT_GROUP = 1
                LEFT JOIN MON$RECORD_STATS rs
                  ON rs.MON$STAT_ID = a.MON$STAT_ID AND rs.MON$STAT_GROUP = 1
                WHERE a.MON$ATTACHMENT_ID = CURRENT_CONNECTION
                """
            )
            row = cur.fetchone()
            if not row:
                return None
            return {
                "page_reads": int(row[0]),
                "page_fetches": int(row[1]),
                "page_marks": int(row[2]),
                "seq_reads": int(row[3]),
                "idx_reads": int(row[4]),
            }
    except DatabaseError:
        return None
    finally:
        _safe_rollback(tm)
        tm.close()


def validate_and_explain(sql: str, settings: HarnessSettings) -> dict[str, Any]:
    """Validate SQL/PSQL via linter + Firebird PREPARE (or rollback-DDL in `dev`/`write`)."""
    lint_warnings = lint_sql_dicts(sql)

    if not sql or not sql.strip():
        return {
            "ok": False,
            "error": {
                "message": "SQL query is empty",
                "sqlcode": None,
                "gdscode": None,
                "hint": None,
            },
            "lint_warnings": lint_warnings,
        }

    is_ddl = is_dev_rollback_ddl(sql)
    if is_ddl and settings.access_mode is AccessMode.RESTRICTED:
        return {
            "ok": False,
            "error": {
                "message": (
                    "DDL/PSQL rollback compilation check is disabled in `restricted` mode."
                ),
                "sqlcode": None,
                "gdscode": None,
                "hint": "Use `--access-mode dev` on a non-production database to test DDL/PSQL.",
            },
            "lint_warnings": lint_warnings,
        }

    with open_connection(settings) as con:
        if is_ddl:
            ddl_triggers = _list_active_ddl_triggers(con)
            if ddl_triggers is None or len(ddl_triggers) > 0:
                reason = (
                    "Could not verify absence of active DDL triggers (catalog query failed); "
                    "used PREPARE-only check (fail-closed) to prevent autonomous side effects."
                    if ddl_triggers is None
                    else (
                        f"Active DDL triggers detected ({', '.join(ddl_triggers)}); "
                        "used PREPARE-only check to prevent autonomous side effects."
                    )
                )
                tm = con.transaction_manager(READONLY_TPB)
                stmt = None
                try:
                    with tm.cursor() as cur:
                        stmt = cur.prepare(sql)
                    return {
                        "ok": True,
                        "mode": "prepare_only_ddl",
                        "rolled_back": True,
                        "plan": None,
                        "explained_plan": None,
                        "columns": [],
                        "warnings": [
                            {
                                "type": "ddl_triggers_present",
                                "message": reason,
                            }
                        ],
                        "lint_warnings": lint_warnings,
                    }
                except DatabaseError as exc:
                    return {
                        "ok": False,
                        "error": format_db_error(exc, lint_warnings),
                        "lint_warnings": lint_warnings,
                    }
                finally:
                    if stmt is not None:
                        stmt.free()
                    _safe_rollback(tm)
                    tm.close()

            tm = con.transaction_manager(READWRITE_TPB)
            try:
                with tm.cursor() as cur:
                    _apply_statement_timeout(cur, settings.statement_timeout_sec)
                    cur.execute(sql)
                return {
                    "ok": True,
                    "mode": "dev_rollback_ddl",
                    "rolled_back": True,
                    "plan": None,
                    "explained_plan": None,
                    "columns": [],
                    "warnings": [],
                    "lint_warnings": lint_warnings,
                }
            except DatabaseError as exc:
                return {
                    "ok": False,
                    "error": format_db_error(exc, lint_warnings),
                    "lint_warnings": lint_warnings,
                }
            finally:
                try:
                    _safe_rollback(tm)
                finally:
                    tm.close()

        tm = con.transaction_manager(READONLY_TPB)
        stmt = None
        try:
            with tm.cursor() as cur:
                stmt = cur.prepare(sql)
                plan = stmt.plan
                explained_plan = stmt.detailed_plan
                columns = _describe_prepared_columns(stmt)
                warnings = parse_plan_warnings(plan, explained_plan)
            return {
                "ok": True,
                "plan": plan,
                "explained_plan": explained_plan,
                "columns": columns,
                "warnings": warnings,
                "lint_warnings": lint_warnings,
            }
        except DatabaseError as exc:
            return {
                "ok": False,
                "error": format_db_error(exc, lint_warnings),
                "lint_warnings": lint_warnings,
            }
        finally:
            if stmt is not None:
                stmt.free()
            _safe_rollback(tm)
            tm.close()


def sample_query(
    sql: str,
    settings: HarnessSettings,
    *,
    limit: int = 20,
    max_cell_len: int = 500,
    max_limit: int = 50,
) -> dict[str, Any]:
    """Safely execute a read-only SELECT with timeout, row cap, PII masking, and MON$ I/O delta."""
    guard = validate_readonly_select(sql)
    if not guard.allowed:
        return {"ok": False, "error": guard.reason}

    effective_limit = max(1, min(int(limit), max_limit))

    with open_connection(settings) as con:
        io_before = _read_connection_io_stats(con)
        tm = con.transaction_manager(READONLY_TPB)
        t0 = time.perf_counter()
        source_fields: list[str | None] = []
        try:
            with tm.cursor() as cur:
                _apply_statement_timeout(cur, settings.statement_timeout_sec)
                cur.execute(sql)
                columns = [desc[0] for desc in (cur.description or [])]
                out_desc = getattr(getattr(cur, "statement", None), "_out_desc", None) or []
                source_fields = [getattr(item, "field", None) for item in out_desc]
                fetched = cur.fetchmany(effective_limit + 1)
                truncated = len(fetched) > effective_limit
                raw_rows = fetched[:effective_limit]
                rows = [
                    [serialize_cell(val, max_len=max_cell_len) for val in row]
                    for row in raw_rows
                ]
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        except DatabaseError as exc:
            return {"ok": False, "error": format_db_error(exc)}
        finally:
            _safe_rollback(tm)
            tm.close()

        io_after = _read_connection_io_stats(con)

    masked_rows, masked_columns = mask_rows(
        columns,
        rows,
        settings.mask_column_patterns,
        source_fields=source_fields,
    )

    io_delta: dict[str, int] | None = None
    if io_before is not None and io_after is not None:
        io_delta = {
            key: max(0, io_after[key] - io_before[key])
            for key in ("page_reads", "page_fetches", "page_marks", "seq_reads", "idx_reads")
        }

    return {
        "ok": True,
        "columns": columns,
        "rows": masked_rows,
        "row_count": len(masked_rows),
        "truncated": truncated,
        "execution_ms": elapsed_ms,
        "masked_columns": masked_columns,
        "io_stats": io_delta,
    }


def _health_snapshot_from_monitor(con: Any) -> dict[str, Any]:
    """Build health snapshot using `firebird.lib.monitor.Monitor`."""
    mon = Monitor(con)
    try:
        db = mon.db
        oit = int(db.oit)
        oat = int(db.oat)
        ost = int(db.ost)
        next_tx = int(db.next_transaction)
        gap = max(0, oat - oit)

        this_att_id = mon.this_attachment.id if mon.this_attachment else None
        user_attachments = [a for a in mon.attachments if not _call_bool(a, "is_internal")]
        active_attachments = [a for a in user_attachments if _call_bool(a, "is_active")]

        active_txs = sorted(
            [
                tx
                for tx in mon.transactions
                if tx.attachment is not None and tx.attachment.id != this_att_id
            ],
            key=lambda tx: tx.timestamp or datetime.max,
        )[:5]

        active_stmts = sorted(
            [
                st
                for st in mon.statements
                if _call_bool(st, "is_active")
                and st.attachment is not None
                and st.attachment.id != this_att_id
                and st.sql
            ],
            key=lambda st: st.timestamp or datetime.max,
        )[:5]

        return {
            "transactions": {
                "oldest_transaction": oit,
                "oldest_active": oat,
                "oldest_snapshot": ost,
                "next_transaction": next_tx,
                "oat_oit_gap": gap,
                "active_count": len(mon.transactions),
            },
            "attachments": {
                "total": len(user_attachments),
                "active": len(active_attachments),
            },
            "top_active_transactions": [
                {
                    "id": int(tx.id),
                    "state": str(tx.state),
                    "is_readonly": _call_bool(tx, "is_readonly"),
                    "timestamp": tx.timestamp.isoformat() if tx.timestamp else None,
                }
                for tx in active_txs
            ],
            "top_active_statements": [
                {
                    "id": int(st.id),
                    "timestamp": st.timestamp.isoformat() if st.timestamp else None,
                    "sql_preview": serialize_cell(st.sql, max_len=200),
                }
                for st in active_stmts
            ],
        }
    finally:
        mon.close()


def _health_snapshot_fallback_sql(con: Any) -> dict[str, Any]:
    """Fallback explicit-column MON$ snapshot for older client libraries."""
    tm = con.transaction_manager(READONLY_TPB)
    try:
        with tm.cursor() as cur:
            cur.execute(
                "SELECT MON$OLDEST_TRANSACTION, MON$OLDEST_ACTIVE, "
                "MON$OLDEST_SNAPSHOT, MON$NEXT_TRANSACTION FROM MON$DATABASE"
            )
            oit, oat, ost, next_tx = (int(v) for v in cur.fetchone())

            cur.execute(
                "SELECT COUNT(*), SUM(CASE WHEN MON$STATE = 1 THEN 1 ELSE 0 END) "
                "FROM MON$ATTACHMENTS WHERE COALESCE(MON$SYSTEM_FLAG, 0) = 0"
            )
            total_att, active_att = cur.fetchone()

            cur.execute("SELECT COUNT(*) FROM MON$TRANSACTIONS")
            tx_count = int(cur.fetchone()[0])

            cur.execute(
                "SELECT FIRST 5 MON$TRANSACTION_ID, MON$STATE, MON$READ_ONLY "
                "FROM MON$TRANSACTIONS "
                "WHERE MON$ATTACHMENT_ID <> CURRENT_CONNECTION "
                "ORDER BY MON$TRANSACTION_ID ASC"
            )
            top_txs = [
                {
                    "id": int(r[0]),
                    "state": int(r[1]),
                    "is_readonly": bool(r[2]),
                    "timestamp": None,
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                "SELECT FIRST 5 MON$STATEMENT_ID, MON$SQL_TEXT "
                "FROM MON$STATEMENTS "
                "WHERE MON$STATE = 1 AND MON$ATTACHMENT_ID <> CURRENT_CONNECTION "
                "  AND MON$SQL_TEXT IS NOT NULL "
                "ORDER BY MON$STATEMENT_ID ASC"
            )
            top_stmts = [
                {
                    "id": int(r[0]),
                    "timestamp": None,
                    "sql_preview": serialize_cell(r[1], max_len=200),
                }
                for r in cur.fetchall()
            ]

        return {
            "transactions": {
                "oldest_transaction": oit,
                "oldest_active": oat,
                "oldest_snapshot": ost,
                "next_transaction": next_tx,
                "oat_oit_gap": max(0, oat - oit),
                "active_count": tx_count,
            },
            "attachments": {
                "total": int(total_att or 0),
                "active": int(active_att or 0),
            },
            "top_active_transactions": top_txs,
            "top_active_statements": top_stmts,
        }
    finally:
        _safe_rollback(tm)
        tm.close()


def get_health_snapshot(settings: HarnessSettings) -> dict[str, Any]:
    """Return compact diagnostic health snapshot (`MON$` metrics & GC gap warnings)."""
    with open_connection(settings) as con:
        try:
            data = _health_snapshot_from_monitor(con)
        except DatabaseError:
            data = _health_snapshot_fallback_sql(con)

    warnings: list[str] = []
    gap = data["transactions"]["oat_oit_gap"]
    if gap >= 20_000:
        warnings.append(
            f"Large OAT-OIT transaction gap ({gap:,}); garbage collection/sweep may be stalled."
        )
    if data["transactions"]["next_transaction"] - data["transactions"]["oldest_active"] >= 20_000:
        warnings.append("Long-running active transaction is holding back oldest_active (OAT).")

    return {"ok": True, **data, "warnings": warnings}


def apply_sql(
    sql: str,
    settings: HarnessSettings,
    *,
    dry_run: bool = True,
    confirm_token: str | None = None,
    allow_unfiltered_dml: bool = False,
    pending_path: Path | str = Path(".fb-harness-pending.json"),
    audit_path: Path | str = Path("audit.jsonl"),
) -> dict[str, Any]:
    """Two-phase write tool (`dry_run` -> `confirm_token`) with row-cap rollback & audit.jsonl."""
    if not settings.write_enabled:
        return {"ok": False, "error": "Write mode is disabled"}

    guard = validate_write_sql(sql, allow_unfiltered_dml=allow_unfiltered_dml)
    if not guard.allowed:
        append_audit_log(
            audit_path,
            mode=settings.access_mode.value,
            sql=sql,
            dry_run=dry_run,
            affected_rows=None,
            status="blocked",
            error=guard.reason,
        )
        return {"ok": False, "error": guard.reason}

    lint_warnings = lint_sql_dicts(sql)
    store = ConfirmationStore(pending_path)

    if dry_run:
        check = validate_and_explain(sql, settings)
        if not check.get("ok"):
            err = check.get("error")
            err_msg = err.get("message") if isinstance(err, dict) else str(err)
            append_audit_log(
                audit_path,
                mode=settings.access_mode.value,
                sql=sql,
                dry_run=True,
                affected_rows=None,
                status="dry_run_error",
                error=err_msg,
            )
            return {
                "ok": False,
                "dry_run": True,
                "error": err,
                "lint_warnings": lint_warnings,
            }

        token = store.issue(sql, dsn=settings.dsn)
        append_audit_log(
            audit_path,
            mode=settings.access_mode.value,
            sql=sql,
            dry_run=True,
            affected_rows=0,
            status="dry_run_ok",
        )
        return {
            "ok": True,
            "dry_run": True,
            "warnings": check.get("warnings", []),
            "lint_warnings": lint_warnings,
            "confirm_token": token,
        }

    token_check = store.consume(sql, confirm_token, dsn=settings.dsn)
    if not token_check.allowed:
        append_audit_log(
            audit_path,
            mode=settings.access_mode.value,
            sql=sql,
            dry_run=False,
            affected_rows=None,
            status="token_rejected",
            error=token_check.reason,
        )
        return {"ok": False, "error": token_check.reason}

    stmt_is_ddl = is_ddl_statement(sql)
    with open_connection(settings) as con:
        mut_before = None if stmt_is_ddl else _read_connection_mutation_count(con)
        tm = con.transaction_manager(READWRITE_TPB)
        t0 = time.perf_counter()
        try:
            with tm.cursor() as cur:
                _apply_statement_timeout(cur, settings.statement_timeout_sec)
                cur.execute(sql)
                raw_rowcount = cur.rowcount

            affected: int | None
            if stmt_is_ddl:
                affected = 0
            else:
                mut_after = _read_connection_mutation_count(con)
                mon_delta = (
                    max(0, mut_after - mut_before)
                    if (mut_before is not None and mut_after is not None)
                    else None
                )
                rc = int(raw_rowcount) if (raw_rowcount is not None and raw_rowcount >= 0) else None
                if rc is not None and mon_delta is not None:
                    affected = max(rc, mon_delta)
                elif mon_delta is not None:
                    affected = mon_delta
                else:
                    affected = rc

            if not stmt_is_ddl and affected is None:
                _safe_rollback(tm)
                err_msg = (
                    "Could not verify affected row count for non-DDL statement "
                    "(driver rowcount=-1 and MON$RECORD_STATS unavailable); rolled back."
                )
                with suppress(OSError):
                    append_audit_log(
                        audit_path,
                        mode=settings.access_mode.value,
                        sql=sql,
                        dry_run=False,
                        affected_rows=None,
                        status="rolled_back_unknown_rows",
                        error=err_msg,
                    )
                return {
                    "ok": False,
                    "committed": False,
                    "affected_rows": None,
                    "error": err_msg,
                }

            if affected is not None and affected > settings.max_affected_rows:
                _safe_rollback(tm)
                err_msg = (
                    f"Affected rows ({affected}) exceeded FB_MAX_AFFECTED_ROWS "
                    f"({settings.max_affected_rows}); transaction rolled back."
                )
                with suppress(OSError):
                    append_audit_log(
                        audit_path,
                        mode=settings.access_mode.value,
                        sql=sql,
                        dry_run=False,
                        affected_rows=affected,
                        status="rolled_back_max_rows",
                        error=err_msg,
                    )
                return {
                    "ok": False,
                    "committed": False,
                    "affected_rows": affected,
                    "error": err_msg,
                }

            tm.commit()
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            audit_warning: str | None = None
            try:
                append_audit_log(
                    audit_path,
                    mode=settings.access_mode.value,
                    sql=sql,
                    dry_run=False,
                    affected_rows=affected,
                    status="committed",
                )
            except OSError as exc:
                audit_warning = f"Committed, but failed to write audit log: {exc}"

            result: dict[str, Any] = {
                "ok": True,
                "committed": True,
                "affected_rows": affected,
                "execution_ms": elapsed_ms,
            }
            if audit_warning:
                result["audit_warning"] = audit_warning
            return result
        except DatabaseError as exc:
            _safe_rollback(tm)
            err_dict = format_db_error(exc)
            with suppress(OSError):
                append_audit_log(
                    audit_path,
                    mode=settings.access_mode.value,
                    sql=sql,
                    dry_run=False,
                    affected_rows=None,
                    status="error",
                    error=err_dict["message"],
                )
            return {"ok": False, "committed": False, "error": err_dict}
        finally:
            tm.close()
