"""Non-destructive, idempotent installer (`init` / `uninstall`) for firebird-agent-harness.

Strict safety guarantees:
  1. Skills isolation: creates/updates/removes ONLY `firebird-*` directories.
     Never reads, modifies, or deletes any other user skill folder.
  2. Marker-scoped AGENTS.md / CLAUDE.md edits: updates ONLY content inside
     `<!-- fb-harness:start ... --> ... <!-- fb-harness:end -->` markers.
  3. Safe JSON & TOML MCP config merges (using `tomlkit` for TOML comment preservation)
     updating ONLY the `firebird-harness` key, always creating `<file>.fb-harness.bak`
     before modifying an existing config file.
  4. Full `--dry-run` preview without touching the filesystem.
"""

from __future__ import annotations

import hashlib
import importlib.resources
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import tomlkit

MARKER_RE = re.compile(
    r"<!--\s*fb-harness:start(?:\s+[^>]*)?\s*-->.*?<!--\s*fb-harness:end\s*-->",
    re.DOTALL,
)

SKILL_PREFIX = "firebird-"
MANAGED_SKILL_MARKER = ".fb-harness-managed"
MANAGED_SKILL_NAMES: frozenset[str] = frozenset(
    {
        "firebird-workflow",
        "firebird-sql-dialect",
        "firebird-psql-patterns",
        "firebird-performance",
        "firebird-domain-glossary-template",
    }
)
MCP_SERVER_KEY = "firebird-harness"

MANAGED_REDCODE_COMMANDS: dict[str, str] = {
    "fb-check.md": (
        "---\n"
        "description: Validate Firebird SQL/PSQL via static linter and PREPARE/EXPLAIN PLAN\n"
        "---\n"
        "Validate the SQL/PSQL statement or file `$ARGUMENTS` against Firebird 5.0.\n"
        "Run `fb-harness check $ARGUMENTS --json` (or `fb_validate_and_explain` via MCP) "
        "and fix any dialect errors or unintended `NATURAL` table scans.\n"
    ),
    "fb-health.md": (
        "---\n"
        "description: Show Firebird MON$ health snapshot (OIT/OAT gap, active sessions)\n"
        "---\n"
        "Analyze the current Firebird database health snapshot below and highlight any "
        "OIT/OAT garbage-collection lag or long-running transactions:\n\n"
        "```json\n"
        "!`fb-harness health --json`\n"
        "```\n"
    ),
    "fb-explain.md": (
        "---\n"
        "description: Inspect Firebird EXPLAIN PLAN and suggest index/query optimizations\n"
        "---\n"
        "Inspect the execution plan for `$ARGUMENTS` using `fb_validate_and_explain` "
        "(or `fb-harness check`) and `fb_get_table_schema` (check `RDB$STATISTICS` and "
        "composite/expression/partial indexes). Propose an index-friendly rewrite.\n"
    ),
}

ENV_EXAMPLE_TEMPLATE = (
    "# Firebird connection (compatible with rdb-mcp-server / Red Database)\n"
    "FIREBIRD_HOST=127.0.0.1\n"
    "FIREBIRD_PORT=3050\n"
    "FIREBIRD_DATABASE=/var/lib/firebird/data/erp_eval.fdb\n"
    "FIREBIRD_USER=SYSDBA\n"
    "FIREBIRD_PASSWORD=masterkey\n"
    "FB_CLIENT_LIBRARY=\n"
    "FB_ACCESS_MODE=restricted\n"
    "FB_ALLOW_WRITE=false\n"
)


class InstallTarget(StrEnum):
    CODEX = "codex"
    CLAUDE = "claude"
    GROK = "grok"
    REDCODE = "redcode"
    ALL = "all"


class InstallScope(StrEnum):
    PROJECT = "project"
    USER = "user"


class HarnessProfile(StrEnum):
    MINIMAL = "minimal"
    GUIDED = "guided"


def default_profile_for_target(target: InstallTarget) -> HarnessProfile:
    """Choose smart default profile: `guided` for RedCode/all, `minimal` for frontier IDEs."""
    if target in (InstallTarget.REDCODE, InstallTarget.ALL):
        return HarnessProfile.GUIDED
    return HarnessProfile.MINIMAL


@dataclass
class InstallAction:
    """Single planned or executed filesystem action."""

    action: str  # create | update | skip | remove | backup | noop
    category: str  # skill | agents_md | mcp_config | command | env_example
    path: str
    detail: str


