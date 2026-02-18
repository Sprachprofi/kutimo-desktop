# Kutimo — Desktop Habit Tracker

A lightweight, always-on-top desktop overlay that helps you track daily habits. It sits in the corner of your screen showing a compact row of emojis, and expands on hover to reveal full controls with progress bars, streak counters, and +/- buttons.

Runs on **Windows**, **macOS**, and **Linux**. Free and open source.

## Features

- **Compact mini-view** — a small row of emojis with counts, always visible on your desktop
- **Expand on hover** — full controls with progress bars, +/- buttons, and streak tracking
- **Streak milestones** — celebrates 3, 7, 14, 30, 100-day streaks, as well as any multiple of 10.
- **System tray** — minimizes to tray; show/hide/exit from the tray menu
- **Draggable** — drag the widget anywhere on screen; position is saved between sessions
- **Customizable habits** — edit `goals.csv` to track whatever matters to you
- **Themes** — ships with a dark theme (Catppuccin Mocha) and a light/grey theme; switch via `--theme` flag or create your custom theme in `config.ini`
- **Inverted goals** — supports "less is better" habits (e.g. "No Sugar") with inverted color logic
- **Optional sync** — sync your data across devices via [kutimo.app](https://kutimo.app)

## Install

Requires **Python 3.10+** and **Tkinter** (included with most Python installations).

```bash
git clone https://github.com/Sprachprofi/kutimo-desktop.git
cd kutimo-desktop
pip install -r requirements.txt
```

On Linux, you may need to install Tkinter separately:

```bash
# Debian / Ubuntu
sudo apt install python3-tk

# Fedora
sudo dnf install python3-tkinter

# Arch
sudo pacman -S tk
```

## Usage

```bash
python overlay.py
```

### Platform launchers

**Windows** — double-click one of the batch files (runs without a console window):

- `start_floating.bat` — dark theme
- `start_in_taskbar.bat` — grey/light theme

**macOS / Linux:**

```bash
./track_goals.sh
```

The shell launcher checks for dependencies, kills any existing instance, and runs in the background.

### Theme selection

Pass `--theme` to switch themes:

```bash
python overlay.py --theme grey
```

Or set `active = grey` under `[theme]` in `config.ini`.

## Customizing habits

Edit **`goals.csv`** to define what you want to track:

```csv
key,name,emoji,goal_amount,higher_is_better
learning,Learning,📚,1,true
exercise,Exercise,🏃,1,true
water,Water,💧,6,true
no_sugar,No Sugar,🚫,0,false
```

| Column | Description |
|---|---|
| `key` | Internal identifier (no spaces) |
| `name` | Display name |
| `emoji` | Shown in the mini-view and expanded view |
| `goal_amount` | Daily target |
| `higher_is_better` | `true` = green when count >= goal; `false` = green when count <= goal (for habits you want to avoid) |

Changes take effect on next launch.

## Configuration

**`config.ini`** controls appearance and behavior:

- **`[theme]`** — set `active` to `dark` or `grey`
- **`[theme.dark]` / `[theme.grey]`** — hex colors for each theme; window position (`x`, `y`) is saved here automatically
- **`[opacity]`** — `idle` (default 0.85) and `hover` (default 1.0) transparency

## Data storage

All data is stored locally in the project directory:

- **`habits_data.csv`** — one row per date, one column per habit (auto-created on first run)
- **`config.ini`** — your settings and window position
- **`goals.csv`** — your habit definitions

## Sync across devices

Kutimo can optionally sync your habit data across multiple devices via the sync server at [kutimo.app](https://kutimo.app). To set it up:

1. Visit [kutimo.app/download](https://kutimo.app/download) to get your credentials file
2. Place `kutimo-credentials.json` in the project root
3. The sync button in the expanded view will activate automatically

Sync is a paid feature that requires a small contribution to cover server costs. The desktop app itself is completely free to use without sync.

## Kutimo on other platforms

This repository is the open-source desktop version. Kutimo is also available as:

- **Web app** — [kutimo.app](https://kutimo.app)
- **iOS** — coming soon to the Apple App Store
- **Android** — coming soon to Google Play Store

The web and mobile versions are free to use. They are not open source but share the same sync server, so your habits stay in sync everywhere.

## License

This project is licensed under the [Creative Commons Attribution-NoDerivatives 4.0 International](https://creativecommons.org/licenses/by-nd/4.0/) license.

You are free to use and modify the code for personal use. Redistribution of modified versions is not permitted.
