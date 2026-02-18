"""Tkinter overlay window — mini and expanded views."""

import threading
import time
import tkinter as tk
import webbrowser

from .config import (
    BG_COLOR, ROW_BG, TEXT_COLOR, RED, BAR_BG, BUTTON_BG, BUTTON_FG,
    IDLE_ALPHA, HOVER_ALPHA, FONT_FAMILY, EMOJI_FONT,
    START_X, START_Y, save_position,
    load_habits, habit_color,
)
from .data import load_data, save_data, today_key, ensure_today, get_streak
from .sync import SyncManager
from .tray import setup_tray, _exit as tray_exit


class HabitsOverlay:
    def __init__(self):
        self.habits = load_habits()
        self.data = ensure_today(load_data(), self.habits)
        self.today = today_key()
        self.expanded = False
        self._expand_upward = False
        self.tray_icon = None
        self.streaks = {h["key"]: get_streak(self.data, h) for h in self.habits}
        self._last_expand_sync = 0.0

        # --- root window ---
        self.root = tk.Tk()
        self.root.title("Habits")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self._set_alpha(IDLE_ALPHA)
        self.root.configure(bg=BG_COLOR)
        self.root.resizable(False, False)

        # Container for everything
        self.outer = tk.Frame(self.root, bg=BG_COLOR, cursor="fleur")
        self.outer.pack(padx=2, pady=2)
        self.root.bind("<ButtonPress-1>", self._start_drag)
        self.root.bind("<B1-Motion>", self._on_drag)
        self.outer.bind("<ButtonPress-1>", self._start_drag)
        self.outer.bind("<B1-Motion>", self._on_drag)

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

        # Position from config (x=-1 means top-right default)
        self.root.update_idletasks()
        if START_X < 0:
            screen_w = self.root.winfo_screenwidth()
            x = screen_w - self.root.winfo_reqwidth() - 36
        else:
            x = START_X
        self.root.geometry(f"+{x}+{START_Y}")

        # Drag state
        self._drag_x = 0
        self._drag_y = 0
        self.root.bind("<ButtonRelease-1>", self._end_drag)

        # Hover expand/collapse
        self._collapse_id = None
        self.root.bind("<Enter>", self._on_enter)
        self.root.bind("<Leave>", self._on_leave)

        # Midnight check every 30 s
        self._check_date_loop()

        # Close -> tray
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)

        # Tray icon in background thread
        threading.Thread(target=setup_tray, args=(self,), daemon=True).start()

        # Server sync
        self.sync_manager = SyncManager(self)
        self.sync_manager.start()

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
                bg=BG_COLOR, fg=color, font=(EMOJI_FONT, 11),
                padx=3,
            )
            emoji_lbl.grid(row=0, column=i, padx=1, pady=(2, 0))
            emoji_lbl.bind("<ButtonPress-1>", self._start_drag)
            emoji_lbl.bind("<B1-Motion>", self._on_drag)

            val_lbl = tk.Label(
                self.mini_frame, text=str(count),
                bg=BG_COLOR, fg=color, font=(FONT_FAMILY, 9, "bold"),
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
            font=(FONT_FAMILY, 9), cursor="hand2",
        )
        close_btn.grid(row=0, column=len(self.habits), rowspan=2, padx=(2, 4))
        close_btn.bind("<Button-1>", lambda e: tray_exit(self))

    # ----- Expanded view (full controls) -----

    def _build_expanded(self):
        self.expanded_frame = tk.Frame(self.outer, bg=BG_COLOR)
        self.expanded_frame.pack(fill="x")
        self.expanded_frame.bind("<ButtonPress-1>", self._start_drag)
        self.expanded_frame.bind("<B1-Motion>", self._on_drag)

        self.row_widgets = {}
        for habit in self.habits:
            self._build_habit_row(habit)

        # Sync button (only shown if sync is possible)
        self.sync_btn_frame = tk.Frame(self.expanded_frame, bg=BG_COLOR)
        self.sync_btn_frame.pack(fill="x", padx=2, pady=(2, 1))
        self.sync_btn = tk.Button(
            self.sync_btn_frame, text="\u21BB Sync", font=(FONT_FAMILY, 8),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            cursor="hand2", command=self._on_sync_click,
        )
        self.sync_btn.pack(side="right", padx=4)

    def _build_habit_row(self, habit: dict):
        key = habit["key"]
        goal = habit["goal"]
        higher = habit["higher_is_better"]
        count = self.data[self.today].get(key, 0)

        frame = tk.Frame(self.expanded_frame, bg=ROW_BG, pady=2)
        frame.pack(fill="x", padx=2, pady=1)
        frame.bind("<ButtonPress-1>", self._start_drag)
        frame.bind("<B1-Motion>", self._on_drag)

        # Pack from right first so these appear stably during animation
        counter = tk.Label(
            frame, text="", bg=ROW_BG, font=(FONT_FAMILY, 9, "bold"), width=5, anchor="e",
        )
        counter.pack(side="right", padx=(2, 6))
        counter.bind("<ButtonPress-1>", self._start_drag)
        counter.bind("<B1-Motion>", self._on_drag)

        bar_w, bar_h = 80, 10
        canvas = tk.Canvas(frame, width=bar_w, height=bar_h, bg=ROW_BG, bd=0, highlightthickness=0)
        canvas.pack(side="right", padx=4)
        canvas.bind("<ButtonPress-1>", self._start_drag)
        canvas.bind("<B1-Motion>", self._on_drag)

        streak = self.streaks.get(key, 0)
        label_frame = tk.Frame(frame, bg=ROW_BG)
        label_frame.pack(side="right", padx=2)
        label_frame.bind("<ButtonPress-1>", self._start_drag)
        label_frame.bind("<B1-Motion>", self._on_drag)

        label = tk.Label(
            label_frame, text=f"{habit['emoji']} {habit['name']}",
            bg=ROW_BG, fg=TEXT_COLOR, font=(FONT_FAMILY, 9), anchor="w",
        )
        label.pack(side="left")
        label.bind("<ButtonPress-1>", self._start_drag)
        label.bind("<B1-Motion>", self._on_drag)

        streak_lbl = tk.Label(
            label_frame, text=f" \U0001F525{streak}" if streak > 0 else "",
            bg=ROW_BG, fg=RED, font=(FONT_FAMILY, 9), anchor="w",
        )
        streak_lbl.pack(side="left")
        streak_lbl.bind("<ButtonPress-1>", self._start_drag)
        streak_lbl.bind("<B1-Motion>", self._on_drag)

        # +/- buttons packed last from the left
        minus_btn = tk.Button(
            frame, text="\u2212", width=2, font=(FONT_FAMILY, 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            command=lambda: self._change(key, -1),
        )
        minus_btn.pack(side="left", padx=(4, 1))

        plus_btn = tk.Button(
            frame, text="+", width=2, font=(FONT_FAMILY, 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            command=lambda: self._change(key, 1),
        )
        plus_btn.pack(side="left", padx=(1, 4))

        self.row_widgets[key] = {
            "canvas": canvas, "counter": counter, "label": label,
            "streak_lbl": streak_lbl,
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

    # ----- Streak helpers -----

    def _update_streaks(self):
        """Recalculate streaks and update expanded-view labels."""
        for habit in self.habits:
            key = habit["key"]
            old = self.streaks.get(key, 0)
            new = get_streak(self.data, habit)
            self.streaks[key] = new
            w = self.row_widgets[key]
            w["streak_lbl"].config(text=f" \U0001F525{new}" if new > 0 else "")
            if new > old and self._is_milestone(new):
                self._show_toast(habit, new)

    @staticmethod
    def _is_milestone(streak: int) -> bool:
        return streak in (3, 7, 14, 30, 100) or (streak > 0 and streak % 10 == 0)

    def _show_toast(self, habit: dict, streak: int):
        """Show a brief overlay celebrating a streak milestone."""
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        try:
            toast.attributes("-alpha", 0.95)
        except tk.TclError:
            pass

        msg = f"\U0001F525 {habit['emoji']} {habit['name']}: {streak}-day streak!"
        lbl = tk.Label(
            toast, text=msg, bg="#f9e2af", fg="#1e1e2e",
            font=(FONT_FAMILY, 12, "bold"), padx=16, pady=10,
        )
        lbl.pack()

        toast.update_idletasks()
        tw = toast.winfo_reqwidth()
        th = toast.winfo_reqheight()
        sx = self.root.winfo_screenwidth()
        toast.geometry(f"+{(sx - tw) // 2}+{60}")

        def fade_out(alpha=0.95):
            alpha -= 0.05
            if alpha <= 0:
                toast.destroy()
                return
            try:
                toast.attributes("-alpha", alpha)
            except tk.TclError:
                toast.destroy()
                return
            toast.after(50, fade_out, alpha)

        toast.after(2000, fade_out)

    # ----- Helpers -----

    def _set_alpha(self, value: float):
        """Set window transparency, silently ignoring unsupported WMs."""
        try:
            self.root.attributes("-alpha", value)
        except tk.TclError:
            pass

    # ----- Expand / collapse with animation -----

    def _on_enter(self, event):
        if self._collapse_id is not None:
            self.root.after_cancel(self._collapse_id)
            self._collapse_id = None
        self._set_alpha(HOVER_ALPHA)
        if not self.expanded:
            self.expanded = True
            self._animate_expand()
            now = time.monotonic()
            if now - self._last_expand_sync >= 60:
                self._last_expand_sync = now
                self.sync_manager.sync_now()

    def _on_leave(self, event):
        if self._collapse_id is not None:
            self.root.after_cancel(self._collapse_id)
        self._collapse_id = self.root.after(300, self._do_collapse)

    def _mouse_inside(self) -> bool:
        """Check if the mouse pointer is actually within the window bounds."""
        try:
            mx = self.root.winfo_pointerx()
            my = self.root.winfo_pointery()
            wx = self.root.winfo_rootx()
            wy = self.root.winfo_rooty()
            ww = self.root.winfo_width()
            wh = self.root.winfo_height()
            return wx <= mx < wx + ww and wy <= my < wy + wh
        except tk.TclError:
            return False

    def _do_collapse(self):
        self._collapse_id = None
        if self._mouse_inside():
            return
        if self.expanded:
            self.expanded = False
            self._animate_collapse()

    def _should_expand_upward(self) -> bool:
        """Check if expanding downward would push the window off-screen."""
        screen_h = self.root.winfo_screenheight()
        win_y = self.root.winfo_y()
        mini_h = self.mini_frame.winfo_height()
        expanded_h = self.expanded_frame.winfo_reqheight()
        # 8 accounts for outer padding
        return (win_y + mini_h + expanded_h + 8) > screen_h

    def _animate_expand(self):
        target_h = self.expanded_frame.winfo_reqheight()
        self._expand_upward = self._should_expand_upward()
        self.expanded_frame.pack_propagate(False)
        self.expanded_frame.config(height=1)
        if self._expand_upward:
            self.expanded_frame.pack(fill="x", before=self.mini_frame)
        else:
            self.expanded_frame.pack(fill="x", after=self.mini_frame)
        self._prev_anim_h = 1
        self._anim_step(1, target_h, expanding=True)

    def _animate_collapse(self):
        current_h = self.expanded_frame.winfo_height()
        self.expanded_frame.pack_propagate(False)
        self._prev_anim_h = current_h
        self._anim_step(current_h, 0, expanding=False)

    def _anim_step(self, current_h, target_h, expanding):
        STEP = 20
        DELAY = 8

        prev_h = self._prev_anim_h
        if expanding:
            current_h = min(current_h + STEP, target_h)
        else:
            current_h = max(current_h - STEP, target_h)

        self.expanded_frame.config(height=max(current_h, 1))
        self.root.update_idletasks()

        # Shift window Y so the mini-frame stays in place on screen
        if self._expand_upward:
            delta = current_h - prev_h
            new_y = self.root.winfo_y() - delta
            self.root.geometry(f"+{self.root.winfo_x()}+{new_y}")

        self._prev_anim_h = current_h

        if current_h != target_h:
            self.root.after(DELAY, self._anim_step, current_h, target_h, expanding)
        else:
            if expanding:
                self.expanded_frame.pack_propagate(True)
            else:
                self.expanded_frame.pack_forget()
                self.expanded_frame.pack_propagate(True)
                self._set_alpha(IDLE_ALPHA)

    # ----- Actions -----

    def _change(self, key: str, delta: int):
        self._ensure_today()
        habit = next(h for h in self.habits if h["key"] == key)
        val = self.data[self.today].get(key, 0) + delta
        if val < 0:
            val = 0
        self.data[self.today][key] = val
        save_data(self.data)
        self._update_row(key, val)
        self._update_mini(key, val)
        self.sync_manager.notify_change(self.today, key)

    def _ensure_today(self):
        current = today_key()
        if current != self.today:
            self.today = current
            self.data = ensure_today(self.data, self.habits)
            self._update_streaks()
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

    def _end_drag(self, event):
        save_position(self.root.winfo_x(), self.root.winfo_y())

    # ----- Window visibility -----

    def show_window(self):
        self.root.deiconify()
        self.root.attributes("-topmost", True)

    def hide_window(self):
        self.root.withdraw()

    # ----- Sync UI methods -----

    def _on_sync_click(self):
        if not self.sync_manager.enabled:
            self._prompt_credentials()
            return
        self.sync_manager.sync_now()

    def _prompt_credentials(self):
        """Show dialog prompting the user to get credentials from kutimo.app."""
        dialog = tk.Toplevel(self.root)
        dialog.overrideredirect(True)
        dialog.attributes("-topmost", True)
        try:
            dialog.attributes("-alpha", 0.97)
        except tk.TclError:
            pass
        dialog.configure(bg=BG_COLOR)

        tk.Label(
            dialog,
            text="To start syncing your progress, you need\n"
                 "to get credentials from kutimo.app.\n\n"
                 "Do you want to go there now?",
            bg=BG_COLOR, fg=TEXT_COLOR, font=(FONT_FAMILY, 10),
            justify="center",
        ).pack(padx=16, pady=(12, 8))

        btn_frame = tk.Frame(dialog, bg=BG_COLOR)
        btn_frame.pack(padx=12, pady=(4, 12))

        tk.Button(
            btn_frame, text="Yes", font=(FONT_FAMILY, 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            cursor="hand2", padx=14, pady=4,
            command=lambda: (dialog.destroy(), webbrowser.open("https://kutimo.app/download#credentials")),
        ).pack(side="left", padx=4)

        tk.Button(
            btn_frame, text="No", font=(FONT_FAMILY, 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            cursor="hand2", padx=14, pady=4,
            command=dialog.destroy,
        ).pack(side="left", padx=4)

        dialog.update_idletasks()
        x = self.root.winfo_x()
        y = self.root.winfo_y() + self.root.winfo_height() + 4
        dialog.geometry(f"+{x}+{y}")

    def _refresh_display(self):
        """Refresh all displayed values from self.data (called after sync merges server data)."""
        self._ensure_today()
        for habit in self.habits:
            key = habit["key"]
            count = self.data[self.today].get(key, 0)
            self._update_row(key, count)
            self._update_mini(key, count)
        self._update_streaks()

    def _reload_goals(self, new_goals: list[dict]):
        """Replace habit list with server goals and rebuild UI."""
        self.habits = new_goals
        self.data = ensure_today(self.data, self.habits)
        self.streaks = {h["key"]: get_streak(self.data, h) for h in self.habits}

        # Rebuild mini view
        for widget in self.mini_frame.winfo_children():
            widget.destroy()
        self.mini_emoji_labels = {}
        self.mini_value_labels = {}
        for i, habit in enumerate(self.habits):
            key = habit["key"]
            count = self.data[self.today].get(key, 0)
            color = habit_color(habit, count)
            emoji_lbl = tk.Label(
                self.mini_frame, text=habit["emoji"],
                bg=BG_COLOR, fg=color, font=(EMOJI_FONT, 11), padx=3,
            )
            emoji_lbl.grid(row=0, column=i, padx=1, pady=(2, 0))
            emoji_lbl.bind("<ButtonPress-1>", self._start_drag)
            emoji_lbl.bind("<B1-Motion>", self._on_drag)
            val_lbl = tk.Label(
                self.mini_frame, text=str(count),
                bg=BG_COLOR, fg=color, font=(FONT_FAMILY, 9, "bold"), width=2,
            )
            val_lbl.grid(row=1, column=i, padx=1, pady=(0, 2))
            val_lbl.bind("<ButtonPress-1>", self._start_drag)
            val_lbl.bind("<B1-Motion>", self._on_drag)
            self.mini_emoji_labels[key] = emoji_lbl
            self.mini_value_labels[key] = val_lbl

        close_btn = tk.Label(
            self.mini_frame, text="\u2715", bg=BG_COLOR, fg="#6c7086",
            font=(FONT_FAMILY, 9), cursor="hand2",
        )
        close_btn.grid(row=0, column=len(self.habits), rowspan=2, padx=(2, 4))
        close_btn.bind("<Button-1>", lambda e: tray_exit(self))

        # Rebuild expanded view
        for widget in self.expanded_frame.winfo_children():
            widget.destroy()
        self.row_widgets = {}
        for habit in self.habits:
            self._build_habit_row(habit)
        self.sync_btn_frame = tk.Frame(self.expanded_frame, bg=BG_COLOR)
        self.sync_btn_frame.pack(fill="x", padx=2, pady=(2, 1))
        self.sync_btn = tk.Button(
            self.sync_btn_frame, text="\u21BB Sync", font=(FONT_FAMILY, 8),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            cursor="hand2", command=self._on_sync_click,
        )
        self.sync_btn.pack(side="right", padx=4)

        # Recalculate fixed width
        self.root.update_idletasks()

    def _prompt_goal_change(self, server_goals: list[dict]):
        """Show dialog when server goals have different keys than local."""
        local_keys = {h["key"] for h in self.habits}
        server_keys = {g["key"] for g in server_goals}
        added = [g for g in server_goals if g["key"] not in local_keys]
        removed = [h for h in self.habits if h["key"] not in server_keys]

        dialog = tk.Toplevel(self.root)
        dialog.overrideredirect(True)
        dialog.attributes("-topmost", True)
        try:
            dialog.attributes("-alpha", 0.97)
        except tk.TclError:
            pass
        dialog.configure(bg=BG_COLOR)

        tk.Label(
            dialog, text="Goals changed on server",
            bg=BG_COLOR, fg=TEXT_COLOR, font=(FONT_FAMILY, 11, "bold"),
        ).pack(padx=12, pady=(10, 4))

        for g in added:
            tk.Label(
                dialog, text=f"  + {g['emoji']} {g['name']}",
                bg=BG_COLOR, fg=habit_color({"goal": 1, "higher_is_better": True}, 1),
                font=(FONT_FAMILY, 10), anchor="w",
            ).pack(padx=12, fill="x")
        for h in removed:
            tk.Label(
                dialog, text=f"  \u2212 {h['emoji']} {h['name']}",
                bg=BG_COLOR, fg=RED, font=(FONT_FAMILY, 10), anchor="w",
            ).pack(padx=12, fill="x")

        btn_frame = tk.Frame(dialog, bg=BG_COLOR)
        btn_frame.pack(padx=12, pady=(8, 10))

        tk.Button(
            btn_frame, text="Use online", font=(FONT_FAMILY, 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            cursor="hand2", padx=10, pady=4,
            command=lambda: self._accept_server_goals(dialog, server_goals),
        ).pack(side="left", padx=4)

        tk.Button(
            btn_frame, text="Keep local", font=(FONT_FAMILY, 9, "bold"),
            bg=BUTTON_BG, fg=BUTTON_FG, bd=0, activebackground="#45475a",
            cursor="hand2", padx=10, pady=4,
            command=lambda: self._keep_local_goals(dialog),
        ).pack(side="left", padx=4)

        dialog.update_idletasks()
        x = self.root.winfo_x()
        y = self.root.winfo_y() + self.root.winfo_height() + 4
        dialog.geometry(f"+{x}+{y}")

    def _accept_server_goals(self, dialog: tk.Toplevel, server_goals: list[dict]):
        dialog.destroy()
        from .sync import save_goals_csv
        save_goals_csv(server_goals)
        self._reload_goals(server_goals)

    def _keep_local_goals(self, dialog: tk.Toplevel):
        dialog.destroy()
        self.sync_manager.push_local_goals()

    def _show_sync_error(self, message: str):
        """Show a brief error toast for sync issues."""
        toast = tk.Toplevel(self.root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        try:
            toast.attributes("-alpha", 0.95)
        except tk.TclError:
            pass
        lbl = tk.Label(
            toast, text=message, bg=RED, fg="#1e1e2e",
            font=(FONT_FAMILY, 10, "bold"), padx=16, pady=10,
            justify="center",
        )
        lbl.pack()
        toast.update_idletasks()
        tw = toast.winfo_reqwidth()
        sx = self.root.winfo_screenwidth()
        toast.geometry(f"+{(sx - tw) // 2}+{60}")

        def fade_out(alpha=0.95):
            alpha -= 0.03
            if alpha <= 0:
                toast.destroy()
                return
            try:
                toast.attributes("-alpha", alpha)
            except tk.TclError:
                toast.destroy()
                return
            toast.after(50, fade_out, alpha)

        toast.after(4000, fade_out)

    def run(self):
        self.root.mainloop()