@dataclass
class InstallReport:
    """Structured report returned by `install_harness` / `uninstall_harness`."""

    ok: bool
    operation: str  # init | uninstall
    target: str
    scope: str
    profile: str | None = None
    dry_run: bool = False
    actions: list[InstallAction] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "operation": self.operation,
            "target": self.target,
            "scope": self.scope,
            "profile": self.profile,
            "dry_run": self.dry_run,
            "actions": [asdict(a) for a in self.actions],
            "warnings": self.warnings,
            "hints": self.hints,
        }


def render_agents_block(profile: HarnessProfile) -> str:
    """Return the marker-wrapped AGENTS.md / CLAUDE.md snippet for `profile`."""
    if profile is HarnessProfile.MINIMAL:
        return (
            "<!-- fb-harness:start profile=minimal -->\n"
            "## Firebird Database (`fb-harness`)\n"
            "This project uses **Firebird 5.0** (not Postgres/MySQL). For any DB/SQL/PSQL "
            "task, use `fb_*` MCP tools (or `fb-harness ... --json`) to inspect real "
            "schema/plans and verify SQL via `fb_validate_and_explain` before replying. "
            "Keep queries read-only unless write mode is explicitly requested.\n"
            "<!-- fb-harness:end -->"
        )

    return (
        "<!-- fb-harness:start profile=guided -->\n"
        "## Firebird Database Rules (`fb-harness`)\n"
        "When working with Firebird / Red Database (`.fdb`, `.sql`, PSQL, query plans, "
        "`RDB$`/`MON$`):\n"
        "- Do NOT guess table/column names or scan unrelated project files for DB schema.\n"
        "- Follow Firebird 5.0 dialect (`FIRST/SKIP` or `OFFSET...FETCH` instead of `LIMIT`, "
        "`CONTAINING` instead of `ILIKE`, `COALESCE` instead of `IFNULL`, `LIST()` instead "
        "of `STRING_AGG`).\n"
        "- Workflow:\n"
        "  1. Discover objects via `fb_search_objects` / `fb_get_table_schema` "
        "(or `fb-harness search` / `schema --json`).\n"
        "  2. Read procedures/triggers/dependencies via `fb_get_object_source` and "
        "`fb_get_dependencies` before editing legacy logic.\n"
        "  3. Always verify generated SQL/PSQL via `fb_validate_and_explain` "
        "(or `fb-harness check`); fix `PREPARE` errors and unintended `NATURAL` scans "
        "(max 3 retries).\n"
        "  4. Use `fb_sample_query` (read-only, max 20 rows) only when status codes/data "
        "formats are unclear.\n"
        "  5. Never modify DB data unless explicitly asked AND `write` mode (`fb_apply_sql` "
        "with `dry_run` confirmation) is enabled.\n"
        "<!-- fb-harness:end -->"
    )


def resolve_skills_source(skills_source: Path | None = None) -> Path | None:
    """Locate bundled `skills/` directory (packaged wheel first, repo fallback)."""
    if skills_source is not None:
        return skills_source if skills_source.is_dir() else None

    try:
        pkg_root = importlib.resources.files("fb_harness")
        bundled = Path(str(pkg_root / "bundled_skills"))
        if bundled.is_dir() and any(
            p.is_dir() and p.name.startswith(SKILL_PREFIX) for p in bundled.iterdir()
        ):
            return bundled
    except Exception:
        pass

    repo_skills = Path(__file__).resolve().parents[2] / "skills"
    if repo_skills.is_dir():
        return repo_skills
    return None


def _hash_directory(directory: Path) -> str:
    """Compute deterministic SHA-256 hash of all non-marker files inside `directory`."""
    hasher = hashlib.sha256()
    files = sorted(
        p for p in directory.rglob("*") if p.is_file() and p.name != MANAGED_SKILL_MARKER
    )
    for file_path in files:
        rel = file_path.relative_to(directory).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\x00")
        hasher.update(file_path.read_bytes())
        hasher.update(b"\x00")
    return hasher.hexdigest()


def _backup_file(path: Path, report: InstallReport, *, dry_run: bool) -> None:
    """Create `<file>.fb-harness.bak` before modifying an existing config file."""
    if not path.exists():
        return
    bak_path = path.with_name(path.name + ".fb-harness.bak")
    report.actions.append(
        InstallAction(
            action="backup",
            category="mcp_config",
            path=str(bak_path),
            detail=f"Backup existing `{path.name}` before merge",
        )
    )
    if not dry_run:
        shutil.copy2(path, bak_path)


