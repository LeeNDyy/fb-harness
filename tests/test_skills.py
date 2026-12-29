"""Validation tests for the Agent Skills package (`skills/firebird-*/SKILL.md`).

Verifies:
  1. All 5 required `firebird-*` skills exist with valid YAML frontmatter (`name`, `description`).
  2. Strict Token Budget: every `SKILL.md` stays <= 250 lines.
  3. Installer packs/installs all 5 skills cleanly.
  4. Every ```sql code block across all skills passes static linting (0 errors) AND
     compiles via `validate_and_explain` (PREPARE / dev-rollback DDL) on live Firebird 5.0.4!
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from fb_harness.config import AccessMode, HarnessSettings
from fb_harness.db import validate_and_explain
from fb_harness.installer import (
    HarnessProfile,
    InstallScope,
    InstallTarget,
    install_harness,
)
from fb_harness.linter import lint_sql

SKILLS_ROOT = Path(__file__).resolve().parents[1] / "skills"

EXPECTED_SKILLS: tuple[str, ...] = (
    "firebird-workflow",
    "firebird-sql-dialect",
    "firebird-psql-patterns",
    "firebird-performance",
    "firebird-domain-glossary-template",
)

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
SQL_BLOCK_RE = re.compile(r"```sql\s*\n(.*?)```", re.DOTALL)


def _extract_skill_sql_blocks() -> list[tuple[str, int, str]]:
    blocks: list[tuple[str, int, str]] = []
    for skill_name in EXPECTED_SKILLS:
        md_path = SKILLS_ROOT / skill_name / "SKILL.md"
        text = md_path.read_text(encoding="utf-8")
        for idx, match in enumerate(SQL_BLOCK_RE.finditer(text), start=1):
            blocks.append((skill_name, idx, match.group(1).strip()))
    return blocks


def test_all_skills_exist_have_frontmatter_and_obey_token_budget() -> None:
    for skill_name in EXPECTED_SKILLS:
        md_path = SKILLS_ROOT / skill_name / "SKILL.md"
        assert md_path.is_file(), f"Missing skill file: {md_path}"

        text = md_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert 40 <= len(lines) <= 250, (
            f"{skill_name}/SKILL.md has {len(lines)} lines (expected 40..250 for Token Budget)"
        )

        fm_match = FRONTMATTER_RE.match(text)
        assert fm_match is not None, f"{skill_name}/SKILL.md missing YAML frontmatter"
        fm_body = fm_match.group(1)
        assert f"name: {skill_name}" in fm_body
        assert "description:" in fm_body


def test_all_skill_sql_examples_pass_static_linter() -> None:
    blocks = _extract_skill_sql_blocks()
    assert len(blocks) >= 10, "Expected at least 10 verified SQL/PSQL examples across skills"

    for skill_name, idx, sql in blocks:
        issues = lint_sql(sql)
        errors = [i for i in issues if i.severity == "error"]
        assert errors == [], f"Lint errors in {skill_name} block #{idx}: {errors}\nSQL:\n{sql}"


def test_installer_deploys_all_real_skills(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    home = tmp_path / "home"
    proj.mkdir()
    home.mkdir()

    report = install_harness(
        target=InstallTarget.REDCODE,
        scope=InstallScope.PROJECT,
        profile=HarnessProfile.GUIDED,
        project_root=proj,
        home_dir=home,
    )
    assert report.ok is True
    for skill_name in EXPECTED_SKILLS:
        assert (proj / ".redcode" / "skills" / skill_name / "SKILL.md").is_file()


@pytest.mark.integration
def test_all_skill_sql_examples_compile_on_live_firebird_5() -> None:
    cfg_dev = HarnessSettings().model_copy(update={"access_mode": AccessMode.DEV})
    blocks = _extract_skill_sql_blocks()
    assert len(blocks) >= 10

    for skill_name, idx, sql in blocks:
        res = validate_and_explain(sql, cfg_dev)
        assert res["ok"] is True, (
            f"Firebird 5.0 PREPARE/compile failed in {skill_name} block #{idx}:\n"
            f"Error: {res.get('error')}\nSQL:\n{sql}"
        )
