"""The two email charts, rendered to PNG bytes with matplotlib."""

from __future__ import annotations

import io
from datetime import date

import matplotlib

matplotlib.use("Agg")  # no display on servers
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd

from .metrics import RegionMetrics

# Colours are kept in one place so the analyst can restyle easily.
BLUE = "#2563EB"
RED = "#DC2626"
GREY = "#6B7280"
LIGHT = "#E5E7EB"
REGION_COLOURS = ["#2563EB", "#0D9488", "#D97706", "#7C3AED", "#DB2777", "#059669", "#4B5563"]


def _money_formatter(symbol: str):
    def fmt(x, _pos):
        if abs(x) >= 1e7:
            return f"{symbol}{x / 1e7:.1f}Cr"
        if abs(x) >= 1e5:
            return f"{symbol}{x / 1e5:.1f}L"
        if abs(x) >= 1e3:
            return f"{symbol}{x / 1e3:.0f}K"
        return f"{symbol}{x:.0f}"
    return mticker.FuncFormatter(fmt)


def _style(ax):
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(LIGHT)
    ax.tick_params(colors=GREY, labelsize=9, length=0)
    ax.yaxis.grid(True, color=LIGHT, linewidth=0.8)
    ax.set_axisbelow(True)


def _to_png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def mtd_vs_target_chart(rows: list[RegionMetrics], symbol: str) -> bytes:
    """Bar chart: month-to-date sales per region, with the MTD target marked."""
    rows = [r for r in rows if not r.has_error]
    names = [r.region for r in rows]
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    bars = ax.bar(names, [r.mtd for r in rows],
                  color=[RED if r.below_target else BLUE for r in rows], width=0.55, zorder=2)
    for i, r in enumerate(rows):
        ax.hlines(r.mtd_target, i - 0.36, i + 0.36, colors="#111827", linewidth=2, zorder=3)
    for bar, r in zip(bars, rows):
        if r.mtd_vs_target is not None:
            label = f"{r.mtd_vs_target * 100:.1f}%" if r.below_target and round(r.mtd_vs_target * 100) >= 100 \
                else f"{r.mtd_vs_target:.0%}"
            top = max(bar.get_height(), r.mtd_target)  # sit above whichever is higher
            ax.annotate(label, (bar.get_x() + bar.get_width() / 2, top),
                        xytext=(0, 5), textcoords="offset points", ha="center", fontsize=9,
                        color=RED if r.below_target else "#111827", fontweight="bold")
    ax.yaxis.set_major_formatter(_money_formatter(symbol))
    _style(ax)
    ax.set_title("Month-to-date sales vs target  (black line = target to date)",
                 loc="left", fontsize=10, color="#111827", pad=10)
    return _to_png(fig)


def trend_chart(trend: pd.DataFrame, report_date: date, symbol: str) -> bytes:
    """Line chart: daily sales per region over the last 4 weeks."""
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    x = pd.to_datetime(pd.Index(trend.index))
    for i, col in enumerate(trend.columns):
        ax.plot(x, trend[col].values, label=col, linewidth=1.8,
                color=REGION_COLOURS[i % len(REGION_COLOURS)])
    ax.axvline(pd.Timestamp(report_date), color=LIGHT, linewidth=6, zorder=0)
    ax.yaxis.set_major_formatter(_money_formatter(symbol))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%d %b"))
    ax.xaxis.set_major_locator(matplotlib.dates.WeekdayLocator(byweekday=0))
    _style(ax)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=min(len(trend.columns), 5),
              frameon=False, fontsize=8.5)
    ax.set_title("Daily sales by region, last 4 weeks", loc="left", fontsize=10, color="#111827", pad=10)
    return _to_png(fig)