def _sync_skills_dir(
    src_root: Path | None,
    dest_root: Path,
    report: InstallReport,
    *,
    dry_run: bool,
    force: bool,
) -> None:
    """Copy ONLY `firebird-*` skill folders into `dest_root` without touching other skills."""
    if src_root is None or not src_root.is_dir():
        report.warnings.append("No bundled `firebird-*` skills found to install yet.")
        return

    skill_dirs = sorted(
        p for p in src_root.iterdir() if p.is_dir() and p.name.startswith(SKILL_PREFIX)
    )
    if not skill_dirs:
        report.warnings.append(
            f"No `firebird-*` skill folders present in `{src_root}` (populated in Stage 4)."
        )
        return

    for src_dir in skill_dirs:
        dest_dir = dest_root / src_dir.name
        if not dest_dir.exists():
            report.actions.append(
                InstallAction(
                    action="create",
                    category="skill",
                    path=str(dest_dir),
                    detail=f"Install skill `{src_dir.name}`",
                )
            )
            if not dry_run:
                dest_root.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src_dir, dest_dir)
                (dest_dir / MANAGED_SKILL_MARKER).write_text(
                    "managed-by=firebird-agent-harness\n", encoding="utf-8"
                )
            continue

        if _hash_directory(src_dir) == _hash_directory(dest_dir):
            if not dry_run and not (dest_dir / MANAGED_SKILL_MARKER).exists():
                (dest_dir / MANAGED_SKILL_MARKER).write_text(
                    "managed-by=firebird-agent-harness\n", encoding="utf-8"
                )
            report.actions.append(
                InstallAction(
                    action="noop",
                    category="skill",
                    path=str(dest_dir),
                    detail=f"Skill `{src_dir.name}` is already up to date",
                )
            )
            continue

        if not force:
            msg = (
                f"Skill `{dest_dir}` differs from bundled version; "
                "skipped (pass `--force` to overwrite)."
            )
            report.warnings.append(msg)
            report.actions.append(
                InstallAction(
                    action="skip",
                    category="skill",
                    path=str(dest_dir),
                    detail=msg,
                )
            )
            continue

        report.actions.append(
            InstallAction(
                action="update",
                category="skill",
                path=str(dest_dir),
                detail=f"Overwrite modified skill `{src_dir.name}` (--force)",
            )
        )
        if not dry_run:
            shutil.rmtree(dest_dir)
            shutil.copytree(src_dir, dest_dir)
            (dest_dir / MANAGED_SKILL_MARKER).write_text(
                "managed-by=firebird-agent-harness\n", encoding="utf-8"
            )


def _remove_skills_dir(dest_root: Path, report: InstallReport, *, dry_run: bool) -> None:
    """Remove ONLY harness-managed skills bearing `.fb-harness-managed` marker."""
    if not dest_root.is_dir():
        return
    for item in sorted(dest_root.iterdir()):
        if not item.is_dir() or not item.name.startswith(SKILL_PREFIX):
            continue
        is_managed = (
            item.name in MANAGED_SKILL_NAMES and (item / MANAGED_SKILL_MARKER).is_file()
        )
        if not is_managed:
            continue
        report.actions.append(
            InstallAction(
                action="remove",
                category="skill",
                path=str(item),
                detail=f"Remove managed skill `{item.name}`",
            )
        )
        if not dry_run:
            shutil.rmtree(item)


def _upsert_agents_md(
    md_path: Path,
    profile: HarnessProfile,
    report: InstallReport,
    *,
    dry_run: bool,
) -> None:
    """Create or marker-update AGENTS.md / CLAUDE.md preserving 100% of user text."""
    block = render_agents_block(profile)

    if not md_path.exists():
        report.actions.append(
            InstallAction(
                action="create",
                category="agents_md",
                path=str(md_path),
                detail=f"Create `{md_path.name}` with `{profile.value}` block",
            )
        )
        if not dry_run:
            md_path.parent.mkdir(parents=True, exist_ok=True)
            md_path.write_text(block + "\n", encoding="utf-8")
        return

    existing = md_path.read_text(encoding="utf-8")
    if MARKER_RE.search(existing):
        updated = MARKER_RE.sub(lambda _m: block, existing, count=1)
        if updated == existing:
            report.actions.append(
                InstallAction(
                    action="noop",
                    category="agents_md",
                    path=str(md_path),
                    detail=f"`{md_path.name}` already has identical `{profile.value}` block",
                )
            )
            return
        report.actions.append(
            InstallAction(
                action="update",
                category="agents_md",
                path=str(md_path),
                detail=f"Update marked block in `{md_path.name}` to `{profile.value}`",
            )
        )
        if not dry_run:
            md_path.write_text(updated, encoding="utf-8")
        return

    separator = "\n\n" if existing.strip() else ""
    updated = existing.rstrip() + separator + block + "\n"
    report.actions.append(
        InstallAction(
            action="update",
            category="agents_md",
            path=str(md_path),
            detail=f"Append `{profile.value}` block to existing `{md_path.name}`",
        )
    )
    if not dry_run:
        md_path.write_text(updated, encoding="utf-8")


