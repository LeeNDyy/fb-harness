# ruff: noqa: E501, RUF001
"""Generate clean, publication-grade SVG benchmark charts for Firebird Agent Harness.

Pure Python (zero external dependencies). Writes 4 SVGs into `docs/assets/benchmarks/`:
  1. 01_accuracy_before_after.svg   — PREPARE % and Exact Result % (baseline vs harness)
  2. 02_plan_and_io_efficiency.svg  — Good Plan % and IO Efficiency (MON$IO_STATS)
  3. 03_failure_elimination.svg     — Failure breakdown across 48 baseline vs 48 harness runs
  4. 04_accuracy_vs_cost.svg        — Exact Result % vs token budget & iterations trajectory
"""

from __future__ import annotations

from html import escape
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "assets" / "benchmarks"

FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'

# Measured data on Firebird 5.0.4 (16 tasks, mini-ERP DB 142 841 rows)
MODELS = [
    {
        "key": "sol",
        "label": "gpt-6.2-sol",
        "sub": "Codex · minimal",
        "mode": "minimal",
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
        "base_steps": 1.00,
        "harn_steps": 5.44,
        "base_lat": 9.83,
        "harn_lat": 21.57,
        "delta_badge": "+43.8 п.п. (×1.9)",
        "color": "#2563eb",
    },
    {
        "key": "astra",
        "label": "gpt-6.3-astra",
        "sub": "Codex · minimal",
        "mode": "minimal",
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
        "base_steps": 1.00,
        "harn_steps": 4.94,
        "base_lat": 9.43,
        "harn_lat": 25.98,
        "delta_badge": "+31.3 п.п. (×1.5)",
        "color": "#7c3aed",
    },
    {
        "key": "qwen",
        "label": "Qwen3.8-27B-FP8",
        "sub": "RedCode · guided (open-weight)",
        "mode": "guided",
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
        "base_steps": 1.00,
        "harn_steps": 7.25,
        "base_lat": 70.15,
        "harn_lat": 275.91,
        "delta_badge": "+56.3 п.п. (×2.5!)",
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
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="16" '
        f'fill="#ffffff" stroke="#e2e8f0" stroke-width="1"/>\n'
        f"{body}\n"
        f"</svg>\n"
    )


def _text(
    x: float,
    y: float,
    content: str,
    size: int = 13,
    weight: str = "400",
    fill: str = "#0f172a",
    anchor: str = "start",
) -> str:
    return (
        f'  <text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}">{escape(content)}</text>'
    )


def chart_01_accuracy_before_after() -> str:
    """Grouped bar chart: PREPARE % and Exact Result % — baseline vs harness."""
    w, h = 960, 560
    pad_l, pad_r, pad_t, pad_b = 74, 36, 178, 94
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    parts: list[str] = []
    parts.append(_text(36, 40, "Точность и валидация SQL/PSQL: без харнеса vs с харнесом", 20, "700", "#0f172a"))
    parts.append(
        _text(
            36,
            64,
            "Firebird 5.0.4 · 16 эталонных задач (142 841 строка) · Open-weight 27B + харнес превосходит голые frontier-модели",
            12.5,
            "400",
            "#475569",
        )
    )

    # Legend row (cleanly above delta pills!)
    legend = [
        ("#fda4af", "#e11d48", "PREPARE % (без харнеса)", 36),
        ("#e11d48", "#be123c", "Exact Result % (без харнеса)", 246),
        ("#6ee7b7", "#059669", "PREPARE % (с харнесом)", 486),
        ("#059669", "#047857", "Exact Result % (с харнесом)", 694),
    ]
    ly = 84
    for fill_c, stroke_c, lbl, lx in legend:
        parts.append(
            f'  <rect x="{lx}" y="{ly}" width="14" height="14" rx="3" fill="{fill_c}" stroke="{stroke_c}" stroke-width="1"/>'
        )
        parts.append(_text(lx + 20, ly + 11.5, lbl, 12, "500", "#334155"))

    def y_pos(val: float) -> float:
        return pad_t + plot_h * (1.0 - val / 100.0)

    # Horizontal gridlines
    for tick in (0, 20, 40, 60, 80, 100):
        yy = y_pos(tick)
        stroke = "#cbd5e1" if tick == 0 else "#e2e8f0"
        dash = "" if tick == 0 else ' stroke-dasharray="4 4"'
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="{stroke}" stroke-width="1"{dash}/>')
        parts.append(_text(pad_l - 12, yy + 4, f"{tick}%", 12, "500", "#64748b", "end"))

    # Reference dashed line at 62.5% (best frontier baseline)
    y_ref = y_pos(62.5)
    parts.append(
        f'  <line x1="{pad_l}" y1="{y_ref:.1f}" x2="{w - pad_r}" y2="{y_ref:.1f}" '
        f'stroke="#4f46e5" stroke-width="1.5" stroke-dasharray="6 4"/>'
    )
    # Place ref pill neatly above Qwen's baseline bars (where there is open white space)
    pill_ref_x = w - pad_r - 252
    parts.append(
        f'  <rect x="{pill_ref_x}" y="{y_ref - 24:.1f}" width="250" height="20" rx="5" fill="#eef2ff" stroke="#c7d2fe"/>'
    )
    parts.append(
        _text(
            pill_ref_x + 125,
            y_ref - 10,
            "Лучший frontier без харнеса: 62.5%",
            11,
            "700",
            "#4338ca",
            "middle",
        )
    )

    # 3 model clusters
    group_w = plot_w / len(MODELS)
    bar_w = 38
    inner_gap = 6
    pair_gap = 18

    for idx, m in enumerate(MODELS):
        cx = pad_l + group_w * (idx + 0.5)
        total_bars_w = bar_w * 4 + inner_gap * 2 + pair_gap
        x0 = cx - total_bars_w / 2

        bars = [
            (x0, m["base_prep"], "#fda4af", "#e11d48", "#9f1239"),
            (x0 + bar_w + inner_gap, m["base_exact"], "#e11d48", "#be123c", "#9f1239"),
            (x0 + 2 * bar_w + inner_gap + pair_gap, m["harn_prep"], "#6ee7b7", "#059669", "#065f46"),
            (x0 + 3 * bar_w + 2 * inner_gap + pair_gap, m["harn_exact"], "#059669", "#047857", "#065f46"),
        ]
        for bx, val, fc, sc, tc in bars:
            by = y_pos(val)
            bh = y_pos(0) - by
            parts.append(
                f'  <rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w}" height="{bh:.1f}" rx="5" '
                f'fill="{fc}" stroke="{sc}" stroke-width="1"/>'
            )
            lbl = "100%" if val >= 99.9 else f"{val:.1f}%"
            parts.append(_text(bx + bar_w / 2, by - 7, lbl, 11.5, "700", tc, "middle"))

        # Delta pill cleanly between legend (y=98) and 100% labels (y=171) -> y=118..144!
        pill_w = 148
        pill_y = 118
        pill_bg = "#fef3c7" if m["mode"] == "guided" else "#ecfdf5"
        pill_st = "#f59e0b" if m["mode"] == "guided" else "#10b981"
        pill_tx = "#92400e" if m["mode"] == "guided" else "#065f46"
        parts.append(
            f'  <rect x="{cx - pill_w / 2:.1f}" y="{pill_y}" width="{pill_w}" height="26" rx="13" '
            f'fill="{pill_bg}" stroke="{pill_st}" stroke-width="1.3"/>'
        )
        parts.append(_text(cx, pill_y + 17, m["delta_badge"], 12, "700", pill_tx, "middle"))

        # X-axis model labels
        parts.append(_text(cx, y_pos(0) + 28, m["label"], 14, "700", "#0f172a", "middle"))
        parts.append(_text(cx, y_pos(0) + 46, m["sub"], 12, "500", "#64748b", "middle"))

    parts.append(
        _text(
            36,
            h - 18,
            "Примечание: в minimal/guided у всех 3 моделей 15/16 строгое совпадение и 16/16 успешная компиляция PREPARE (0 галлюцинаций схемы).",
            11.5,
            "400",
            "#64748b",
        )
    )
    return _svg_wrap(w, h, "\n".join(parts))


def chart_02_plan_and_io_efficiency() -> str:
    """Two-panel chart: Good Plan % (left) and Avg IO Efficiency (right)."""
    w, h = 960, 470
    parts: list[str] = []

    parts.append(_text(36, 40, "Производительность SQL: индексные планы и экономия диска (MON$IO_STATS)", 19, "700", "#0f172a"))
    parts.append(
        _text(
            36,
            64,
            "Без харнеса модели падают или промахиваются мимо индексов; с харнесом все 3 достигают 100% Good Plan и обходят эталон по IO",
            12.5,
            "400",
            "#475569",
        )
    )

    parts.append('  <rect x="36" y="84" width="14" height="14" rx="3" fill="#fb7185" stroke="#e11d48"/>')
    parts.append(_text(56, 95.5, "Без харнеса (baseline)", 12, "600", "#334155"))
    parts.append('  <rect x="230" y="84" width="14" height="14" rx="3" fill="#10b981" stroke="#059669"/>')
    parts.append(_text(250, 95.5, "С харнесом (minimal / guided)", 12, "600", "#334155"))

    panels = [
        {
            "title": "Good Plan % (без NATURAL на фактах)",
            "x0": 68,
            "x1": 455,
            "max_v": 100.0,
            "ticks": [0, 25, 50, 75, 100],
            "fmt": lambda v: f"{int(v)}%",
            "val_fmt": lambda v: "100%" if v >= 99.9 else f"{v:.1f}%",
            "k_base": "base_plan",
            "k_harn": "harn_plan",
            "ref_line": None,
        },
        {
            "title": "Avg IO Efficiency (ref_reads / cand_reads)",
            "x0": 538,
            "x1": 925,
            "max_v": 1.25,
            "ticks": [0.0, 0.25, 0.50, 0.75, 1.00, 1.25],
            "fmt": lambda v: f"{v:.2f}",
            "val_fmt": lambda v: f"{v:.3f}",
            "k_base": "base_io",
            "k_harn": "harn_io",
            "ref_line": (1.0, "1.00 = эталон"),
        },
    ]

    pad_t, pad_b = 152, 86
    plot_h = h - pad_t - pad_b

    for p in panels:
        pw = p["x1"] - p["x0"]
        parts.append(_text((p["x0"] + p["x1"]) / 2, 128, p["title"], 13.5, "700", "#1e293b", "middle"))

        def y_fn(val: float, max_v: float = p["max_v"]) -> float:
            return pad_t + plot_h * (1.0 - val / max_v)

        for t in p["ticks"]:
            yy = y_fn(t)
            stroke = "#cbd5e1" if t == 0 else "#e2e8f0"
            dash = "" if t == 0 else ' stroke-dasharray="4 4"'
            parts.append(f'  <line x1="{p["x0"]}" y1="{yy:.1f}" x2="{p["x1"]}" y2="{yy:.1f}" stroke="{stroke}" stroke-width="1"{dash}/>')
            parts.append(_text(p["x0"] - 10, yy + 4, p["fmt"](t), 11.5, "500", "#64748b", "end"))

        if p["ref_line"] is not None:
            rv, rlbl = p["ref_line"]
            ry = y_fn(rv)
            parts.append(
                f'  <line x1="{p["x0"]}" y1="{ry:.1f}" x2="{p["x1"]}" y2="{ry:.1f}" '
                f'stroke="#4f46e5" stroke-width="1.6" stroke-dasharray="6 4"/>'
            )
            # Place pill at top-right of right panel (above 1.25 line area -> clean white space!)
            parts.append(
                f'  <rect x="{p["x1"] - 102}" y="{pad_t - 4}" width="100" height="18" rx="4" fill="#eef2ff" stroke="#c7d2fe"/>'
            )
            parts.append(_text(p["x1"] - 52, pad_t + 8.5, rlbl, 10.5, "700", "#4338ca", "middle"))

        gw = pw / len(MODELS)
        bw = 36
        gap = 10
        for idx, m in enumerate(MODELS):
            cx = p["x0"] + gw * (idx + 0.5)
            bx1 = cx - bw - gap / 2
            bx2 = cx + gap / 2

            v1 = m[p["k_base"]]
            v2 = m[p["k_harn"]]
            y1, y2 = y_fn(v1), y_fn(v2)
            y0 = y_fn(0)

            parts.append(f'  <rect x="{bx1:.1f}" y="{y1:.1f}" width="{bw}" height="{y0 - y1:.1f}" rx="5" fill="#fb7185" stroke="#e11d48"/>')
            parts.append(_text(bx1 + bw / 2, y1 - 6, p["val_fmt"](v1), 11.5, "700", "#9f1239", "middle"))

            parts.append(f'  <rect x="{bx2:.1f}" y="{y2:.1f}" width="{bw}" height="{y0 - y2:.1f}" rx="5" fill="#10b981" stroke="#059669"/>')
            parts.append(_text(bx2 + bw / 2, y2 - 6, p["val_fmt"](v2), 11.5, "700", "#065f46", "middle"))

            short_lbl = "Qwen 27B" if m["key"] == "qwen" else m["label"]
            parts.append(_text(cx, y0 + 24, short_lbl, 12.5, "700", "#0f172a", "middle"))
            parts.append(_text(cx, y0 + 40, m["mode"], 11, "500", "#64748b", "middle"))

    parts.append(
        _text(
            36,
            h - 16,
            "Значение IO Efficiency > 1.0 означает, что проверенный через fb_validate_and_explain запрос читает меньше страниц БД, чем эталонный SQL.",
            11.5,
            "400",
            "#64748b",
        )
    )
    return _svg_wrap(w, h, "\n".join(parts))


def chart_03_failure_elimination() -> str:
    """Horizontal bar breakdown of failure classes eliminated by the harness (48 vs 48 runs)."""
    w, h = 960, 480
    parts: list[str] = []

    parts.append(_text(36, 40, "Какие ошибки полностью устраняет харнес (суммарно по 3 моделям)", 19.5, "700", "#0f172a"))
    parts.append(
        _text(
            36,
            64,
            "48 запусков без харнеса (25 сбоев · 52%) vs 48 запусков с харнесом (3 расхождения · 6%) — снижение ошибок в 8.3 раза",
            12.5,
            "400",
            "#475569",
        )
    )

    # Summary KPI callout pills on top right
    parts.append('  <rect x="618" y="82" width="148" height="30" rx="8" fill="#fff1f2" stroke="#fda4af"/>')
    parts.append(_text(692, 101.5, "Baseline: 25 сбоев", 12, "700", "#be123c", "middle"))
    parts.append('  <rect x="776" y="82" width="152" height="30" rx="8" fill="#ecfdf5" stroke="#6ee7b7"/>')
    parts.append(_text(852, 101.5, "Harness: 3 (×8.3 ↓)", 12, "700", "#047857", "middle"))

    # Legend left
    parts.append('  <rect x="36" y="90" width="14" height="14" rx="3" fill="#e11d48"/>')
    parts.append(_text(56, 101.5, "Без харнеса (baseline, n=48)", 12, "600", "#334155"))
    parts.append('  <rect x="266" y="90" width="14" height="14" rx="3" fill="#059669"/>')
    parts.append(_text(286, 101.5, "С харнесом (minimal/guided, n=48)", 12, "600", "#334155"))

    rows = [
        (
            "Галлюцинации схемы",
            "SQLCODE -206 (выдуманные колонки и RDB$)",
            12,
            0,
            "−100% (устранено)",
        ),
        (
            "Ошибки диалекта и PSQL",
            "SQLCODE -104, SET TERM в DSQL, FB010",
            10,
            0,
            "−100% (устранено)",
        ),
        (
            "Нарушения линтера",
            "Антипаттерны Firebird (FB001–FB010)",
            1,
            0,
            "−100% (устранено)",
        ),
        (
            "Логические расхождения",
            "2× разделитель ',' vs ', ' в LIST() + 1× LEFT JOIN",
            2,
            3,
            "Валидный PREPARE + план",
        ),
    ]

    x_left = 304
    x_right = 736
    max_val = 14.0
    bar_h = 22
    row_gap = 70
    y_start = 142
    y_bottom = y_start + row_gap * 3 + 54

    # Vertical gridlines
    for tick in (0, 2, 4, 6, 8, 10, 12, 14):
        xx = x_left + (x_right - x_left) * (tick / max_val)
        stroke = "#cbd5e1" if tick == 0 else "#e2e8f0"
        dash = "" if tick == 0 else ' stroke-dasharray="4 4"'
        parts.append(f'  <line x1="{xx:.1f}" y1="{y_start - 10}" x2="{xx:.1f}" y2="{y_bottom}" stroke="{stroke}" stroke-width="1"{dash}/>')
        parts.append(_text(xx, y_bottom + 20, str(tick), 11.5, "500", "#64748b", "middle"))

    for idx, (title, sub, v_base, v_harn, note) in enumerate(rows):
        ry = y_start + idx * row_gap
        parts.append(_text(x_left - 16, ry + 16, title, 13.5, "700", "#0f172a", "end"))
        parts.append(_text(x_left - 16, ry + 34, sub, 11, "400", "#64748b", "end"))

        wb = (x_right - x_left) * (v_base / max_val)
        parts.append(f'  <rect x="{x_left}" y="{ry}" width="{wb:.1f}" height="{bar_h}" rx="5" fill="#e11d48"/>')
        parts.append(_text(x_left + wb + 8, ry + 15.5, str(v_base), 12.5, "700", "#9f1239"))

        wh = (x_right - x_left) * (v_harn / max_val)
        if v_harn == 0:
            parts.append(f'  <rect x="{x_left}" y="{ry + bar_h + 4}" width="6" height="{bar_h}" rx="3" fill="#10b981"/>')
            parts.append(_text(x_left + 14, ry + bar_h + 19.5, "0", 12.5, "700", "#047857"))
        else:
            parts.append(f'  <rect x="{x_left}" y="{ry + bar_h + 4}" width="{wh:.1f}" height="{bar_h}" rx="5" fill="#059669"/>')
            parts.append(_text(x_left + wh + 8, ry + bar_h + 19.5, str(v_harn), 12.5, "700", "#047857"))

        is_zero = v_harn == 0
        bg = "#ecfdf5" if is_zero else "#f8fafc"
        st = "#6ee7b7" if is_zero else "#cbd5e1"
        tx = "#047857" if is_zero else "#475569"
        parts.append(f'  <rect x="756" y="{ry + 10}" width="174" height="28" rx="7" fill="{bg}" stroke="{st}"/>')
        parts.append(_text(843, ry + 28, note, 11, "600", tx, "middle"))

    parts.append(_text((x_left + x_right) / 2, h - 18, "Количество проваленных задач (из 48 суммарно: 3 модели × 16 задач)", 12, "500", "#475569", "middle"))
    return _svg_wrap(w, h, "\n".join(parts))


def chart_04_accuracy_vs_cost() -> str:
    """Trajectory scatter plot: Exact Result % vs Total Tokens (baseline -> harness)."""
    w, h = 960, 500
    pad_l, pad_r, pad_t, pad_b = 80, 46, 122, 86
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b

    defs = (
        '    <marker id="arr-sol" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">\n'
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#2563eb"/>\n'
        "    </marker>\n"
        '    <marker id="arr-astra" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">\n'
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#7c3aed"/>\n'
        "    </marker>\n"
        '    <marker id="arr-qwen" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">\n'
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#d97706"/>\n'
        "    </marker>\n"
    )

    parts: list[str] = []
    parts.append(_text(36, 40, "Цена качества: зависимость точности от расхода токенов и числа шагов", 19.5, "700", "#0f172a"))
    parts.append(
        _text(
            36,
            64,
            "Стрелки показывают переход baseline (пустой круг) → с харнесом (закрашенный круг) по сумме токенов на 16 задач",
            12.5,
            "400",
            "#475569",
        )
    )

    parts.append('  <circle cx="44" cy="92" r="6" fill="#ffffff" stroke="#475569" stroke-width="2.2"/>')
    parts.append(_text(58, 96, "Без харнеса (baseline, 1 шаг)", 12, "500", "#334155"))
    parts.append('  <circle cx="268" cy="92" r="7" fill="#059669"/>')
    parts.append(_text(282, 96, "С харнесом (minimal / guided, 5–7 шагов)", 12, "600", "#334155"))

    max_tok = 400000.0
    min_y, max_y = 25.0, 108.0

    def x_fn(tok: float) -> float:
        return pad_l + plot_w * (tok / max_tok)

    def y_fn(acc: float) -> float:
        return pad_t + plot_h * (1.0 - (acc - min_y) / (max_y - min_y))

    # Highlight "Target Zone" (90%..100%)
    tz_y = y_fn(100.0)
    tz_h = y_fn(90.0) - tz_y
    parts.append(f'  <rect x="{pad_l}" y="{tz_y:.1f}" width="{plot_w}" height="{tz_h:.1f}" fill="#ecfdf5" opacity="0.8"/>')
    parts.append(_text(w - pad_r - 10, tz_y + 15, "Целевая зона ≥ 90% Exact Result", 11, "700", "#047857", "end"))

    # Gridlines Y
    for acc in (30, 40, 50, 60, 70, 80, 90, 100):
        yy = y_fn(acc)
        parts.append(f'  <line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="4 4"/>')
        parts.append(_text(pad_l - 12, yy + 4, f"{acc}%", 12, "500", "#64748b", "end"))

    # Gridlines X
    for tk in (0, 50000, 100000, 150000, 200000, 250000, 300000, 350000, 400000):
        xx = x_fn(tk)
        parts.append(f'  <line x1="{xx:.1f}" y1="{pad_t}" x2="{xx:.1f}" y2="{pad_t + plot_h}" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="4 4"/>')
        lbl = "0" if tk == 0 else f"{tk // 1000}k"
        parts.append(_text(xx, pad_t + plot_h + 22, lbl, 12, "500", "#64748b", "middle"))

    parts.append(f'  <line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#94a3b8" stroke-width="1.2"/>')
    parts.append(f'  <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#94a3b8" stroke-width="1.2"/>')

    # Draw arrows & points first, then labels on top so lines NEVER cross text!
    coords: dict[str, tuple[float, float, float, float]] = {}
    for m in MODELS:
        x1, y1 = x_fn(m["base_tok"]), y_fn(m["base_exact"])
        x2, y2 = x_fn(m["harn_tok"]), y_fn(m["harn_exact"])
        coords[m["key"]] = (x1, y1, x2, y2)

        dx, dy = x2 - x1, y2 - y1
        dist = (dx * dx + dy * dy) ** 0.5
        ux, uy = dx / dist, dy / dist

        parts.append(
            f'  <line x1="{x1 + ux * 8:.1f}" y1="{y1 + uy * 8:.1f}" x2="{x2 - ux * 12:.1f}" y2="{y2 - uy * 12:.1f}" '
            f'stroke="{m["color"]}" stroke-width="2.6" marker-end="url(#arr-{m["key"]})"/>'
        )
        parts.append(f'  <circle cx="{x1:.1f}" cy="{y1:.1f}" r="7" fill="#ffffff" stroke="{m["color"]}" stroke-width="2.6"/>')
        parts.append(f'  <circle cx="{x2:.1f}" cy="{y2:.1f}" r="8.5" fill="{m["color"]}" stroke="#ffffff" stroke-width="2"/>')

    # Carefully placed, zero-overlap labels with crisp pill backdrops
    # 1. Sol
    sx1, sy1, sx2, sy2 = coords["sol"]
    parts.append(f'  <rect x="{sx1 - 160:.1f}" y="{sy1 - 12:.1f}" width="146" height="22" rx="5" fill="#ffffff" fill-opacity="0.92" stroke="#bfdbfe"/>')
    parts.append(_text(sx1 - 87, sy1 + 3, "Sol base: 50.0% (81k)", 11, "600", "#1d4ed8", "middle"))
    parts.append(f'  <rect x="{sx2 + 14:.1f}" y="{sy2 - 11:.1f}" width="234" height="22" rx="6" fill="#eff6ff" stroke="#93c5fd"/>')
    parts.append(_text(sx2 + 131, sy2 + 4, "Sol minimal: 93.8% (134k · 5.4 шага)", 11.5, "700", "#1d4ed8", "middle"))

    # 2. Astra
    ax1, ay1, ax2, ay2 = coords["astra"]
    parts.append(f'  <rect x="{ax1 + 14:.1f}" y="{ay1 - 24:.1f}" width="166" height="22" rx="5" fill="#ffffff" fill-opacity="0.95" stroke="#ddd6fe"/>')
    parts.append(_text(ax1 + 97, ay1 - 9, "Astra base: 62.5% (103k)", 11, "600", "#5b21b6", "middle"))
    parts.append(f'  <rect x="{ax2 - 208:.1f}" y="{ay2 - 39:.1f}" width="246" height="24" rx="6" fill="#f5f3ff" stroke="#c4b5fd"/>')
    parts.append(_text(ax2 - 85, ay2 - 23, "Astra minimal: 93.8% (+3.9% токенов!)", 11.5, "700", "#5b21b6", "middle"))

    # 3. Qwen 27B
    qx1, qy1, qx2, qy2 = coords["qwen"]
    parts.append(f'  <rect x="{qx1 + 14:.1f}" y="{qy1 + 6:.1f}" width="182" height="22" rx="5" fill="#ffffff" fill-opacity="0.92" stroke="#fde68a"/>')
    parts.append(_text(qx1 + 105, qy1 + 21, "Qwen 27B base: 37.5% (48k)", 11, "600", "#92400e", "middle"))
    parts.append(f'  <rect x="{qx2 - 246:.1f}" y="{qy2 + 16:.1f}" width="256" height="24" rx="6" fill="#fffbeb" stroke="#fcd34d"/>')
    parts.append(_text(qx2 - 118, qy2 + 32, "Qwen 27B guided: 93.8% (365k · 7.3 шага)", 11.5, "700", "#92400e", "middle"))

    parts.append(_text(pad_l + plot_w / 2, h - 22, "Суммарный расход токенов на 16 задач (меньше — дешевле)", 12.5, "600", "#334155", "middle"))
    parts.append(
        f'  <text x="24" y="{pad_t + plot_h / 2:.1f}" font-size="12.5" font-weight="600" fill="#334155" '
        f'text-anchor="middle" transform="rotate(-90 24 {pad_t + plot_h / 2:.1f})">Exact Result % (выше — лучше)</text>'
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
