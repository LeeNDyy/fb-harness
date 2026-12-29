"""Full CLI mirror for firebird-agent-harness (`fb-harness`).

Every MCP tool has a 1-to-1 CLI command supporting `--json`, allowing any CLI agent
(including RedCode, Codex, Claude Code, and CI hooks) to operate with or without MCP.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
from rich.console import Console
from rich.table import Table

from fb_harness import __version__
from fb_harness.config import AccessMode, HarnessSettings
from fb_harness.db import (
    apply_sql,
    get_health_snapshot,
    sample_query,
    validate_and_explain,
)
from fb_harness.installer import (
    HarnessProfile,
    InstallScope,
    InstallTarget,
    default_profile_for_target,
    install_harness,
    uninstall_harness,
)
from fb_harness.linter import lint_sql_dicts
from fb_harness.metadata import (
    get_db_info,
    get_dependencies,
    get_object_source,
    get_table_schema,
    search_objects,
)

app = typer.Typer(
    name="fb-harness",
    help="Firebird Agent Harness — safe MCP/CLI tools, dialect skills, and evals for Firebird 5.0.",
    no_args_is_help=True,
)
console = Console()


def _emit_json(payload: Any) -> None:
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


def _read_sql_input(source: str) -> str:
    """Load SQL from `-` (stdin), an existing file path, or inline SQL text."""
    if source == "-":
        return sys.stdin.read()
    is_file = False
    if "\n" not in source:
        try:
            is_file = Path(source).is_file()
        except OSError:
            is_file = False
    if is_file:
        return Path(source).read_text(encoding="utf-8")
    if "\n" not in source and source.lower().endswith(".sql") and " " not in source.strip():
        raise typer.BadParameter(f"SQL file not found: {source}")
    return source


def _load_eval_module(module_name: str):
    """Import `evals.<module_name>` whether running from repo root or editable install."""
    import importlib

    full_name = f"evals.{module_name}"
    try:
        return importlib.import_module(full_name)
    except ModuleNotFoundError:
        candidates = [
            Path.cwd() / "evals" / f"{module_name}.py",
            Path(__file__).resolve().parents[2] / "evals" / f"{module_name}.py",
        ]
        for path in candidates:
            if path.is_file():
                repo_root = str(path.parents[1])
                if repo_root not in sys.path:
                    sys.path.insert(0, repo_root)
                importlib.invalidate_caches()
                return importlib.import_module(full_name)
        raise typer.BadParameter(
            f"Could not locate `evals/{module_name}.py`. Run from the repository root."
        ) from None


def _load_seed_module():
    """Import `evals.seed_db` whether running from repo root or editable install."""
    return _load_eval_module("seed_db")


def _is_system_object(obj: object) -> bool:
    """Safely check whether a firebird.lib.schema object is a system object."""
    for attr in ("is_sys_object", "is_sys"):
        flag = getattr(obj, attr, None)
        if flag is not None:
            return bool(flag()) if callable(flag) else bool(flag)
    name = getattr(obj, "name", "")
    sys_prefixes = ("RDB$", "MON$", "SEC$", "PLG$", "SQL$")
    return isinstance(name, str) and name.upper().startswith(sys_prefixes)


def _settings_with_mode(access_mode: AccessMode | None) -> HarnessSettings:
    settings = HarnessSettings()
    if access_mode is not None:
        return settings.model_copy(update={"access_mode": access_mode})
    return settings


@app.command()
def version() -> None:
    """Show fb-harness package version."""
    typer.echo(f"fb-harness {__version__}")


# ------------------------------------------------------------------------------
# Installer commands: init / uninstall
# ------------------------------------------------------------------------------
@app.command()
def init(
    target_arg: Annotated[
        InstallTarget | None,
        typer.Argument(
            help="Agent target: redcode, claude, codex, grok, or all (default: all).",
        ),
    ] = None,
    target: Annotated[
        InstallTarget | None,
        typer.Option(
            "--target",
            "-t",
            help="Agent target (alias for positional argument).",
        ),
    ] = None,
    scope: Annotated[
        InstallScope,
        typer.Option("--scope", "-s", help="Install scope: project (default) or user."),
    ] = InstallScope.PROJECT,
    global_scope: Annotated[
        bool,
        typer.Option("--global", "-g", help="Shortcut for `--scope user`."),
    ] = False,
    profile: Annotated[
        HarnessProfile | None,
        typer.Option(
            "--profile",
            "-p",
            help="Override profile: minimal or guided (auto-selected per target if omitted).",
        ),
    ] = None,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-n", help="Preview changes without modifying any files."),
    ] = False,
    force: Annotated[
        bool,
        typer.Option("--force", "-f", help="Overwrite modified managed skills/commands."),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON report."),
    ] = False,
) -> None:
    """Non-destructively install Firebird skills, AGENTS.md block, and MCP config."""
    resolved_target = target or target_arg or InstallTarget.ALL
    resolved_scope = InstallScope.USER if global_scope else scope
    resolved_profile = profile or default_profile_for_target(resolved_target)
    report = install_harness(
        target=resolved_target,
        scope=resolved_scope,
        profile=resolved_profile,
        dry_run=dry_run,
        force=force,
    )
    if as_json:
        _emit_json(report.to_dict())
        return

    mode_tag = " [DRY-RUN]" if dry_run else ""
    console.print(
        f"[bold green]fb-harness init[/bold green]{mode_tag} "
        f"(target=[cyan]{resolved_target.value}[/cyan], scope=[cyan]{resolved_scope.value}[/cyan], "
        f"profile=[cyan]{resolved_profile.value}[/cyan])"
    )
    for act in report.actions:
        console.print(f"  [{act.action:6}] ({act.category}) {act.path} — {act.detail}")
    for warn in report.warnings:
        console.print(f"[yellow]Warning:[/yellow] {warn}")
    for hint in report.hints:
        console.print(f"[cyan]Hint:[/cyan] {hint}")


@app.command()
def uninstall(
    target_arg: Annotated[
        InstallTarget | None,
        typer.Argument(
            help="Agent target: redcode, claude, codex, grok, or all (default: all).",
        ),
    ] = None,
    target: Annotated[
        InstallTarget | None,
        typer.Option(
            "--target",
            "-t",
            help="Agent target (alias for positional argument).",
        ),
    ] = None,
    scope: Annotated[
        InstallScope,
        typer.Option("--scope", "-s", help="Uninstall scope: project (default) or user."),
    ] = InstallScope.PROJECT,
    global_scope: Annotated[
        bool,
        typer.Option("--global", "-g", help="Shortcut for `--scope user`."),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", "-n", help="Preview removals without modifying any files."),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON report."),
    ] = False,
) -> None:
    """Cleanly remove ONLY `fb-harness` skills, marker blocks, and MCP server entries."""
    resolved_target = target or target_arg or InstallTarget.ALL
    resolved_scope = InstallScope.USER if global_scope else scope
    report = uninstall_harness(target=resolved_target, scope=resolved_scope, dry_run=dry_run)
    if as_json:
        _emit_json(report.to_dict())
        return

    mode_tag = " [DRY-RUN]" if dry_run else ""
    console.print(
        f"[bold green]fb-harness uninstall[/bold green]{mode_tag} "
        f"(target=[cyan]{resolved_target.value}[/cyan], scope=[cyan]{resolved_scope.value}[/cyan])"
    )
    if not report.actions:
        console.print("  Nothing to remove.")
    for act in report.actions:
        console.print(f"  [{act.action:6}] ({act.category}) {act.path} — {act.detail}")
    for hint in report.hints:
        console.print(f"[cyan]Hint:[/cyan] {hint}")


# ------------------------------------------------------------------------------
# MCP server runner
# ------------------------------------------------------------------------------
@app.command()
def mcp(
    access_mode: Annotated[
        AccessMode | None,
        typer.Option("--access-mode", help="Override FB_ACCESS_MODE (restricted | dev | write)."),
    ] = None,
    transport: Annotated[
        Literal["stdio", "http", "streamable-http"],
        typer.Option("--transport", help="MCP transport: stdio (default) or http."),
    ] = "stdio",
    host: Annotated[
        str,
        typer.Option("--host", help="Bind host for HTTP transport."),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option("--port", min=1, max=65535, help="Bind port for HTTP transport."),
    ] = 8000,
) -> None:
    """Start the `firebird-harness` MCP server (`stdio` or `streamable-http`)."""
    from fb_harness.mcp_server import run_mcp_server

    settings = _settings_with_mode(access_mode)
    run_mcp_server(settings, transport=transport, host=host, port=port)


# ------------------------------------------------------------------------------
# 9 CLI mirror commands matching the 8+1 MCP tools
# ------------------------------------------------------------------------------
@app.command()
def info(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Show Firebird version, ODS, dialect, charset, and object counts (`fb_get_db_info`)."""
    res = get_db_info(HarnessSettings())
    if as_json:
        _emit_json(res)
        return
    console.print(
        f"[bold green]Firebird {res['engine_version']}[/bold green] "
        f"(ODS {res['ods']}, dialect {res['sql_dialect']}, "
        f"charset {res['default_charset']}, page_size {res['page_size']})"
    )
    counts = res["object_counts"]
    console.print("Objects: " + ", ".join(f"{k}={v}" for k, v in counts.items()))


