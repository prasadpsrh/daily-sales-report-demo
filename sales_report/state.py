"""Remember which days have already been sent, so a retry never emails
leadership twice.

* If STATE_BUCKET is set, a tiny marker file is written to that Google
  Cloud Storage bucket (use this on Cloud Run - containers have no
  permanent disk).
* Otherwise markers go in a local `.state/` folder (fine for local runs).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path


class SentLog:
    def __init__(self, bucket: str = "", local_dir: str = ".state"):
        self.bucket = bucket
        self.local_dir = Path(local_dir)

    def _name(self, d: date) -> str:
        return f"sent/{d.isoformat()}"

    def already_sent(self, d: date) -> bool:
        if self.bucket:
            from google.cloud import storage
            return storage.Client().bucket(self.bucket).blob(self._name(d)).exists()
        return (self.local_dir / self._name(d)).exists()

    def mark_sent(self, d: date) -> None:
        if self.bucket:
            from google.cloud import storage
            storage.Client().bucket(self.bucket).blob(self._name(d)).upload_from_string("sent")
            return
        path = self.local_dir / self._name(d)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("sent")
