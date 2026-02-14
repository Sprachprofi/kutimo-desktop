"""
Habits Overlay — A lightweight Windows 10 desktop overlay for tracking daily habits.
"""

import csv
import json
import sys
import threading
import tkinter as tk
from datetime import date
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DATA_FILE = Path(__file__).parent / "habits_data.json"
GOALS_FILE = Path(__file__).parent / "goals.csv"


def load_habits() -> list[dict]:
    """Load habit definitions from goals.csv.

    Expected columns: key, name, emoji, goal_amount, higher_is_better
    """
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

BG_COLOR = "#1e1e2e"
ROW_BG = "#2a2a3d"
TEXT_COLOR = "#cdd6f4"
GREEN = "#a6e3a1"
RED = "#f38ba8"
BAR_BG = "#45475a"
BAR_SEGMENTS = 8
BUTTON_BG = "#313244"
BUTTON_FG = "#cdd6f4"

IDLE_ALPHA = 0.30
HOVER_ALPHA = 1.0
WINDOW_WIDTH = 340

# ---------------------------------------------------------------------------
# Data persistence
# ---------------------------------------------------------------------------

def load_data() -> dict:
    if DATA_FILE.exists():
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def save_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def today_key() -> str:
    return date.today().isoformat()


def ensure_today(data: dict, habits: list[dict]) -> dict:
    key = today_key()
    if key not in data:
        data[key] = {h["key"]: 0 for h in habits}
        save_data(data)
    else:
        # Add any new habits that weren't in the existing entry
        for h in habits:
            if h["key"] not in data[key]:
                data[key][h["key"]] = 0
        save_data(data)
    return data

# ---------------------------------------------------------------------------
# Overlay application
# ---------------------------------------------------------------------------

