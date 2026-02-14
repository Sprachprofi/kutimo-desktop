"""CSV persistence for daily habit data."""

import csv
from datetime import date
from pathlib import Path

DATA_FILE = Path(__file__).parent.parent / "habits_data.csv"


def load_data() -> dict:
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                data = {}
                for row in reader:
                    day = row.pop("date")
                    data[day] = {k: int(v) for k, v in row.items()}
                return data
        except (OSError, ValueError):
            return {}
    return {}


def save_data(data: dict):
    if not data:
        return
    # Collect all habit keys across all days to build columns
    all_keys: set[str] = set()
    for day_data in data.values():
        all_keys.update(day_data.keys())
    fieldnames = ["date"] + sorted(all_keys)

    with open(DATA_FILE, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for day in sorted(data):
            row = {"date": day}
            row.update({k: data[day].get(k, 0) for k in sorted(all_keys)})
            writer.writerow(row)


def today_key() -> str:
    return date.today().isoformat()


def ensure_today(data: dict, habits: list[dict]) -> dict:
    key = today_key()
    if key not in data:
        data[key] = {h["key"]: 0 for h in habits}
    else:
        for h in habits:
            if h["key"] not in data[key]:
                data[key][h["key"]] = 0
    save_data(data)
    return data
