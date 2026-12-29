---
name: firebird-performance
description: Firebird 5.0 query performance guide: reading PLAN and EXPLAIN PLAN, eliminating NATURAL scans, RDB$STATISTICS selectivity, composite/expression/partial indexes, MON$IO_STATS, and OIT/OAT transaction health.
---

# Firebird 5.0 Query Performance & Indexing

Grounded in the official **Firebird 5.0 Language Reference & Release Notes**.

## 1. Reading `PLAN` and `EXPLAIN PLAN`

Always run `fb_validate_and_explain(sql)` (or `fb-harness check <sql> --fail-on-natural`).

- **Red flag:** `PLAN (DOC_ORDERS NATURAL)` or `Table "DOC_ORDERS" Full Scan` on a high-volume table.
- **Healthy access:** `PLAN (DOC_ORDERS INDEX (IDX_ORDERS_STATUS_DATE))` or `Index "..." Range Scan` / `Unique Scan` / `Bitmap`.
- **Firebird 5.0 note:** `Filter (preliminary)` means the optimizer evaluates invariant predicates before touching the table.

## 2. Understanding `RDB$STATISTICS` (Selectivity)

`fb_get_table_schema` reports `statistics` (`RDB$STATISTICS`) for every index:

- Formula: approximately `1 / distinct_key_count` (range `0.0` to `1.0`).
- **Smaller is better:**
  - `~0.00005` (20,000 distinct values) -> excellent selectivity.
  - `~0.20` (5 distinct values, e.g. `STATUS_CODE` alone) -> low selectivity on its own, useful as leading key in a composite index `(STATUS_CODE, ORDER_DATE)`.
- Firebird does **not** automatically refresh `RDB$STATISTICS` during DML. After bulk loads, run `SET STATISTICS INDEX <index_name>;`.

## 3. Firebird 5.0 Index Types

1. **Composite Index:** `(STATUS_CODE, ORDER_DATE)` accelerates equality on the leading column(s) + range on the next column. A filter on `ORDER_DATE` alone cannot use `(STATUS_CODE, ORDER_DATE)` efficiently.
2. **Expression Index (`COMPUTED BY`):**
   - Example in schema: `IDX_CONTRAGENTS_UPPER_NAME` on `COMPUTED BY (UPPER(NAME))`.
   - The `WHERE` predicate must match the indexed expression (`UPPER(NAME) = 'OOO SEVER-VOSTOK #1'` or `UPPER(NAME) STARTING WITH 'OOO SEVER'`).
3. **Partial Index (`WHERE` — New in Firebird 5.0):**
   - `CREATE INDEX IDX_ORDERS_OPEN ON DOC_ORDERS (CONTRAGENT_ID) WHERE STATUS_CODE IN ('NEW', 'CNF', 'SHP');`
   - Shown as `condition_source` in `fb_get_table_schema`. Used only when the query's `WHERE` implies the index condition.

## 4. High-Impact Query Rewrites (Eliminating `NATURAL`)

### A. Sargable Date Ranges Instead of `EXTRACT(...)`
- **Bad (`NATURAL` scan):** `WHERE EXTRACT(YEAR FROM ORDER_DATE) = 2025`
- **Good (uses `IDX_ORDERS_STATUS_DATE` or `IDX_ORDERS_DATE`):**

```sql
SELECT FIRST 20 ID, ORDER_NO, TOTAL_AMOUNT
FROM DOC_ORDERS
WHERE STATUS_CODE = 'CNF'
  AND ORDER_DATE >= DATE '2025-01-01'
  AND ORDER_DATE < DATE '2026-01-01'
ORDER BY ORDER_DATE DESC
```

### B. `NOT EXISTS` Instead of `NOT IN (subquery)`
- `NOT IN (SELECT ...)` suffers from `NULL` pitfalls and often degrades to `NATURAL` scan. Prefer correlated `NOT EXISTS` on indexed FK columns:

```sql
SELECT FIRST 20 c.ID, c.NAME
FROM REF_CONTRAGENTS c
WHERE NOT EXISTS (
    SELECT 1
    FROM DOC_ORDERS o
    WHERE o.CONTRAGENT_ID = c.ID
      AND o.ORDER_DATE >= DATE '2026-01-01'
)
ORDER BY c.ID
```

### C. Rewrite `OR` Across Different Indexed Columns to `UNION ALL`
- When `WHERE a = 1 OR b = 2` prevents index usage on a large table, split into two index-backed branches with `UNION ALL` (deduplicating with `AND NOT (a = 1)` in the second branch if rows can match both):

```sql
SELECT ID, ORDER_NO FROM DOC_ORDERS
WHERE CONTRAGENT_ID = 10 AND ORDER_DATE >= DATE '2025-01-01'
UNION ALL
SELECT ID, ORDER_NO FROM DOC_ORDERS
WHERE STATUS_CODE = 'NEW' AND ORDER_DATE >= DATE '2026-01-01'
  AND CONTRAGENT_ID <> 10
```

### D. `NULL` Ordering & Index Sort
- Default Firebird order (`ASC` = `NULLS FIRST`, `DESC` = `NULLS LAST`) can use an index.
- Explicit `ASC NULLS LAST` or `DESC NULLS FIRST` forces an external sort instead of index navigation.

## 5. Measuring Real I/O Cost & Transaction Health

- **`EXPLAIN PLAN` alone does not show page I/O.** Use `fb_sample_query` and compare `io_stats` (`page_fetches`, `page_reads`, `idx_reads`, `seq_reads` from `MON$IO_STATS` / `MON$RECORD_STATS`, `MON$STAT_GROUP = 1`).
- Keep `seq_reads` near `0` on high-volume tables (`DOC_ORDERS`, `DOC_ORDER_ITEMS`, `REG_STOCK_MOVES`).
- Use `fb_get_health_snapshot()` to monitor `oat_oit_gap` (`OLDEST_ACTIVE - OLDEST_TRANSACTION`). A growing gap blocks cooperative garbage collection and degrades all queries with back-version reads.
- For deep PSQL/SQL bottleneck profiling on Firebird 5.0, use the built-in `RDB$PROFILER` package and `MON$COMPILED_STATEMENTS`.
