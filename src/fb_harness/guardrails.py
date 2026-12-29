"""SQL safety guardrails, two-phase confirmation tokens, PII masking, and audit logging.

Uses `sqlparse` tokenization so keywords inside comments (`--`, `/* */`) and string
literals (`'...'`) never cause false positives or allow comment-smuggling bypasses.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlparse
from sqlparse import tokens as T

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

try:
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]

FORBIDDEN_READONLY_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "MERGE",
        "EXECUTE",
        "CREATE",
        "ALTER",
        "DROP",
        "RECREATE",
        "GRANT",
        "REVOKE",
        "SET",
        "COMMENT",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "DECLARE",
        # Firebird functions/operators that mutate state even in READ ONLY transactions:
        "GEN_ID",
        "RDB$SET_CONTEXT",
    }
)

DDL_START_KEYWORDS: frozenset[str] = frozenset(
    {
        "CREATE",
        "ALTER",
        "RECREATE",
        "DROP",
        "COMMENT",
        "GRANT",
        "REVOKE",
    }
)

DEV_ROLLBACK_DDL_TARGETS: frozenset[str] = frozenset(
    {
        "PROCEDURE",
        "TRIGGER",
        "VIEW",
        "FUNCTION",
        "PACKAGE",
    }
)


@dataclass(frozen=True)
class GuardrailResult:
    """Outcome of a SQL safety check."""

    allowed: bool
    reason: str | None = None


def _non_empty_statements(sql: str) -> list[Any]:
    """Parse SQL with sqlparse and return only statements containing non-trivia tokens."""
    parsed = sqlparse.parse(sql)
    stmts: list[Any] = []
    for stmt in parsed:
        code_tokens = _extract_code_tokens(stmt)
        if code_tokens:
            stmts.append(stmt)
    return stmts


def _extract_code_tokens(stmt: Any) -> list[Any]:
    """Return flattened non-whitespace, non-comment tokens (excluding trailing semicolons)."""
    result: list[Any] = []
    for tok in stmt.flatten():
        if tok.is_whitespace:
            continue
        if tok.ttype in T.Comment or (tok.ttype is not None and tok.ttype in T.Comment.Single):
            continue
        if tok.ttype is not None and str(tok.ttype).startswith("Token.Comment"):
            continue
        result.append(tok)
    while result and result[-1].ttype is T.Punctuation and result[-1].value == ";":
        result.pop()
    return result


def _is_string_token(tok: Any) -> bool:
    return tok.ttype is not None and str(tok.ttype).startswith("Token.Literal.String")


def _upper_code_words(stmt: Any) -> list[str]:
    """Return uppercase values of non-string, non-comment, non-whitespace tokens."""
    words: list[str] = []
    for tok in _extract_code_tokens(stmt):
        if _is_string_token(tok):
            continue
        words.append(tok.value.upper())
    return words


def validate_readonly_select(sql: str) -> GuardrailResult:
    """Verify that `sql` is a single read-only SELECT (or WITH ... SELECT) statement.

    Blocks DML/DDL, multi-statement scripts, locking clauses (`FOR UPDATE`, `WITH LOCK`),
    and Firebird side-effectful expressions that mutate state even inside READ ONLY
    transactions (`NEXT VALUE FOR`, `GEN_ID`, `RDB$SET_CONTEXT`).
    """
    if not sql or not sql.strip():
        return GuardrailResult(False, "SQL query is empty")

    stmts = _non_empty_statements(sql)
    if not stmts:
        return GuardrailResult(False, "SQL query contains only comments or whitespace")
    if len(stmts) > 1:
        return GuardrailResult(
            False,
            "Multiple SQL statements separated by ';' are forbidden in read-only mode",
        )

    words = _upper_code_words(stmts[0])
    if not words:
        return GuardrailResult(False, "SQL query is empty")

    first = words[0]
    if first not in {"SELECT", "WITH"}:
        return GuardrailResult(
            False,
            f"Only SELECT / WITH ... SELECT queries are allowed in read-only mode (got {first})",
        )

    if first == "WITH" and "SELECT" not in words:
        return GuardrailResult(False, "CTE query in read-only mode must contain SELECT")

    for idx, word in enumerate(words):
        if word in FORBIDDEN_READONLY_KEYWORDS:
            return GuardrailResult(
                False,
                f"Forbidden keyword/function `{word}` in read-only query",
            )
        if word == "FOR" and idx + 1 < len(words) and words[idx + 1] == "UPDATE":
            return GuardrailResult(
                False, "`FOR UPDATE` locking clause is forbidden in read-only mode"
            )
        if word == "WITH" and idx + 1 < len(words) and words[idx + 1] == "LOCK":
            return GuardrailResult(
                False, "`WITH LOCK` locking clause is forbidden in read-only mode"
            )
        if (
            word == "NEXT"
            and idx + 2 < len(words)
            and words[idx + 1] == "VALUE"
            and words[idx + 2] == "FOR"
        ):
            return GuardrailResult(
                False,
                "`NEXT VALUE FOR` mutates sequences even in READ ONLY transactions and is blocked",
            )

    return GuardrailResult(True)


def is_ddl_statement(sql: str) -> bool:
    """Return True if the single statement starts with a DDL verb."""
    stmts = _non_empty_statements(sql)
    if len(stmts) != 1:
        return False
    words = _upper_code_words(stmts[0])
    return bool(words) and words[0] in DDL_START_KEYWORDS


def is_dev_rollback_ddl(sql: str) -> bool:
    """Return True if `sql` is a single DDL/PSQL compilation unit safe for dev rollback checks."""
    stmts = _non_empty_statements(sql)
    if len(stmts) != 1:
        return False
    words = _upper_code_words(stmts[0])
    if len(words) < 2:
        return False

    if words[0] == "DROP" and words[1] == "DATABASE":
        return False

    # CREATE [OR ALTER] <TARGET> | RECREATE <TARGET> | ALTER <TARGET>
    if words[0] == "CREATE":
        if len(words) >= 4 and words[1] == "OR" and words[2] == "ALTER":
            return words[3] in DEV_ROLLBACK_DDL_TARGETS
        return words[1] in DEV_ROLLBACK_DDL_TARGETS
    if words[0] in {"RECREATE", "ALTER"}:
        return words[1] in DEV_ROLLBACK_DDL_TARGETS
    return False


def validate_write_sql(sql: str, *, allow_unfiltered_dml: bool = False) -> GuardrailResult:
    """Validate SQL for `write` mode (`fb_apply_sql`).

    Always blocks:
      - empty or multi-statement scripts
      - `DROP DATABASE`
      - `DELETE` / `UPDATE` without a `WHERE` clause (unless `allow_unfiltered_dml=True`)
    """
    if not sql or not sql.strip():
        return GuardrailResult(False, "SQL statement is empty")

    stmts = _non_empty_statements(sql)
    if not stmts:
        return GuardrailResult(False, "SQL statement contains only comments or whitespace")
    if len(stmts) > 1:
        return GuardrailResult(
            False,
            "Multiple SQL statements in a single apply call are forbidden; submit one statement",
        )

    words = _upper_code_words(stmts[0])
    if not words:
        return GuardrailResult(False, "SQL statement is empty")

    # Hard block DROP DATABASE anywhere in the statement
    for idx in range(len(words) - 1):
        if words[idx] == "DROP" and words[idx + 1] == "DATABASE":
            return GuardrailResult(False, "`DROP DATABASE` is permanently forbidden")

    # Block DELETE / UPDATE without WHERE at top level
    if not allow_unfiltered_dml and words[0] in {"DELETE", "UPDATE"}:
        depth = 0
        has_top_level_where = False
        for w in words:
            if w == "(":
                depth += 1
            elif w == ")":
                depth = max(0, depth - 1)
            elif depth == 0 and w == "WHERE":
                has_top_level_where = True
                break
        if not has_top_level_where:
            return GuardrailResult(
                False,
                f"`{words[0]}` without a top-level `WHERE` clause is blocked by safety guardrails",
            )

    return GuardrailResult(True)


def normalize_sql(sql: str) -> str:
    """Normalize SQL text for deterministic confirmation token hashing."""
    stmts = _non_empty_statements(sql)
    if not stmts:
        return ""
    tokens = _extract_code_tokens(stmts[0])
    normalized_parts: list[str] = []
    for tok in tokens:
        if _is_string_token(tok):
            normalized_parts.append(tok.value)
        else:
            normalized_parts.append(tok.value.strip().upper())
    return " ".join(normalized_parts)


def compute_sql_hash(sql: str, dsn: str = "") -> str:
    """Compute SHA-256 hex digest bound to both target `dsn` and normalized SQL."""
    payload = f"{dsn.strip()}\x00{normalize_sql(sql)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class ConfirmationStore:
    """File-locked one-time confirm token store (`.fb-harness-pending.json`) with TTL.

    Binds every token to `(dsn, normalized_sql)` and uses `fcntl.flock` so concurrent
    CLI/MCP invocations cannot double-consume the same confirmation token.
    """

    def __init__(
        self,
        path: Path | str = Path(".fb-harness-pending.json"),
        ttl_sec: int = 300,
    ) -> None:
        self.path = Path(path)
        self.ttl_sec = ttl_sec

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(self.path.name + ".lock")
        with lock_path.open("a+b") as lock_fh:
            if fcntl is not None:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            elif msvcrt is not None:  # pragma: no cover - Windows
                lock_fh.seek(0)
                msvcrt.locking(lock_fh.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                elif msvcrt is not None:  # pragma: no cover - Windows
                    lock_fh.seek(0)
                    msvcrt.locking(lock_fh.fileno(), msvcrt.LK_UNLCK, 1)

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        now = time.time()
        return {
            tok: meta
            for tok, meta in raw.items()
            if isinstance(meta, dict) and float(meta.get("expires_at", 0)) > now
        }

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.path)

    def issue(self, sql: str, dsn: str = "") -> str:
        """Issue (or refresh) a deterministic confirmation token bound to `(dsn, sql)`."""
        sql_hash = compute_sql_hash(sql, dsn=dsn)
        token = sql_hash[:24]
        with self._locked():
            data = self._load()
            data[token] = {
                "sql_hash": sql_hash,
                "dsn": dsn.strip(),
                "issued_at": time.time(),
                "expires_at": time.time() + self.ttl_sec,
            }
            self._save(data)
        return token

    def consume(self, sql: str, token: str | None, dsn: str = "") -> GuardrailResult:
        """Atomically validate and consume a one-time confirmation token for `(dsn, sql)`."""
        if not token or not token.strip():
            return GuardrailResult(
                False,
                "Missing `confirm_token`. Run with `dry_run=True` first to obtain a token.",
            )
        token = token.strip()
        expected_hash = compute_sql_hash(sql, dsn=dsn)
        with self._locked():
            data = self._load()
            entry = data.get(token)
            if entry is None:
                return GuardrailResult(
                    False,
                    "Invalid or expired `confirm_token`. "
                    "Re-run with `dry_run=True` to get a new token.",
                )

            if entry.get("sql_hash") != expected_hash:
                return GuardrailResult(
                    False,
                    "`confirm_token` does not match the provided SQL statement or target database.",
                )

            del data[token]
            self._save(data)
        return GuardrailResult(True)


def mask_rows(
    columns: list[str],
    rows: list[list[Any]],
    pattern: str,
    *,
    source_fields: list[str | None] | None = None,
) -> tuple[list[list[Any]], list[str]]:
    """Mask values where EITHER output alias OR underlying DB column name matches `pattern`."""
    if not pattern:
        return rows, []
    regex = re.compile(pattern)
    masked_indices: list[int] = []
    for idx, col in enumerate(columns):
        src_field = source_fields[idx] if source_fields and idx < len(source_fields) else None
        if regex.search(col) or (src_field and regex.search(src_field)):
            masked_indices.append(idx)

    if not masked_indices:
        return rows, []

    masked_columns = [columns[i] for i in masked_indices]
    masked_set = set(masked_indices)
    masked_rows = [
        ["***MASKED***" if idx in masked_set else val for idx, val in enumerate(row)]
        for row in rows
    ]
    return masked_rows, masked_columns


def append_audit_log(
    path: Path | str,
    *,
    mode: str,
    sql: str,
    dry_run: bool,
    affected_rows: int | None,
    status: str,
    error: str | None = None,
) -> None:
    """Append a structured JSONL audit record for write/apply operations."""
    audit_path = Path(path)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "mode": mode,
        "sql": sql,
        "dry_run": dry_run,
        "affected_rows": affected_rows,
        "status": status,
        "error": error,
    }
    with audit_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
