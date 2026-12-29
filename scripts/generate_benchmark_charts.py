# ruff: noqa: E501
"""Generate clean, minimalist SVG benchmark charts for Firebird Agent Harness.

Pure Python (zero external dependencies). Writes 4 SVGs into `docs/assets/benchmarks/`:
  1. 01_accuracy_before_after.svg   — PREPARE % and Exact Result %
  2. 02_plan_and_io_efficiency.svg  — Good Plan % and IO Efficiency
  3. 03_failure_elimination.svg     — Errors by category (n = 48)
  4. 04_accuracy_vs_cost.svg        — Exact Result % vs Tokens
"""

from __future__ import annotations

from html import escape
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "assets" / "benchmarks"

FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'

MODELS = [
    {
        "key": "sol",
        "label": "gpt-6.2-sol",
        "short": "Sol",
        "base_prep": 56.2,
        "harn_prep": 100.0,
        "base_exact": 50.0,
        "harn_exact": 93.8,
        "base_plan": 56.2,
        "harn_plan": 100.0,
        "base_io": 0.688,
        "harn_io": 1.103,
        "base_tok": 81309,
        "harn_tok": 133822,
        "color": "#2563eb",
    },
    {
        "key": "astra",
        "label": "gpt-6.3-astra",
        "short": "Astra",
        "base_prep": 62.5,
        "harn_prep": 100.0,
        "base_exact": 62.5,
        "harn_exact": 93.8,
        "base_plan": 62.5,
        "harn_plan": 100.0,
        "base_io": 0.750,
        "harn_io": 1.086,
        "base_tok": 103353,
        "harn_tok": 107366,
        "color": "#7c3aed",
    },
    {
        "key": "qwen",
        "label": "Qwen3.8-27B",
        "short": "Qwen 27B",
        "base_prep": 43.8,
        "harn_prep": 100.0,
        "base_exact": 37.5,
        "harn_exact": 93.8,
        "base_plan": 43.8,
        "harn_plan": 100.0,
        "base_io": 0.438,
        "harn_io": 1.125,
        "base_tok": 48015,
        "harn_tok": 365154,
        "color": "#d97706",
    },
]


def _svg_wrap(width: int, height: int, body: str, defs: str = "") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img">\n'
        f"  <defs>\n"
        f"    <style>\n"
        f"      text {{ font-family: {FONT}; }}\n"
        f"    </style>\n"
        f"{defs}"
        f"  </defs>\n"
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="12" '
        f'fill="#ffffff" stroke="#e2e8f0" stroke-width="1"/>\n'
        f"{body}\n"
        f"</svg>\n"
    )


def _text(
    x: float,
    y: float,
    content: str,
    size: int = 12,
    weight: str = "400",
    fill: str = "#0f172a",
    anchor: str = "start",
) -> str:
    return (
        f'  <text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}">{escape(content)}</text>'
    )


def chart_01_accuracy_before_after() -> str:
    """Clean grouped bar chart: PREPARE % and Exact Result %."""
    w, h = 760, 400
    pad_l, pad_r, pad_t, pad_b = 64, 28, 96, 56
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    parts: list[str] = []
    parts.append(_text(32, 36, "PREPARE % & Exact Result %", 17, "700", "#0f172a"))

    legend = [
        ("#fda4af", "#e11d48", "PREPARE (baseline)", 32),
        ("#e11d48", "#be123c", "Exact (baseline)", 202),
        ("#6ee7b7", "#059669", "PREPARE (harness)", 352),
        ("#059669", "#047857", "Exact (harness)", 520),
    ]
    for fc, sc, lbl, lx in legend:
        parts.append(f'  <rect x="{lx}" y="52" width="12" height="12" rx="2.5" fill="{fc}" stroke="{sc}"/>')
        parts.append(_text(lx + 18, 62, lbl, 11.5, "500", "#475569"))

    def y_pos(val: float) -> float:
        return pad_t + plot_h * (1.0 - val / 100.0)

    for tick in (0, 25, 50, 75, 100):
        yy = y_pos(tick)
        stroke = "#cbd5e1" if tick == 0 else "#f1f5f9"
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="{stroke}" stroke-width="1"/>')
        parts.append(_text(pad_l - 10, yy + 4, f"{tick}%", 11, "500", "#64748b", "end"))

    group_w = plot_w / len(MODELS)
    bar_w = 34
    inner_gap = 5
    pair_gap = 14

    for idx, m in enumerate(MODELS):
        cx = pad_l + group_w * (idx + 0.5)
        total_w = bar_w * 4 + inner_gap * 2 + pair_gap
        x0 = cx - total_w / 2

        bars = [
            (x0, m["base_prep"], "#fda4af", "#e11d48", "#9f1239"),
            (x0 + bar_w + inner_gap, m["base_exact"], "#e11d48", "#be123c", "#9f1239"),
            (x0 + 2 * bar_w + inner_gap + pair_gap, m["harn_prep"], "#6ee7b7", "#059669", "#065f46"),
            (x0 + 3 * bar_w + 2 * inner_gap + pair_gap, m["harn_exact"], "#059669", "#047857", "#065f46"),
        ]
        for bx, val, fc, sc, tc in bars:
            by = y_pos(val)
            parts.append(
                f'  <rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w}" height="{y_pos(0) - by:.1f}" rx="4" '
                f'fill="{fc}" stroke="{sc}" stroke-width="1"/>'
            )
            lbl = "100%" if val >= 99.9 else f"{val:.1f}%"
            parts.append(_text(bx + bar_w / 2, by - 6, lbl, 10.5, "700", tc, "middle"))

        parts.append(_text(cx, y_pos(0) + 26, m["label"], 12.5, "600", "#0f172a", "middle"))

    return _svg_wrap(w, h, "\n".join(parts))


