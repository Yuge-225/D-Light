#!/bin/bash
# Saves your Groq API key on the Pi for the talking flower (web/talk.py), then checks it.
# Run it yourself on the Pi:   bash ~/IDD_Final_Project/deploy/set_groq_key.sh
# The key is typed hidden, never echoed, never put on a command line, and the file is
# readable by you only. Check an existing key without changing it:  ... set_groq_key.sh --check
# Get a free key at https://console.groq.com/keys . Never commit it to GitHub.
set -e
file="$HOME/dlight_badge/groq_key.txt"

if [ "$1" != "--check" ]; then
    read -r -s -p "Paste your Groq API key (starts with gsk_), then Enter: " key; echo
    key="$(printf '%s' "$key" | tr -d '[:space:]')"
    case "$key" in
        gsk_*) ;;
        *) echo "That doesn't start with gsk_; nothing saved."; exit 1 ;;
    esac
    mkdir -p "$(dirname "$file")"
    (umask 077; printf '%s\n' "$key" > "$file")
    unset key
    echo "saved to $file (only you can read it)"
fi

[ -f "$file" ] || { echo "no key at $file"; exit 1; }
# check: list the models with the key (read from the file inside Python, not on a command line)
python3 - "$file" <<'EOF'
import json, sys, urllib.request, urllib.error
key = open(sys.argv[1]).read().strip()
req = urllib.request.Request("https://api.groq.com/openai/v1/models",
                             headers={"Authorization": f"Bearer {key}", "User-Agent": "dlight-flower"})
try:
    ids = {m["id"] for m in json.load(urllib.request.urlopen(req, timeout=10))["data"]}
except urllib.error.HTTPError as e:
    sys.exit(f"Groq said {e.code}: the key is wrong or was deleted ({'401 = bad key' if e.code == 401 else e.reason})")
except OSError as e:
    sys.exit(f"could not reach Groq ({e}); check the Pi's internet")
need = ["whisper-large-v3-turbo", "openai/gpt-oss-20b"]
for m in need:
    print(f"  {m}: {'ok' if m in ids else 'NOT available to this key'}")
print("key works. Double-click the knob (or Talk on the web page) to talk to the flower."
      if all(m in ids for m in need) else "key works, but a model above is missing (set DLIGHT_STT_MODEL / DLIGHT_CHAT_MODEL)")
EOF