def _remove_agents_md_block(md_path: Path, report: InstallReport, *, dry_run: bool) -> None:
    """Remove ONLY the `<!-- fb-harness:start ... --> ... <!-- fb-harness:end -->` block."""
    if not md_path.exists():
        return
    existing = md_path.read_text(encoding="utf-8")
    if not MARKER_RE.search(existing):
        return

    # Remove ONLY the marked block and adjacent blank lines without stripping leading indentation
    block_with_newlines = re.compile(
        r"\n*<!--\s*fb-harness:start(?:\s+[^>]*)?\s*-->.*?<!--\s*fb-harness:end\s*-->\n*",
        re.DOTALL,
    )
    cleaned = block_with_newlines.sub("\n\n", existing, count=1)
    cleaned = cleaned.strip("\n")
    is_empty = not cleaned.strip()
    new_content = "" if is_empty else (cleaned + "\n")

    detail = (
        f"Remove fb-harness block from `{md_path.name}` "
        "(file is now empty; kept on disk for safety)"
        if is_empty
        else f"Remove fb-harness block from `{md_path.name}` (user content preserved)"
    )
    report.actions.append(
        InstallAction(
            action="update",
            category="agents_md",
            path=str(md_path),
            detail=detail,
        )
    )
    if is_empty:
        report.hints.append(
            f"`{md_path}` contains no remaining user text after removing the fb-harness block; "
            "you may delete it manually if no longer needed."
        )
    if not dry_run:
        md_path.write_text(new_content, encoding="utf-8")


