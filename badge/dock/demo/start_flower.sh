#!/bin/bash
# usage: start_flower.sh <data folder> <log file> [extra flags, e.g. --sim --offline]
# Starts the teammate's sunflower with its sync server on, in a separate data folder.
data="$1"; log="$2"; shift 2
cd /home/pi/IDD_Final_Project || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
setsid nohup bash -c "tail -f /dev/null | exec .venv/bin/python -m sunflower.app --no-tft --data '$data' $*" > "$log" 2>&1 &
echo "started"
