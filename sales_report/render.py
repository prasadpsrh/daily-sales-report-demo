"""Turn metrics into the HTML email body."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .metrics import RegionMetrics, week_start
from .validate import Issue

TEMPLATE_DIR = Path(__file__).parent / "templates"


def indian_number(value: float) -> str:
    """12345678 -> '1,23,45,678' (Indian digit grouping)."""
    n = int(round(abs(value)))
    s = str(n)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return ("-" if value < 0 else "") + s


def build_html(
    *,
    title: str,
    company_name: str,
    report_date: date,
    rows: list[RegionMetrics],
    total: RegionMetrics,
    issues: list[Issue],
    chart_src: dict[str, str],
    currency_symbol: str,
    week_starts_on: int,
    generated_at: datetime,
) -> str:
    def money(v):
        return "—" if v is None else f"{currency_symbol}{indian_number(v)}"

    def pct(v):
        if v is None:
            return "—"
        # never show "100%" for a figure that is actually below target (e.g. 99.6%)
        if v < 1 and round(v * 100) >= 100:
            return f"{v * 100:.1f}%"
        return f"{v:.0%}"

    def growth(v):
        return "—" if v is None else f"{'▲' if v >= 0 else '▼'} {abs(v):.1%}"

    def growth_colour(v):
        return "#6B7280" if v is None else ("#047857" if v >= 0 else "#B91C1C")

    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    below = [r.region for r in rows if r.below_target and not r.has_error]

    tiles = [
        {
            "label": "Yesterday's sales",
            "value": money(total.daily),
            "note": (growth(total.wow_growth) + " vs last week") if total.wow_growth is not None else "No comparison",
            "note_colour": growth_colour(total.wow_growth),
        },
        {
            "label": "Month to date",
            "value": money(total.mtd),
            "note": f"{pct(total.mtd_vs_target)} of target to date",
            "note_colour": "#B91C1C" if total.below_target else "#047857",
        },
        {
            "label": "Regions below target",
            "value": f"{len(below)} of {len([r for r in rows if not r.has_error])}",
            "note": ", ".join(below) if below else "All on track",
            "note_colour": "#B91C1C" if below else "#047857",
        },
    ]

    env = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=select_autoescape(["html"]))
    return env.get_template("report.html").render(
        title=title,
        company_name=company_name,
        report_date_long=report_date.strftime("%A, %d %B %Y"),
        week_start_label=week_start(report_date, week_starts_on).strftime("%d %b"),
        last_week_label=(report_date - timedelta(days=7)).strftime("%a %d %b"),
        day_of_month=report_date.day,
        days_in_month=calendar.monthrange(report_date.year, report_date.month)[1],
        rows=rows,
        total=total,
        tiles=tiles,
        errors=errors,
        warnings=warnings,
        chart_src=chart_src,
        region_count=len(rows),
        generated_at=generated_at.strftime("%d %b %Y, %I:%M %p IST"),
        money=money,
        pct=pct,
        growth=growth,
        growth_colour=growth_colour,
    )


def build_alert_html(report_date: date, issues: list[Issue], fatal: str | None = None) -> str:
    """Short plain alert for the operations team."""
    items = "".join(
        f"<li><strong>{i.region}</strong> ({i.severity}): {i.message}</li>" for i in issues
    )
    fatal_html = f"<p style='color:#B91C1C;'><strong>The report was NOT sent.</strong><br>{fatal}</p>" if fatal else ""
    return (
        "<div style='font-family:Arial,sans-serif;font-size:14px;color:#111827;'>"
        f"<p>Data check for the <strong>{report_date:%d %b %Y}</strong> sales report found problems:</p>"
        f"{fatal_html}<ul>{items}</ul>"
        "<p>Please fix the source sheet(s). To resend after fixing, re-run the job "
        "(see README &rarr; 'Re-running a day').</p></div>"
    )
