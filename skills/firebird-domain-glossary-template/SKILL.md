---
name: firebird-domain-glossary-template
description: Template for a team-specific Firebird database domain glossary. Copy and customize with your table naming conventions, status codes, hidden trigger side effects, and canonical business KPI formulas.
---

# Firebird Domain Glossary (Template)

> Copy this template into your project's `.agents/skills/firebird-domain-glossary/SKILL.md`
> (or `.redcode/skills/firebird-domain-glossary/SKILL.md`) and replace placeholders with your
> database's real business rules. Keep under ~150 lines to protect the Token Budget.

## 1. Naming Conventions & Table Clusters

- `REF_*` — Reference / master data dictionaries (small tables, safe to scan).
- `DOC_*` — Transactional business documents (high-volume; **avoid `NATURAL` scan**).
- `REG_*` — Ledger / historical registers (high-volume; filter by leading index keys).
- `SYS_*` — Technical audit / integration logs.
- `V_*` — Reporting views; `SP_*` — stored procedures; `PKG_*` — packages; `TRG_*` — triggers.

## 2. Non-Obvious Status & Type Codes

| Entity / Table | Column | Code | Meaning | Final? |
|---|---|---|---|---|
| `DOC_ORDERS` | `STATUS_CODE` (`CHAR(3)`) | `NEW` | Draft order | No |
| `DOC_ORDERS` | `STATUS_CODE` (`CHAR(3)`) | `CNF` | Confirmed, stock reserved | No |
| `DOC_ORDERS` | `STATUS_CODE` (`CHAR(3)`) | `SHP` | Shipped, awaiting payment | No |
| `DOC_ORDERS` | `STATUS_CODE` (`CHAR(3)`) | `CLS` | Closed (paid & delivered) | Yes |
| `DOC_ORDERS` | `STATUS_CODE` (`CHAR(3)`) | `CNL` | Cancelled | Yes |

## 3. Canonical Business Formulas

- **Order debt:** `DOC_ORDERS.TOTAL_AMOUNT - DOC_ORDERS.PAID_AMOUNT` (only for `STATUS_CODE <> 'CNL'`).
- **Overdue unpaid order:** `STATUS_CODE IN ('CNF', 'SHP') AND DUE_DATE < CURRENT_DATE AND PAID_AMOUNT < TOTAL_AMOUNT`.
- **Available stock:** `REG_STOCK_BALANCES.QTY_ON_HAND - REG_STOCK_BALANCES.QTY_RESERVED`.

## 4. Legacy Gotchas & Hidden Side Effects

- **Hidden recalculation trigger:** Modifying `DOC_ORDER_ITEMS` automatically triggers `TRG_ORDER_ITEMS_AIUD_RECALC` -> `SP_RECALC_ORDER_TOTAL` (updates `DOC_ORDERS.TOTAL_AMOUNT`), unless `RDB$GET_CONTEXT('USER_TRANSACTION', 'SKIP_ORDER_RECALC') = '1'`.
- **Blocked contragents:** `TRG_ORDERS_BI_CHECK_BLOCKED` raises `EX_ORDER_LOCKED` if `REF_CONTRAGENTS.IS_BLOCKED = 1`.
- **`CHAR(N)` padding:** `CONTRAGENT_CODE` (`CHAR(10)`), `SKU` (`CHAR(12)`), `MOVE_TYPE` (`CHAR(3)`, e.g. `'IN '`) carry trailing spaces; use `TRIM(...)` in formatted outputs.

## 5. Sensitive / PII Columns (Masked by Harness)

- `REF_CONTRAGENTS.INN`, `REF_MANAGERS.API_TOKEN_HASH` — never export raw values into prompts or logs.
