"""Daily sales summary: read regional sheets -> check -> calculate -> email.

Usage
-----
    python -m sales_report.main                      # report for yesterday (IST) and send
    python -m sales_report.main --dry-run            # build files in ./output, send nothing
    python -m sales_report.main --date 2026-12-09    # re-run a specific day
    python -m sales_report.main --date 2026-12-09 --force   # resend even if already sent

Exit code 0 = report sent (or skipped because already sent);
exit code 1 = report could not be produced (an alert is emailed if possible).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import charts, mailer
from .config import Settings, load_settings
from .metrics import RegionMetrics, region_metrics, totals_row, trend_frame
from .render import build_alert_html, build_html, indian_number
from .sources import SourceError, load_region_raw
from .state import SentLog
from .validate import Issue, clean_region

log = logging.getLogger("sales_report")


# ---------------------------------------------------------------- logging
class JsonFormatter(logging.Formatter):
    """One JSON object per line - Cloud Logging reads `severity` automatically."""

    def format(self, record):
        entry = {"severity": record.levelname, "message": record.getMessage(), "logger": record.name}
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def setup_logging(json_logs: bool) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_logs else logging.Formatter("%(levelname)-7s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    logging.getLogger("googleapiclient").setLevel(logging.WARNING)


# ---------------------------------------------------------------- pipeline
def collect(settings: Settings, report_date: date):
    """Read and check every region. Never raises for a single bad region."""
    month_start = report_date.replace(day=1)
    lookback_start = min(month_start, report_date - timedelta(days=28))

    rows: list[RegionMetrics] = []
    issues: list[Issue] = []
    series_by_region: dict[str, pd.Series] = {}

    for region in settings.regions:
        try:
            raw = load_region_raw(region, settings)
            series, region_issues = clean_region(
                region.name, raw, report_date, month_start, lookback_start, settings.date_format
            )
        except SourceError as exc:
            log.error(str(exc))
            series, region_issues = pd.Series(dtype=float), [Issue(region.name, "error", str(exc))]

        issues.extend(region_issues)
        series_by_region[region.name] = series
        rows.append(
            region_metrics(
                region.name,
                series,
                report_date,
                region.monthly_target,
                settings.week_starts_on,
                has_error=any(i.severity == "error" for i in region_issues),
                has_warning=any(i.severity == "warning" for i in region_issues),
            )
        )
    return rows, issues, series_by_region


def plain_text(report_date: date, rows: list[RegionMetrics], total: RegionMetrics, symbol: str) -> str:
    def m(v):
        return "-" if v is None else f"{symbol}{indian_number(v)}"

    lines = [f"Sales summary for {report_date:%d %b %Y}", ""]
    for r in rows + [total]:
        flag = "  BELOW TARGET" if r.below_target and not r.has_error else ""
        flag = "  NO DATA" if r.has_error and r.region != "Total" else flag
        lines.append(f"{r.region:<10} yesterday {m(r.daily):>14}   MTD {m(r.mtd):>16}{flag}")
    lines += ["", "View this email in HTML for the full table and charts."]
    return "\n".join(lines)


def run(settings: Settings, report_date: date, dry_run: bool, force: bool, out_dir: Path) -> int:
    tz = ZoneInfo(settings.timezone)
    log.info("Building report for %s (%d regions)", report_date, len(settings.regions))

    rows, issues, series_by_region = collect(settings, report_date)
    for i in issues:
        (log.error if i.severity == "error" else log.warning)("%s: %s", i.region, i.message)

    if all(r.has_error for r in rows):
        msg = "No region has usable data for this date, so no report was produced."
        log.error(msg)
        _send_alert(settings, report_date, issues, dry_run, out_dir, fatal=msg)
        return 1

    total = totals_row(rows)
    images = {
        "mtd_chart": charts.mtd_vs_target_chart(rows, settings.currency_symbol),
        "trend_chart": charts.trend_chart(
            trend_frame({n: s for n, s in series_by_region.items() if not s.empty}, report_date),
            report_date, settings.currency_symbol),
    }

    subject_flag = " [incomplete]" if total.has_error else ""
    subject = f"{settings.report_title} – {report_date:%a %d %b %Y}{subject_flag}"
    common = dict(
        title=settings.report_title, company_name=settings.company_name, report_date=report_date,
        rows=rows, total=total, issues=issues, currency_symbol=settings.currency_symbol,
        week_starts_on=settings.week_starts_on, generated_at=datetime.now(tz),
    )
    html_email = build_html(**common, chart_src={"mtd": "cid:mtd_chart", "trend": "cid:trend_chart"})
    text = plain_text(report_date, rows, total, settings.currency_symbol)

    msg = mailer.build_message(
        sender=settings.sender, to=settings.report_recipients, subject=subject,
        html=html_email, text=text, inline_images=images,
    )

    if dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, data in images.items():
            (out_dir / f"{name}.png").write_bytes(data)
        preview = build_html(**common, chart_src={"mtd": "mtd_chart.png", "trend": "trend_chart.png"})
        (out_dir / "report.html").write_text(preview, encoding="utf-8")
        (out_dir / "report.eml").write_bytes(bytes(msg))
        log.info("Dry run: wrote %s (report.html, report.eml, charts). Nothing sent.", out_dir)
        if issues:
            _send_alert(settings, report_date, issues, dry_run, out_dir)
        return 0

    sent_log = SentLog(settings.state_bucket)
    if sent_log.already_sent(report_date) and not force:
        log.info("Report for %s was already sent - skipping (use --force to resend).", report_date)
        return 0

    if not settings.report_recipients:
        raise RuntimeError("No report recipients configured.")
    mailer.send(msg)
    sent_log.mark_sent(report_date)

    if issues:
        _send_alert(settings, report_date, issues, dry_run, out_dir)
    return 0


def _send_alert(settings, report_date, issues, dry_run, out_dir, fatal: str | None = None) -> None:
    html = build_alert_html(report_date, issues, fatal)
    if dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "alert.html").write_text(html, encoding="utf-8")
        log.info("Dry run: data alert written to %s/alert.html", out_dir)
        return
    if not settings.alert_recipients:
        log.warning("Data problems found but no alert recipients configured.")
        return
    try:
        mailer.send(mailer.build_message(
            sender=settings.sender, to=settings.alert_recipients,
            subject=f"⚠ Sales report data check – {report_date:%d %b %Y}",
            html=html, text="\n".join(f"{i.region} ({i.severity}): {i.message}" for i in issues) + (f"\n{fatal}" if fatal else ""),
        ))
    except Exception:
        log.exception("Could not send the data alert email.")


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Build and email the daily sales summary.")
    p.add_argument("--config", default="config.yaml", help="Path to the YAML settings file.")
    p.add_argument("--date", help="Report date YYYY-MM-DD (default: yesterday in IST).")
    p.add_argument("--dry-run", action="store_true", help="Write files to --out instead of sending.")
    p.add_argument("--force", action="store_true", help="Send even if this date was already sent.")
    p.add_argument("--out", default="output", help="Folder for dry-run output.")
    p.add_argument("--json-logs", action="store_true", help="JSON log lines (used on Cloud Run).")
    args = p.parse_args(argv)

    setup_logging(args.json_logs)
    settings = None
    report_date = None
    try:
        settings = load_settings(args.config)
        tz = ZoneInfo(settings.timezone)
        report_date = (date.fromisoformat(args.date) if args.date
                       else datetime.now(tz).date() - timedelta(days=1))
        return run(settings, report_date, args.dry_run, args.force, Path(args.out))
    except Exception as exc:
        log.exception("Report failed: %s", exc)
        if settings and report_date:
            _send_alert(settings, report_date, [], args.dry_run, Path(args.out),
                        fatal=f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
