"""
Habits Overlay — A lightweight Windows 10 desktop overlay for tracking daily habits.
Mini mode: compact emoji table. Expands to full view on hover.
"""

import csv
import json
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


BG_COLOR = "#1e1e2e"
ROW_BG = "#2a2a3d"
TEXT_COLOR = "#cdd6f4"
GREY = "#585b70"
GREEN = "#a6e3a1"
RED = "#f38ba8"
BAR_BG = "#45475a"
BUTTON_BG = "#313244"
BUTTON_FG = "#cdd6f4"

IDLE_ALPHA = 0.85
HOVER_ALPHA = 1.0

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
    else:
        for h in habits:
            if h["key"] not in data[key]:
                data[key][h["key"]] = 0
    save_data(data)
    return data


# ---------------------------------------------------------------------------
# Color helper
# ---------------------------------------------------------------------------


def habit_color(habit: dict, count: int) -> str:
    goal = habit["goal"]
    higher = habit["higher_is_better"]
    if higher:
        return GREEN if count >= goal else GREY
    else:
        return GREEN if count <= goal else RED


# ---------------------------------------------------------------------------
# Overlay application
# ---------------------------------------------------------------------------


class HabitsOverlay:
    def __init__(self):
        self.habits = load_habits()
        self.data = ensure_today(load_data(), self.habits)
        self.today = today_key()
        self.expanded = False

        # --- root window ---
        self.root = tk.Tk()
        self.root.title("Habits")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", IDLE_ALPHA)
        self.root.configure(bg=BG_COLOR)
        self.root.resizable(False, False)

        # Container for everything
        self.outer = tk.Frame(self.root, bg=BG_COLOR)
        self.outer.pack(padx=2, pady=2)

        self._build_mini()
        self._build_expanded()

        # Lock window width so it never fluctuates between modes
        self.root.update_idletasks()
        expanded_w = self.root.winfo_reqwidth()
        self.expanded_frame.pack_forget()
        self.root.update_idletasks()
        mini_w = self.root.winfo_reqwidth()
        self.fixed_w = max(expanded_w, mini_w)
        self.root.minsize(self.fixed_w, 0)
        self.root.maxsize(self.fixed_w, 10000)

        # Position top-right
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        x = screen_w - self.root.winfo_reqwidth() - 16
        self.root.geometry(f"+{x}+40")

        # Drag state
        self._drag_x = 0
        self._drag_y = 0

        # Hover expand/collapse
        self._collapse_id = None
        self.root.bind("<Enter>", self._on_enter)
        self.root.bind("<Leave>", self._on_leave)

        # Midnight check every 30 s
        self._check_date_loop()

        # Close → tray
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

        # Tray icon
        self.tray_icon = None
        threading.Thread(target=self._setup_tray, daemon=True).start()

    # ----- Mini view (compact table) -----

    def _build_mini(self):
        self.mini_frame = tk.Frame(self.outer, bg=BG_COLOR, cursor="fleur")
        self.mini_frame.pack()
        self.mini_frame.bind("<ButtonPress-1>", self._start_drag)
        self.mini_frame.bind("<B1-Motion>", self._on_drag)

        self.mini_emoji_labels = {}
        self.mini_value_labels = {}

        for i, habit in enumerate(self.habits):
            key = habit["key"]
            count = self.data[self.today].get(key, 0)
            color = habit_color(habit, count)

            emoji_lbl = tk.Label(
                self.mini_frame, text=habit["emoji"],
                bg=BG_COLOR, fg=color, font=("Segoe UI Emoji", 11),
                padx=3,
            )
            emoji_lbl.grid(row=0, column=i, padx=1, pady=(2, 0))
            emoji_lbl.bind("<ButtonPress-1>", self._start_drag)
            emoji_lbl.bind("<B1-Motion>", self._on_drag)

            val_lbl = tk.Label(
                self.mini_frame, text=str(count),
                bg=BG_COLOR, fg=color, font=("Segoe UI", 9, "bold"),
                width=2,
            )
            val_lbl.grid(row=1, column=i, padx=1, pady=(0, 2))
            val_lbl.bind("<ButtonPress-1>", self._start_drag)
            val_lbl.bind("<B1-Motion>", self._on_drag)

            self.mini_emoji_labels[key] = emoji_lbl
            self.mini_value_labels[key] = val_lbl

        # Close button after last emoji column
        close_btn = tk.Label(
            self.mini_frame, text="\u2715", bg=BG_COLOR, fg="#6c7086",
            font=("Segoe UI", 9), cursor="hand2",
        )
        close_btn.grid(row=0, column=len(self.habits), rowspan=2, padx=(2, 4))
        close_btn.bind("<Button-1>", lambda e: self._tray_exit())

    # ----- Expanded view (full controls) -----

    def _build_expanded(self):
        self.expanded_frame = tk.Frame(self.outer, bg=BG_COLOR)
        self.expanded_frame.pack(fill="x")

        self.row_widgets = {}
        for habit in self.habits:
            self._build_habit_row(habit)

    def _build_habit_row(self, habit: dict):
        key = habit["key"]
        goal = habit["goal"]
        higher = habit["higher_is_better"]
        count = self.data[self.today].get(key, 0)

        frame = tk.Frame(self.expanded_frame, bg=ROW_BG, pady=2)
        frame.pack(fill="x", padx=2, pady=1)

        # Pack from right first so these appear stably during animation
        counter = tk.Label(
            frame, text="", bg=ROW_BG, font=("Segoe UI", 9, "bold"), width=5, anchor="e",
        )
        counter.pack(side="right", padx=(2, 6))

        bar_w, bar_h = 80, 10
        canvas = tk.Canvas(frame, width=bar_w, height=bar_h, bg=ROW_BG, bd=0, highlightthickness=0)
        canvas.pack(side="right", padx=4)

        label = tk.Label(
            frame, text=f"{habit['emoji']} {habit['name']}",
            bg=ROW_BG, fg=TEXT_COLOR, font=("Segoe UI", 9), width=11, anchor="w",
        )
        label.pack(side="right", padx=2)

        # +/- buttons packed last from the left
        minus_btn = tk.Button(
            frame, text="\u2212", width=2, font=("Segoe UI", 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            command=lambda: self._change(key, -1),
        )
        minus_btn.pack(side="left", padx=(4, 1))

        plus_btn = tk.Button(
            frame, text="+", width=2, font=("Segoe UI", 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            command=lambda: self._change(key, 1),
        )
        plus_btn.pack(side="left", padx=(1, 4))

        self.row_widgets[key] = {
            "canvas": canvas, "counter": counter, "label": label,
            "goal": goal, "higher_is_better": higher,
            "bar_w": bar_w, "bar_h": bar_h,
        }
        self._update_row(key, count)

    def _update_row(self, key: str, count: int):
        w = self.row_widgets[key]
        goal = w["goal"]
        higher = w["higher_is_better"]
        canvas = w["canvas"]
        bar_w, bar_h = w["bar_w"], w["bar_h"]

        habit = next(h for h in self.habits if h["key"] == key)
        color = habit_color(habit, count)

        w["counter"].config(text=f"{count}/{goal}", fg=color)

        canvas.delete("all")
        canvas.create_rectangle(0, 0, bar_w, bar_h, fill=BAR_BG, outline="")
        if goal > 0:
            fill_ratio = min(count / goal, 1.0)
        else:
            fill_ratio = 0.0 if count > 0 else 1.0
        fill_w = int(bar_w * fill_ratio)
        if fill_w > 0:
            canvas.create_rectangle(0, 0, fill_w, bar_h, fill=color, outline="")

    def _update_mini(self, key: str, count: int):
        habit = next(h for h in self.habits if h["key"] == key)
        color = habit_color(habit, count)
        self.mini_emoji_labels[key].config(fg=color)
        self.mini_value_labels[key].config(text=str(count), fg=color)

    # ----- Expand / collapse with animation -----

    def _on_enter(self, event):
        if self._collapse_id is not None:
            self.root.after_cancel(self._collapse_id)
            self._collapse_id = None
        self.root.attributes("-alpha", HOVER_ALPHA)
        if not self.expanded:
            self.expanded = True
            self._animate_expand()

    def _on_leave(self, event):
        if self._collapse_id is not None:
            self.root.after_cancel(self._collapse_id)
        self._collapse_id = self.root.after(150, self._do_collapse)

    def _do_collapse(self):
        self._collapse_id = None
        if self.expanded:
            self.expanded = False
            self._animate_collapse()

    def _animate_expand(self):
        target_h = self.expanded_frame.winfo_reqheight()
        self.expanded_frame.pack_propagate(False)
        self.expanded_frame.config(height=1)
        self.expanded_frame.pack(fill="x", after=self.mini_frame)
        self._anim_step(1, target_h, expanding=True)

    def _animate_collapse(self):
        current_h = self.expanded_frame.winfo_height()
        self.expanded_frame.pack_propagate(False)
        self._anim_step(current_h, 0, expanding=False)

    def _anim_step(self, current_h, target_h, expanding):
        STEP = 20
        DELAY = 8

        if expanding:
            current_h = min(current_h + STEP, target_h)
        else:
            current_h = max(current_h - STEP, target_h)

        self.expanded_frame.config(height=max(current_h, 1))
        self.root.update_idletasks()

        if current_h != target_h:
            self.root.after(DELAY, self._anim_step, current_h, target_h, expanding)
        else:
            if expanding:
                self.expanded_frame.pack_propagate(True)
            else:
                self.expanded_frame.pack_forget()
                self.expanded_frame.pack_propagate(True)
                self.root.attributes("-alpha", IDLE_ALPHA)

    # ----- Actions -----

    def _change(self, key: str, delta: int):
        self._ensure_today()
        val = self.data[self.today].get(key, 0) + delta
        if val < 0:
            val = 0
        self.data[self.today][key] = val
        save_data(self.data)
        self._update_row(key, val)
        self._update_mini(key, val)

    def _ensure_today(self):
        current = today_key()
        if current != self.today:
            self.today = current
            self.data = ensure_today(self.data, self.habits)
            for habit in self.habits:
                key = habit["key"]
                count = self.data[self.today].get(key, 0)
                self._update_row(key, count)
                self._update_mini(key, count)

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
            return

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
