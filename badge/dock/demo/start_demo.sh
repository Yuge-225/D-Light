#!/bin/bash
# usage: start_demo.sh [data folder] [log file] [extra flags, e.g. --sim --offline]
# Starts the teammate's sunflower through the demo wrapper (flower_demo.py):
# the same program, plus the demo days and the jubilant routine (SUN-12).
# The data folder is one of its own: a demo day replaces today's samples.
data="${1:-$HOME/dlight_badge/demo_data}"; log="${2:-$HOME/dlight_badge/logs/demo.log}"
if [ $# -ge 2 ]; then shift 2; else shift $#; fi
here="$(cd "$(dirname "$0")" && pwd)"
cd /home/pi/IDD_Final_Project || exit 1
mkdir -p "$(dirname "$log")"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
setsid nohup bash -c "tail -f /dev/null | exec .venv/bin/python '$here/flower_demo.py' --no-tft --data '$data' $*" > "$log" 2>&1 &
echo "started (demo wrapper); log: $log"
