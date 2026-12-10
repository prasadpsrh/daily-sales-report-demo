"""Run with:  python -m pytest -q"""

from datetime import date, timedelta

import pandas as pd

from sales_report.metrics import pct_change, region_metrics, totals_row, week_start
from sales_report.render import indian_number
from sales_report.validate import clean_region

REPORT = date(2026, 12, 9)  # a Wednesday


def flat_series(value=100.0, days=40):
    idx = [REPORT - timedelta(days=i) for i in range(days)]
    return pd.Series(value, index=sorted(idx))


def test_week_start_monday():
    assert week_start(REPORT) == date(2026, 12, 7)
    assert week_start(date(2026, 12, 7)) == date(2026, 12, 7)


def test_totals_for_flat_sales():
    m = region_metrics("X", flat_series(100), REPORT, monthly_target=3100)
    assert m.daily == 100
    assert m.wtd == 300          # Mon, Tue, Wed
    assert m.mtd == 900          # 1st..9th
    assert m.mtd_target == 900   # 3100 * 9/31
    assert m.wow_growth == 0
    assert m.below_target is False


def test_below_target_flag():
    m = region_metrics("X", flat_series(100), REPORT, monthly_target=4000)
    assert m.below_target is True


def test_growth_handles_missing_and_zero():
    assert pct_change(110, 100) == 0.1
    assert pct_change(None, 100) is None
    assert pct_change(100, 0) is None


def test_totals_exclude_error_regions():
    ok = region_metrics("A", flat_series(100), REPORT, 3100)
    broken = region_metrics("B", pd.Series(dtype=float), REPORT, 3100, has_error=True)
    total = totals_row([ok, broken])
    assert total.mtd == 900 and total.has_error


def test_validation_flags_missing_report_day_and_bad_values():
    raw = pd.DataFrame({
        "Date": ["01/12/2026", "02/12/2026", "03/12/2026", "02/12/2026"],
        "Sales": ["₹1,000", "n/a", "2,000", "500"],
    })
    series, issues = clean_region("East", raw, date(2026, 12, 4), date(2026, 12, 1),
                                  date(2026, 11, 6), "%d/%m/%Y")
    messages = " ".join(i.message for i in issues)
    assert any(i.severity == "error" for i in issues)        # no figure for 4 Dec
    assert "non-numeric" in messages
    assert series[date(2026, 12, 1)] == 1000
    assert series[date(2026, 12, 2)] == 500                  # 'n/a' row dropped


def test_indian_number_format():
    assert indian_number(12345678) == "1,23,45,678"
    assert indian_number(999) == "999"
    assert indian_number(-150000) == "-1,50,000"
