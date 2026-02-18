#!/usr/bin/env bash
# Launch the habits overlay, killing any existing instance first.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG_FILE="$SCRIPT_DIR/overlay.log"

# Use python3 if available, fall back to python
if command -v python3 &>/dev/null; then
    PYTHON=python3
elif command -v python &>/dev/null; then
    PYTHON=python
else
    echo "Error: Python not found. Install Python 3.10+." >&2
    exit 1
fi

# Check tkinter is available
if ! "$PYTHON" -c "import tkinter" 2>/dev/null; then
    echo "Error: tkinter not found. Install it with:" >&2
    if [[ "$OSTYPE" == darwin* ]]; then
        echo "  brew install python-tk    (Homebrew)" >&2
        echo "  Or reinstall Python from https://python.org (includes tkinter)" >&2
    else
        echo "  sudo apt install python3-tk       (Debian/Ubuntu)" >&2
        echo "  sudo dnf install python3-tkinter   (Fedora)" >&2
        echo "  sudo pacman -S tk                  (Arch)" >&2
    fi
    exit 1
fi

# Check pip dependencies
MISSING=()
"$PYTHON" -c "import pystray" 2>/dev/null || MISSING+=(pystray)
"$PYTHON" -c "import PIL" 2>/dev/null    || MISSING+=(Pillow)
if [[ ${#MISSING[@]} -gt 0 ]]; then
    echo "Error: Missing Python packages: ${MISSING[*]}" >&2
    echo "  Install with: $PYTHON -m pip install ${MISSING[*]}" >&2
    exit 1
fi

# Kill existing instances
pkill -f "python.*overlay\.py" 2>/dev/null

# Launch in background, logging stderr so crashes aren't silent
nohup "$PYTHON" "$SCRIPT_DIR/overlay.py" > /dev/null 2>"$LOG_FILE" &
APP_PID=$!

# Wait briefly and check if the process is still running
sleep 1
if ! kill -0 "$APP_PID" 2>/dev/null; then
    echo "Error: overlay failed to start. Log:" >&2
    cat "$LOG_FILE" >&2
    exit 1
fi