def chart_02_plan_and_io_efficiency() -> str:
    """Clean two-panel chart: Good Plan % (left) and IO Efficiency (right)."""
    w, h = 760, 380
    parts: list[str] = []

    parts.append(_text(32, 36, "Good Plan % & IO Efficiency", 17, "700", "#0f172a"))
    parts.append('  <rect x="32" y="52" width="12" height="12" rx="2.5" fill="#fb7185" stroke="#e11d48"/>')
    parts.append(_text(50, 62, "baseline", 11.5, "500", "#475569"))
    parts.append('  <rect x="130" y="52" width="12" height="12" rx="2.5" fill="#10b981" stroke="#059669"/>')
    parts.append(_text(148, 62, "harness", 11.5, "500", "#475569"))

    panels = [
        {
            "title": "Good Plan %",
            "x0": 62,
            "x1": 366,
            "max_v": 100.0,
            "ticks": [0, 25, 50, 75, 100],
            "fmt": lambda v: f"{int(v)}%",
            "val_fmt": lambda v: "100%" if v >= 99.9 else f"{v:.1f}%",
            "k_base": "base_plan",
            "k_harn": "harn_plan",
            "ref": None,
        },
        {
            "title": "IO Efficiency",
            "x0": 436,
            "x1": 732,
            "max_v": 1.25,
            "ticks": [0.0, 0.25, 0.50, 0.75, 1.00, 1.25],
            "fmt": lambda v: f"{v:.2f}",
            "val_fmt": lambda v: f"{v:.2f}",
            "k_base": "base_io",
            "k_harn": "harn_io",
            "ref": 1.0,
        },
    ]

    pad_t, pad_b = 110, 52
    plot_h = h - pad_t - pad_b

    for p in panels:
        pw = p["x1"] - p["x0"]
        parts.append(_text((p["x0"] + p["x1"]) / 2, 92, p["title"], 13, "600", "#334155", "middle"))

        def y_fn(val: float, max_v: float = p["max_v"]) -> float:
            return pad_t + plot_h * (1.0 - val / max_v)

        for t in p["ticks"]:
            yy = y_fn(t)
            stroke = "#cbd5e1" if t == 0 else "#f1f5f9"
            parts.append(f'  <line x1="{p["x0"]}" y1="{yy:.1f}" x2="{p["x1"]}" y2="{yy:.1f}" stroke="{stroke}" stroke-width="1"/>')
            parts.append(_text(p["x0"] - 8, yy + 4, p["fmt"](t), 11, "500", "#64748b", "end"))

        if p["ref"] is not None:
            ry = y_fn(p["ref"])
            parts.append(
                f'  <line x1="{p["x0"]}" y1="{ry:.1f}" x2="{p["x1"]}" y2="{ry:.1f}" '
                f'stroke="#6366f1" stroke-width="1.4" stroke-dasharray="5 4"/>'
            )

        gw = pw / len(MODELS)
        bw = 30
        gap = 8
        for idx, m in enumerate(MODELS):
            cx = p["x0"] + gw * (idx + 0.5)
            bx1 = cx - bw - gap / 2
            bx2 = cx + gap / 2
            v1, v2 = m[p["k_base"]], m[p["k_harn"]]
            y1, y2, y0 = y_fn(v1), y_fn(v2), y_fn(0)

            parts.append(f'  <rect x="{bx1:.1f}" y="{y1:.1f}" width="{bw}" height="{y0 - y1:.1f}" rx="4" fill="#fb7185" stroke="#e11d48"/>')
            parts.append(_text(bx1 + bw / 2, y1 - 5, p["val_fmt"](v1), 10.5, "700", "#9f1239", "middle"))

            parts.append(f'  <rect x="{bx2:.1f}" y="{y2:.1f}" width="{bw}" height="{y0 - y2:.1f}" rx="4" fill="#10b981" stroke="#059669"/>')
            parts.append(_text(bx2 + bw / 2, y2 - 5, p["val_fmt"](v2), 10.5, "700", "#065f46", "middle"))

            parts.append(_text(cx, y0 + 22, m["short"], 12, "600", "#0f172a", "middle"))

    return _svg_wrap(w, h, "\n".join(parts))


