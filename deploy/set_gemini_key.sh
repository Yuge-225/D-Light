#!/bin/bash
# Saves your Google Gemini API key on the Pi for the talking flower (web/talk.py), then checks it.
# Run it yourself on the Pi:   bash ~/IDD_Final_Project/deploy/set_gemini_key.sh
# The key is typed hidden, never echoed, never put on a command line, and the file is
# readable by you only. Check an existing key without changing it:  ... set_gemini_key.sh --check
# Get a free key at https://aistudio.google.com/apikey (personal Google account). Never commit it.
set -e
file="$HOME/dlight_badge/gemini_key.txt"

if [ "$1" != "--check" ]; then
    read -r -s -p "Paste your Gemini API key, then Enter: " key; echo
    key="$(printf '%s' "$key" | tr -d '[:space:]')"
    if [ ${#key} -lt 20 ]; then echo "That looks too short for a key; nothing saved."; exit 1; fi
    mkdir -p "$(dirname "$file")"
    (umask 077; printf '%s\n' "$key" > "$file")
    unset key
    echo "saved to $file (only you can read it)"
fi

[ -f "$file" ] || { echo "no key at $file"; exit 1; }
# check: one tiny real request per model (the model list also shows models a new key can't
# call, e.g. gemini-2.5-flash). The key is read from the file inside Python, not a command line.
python3 - "$file" "${DLIGHT_GEMINI_MODEL:-gemini-3.5-flash-lite}" "${DLIGHT_GEMINI_FALLBACK:-gemini-flash-lite-latest}" <<'EOF'
import json, sys, urllib.request, urllib.error
key, models = open(sys.argv[1]).read().strip(), sys.argv[2:]
ok = []
for m in models:
    body = json.dumps({"contents": [{"parts": [{"text": "Say OK."}]}]}).encode()
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                                 body, {"x-goog-api-key": key, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
        print(f"  {m}: ok")
        ok.append(m)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode() or "{}").get("error", {}).get("message", "")[:120]
        except ValueError:
            msg = ""
        print(f"  {m}: {e.code} {msg}")
        if e.code in (400, 401, 403):
            sys.exit("the key is wrong, deleted or not enabled for the Gemini API")
    except OSError as e:
        sys.exit(f"could not reach Google ({e}); check the Pi's internet")
if ok:
    print("key works. Double-click the knob (or Talk on the web page) to talk to the flower.")
else:
    sys.exit("no model answered; try again in a minute (503 = busy), or set DLIGHT_GEMINI_MODEL")
EOF
