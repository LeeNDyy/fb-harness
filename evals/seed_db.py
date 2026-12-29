"""Deterministic mini-ERP database creator and seeder for Firebird 5.0.

Generates a realistic 17-table Firebird 5.0 database (~140,000+ rows by default)
with deterministic `random.seed(42)`, then runs `SET STATISTICS INDEX` on every
non-system index so `RDB$STATISTICS` reflects real data distribution.
"""

from __future__ import annotations

import hashlib
import random
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from firebird.driver import DatabaseError, connect, create_database

from fb_harness.config import HarnessSettings

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

TABLE_NAMES: tuple[str, ...] = (
    "REF_BRANCHES",
    "REF_WAREHOUSES",
    "REF_MANAGERS",
    "REF_CONTRAGENTS",
    "REF_PRODUCT_GROUPS",
    "REF_PRODUCTS",
    "REF_STATUSES",
    "REF_PAYMENT_METHODS",
    "REG_PRICES",
    "DOC_ORDERS",
    "DOC_ORDER_ITEMS",
    "DOC_PAYMENTS",
    "DOC_SHIPMENTS",
    "REG_STOCK_MOVES",
    "REG_STOCK_BALANCES",
    "DOC_RETURNS",
    "SYS_AUDIT_LOG",
)


def split_firebird_script(sql_text: str) -> list[str]:
    """Split a Firebird `isql` DDL script into executable statements.

    Properly handles:
      - `SET TERM <new_delim> <old_delim>` directives
      - single-quoted string literals (`'...'` with `''` escapes)
      - `--` single-line comments and `/* ... */` block comments
    """
    statements: list[str] = []
    delimiter = ";"
    buf: list[str] = []
    i = 0
    n = len(sql_text)
    in_single_quote = False
    in_line_comment = False
    in_block_comment = False

    def flush_buffer() -> None:
        stmt = "".join(buf).strip()
        buf.clear()
        if not stmt:
            return
        # Handle `SET TERM <new>` directive
        upper = stmt.upper()
        if upper.startswith("SET TERM "):
            nonlocal delimiter
            parts = stmt.split()
            if len(parts) >= 3:
                delimiter = parts[2]
            return
        statements.append(stmt)

    while i < n:
        ch = sql_text[i]
        nxt = sql_text[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                buf.append(ch)
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
            else:
                i += 1
            continue

        if in_single_quote:
            buf.append(ch)
            if ch == "'":
                if nxt == "'":
                    buf.append(nxt)
                    i += 2
                    continue
                in_single_quote = False
            i += 1
            continue

        # Start of comments or string literal
        if ch == "-" and nxt == "-":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "'":
            in_single_quote = True
            buf.append(ch)
            i += 1
            continue

        # Check current delimiter
        if sql_text.startswith(delimiter, i):
            flush_buffer()
            i += len(delimiter)
            continue

        buf.append(ch)
        i += 1

    flush_buffer()
    return statements


def _check_seed_state(con: Any) -> str:
    """Return 'empty', 'seeded', or 'incomplete' for the target Firebird database."""
    with con.cursor() as cur:
        cur.execute(
            "SELECT TRIM(RDB$RELATION_NAME) FROM RDB$RELATIONS "
            "WHERE COALESCE(RDB$SYSTEM_FLAG, 0) = 0 AND RDB$VIEW_BLR IS NULL"
        )
        existing = {row[0].upper() for row in cur.fetchall()}

    if not existing:
        return "empty"
    if not set(TABLE_NAMES).issubset(existing):
        return "incomplete"

    with con.cursor() as cur:
        for required_tbl in (
            "DOC_ORDERS",
            "DOC_ORDER_ITEMS",
            "REG_STOCK_BALANCES",
            "DOC_RETURNS",
            "SYS_AUDIT_LOG",
        ):
            cur.execute(f"SELECT FIRST 1 1 FROM {required_tbl}")
            if cur.fetchone() is None:
                return "incomplete"
        # Verify final seed step (SET STATISTICS INDEX) ran on IDX_ORDERS_CONTR_DATE
        cur.execute(
            "SELECT RDB$STATISTICS FROM RDB$INDICES "
            "WHERE TRIM(RDB$INDEX_NAME) = 'IDX_ORDERS_CONTR_DATE'"
        )
        stat_row = cur.fetchone()
        if not stat_row or stat_row[0] is None or float(stat_row[0]) <= 0:
            return "incomplete"
    return "seeded"


def _collect_row_counts(con: Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    with con.cursor() as cur:
        for tbl in TABLE_NAMES:
            cur.execute(f"SELECT COUNT(*) FROM {tbl}")
            counts[tbl] = int(cur.fetchone()[0])
    return counts


def _open_or_create_db(settings: HarnessSettings, reset: bool) -> Any:
    """Connect to existing database (optionally recreating it) or create it if missing."""
    try:
        con = connect(
            settings.dsn,
            user=settings.firebird_user,
            password=settings.firebird_password,
            charset=settings.firebird_charset,
        )
    except DatabaseError:
        return create_database(
            settings.dsn,
            user=settings.firebird_user,
            password=settings.firebird_password,
            page_size=16384,
            charset=settings.firebird_charset,
        )

    if reset:
        con.drop_database()
        return create_database(
            settings.dsn,
            user=settings.firebird_user,
            password=settings.firebird_password,
            page_size=16384,
            charset=settings.firebird_charset,
        )
    return con


def _apply_schema(con: Any, schema_path: Path) -> int:
    sql_text = schema_path.read_text(encoding="utf-8")
    statements = split_firebird_script(sql_text)
    with con.cursor() as cur:
        for idx, stmt in enumerate(statements, start=1):
            try:
                cur.execute(stmt)
            except Exception as exc:
                preview = " ".join(stmt.split())[:160]
                raise RuntimeError(
                    f"Schema DDL failed at statement #{idx}: {preview!r} -> {exc}"
                ) from exc
    con.commit()
    return len(statements)


def _executemany_chunked(
    con: Any,
    sql: str,
    rows: list[tuple[Any, ...]],
    chunk_size: int = 5000,
    context_flags: dict[str, str] | None = None,
) -> None:
    """Insert rows in committed chunks, optionally setting USER_TRANSACTION context flags."""
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start : start + chunk_size]
        with con.cursor() as cur:
            if context_flags:
                for key, val in context_flags.items():
                    cur.execute(
                        "SELECT RDB$SET_CONTEXT("
                        "'USER_TRANSACTION', CAST(? AS VARCHAR(80)), CAST(? AS VARCHAR(255))"
                        ") FROM RDB$DATABASE",
                        (key, val),
                    )
                    cur.fetchone()
            cur.executemany(sql, chunk)
        con.commit()


def _refresh_all_index_statistics(con: Any) -> int:
    with con.cursor() as cur:
        cur.execute(
            "SELECT TRIM(RDB$INDEX_NAME) FROM RDB$INDICES "
            "WHERE COALESCE(RDB$SYSTEM_FLAG, 0) = 0 "
            "  AND COALESCE(RDB$INDEX_INACTIVE, 0) = 0 "
            "ORDER BY RDB$INDEX_NAME"
        )
        index_names = [row[0] for row in cur.fetchall()]
        for idx_name in index_names:
            cur.execute(f"SET STATISTICS INDEX {idx_name}")
    con.commit()
    return len(index_names)


def seed_database(
    settings: HarnessSettings | None = None,
    *,
    reset: bool = False,
    num_orders: int = 20_000,
    rng_seed: int = 42,
    schema_path: Path | None = None,
) -> dict[str, Any]:
    """Bootstrap schema.sql and populate deterministic mini-ERP test data."""
    t0 = time.perf_counter()
    cfg = settings or HarnessSettings()
    cfg.configure_client_library()
    ddl_path = schema_path or DEFAULT_SCHEMA_PATH

    con = _open_or_create_db(cfg, reset=reset)
    try:
        state = _check_seed_state(con)
        if state == "seeded":
            row_counts = _collect_row_counts(con)
            return {
                "ok": True,
                "skipped": True,
                "dsn": cfg.dsn,
                "ddl_statements": 0,
                "indexes_updated": 0,
                "row_counts": row_counts,
                "total_rows": sum(row_counts.values()),
                "elapsed_sec": round(time.perf_counter() - t0, 2),
            }
        if state == "incomplete":
            raise RuntimeError(
                f"Database `{cfg.dsn}` is partially initialized (schema exists without full data). "
                "Re-run with `--reset` to rebuild cleanly."
            )

        ddl_count = _apply_schema(con, ddl_path)
        rng = random.Random(rng_seed)

        # 1. REF_BRANCHES (6 branches)
        branches = [
            (1, "MSK1", "Moscow Central", "Central", 1),
            (2, "SPB1", "Saint Petersburg North", "Northwest", 1),
            (3, "EKB1", "Yekaterinburg Ural", "Ural", 1),
            (4, "NSK1", "Novosibirsk Siberia", "Siberia", 1),
            (5, "KZN1", "Kazan Volga", "Volga", 1),
            (6, "KRD1", "Krasnodar South", "South", 1),
        ]
        _executemany_chunked(
            con,
            "INSERT INTO REF_BRANCHES (ID, BRANCH_CODE, BRANCH_NAME, REGION_NAME, IS_ACTIVE) "
            "VALUES (?, ?, ?, ?, ?)",
            branches,
        )

        # 2. REF_WAREHOUSES (10 warehouses)
        warehouses = [
            (1, 1, "WH-M01", "Moscow Hub A", "MAIN", 1),
            (2, 1, "WH-M02", "Moscow Hub B", "REGIONAL", 1),
            (3, 2, "WH-S01", "SPB Port Hub", "MAIN", 1),
            (4, 2, "WH-S02", "SPB Transit", "TRANSIT", 1),
            (5, 3, "WH-E01", "Ural Central", "MAIN", 1),
            (6, 4, "WH-N01", "Siberia Hub", "MAIN", 1),
            (7, 5, "WH-K01", "Volga Depot", "REGIONAL", 1),
            (8, 6, "WH-R01", "South Hub", "REGIONAL", 1),
            (9, 1, "WH-M03", "Moscow Express", "TRANSIT", 1),
            (10, 3, "WH-E02", "Ural Reserve", "REGIONAL", 0),
        ]
        _executemany_chunked(
            con,
            "INSERT INTO REF_WAREHOUSES "
            "(ID, BRANCH_ID, WAREHOUSE_CODE, WAREHOUSE_NAME, WAREHOUSE_TYPE, IS_ACTIVE) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            warehouses,
        )
        branch_warehouses: dict[int, list[int]] = {}
        for wh_id, br_id, *_ in warehouses:
            branch_warehouses.setdefault(br_id, []).append(wh_id)

        # 3. REF_MANAGERS (30 managers)
        first_names = [
            "Alexey", "Dmitry", "Sergey", "Elena", "Olga", "Natalia",
            "Ivan", "Maxim", "Anna", "Tatiana", "Andrey", "Marina",
        ]
        last_names = [
            "Ivanov", "Petrov", "Sidorov", "Smirnova", "Kuznetsov", "Popova",
            "Sokolov", "Lebedeva", "Kozlov", "Novikova", "Morozov", "Volkova",
        ]
        managers: list[tuple[Any, ...]] = []
        manager_branch: dict[int, int] = {}
        for m_id in range(1, 31):
            br_id = ((m_id - 1) % len(branches)) + 1
            manager_branch[m_id] = br_id
            full_name = f"{rng.choice(first_names)} {rng.choice(last_names)}"
            emp_code = f"EMP-{m_id:03d}"
            email = f"manager{m_id:03d}@mini-erp.local"
            commission = Decimal(str(rng.choice(["1.50", "2.00", "2.50", "3.00", "3.50"])))
            token_hash = hashlib.sha256(f"token-{m_id}".encode()).hexdigest()
            is_active = 0 if m_id in (29, 30) else 1
            managers.append(
                (m_id, br_id, emp_code, full_name, email, commission, token_hash, is_active)
            )
        _executemany_chunked(
            con,
            "INSERT INTO REF_MANAGERS "
            "(ID, BRANCH_ID, EMP_CODE, FULL_NAME, EMAIL, "
            "COMMISSION_PCT, API_TOKEN_HASH, IS_ACTIVE) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            managers,
        )

        # 4. REF_CONTRAGENTS (600 contragents — CHAR(10) code + INN)
        org_prefixes = ["OOO", "AO", "PAO", "IP", "TD"]
        org_words = [
            "Sever", "Vostok", "Stroy", "Tech", "Prom", "Agro", "Logist",
            "Snab", "Vector", "Alianz", "Impuls", "Delta", "Omega", "Nord",
            "Sfera", "Metall", "Energo", "Optima", "Garant", "Kvant",
        ]
        cities = [
            "Moscow", "Saint Petersburg", "Yekaterinburg", "Novosibirsk",
            "Kazan", "Krasnodar", "Samara", "Nizhny Novgorod", "Perm", "Ufa",
        ]
        segments = ["B2B", "B2B", "B2B", "VIP", "B2C", "GOV"]
        contragents: list[tuple[Any, ...]] = []
        contragent_manager: dict[int, int] = {}
        blocked_contragents: set[int] = set()
        for c_id in range(1, 601):
            code = f"CNT-{c_id:04d}"  # 8 chars -> padded to CHAR(10) with 2 spaces!
            w1 = org_words[c_id % len(org_words)]
            w2 = org_words[(c_id * 7) % len(org_words)]
            prefix = org_prefixes[c_id % len(org_prefixes)]
            name = f"{prefix} {w1}-{w2} #{c_id}"
            short_name = f"{w1}-{c_id}"
            inn = f"77{c_id:08d}"
            segment = rng.choice(segments)
            credit_limit = Decimal(
                str(rng.choice([100_000, 250_000, 500_000, 1_000_000, 2_500_000]))
            )
            mgr_id = rng.randint(1, 28)
            contragent_manager[c_id] = mgr_id
            city = rng.choice(cities)
            is_blocked = 1 if c_id % 37 == 0 else 0
            if is_blocked:
                blocked_contragents.add(c_id)
            created_at = datetime(2022, 1, 1) + timedelta(days=rng.randint(0, 900))
            contragents.append(
                (
                    c_id,
                    code,
                    name,
                    short_name,
                    inn,
                    segment,
                    credit_limit,
                    mgr_id,
                    city,
                    is_blocked,
                    created_at,
                )
            )
        _executemany_chunked(
            con,
            "INSERT INTO REF_CONTRAGENTS "
            "(ID, CONTRAGENT_CODE, NAME, SHORT_NAME, INN, SEGMENT, CREDIT_LIMIT, "
            "MANAGER_ID, CITY, IS_BLOCKED, CREATED_AT) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            contragents,
        )

        # 5. REF_PRODUCT_GROUPS (18 hierarchical categories across 3 levels)
        product_groups = [
            (1, None, "CAT-IND", "Industrial Equipment"),
            (2, None, "CAT-ELC", "Electrical & Automation"),
            (3, None, "CAT-MAT", "Construction Materials"),
            (4, 1, "CAT-IND-PMP", "Pumps & Compressors"),
            (5, 1, "CAT-IND-VLV", "Valves & Fittings"),
            (6, 1, "CAT-IND-TLS", "Power Tools"),
            (7, 2, "CAT-ELC-CBL", "Cables & Wires"),
            (8, 2, "CAT-ELC-SWG", "Switchgear & Breakers"),
            (9, 2, "CAT-ELC-SNS", "Sensors & PLC"),
            (10, 3, "CAT-MAT-FST", "Fasteners & Anchors"),
            (11, 3, "CAT-MAT-PIP", "Pipes & Profiles"),
            (12, 3, "CAT-MAT-INS", "Insulation & Sealants"),
            (13, 4, "CAT-IND-PMP-C", "Centrifugal Pumps"),
            (14, 4, "CAT-IND-PMP-S", "Submersible Pumps"),
            (15, 7, "CAT-ELC-CBL-P", "Power Cables"),
            (16, 7, "CAT-ELC-CBL-D", "Data & Fiber Cables"),
            (17, 10, "CAT-MAT-FST-B", "Bolts & Nuts"),
            (18, 10, "CAT-MAT-FST-A", "Chemical Anchors"),
        ]
        _executemany_chunked(
            con,
            "INSERT INTO REF_PRODUCT_GROUPS (ID, PARENT_ID, GROUP_CODE, GROUP_NAME) "
            "VALUES (?, ?, ?, ?)",
            product_groups,
        )
        leaf_group_ids = [5, 6, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18]

        # 6. REF_PRODUCTS (400 products — CHAR(12) SKU)
        product_nouns = [
            "Valve", "Pump", "Sensor", "Cable", "Breaker", "Bolt",
            "Anchor", "Pipe", "Gasket", "Relay", "Switch", "Flange",
            "Adapter", "Compressor", "Coupling", "Controller",
        ]
        product_specs = ["Pro", "Heavy", "Eco", "Compact", "Max", "Std", "HD", "Plus"]
        products: list[tuple[Any, ...]] = []
        product_price: dict[int, Decimal] = {}
        for p_id in range(1, 401):
            sku = f"SKU-{p_id:05d}"  # 9 chars -> padded to CHAR(12)
            noun = product_nouns[p_id % len(product_nouns)]
            spec = product_specs[(p_id * 3) % len(product_specs)]
            prod_name = f"{noun} {spec} M{p_id:03d}"
            grp_id = leaf_group_ids[p_id % len(leaf_group_ids)]
            unit = rng.choice(["PCS", "PCS", "MTR", "BOX", "SET"])
            base_price = Decimal(f"{rng.randint(150, 48000)}.{rng.choice(['00', '50'])}")
            cost_price = (base_price * Decimal("0.68")).quantize(Decimal("0.01"))
            vat_rate = Decimal("20.00")
            is_archived = 1 if p_id > 385 else 0
            product_price[p_id] = base_price
            products.append(
                (p_id, sku, prod_name, grp_id, unit, base_price, cost_price, vat_rate, is_archived)
            )
        _executemany_chunked(
            con,
            "INSERT INTO REF_PRODUCTS "
            "(ID, SKU, PRODUCT_NAME, GROUP_ID, UNIT_CODE, "
            "BASE_PRICE, COST_PRICE, VAT_RATE, IS_ARCHIVED) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            products,
        )

        # 7. REF_STATUSES (9 statuses across ORDER & SHIPMENT)
        statuses = [
            ("ORDER", "NEW", "New Draft", 0, 10, "Created draft order awaiting confirmation"),
            ("ORDER", "CNF", "Confirmed", 0, 20, "Confirmed by manager, reserved on warehouse"),
            ("ORDER", "SHP", "Shipped", 0, 30, "Dispatched to customer, awaiting full payment"),
            ("ORDER", "CLS", "Closed", 1, 40, "Fully paid and delivered"),
            ("ORDER", "CNL", "Cancelled", 1, 50, "Cancelled before delivery"),
            ("SHIPMENT", "PCK", "Packing", 0, 10, "Being picked and packed"),
            ("SHIPMENT", "TRN", "In Transit", 0, 20, "Handed over to carrier"),
            ("SHIPMENT", "DLV", "Delivered", 1, 30, "Signed by recipient"),
            ("SHIPMENT", "RTN", "Returned", 1, 40, "Returned to warehouse"),
        ]
        _executemany_chunked(
            con,
            "INSERT INTO REF_STATUSES "
            "(ENTITY_TYPE, STATUS_CODE, STATUS_NAME, IS_FINAL, SORT_ORDER, DESCRIPTION) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            statuses,
        )

        # 8. REF_PAYMENT_METHODS (4 methods)
        payment_methods = [
            ("WIRE", "Bank Wire Transfer", Decimal("0.00"), 1),
            ("CARD", "Corporate Card", Decimal("1.80"), 1),
            ("SBER", "Fast Payment System (SBP)", Decimal("0.70"), 1),
            ("CASH", "Cash Office", Decimal("0.00"), 1),
        ]
        _executemany_chunked(
            con,
            "INSERT INTO REF_PAYMENT_METHODS (METHOD_CODE, METHOD_NAME, COMMISSION_PCT, IS_ACTIVE) "
            "VALUES (?, ?, ?, ?)",
            payment_methods,
        )

        # 9. REG_PRICES (~2,400 rows: 400 products * 3 price types * 2 effective dates)
        price_rows: list[tuple[Any, ...]] = []
        for p_id in range(1, 401):
            bp = product_price[p_id]
            periods = ((date(2024, 1, 1), Decimal("0.92")), (date(2025, 1, 1), Decimal("1.00")))
            for valid_from, mult in periods:
                base_val = (bp * mult).quantize(Decimal("0.01"))
                ws_val = (bp * mult * Decimal("0.88")).quantize(Decimal("0.01"))
                promo_val = (bp * mult * Decimal("0.80")).quantize(Decimal("0.01"))
                price_rows.append((p_id, "BASE", valid_from, base_val))
                price_rows.append((p_id, "WHOLESALE", valid_from, ws_val))
                price_rows.append((p_id, "PROMO", valid_from, promo_val))
        _executemany_chunked(
            con,
            "INSERT INTO REG_PRICES (PRODUCT_ID, PRICE_TYPE, VALID_FROM, PRICE) "
            "VALUES (?, ?, ?, ?)",
            price_rows,
        )

        # 10. DOC_ORDERS, DOC_ORDER_ITEMS, DOC_PAYMENTS, DOC_SHIPMENTS, REG_STOCK_MOVES, DOC_RETURNS
        # Date span: 2024-01-01 .. 2026-11-30 (~1065 days)
        start_date = date(2024, 1, 1)
        total_days = 1065
        status_choices = ["CLS"] * 52 + ["SHP"] * 18 + ["CNF"] * 14 + ["NEW"] * 8 + ["CNL"] * 8
        carriers = ["CDEK", "Delovye Linii", "PEK", "Boxberry", "Own Fleet"]
        method_codes = ["WIRE", "WIRE", "WIRE", "SBER", "CARD", "CASH"]
        return_reasons = ["DEFECT", "WRONG_ITEM", "DELAY", "CLIENT_REFUSAL"]

        orders_rows: list[tuple[Any, ...]] = []
        items_rows: list[tuple[Any, ...]] = []
        payments_rows: list[tuple[Any, ...]] = []
        shipments_rows: list[tuple[Any, ...]] = []
        stock_moves_rows: list[tuple[Any, ...]] = []
        returns_rows: list[tuple[Any, ...]] = []
        audit_rows: list[tuple[Any, ...]] = []

        # Track stock balances per (warehouse_id, product_id)
        stock_on_hand: dict[tuple[int, int], Decimal] = {}
        stock_reserved: dict[tuple[int, int], Decimal] = {}

        # Initial stock inbound moves (4,000 rows: 10 warehouses * 400 products)
        for wh_id in range(1, 11):
            for p_id in range(1, 401):
                init_qty = Decimal(str(rng.randint(25, 600)))
                stock_on_hand[(wh_id, p_id)] = init_qty
                stock_reserved[(wh_id, p_id)] = Decimal("0.000")
                stock_moves_rows.append(
                    (
                        date(2024, 1, 1),
                        wh_id,
                        p_id,
                        "IN ",
                        init_qty,
                        None,
                        "Initial opening balance",
                    )
                )

        payment_id = 0
        return_id = 0
        audit_id = 0
        active_contragent_ids = [c for c in range(1, 601) if c not in blocked_contragents]

        for order_id in range(1, num_orders + 1):
            order_date = start_date + timedelta(days=rng.randint(0, total_days))
            due_date = order_date + timedelta(days=rng.choice([7, 14, 21, 30, 45]))
            contr_id = rng.choice(active_contragent_ids)
            mgr_id = contragent_manager[contr_id]
            br_id = manager_branch[mgr_id]
            wh_id = rng.choice(branch_warehouses[br_id])
            status_code = rng.choice(status_choices)
            order_discount = Decimal(
                str(rng.choice(["0.00", "0.00", "0.00", "3.00", "5.00", "10.00"]))
            )

            # 1 to 5 line items per order (avg ~2.8 -> ~56,000 items for 20,000 orders)
            n_items = rng.choices([1, 2, 3, 4, 5], weights=[18, 28, 26, 18, 10])[0]
            chosen_products = rng.sample(range(1, 386), k=n_items)
            items_sum = Decimal("0.00")

            for line_no, prod_id in enumerate(chosen_products, start=1):
                qty = Decimal(str(rng.randint(1, 25)))
                unit_price = product_price[prod_id]
                line_disc = Decimal(str(rng.choice(["0.00", "0.00", "0.00", "5.00", "10.00"])))
                line_total = (
                    qty * unit_price * (Decimal("1") - line_disc / Decimal("100"))
                ).quantize(Decimal("0.01"))
                items_sum += line_total
                items_rows.append(
                    (order_id, line_no, prod_id, wh_id, qty, unit_price, line_disc, line_total)
                )

                # Stock movements & reservations
                if status_code in ("SHP", "CLS") and line_no <= 2:
                    stock_moves_rows.append(
                        (
                            order_date + timedelta(days=rng.randint(1, 5)),
                            wh_id,
                            prod_id,
                            "OUT",
                            -qty,
                            order_id,
                            f"Order shipment #{order_id}",
                        )
                    )
                    stock_on_hand[(wh_id, prod_id)] = max(
                        Decimal("0.000"), stock_on_hand[(wh_id, prod_id)] - qty
                    )
                elif status_code == "CNF" and line_no == 1:
                    stock_reserved[(wh_id, prod_id)] += min(qty, Decimal("5"))

            total_amount = (
                items_sum * (Decimal("1") - order_discount / Decimal("100"))
            ).quantize(Decimal("0.01"))

            # Payment logic depending on status
            if status_code == "CLS":
                paid_amount = total_amount
            elif status_code == "SHP":
                # Mix of unpaid, partial, and paid (creates realistic overdue cases!)
                r = rng.random()
                if r < 0.35:
                    paid_amount = Decimal("0.00")
                elif r < 0.75:
                    paid_amount = (total_amount * Decimal("0.50")).quantize(Decimal("0.01"))
                else:
                    paid_amount = total_amount
            elif status_code == "CNF":
                paid_amount = (
                    (total_amount * Decimal("0.30")).quantize(Decimal("0.01"))
                    if rng.random() < 0.40
                    else Decimal("0.00")
                )
            else:
                paid_amount = Decimal("0.00")

            order_no = f"ORD-{order_date.year}-{order_id:06d}"
            created_ts = datetime(order_date.year, order_date.month, order_date.day, 9, 0, 0)
            note = "Priority B2B delivery" if order_id % 11 == 0 else None

            orders_rows.append(
                (
                    order_id,
                    order_no,
                    order_date,
                    due_date,
                    contr_id,
                    mgr_id,
                    br_id,
                    wh_id,
                    status_code,
                    order_discount,
                    total_amount,
                    paid_amount,
                    note,
                    created_ts,
                    created_ts,
                )
            )

            if paid_amount > 0:
                payment_id += 1
                pay_date = order_date + timedelta(days=rng.randint(0, 25))
                payments_rows.append(
                    (
                        payment_id,
                        order_id,
                        contr_id,
                        pay_date,
                        paid_amount,
                        rng.choice(method_codes),
                        1,
                        f"PAY-{payment_id:06d}",
                        datetime(pay_date.year, pay_date.month, pay_date.day, 12, 0, 0),
                    )
                )

            if status_code in ("SHP", "CLS"):
                ship_date = order_date + timedelta(days=rng.randint(1, 7))
                ship_status = "DLV" if status_code == "CLS" else rng.choice(["TRN", "DLV", "PCK"])
                shipments_rows.append(
                    (
                        order_id,
                        wh_id,
                        ship_date,
                        f"TRK-{order_id:07d}",
                        ship_status,
                        rng.choice(carriers),
                    )
                )

            # ~6% of closed/shipped orders have a return
            if status_code in ("SHP", "CLS") and rng.random() < 0.06:
                return_id += 1
                ret_prod = chosen_products[0]
                ret_qty = Decimal("1.000")
                refund = product_price[ret_prod]
                returns_rows.append(
                    (
                        return_id,
                        order_id,
                        ret_prod,
                        order_date + timedelta(days=rng.randint(5, 30)),
                        ret_qty,
                        refund,
                        rng.choice(return_reasons),
                        "Seeded return",
                    )
                )

            # Sample audit entries (~10% of orders)
            if order_id % 10 == 0:
                audit_id += 1
                audit_rows.append(
                    (
                        audit_id,
                        "DOC_ORDERS",
                        order_id,
                        "STATUS_CHANGE",
                        "NEW",
                        status_code,
                        "SYSDBA",
                        created_ts + timedelta(hours=2),
                    )
                )

        # Bulk-insert transactional tables with trigger bypass context flags for fast seeding
        seed_ctx = {
            "SKIP_ORDER_RECALC": "1",
            "SKIP_AUDIT": "1",
            "SKIP_ORDER_CHECK": "1",
        }

        _executemany_chunked(
            con,
            "INSERT INTO DOC_ORDERS "
            "(ID, ORDER_NO, ORDER_DATE, DUE_DATE, CONTRAGENT_ID, MANAGER_ID, BRANCH_ID, "
            "WAREHOUSE_ID, STATUS_CODE, DISCOUNT_PCT, TOTAL_AMOUNT, PAID_AMOUNT, NOTE, "
            "CREATED_AT, UPDATED_AT) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            orders_rows,
            context_flags=seed_ctx,
        )

        _executemany_chunked(
            con,
            "INSERT INTO DOC_ORDER_ITEMS "
            "(ORDER_ID, LINE_NO, PRODUCT_ID, WAREHOUSE_ID, "
            "QTY, UNIT_PRICE, DISCOUNT_PCT, LINE_TOTAL) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            items_rows,
            context_flags=seed_ctx,
        )

        _executemany_chunked(
            con,
            "INSERT INTO DOC_PAYMENTS "
            "(ID, ORDER_ID, CONTRAGENT_ID, PAYMENT_DATE, AMOUNT, METHOD_CODE, "
            "IS_CONFIRMED, DOC_REF, CREATED_AT) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            payments_rows,
        )

        _executemany_chunked(
            con,
            "INSERT INTO DOC_SHIPMENTS "
            "(ORDER_ID, WAREHOUSE_ID, SHIPMENT_DATE, TRACKING_NO, STATUS_CODE, CARRIER_NAME) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            shipments_rows,
        )

        _executemany_chunked(
            con,
            "INSERT INTO REG_STOCK_MOVES "
            "(MOVE_DATE, WAREHOUSE_ID, PRODUCT_ID, MOVE_TYPE, "
            "QTY_DELTA, DOC_ORDER_ID, COMMENT_TEXT) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            stock_moves_rows,
        )

        # REG_STOCK_BALANCES (4,000 rows: 10 warehouses * 400 products)
        now_ts = datetime(2026, 12, 1, 0, 0, 0)
        balances_rows = [
            (wh_id, p_id, stock_on_hand[(wh_id, p_id)], stock_reserved[(wh_id, p_id)], now_ts)
            for wh_id in range(1, 11)
            for p_id in range(1, 401)
        ]
        _executemany_chunked(
            con,
            "INSERT INTO REG_STOCK_BALANCES "
            "(WAREHOUSE_ID, PRODUCT_ID, QTY_ON_HAND, QTY_RESERVED, UPDATED_AT) "
            "VALUES (?, ?, ?, ?, ?)",
            balances_rows,
        )

        _executemany_chunked(
            con,
            "INSERT INTO DOC_RETURNS "
            "(ID, ORDER_ID, PRODUCT_ID, RETURN_DATE, QTY, REFUND_AMOUNT, REASON_CODE, NOTE) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            returns_rows,
        )

        _executemany_chunked(
            con,
            "INSERT INTO SYS_AUDIT_LOG "
            "(LOG_ID, ENTITY_NAME, ENTITY_ID, ACTION_TYPE, "
            "OLD_VALUE, NEW_VALUE, CHANGED_BY, CHANGED_AT) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            audit_rows,
        )

        # Advance sequences and identity columns past seeded IDs
        with con.cursor() as cur:
            cur.execute(f"ALTER SEQUENCE GEN_ORDER_NO RESTART WITH {num_orders + 1}")
            cur.execute(f"ALTER SEQUENCE GEN_PAYMENT_ID RESTART WITH {payment_id + 1}")
            cur.execute(f"ALTER SEQUENCE GEN_RETURN_ID RESTART WITH {return_id + 1}")
            cur.execute(f"ALTER SEQUENCE GEN_AUDIT_ID RESTART WITH {audit_id + 1}")
            cur.execute(f"ALTER TABLE DOC_ORDERS ALTER COLUMN ID RESTART WITH {num_orders + 1}")
        con.commit()

        # Recompute RDB$STATISTICS for all non-system indexes
        indexes_updated = _refresh_all_index_statistics(con)
        row_counts = _collect_row_counts(con)

        return {
            "ok": True,
            "skipped": False,
            "dsn": cfg.dsn,
            "ddl_statements": ddl_count,
            "indexes_updated": indexes_updated,
            "row_counts": row_counts,
            "total_rows": sum(row_counts.values()),
            "elapsed_sec": round(time.perf_counter() - t0, 2),
        }
    finally:
        con.close()


if __name__ == "__main__":
    import json

    result = seed_database()
    print(json.dumps(result, ensure_ascii=False, indent=2))
