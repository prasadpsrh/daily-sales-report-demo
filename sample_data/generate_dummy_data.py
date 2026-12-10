"""Create five dummy regional sales CSVs for the demo.

    python sample_data/generate_dummy_data.py --end 2026-12-09
    python sample_data/generate_dummy_data.py --end 2026-12-09 --break East

`--break REGION` removes that region's last row and blanks one earlier
value, to demo the missing-data alert.
"""

import argparse
import math
import random
from datetime import date, timedelta
from pathlib import Path

REGIONS = {  # name: (typical daily sales in ₹, growth trend per day)
    "North": (420_000, 0.004),
    "South": (510_000, 0.003),
    "East": (260_000, -0.002),  # trending down -> will be below target
    "West": (380_000, 0.002),
    "Central": (190_000, 0.001),
}
WEEKDAY_FACTOR = [1.00, 1.03, 1.02, 1.05, 1.12, 0.92, 0.70]  # Mon..Sun


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--end", default=(date.today() - timedelta(days=1)).isoformat())
    p.add_argument("--days", type=int, default=70)
    p.add_argument("--break", dest="broken", default="")
    p.add_argument("--seed", type=int, default=7)
    args = p.parse_args()

    random.seed(args.seed)
    end = date.fromisoformat(args.end)
    out = Path(__file__).parent
    for name, (base, trend) in REGIONS.items():
        lines = ["Date,Sales"]
        for i in range(args.days):
            d = end - timedelta(days=args.days - 1 - i)
            value = base * WEEKDAY_FACTOR[d.weekday()] * math.exp(trend * i) * random.uniform(0.9, 1.1)
            amount = f"{round(value):,}"
            if name == args.broken and i == args.days - 4:
                amount = "n/a"
            lines.append(f"{d.strftime('%d/%m/%Y')},\"{amount}\"")
        if name == args.broken:
            lines = lines[:-1]
        (out / f"{name.lower()}.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(REGIONS)} CSVs ending {end} to {out}")


if __name__ == "__main__":
    main()
