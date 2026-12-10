"""Load report settings.

Settings can come from two places:

1. A YAML file (config.yaml) - simplest, good for local runs and the demo.
2. A "Config" Google Sheet - set `config_sheet_id` in the YAML (or the
   CONFIG_SHEET_ID environment variable). The sheet's "Regions" and
   "Recipients" tabs then override the YAML lists, so the operations team
   can change targets and recipients without touching code.

Config sheet layout
-------------------
Tab "Regions":    Region | Sheet ID | Range | Monthly Target
Tab "Recipients": Email  | Type          (Type is "report" or "alert")
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Region:
    name: str
    monthly_target: float
    sheet_id: str = ""       # Google Sheet ID (data_source: sheets)
    range: str = "Sales!A:B"  # A1 range holding Date | Sales
    csv_path: str = ""       # local CSV path (data_source: csv)


@dataclass
class Settings:
    regions: list[Region]
    report_recipients: list[str]
    alert_recipients: list[str]
    sender: str
    data_source: str = "sheets"          # "sheets" or "csv"
    timezone: str = "Asia/Kolkata"
    report_title: str = "Daily Sales Summary"
    company_name: str = ""
    date_format: str | None = None       # e.g. "%d/%m/%Y"; None = auto-detect
    currency_symbol: str = "₹"
    week_starts_on: int = 0              # 0 = Monday
    config_sheet_id: str = ""
    state_bucket: str = ""               # GCS bucket for "already sent" markers
    extra: dict = field(default_factory=dict)


def _split_emails(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        value = value.replace(";", ",").split(",")
    return [v.strip() for v in value if v and v.strip()]


def load_settings(path: str | Path) -> Settings:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    base_dir = Path(path).resolve().parent
    regions = []
    for r in raw.get("regions", []):
        csv_path = r.get("csv_path", "")
        if csv_path and not Path(csv_path).is_absolute():
            csv_path = str(base_dir / csv_path)
        regions.append(
            Region(
                name=r["name"],
                monthly_target=float(r["monthly_target"]),
                sheet_id=r.get("sheet_id", ""),
                range=r.get("range", "Sales!A:B"),
                csv_path=csv_path,
            )
        )

    settings = Settings(
        regions=regions,
        report_recipients=_split_emails(raw.get("report_recipients")),
        alert_recipients=_split_emails(raw.get("alert_recipients")),
        sender=raw.get("sender", ""),
        data_source=raw.get("data_source", "sheets"),
        timezone=raw.get("timezone", "Asia/Kolkata"),
        report_title=raw.get("report_title", "Daily Sales Summary"),
        company_name=raw.get("company_name", ""),
        date_format=raw.get("date_format"),
        currency_symbol=raw.get("currency_symbol", "₹"),
        week_starts_on=int(raw.get("week_starts_on", 0)),
        config_sheet_id=os.environ.get("CONFIG_SHEET_ID", raw.get("config_sheet_id", "")),
        state_bucket=os.environ.get("STATE_BUCKET", raw.get("state_bucket", "")),
    )

    # Environment overrides (handy on Cloud Run)
    if os.environ.get("REPORT_SENDER"):
        settings.sender = os.environ["REPORT_SENDER"]

    if settings.config_sheet_id:
        _apply_config_sheet(settings)

    if not settings.regions:
        raise ValueError("No regions configured.")
    return settings


def _apply_config_sheet(settings: Settings) -> None:
    """Override regions/recipients from the Config Google Sheet."""
    from .sources import read_sheet_rows  # local import: only needed here

    region_rows = read_sheet_rows(settings.config_sheet_id, "Regions!A:D")
    if region_rows:
        settings.regions = [
            Region(
                name=row["Region"].strip(),
                sheet_id=row["Sheet ID"].strip(),
                range=(row.get("Range") or "Sales!A:B").strip(),
                monthly_target=float(str(row["Monthly Target"]).replace(",", "")),
            )
            for row in region_rows
            if row.get("Region")
        ]

    recipient_rows = read_sheet_rows(settings.config_sheet_id, "Recipients!A:B")
    if recipient_rows:
        settings.report_recipients = [
            r["Email"].strip() for r in recipient_rows
            if r.get("Email") and str(r.get("Type", "report")).strip().lower() == "report"
        ]
        settings.alert_recipients = [
            r["Email"].strip() for r in recipient_rows
            if r.get("Email") and str(r.get("Type", "")).strip().lower() == "alert"
        ]
