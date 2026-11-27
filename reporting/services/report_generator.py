"""Professional PDF report generation using ReportLab."""
import os
from datetime import datetime
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    KeepTogether,
    PageTemplate,
    PageBreak,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from . import chart_service

PRIMARY = colors.HexColor("#173F35")
SECONDARY = colors.HexColor("#245B48")
ACCENT = colors.HexColor("#3E8E70")
MUTED = colors.HexColor("#708079")
BORDER = colors.HexColor("#E3E9E6")
WARNING = colors.HexColor("#D99A38")
DANGER = colors.HexColor("#D9534F")
BG_LIGHT = colors.HexColor("#F5F7F6")


def _logo_path(filename):
    return os.path.join(settings.BASE_DIR, "static", "img", filename)


def _styles():
    base = getSampleStyleSheet()
    return {
        "cover_title": ParagraphStyle(
            "cover_title", parent=base["Title"], fontName="Helvetica-Bold",
            fontSize=26, leading=31, textColor=PRIMARY, alignment=TA_LEFT, spaceAfter=6,
        ),
        "cover_sub": ParagraphStyle(
            "cover_sub", parent=base["Normal"], fontName="Helvetica",
            fontSize=12, leading=17, textColor=SECONDARY, spaceAfter=4,
        ),
        "h1": ParagraphStyle(
            "h1", parent=base["Heading1"], fontName="Helvetica-Bold",
            fontSize=14, leading=18, textColor=PRIMARY, spaceBefore=14, spaceAfter=6,
        ),
        "h2": ParagraphStyle(
            "h2", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=10.5, leading=14, textColor=SECONDARY, spaceBefore=8, spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "body", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.5, leading=14, textColor=colors.HexColor("#17231F"), alignment=TA_LEFT,
        ),
        "small": ParagraphStyle(
            "small", parent=base["Normal"], fontName="Helvetica",
            fontSize=8, leading=11, textColor=MUTED,
        ),
        "cell": ParagraphStyle(
            "cell", parent=base["Normal"], fontName="Helvetica", fontSize=8, leading=10.5,
        ),
        "cell_head": ParagraphStyle(
            "cell_head", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8,
            leading=10.5, textColor=colors.white,
        ),
        "disclaimer": ParagraphStyle(
            "disclaimer", parent=base["Normal"], fontName="Helvetica",
            fontSize=8, leading=11, textColor=MUTED, alignment=TA_CENTER,
        ),
    }


def _p(text, style):
    return Paragraph(escape(str(text if text is not None else "—")), style)


def _table(rows, widths, styles, header=True):
    if not rows:
        return _p("No data available.", styles["small"])
    data = []
    for r_idx, row in enumerate(rows):
        style = styles["cell_head"] if (header and r_idx == 0) else styles["cell"]
        data.append([_p(cell, style) for cell in row])
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    cmds = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if header:
        cmds.extend([
            ("BACKGROUND", (0, 0), (-1, 0), PRIMARY),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BG_LIGHT]),
        ])
    table.setStyle(TableStyle(cmds))
    return table


def _fmt(value):
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:,.2f}"
    return f"{value:,}" if isinstance(value, int) else str(value)


def _bullet_list(items, styles):
    if not items:
        return [_p("Insufficient information in the provided data.", styles["body"])]
    return [_p(f"• {item}", styles["body"]) for item in items]


def _draw_page(canvas, doc):
    canvas.saveState()
    width, height = A4
    canvas.setFillColor(PRIMARY)
    canvas.rect(0, height - 14 * mm, width, 14 * mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 8)
    canvas.drawImage(
        _logo_path("logo-mark-dark.png"),
        9 * mm, height - 12 * mm, 8 * mm, 8 * mm, mask="auto",
    )
    canvas.drawString(19 * mm, height - 9 * mm, "CoalReport AI")
    canvas.setFont("Helvetica", 7.5)
    canvas.drawRightString(width - 18 * mm, height - 9 * mm, "Mining Data Analysis Report")
    canvas.setStrokeColor(BORDER)
    canvas.line(18 * mm, 14 * mm, width - 18 * mm, 14 * mm)
    canvas.setFillColor(MUTED)
    canvas.setFont("Helvetica", 7.5)
    canvas.drawString(18 * mm, 9 * mm, "Analytical aid — verify findings with qualified reviewers")
    canvas.drawRightString(width - 18 * mm, 9 * mm, f"Page {doc.page}")
    canvas.restoreState()


