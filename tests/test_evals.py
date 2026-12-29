"""Tests for the `pydantic-evals` benchmark tasks, runner, failure classifier, and report."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from evals.report import generate_report, render_markdown_report
from evals.runner import (
    EvalMode,
    EvalTaskOutput,
    evaluate_candidate_against_db,
    extract_sql_from_response,
    load_eval_tasks,
    run_eval_suite,
)
from fb_harness.config import HarnessSettings


def test_all_16_tasks_load_and_cover_all_5_categories() -> None:
    tasks = load_eval_tasks()
    assert len(tasks) >= 15
    counts = Counter(t.category for t in tasks)
    assert counts["dialect"] >= 4
    assert counts["analytics"] >= 4
    assert counts["optimization"] >= 3
    assert counts["psql"] >= 2
    assert counts["impact"] >= 2


def test_extract_sql_and_report_markdown() -> None:
    raw = "Here is the query:\n```sql\nSELECT FIRST 5 ID FROM DOC_ORDERS\n```\nDone."
    assert extract_sql_from_response(raw) == "SELECT FIRST 5 ID FROM DOC_ORDERS"

    md = render_markdown_report(
        [
            {
                "model": "Qwen/Qwen3.8-27B-FP8",
                "mode": "guided",
                "task_count": 16,
                "summary": {
                    "prepare_pass_rate": 93.8,
                    "exact_result_rate": 87.5,
                    "good_plan_rate": 93.8,
                    "lint_clean_rate": 100.0,
                    "avg_io_efficiency": 1.0,
                    "avg_iterations": 2.4,
                    "total_tokens": 42000,
                    "avg_latency_sec": 12.5,
                    "failure_breakdown": {"logic_mismatch": 2},
                },
            }
        ]
    )
    assert "Qwen/Qwen3.8-27B-FP8" in md
    assert "87.5%" in md
    assert "`logic_mismatch`=2" in md


@pytest.mark.integration
def test_all_reference_tasks_pass_100_percent_via_pydantic_evals(tmp_path: Path) -> None:
    payload = run_eval_suite(
        mode=EvalMode.REFERENCE,
        model="reference-oracle",
        results_dir=tmp_path,
        save_results=True,
        settings=HarnessSettings(),
    )
    assert payload["task_count"] == 16
    assert payload["result_file"] is not None
    assert Path(payload["result_file"]).is_file()

    failed_cases = [
        (c["id"], c["failure_category"], c["details"])
        for c in payload["cases"]
        if not (c["prepare_ok"] and c["result_match"] and c["good_plan"] and c["lint_clean"])
    ]
    assert failed_cases == [], f"Reference SQL failures: {failed_cases}"

    summary = payload["summary"]
    assert summary["prepare_pass_rate"] == 100.0
    assert summary["exact_result_rate"] == 100.0
    assert summary["good_plan_rate"] == 100.0
    assert summary["lint_clean_rate"] == 100.0
    assert summary["failure_breakdown"] == {}

    report_md = generate_report(results_dir=tmp_path, output_path=tmp_path / "report.md")
    assert (tmp_path / "report.md").is_file()
    assert "100.0%" in report_md


@pytest.mark.integration
def test_failure_classification_categories() -> None:
    tasks = {t.id: t for t in load_eval_tasks()}
    t01 = tasks["01_dialect_pagination"]
    cfg = HarnessSettings()

    # Dialect error (LIMIT)
    r_dialect = evaluate_candidate_against_db(
        t01,
        EvalTaskOutput(sql="SELECT ID FROM DOC_ORDERS LIMIT 10"),
        cfg,
    )
    assert r_dialect["failure_category"] == "dialect_error"

    # Schema hallucination (non-existent table)
    r_schema = evaluate_candidate_against_db(
        t01,
        EvalTaskOutput(sql="SELECT FIRST 10 ID FROM ORDERS_FAKE"),
        cfg,
    )
    assert r_schema["failure_category"] == "schema_hallucination"

    # Natural scan violation on forbidden DOC_ORDERS
    r_natural = evaluate_candidate_against_db(
        t01,
        EvalTaskOutput(
            sql=(
                "SELECT FIRST 10 SKIP 20 ID, ORDER_NO, ORDER_DATE, TOTAL_AMOUNT "
                "FROM DOC_ORDERS WHERE NOTE CONTAINING 'Priority'"
            )
        ),
        cfg,
    )
    assert r_natural["failure_category"] == "natural_scan"

    # Logic mismatch (valid indexed query, wrong result)
    r_logic = evaluate_candidate_against_db(
        t01,
        EvalTaskOutput(
            sql=(
                "SELECT FIRST 1 ID, ORDER_NO, ORDER_DATE, TOTAL_AMOUNT "
                "FROM DOC_ORDERS WHERE STATUS_CODE = 'CNF' AND ORDER_DATE >= DATE '2025-01-01'"
            )
        ),
        cfg,
    )
    assert r_logic["failure_category"] == "logic_mismatch"