def _merge_json_mcp_config(
    cfg_path: Path,
    section_path: tuple[str, ...],
    entry_value: dict[str, Any],
    report: InstallReport,
    *,
    dry_run: bool,
) -> None:
    """Safely merge `firebird-harness` into a JSON MCP config file with `.fb-harness.bak`."""
    existed = cfg_path.exists()
    if existed:
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            report.warnings.append(f"Skipped invalid JSON config `{cfg_path}`: {exc}")
            report.actions.append(
                InstallAction(
                    action="skip",
                    category="mcp_config",
                    path=str(cfg_path),
                    detail=f"Invalid JSON: {exc}",
                )
            )
            return
        if not isinstance(data, dict):
            report.warnings.append(f"Skipped non-object JSON config `{cfg_path}`.")
            return
    else:
        data = {}

    cursor: dict[str, Any] = data
    for key in section_path:
        sub = cursor.get(key)
        if not isinstance(sub, dict):
            sub = {}
            cursor[key] = sub
        cursor = sub

    if cursor.get(MCP_SERVER_KEY) == entry_value:
        report.actions.append(
            InstallAction(
                action="noop",
                category="mcp_config",
                path=str(cfg_path),
                detail=f"`{MCP_SERVER_KEY}` already configured in `{cfg_path.name}`",
            )
        )
        return

    if existed:
        _backup_file(cfg_path, report, dry_run=dry_run)

    cursor[MCP_SERVER_KEY] = entry_value
    report.actions.append(
        InstallAction(
            action="update" if existed else "create",
            category="mcp_config",
            path=str(cfg_path),
            detail=f"Set `{'.'.join((*section_path, MCP_SERVER_KEY))}` in `{cfg_path.name}`",
        )
    )
    if not dry_run:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _remove_json_mcp_config(
    cfg_path: Path,
    section_path: tuple[str, ...],
    report: InstallReport,
    *,
    dry_run: bool,
) -> None:
    """Remove ONLY `firebird-harness` key from a JSON MCP config file."""
    if not cfg_path.exists():
        return
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return
    if not isinstance(data, dict):
        return

    cursor: Any = data
    for key in section_path:
        if not isinstance(cursor, dict) or key not in cursor:
            return
        cursor = cursor[key]

    if not isinstance(cursor, dict) or MCP_SERVER_KEY not in cursor:
        return

    _backup_file(cfg_path, report, dry_run=dry_run)
    del cursor[MCP_SERVER_KEY]
    report.actions.append(
        InstallAction(
            action="update",
            category="mcp_config",
            path=str(cfg_path),
            detail=f"Remove `{MCP_SERVER_KEY}` from `{cfg_path.name}`",
        )
    )
    if not dry_run:
        cfg_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _merge_toml_mcp_config(
    cfg_path: Path,
    report: InstallReport,
    *,
    dry_run: bool,
) -> None:
    """Safely merge `[mcp_servers.firebird-harness]` into Codex `config.toml` via `tomlkit`."""
    existed = cfg_path.exists()
    if existed:
        try:
            doc = tomlkit.parse(cfg_path.read_text(encoding="utf-8"))
        except Exception as exc:
            report.warnings.append(f"Skipped invalid TOML config `{cfg_path}`: {exc}")
            report.actions.append(
                InstallAction(
                    action="skip",
                    category="mcp_config",
                    path=str(cfg_path),
                    detail=f"Invalid TOML: {exc}",
                )
            )
            return
    else:
        doc = tomlkit.document()

    desired_cmd = "fb-harness"
    desired_args = ["mcp", "--access-mode", "restricted"]

    mcp_servers = doc.get("mcp_servers")
    if isinstance(mcp_servers, dict):
        existing_entry = mcp_servers.get(MCP_SERVER_KEY)
        if (
            isinstance(existing_entry, dict)
            and existing_entry.get("command") == desired_cmd
            and list(existing_entry.get("args", [])) == desired_args
        ):
            report.actions.append(
                InstallAction(
                    action="noop",
                    category="mcp_config",
                    path=str(cfg_path),
                    detail=f"`[mcp_servers.{MCP_SERVER_KEY}]` already configured",
                )
            )
            return

    if existed:
        _backup_file(cfg_path, report, dry_run=dry_run)

    if "mcp_servers" not in doc:
        doc["mcp_servers"] = tomlkit.table(is_super_table=True)

    entry = tomlkit.table()
    entry["command"] = desired_cmd
    entry["args"] = desired_args
    doc["mcp_servers"][MCP_SERVER_KEY] = entry  # type: ignore[index]

    report.actions.append(
        InstallAction(
            action="update" if existed else "create",
            category="mcp_config",
            path=str(cfg_path),
            detail=f"Set `[mcp_servers.{MCP_SERVER_KEY}]` in `{cfg_path.name}`",
        )
    )
    if not dry_run:
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(tomlkit.dumps(doc), encoding="utf-8")


