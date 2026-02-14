# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

A cross-platform desktop habit tracker (Windows, macOS, Linux) that displays as a Tkinter overlay widget. It shows a compact mini-view (emoji + count) that expands on hover to reveal full controls with progress bars. Minimizes to the system tray via pystray.

## Running the App

```bash
# Normal (with console)
python overlay.py

# Background (no console window) — Windows batch launcher
pythonw overlay.py
track_goals.bat

# macOS / Linux shell launcher
./track_goals.sh
```

## Dependencies

Python 3.10+ (uses `list[dict]` type hints). Install with:
```
pip install -r requirements.txt
```
Dependencies: `pystray`, `Pillow`. Tkinter is from the standard library.

## Architecture

Entry point in root, application code in `src/` package, user-modifiable files in root:

- **`overlay.py`** — Entry point (thin wrapper). Imports from `src.ui` and calls `run()`.
- **`src/ui.py`** — `HabitsOverlay` class: the Tkinter window with mini-view (grid of emojis), animated expand/collapse to full view with +/- buttons and progress bars. Handles drag-to-move, hover events, and midnight date rollover (30s polling).
- **`src/config.py`** — Reads theme colors, opacity, and window position from `config.ini`. Platform-aware font constants (`FONT_FAMILY`, `EMOJI_FONT`), `load_habits()` from `goals.csv`, `habit_color()` for green/grey/red status logic, and `save_position()` to persist window coordinates on exit.
- **`src/data.py`** — CSV persistence via `habits_data.csv` (in project root). One row per date, one column per habit. Auto-created on first run.
- **`src/tray.py`** — System tray icon setup using pystray. Runs in a daemon thread. Show/Hide/Exit menu.

Modules inside `src/` use relative imports (e.g. `from .config import ...`). File paths in `config.py` and `data.py` use `Path(__file__).parent.parent` to resolve to the project root.

## Key Data Files

- **`goals.csv`** — Defines habits: `key, name, emoji, goal_amount, higher_is_better`. Add/remove rows to change tracked habits.
- **`config.ini`** — User-editable settings: `[colors]` (Catppuccin Mocha theme), `[opacity]`, and `[position]` (x/y, saved on exit so the app reopens where you left it; `x=-1` means top-right default).
- **`habits_data.csv`** — Runtime data store. CSV with `date` column + one column per habit key. Auto-created on first run.

## Design Notes

- The overlay is always-on-top (`-topmost`) and borderless (`overrideredirect`). Draggable via the mini-frame.
- `higher_is_better=false` habits (like "No Sugar") use inverted color logic: green when count <= goal, red when exceeded.
- The window width is locked to the wider of mini/expanded views to prevent flickering during animation.
- The tray icon runs in a background daemon thread; UI mutations are marshalled back to the main thread via `root.after()`.
- Fonts are selected per-platform in `config.py` (Segoe UI / SF Pro / Noto Sans). Window transparency (`-alpha`) is wrapped in a try/except for Linux WMs without compositor support.
