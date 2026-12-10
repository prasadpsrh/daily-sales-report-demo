"""Read raw regional sales data.

Each regional sheet (or CSV) must have a header row with at least two
columns: "Date" and "Sales". Extra columns are ignored.

Authentication (Google Sheets)
------------------------------
Uses Application Default Credentials:
* On Cloud Run the job runs *as* the service account - no key file needed.
* Locally, run `gcloud auth application-default login`, or point
  GOOGLE_APPLICATION_CREDENTIALS at a service-account key file.
Each sheet only needs to be shared with the service account as Viewer.
"""

from __future__ import annotations

import logging

import pandas as pd

from .config import Region, Settings

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets.readonly"]

_sheets_service = None


class SourceError(Exception):
    """Raised when a region's data cannot be read at all."""


def _service():
    global _sheets_service
    if _sheets_service is None:
        import google.auth
        from googleapiclient.discovery import build

        creds, _ = google.auth.default(scopes=SCOPES)
        _sheets_service = build("sheets", "v4", credentials=creds, cache_discovery=False)
    return _sheets_service


def read_sheet_rows(sheet_id: str, a1_range: str) -> list[dict]:
    """Return a sheet range as a list of dicts keyed by the header row."""
    resp = (
        _service()
        .spreadsheets()
        .values()
        .get(
            spreadsheetId=sheet_id,
            range=a1_range,
            valueRenderOption="UNFORMATTED_VALUE",
            dateTimeRenderOption="FORMATTED_STRING",
        )
        .execute(num_retries=3)
    )
    values = resp.get("values", [])
    if not values:
        return []
    header = [str(h).strip() for h in values[0]]
    rows = []
    for raw in values[1:]:
        raw = list(raw) + [""] * (len(header) - len(raw))
        rows.append(dict(zip(header, raw)))
    return rows


def load_region_raw(region: Region, settings: Settings) -> pd.DataFrame:
    """Load one region's data as an untyped DataFrame with Date and Sales columns."""
    try:
        if settings.data_source == "csv":
            df = pd.read_csv(region.csv_path, dtype=str, keep_default_na=False)
        elif settings.data_source == "sheets":
            df = pd.DataFrame(read_sheet_rows(region.sheet_id, region.range))
        else:
            raise SourceError(f"Unknown data_source '{settings.data_source}'")
    except SourceError:
        raise
    except Exception as exc:  # network, permission, file missing...
        raise SourceError(f"Could not read data for {region.name}: {exc}") from exc

    df.columns = [str(c).strip().title() for c in df.columns]
    missing_cols = {"Date", "Sales"} - set(df.columns)
    if missing_cols:
        raise SourceError(
            f"{region.name}: missing column(s) {', '.join(sorted(missing_cols))}. "
            "Expected a header row with 'Date' and 'Sales'."
        )
    log.info("Loaded %d rows for %s", len(df), region.name)
    return df[["Date", "Sales"]]