def chart_03_failure_elimination() -> str:
    """Clean horizontal bar chart: failures by category (48 baseline vs 48 harness)."""
    w, h = 760, 350
    parts: list[str] = []

    parts.append(_text(32, 36, "Failures by Category (n = 48)", 17, "700", "#0f172a"))
    parts.append('  <rect x="32" y="52" width="12" height="12" rx="2.5" fill="#e11d48"/>')
    parts.append(_text(50, 62, "baseline", 11.5, "500", "#475569"))
    parts.append('  <rect x="130" y="52" width="12" height="12" rx="2.5" fill="#059669"/>')
    parts.append(_text(148, 62, "harness", 11.5, "500", "#475569"))

    rows = [
        ("Schema (-206)", 12, 0),
        ("Dialect (-104)", 10, 0),
        ("Linter", 1, 0),
        ("Logic", 2, 3),
    ]

    x_left, x_right = 160, 710
    max_val = 14.0
    bar_h = 19
    row_gap = 56
    y_start = 88
    y_bottom = y_start + row_gap * 3 + 44

    for tick in (0, 2, 4, 6, 8, 10, 12, 14):
        xx = x_left + (x_right - x_left) * (tick / max_val)
        stroke = "#cbd5e1" if tick == 0 else "#f1f5f9"
        parts.append(f'  <line x1="{xx:.1f}" y1="{y_start - 6}" x2="{xx:.1f}" y2="{y_bottom}" stroke="{stroke}" stroke-width="1"/>')
        parts.append(_text(xx, y_bottom + 18, str(tick), 11, "500", "#64748b", "middle"))

    for idx, (label, vb, vh) in enumerate(rows):
        ry = y_start + idx * row_gap
        parts.append(_text(x_left - 14, ry + 23, label, 12.5, "600", "#0f172a", "end"))

        wb = (x_right - x_left) * (vb / max_val)
        parts.append(f'  <rect x="{x_left}" y="{ry}" width="{wb:.1f}" height="{bar_h}" rx="4" fill="#e11d48"/>')
        parts.append(_text(x_left + wb + 8, ry + 13.5, str(vb), 11.5, "700", "#9f1239"))

        wh = (x_right - x_left) * (vh / max_val)
        if vh == 0:
            parts.append(f'  <rect x="{x_left}" y="{ry + bar_h + 4}" width="4" height="{bar_h}" rx="2" fill="#10b981"/>')
            parts.append(_text(x_left + 12, ry + bar_h + 17.5, "0", 11.5, "700", "#047857"))
        else:
            parts.append(f'  <rect x="{x_left}" y="{ry + bar_h + 4}" width="{wh:.1f}" height="{bar_h}" rx="4" fill="#059669"/>')
            parts.append(_text(x_left + wh + 8, ry + bar_h + 17.5, str(vh), 11.5, "700", "#047857"))

    return _svg_wrap(w, h, "\n".join(parts))


