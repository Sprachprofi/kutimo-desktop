"""CSV persistence for daily habit data."""

import csv
from datetime import date, timedelta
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


def get_streak(data: dict, habit: dict) -> int:
    """Count consecutive days (before today) the habit goal was met."""
    key = habit["key"]
    goal = habit["goal"]
    higher = habit["higher_is_better"]
    streak = 0
    day = date.today() - timedelta(days=1)
    while True:
        d = day.isoformat()
        if d not in data or key not in data[d]:
            break
        count = data[d][key]
        met = count >= goal if higher else 0 <= count <= goal
        if not met:
            break
        streak += 1
        day -= timedelta(days=1)
    return streak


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
