---
name: firebird-psql-patterns
description: Firebird 5.0 PSQL engineering patterns: selectable vs executable procedures, SUSPEND, EXECUTE BLOCK, packages (RECREATE PACKAGE BODY), triggers, WHEN SQLSTATE error handling, and autonomous transactions.
---

# Firebird 5.0 PSQL Patterns

Grounded in the official **Firebird 5.0 Language Reference**.

## 1. Selectable vs Executable Stored Procedures

- **Selectable procedure** (called via `SELECT ... FROM sp(...)`): MUST declare `RETURNS (...)` and execute `SUSPEND;` for each emitted row.
- **Executable procedure** (called via `EXECUTE PROCEDURE sp(...)`): performs an action (optionally returning 1 set of output variables) and MUST NOT use `SUSPEND;`.
- Always prefix local variables and parameters with `:var_name` inside embedded SQL to avoid column-name shadowing.
- For parameter/variable types based on domains, write `TYPE OF D_MONEY` (or native SQL types), never bare `D_MONEY`.

```sql
CREATE OR ALTER PROCEDURE SP_TMP_TOP_DEBTORS (
    P_MIN_DEBT NUMERIC(15, 2)
)
RETURNS (
    CONTRAGENT_ID   BIGINT,
    CONTRAGENT_NAME VARCHAR(120),
    DEBT_AMOUNT     NUMERIC(15, 2)
)
AS
BEGIN
    FOR
        SELECT
            c.ID,
            c.NAME,
            CAST(SUM(o.TOTAL_AMOUNT - o.PAID_AMOUNT) AS NUMERIC(15, 2))
        FROM DOC_ORDERS o
        JOIN REF_CONTRAGENTS c ON c.ID = o.CONTRAGENT_ID
        WHERE o.STATUS_CODE IN ('CNF', 'SHP')
          AND o.PAID_AMOUNT < o.TOTAL_AMOUNT
        GROUP BY c.ID, c.NAME
        HAVING SUM(o.TOTAL_AMOUNT - o.PAID_AMOUNT) >= :P_MIN_DEBT
        ORDER BY 3 DESC
        INTO :CONTRAGENT_ID, :CONTRAGENT_NAME, :DEBT_AMOUNT
    DO
        SUSPEND;
END
```

## 2. Packages (`CREATE PACKAGE` + `RECREATE PACKAGE BODY`)

- Package header supports `CREATE [OR ALTER] PACKAGE <name> [SQL SECURITY {INVOKER | DEFINER}]`.
- **Critical Firebird rule:** `CREATE OR ALTER PACKAGE BODY` is a **syntax error**! Always use **`CREATE PACKAGE BODY`** or **`RECREATE PACKAGE BODY`**.
- Invoke packaged routines with dot notation: `PKG_ORDERS.CALC_LINE_NET(2, 100.00, 10.00)`.

```sql
SELECT FIRST 5
    i.ORDER_ID,
    PKG_ORDERS.CALC_LINE_NET(i.QTY, i.UNIT_PRICE, i.DISCOUNT_PCT) AS NET_AMOUNT
FROM DOC_ORDER_ITEMS i
WHERE i.ORDER_ID = 1
```

## 3. Triggers (`BEFORE` / `AFTER`, `NEW` / `OLD`, Context Flags)

- Use `INSERTING`, `UPDATING`, `DELETING` context predicates in multi-event triggers (`BEFORE/AFTER INSERT OR UPDATE OR DELETE`).
- Guard `OLD.*` / `NEW.*` properly (`OLD` is null/invalid on `INSERT`, `NEW` on `DELETE`).
- Use `IS DISTINCT FROM` when detecting column changes to handle `NULL` transitions accurately.
- Legacy Firebird systems often support transaction bypass flags via `RDB$GET_CONTEXT('USER_TRANSACTION', 'SKIP_...')` — always inspect existing trigger source with `fb_get_object_source` before bulk updates.

```sql
CREATE OR ALTER TRIGGER TRG_TMP_ORDERS_NOTE_AUDIT FOR DOC_ORDERS
ACTIVE AFTER UPDATE POSITION 50
AS
BEGIN
    IF (OLD.NOTE IS DISTINCT FROM NEW.NOTE) THEN
    BEGIN
        INSERT INTO SYS_AUDIT_LOG (
            LOG_ID, ENTITY_NAME, ENTITY_ID, ACTION_TYPE, OLD_VALUE, NEW_VALUE
        ) VALUES (
            NEXT VALUE FOR GEN_AUDIT_ID,
            'DOC_ORDERS',
            NEW.ID,
            'NOTE_CHANGE',
            SUBSTRING(COALESCE(OLD.NOTE, '') FROM 1 FOR 255),
            SUBSTRING(COALESCE(NEW.NOTE, '') FROM 1 FOR 255)
        );
    END
END
```

## 4. Error Handling & Autonomous Transactions

- Prefer SQL-2003 **`WHEN SQLSTATE '...'`** (5-char class+subclass, e.g. `'23000'` for constraint violation), **`WHEN GDSCODE ...`**, **`WHEN EXCEPTION <name>`**, or **`WHEN ANY DO`**.
- **`WHEN SQLCODE` is deprecated** in Firebird 5.0 (keep only when maintaining old code).
- Use **`IN AUTONOMOUS TRANSACTION DO BEGIN ... END`** for audit/error logging that must persist even if the outer transaction rolls back.

```sql
CREATE OR ALTER PROCEDURE SP_TMP_SAFE_AUDIT (
    P_ENTITY_ID BIGINT,
    P_MSG       VARCHAR(255)
)
AS
BEGIN
    IN AUTONOMOUS TRANSACTION DO
    BEGIN
        INSERT INTO SYS_AUDIT_LOG (
            LOG_ID, ENTITY_NAME, ENTITY_ID, ACTION_TYPE, NEW_VALUE
        ) VALUES (
            NEXT VALUE FOR GEN_AUDIT_ID, 'DOC_ORDERS', :P_ENTITY_ID, 'INFO', :P_MSG
        );
    END
WHEN SQLSTATE '23000' DO
    EXCEPTION EX_ORDER_LOCKED 'Duplicate audit entry';
END
```

## 5. `EXECUTE BLOCK` & Common Pitfalls

- `EXECUTE BLOCK` runs ad-hoc PSQL without creating permanent metadata; it can take parameters and return rows via `RETURNS (...)` + `SUSPEND;`.
- Avoid `SELECT *` inside procedures and views — explicit column lists survive schema evolution.
- Avoid `EXECUTE STATEMENT` unless table/column names are genuinely dynamic; when required, always use parameterized `EXECUTE STATEMENT (:sql) (p := :val)` to prevent SQL injection and plan-cache thrashing.
- In `isql` scripts, wrap PSQL DDL in `SET TERM ^ ; ... ^ SET TERM ; ^`. Do **not** include `SET TERM` when passing a single statement to `fb_validate_and_explain` or `fb_apply_sql`.