def chart_04_accuracy_vs_cost() -> str:
    """Clean trajectory plot: Exact Result % vs Tokens (baseline -> harness)."""
    w, h = 760, 400
    pad_l, pad_r, pad_t, pad_b = 68, 36, 86, 62
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    defs = (
        '    <marker id="arr-sol" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#2563eb"/>\n'
        "    </marker>\n"
        '    <marker id="arr-astra" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#7c3aed"/>\n'
        "    </marker>\n"
        '    <marker id="arr-qwen" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">\n'
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#d97706"/>\n'
        "    </marker>\n"
    )

    parts: list[str] = []
    parts.append(_text(32, 36, "Exact Result % vs Tokens", 17, "700", "#0f172a"))
    parts.append('  <circle cx="38" cy="58" r="5" fill="#ffffff" stroke="#475569" stroke-width="2"/>')
    parts.append(_text(50, 62, "baseline", 11.5, "500", "#475569"))
    parts.append('  <circle cx="132" cy="58" r="5.5" fill="#059669"/>')
    parts.append(_text(144, 62, "harness", 11.5, "500", "#475569"))

    max_tok = 400000.0
    min_y, max_y = 25.0, 105.0

    def x_fn(tok: float) -> float:
        return pad_l + plot_w * (tok / max_tok)

    def y_fn(acc: float) -> float:
        return pad_t + plot_h * (1.0 - (acc - min_y) / (max_y - min_y))

    for acc in (30, 40, 50, 60, 70, 80, 90, 100):
        yy = y_fn(acc)
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#f1f5f9" stroke-width="1"/>')
        parts.append(_text(pad_l - 10, yy + 4, f"{acc}%", 11, "500", "#64748b", "end"))

    for tk in (0, 50000, 100000, 150000, 200000, 250000, 300000, 350000, 400000):
        xx = x_fn(tk)
        parts.append(f'  <line x1="{xx:.1f}" y1="{pad_t}" x2="{xx:.1f}" y2="{pad_t + plot_h}" stroke="#f1f5f9" stroke-width="1"/>')
        lbl = "0" if tk == 0 else f"{tk // 1000}k"
        parts.append(_text(xx, pad_t + plot_h + 20, lbl, 11, "500", "#64748b", "middle"))

    parts.append(f'  <line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#cbd5e1" stroke-width="1.2"/>')
    parts.append(f'  <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#cbd5e1" stroke-width="1.2"/>')

    coords: dict[str, tuple[float, float, float, float]] = {}
    for m in MODELS:
        x1, y1 = x_fn(m["base_tok"]), y_fn(m["base_exact"])
        x2, y2 = x_fn(m["harn_tok"]), y_fn(m["harn_exact"])
        coords[m["key"]] = (x1, y1, x2, y2)

        dx, dy = x2 - x1, y2 - y1
        dist = (dx * dx + dy * dy) ** 0.5
        ux, uy = dx / dist, dy / dist
        parts.append(
            f'  <line x1="{x1 + ux * 7:.1f}" y1="{y1 + uy * 7:.1f}" x2="{x2 - ux * 10:.1f}" y2="{y2 - uy * 10:.1f}" '
            f'stroke="{m["color"]}" stroke-width="2.2" marker-end="url(#arr-{m["key"]})"/>'
        )
        parts.append(f'  <circle cx="{x1:.1f}" cy="{y1:.1f}" r="6" fill="#ffffff" stroke="{m["color"]}" stroke-width="2.4"/>')
        parts.append(f'  <circle cx="{x2:.1f}" cy="{y2:.1f}" r="7" fill="{m["color"]}" stroke="#ffffff" stroke-width="1.8"/>')

    # Ultra-clean short labels right beside the solid endpoints
    _, _, sx2, sy2 = coords["sol"]
    _, _, ax2, ay2 = coords["astra"]
    _, _, qx2, qy2 = coords["qwen"]

    parts.append(_text(ax2 - 12, ay2 - 12, "Astra", 12, "700", "#7c3aed", "end"))
    parts.append(_text(sx2 + 12, sy2 + 4, "Sol", 12, "700", "#2563eb", "start"))
    parts.append(_text(qx2, qy2 - 14, "Qwen 27B", 12, "700", "#d97706", "middle"))

    parts.append(_text(pad_l + plot_w / 2, h - 14, "Total Tokens (16 tasks)", 11.5, "600", "#475569", "middle"))
    parts.append(
        f'  <text x="18" y="{pad_t + plot_h / 2:.1f}" font-size="11.5" font-weight="600" fill="#475569" '
        f'text-anchor="middle" transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})">Exact Result %</text>'
    )
    return _svg_wrap(w, h, "\n".join(parts), defs=defs)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    charts = {
        "01_accuracy_before_after.svg": chart_01_accuracy_before_after(),
        "02_plan_and_io_efficiency.svg": chart_02_plan_and_io_efficiency(),
        "03_failure_elimination.svg": chart_03_failure_elimination(),
        "04_accuracy_vs_cost.svg": chart_04_accuracy_vs_cost(),
    }
    for name, svg in charts.items():
        path = OUT_DIR / name
        path.write_text(svg, encoding="utf-8")
        print(f"Wrote {path} ({len(svg)} bytes)")


if __name__ == "__main__":
    main()
