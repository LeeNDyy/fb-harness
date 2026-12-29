"""Firebird schema introspection built on `firebird.lib.schema` (reuse-first)."""

from __future__ import annotations

from typing import Any

from firebird.lib.schema import Schema

from fb_harness.config import HarnessSettings
from fb_harness.db import READONLY_TPB, open_connection

VALID_OBJECT_TYPES: tuple[str, ...] = (
    "table",
    "view",
    "procedure",
    "trigger",
    "package",
    "generator",
)

_RDB_OBJECT_TYPE_MAP: dict[int, str] = {
    0: "table",
    1: "view",
    2: "trigger",
    3: "computed_field",
    4: "validation",
    5: "procedure",
    6: "expression_index",
    7: "exception",
    8: "user",
    9: "domain",
    10: "index",
    13: "collation",
    14: "generator",
    15: "function",
    18: "package_header",
    19: "package_body",
}


def _call_bool(obj: Any, attr: str, default: bool = False) -> bool:
    val = getattr(obj, attr, default)
    return bool(val()) if callable(val) else bool(val)


def _is_sys(obj: Any) -> bool:
    if hasattr(obj, "is_sys_object"):
        return _call_bool(obj, "is_sys_object")
    name = getattr(obj, "name", "")
    return isinstance(name, str) and name.upper().startswith(("RDB$", "MON$", "SEC$", "PLG$"))


def _clean_text(val: Any) -> str | None:
    if val is None:
        return None
    text = str(val).strip()
    return text or None


def _get_generators(schema: Schema) -> list[Any]:
    seq = getattr(schema, "generators", None)
    if seq is None:
        seq = getattr(schema, "sequences", [])
    return [g for g in seq if not _is_sys(g)]


def get_db_info(settings: HarnessSettings) -> dict[str, Any]:
    """Return Firebird version, ODS, dialect, default charset, page size, and object counts."""
    with open_connection(settings) as con:
        tm = con.transaction_manager(READONLY_TPB)
        try:
            with tm.cursor() as cur:
                cur.execute(
                    "SELECT RDB$GET_CONTEXT('SYSTEM', 'ENGINE_VERSION'), "
                    "d.MON$ODS_MAJOR, d.MON$ODS_MINOR, d.MON$PAGE_SIZE, d.MON$SQL_DIALECT "
                    "FROM MON$DATABASE d"
                )
                engine_version, ods_major, ods_minor, page_size, sql_dialect = cur.fetchone()

                cur.execute("SELECT TRIM(RDB$CHARACTER_SET_NAME) FROM RDB$DATABASE")
                row = cur.fetchone()
                default_charset = row[0] if row else None
        finally:
            tm.rollback()
            tm.close()

        schema = Schema()
        schema.bind(con)
        try:
            tables = [t for t in schema.tables if not _is_sys(t)]
            views = [v for v in schema.views if not _is_sys(v)]
            standalone_procs = [
                p for p in schema.procedures if not _is_sys(p) and not _call_bool(p, "is_packaged")
            ]
            triggers = [t for t in schema.triggers if not _is_sys(t)]
            packages = [p for p in schema.packages if not _is_sys(p)]
            generators = _get_generators(schema)
        finally:
            schema.close()

    return {
        "ok": True,
        "engine_version": str(engine_version),
        "ods": f"{ods_major}.{ods_minor}",
        "sql_dialect": int(sql_dialect),
        "default_charset": default_charset,
        "page_size": int(page_size),
        "object_counts": {
            "tables": len(tables),
            "views": len(views),
            "procedures": len(standalone_procs),
            "triggers": len(triggers),
            "packages": len(packages),
            "generators": len(generators),
        },
    }


