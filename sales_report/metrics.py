"""Business calculations. Pure functions - easy to test and change.

Definitions (change here if the business defines them differently)
------------------------------------------------------------------
* Daily            : sales on the report date (normally yesterday, IST).
* Week-to-date     : from the start of the week (Monday by default) up to
                     and including the report date.
* Month-to-date    : from the 1st of the month up to and including the
                     report date.
* WoW growth       : daily vs the same weekday one week earlier.
* MTD target       : monthly target pro-rated by days elapsed, e.g. on the
                     10th of a 31-day month the MTD target is 10/31 of the
                     monthly target.
* Below target     : MTD sales < MTD target  (shown in red).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd


@dataclass
class RegionMetrics:
    region: str
    daily: float | None
    same_day_last_week: float | None
    wow_growth: float | None          # 0.12 = +12%
    wtd: float
    mtd: float
    monthly_target: float
    mtd_target: float
    mtd_vs_target: float | None       # 0.95 = 95% of target
    below_target: bool
    has_error: bool = False           # region data unusable for the report date
    has_warning: bool = False


def week_start(d: date, week_starts_on: int = 0) -> date:
    return d - timedelta(days=(d.weekday() - week_starts_on) % 7)


def pct_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous == 0:
        return None
    return (current - previous) / previous


def region_metrics(
    region: str,
    series: pd.Series,
    report_date: date,
    monthly_target: float,
    week_starts_on: int = 0,
    has_error: bool = False,
    has_warning: bool = False,
) -> RegionMetrics:
    def total(start: date) -> float:
        return float(series[(series.index >= start) & (series.index <= report_date)].sum())

    daily = float(series[report_date]) if report_date in series.index else None
    last_week_date = report_date - timedelta(days=7)
    last_week = float(series[last_week_date]) if last_week_date in series.index else None

    days_in_month = calendar.monthrange(report_date.year, report_date.month)[1]
    mtd_target = monthly_target * report_date.day / days_in_month
    mtd = total(report_date.replace(day=1))
    mtd_vs_target = mtd / mtd_target if mtd_target else None

    return RegionMetrics(
        region=region,
        daily=daily,
        same_day_last_week=last_week,
        wow_growth=pct_change(daily, last_week),
        wtd=total(week_start(report_date, week_starts_on)),
        mtd=mtd,
        monthly_target=monthly_target,
        mtd_target=mtd_target,
        mtd_vs_target=mtd_vs_target,
        below_target=mtd_vs_target is not None and mtd_vs_target < 1.0,
        has_error=has_error,
        has_warning=has_warning,
    )


def totals_row(rows: list[RegionMetrics]) -> RegionMetrics:
    """Company-wide totals. Regions with errors are excluded from all totals."""
    usable = [r for r in rows if not r.has_error]

    def s(attr):
        vals = [getattr(r, attr) for r in usable]
        return None if any(v is None for v in vals) or not vals else sum(vals)

    daily, last_week = s("daily"), s("same_day_last_week")
    mtd = sum(r.mtd for r in usable)
    mtd_target = sum(r.mtd_target for r in usable)
    ratio = mtd / mtd_target if mtd_target else None
    return RegionMetrics(
        region="Total",
        daily=daily,
        same_day_last_week=last_week,
        wow_growth=pct_change(daily, last_week),
        wtd=sum(r.wtd for r in usable),
        mtd=mtd,
        monthly_target=sum(r.monthly_target for r in usable),
        mtd_target=mtd_target,
        mtd_vs_target=ratio,
        below_target=ratio is not None and ratio < 1.0,
        has_error=len(usable) < len(rows),
        has_warning=any(r.has_warning for r in rows),
    )


def trend_frame(series_by_region: dict[str, pd.Series], report_date: date, days: int = 28) -> pd.DataFrame:
    """Daily sales per region for the last `days` days (for the trend chart)."""
    idx = pd.date_range(report_date - timedelta(days=days - 1), report_date).date
    return pd.DataFrame({name: s.reindex(idx) for name, s in series_by_region.items()}, index=idx)
