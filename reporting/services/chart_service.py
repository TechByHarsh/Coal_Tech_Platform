"""Render Chart.js specifications into ReportLab drawings for PDF reports.

Drawing charts natively avoids image files, extra dependencies and font issues.
"""
from reportlab.graphics.shapes import Drawing, Line, PolyLine, Rect, String, Wedge
from reportlab.lib import colors

PALETTE = [
    colors.HexColor("#173F35"),
    colors.HexColor("#B9C5BE"),
    colors.HexColor("#8E9E95"),
    colors.HexColor("#D5DDD8"),
    colors.HexColor("#6B756F"),
]

TITLE_COLOR = colors.HexColor("#1B211E")
MUTED_COLOR = colors.HexColor("#6B756F")
GRID_COLOR = colors.HexColor("#E8EBE9")


def _safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _short(value, length=15):
    text = str(value)
    return text if len(text) <= length else text[: length - 1] + "…"


def _values(spec):
    return [
        [_safe_float(v) for v in ds.get("data", [])]
        for ds in spec.get("datasets", [])
    ]


def _draw_axes(drawing, plot_x, plot_y, plot_w, plot_h, top, steps=4):
    for step in range(steps + 1):
        y = plot_y + plot_h * step / steps
        drawing.add(Line(plot_x, y, plot_x + plot_w, y, strokeColor=GRID_COLOR, strokeWidth=0.5))
        value = top * step / steps
        label = f"{value:,.0f}" if abs(value) >= 1 else f"{value:.2f}"
        drawing.add(String(plot_x - 6, y - 3, label, fontSize=7, fillColor=MUTED_COLOR, textAnchor="end"))


def _bar_chart(drawing, spec, series, plot, width):
    labels = spec.get("labels", [])
    if not labels:
        drawing.add(String(width / 2, 80, "No data available", fontSize=9, fillColor=MUTED_COLOR, textAnchor="middle"))
        return
    plot_x, plot_y, plot_w, plot_h = plot
    top = max([max(row) for row in series if row] or [1]) or 1
    top = top * 1.1
    _draw_axes(drawing, plot_x, plot_y, plot_w, plot_h, top)
    group_w = plot_w / len(labels)
    n_series = max(len(series), 1)
    bar_w = max(min(group_w * 0.7 / n_series, 28), 2)
    for i, label in enumerate(labels):
        for s_idx, row in enumerate(series):
            value = row[i] if i < len(row) else 0
            height = max((value / top) * plot_h, 0)
            x = plot_x + i * group_w + (group_w - bar_w * n_series) / 2 + s_idx * bar_w
            drawing.add(Rect(x, plot_y, bar_w - 1, height, fillColor=PALETTE[s_idx % len(PALETTE)], strokeColor=None))
        drawing.add(
            String(
                plot_x + i * group_w + group_w / 2, plot_y - 12, _short(label),
                fontSize=6.5, fillColor=MUTED_COLOR, textAnchor="middle",
            )
        )


def _line_chart(drawing, spec, series, plot):
    plot_x, plot_y, plot_w, plot_h = plot
    labels = spec.get("labels", [])
    top = max([max(row) for row in series if row] or [1]) or 1
    top *= 1.1
    _draw_axes(drawing, plot_x, plot_y, plot_w, plot_h, top)
    count = max(len(labels), 2)
    for s_idx, row in enumerate(series):
        points = []
        for i, value in enumerate(row):
            x = plot_x + plot_w * i / (count - 1)
            y = plot_y + (value / top) * plot_h
            points.extend([x, y])
            drawing.add(CirclePoint(x, y, PALETTE[s_idx % len(PALETTE)]))
        drawing.add(PolyLine(points, strokeColor=PALETTE[s_idx % len(PALETTE)], strokeWidth=1.8, fillColor=None))
    for i, label in enumerate(labels[:: max(1, len(labels) // 8)]):
        idx = i * max(1, len(labels) // 8)
        x = plot_x + plot_w * idx / (count - 1)
        drawing.add(String(x, plot_y - 12, _short(label, 10), fontSize=6.5, fillColor=MUTED_COLOR, textAnchor="middle"))


def CirclePoint(x, y, color):
    from reportlab.graphics.shapes import Circle

    return Circle(x, y, 2.2, fillColor=color, strokeColor=None)


def _pie_chart(drawing, spec, series, width, height):
    labels = spec.get("labels", [])
    row = series[0] if series else []
    total = sum(max(v, 0) for v in row)
    cx, cy, radius = width * 0.28, (height - 20) / 2 + 10, min(62, (height - 45) / 2)
    if total <= 0:
        drawing.add(String(cx, cy, "No data", fontSize=8, fillColor=MUTED_COLOR, textAnchor="middle"))
        return
    start = 90.0
    for idx, value in enumerate(row):
        extent = 360.0 * max(value, 0) / total
        if extent <= 0:
            continue
        drawing.add(
            Wedge(
                cx, cy, radius, start, start + extent,
                fillColor=PALETTE[idx % len(PALETTE)], strokeColor=colors.white, strokeWidth=1,
            )
        )
        start += extent
    legend_x = width * 0.55
    for idx, label in enumerate(labels):
        y = height - 42 - idx * 18
        if y < 12:
            break
        drawing.add(Rect(legend_x, y, 10, 8, fillColor=PALETTE[idx % len(PALETTE)], strokeColor=None))
        pct = 100 * max(row[idx] if idx < len(row) else 0, 0) / total
        drawing.add(String(legend_x + 15, y, f"{_short(label, 18)} ({pct:.1f}%)", fontSize=7.5, fillColor=TITLE_COLOR))


def chart_drawing(spec, width=470, height=205):
    """Return a ReportLab Drawing for a chart specification."""
    drawing = Drawing(width, height)
    title = spec.get("title", "Chart")
    drawing.add(String(8, height - 16, _short(title, 62), fontSize=10, fillColor=TITLE_COLOR))
    series = _values(spec)
    chart_type = spec.get("type", "bar")
    plot = (48, 32, width - 62, height - 62)
    if chart_type == "line":
        _line_chart(drawing, spec, series, plot)
    elif chart_type in ("pie", "doughnut"):
        _pie_chart(drawing, spec, series, width, height)
    else:
        _bar_chart(drawing, spec, series, plot, width)
    note = spec.get("note")
    if note:
        drawing.add(String(8, 12, _short(note, 78), fontSize=6.5, fillColor=MUTED_COLOR))
    return drawing
