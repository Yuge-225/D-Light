#!/bin/bash
# usage: start_all.sh [data folder] [extra flags for the flower, e.g. --sim --offline]
# Starts all three: the web flower, the sunflower (through flower_plus.py, which
# includes Jason's demo wrapper), and the dock bridge. Logs go to ~/dlight_badge/logs/.
# Stop with ~/dlight_badge/stop_flower.sh and:  pkill -f dlight_web/app.py; pkill -f badge_dock.py
data="${1:-$HOME/dlight_badge/demo_data}"; [ $# -ge 1 ] && shift
web="$(cd "$(dirname "$0")" && pwd)"
repo="${SUNFLOWER_REPO:-/home/pi/IDD_Final_Project}"
logs="$HOME/dlight_badge/logs"; mkdir -p "$logs"
export PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SUNFLOWER_REPO="$repo" DLIGHT_SUNFLOWER_DATA="$data"

cd "$web" && setsid nohup "$repo/.venv/bin/python" app.py > "$logs/web.log" 2>&1 &
sleep 2
cd "$repo" || exit 1
setsid nohup bash -c "tail -f /dev/null | exec .venv/bin/python '$web/flower_plus.py' --no-tft --data '$data' $*" > "$logs/flower.log" 2>&1 &
sleep 4
setsid nohup python3 "$HOME/dlight_badge/badge_dock.py" --loop --demo > "$logs/bridge.log" 2>&1 &

ip="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo "started web + flower + bridge; data: $data"
echo "web flower: http://${ip:-<pi-address>}:8000    logs: $logs/{web,flower,bridge}.log"
[ -n "$GROQ_API_KEY" ] || [ -f "$HOME/dlight_badge/groq_key.txt" ] || echo "note: no Groq key yet, so the flower cannot talk (see README, Talking to the flower)"