def _remove_toml_mcp_config(
    cfg_path: Path,
    report: InstallReport,
    *,
    dry_run: bool,
) -> None:
    """Remove ONLY `[mcp_servers.firebird-harness]` from Codex `config.toml` via `tomlkit`."""
    if not cfg_path.exists():
        return
    try:
        doc = tomlkit.parse(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return

    mcp_servers = doc.get("mcp_servers")
    if not isinstance(mcp_servers, dict) or MCP_SERVER_KEY not in mcp_servers:
        return

    _backup_file(cfg_path, report, dry_run=dry_run)
    del mcp_servers[MCP_SERVER_KEY]
    report.actions.append(
        InstallAction(
            action="update",
            category="mcp_config",
            path=str(cfg_path),
            detail=f"Remove `[mcp_servers.{MCP_SERVER_KEY}]` from `{cfg_path.name}`",
        )
    )
    if not dry_run:
        cfg_path.write_text(tomlkit.dumps(doc), encoding="utf-8")


def _sync_redcode_commands(
    commands_dir: Path,
    report: InstallReport,
    *,
    dry_run: bool,
    force: bool,
) -> None:
    """Install managed `fb-*.md` RedCode slash commands without touching other commands."""
    for filename, content in MANAGED_REDCODE_COMMANDS.items():
        cmd_path = commands_dir / filename
        if not cmd_path.exists():
            report.actions.append(
                InstallAction(
                    action="create",
                    category="command",
                    path=str(cmd_path),
                    detail=f"Create RedCode command `{filename}`",
                )
            )
            if not dry_run:
                commands_dir.mkdir(parents=True, exist_ok=True)
                cmd_path.write_text(content, encoding="utf-8")
            continue

        if cmd_path.read_text(encoding="utf-8") == content:
            report.actions.append(
                InstallAction(
                    action="noop",
                    category="command",
                    path=str(cmd_path),
                    detail=f"RedCode command `{filename}` is already up to date",
                )
            )
            continue

        if not force:
            msg = (
                f"RedCode command `{cmd_path}` differs from template; "
                "skipped (pass `--force` to overwrite)."
            )
            report.warnings.append(msg)
            report.actions.append(
                InstallAction(action="skip", category="command", path=str(cmd_path), detail=msg)
            )
            continue

        report.actions.append(
            InstallAction(
                action="update",
                category="command",
                path=str(cmd_path),
                detail=f"Overwrite RedCode command `{filename}` (--force)",
            )
        )
        if not dry_run:
            cmd_path.write_text(content, encoding="utf-8")


def _remove_redcode_commands(commands_dir: Path, report: InstallReport, *, dry_run: bool) -> None:
    if not commands_dir.is_dir():
        return
    for filename in MANAGED_REDCODE_COMMANDS:
        cmd_path = commands_dir / filename
        if cmd_path.exists():
            report.actions.append(
                InstallAction(
                    action="remove",
                    category="command",
                    path=str(cmd_path),
                    detail=f"Remove managed RedCode command `{filename}`",
                )
            )
            if not dry_run:
                cmd_path.unlink()


def _expand_targets(target: InstallTarget) -> list[InstallTarget]:
    if target is InstallTarget.ALL:
        return [
            InstallTarget.CODEX,
            InstallTarget.CLAUDE,
            InstallTarget.GROK,
            InstallTarget.REDCODE,
        ]
    return [target]


def install_harness(
    *,
    target: InstallTarget,
    scope: InstallScope = InstallScope.PROJECT,
    profile: HarnessProfile = HarnessProfile.GUIDED,
    dry_run: bool = False,
    force: bool = False,
    project_root: Path | None = None,
    home_dir: Path | None = None,
    skills_source: Path | None = None,
) -> InstallReport:
    """Install `fb-harness` skills, AGENTS/CLAUDE block, and MCP config non-destructively."""
    proj = (project_root or Path.cwd()).resolve()
    home = (home_dir or Path.home()).resolve()
    src_skills = resolve_skills_source(skills_source)

    report = InstallReport(
        ok=True,
        operation="init",
        target=target.value,
        scope=scope.value,
        profile=profile.value,
        dry_run=dry_run,
    )

    targets = _expand_targets(target)
    seen_skill_dirs: set[Path] = set()
    seen_md_files: set[Path] = set()

    standard_mcp_entry = {
        "command": "fb-harness",
        "args": ["mcp", "--access-mode", "restricted"],
    }
    redcode_mcp_entry = {
        "type": "local",
        "command": ["fb-harness", "mcp", "--access-mode", "restricted"],
    }

    for t in targets:
        if t is InstallTarget.CODEX:
            skills_dir = (
                proj / ".agents" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".agents" / "skills"
            )
            md_path = (
                proj / "AGENTS.md"
                if scope is InstallScope.PROJECT
                else home / ".codex" / "AGENTS.md"
            )
            toml_path = (
                proj / ".codex" / "config.toml"
                if scope is InstallScope.PROJECT
                else home / ".codex" / "config.toml"
            )
            if skills_dir not in seen_skill_dirs:
                seen_skill_dirs.add(skills_dir)
                _sync_skills_dir(src_skills, skills_dir, report, dry_run=dry_run, force=force)
            if md_path not in seen_md_files:
                seen_md_files.add(md_path)
                _upsert_agents_md(md_path, profile, report, dry_run=dry_run)
            _merge_toml_mcp_config(toml_path, report, dry_run=dry_run)

        elif t is InstallTarget.CLAUDE:
            skills_dir = (
                proj / ".claude" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".claude" / "skills"
            )
            md_path = (
                proj / "CLAUDE.md"
                if scope is InstallScope.PROJECT
                else home / ".claude" / "CLAUDE.md"
            )
            mcp_path = (
                proj / ".mcp.json" if scope is InstallScope.PROJECT else home / ".claude.json"
            )
            if skills_dir not in seen_skill_dirs:
                seen_skill_dirs.add(skills_dir)
                _sync_skills_dir(src_skills, skills_dir, report, dry_run=dry_run, force=force)
            if md_path not in seen_md_files:
                seen_md_files.add(md_path)
                _upsert_agents_md(md_path, profile, report, dry_run=dry_run)
            _merge_json_mcp_config(
                mcp_path, ("mcpServers",), standard_mcp_entry, report, dry_run=dry_run
            )

        elif t is InstallTarget.GROK:
            skills_dir = (
                proj / ".agents" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".agents" / "skills"
            )
            md_path = (
                proj / "AGENTS.md"
                if scope is InstallScope.PROJECT
                else home / ".grok" / "AGENTS.md"
            )
            toml_path = (
                proj / ".grok" / "config.toml"
                if scope is InstallScope.PROJECT
                else home / ".grok" / "config.toml"
            )
            if skills_dir not in seen_skill_dirs:
                seen_skill_dirs.add(skills_dir)
                _sync_skills_dir(src_skills, skills_dir, report, dry_run=dry_run, force=force)
            if md_path not in seen_md_files:
                seen_md_files.add(md_path)
                _upsert_agents_md(md_path, profile, report, dry_run=dry_run)
            _merge_toml_mcp_config(toml_path, report, dry_run=dry_run)

        elif t is InstallTarget.REDCODE:
            skills_dir = (
                proj / ".redcode" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "skills"
            )
            commands_dir = (
                proj / ".redcode" / "commands"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "commands"
            )
            md_path = (
                proj / "AGENTS.md"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "AGENTS.md"
            )
            mcp_path = (
                proj / "redcode.json"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "redcode.json"
            )
            if skills_dir not in seen_skill_dirs:
                seen_skill_dirs.add(skills_dir)
                _sync_skills_dir(src_skills, skills_dir, report, dry_run=dry_run, force=force)
            _sync_redcode_commands(commands_dir, report, dry_run=dry_run, force=force)
            if md_path not in seen_md_files:
                seen_md_files.add(md_path)
                _upsert_agents_md(md_path, profile, report, dry_run=dry_run)
            _merge_json_mcp_config(
                mcp_path, ("mcp", "servers"), redcode_mcp_entry, report, dry_run=dry_run
            )
            report.hints.append(
                "RedCode target updated: run `redcode reload` to activate Firebird skills, "
                "commands, and the `firebird-harness` MCP server."
            )

    if scope is InstallScope.PROJECT:
        env_example = proj / ".env.fb-harness.example"
        if not env_example.exists():
            report.actions.append(
                InstallAction(
                    action="create",
                    category="env_example",
                    path=str(env_example),
                    detail="Create `.env.fb-harness.example` template",
                )
            )
            if not dry_run:
                env_example.write_text(ENV_EXAMPLE_TEMPLATE, encoding="utf-8")

    return report


def _target_has_mcp_entry(
    target: InstallTarget,
    scope: InstallScope,
    proj: Path,
    home: Path,
) -> bool:
    """Return True if `target` currently has a `firebird-harness` MCP config entry."""
    if target is InstallTarget.CODEX:
        cfg = (
            proj / ".codex" / "config.toml"
            if scope is InstallScope.PROJECT
            else home / ".codex" / "config.toml"
        )
        if not cfg.is_file():
            return False
        try:
            doc = tomlkit.parse(cfg.read_text(encoding="utf-8"))
            return isinstance(doc.get("mcp_servers"), dict) and MCP_SERVER_KEY in doc["mcp_servers"]
        except Exception:
            return False
    if target is InstallTarget.GROK:
        cfg = (
            proj / ".grok" / "config.toml"
            if scope is InstallScope.PROJECT
            else home / ".grok" / "config.toml"
        )
        if not cfg.is_file():
            return False
        try:
            doc = tomlkit.parse(cfg.read_text(encoding="utf-8"))
            return isinstance(doc.get("mcp_servers"), dict) and MCP_SERVER_KEY in doc["mcp_servers"]
        except Exception:
            return False
    if target is InstallTarget.REDCODE:
        cfg = (
            proj / "redcode.json"
            if scope is InstallScope.PROJECT
            else home / ".config" / "redcode" / "redcode.json"
        )
        if not cfg.is_file():
            return False
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            return MCP_SERVER_KEY in data.get("mcp", {}).get("servers", {})
        except Exception:
            return False
    return False


def uninstall_harness(
    *,
    target: InstallTarget,
    scope: InstallScope = InstallScope.PROJECT,
    dry_run: bool = False,
    project_root: Path | None = None,
    home_dir: Path | None = None,
) -> InstallReport:
    """Cleanly remove ONLY `fb-harness` skills, marker blocks, commands, and MCP keys."""
    proj = (project_root or Path.cwd()).resolve()
    home = (home_dir or Path.home()).resolve()

    report = InstallReport(
        ok=True,
        operation="uninstall",
        target=target.value,
        scope=scope.value,
        profile=None,
        dry_run=dry_run,
    )

    targets = _expand_targets(target)
    removing_set = set(targets)
    seen_skill_dirs: set[Path] = set()
    seen_md_files: set[Path] = set()

    # Shared resources (.agents/skills and project ./AGENTS.md) are kept if another
    # non-removed target still uses them.
    other_agents_skills_active = any(
        _target_has_mcp_entry(other, scope, proj, home)
        for other in (InstallTarget.CODEX, InstallTarget.GROK)
        if other not in removing_set
    )
    other_project_agents_md_active = scope is InstallScope.PROJECT and any(
        _target_has_mcp_entry(other, scope, proj, home)
        for other in (InstallTarget.CODEX, InstallTarget.GROK, InstallTarget.REDCODE)
        if other not in removing_set
    )

    for t in targets:
        if t is InstallTarget.CODEX:
            skills_dir = (
                proj / ".agents" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".agents" / "skills"
            )
            md_path = (
                proj / "AGENTS.md"
                if scope is InstallScope.PROJECT
                else home / ".codex" / "AGENTS.md"
            )
            toml_path = (
                proj / ".codex" / "config.toml"
                if scope is InstallScope.PROJECT
                else home / ".codex" / "config.toml"
            )
            if skills_dir not in seen_skill_dirs and not other_agents_skills_active:
                seen_skill_dirs.add(skills_dir)
                _remove_skills_dir(skills_dir, report, dry_run=dry_run)
            if md_path not in seen_md_files and not (
                scope is InstallScope.PROJECT and other_project_agents_md_active
            ):
                seen_md_files.add(md_path)
                _remove_agents_md_block(md_path, report, dry_run=dry_run)
            _remove_toml_mcp_config(toml_path, report, dry_run=dry_run)

        elif t is InstallTarget.CLAUDE:
            skills_dir = (
                proj / ".claude" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".claude" / "skills"
            )
            md_path = (
                proj / "CLAUDE.md"
                if scope is InstallScope.PROJECT
                else home / ".claude" / "CLAUDE.md"
            )
            mcp_path = (
                proj / ".mcp.json" if scope is InstallScope.PROJECT else home / ".claude.json"
            )
            if skills_dir not in seen_skill_dirs:
                seen_skill_dirs.add(skills_dir)
                _remove_skills_dir(skills_dir, report, dry_run=dry_run)
            if md_path not in seen_md_files:
                seen_md_files.add(md_path)
                _remove_agents_md_block(md_path, report, dry_run=dry_run)
            _remove_json_mcp_config(mcp_path, ("mcpServers",), report, dry_run=dry_run)

        elif t is InstallTarget.GROK:
            skills_dir = (
                proj / ".agents" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".agents" / "skills"
            )
            md_path = (
                proj / "AGENTS.md"
                if scope is InstallScope.PROJECT
                else home / ".grok" / "AGENTS.md"
            )
            toml_path = (
                proj / ".grok" / "config.toml"
                if scope is InstallScope.PROJECT
                else home / ".grok" / "config.toml"
            )
            if skills_dir not in seen_skill_dirs and not other_agents_skills_active:
                seen_skill_dirs.add(skills_dir)
                _remove_skills_dir(skills_dir, report, dry_run=dry_run)
            if md_path not in seen_md_files and not (
                scope is InstallScope.PROJECT and other_project_agents_md_active
            ):
                seen_md_files.add(md_path)
                _remove_agents_md_block(md_path, report, dry_run=dry_run)
            _remove_toml_mcp_config(toml_path, report, dry_run=dry_run)

        elif t is InstallTarget.REDCODE:
            skills_dir = (
                proj / ".redcode" / "skills"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "skills"
            )
            commands_dir = (
                proj / ".redcode" / "commands"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "commands"
            )
            md_path = (
                proj / "AGENTS.md"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "AGENTS.md"
            )
            mcp_path = (
                proj / "redcode.json"
                if scope is InstallScope.PROJECT
                else home / ".config" / "redcode" / "redcode.json"
            )
            if skills_dir not in seen_skill_dirs:
                seen_skill_dirs.add(skills_dir)
                _remove_skills_dir(skills_dir, report, dry_run=dry_run)
            _remove_redcode_commands(commands_dir, report, dry_run=dry_run)
            if md_path not in seen_md_files and not (
                scope is InstallScope.PROJECT and other_project_agents_md_active
            ):
                seen_md_files.add(md_path)
                _remove_agents_md_block(md_path, report, dry_run=dry_run)
            _remove_json_mcp_config(mcp_path, ("mcp", "servers"), report, dry_run=dry_run)
            report.hints.append("RedCode target cleaned: run `redcode reload` to refresh.")

    return report