@app.command()
def search(
    query: Annotated[str, typer.Argument(help="Substring to search in object name/description.")],
    object_type: Annotated[
        list[str] | None,
        typer.Option(
            "--type",
            help="Filter by type (table, view, procedure, trigger, package, generator).",
        ),
    ] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Search database objects by name or RDB$DESCRIPTION (`fb_search_objects`)."""
    res = search_objects(HarnessSettings(), query, object_types=object_type, limit=limit)
    if as_json:
        _emit_json(res)
        if not res.get("ok"):
            raise typer.Exit(code=1)
        return
    if not res.get("ok"):
        console.print(f"[bold red]Error:[/bold red] {res.get('error')}")
        raise typer.Exit(code=1)
    table = Table(title=f"Search results for `{query}` ({res['count']})")
    table.add_column("Type", style="magenta")
    table.add_column("Name", style="cyan")
    table.add_column("Description")
    for obj in res["objects"]:
        table.add_row(obj["type"], obj["name"], obj["description"] or "")
    console.print(table)


@app.command()
def schema(
    table_name: Annotated[str, typer.Argument(help="Table or view name to inspect.")],
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Inspect columns, keys, indexes (`RDB$STATISTICS`), and triggers (`fb_get_table_schema`)."""
    res = get_table_schema(HarnessSettings(), table_name)
    if as_json:
        _emit_json(res)
        if not res.get("ok"):
            raise typer.Exit(code=1)
        return
    if not res.get("ok"):
        console.print(f"[bold red]Error:[/bold red] {res.get('error')}")
        raise typer.Exit(code=1)
    console.print(f"[bold cyan]{res['name']}[/bold cyan] ({res['object_type']})")
    if res.get("description"):
        console.print(f"  {res['description']}")
    col_tbl = Table(title="Columns")
    col_tbl.add_column("Name", style="cyan")
    col_tbl.add_column("Type", style="green")
    col_tbl.add_column("Domain")
    col_tbl.add_column("Null")
    col_tbl.add_column("Description")
    for col in res["columns"]:
        col_tbl.add_row(
            col["name"],
            col["type"],
            col["domain"] or "",
            "YES" if col["nullable"] else "NO",
            col["description"] or "",
        )
    console.print(col_tbl)
    if res["indexes"]:
        idx_tbl = Table(title="Indexes")
        idx_tbl.add_column("Name", style="cyan")
        idx_tbl.add_column("Columns / Expr")
        idx_tbl.add_column("Unique")
        idx_tbl.add_column("Selectivity")
        for idx in res["indexes"]:
            expr = idx["expression_source"] or ", ".join(idx["columns"])
            if idx.get("condition_source"):
                expr = f"{expr} WHERE {idx['condition_source']}"
            idx_tbl.add_row(
                idx["name"],
                expr,
                "YES" if idx["unique"] else "NO",
                str(idx["statistics"]) if idx["statistics"] is not None else "",
            )
        console.print(idx_tbl)


@app.command()
def source(
    object_name: Annotated[str, typer.Argument(help="Procedure, trigger, view, or package name.")],
    object_type: Annotated[
        str | None,
        typer.Option("--type", help="Explicit type: procedure, trigger, view, or package."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Fetch source code and signature of a PSQL/SQL object (`fb_get_object_source`)."""
    res = get_object_source(HarnessSettings(), object_name, object_type=object_type)
    if as_json:
        _emit_json(res)
        if not res.get("ok"):
            raise typer.Exit(code=1)
        return
    if not res.get("ok"):
        console.print(f"[bold red]Error:[/bold red] {res.get('error')}")
        raise typer.Exit(code=1)
    console.print(f"[bold cyan]{res['name']}[/bold cyan] ({res['type']})")
    if res["type"] == "package":
        console.print("[bold]-- HEADER --[/bold]")
        typer.echo(res.get("header_source") or "")
        console.print("[bold]-- BODY --[/bold]")
        typer.echo(res.get("body_source") or "")
    else:
        typer.echo(res.get("source") or "")


@app.command()
def deps(
    object_name: Annotated[str, typer.Argument(help="Database object name.")],
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Show bidirectional `RDB$DEPENDENCIES` graph (`fb_get_dependencies`)."""
    res = get_dependencies(HarnessSettings(), object_name)
    if as_json:
        _emit_json(res)
        return
    console.print(f"[bold cyan]{res['object_name']}[/bold cyan]")
    console.print(f"  depends_on ({len(res['depends_on'])}):")
    for item in res["depends_on"]:
        fields = f" ({', '.join(item['fields'])})" if item["fields"] else ""
        console.print(f"    - [{item['type']}] {item['name']}{fields}")
    console.print(f"  depended_by ({len(res['depended_by'])}):")
    for item in res["depended_by"]:
        fields = f" ({', '.join(item['fields'])})" if item["fields"] else ""
        console.print(f"    - [{item['type']}] {item['name']}{fields}")


@app.command()
def check(
    sql_source: Annotated[
        str,
        typer.Argument(help="Path to `.sql` file, `-` for stdin, or inline SQL."),
    ],
    no_db: Annotated[
        bool,
        typer.Option("--no-db", help="Run static linter only without connecting to Firebird."),
    ] = False,
    fail_on_natural: Annotated[
        bool,
        typer.Option(
            "--fail-on-natural",
            help="Return exit code 1 if any NATURAL scan is detected.",
        ),
    ] = False,
    access_mode: Annotated[
        AccessMode | None,
        typer.Option("--access-mode", help="Override FB_ACCESS_MODE (restricted | dev | write)."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Lint + PREPARE/EXPLAIN SQL/PSQL (`fb_validate_and_explain`; exit code 0/1 for hooks/CI)."""
    sql = _read_sql_input(sql_source)

    if no_db:
        lint_warnings = lint_sql_dicts(sql)
        has_lint_errors = any(w["severity"] == "error" for w in lint_warnings)
        payload: dict[str, Any] = {
            "ok": not has_lint_errors,
            "mode": "lint_only",
            "lint_warnings": lint_warnings,
        }
        if as_json:
            _emit_json(payload)
        else:
            for w in lint_warnings:
                color = "red" if w["severity"] == "error" else "yellow"
                console.print(
                    f"[{color}][{w['code']} {w['severity']}][/{color}] "
                    f"{w['message']} -> {w['suggestion']}"
                )
            if not lint_warnings:
                console.print("[bold green]OK[/bold green] No static lint issues found.")
        if has_lint_errors:
            raise typer.Exit(code=1)
        return

    settings = _settings_with_mode(access_mode)
    res = validate_and_explain(sql, settings)
    has_lint_errors = any(w["severity"] == "error" for w in res.get("lint_warnings", []))
    has_natural = any(w.get("type") == "natural_scan" for w in res.get("warnings", []))
    failed = (not res.get("ok")) or has_lint_errors or (fail_on_natural and has_natural)

    if as_json:
        _emit_json({**res, "check_passed": not failed})
    else:
        for w in res.get("lint_warnings", []):
            color = "red" if w["severity"] == "error" else "yellow"
            console.print(
                f"[{color}][{w['code']} {w['severity']}][/{color}] "
                f"{w['message']} -> {w['suggestion']}"
            )
        if res.get("ok"):
            console.print("[bold green]PREPARE OK[/bold green]")
            if res.get("plan"):
                console.print(f"[cyan]PLAN:[/cyan] {res['plan']}")
            if res.get("explained_plan"):
                console.print("[cyan]EXPLAINED PLAN:[/cyan]")
                typer.echo(res["explained_plan"])
            for w in res.get("warnings", []):
                console.print(f"[yellow]Plan warning:[/yellow] {w['message']}")
        else:
            err = res.get("error") or {}
            console.print(f"[bold red]PREPARE FAILED:[/bold red] {err.get('message')}")
            if err.get("hint"):
                console.print(f"[cyan]Hint:[/cyan] {err['hint']}")

    if failed:
        raise typer.Exit(code=1)


@app.command()
def sample(
    sql: Annotated[str, typer.Argument(help="Read-only SELECT query to sample.")],
    limit: Annotated[int, typer.Option("--limit", min=1, max=50)] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Run safe read-only SELECT with PII masking and MON$ I/O stats (`fb_sample_query`)."""
    res = sample_query(sql, HarnessSettings(), limit=limit)
    if as_json:
        _emit_json(res)
        if not res.get("ok"):
            raise typer.Exit(code=1)
        return
    if not res.get("ok"):
        console.print(f"[bold red]Error:[/bold red] {res.get('error')}")
        raise typer.Exit(code=1)

    tbl = Table(title=f"Sample ({res['row_count']} rows, {res['execution_ms']} ms)")
    for col in res["columns"]:
        tbl.add_column(col)
    for row in res["rows"]:
        tbl.add_row(*["" if v is None else str(v) for v in row])
    console.print(tbl)
    if res.get("masked_columns"):
        console.print(f"[yellow]Masked columns:[/yellow] {', '.join(res['masked_columns'])}")
    if res.get("io_stats"):
        io = res["io_stats"]
        console.print(
            f"MON$ I/O: fetches={io['page_fetches']}, reads={io['page_reads']}, "
            f"idx_reads={io['idx_reads']}, seq_reads={io['seq_reads']}"
        )


@app.command()
def health(
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Show Firebird MON$ health snapshot (`fb_get_health_snapshot`)."""
    res = get_health_snapshot(HarnessSettings())
    if as_json:
        _emit_json(res)
        return
    tx = res["transactions"]
    att = res["attachments"]
    console.print(
        f"[bold green]Health OK[/bold green] | "
        f"OIT={tx['oldest_transaction']} OAT={tx['oldest_active']} "
        f"OST={tx['oldest_snapshot']} NEXT={tx['next_transaction']} "
        f"gap={tx['oat_oit_gap']} | attachments={att['active']}/{att['total']}"
    )
    for warn in res.get("warnings", []):
        console.print(f"[yellow]Warning:[/yellow] {warn}")


@app.command()
def apply(
    sql_source: Annotated[
        str,
        typer.Argument(help="Path to `.sql` file, `-` for stdin, or inline SQL."),
    ],
    confirm: Annotated[
        str | None,
        typer.Option("--confirm", help="Confirmation token obtained from a dry-run apply."),
    ] = None,
    access_mode: Annotated[
        AccessMode | None,
        typer.Option(
            "--access-mode",
            help="Set `--access-mode write` (also requires FB_ALLOW_WRITE=true).",
        ),
    ] = None,
    allow_unfiltered_dml: Annotated[
        bool,
        typer.Option(
            "--allow-unfiltered-dml",
            help="Explicitly allow UPDATE/DELETE without WHERE.",
        ),
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON output.")] = False,
) -> None:
    """Two-phase write tool (`fb_apply_sql`): dry-run by default; commits only with `--confirm`."""
    sql = _read_sql_input(sql_source)
    settings = _settings_with_mode(access_mode)
    is_dry_run = confirm is None
    res = apply_sql(
        sql,
        settings,
        dry_run=is_dry_run,
        confirm_token=confirm,
        allow_unfiltered_dml=allow_unfiltered_dml,
    )
    if as_json:
        _emit_json(res)
    elif res.get("ok"):
        if res.get("dry_run"):
            console.print(
                f"[bold yellow]DRY-RUN OK[/bold yellow] | "
                f"confirm_token=[bold cyan]{res['confirm_token']}[/bold cyan]"
            )
            console.print("Re-run with `--confirm <token>` within 5 minutes to commit.")
        else:
            console.print(
                f"[bold green]COMMITTED[/bold green] | "
                f"affected_rows={res['affected_rows']} ({res['execution_ms']} ms)"
            )
            if res.get("audit_warning"):
                console.print(f"[bold yellow]Warning:[/bold yellow] {res['audit_warning']}")
    else:
        console.print(f"[bold red]FAILED:[/bold red] {res.get('error')}")

    if not res.get("ok"):
        raise typer.Exit(code=1)


# ------------------------------------------------------------------------------
# Eval stand bootstrap & Stage 1 smoke
# ------------------------------------------------------------------------------
@app.command()
def seed(
    reset: Annotated[
        bool,
        typer.Option("--reset", help="Drop and recreate the target database before seeding."),
    ] = False,
    orders: Annotated[
        int,
        typer.Option("--orders", min=100, help="Number of DOC_ORDERS rows to generate."),
    ] = 20_000,
    seed_value: Annotated[
        int,
        typer.Option("--seed", help="Deterministic PRNG seed."),
    ] = 42,
    schema_file: Annotated[
        Path | None,
        typer.Option("--schema-file", help="Optional custom path to schema.sql."),
    ] = None,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON summary."),
    ] = False,
) -> None:
    """Create schema and deterministically seed the mini-ERP Firebird 5.0 database."""
    seed_db = _load_seed_module()
    settings = HarnessSettings()
    summary = seed_db.seed_database(
        settings=settings,
        reset=reset,
        num_orders=orders,
        rng_seed=seed_value,
        schema_path=schema_file,
    )

    if as_json:
        _emit_json(summary)
        return

    status_label = "already seeded" if summary["skipped"] else "seeded"
    console.print(
        f"[bold green]OK[/bold green] Database {status_label}: "
        f"[cyan]{summary['dsn']}[/cyan] in [bold]{summary['elapsed_sec']:.2f}s[/bold]"
    )

    table = Table(title="Mini-ERP Table Row Counts")
    table.add_column("Table", style="cyan")
    table.add_column("Rows", justify="right", style="green")
    for tbl, cnt in summary["row_counts"].items():
        table.add_row(tbl, f"{cnt:,}")
    console.print(table)
    console.print(
        f"Total rows: [bold]{summary['total_rows']:,}[/bold] | "
        f"Indexes updated: [bold]{summary['indexes_updated']}[/bold]"
    )
    if summary["skipped"]:
        console.print("[yellow]Tip: pass `--reset` to drop and rebuild from scratch.[/yellow]")


@app.command()
def smoke(
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Emit machine-readable JSON report."),
    ] = False,
) -> None:
    """Verify Firebird 5.0 connectivity via firebird-driver and metadata via firebird-lib."""
    from firebird.driver import connect
    from firebird.lib.schema import Schema

    settings = HarnessSettings()
    client_lib = settings.configure_client_library()

    with connect(
        settings.dsn,
        user=settings.firebird_user,
        password=settings.firebird_password,
        charset=settings.firebird_charset,
    ) as con:
        with con.cursor() as cur:
            cur.execute(
                "SELECT rdb$get_context('SYSTEM', 'ENGINE_VERSION'), "
                "d.mon$ods_major, d.mon$ods_minor, d.mon$page_size, d.mon$sql_dialect "
                "FROM mon$database d"
            )
            engine_version, ods_major, ods_minor, page_size, sql_dialect = cur.fetchone()

        schema_obj = Schema()
        schema_obj.bind(con)
        try:
            user_tables = [t.name for t in schema_obj.tables if not _is_system_object(t)]
            user_views = [v.name for v in schema_obj.views if not _is_system_object(v)]
            user_procs = [p.name for p in schema_obj.procedures if not _is_system_object(p)]
            user_triggers = [t.name for t in schema_obj.triggers if not _is_system_object(t)]
            user_packages = [p.name for p in schema_obj.packages if not _is_system_object(p)]
            user_domains = [d.name for d in schema_obj.domains if not _is_system_object(d)]
            gen_attr = getattr(schema_obj, "generators", None)
            if gen_attr is None:
                gen_attr = getattr(schema_obj, "sequences", [])
            user_generators = [g.name for g in gen_attr if not _is_system_object(g)]
        finally:
            schema_obj.close()

    report = {
        "ok": True,
        "dsn": settings.dsn,
        "client_library": client_lib or "system-default",
        "engine_version": engine_version,
        "ods": f"{ods_major}.{ods_minor}",
        "page_size": page_size,
        "sql_dialect": sql_dialect,
        "counts": {
            "tables": len(user_tables),
            "views": len(user_views),
            "procedures": len(user_procs),
            "triggers": len(user_triggers),
            "packages": len(user_packages),
            "domains": len(user_domains),
            "generators": len(user_generators),
        },
    }

    if as_json:
        _emit_json(report)
        return

    console.print(
        f"[bold green]Connected[/bold green] to Firebird [bold]{engine_version}[/bold] "
        f"(ODS {report['ods']}, dialect {sql_dialect}, page_size {page_size})"
    )
    console.print(f"DSN: [cyan]{settings.dsn}[/cyan] | libfbclient: {report['client_library']}")
    console.print(
        "Metadata (firebird.lib.schema): "
        + ", ".join(f"{k}={v}" for k, v in report["counts"].items())
    )


@app.command(name="eval")
def run_eval(
    mode: Annotated[
        Literal["baseline", "skills", "minimal", "guided", "reference"],
        typer.Option(
            "--mode",
            help="Eval mode: baseline, skills, minimal, guided, or reference (oracle self-check).",
        ),
    ] = "reference",
    model: Annotated[
        str,
        typer.Option("--model", help="LLM model name (e.g. Qwen/Qwen3.8-27B-FP8)."),
    ] = "reference-oracle",
    base_url: Annotated[
        str | None,
        typer.Option("--base-url", help="OpenAI-compatible API base URL."),
    ] = None,
    api_key: Annotated[
        str | None,
        typer.Option("--api-key", help="API key (or set EVAL_LLM_API_KEY / OPENAI_API_KEY)."),
    ] = None,
    max_turns: Annotated[
        int,
        typer.Option("--max-turns", min=1, max=25, help="Max tool-calling turns per task."),
    ] = 10,
    limit: Annotated[
        int | None,
        typer.Option("--limit", min=1, help="Optionally run only the first N tasks."),
    ] = None,
    no_save: Annotated[
        bool,
        typer.Option("--no-save", help="Do not write JSON results into evals/results/."),
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Emit JSON summary.")] = False,
) -> None:
    """Run the `pydantic-evals` benchmark suite against Firebird 5.0."""
    runner_mod = _load_eval_module("runner")
    payload = runner_mod.run_eval_suite(
        mode=runner_mod.EvalMode(mode),
        model=model,
        base_url=base_url,
        api_key=api_key,
        max_turns=max_turns,
        limit=limit,
        save_results=not no_save,
        settings=HarnessSettings(),
    )
    if as_json:
        _emit_json(payload)
        return

    s = payload["summary"]
    console.print(
        f"[bold green]Eval complete[/bold green] | model=[cyan]{model}[/cyan] "
        f"mode=[cyan]{mode}[/cyan] tasks={payload['task_count']}"
    )
    console.print(
        f"PREPARE={s['prepare_pass_rate']}% | Exact={s['exact_result_rate']}% | "
        f"GoodPlan={s['good_plan_rate']}% | LintClean={s['lint_clean_rate']}% | "
        f"IOEff={s['avg_io_efficiency']}"
    )
    if payload.get("result_file"):
        console.print(f"Saved: [cyan]{payload['result_file']}[/cyan]")


@app.command()
def report(
    results_dir: Annotated[
        Path | None,
        typer.Option("--results-dir", help="Directory containing eval result JSON files."),
    ] = None,
    output: Annotated[
        Path | None,
        typer.Option("--output", help="Optional Markdown file path to write the report."),
    ] = None,
) -> None:
    """Generate a Markdown comparison table from `evals/results/*.json`."""
    report_mod = _load_eval_module("report")
    md = report_mod.generate_report(results_dir=results_dir, output_path=output)
    typer.echo(md)


if __name__ == "__main__":
    app()