class HabitsOverlay:
    def __init__(self):
        self.habits = load_habits()
        self.data = ensure_today(load_data(), self.habits)
        self.today = today_key()

        # --- root window ---
        self.root = tk.Tk()
        self.root.title("Habits")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", IDLE_ALPHA)
        self.root.configure(bg=BG_COLOR)
        self.root.resizable(False, False)

        self._build_ui()

        # Position top-right
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        x = screen_w - WINDOW_WIDTH - 16
        y = 40
        self.root.geometry(f"+{x}+{y}")

        # Drag state
        self._drag_x = 0
        self._drag_y = 0

        # Hover opacity
        self.root.bind("<Enter>", lambda e: self.root.attributes("-alpha", HOVER_ALPHA))
        self.root.bind("<Leave>", lambda e: self.root.attributes("-alpha", IDLE_ALPHA))

        # Midnight check every 30 s
        self._check_date_loop()

        # Close button → hide to tray
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

        # Start tray icon in background thread
        self.tray_icon = None
        threading.Thread(target=self._setup_tray, daemon=True).start()

    # ----- UI building -----

    def _build_ui(self):
        # Title / grip bar
        grip = tk.Frame(self.root, bg=BG_COLOR, cursor="fleur")
        grip.pack(fill="x", padx=4, pady=(4, 0))
        grip.bind("<ButtonPress-1>", self._start_drag)
        grip.bind("<B1-Motion>", self._on_drag)

        title_label = tk.Label(
            grip, text=f"\u2630  Habits — {self.today}",
            bg=BG_COLOR, fg=TEXT_COLOR, font=("Segoe UI", 9, "bold"), anchor="w",
        )
        title_label.pack(side="left", padx=4)
        title_label.bind("<ButtonPress-1>", self._start_drag)
        title_label.bind("<B1-Motion>", self._on_drag)
        self.title_label = title_label

        close_btn = tk.Label(
            grip, text="\u2715", bg=BG_COLOR, fg="#6c7086",
            font=("Segoe UI", 11), cursor="hand2",
        )
        close_btn.pack(side="right", padx=4)
        close_btn.bind("<Button-1>", lambda e: self.hide_window())

        # Habit rows
        self.row_widgets = {}
        for habit in self.habits:
            self._build_habit_row(habit)

    def _build_habit_row(self, habit: dict):
        key = habit["key"]
        goal = habit["goal"]
        higher = habit["higher_is_better"]
        count = self.data[self.today].get(key, 0)

        frame = tk.Frame(self.root, bg=ROW_BG, pady=2)
        frame.pack(fill="x", padx=4, pady=1)

        # − button
        minus_btn = tk.Button(
            frame, text="\u2212", width=2, font=("Segoe UI", 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            command=lambda: self._change(key, -1),
        )
        minus_btn.pack(side="left", padx=(4, 1))

        # + button
        plus_btn = tk.Button(
            frame, text="+", width=2, font=("Segoe UI", 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            command=lambda: self._change(key, 1),
        )
        plus_btn.pack(side="left", padx=(1, 4))

        # Emoji + name
        label = tk.Label(
            frame, text=f"{habit['emoji']} {habit['name']}",
            bg=ROW_BG, fg=TEXT_COLOR, font=("Segoe UI", 9), width=11, anchor="w",
        )
        label.pack(side="left", padx=2)

        # Progress bar (canvas)
        bar_w = 80
        bar_h = 10
        canvas = tk.Canvas(frame, width=bar_w, height=bar_h, bg=ROW_BG, bd=0, highlightthickness=0)
        canvas.pack(side="left", padx=4)

        # Counter label
        counter = tk.Label(
            frame, text="", bg=ROW_BG, font=("Segoe UI", 9, "bold"), width=5, anchor="e",
        )
        counter.pack(side="right", padx=(2, 6))

        self.row_widgets[key] = {
            "canvas": canvas,
            "counter": counter,
            "label": label,
            "goal": goal,
            "higher_is_better": higher,
            "bar_w": bar_w,
            "bar_h": bar_h,
        }
        self._update_row(key, count)

    def _update_row(self, key: str, count: int):
        w = self.row_widgets[key]
        goal = w["goal"]
        higher = w["higher_is_better"]
        canvas = w["canvas"]
        bar_w = w["bar_w"]
        bar_h = w["bar_h"]

        # Determine color
        if higher:
            met = count >= goal
        else:
            met = count <= goal
        color = GREEN if met else RED if not higher else TEXT_COLOR

        # Update counter
        w["counter"].config(text=f"{count}/{goal}", fg=color)

        # Draw progress bar
        canvas.delete("all")
        canvas.create_rectangle(0, 0, bar_w, bar_h, fill=BAR_BG, outline="")
        if goal > 0:
            fill_ratio = min(count / goal, 1.0)
        else:
            # For "lower is better" with goal 0: full bar when count is 0
            fill_ratio = 0.0 if count > 0 else 1.0
        fill_w = int(bar_w * fill_ratio)
        if fill_w > 0:
            canvas.create_rectangle(0, 0, fill_w, bar_h, fill=color, outline="")

    # ----- Actions -----

    def _change(self, key: str, delta: int):
        self._ensure_today()
        val = self.data[self.today].get(key, 0) + delta
        if val < 0:
            val = 0
        self.data[self.today][key] = val
        save_data(self.data)
        self._update_row(key, val)

    def _ensure_today(self):
        current = today_key()
        if current != self.today:
            self.today = current
            self.data = ensure_today(self.data, self.habits)
            self.title_label.config(text=f"\u2630  Habits — {self.today}")
            for habit in self.habits:
                count = self.data[self.today].get(habit["key"], 0)
                self._update_row(habit["key"], count)

    def _check_date_loop(self):
        self._ensure_today()
        self.root.after(30000, self._check_date_loop)

    # ----- Drag -----

    def _start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event):
        x = self.root.winfo_x() + event.x - self._drag_x
        y = self.root.winfo_y() + event.y - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    # ----- Tray -----

    def _setup_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            return  # Run without tray if deps missing

        # Create a simple icon
        img = Image.new("RGB", (64, 64), "#a6e3a1")
        draw = ImageDraw.Draw(img)
        draw.rectangle([8, 8, 56, 56], fill="#1e1e2e")
        draw.text((18, 18), "H", fill="#a6e3a1")

        menu = pystray.Menu(
            pystray.MenuItem("Show", self._tray_show, default=True),
            pystray.MenuItem("Hide", self._tray_hide),
            pystray.MenuItem("Exit", self._tray_exit),
        )
        self.tray_icon = pystray.Icon("habits", img, "Habits Overlay", menu)
        self.tray_icon.run()

    def _tray_show(self, icon=None, item=None):
        self.root.after(0, self._do_show)

    def _do_show(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def _tray_hide(self, icon=None, item=None):
        self.root.after(0, self.root.withdraw)

    def _tray_exit(self, icon=None, item=None):
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.after(0, self.root.destroy)

    def hide_window(self):
        self.root.withdraw()

    def run(self):
        self.root.mainloop()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    app = HabitsOverlay()
    app.run()
