"""Clean raw data and check it is complete enough to report on.

Problems are collected as `Issue` objects rather than raised, so that one
broken sheet does not stop the report for the other regions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd


@dataclass
class Issue:
    region: str
    severity: str  # "error" = region can't be reported; "warning" = figures may be incomplete
    message: str


def _parse_amount(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d.\-]", "", str(value))  # strip ₹, commas, spaces
    if text in ("", "-", ".", "-."):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def clean_region(
    region: str,
    raw: pd.DataFrame,
    report_date: date,
    month_start: date,
    lookback_start: date,
    date_format: str | None = None,
) -> tuple[pd.Series, list[Issue]]:
    """Return a daily sales Series indexed by date, plus any issues found.

    Checks:
    * unparseable dates or sales values
    * duplicate dates (summed, with a warning)
    * no row for the report date (error)
    * gaps in the month-to-date range or the comparison day (warning)
    """
    issues: list[Issue] = []

    if date_format:
        dates = pd.to_datetime(raw["Date"], format=date_format, errors="coerce")
    else:
        dates = pd.to_datetime(raw["Date"], errors="coerce", dayfirst=True, format="mixed")
    amounts = raw["Sales"].map(_parse_amount)

    df = pd.DataFrame({"date": dates.dt.date, "sales": amounts})
    blank_rows = raw["Date"].astype(str).str.strip().eq("") & raw["Sales"].astype(str).str.strip().eq("")
    df = df[~blank_rows.values]

    bad_dates = df["date"].isna().sum()
    if bad_dates:
        issues.append(Issue(region, "warning", f"{bad_dates} row(s) with an unreadable date were skipped."))
    df = df.dropna(subset=["date"])

    in_window = df["date"] >= lookback_start
    bad_amounts = df.loc[in_window, "sales"].isna()
    bad_dates_set = set(df.loc[in_window][bad_amounts]["date"])
    if bad_dates_set:
        bad_days = ", ".join(d.strftime("%d %b") for d in sorted(bad_dates_set))
        issues.append(Issue(region, "warning", f"Blank or non-numeric sales on: {bad_days}."))
    df = df.dropna(subset=["sales"])

    if df["date"].duplicated().any():
        dupes = ", ".join(d.strftime("%d %b") for d in sorted(set(df.loc[df["date"].duplicated(), "date"])))
        issues.append(Issue(region, "warning", f"Duplicate rows for {dupes} were added together."))

    series = df.groupby("date")["sales"].sum().sort_index()

    if report_date not in series.index:
        issues.append(Issue(region, "error", f"No sales figure for {report_date:%d %b %Y}."))

    # Gaps in month-to-date (excluding the report date, already reported above)
    expected = {month_start + timedelta(days=i) for i in range((report_date - month_start).days)}
    gaps = sorted(expected - set(series.index) - bad_dates_set)  # bad values already reported
    if gaps:
        issues.append(Issue(region, "warning",
                            "Missing days this month: " + ", ".join(d.strftime("%d %b") for d in gaps) + "."))

    last_week = report_date - timedelta(days=7)
    if last_week not in series.index:
        issues.append(Issue(region, "warning",
                            f"No figure for {last_week:%d %b} - week-on-week growth not available."))

    return series, issues