def build_report_story(dataset, analysis, insights, ai_status, report_type="full"):
    styles = _styles()
    overview = analysis.get("overview", {})
    stats = analysis.get("statistical_summary", {})
    missing = analysis.get("missing_values_summary", {})
    duplicates = analysis.get("duplicate_summary", {})
    outliers = analysis.get("outlier_summary", {})
    mining = analysis.get("mining_insights", {})
    columns_info = analysis.get("column_information", [])
    generated = timezone.localtime(timezone.now()).strftime("%d %B %Y, %H:%M")
    author = dataset.user.get_full_name().strip() or dataset.user.username

    story = [
        Spacer(1, 22 * mm),
        Image(_logo_path("logo-mark-light.png"), 20 * mm, 20 * mm),
        Spacer(1, 4 * mm),
        _p("CoalReport AI", styles["cover_sub"]),
        _p("Mining Data Analysis Report", styles["cover_title"]),
        Spacer(1, 4 * mm),
        _p(dataset.name, styles["h2"]),
        _p(f"Generated on {generated}", styles["cover_sub"]),
        _p(f"Generated by {author}", styles["cover_sub"]),
        _p(f"Report type: {'Full analysis' if report_type == 'full' else 'Summary'}", styles["cover_sub"]),
        _p(f"Insight source: {'AI-generated' if ai_status == 'ai' else 'Statistical fallback' if ai_status == 'fallback' else 'Statistical only (AI unavailable)'}", styles["cover_sub"]),
        Spacer(1, 12 * mm),
        _table(
            [["Records", "Columns", "Detected context"],
             [_fmt(overview.get("rows")), _fmt(overview.get("columns")),
              ", ".join(mining.get("domains", ["Generic"]))]],
            [55 * mm, 55 * mm, 60 * mm], styles,
        ),
        Spacer(1, 10 * mm),
        _p(
            "This document is an automated analytical aid. It does not claim any affiliation "
            "with, endorsement by, or access to datasets of the Ministry of Coal or CMPDI.",
            styles["disclaimer"],
        ),
        PageBreak(),
    ]

    # Section 1
    story.append(_p("1. Executive Summary", styles["h1"]))
    story.append(_p(insights.get("executive_summary", "No summary available."), styles["body"]))
    if insights.get("_fallback_note") and ai_status != "ai":
        story.append(Spacer(1, 2 * mm))
        story.append(_p(insights["_fallback_note"], styles["small"]))
    story.append(_p(
        "All figures in this report were computed from the uploaded file by the Python "
        "analysis engine; narrative text is an interpretation of those figures.",
        styles["small"],
    ))

    # Section 2
    story.append(_p("2. Dataset Overview", styles["h1"]))
    story.append(_table(
        [["Attribute", "Value"],
         ["Dataset name", dataset.name],
         ["File type", dataset.file_type.upper()],
         ["Uploaded", timezone.localtime(dataset.uploaded_at).strftime("%d %B %Y, %H:%M") if dataset.uploaded_at else "—"],
         ["Records", _fmt(overview.get("rows"))],
         ["Columns", _fmt(overview.get("columns"))],
         ["Numeric columns", _fmt(overview.get("numeric_columns"))],
         ["Categorical columns", _fmt(overview.get("categorical_columns"))],
         ["Date-like columns", _fmt(overview.get("date_columns"))],
         ["Column names", ", ".join(overview.get("column_names", []))[:600]],
         ], [52 * mm, 118 * mm], styles,
    ))

    if report_type == "summary":
        story.append(Spacer(1, 4 * mm))
        story.append(_p("3. Conclusion", styles["h1"]))
        story.append(_p(insights.get("conclusion", "No conclusion available."), styles["body"]))
        return story

    # Section 3
    story.append(_p("3. Statistical Analysis", styles["h1"]))
    numeric_stats = stats.get("numeric_stats", {})
    if numeric_stats:
        rows = [["Column", "Count", "Mean", "Median", "Min", "Max", "Sum", "Std"]]
        for col, values in numeric_stats.items():
            rows.append([
                _short_cell(col), _fmt(values.get("count")), _fmt(values.get("mean")),
                _fmt(values.get("median")), _fmt(values.get("min")), _fmt(values.get("max")),
                _fmt(values.get("sum")), _fmt(values.get("std")),
            ])
        story.append(_table(rows, [38 * mm, 16 * mm, 19 * mm, 19 * mm, 18 * mm, 19 * mm, 21 * mm, 20 * mm], styles))
    else:
        story.append(_p("No numeric columns were detected; generic categorical statistics apply.", styles["body"]))

    for domain, label in (
        ("production", "3.1 Production Metrics"),
        ("quality", "3.2 Coal Quality Metrics"),
        ("equipment", "3.3 Equipment Performance"),
        ("geological", "3.4 Geological Observations"),
    ):
        metrics = mining.get(domain, {}).get("metrics", {})
        if not metrics:
            continue
        story.append(_p(label, styles["h2"]))
        rows = [["Column", "Metric", "Value"]]
        for col, values in metrics.items():
            for key, value in values.items():
                rows.append([_short_cell(col), str(key).replace("_", " ").title(), _fmt(value)])
        story.append(_table(rows, [55 * mm, 55 * mm, 60 * mm], styles))
    vs = mining.get("production", {}).get("versus_target")
    if vs:
        story.append(_p("3.5 Production versus Target", styles["h2"]))
        story.append(_p(
            f"Recorded actual ({vs.get('actual_column')}): {_fmt(vs.get('actual_total'))}; "
            f"recorded target ({vs.get('target_column')}): {_fmt(vs.get('target_total'))}; "
            f"achievement: {_fmt(vs.get('achievement_percentage'))}%.",
            styles["body"],
        ))

    # Section 4
    story.append(_p("4. Data Quality Assessment", styles["h1"]))
    story.append(_table(
        [["Check", "Result"],
         ["Missing cells", f"{_fmt(missing.get('total_missing_cells'))} of {_fmt(missing.get('total_cells'))} ({missing.get('missing_percentage', 0)}%)"],
         ["Duplicate rows", _fmt(duplicates.get("duplicate_rows"))],
         ["Flagged outlier values", _fmt(outliers.get("total_flagged"))],
         ["Empty columns", ", ".join(missing.get("empty_columns", [])) or "None detected"],
         ], [55 * mm, 115 * mm], styles,
    ))
    flagged = outliers.get("flagged_columns", {})
    if flagged:
        story.append(Spacer(1, 2 * mm))
        rows = [["Column", "Flags", "Lower bound", "Upper bound"]]
        for col, values in flagged.items():
            rows.append([
                _short_cell(col), _fmt(values.get("count")),
                _fmt(values.get("lower_bound")), _fmt(values.get("upper_bound")),
            ])
        story.append(_table(rows, [55 * mm, 30 * mm, 42 * mm, 43 * mm], styles))
    story.append(Spacer(1, 2 * mm))
    story.append(_p(outliers.get("explanation", ""), styles["small"]))
    invalid = stats.get("invalid_numeric_values", {})
    if invalid:
        story.append(_p(
            "Non-numeric values detected in numeric-looking columns: "
            + ", ".join(f"{c} ({v})" for c, v in invalid.items()) + ".",
            styles["small"],
        ))

    # Section 5
    story.append(_p("5. Visualizations", styles["h1"]))
    charts = analysis.get("chart_metadata", [])[:5]
    for spec in charts:
        try:
            drawing = chart_service.chart_drawing(spec)
            story.append(KeepTogether([drawing, Spacer(1, 3 * mm)]))
        except Exception:
            continue
    if not charts:
        story.append(_p("No suitable charts were generated for this dataset.", styles["body"]))

    # Section 6
    story.append(PageBreak())
    story.append(_p("6. AI Insights", styles["h1"]))
    for key, heading in (
        ("executive_summary", "6.1 Executive Summary"),
        ("key_observations", "6.2 Key Observations"),
        ("important_trends", "6.3 Important Trends"),
        ("potential_anomalies", "6.4 Potential Anomalies"),
        ("data_quality_observations", "6.5 Data Quality Observations"),
    ):
        value = insights.get(key)
        story.append(_p(heading, styles["h2"]))
        if isinstance(value, list):
            story.extend(_bullet_list(value, styles))
        else:
            story.append(_p(value, styles["body"]))

    # Section 7
    story.append(_p("7. Recommendations for Further Review", styles["h1"]))
    story.extend(_bullet_list(insights.get("recommendations", []), styles))
    story.append(_p(
        "Recommendations are suggestions for further review only and are not official "
        "mining instructions.", styles["small"],
    ))

    # Section 8
    story.append(_p("8. Conclusion", styles["h1"]))
    story.append(_p(insights.get("conclusion", "No conclusion available."), styles["body"]))
    story.append(Spacer(1, 6 * mm))
    story.append(_p(
        "Note: This report was generated automatically. Figures reflect the uploaded data "
        "and should be verified against source records before any operational or official use.",
        styles["disclaimer"],
    ))
    return story


def _short_cell(value):
    text = str(value)
    return text if len(text) <= 30 else text[:28] + "…"


def generate_report_pdf(dataset, analysis, insights, ai_status, report_type="full"):
    """Create the PDF on disk and return its relative MediaRoot path."""
    reports_dir = os.path.join(settings.MEDIA_ROOT, settings.REPORT_UPLOAD_DIR)
    os.makedirs(reports_dir, exist_ok=True)
    safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in dataset.name)[:60]
    filename = f"{safe_name}_{dataset.pk}_{int(datetime.now().timestamp())}.pdf"
    relative_path = f"{settings.REPORT_UPLOAD_DIR}/{filename}"
    absolute_path = os.path.join(settings.MEDIA_ROOT, relative_path)

    doc = BaseDocTemplate(
        absolute_path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=20 * mm, bottomMargin=18 * mm,
        title=f"CoalReport AI — {dataset.name}",
        author="CoalReport AI",
        subject="Automated mining data analysis report",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="report", frames=[frame], onPage=_draw_page)])
    doc.build(build_report_story(dataset, analysis, insights, ai_status, report_type))
    return relative_path
