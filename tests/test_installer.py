"""Tests for non-destructive, idempotent `fb-harness init` / `uninstall` (`installer.py`)."""

from __future__ import annotations

import json
from pathlib import Path

import tomlkit

from fb_harness.installer import (
    HarnessProfile,
    InstallScope,
    InstallTarget,
    install_harness,
    uninstall_harness,
)


def _make_fake_skills_source(root: Path) -> Path:
    src = root / "bundled_skills"
    (src / "firebird-workflow").mkdir(parents=True)
    (src / "firebird-workflow" / "SKILL.md").write_text("# workflow v1\n", encoding="utf-8")
    (src / "firebird-sql-dialect").mkdir(parents=True)
    (src / "firebird-sql-dialect" / "SKILL.md").write_text("# dialect v1\n", encoding="utf-8")
    # Non-firebird folder in source must never be copied
    (src / "unrelated-skill").mkdir(parents=True)
    (src / "unrelated-skill" / "SKILL.md").write_text("# ignore me\n", encoding="utf-8")
    return src


def test_dry_run_makes_zero_filesystem_changes(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    home = tmp_path / "home"
    proj.mkdir()
    home.mkdir()
    skills_src = _make_fake_skills_source(tmp_path)

    report = install_harness(
        target=InstallTarget.ALL,
        scope=InstallScope.PROJECT,
        profile=HarnessProfile.GUIDED,
        dry_run=True,
        project_root=proj,
        home_dir=home,
        skills_source=skills_src,
    )
    assert report.ok is True
    assert report.dry_run is True
    assert len(report.actions) > 0
    assert list(proj.iterdir()) == []
    assert list(home.iterdir()) == []


def test_preserves_foreign_skills_agents_md_and_mcp_configs_project_scope(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    home = tmp_path / "home"
    proj.mkdir()
    home.mkdir()
    skills_src = _make_fake_skills_source(tmp_path)

    # Pre-existing user files across all targets (including custom `firebird-team` skill!)
    for foreign in (
        proj / ".agents" / "skills" / "codex-review" / "SKILL.md",
        proj / ".agents" / "skills" / "firebird-team" / "SKILL.md",
        proj / ".claude" / "skills" / "reuse-first" / "SKILL.md",
        proj / ".redcode" / "skills" / "my-team-skill" / "SKILL.md",
    ):
        foreign.parent.mkdir(parents=True, exist_ok=True)
        foreign.write_text("# sacred user skill\n", encoding="utf-8")

    # Custom RedCode command
    (proj / ".redcode" / "commands").mkdir(parents=True, exist_ok=True)
    (proj / ".redcode" / "commands" / "team-deploy.md").write_text("deploy!\n", encoding="utf-8")

    # Pre-existing AGENTS.md starting with indented Markdown code block & CLAUDE.md
    (proj / "AGENTS.md").write_text("    indented_code()\n# Team Rules\n", encoding="utf-8")
    (proj / "CLAUDE.md").write_text("# Claude Rules\nBe concise.\n", encoding="utf-8")

    # Pre-existing JSON MCP configs
    (proj / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"postgres": {"command": "pg-mcp"}}}, indent=2),
        encoding="utf-8",
    )
    (proj / "redcode.json").write_text(
        json.dumps({"theme": "dark", "mcp": {"servers": {"rdb": {"type": "local"}}}}, indent=2),
        encoding="utf-8",
    )

    # Pre-existing Codex & Grok TOML configs with comments
    (proj / ".codex").mkdir(parents=True, exist_ok=True)
    (proj / ".codex" / "config.toml").write_text(
        "# User codex config comment\n"
        'model = "gpt-5"\n\n'
        "[mcp_servers.other-tool]\n"
        'command = "other"\n',
        encoding="utf-8",
    )
    (proj / ".grok").mkdir(parents=True, exist_ok=True)
    (proj / ".grok" / "config.toml").write_text(
        "# User grok config comment\n"
        "[mcp_servers.fs]\n"
        'command = "fs-mcp"\n',
        encoding="utf-8",
    )

    # 1. Install all targets with guided profile
    r1 = install_harness(
        target=InstallTarget.ALL,
        scope=InstallScope.PROJECT,
        profile=HarnessProfile.GUIDED,
        project_root=proj,
        home_dir=home,
        skills_source=skills_src,
    )
    assert r1.ok is True
    assert any("redcode reload" in h for h in r1.hints)

    # Verify foreign skills untouched and unrelated source skill NOT copied
    for foreign in (
        proj / ".agents" / "skills" / "codex-review" / "SKILL.md",
        proj / ".claude" / "skills" / "reuse-first" / "SKILL.md",
        proj / ".redcode" / "skills" / "my-team-skill" / "SKILL.md",
    ):
        assert foreign.read_text() == "# sacred user skill\n"
    assert not (proj / ".agents" / "skills" / "unrelated-skill").exists()
    assert (proj / ".agents" / "skills" / "firebird-workflow" / "SKILL.md").exists()
    assert (proj / ".redcode" / "commands" / "fb-health.md").exists()
    assert (proj / ".redcode" / "commands" / "team-deploy.md").exists()

    # Verify backups created & existing MCP servers + TOML comments preserved
    assert (proj / ".mcp.json.fb-harness.bak").exists()
    assert (proj / "redcode.json.fb-harness.bak").exists()
    assert (proj / ".codex" / "config.toml.fb-harness.bak").exists()

    mcp_json = json.loads((proj / ".mcp.json").read_text(encoding="utf-8"))
    assert "postgres" in mcp_json["mcpServers"]
    assert "firebird-harness" in mcp_json["mcpServers"]

    redcode_json = json.loads((proj / "redcode.json").read_text(encoding="utf-8"))
    assert redcode_json["theme"] == "dark"
    assert "rdb" in redcode_json["mcp"]["servers"]
    assert redcode_json["mcp"]["servers"]["firebird-harness"]["type"] == "local"

    codex_text = (proj / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "# User codex config comment" in codex_text
    codex_doc = tomlkit.parse(codex_text)
    assert "other-tool" in codex_doc["mcp_servers"]
    assert "firebird-harness" in codex_doc["mcp_servers"]

    grok_text = (proj / ".grok" / "config.toml").read_text(encoding="utf-8")
    assert "# User grok config comment" in grok_text
    grok_doc = tomlkit.parse(grok_text)
    assert "fs" in grok_doc["mcp_servers"]
    assert "firebird-harness" in grok_doc["mcp_servers"]

    # Verify AGENTS.md preserves user text (including leading indent) and has guided block
    agents_text = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_text.startswith("    indented_code()\n# Team Rules")
    assert "<!-- fb-harness:start profile=guided -->" in agents_text

    # 2. Idempotent re-run produces no duplicates & switches profile cleanly
    r2 = install_harness(
        target=InstallTarget.ALL,
        scope=InstallScope.PROJECT,
        profile=HarnessProfile.MINIMAL,
        project_root=proj,
        home_dir=home,
        skills_source=skills_src,
    )
    assert r2.ok is True
    agents_switched = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_switched.count("<!-- fb-harness:start") == 1
    assert "<!-- fb-harness:start profile=minimal -->" in agents_switched
    assert agents_switched.startswith("    indented_code()\n# Team Rules")

    # 3. Uninstall removes ONLY fb-harness artifacts, leaving every user file intact
    u1 = uninstall_harness(
        target=InstallTarget.ALL,
        scope=InstallScope.PROJECT,
        project_root=proj,
        home_dir=home,
    )
    assert u1.ok is True

    # Foreign skills (including user's own `firebird-team`!) and custom RedCode command survive
    assert (proj / ".agents" / "skills" / "codex-review" / "SKILL.md").exists()
    assert (proj / ".agents" / "skills" / "firebird-team" / "SKILL.md").exists()
    assert (proj / ".claude" / "skills" / "reuse-first" / "SKILL.md").exists()
    assert (proj / ".redcode" / "skills" / "my-team-skill" / "SKILL.md").exists()
    assert (proj / ".redcode" / "commands" / "team-deploy.md").exists()

    # Managed skills & commands removed
    assert not (proj / ".agents" / "skills" / "firebird-workflow").exists()
    assert not (proj / ".claude" / "skills" / "firebird-workflow").exists()
    assert not (proj / ".redcode" / "skills" / "firebird-workflow").exists()
    assert not (proj / ".redcode" / "commands" / "fb-health.md").exists()

    # AGENTS.md leading indentation preserved byte-for-byte, marker block gone
    agents_after = (proj / "AGENTS.md").read_text(encoding="utf-8")
    assert agents_after == "    indented_code()\n# Team Rules\n"
    assert "fb-harness:start" not in agents_after

    # Other MCP servers & TOML comments survive, firebird-harness key removed
    mcp_after = json.loads((proj / ".mcp.json").read_text(encoding="utf-8"))
    assert "postgres" in mcp_after["mcpServers"]
    assert "firebird-harness" not in mcp_after["mcpServers"]

    redcode_after = json.loads((proj / "redcode.json").read_text(encoding="utf-8"))
    assert "rdb" in redcode_after["mcp"]["servers"]
    assert "firebird-harness" not in redcode_after["mcp"]["servers"]

    codex_after_text = (proj / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "# User codex config comment" in codex_after_text
    codex_after = tomlkit.parse(codex_after_text)
    assert "other-tool" in codex_after["mcp_servers"]
    assert "firebird-harness" not in codex_after["mcp_servers"]

    grok_after_text = (proj / ".grok" / "config.toml").read_text(encoding="utf-8")
    assert "# User grok config comment" in grok_after_text
    grok_after = tomlkit.parse(grok_after_text)
    assert "fs" in grok_after["mcp_servers"]
    assert "firebird-harness" not in grok_after["mcp_servers"]


def test_user_scope_and_force_protection(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    home = tmp_path / "home"
    proj.mkdir()
    home.mkdir()
    skills_src = _make_fake_skills_source(tmp_path)

    # Pre-existing modified firebird skill in user home
    custom_skill = home / ".config" / "redcode" / "skills" / "firebird-workflow"
    custom_skill.mkdir(parents=True)
    (custom_skill / "SKILL.md").write_text("# user customized workflow\n", encoding="utf-8")

    # Without --force: modified firebird-* skill is skipped with warning
    r1 = install_harness(
        target=InstallTarget.REDCODE,
        scope=InstallScope.USER,
        profile=HarnessProfile.GUIDED,
        force=False,
        project_root=proj,
        home_dir=home,
        skills_source=skills_src,
    )
    assert any("differs from bundled version" in w for w in r1.warnings)
    assert (custom_skill / "SKILL.md").read_text() == "# user customized workflow\n"
    assert (home / ".config" / "redcode" / "AGENTS.md").exists()
    assert (home / ".config" / "redcode" / "redcode.json").exists()

    # With --force: modified firebird-* skill is updated
    r2 = install_harness(
        target=InstallTarget.REDCODE,
        scope=InstallScope.USER,
        profile=HarnessProfile.GUIDED,
        force=True,
        project_root=proj,
        home_dir=home,
        skills_source=skills_src,
    )
    assert r2.ok is True
    assert (custom_skill / "SKILL.md").read_text() == "# workflow v1\n"

    # Uninstall on user scope reports empty AGENTS.md cleanly
    u = uninstall_harness(
        target=InstallTarget.REDCODE,
        scope=InstallScope.USER,
        project_root=proj,
        home_dir=home,
    )
    assert any("no remaining user text" in h for h in u.hints)
    assert (home / ".config" / "redcode" / "AGENTS.md").read_text() == ""
