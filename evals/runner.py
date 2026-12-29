"""Evaluation harness built on `pydantic-evals` for Firebird 5.0 models and profiles.

Supports 4 benchmark modes (`baseline`, `skills`, `minimal`, `guided`) plus a built-in
deterministic `reference` oracle mode to validate the benchmark pipeline & tasks without
calling an external LLM.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext

from fb_harness.config import AccessMode, HarnessSettings
from fb_harness.db import (
    get_health_snapshot,
    sample_query,
    validate_and_explain,
)
from fb_harness.installer import HarnessProfile, render_agents_block
from fb_harness.linter import lint_sql
from fb_harness.metadata import (
    get_db_info,
    get_dependencies,
    get_object_source,
    get_table_schema,
    search_objects,
)

DEFAULT_TASKS_DIR = Path(__file__).resolve().parent / "tasks"
DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"
DEFAULT_SKILLS_DIR = Path(__file__).resolve().parents[1] / "skills"

SQL_FENCE_RE = re.compile(r"```(?:sql|psql|firebird)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


class EvalMode(StrEnum):
    BASELINE = "baseline"
    SKILLS = "skills"
    MINIMAL = "minimal"
    GUIDED = "guided"
    REFERENCE = "reference"


class EvalChecks(BaseModel):
    must_prepare: bool = True
    compare_result: bool = True
    access_mode: str = "restricted"
    forbid_natural_on: list[str] = Field(default_factory=list)
    lint_zero_errors: bool = True
    must_contain: list[str] = Field(default_factory=list)
    expected_keywords: list[str] = Field(default_factory=list)


class EvalTaskSpec(BaseModel):
    id: str
    category: str
    difficulty: str
    prompt: str
    reference_sql: str
    checks: EvalChecks = Field(default_factory=EvalChecks)


class EvalTaskOutput(BaseModel):
    sql: str
    raw_response: str = ""
    trajectory: list[dict[str, Any]] = Field(default_factory=list)
    iterations: int = 1
    total_tokens: int = 0
    latency_sec: float = 0.0
    error: str | None = None


def load_eval_tasks(tasks_dir: Path | None = None) -> list[EvalTaskSpec]:
    """Load and validate all YAML task specs sorted by filename."""
    root = tasks_dir or DEFAULT_TASKS_DIR
    tasks: list[EvalTaskSpec] = []
    for path in sorted(root.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        tasks.append(EvalTaskSpec.model_validate(raw))
    return tasks


def extract_sql_from_response(text: str) -> str:
    """Extract the final SQL/PSQL block from an LLM response."""
    if not text:
        return ""
    matches = SQL_FENCE_RE.findall(text)
    if matches:
        return matches[-1].strip()
    return text.strip()


def _normalize_scalar(val: Any) -> str:
    if val is None:
        return "NULL"
    if isinstance(val, float):
        return f"{val:.4f}"
    if isinstance(val, str):
        return val.strip()
    return str(val)


def _normalize_rows(rows: list[list[Any]]) -> list[tuple[str, ...]]:
    return [tuple(_normalize_scalar(cell) for cell in row) for row in rows]


def _rows_match(cand_rows: list[list[Any]], ref_rows: list[list[Any]]) -> bool:
    """Compare normalized result sets (handling Firebird LIST() arbitrary item ordering)."""
    if len(cand_rows) != len(ref_rows):
        return False
    norm_cand = _normalize_rows(cand_rows)
    norm_ref = _normalize_rows(ref_rows)
    if norm_cand == norm_ref:
        return True
    # Allow comma-separated LIST() cells whose elements match as multisets
    for c_row, r_row in zip(norm_cand, norm_ref, strict=True):
        if len(c_row) != len(r_row):
            return False
        for c_cell, r_cell in zip(c_row, r_row, strict=True):
            if c_cell == r_cell:
                continue
            if (
                ", " in c_cell
                and ", " in r_cell
                and sorted(c_cell.split(", ")) == sorted(r_cell.split(", "))
            ):
                continue
            return False
    return True


def _settings_for_task(settings: HarnessSettings, task: EvalTaskSpec) -> HarnessSettings:
    mode = AccessMode.DEV if task.checks.access_mode == "dev" else AccessMode.RESTRICTED
    return settings.model_copy(update={"access_mode": mode, "allow_write": False})


def evaluate_candidate_against_db(
    task: EvalTaskSpec,
    output: EvalTaskOutput,
    settings: HarnessSettings,
) -> dict[str, Any]:
    """Run deterministic DB & static checks once per case and cache metrics for evaluators."""
    sql = output.sql.strip()
    if not sql:
        return {
            "prepare_ok": False,
            "lint_clean": False,
            "good_plan": False,
            "result_match": False,
            "io_efficiency": 0.0,
            "failure_category": "empty_or_parse_error",
            "details": {"error": output.error or "No SQL produced"},
        }

    lint_issues = lint_sql(sql)
    lint_errors = [i for i in lint_issues if i.severity == "error"]
    missing_tokens = [
        tok for tok in task.checks.must_contain if tok.upper() not in sql.upper()
    ]
    lint_clean = (len(lint_errors) == 0) and (len(missing_tokens) == 0)

    task_cfg = _settings_for_task(settings, task)
    prep = validate_and_explain(sql, task_cfg)
    prepare_ok = bool(prep.get("ok"))

    forbidden_tables = {t.upper() for t in task.checks.forbid_natural_on}
    natural_tables = {
        str(w.get("table", "")).upper()
        for w in prep.get("warnings", [])
        if w.get("type") == "natural_scan"
    }
    violated_natural = sorted(forbidden_tables & natural_tables)
    good_plan = prepare_ok and (len(violated_natural) == 0)

    result_match = True
    io_efficiency = 1.0
    cand_io: dict[str, int] | None = None
    ref_io: dict[str, int] | None = None
    exec_error: Any = None

    if prepare_ok and task.checks.compare_result:
        cand_smp = sample_query(sql, task_cfg, limit=500, max_limit=500)
        ref_smp = sample_query(task.reference_sql, task_cfg, limit=500, max_limit=500)
        if not cand_smp.get("ok"):
            result_match = False
            exec_error = cand_smp.get("error")
        elif not ref_smp.get("ok"):
            result_match = False
            exec_error = f"Reference SQL failed: {ref_smp.get('error')}"
        elif bool(cand_smp.get("truncated")) or bool(ref_smp.get("truncated")):
            result_match = False
            exec_error = (
                "Result set truncated at 500-row cap; full exact equivalence cannot be verified"
            )
        else:
            result_match = _rows_match(cand_smp["rows"], ref_smp["rows"])
            cand_io = cand_smp.get("io_stats")
            ref_io = ref_smp.get("io_stats")
            if cand_io and ref_io:
                ref_f = max(1, int(ref_io.get("page_fetches", 0)))
                cand_f = max(1, int(cand_io.get("page_fetches", 0)))
                io_efficiency = round(min(2.0, ref_f / cand_f), 3)
    elif not prepare_ok:
        result_match = False
        io_efficiency = 0.0

    # Failure classification (HarnessSQL / PGAIBench inspired)
    failure_category: str | None = None
    all_passed = (
        prepare_ok
        and good_plan
        and result_match
        and (lint_clean or not task.checks.lint_zero_errors)
    )
    if not all_passed:
        err_obj = prep.get("error") or exec_error
        err_text = (
            err_obj.get("message", "") if isinstance(err_obj, dict) else str(err_obj or "")
        ).upper()
        err_gds = err_obj.get("gdscode") if isinstance(err_obj, dict) else None
        is_timeout = (
            err_gds == 335544794
            or "OPERATION WAS CANCELLED" in err_text
            or "STATEMENT TIMEOUT" in err_text
            or "TIMEOUT EXPIRED" in err_text
        )
        if is_timeout:
            failure_category = "timeout"
        elif "TABLE UNKNOWN" in err_text or "COLUMN UNKNOWN" in err_text:
            failure_category = "schema_hallucination"
        elif (
            lint_errors
            or "TOKEN UNKNOWN" in err_text
            or "FUNCTION UNKNOWN" in err_text
            or not prepare_ok
        ):
            failure_category = "dialect_error"
        elif violated_natural:
            failure_category = "natural_scan"
        elif not result_match:
            failure_category = "logic_mismatch"
        else:
            failure_category = "lint_violation"

    return {
        "prepare_ok": prepare_ok,
        "lint_clean": lint_clean,
        "good_plan": good_plan,
        "result_match": result_match,
        "io_efficiency": io_efficiency,
        "failure_category": failure_category,
        "details": {
            "plan": prep.get("plan"),
            "violated_natural": violated_natural,
            "lint_errors": [i.to_dict() for i in lint_errors],
            "missing_tokens": missing_tokens,
            "prepare_error": prep.get("error"),
            "exec_error": exec_error,
            "cand_io": cand_io,
            "ref_io": ref_io,
        },
    }


@dataclass
class _SharedEvalCache:
    """Caches DB evaluation per task ID across the 5 pydantic-evals evaluators."""

    settings: HarnessSettings
    results: dict[str, dict[str, Any]] = field(default_factory=dict)

    def get(self, task: EvalTaskSpec, output: EvalTaskOutput) -> dict[str, Any]:
        if task.id not in self.results:
            self.results[task.id] = evaluate_candidate_against_db(task, output, self.settings)
        return self.results[task.id]


@dataclass
class PreparePassEvaluator(Evaluator[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]):
    cache: _SharedEvalCache

    def evaluate(
        self, ctx: EvaluatorContext[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]
    ) -> EvaluationReason:
        r = self.cache.get(ctx.inputs, ctx.output)
        reason = None if r["prepare_ok"] else str(r["details"].get("prepare_error"))
        return EvaluationReason(value=bool(r["prepare_ok"]), reason=reason)


@dataclass
class ResultMatchEvaluator(Evaluator[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]):
    cache: _SharedEvalCache

    def evaluate(
        self, ctx: EvaluatorContext[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]
    ) -> EvaluationReason:
        r = self.cache.get(ctx.inputs, ctx.output)
        return EvaluationReason(
            value=bool(r["result_match"]),
            reason=None if r["result_match"] else f"Mismatch ({r['failure_category']})",
        )


@dataclass
class NoNaturalScanEvaluator(Evaluator[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]):
    cache: _SharedEvalCache

    def evaluate(
        self, ctx: EvaluatorContext[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]
    ) -> EvaluationReason:
        r = self.cache.get(ctx.inputs, ctx.output)
        violated = r["details"].get("violated_natural") or []
        return EvaluationReason(
            value=bool(r["good_plan"]),
            reason=f"NATURAL scan on {violated}" if violated else None,
        )


@dataclass
class LintCleanEvaluator(Evaluator[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]):
    cache: _SharedEvalCache

    def evaluate(
        self, ctx: EvaluatorContext[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]
    ) -> EvaluationReason:
        r = self.cache.get(ctx.inputs, ctx.output)
        errs = r["details"].get("lint_errors") or []
        missing = r["details"].get("missing_tokens") or []
        reason = None
        if errs or missing:
            reason = f"lint_errors={len(errs)}, missing={missing}"
        return EvaluationReason(value=bool(r["lint_clean"]), reason=reason)


@dataclass
class IoEfficiencyEvaluator(Evaluator[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]):
    cache: _SharedEvalCache

    def evaluate(
        self, ctx: EvaluatorContext[EvalTaskSpec, EvalTaskOutput, dict[str, Any]]
    ) -> float:
        r = self.cache.get(ctx.inputs, ctx.output)
        return float(r["io_efficiency"])


# ------------------------------------------------------------------------------
# Minimal headless OpenAI-compatible tool-calling agent for benchmark modes
# ------------------------------------------------------------------------------
def _load_skills_context(skills_dir: Path = DEFAULT_SKILLS_DIR) -> str:
    chunks: list[str] = []
    for name in (
        "firebird-workflow",
        "firebird-sql-dialect",
        "firebird-psql-patterns",
        "firebird-performance",
    ):
        md = skills_dir / name / "SKILL.md"
        if md.is_file():
            chunks.append(md.read_text(encoding="utf-8"))
    return "\n\n---\n\n".join(chunks)


def _build_system_prompt(mode: EvalMode, settings: HarnessSettings) -> str:
    if mode is EvalMode.BASELINE:
        tbls = search_objects(settings, "", object_types=["table"], limit=50)
        names = ", ".join(o["name"] for o in tbls.get("objects", []))
        return (
            "You are a SQL developer working with Firebird 5.0.\n"
            f"Available tables: {names}.\n"
            "Reply with the final SQL/PSQL query inside a single ```sql ... ``` fenced block."
        )

    if mode is EvalMode.SKILLS:
        tbls = search_objects(settings, "", object_types=["table"], limit=50)
        names = ", ".join(o["name"] for o in tbls.get("objects", []))
        skills = _load_skills_context()
        return (
            "You are a SQL developer working with Firebird 5.0.\n"
            f"Available tables: {names}.\n"
            "Reply with the final SQL/PSQL query inside a single ```sql ... ``` fenced block.\n\n"
            f"{skills}"
        )

    if mode is EvalMode.MINIMAL:
        return (
            render_agents_block(HarnessProfile.MINIMAL)
            + "\nReturn your verified final SQL/PSQL inside a single ```sql ... ``` block."
        )

    # EvalMode.GUIDED
    skills = _load_skills_context()
    return (
        render_agents_block(HarnessProfile.GUIDED)
        + "\nReturn your verified final SQL/PSQL inside a single ```sql ... ``` block.\n\n"
        + skills
    )


OPENAI_TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "fb_get_db_info",
            "description": "Return Firebird version, ODS, dialect, charset, and object counts.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_search_objects",
            "description": "Search user DB objects by substring in name or RDB$DESCRIPTION.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "object_types": {"type": "array", "items": {"type": "string"}},
                    "limit": {"type": "integer", "default": 20},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_get_table_schema",
            "description": "Return columns, PK, FKs, indexes (with RDB$STATISTICS), and triggers.",
            "parameters": {
                "type": "object",
                "properties": {"table_name": {"type": "string"}},
                "required": ["table_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_get_object_source",
            "description": "Return source & signature of procedure, trigger, view, or package.",
            "parameters": {
                "type": "object",
                "properties": {
                    "object_name": {"type": "string"},
                    "object_type": {"type": "string"},
                },
                "required": ["object_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_get_dependencies",
            "description": "Return bidirectional RDB$DEPENDENCIES graph.",
            "parameters": {
                "type": "object",
                "properties": {"object_name": {"type": "string"}},
                "required": ["object_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_validate_and_explain",
            "description": "Lint + PREPARE SQL (or dev rollback DDL) and return EXPLAIN PLAN.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_sample_query",
            "description": "Run read-only SELECT (max 20 rows) with masking and MON$ I/O stats.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string"},
                    "limit": {"type": "integer", "default": 20},
                },
                "required": ["sql"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fb_get_health_snapshot",
            "description": "Return MON$ OIT/OAT gap and active sessions snapshot.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


def _dispatch_tool(name: str, args: dict[str, Any], settings: HarnessSettings) -> dict[str, Any]:
    if name == "fb_get_db_info":
        return get_db_info(settings)
    if name == "fb_search_objects":
        return search_objects(
            settings,
            args.get("query", ""),
            object_types=args.get("object_types"),
            limit=int(args.get("limit", 20)),
        )
    if name == "fb_get_table_schema":
        return get_table_schema(settings, args.get("table_name", ""))
    if name == "fb_get_object_source":
        return get_object_source(
            settings,
            args.get("object_name", ""),
            object_type=args.get("object_type"),
        )
    if name == "fb_get_dependencies":
        return get_dependencies(settings, args.get("object_name", ""))
    if name == "fb_validate_and_explain":
        return validate_and_explain(args.get("sql", ""), settings)
    if name == "fb_sample_query":
        return sample_query(
            sql=args.get("sql", ""),
            settings=settings,
            limit=int(args.get("limit", 20)),
        )
    if name == "fb_get_health_snapshot":
        return get_health_snapshot(settings)
    return {"ok": False, "error": f"Unknown tool: {name}"}


def _run_llm_task(
    task: EvalTaskSpec,
    *,
    mode: EvalMode,
    model: str,
    base_url: str | None,
    api_key: str | None,
    settings: HarnessSettings,
    max_turns: int = 10,
) -> EvalTaskOutput:
    t0 = time.perf_counter()
    if mode is EvalMode.REFERENCE:
        return EvalTaskOutput(
            sql=task.reference_sql.strip(),
            raw_response=f"```sql\n{task.reference_sql.strip()}\n```",
            trajectory=[],
            iterations=1,
            total_tokens=0,
            latency_sec=round(time.perf_counter() - t0, 3),
        )

    from openai import OpenAI

    resolved_key = (
        api_key
        or os.environ.get("EVAL_LLM_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or "ollama"
    )
    resolved_url = base_url or os.environ.get("EVAL_LLM_BASE_URL") or None
    client = OpenAI(base_url=resolved_url, api_key=resolved_key)

    task_cfg = _settings_for_task(settings, task)
    use_tools = mode in (EvalMode.MINIMAL, EvalMode.GUIDED)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": _build_system_prompt(mode, task_cfg)},
        {"role": "user", "content": task.prompt.strip()},
    ]

    trajectory: list[dict[str, Any]] = []
    total_tokens = 0
    iterations = 0
    final_text = ""

    for turn in range(1, (max_turns if use_tools else 1) + 1):
        iterations = turn
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.0,
        }
        if use_tools:
            kwargs["tools"] = OPENAI_TOOLS_SCHEMA
            kwargs["tool_choice"] = "auto"

        resp = client.chat.completions.create(**kwargs)
        if resp.usage and resp.usage.total_tokens:
            total_tokens += int(resp.usage.total_tokens)

        msg = resp.choices[0].message
        content = msg.content or ""
        tool_calls = msg.tool_calls or []

        if not tool_calls:
            final_text = content
            break

        messages.append(
            {
                "role": "assistant",
                "content": content,
                "tool_calls": [tc.model_dump() for tc in tool_calls],
            }
        )

        for tc in tool_calls:
            fn_name = tc.function.name
            try:
                fn_args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                fn_args = {}
            tool_result = _dispatch_tool(fn_name, fn_args, task_cfg)
            trajectory.append(
                {
                    "turn": turn,
                    "tool": fn_name,
                    "args": fn_args,
                    "ok": tool_result.get("ok"),
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(tool_result, ensure_ascii=False),
                }
            )

    return EvalTaskOutput(
        sql=extract_sql_from_response(final_text),
        raw_response=final_text,
        trajectory=trajectory,
        iterations=iterations,
        total_tokens=total_tokens,
        latency_sec=round(time.perf_counter() - t0, 3),
    )


def run_eval_suite(
    *,
    mode: EvalMode,
    model: str = "reference-oracle",
    base_url: str | None = None,
    api_key: str | None = None,
    max_turns: int = 10,
    tasks_dir: Path | None = None,
    results_dir: Path | None = None,
    limit: int | None = None,
    save_results: bool = True,
    settings: HarnessSettings | None = None,
) -> dict[str, Any]:
    """Execute the Firebird 5.0 benchmark suite via `pydantic-evals` and persist results."""
    cfg = settings or HarnessSettings()
    tasks = load_eval_tasks(tasks_dir)
    if limit is not None:
        tasks = tasks[:limit]

    cache = _SharedEvalCache(settings=cfg)
    cases = [
        Case(
            name=t.id,
            inputs=t,
            metadata={"category": t.category, "difficulty": t.difficulty},
        )
        for t in tasks
    ]

    dataset = Dataset[EvalTaskSpec, EvalTaskOutput, dict[str, Any]](
        name=f"firebird-harness-{mode.value}",
        cases=cases,
        evaluators=[
            PreparePassEvaluator(cache=cache),
            ResultMatchEvaluator(cache=cache),
            NoNaturalScanEvaluator(cache=cache),
            LintCleanEvaluator(cache=cache),
            IoEfficiencyEvaluator(cache=cache),
        ],
    )

    def _task_fn(task_spec: EvalTaskSpec) -> EvalTaskOutput:
        t_start = time.perf_counter()
        try:
            return _run_llm_task(
                task_spec,
                mode=mode,
                model=model,
                base_url=base_url,
                api_key=api_key,
                settings=cfg,
                max_turns=max_turns,
            )
        except Exception as exc:
            return EvalTaskOutput(
                sql="",
                raw_response="",
                trajectory=[],
                iterations=1,
                total_tokens=0,
                latency_sec=round(time.perf_counter() - t_start, 3),
                error=f"{type(exc).__name__}: {exc}",
            )

    report = dataset.evaluate_sync(_task_fn, max_concurrency=1, progress=False)

    case_records: list[dict[str, Any]] = []
    failure_counts: Counter[str] = Counter()
    for cr in report.cases:
        task_spec: EvalTaskSpec = cr.inputs
        out: EvalTaskOutput = cr.output
        try:
            metrics = cache.get(task_spec, out)
        except Exception as exc:
            metrics = {
                "prepare_ok": False,
                "lint_clean": False,
                "good_plan": False,
                "result_match": False,
                "io_efficiency": 0.0,
                "failure_category": "evaluator_error",
                "details": {"error": f"{type(exc).__name__}: {exc}"},
            }
        if metrics["failure_category"]:
            failure_counts[metrics["failure_category"]] += 1
        case_records.append(
            {
                "id": task_spec.id,
                "category": task_spec.category,
                "difficulty": task_spec.difficulty,
                "prepare_ok": metrics["prepare_ok"],
                "result_match": metrics["result_match"],
                "good_plan": metrics["good_plan"],
                "lint_clean": metrics["lint_clean"],
                "io_efficiency": metrics["io_efficiency"],
                "failure_category": metrics["failure_category"],
                "iterations": out.iterations,
                "total_tokens": out.total_tokens,
                "latency_sec": out.latency_sec,
                "sql": out.sql,
                "trajectory": out.trajectory,
                "details": metrics["details"],
            }
        )

    for fail in getattr(report, "failures", []) or []:
        task_spec = fail.inputs
        failure_counts["task_exception"] += 1
        case_records.append(
            {
                "id": task_spec.id,
                "category": task_spec.category,
                "difficulty": task_spec.difficulty,
                "prepare_ok": False,
                "result_match": False,
                "good_plan": False,
                "lint_clean": False,
                "io_efficiency": 0.0,
                "failure_category": "task_exception",
                "iterations": 1,
                "total_tokens": 0,
                "latency_sec": 0.0,
                "sql": "",
                "trajectory": [],
                "details": {"error": str(getattr(fail, "error_message", fail))},
            }
        )

    total = max(1, len(case_records))
    summary = {
        "prepare_pass_rate": round(100.0 * sum(c["prepare_ok"] for c in case_records) / total, 1),
        "exact_result_rate": round(100.0 * sum(c["result_match"] for c in case_records) / total, 1),
        "good_plan_rate": round(100.0 * sum(c["good_plan"] for c in case_records) / total, 1),
        "lint_clean_rate": round(100.0 * sum(c["lint_clean"] for c in case_records) / total, 1),
        "avg_io_efficiency": round(sum(c["io_efficiency"] for c in case_records) / total, 3),
        "avg_iterations": round(sum(c["iterations"] for c in case_records) / total, 2),
        "total_tokens": sum(c["total_tokens"] for c in case_records),
        "avg_latency_sec": round(sum(c["latency_sec"] for c in case_records) / total, 3),
        "failure_breakdown": dict(failure_counts),
    }

    payload: dict[str, Any] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "model": model,
        "mode": mode.value,
        "task_count": len(case_records),
        "summary": summary,
        "cases": case_records,
    }

    output_path: str | None = None
    if save_results:
        out_dir = results_dir or DEFAULT_RESULTS_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        ts_slug = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        safe_model = re.sub(r"[^A-Za-z0-9._-]+", "_", model).strip("_")
        file_path = out_dir / f"{ts_slug}_{safe_model}_{mode.value}.json"
        file_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        output_path = str(file_path)

    payload["result_file"] = output_path
    return payload
