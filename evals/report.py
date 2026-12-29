"""Markdown & JSON comparison report generator for `evals/results/*.json`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_RESULTS_DIR = Path(__file__).resolve().parent / "results"


def load_run_results(results_dir: Path | None = None) -> list[dict[str, Any]]:
    """Load all benchmark run JSON files sorted chronologically."""
    root = results_dir or DEFAULT_RESULTS_DIR
    if not root.is_dir():
        return []
    runs: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "summary" in data:
                data["_file"] = path.name
                runs.append(data)
        except json.JSONDecodeError:
            continue
    return runs


def render_markdown_report(runs: list[dict[str, Any]]) -> str:
    """Render a conference-ready Markdown comparison table across benchmark runs."""
    if not runs:
        return "# Firebird Agent Harness — Eval Report\n\nNo benchmark results found.\n"

    header = (
        "| Model | Mode | Tasks | PREPARE % | Exact Result % | Good Plan % "
        "| Lint Clean % | IO Eff | Avg Iters | Tokens | Avg Latency (s) |"
    )
    lines = [
        "# Firebird Agent Harness — Benchmark Comparison Report",
        "",
        header,
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for run in runs:
        s = run["summary"]
        lines.append(
            f"| `{run['model']}` | `{run['mode']}` | {run['task_count']} "
            f"| {s['prepare_pass_rate']:.1f}% "
            f"| {s['exact_result_rate']:.1f}% "
            f"| {s['good_plan_rate']:.1f}% "
            f"| {s['lint_clean_rate']:.1f}% "
            f"| {s['avg_io_efficiency']:.2f} "
            f"| {s['avg_iterations']:.2f} "
            f"| {s['total_tokens']:,} "
            f"| {s['avg_latency_sec']:.2f} |"
        )

    lines.extend(["", "## Failure Breakdown by Run", ""])
    has_failures = False
    for run in runs:
        fb = run["summary"].get("failure_breakdown") or {}
        if fb:
            has_failures = True
            parts = ", ".join(f"`{k}`={v}" for k, v in sorted(fb.items()))
            lines.append(f"- **`{run['model']}` (`{run['mode']}`):** {parts}")
    if not has_failures:
        lines.append("- No failures recorded across loaded runs.")

    return "\n".join(lines) + "\n"


def generate_report(
    results_dir: Path | None = None,
    output_path: Path | None = None,
) -> str:
    """Load results from `results_dir`, render Markdown, and optionally write to `output_path`."""
    runs = load_run_results(results_dir)
    md = render_markdown_report(runs)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(md, encoding="utf-8")
    return md
