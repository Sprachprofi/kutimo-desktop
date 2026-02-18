"""Theme colors, opacity, and habit-loading from goals.csv."""

import configparser
import csv
import sys
from pathlib import Path

GOALS_FILE = Path(__file__).parent.parent / "goals.csv"
INI_FILE = Path(__file__).parent.parent / "config.ini"

# --- Load config.ini ---
_cfg = configparser.ConfigParser()
_cfg.read(INI_FILE, encoding="utf-8")

# --- Determine active theme ---
# Priority: --theme CLI arg > [theme] active in config.ini > "dark"
_theme_name = _cfg.get("theme", "active", fallback="dark")
for i, arg in enumerate(sys.argv):
    if arg == "--theme" and i + 1 < len(sys.argv):
        _theme_name = sys.argv[i + 1]
        break

THEME_NAME = _theme_name
_theme_section = f"theme.{THEME_NAME}"

BG_COLOR = _cfg.get(_theme_section, "bg", fallback="#1e1e2e")
ROW_BG = _cfg.get(_theme_section, "row_bg", fallback="#2a2a3d")
TEXT_COLOR = _cfg.get(_theme_section, "text", fallback="#cdd6f4")
GREY = _cfg.get(_theme_section, "grey", fallback="#585b70")
GREEN = _cfg.get(_theme_section, "green", fallback="#a6e3a1")
RED = _cfg.get(_theme_section, "red", fallback="#f38ba8")
BAR_BG = _cfg.get(_theme_section, "bar_bg", fallback="#45475a")
BUTTON_BG = _cfg.get(_theme_section, "button_bg", fallback="#313244")
BUTTON_FG = _cfg.get(_theme_section, "button_fg", fallback="#cdd6f4")

IDLE_ALPHA = _cfg.getfloat("opacity", "idle", fallback=0.85)
HOVER_ALPHA = _cfg.getfloat("opacity", "hover", fallback=1.0)

START_X = _cfg.getint(_theme_section, "x", fallback=-1)
START_Y = _cfg.getint(_theme_section, "y", fallback=40)

# --- Platform-aware fonts ---
if sys.platform == "darwin":
    FONT_FAMILY = "SF Pro"
    EMOJI_FONT = "Apple Color Emoji"
elif sys.platform.startswith("linux"):
    FONT_FAMILY = "Noto Sans"
    EMOJI_FONT = "Noto Color Emoji"
else:
    FONT_FAMILY = "Segoe UI"
    EMOJI_FONT = "Segoe UI Emoji"


def save_position(x: int, y: int):
    """Write current window position back to config.ini."""
    _cfg.set(_theme_section, "x", str(x))
    _cfg.set(_theme_section, "y", str(y))
    with open(INI_FILE, "w", encoding="utf-8") as f:
        _cfg.write(f)


def load_habits() -> list[dict]:
    """Load habit definitions from goals.csv."""
    habits = []
    with open(GOALS_FILE, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            habits.append({
                "key": row["key"].strip(),
                "name": row["name"].strip(),
                "emoji": row["emoji"].strip(),
                "goal": int(row["goal_amount"].strip()),
                "higher_is_better": row["higher_is_better"].strip().lower() in ("true", "1", "yes"),
            })
    return habits


def habit_color(habit: dict, count: int) -> str:
    goal = habit["goal"]
    higher = habit["higher_is_better"]
    if higher:
        return GREEN if count >= goal else GREY
    else:
        return GREEN if count <= goal else RED