def search_objects(
    settings: HarnessSettings,
    query: str,
    *,
    object_types: list[str] | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Search user database objects by case-insensitive substring in name or RDB$DESCRIPTION."""
    q = (query or "").strip().lower()
    cap = max(1, min(int(limit), 100))

    if object_types:
        requested = {t.strip().lower() for t in object_types if t.strip()}
        invalid = requested - set(VALID_OBJECT_TYPES)
        if invalid:
            return {
                "ok": False,
                "error": (
                    f"Unsupported object_types: {sorted(invalid)}. "
                    f"Allowed: {list(VALID_OBJECT_TYPES)}"
                ),
            }
        types_to_scan = [t for t in VALID_OBJECT_TYPES if t in requested]
    else:
        types_to_scan = list(VALID_OBJECT_TYPES)

    matches: list[dict[str, Any]] = []

    with open_connection(settings) as con:
        schema = Schema()
        schema.bind(con)
        try:
            collections: dict[str, list[Any]] = {
                "table": [t for t in schema.tables if not _is_sys(t)],
                "view": [v for v in schema.views if not _is_sys(v)],
                "procedure": [
                    p
                    for p in schema.procedures
                    if not _is_sys(p) and not _call_bool(p, "is_packaged")
                ],
                "trigger": [t for t in schema.triggers if not _is_sys(t)],
                "package": [p for p in schema.packages if not _is_sys(p)],
                "generator": _get_generators(schema),
            }

            name_matches: list[dict[str, Any]] = []
            desc_matches: list[dict[str, Any]] = []

            for obj_type in types_to_scan:
                for obj in collections[obj_type]:
                    name = str(obj.name)
                    desc = _clean_text(getattr(obj, "description", None))
                    entry = {"name": name, "type": obj_type, "description": desc}
                    if not q or q in name.lower():
                        name_matches.append(entry)
                    elif desc and q in desc.lower():
                        desc_matches.append(entry)

            matches = (name_matches + desc_matches)[:cap]
        finally:
            schema.close()

    return {
        "ok": True,
        "query": query,
        "count": len(matches),
        "objects": matches,
    }


def _find_by_name(collection: Any, name: str) -> Any | None:
    """Match Firebird identifier: exact case-sensitive match first, then case-insensitive."""
    raw = name.strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        quoted = raw[1:-1]
        for obj in collection:
            if not _is_sys(obj) and str(obj.name) == quoted:
                return obj
        return None

    for obj in collection:
        if not _is_sys(obj) and str(obj.name) == raw:
            return obj

    target_upper = raw.upper()
    for obj in collection:
        if not _is_sys(obj) and str(obj.name).upper() == target_upper:
            return obj
    return None


def get_table_schema(settings: HarnessSettings, table_name: str) -> dict[str, Any]:
    """Return complete metadata profile for a table or view using `firebird.lib.schema`."""
    if not table_name or not table_name.strip():
        return {"ok": False, "error": "table_name is required"}

    with open_connection(settings) as con:
        schema = Schema()
        schema.bind(con)
        try:
            tbl = _find_by_name(schema.tables, table_name)
            if tbl is not None:
                columns = [
                    {
                        "name": col.name,
                        "type": col.datatype,
                        "domain": (
                            col.domain.name
                            if _call_bool(col, "is_domain_based") and col.domain
                            else None
                        ),
                        "nullable": _call_bool(col, "is_nullable"),
                        "default_source": (
                            _clean_text(col.default) if _call_bool(col, "has_default") else None
                        ),
                        "computed_source": (
                            _clean_text(col.get_computedby())
                            if _call_bool(col, "is_computed")
                            else None
                        ),
                        "description": _clean_text(col.description),
                    }
                    for col in tbl.columns
                ]

                primary_key = (
                    list(tbl.primary_key.index.segment_names)
                    if tbl.primary_key and tbl.primary_key.index
                    else []
                )

                foreign_keys = []
                for fk in tbl.foreign_keys:
                    partner = fk.partner_constraint
                    foreign_keys.append(
                        {
                            "name": fk.name,
                            "columns": list(fk.index.segment_names) if fk.index else [],
                            "ref_table": partner.table.name if partner and partner.table else None,
                            "ref_columns": (
                                list(partner.index.segment_names)
                                if partner and partner.index
                                else []
                            ),
                            "on_update": fk.update_rule,
                            "on_delete": fk.delete_rule,
                        }
                    )

                indexes = [
                    {
                        "name": idx.name,
                        "columns": (
                            list(idx.segment_names)
                            if not _call_bool(idx, "is_expression")
                            else []
                        ),
                        "unique": _call_bool(idx, "is_unique"),
                        "active": not _call_bool(idx, "is_inactive"),
                        "expression_source": (
                            _clean_text(idx.expression)
                            if _call_bool(idx, "is_expression")
                            else None
                        ),
                        "condition_source": _clean_text(getattr(idx, "condition", None)),
                        "statistics": (
                            round(float(idx.statistics), 8) if idx.statistics is not None else None
                        ),
                    }
                    for idx in tbl.indices
                ]

                triggers = [
                    {
                        "name": trg.name,
                        "event": trg.get_type_as_string(),
                        "active": bool(trg.active),
                        "position": int(trg.sequence),
                    }
                    for trg in tbl.triggers
                    if not _is_sys(trg)
                ]

                return {
                    "ok": True,
                    "name": tbl.name,
                    "object_type": "table",
                    "description": _clean_text(tbl.description),
                    "columns": columns,
                    "primary_key": primary_key,
                    "foreign_keys": foreign_keys,
                    "indexes": indexes,
                    "triggers": triggers,
                }

            view = _find_by_name(schema.views, table_name)
            if view is not None:
                columns = [
                    {
                        "name": col.name,
                        "type": col.datatype,
                        "domain": (
                            col.domain.name
                            if _call_bool(col, "is_domain_based") and col.domain
                            else None
                        ),
                        "nullable": _call_bool(col, "is_nullable"),
                        "default_source": None,
                        "computed_source": None,
                        "description": _clean_text(col.description),
                    }
                    for col in view.columns
                ]
                triggers = [
                    {
                        "name": trg.name,
                        "event": trg.get_type_as_string(),
                        "active": bool(trg.active),
                        "position": int(trg.sequence),
                    }
                    for trg in view.triggers
                    if not _is_sys(trg)
                ]
                return {
                    "ok": True,
                    "name": view.name,
                    "object_type": "view",
                    "description": _clean_text(view.description),
                    "columns": columns,
                    "primary_key": [],
                    "foreign_keys": [],
                    "indexes": [],
                    "triggers": triggers,
                }

            return {"ok": False, "error": f"Table or view `{table_name}` not found"}
        finally:
            schema.close()


def _serialize_proc_params(params: Any) -> list[dict[str, Any]]:
    return [
        {
            "name": p.name,
            "type": p.datatype,
            "nullable": _call_bool(p, "is_nullable"),
            "default_source": _clean_text(p.default) if _call_bool(p, "has_default") else None,
        }
        for p in params
    ]


def get_object_source(
    settings: HarnessSettings,
    object_name: str,
    *,
    object_type: str | None = None,
) -> dict[str, Any]:
    """Return PSQL/SQL source code and signature for procedure, trigger, view, or package."""
    if not object_name or not object_name.strip():
        return {"ok": False, "error": "object_name is required"}

    supported = ("procedure", "trigger", "view", "package")
    if object_type:
        requested_type = object_type.strip().lower()
        if requested_type not in supported:
            return {
                "ok": False,
                "error": f"Unsupported object_type `{object_type}`. Allowed: {list(supported)}",
            }
        search_order = (requested_type,)
    else:
        search_order = supported

    with open_connection(settings) as con:
        schema = Schema()
        schema.bind(con)
        try:
            for kind in search_order:
                if kind == "procedure":
                    proc = _find_by_name(
                        [p for p in schema.procedures if not _call_bool(p, "is_packaged")],
                        object_name,
                    )
                    if proc is not None:
                        proc_type_str = str(proc.proc_type).lower()
                        if "select" in proc_type_str:
                            proc_kind = "selectable"
                        elif "exec" in proc_type_str:
                            proc_kind = "executable"
                        else:
                            src_up = (proc.source or "").upper()
                            proc_kind = "selectable" if "SUSPEND" in src_up else "executable"
                        return {
                            "ok": True,
                            "name": proc.name,
                            "type": "procedure",
                            "procedure_type": proc_kind,
                            "input_params": _serialize_proc_params(proc.input_params),
                            "output_params": _serialize_proc_params(proc.output_params),
                            "source": _clean_text(proc.source),
                            "description": _clean_text(proc.description),
                        }

                elif kind == "trigger":
                    trg = _find_by_name(schema.triggers, object_name)
                    if trg is not None:
                        return {
                            "ok": True,
                            "name": trg.name,
                            "type": "trigger",
                            "table": trg.relation.name if trg.relation else None,
                            "event": trg.get_type_as_string(),
                            "active": bool(trg.active),
                            "position": int(trg.sequence),
                            "source": _clean_text(trg.source),
                            "description": _clean_text(trg.description),
                        }

                elif kind == "view":
                    view = _find_by_name(schema.views, object_name)
                    if view is not None:
                        return {
                            "ok": True,
                            "name": view.name,
                            "type": "view",
                            "columns": [c.name for c in view.columns],
                            "source": _clean_text(view.sql),
                            "description": _clean_text(view.description),
                        }

                elif kind == "package":
                    pkg = _find_by_name(schema.packages, object_name)
                    if pkg is not None:
                        return {
                            "ok": True,
                            "name": pkg.name,
                            "type": "package",
                            "header_source": _clean_text(pkg.header),
                            "body_source": _clean_text(pkg.body),
                            "procedures": [p.name for p in pkg.procedures],
                            "functions": [f.name for f in pkg.functions],
                            "description": _clean_text(pkg.description),
                        }

            return {"ok": False, "error": f"Object `{object_name}` not found"}
        finally:
            schema.close()


def get_dependencies(settings: HarnessSettings, object_name: str) -> dict[str, Any]:
    """Return bidirectional dependency graph (`depends_on`, `depended_by`) from RDB$DEPENDENCIES."""
    if not object_name or not object_name.strip():
        return {"ok": False, "error": "object_name is required"}

    raw = object_name.strip()
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        candidates = [raw[1:-1]]
    elif raw != raw.upper():
        candidates = [raw, raw.upper()]
    else:
        candidates = [raw]

    target = candidates[0]

    with open_connection(settings) as con:
        tm = con.transaction_manager(READONLY_TPB)
        try:
            with tm.cursor() as cur:
                # Resolve exact case-sensitive match against system catalogs first
                if len(candidates) > 1:
                    cur.execute(
                        """
                        SELECT FIRST 1 1 FROM (
                            SELECT TRIM(RDB$RELATION_NAME) AS OBJ FROM RDB$RELATIONS
                            UNION ALL
                            SELECT TRIM(RDB$PROCEDURE_NAME) FROM RDB$PROCEDURES
                            UNION ALL
                            SELECT TRIM(RDB$TRIGGER_NAME) FROM RDB$TRIGGERS
                            UNION ALL
                            SELECT TRIM(RDB$PACKAGE_NAME) FROM RDB$PACKAGES
                            UNION ALL
                            SELECT TRIM(RDB$GENERATOR_NAME) FROM RDB$GENERATORS
                            UNION ALL
                            SELECT TRIM(RDB$EXCEPTION_NAME) FROM RDB$EXCEPTIONS
                        )
                        WHERE OBJ = CAST(? AS VARCHAR(63))
                        """,
                        (candidates[0],),
                    )
                    if cur.fetchone() is None:
                        target = candidates[1]

                cur.execute(
                    """
                    SELECT DISTINCT
                        TRIM(RDB$DEPENDED_ON_NAME),
                        RDB$DEPENDED_ON_TYPE,
                        TRIM(RDB$FIELD_NAME)
                    FROM RDB$DEPENDENCIES
                    WHERE TRIM(RDB$DEPENDENT_NAME) = CAST(? AS VARCHAR(63))
                    ORDER BY 1, 3
                    """,
                    (target,),
                )
                depends_on_map: dict[tuple[str, str], list[str]] = {}
                for dep_name, dep_type, field_name in cur.fetchall():
                    key = (dep_name, _RDB_OBJECT_TYPE_MAP.get(int(dep_type), f"type_{dep_type}"))
                    fields = depends_on_map.setdefault(key, [])
                    if field_name and field_name not in fields:
                        fields.append(field_name)

                cur.execute(
                    """
                    SELECT DISTINCT
                        TRIM(RDB$DEPENDENT_NAME),
                        RDB$DEPENDENT_TYPE,
                        TRIM(RDB$FIELD_NAME)
                    FROM RDB$DEPENDENCIES
                    WHERE TRIM(RDB$DEPENDED_ON_NAME) = CAST(? AS VARCHAR(63))
                    ORDER BY 1, 3
                    """,
                    (target,),
                )
                depended_by_map: dict[tuple[str, str], list[str]] = {}
                for dep_name, dep_type, field_name in cur.fetchall():
                    key = (dep_name, _RDB_OBJECT_TYPE_MAP.get(int(dep_type), f"type_{dep_type}"))
                    fields = depended_by_map.setdefault(key, [])
                    if field_name and field_name not in fields:
                        fields.append(field_name)
        finally:
            tm.rollback()
            tm.close()

    depends_on = [
        {"name": name, "type": obj_type, "fields": fields}
        for (name, obj_type), fields in depends_on_map.items()
    ]
    depended_by = [
        {"name": name, "type": obj_type, "fields": fields}
        for (name, obj_type), fields in depended_by_map.items()
    ]

    return {
        "ok": True,
        "object_name": target,
        "depends_on": depends_on,
        "depended_by": depended_by,
    }
