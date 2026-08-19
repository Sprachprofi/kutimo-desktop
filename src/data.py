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


# Consecutive unlogged days that end a limit habit's streak.
#
# A limit habit ("No Sugar") is met by *not* doing something, so someone who is
# sticking to it has no reason to open the widget and no row gets written for
# that day. Ending the streak on every unlogged day makes it unreachable in
# practice; crediting unlogged days without limit rewards walking away for
# months. A week is the compromise: check in at least weekly and quiet days
# count as clean, go a full week without logging and the streak restarts.
GAP_TOLERANCE_DAYS = 7


def get_streak(data: dict, habit: dict) -> int:
    """Count the current streak of days before today on which the goal was met.

    Limit habits tolerate short unlogged gaps — see _limit_streak.
    """
    if habit["higher_is_better"]:
        return _positive_streak(data, habit["key"], habit["goal"])
    return _limit_streak(data, habit["key"], habit["goal"])


def _positive_streak(data: dict, key: str, goal: int) -> int:
    """A day with no entry means the habit was not done, so any gap ends it."""
    streak = 0
    day = date.today() - timedelta(days=1)
    while True:
        d = day.isoformat()
        if d not in data or key not in data[d]:
            break
        if data[d][key] < goal:
            break
        streak += 1
        day -= timedelta(days=1)
    return streak


def _limit_streak(data: dict, key: str, goal: int) -> int:
    """A day with no entry means the habit was not *broken*, so short gaps count.

    See GAP_TOLERANCE_DAYS for why unlogged days are treated as clean and why
    that stops after a week.
    """
    logged = [d for d, counts in data.items() if key in counts]
    if not logged:
        return 0
    earliest = min(logged)

    streak = 0
    missing_run = 0
    day = date.today() - timedelta(days=1)
    while True:
        d = day.isoformat()
        if d < earliest:
            break
        if key in data.get(d, {}):
            if data[d][key] > goal:
                break
            missing_run = 0
        else:
            missing_run += 1
            if missing_run >= GAP_TOLERANCE_DAYS:
                # Give back the quiet days credited on the way into this gap.
                streak -= missing_run - 1
                break
        streak += 1
        day -= timedelta(days=1)
    return max(0, streak)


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
