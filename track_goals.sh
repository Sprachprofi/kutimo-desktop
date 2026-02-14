#!/usr/bin/env bash
# Launch the habits overlay, killing any existing instance first.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

# Kill existing instances
pkill -f "python.*overlay\.py" 2>/dev/null

# Launch in background
nohup python "$SCRIPT_DIR/overlay.py" > /dev/null 2>&1 &
