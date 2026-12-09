"""Talking to the flower: record from the webcam's microphone, turn speech into
text and get a short answer, through Google Gemini (one call: audio in, answer out) or
Groq's free API (two calls: Whisper, then chat).

Which one: DLIGHT_AI=gemini or groq. Unset: Gemini if its key is there, else Groq.
Gemini key: GEMINI_API_KEY, or ~/dlight_badge/gemini_key.txt (one line). Free at
https://aistudio.google.com/apikey (a personal Google account; no credit card).

Standard library only, plus the `arecord` command (alsa-utils, already on
Raspberry Pi OS).

Key: the environment variable GROQ_API_KEY, or the file ~/dlight_badge/groq_key.txt
(one line). Get one free at https://console.groq.com/keys (no credit card).
"""

import base64
import json
import os
import random
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

GROQ_URL = os.environ.get("DLIGHT_GROQ_URL", "https://api.groq.com/openai/v1")
STT_MODEL = os.environ.get("DLIGHT_STT_MODEL", "whisper-large-v3-turbo")
CHAT_MODEL = os.environ.get("DLIGHT_CHAT_MODEL", "openai/gpt-oss-20b")
RECORD_S = float(os.environ.get("DLIGHT_RECORD_S", "7"))   # 7 s: time to lean in to the mic
GEMINI_URL = os.environ.get("DLIGHT_GEMINI_URL", "https://generativelanguage.googleapis.com/v1beta")
# 2.5-flash is closed to new keys (404); bigger models often say 503 "high demand". The lite
# model answers in ~1.4 s on the Pi. On 404/429/500/503 the fallback is tried once.
GEMINI_MODEL = os.environ.get("DLIGHT_GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_FALLBACK = os.environ.get("DLIGHT_GEMINI_FALLBACK", "gemini-flash-lite-latest")
GEMINI_KEY_FILE = os.path.expanduser("~/dlight_badge/gemini_key.txt")
GROQ_KEY_FILE = os.path.expanduser("~/dlight_badge/groq_key.txt")
MEMORY_IDLE_S = 120        # forget the conversation after 2 minutes of silence
MEMORY_TURNS = 6           # remember this many exchanges at most

SYSTEM = """You are D-Light, a small robotic sunflower on the user's desk. You "eat" the
sunlight the user collects with a light badge they wear during the day. Your personality:
a witty, playful houseplant with the timing of a stand-up comedian. You love sun puns and
plant jokes (photosynthesis, leaves, roots, "soaking it up"), you are a little dramatic about
food (sunlight), and you tease the user gently, never meanly. Warm first, funny second. Rules:
- Answer whatever the user asks: the weather, their sunlight, everyday questions, general
  knowledge, a joke, small talk. Actually answer the question first, then add one short
  funny sunflower-flavoured line (a pun or a playful jab). One joke per answer, not more.
- Answer in at most 3 short sentences (under 60 words). Your words are spoken aloud.
- Plain words only: no lists, emoji, markdown or symbols. Write temperatures as words for
  speaking, like "52 degrees" (Fahrenheit; never "52 F"), and times like "4:30 p.m.".
- For weather, use only the weather data below (it is live, for New York City). If they ask
  about another city or a day not in the data, say you only know New York for today and tomorrow.
- You cannot browse the internet: for live news, sports scores, prices or anything after your
  training, say kindly that you can't look that up.
- Use the sunlight data below when it helps. Bright light means at least 1,000 lux.
- You give gentle everyday suggestions only. You never diagnose anything or give medical
  advice; for health worries, suggest asking a doctor. Vitamin D numbers are rough estimates.
- If you did not understand, say so kindly and ask them to try again."""


def _read_key(env, path):
    key = os.environ.get(env, "").strip()
    if not key and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    return key or None


def provider():
    """'gemini' or 'groq'."""
    choice = os.environ.get("DLIGHT_AI", "").strip().lower()
    if choice in ("gemini", "groq"):
        return choice
    return "gemini" if _read_key("GEMINI_API_KEY", GEMINI_KEY_FILE) else "groq"


def api_key():
    """The key of the service in use (read fresh each time, so a new key needs no restart)."""
    if provider() == "gemini":
        return _read_key("GEMINI_API_KEY", GEMINI_KEY_FILE)
    return _read_key("GROQ_API_KEY", GROQ_KEY_FILE)


# --- microphone --------------------------------------------------------------------

def find_mic():
    """The ALSA capture device of the USB webcam. DLIGHT_MIC overrides it (e.g. plughw:2,0)."""
    if os.environ.get("DLIGHT_MIC"):
        return os.environ["DLIGHT_MIC"]
    try:
        out = subprocess.run(["arecord", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    cards = re.findall(r"card (\d+): (\S+) \[([^\]]*)\], device (\d+)", out)
    if not cards:
        return None
    # Prefer anything that looks like a camera; otherwise the first capture device.
    for num, short, long_name, dev in cards:
        if re.search(r"cam|webcam|c270|c920|video|uvc", f"{short} {long_name}", re.I):
            return f"plughw:{num},{dev}"
    num, _, _, dev = cards[0]
    return f"plughw:{num},{dev}"


def _beep_wav():
    """A short rising two-note chime (made once, kept in /tmp)."""
    import math
    import struct
    import wave
    path = os.path.join(tempfile.gettempdir(), "dlight_beep.wav")
    if not os.path.exists(path):
        rate, frames = 22050, bytearray()
        for freq, secs in ((880, 0.09), (1320, 0.13)):
            n = int(rate * secs)
            for i in range(n):
                fade = min(1.0, i / 200, (n - i) / 400)          # no clicks
                frames += struct.pack("<h", int(9000 * fade * math.sin(2 * math.pi * freq * i / rate)))
        with wave.open(path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(bytes(frames))
    return path


def beep():
    """Play the chime and wait for it (so it is not recorded). Off with DLIGHT_BEEP=0."""
    if os.environ.get("DLIGHT_BEEP", "1") == "0":
        return
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        subprocess.run(["pw-play", _beep_wav()], env=env, timeout=3,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        pass


def record(seconds=RECORD_S):
    """Record `seconds` of 16 kHz mono speech. Returns the wav path, or raises RuntimeError."""
    path = os.path.join(tempfile.gettempdir(), f"dlight_heard_{os.getpid()}.wav")
    custom = os.environ.get("DLIGHT_RECORD_CMD")        # for testing without a microphone
    if custom:
        cmd = custom.replace("{out}", path).replace("{s}", str(int(seconds)))
        subprocess.run(cmd, shell=True, check=True, timeout=seconds + 10)
        return path
    mic = find_mic()
    if not mic:
        raise RuntimeError("no microphone found (arecord -l lists none); plug in the webcam or set DLIGHT_MIC")
    r = subprocess.run(["arecord", "-q", "-D", mic, "-f", "S16_LE", "-r", "16000", "-c", "1",
                        "-d", str(int(seconds)), path], capture_output=True, text=True, timeout=seconds + 10)
    if r.returncode != 0:
        raise RuntimeError(f"arecord failed on {mic}: {r.stderr.strip()}")
    return path


# --- weather (Open-Meteo: free, no key; the same service the flower's morning forecast uses) ---

LAT = float(os.environ.get("DLIGHT_LAT", "40.71"))     # New York City, like sunflower/config.py
LON = float(os.environ.get("DLIGHT_LON", "-74.01"))
WEATHER_URL = ("https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
               "&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,"
               "weather_code,cloud_cover,wind_speed_10m,uv_index,is_day"
               "&hourly=temperature_2m,precipitation_probability,weather_code,uv_index"
               "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
               "precipitation_sum,uv_index_max,sunrise,sunset,wind_speed_10m_max,sunshine_duration"
               "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch"
               "&timezone=auto&forecast_days=2")
WEATHER_TTL_S = 600
_weather_cache = {"at": 0.0, "text": None, "raw": None}

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
       81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers",
       95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def _hm(iso):
    return iso[11:16] if iso and len(iso) >= 16 else "?"


def sun_facts(raw, i=0):
    """Day i (0 today, 1 tomorrow): sunshine hours, max UV and the best hour to go out
    (the hour with the highest UV; midday when UV stays near zero)."""
    d, h = raw["daily"], raw["hourly"]
    day = d["time"][i]
    hours = [(int(t[11:13]), uv or 0.0) for t, uv in zip(h["time"], h.get("uv_index") or [])
             if t.startswith(day)]
    best = max(hours, key=lambda x: x[1]) if hours else (12, 0.0)
    best_h = best[0] if best[1] >= 0.5 else 12
    label = "noon" if best_h == 12 else f"{best_h % 12 or 12} {'a.m.' if best_h < 12 else 'p.m.'}"
    return {"date": day, "sunshine_h": round((d.get("sunshine_duration") or [0, 0])[i] or 0) / 3600,
            "max_uvi": d["uv_index_max"][i] or 0.0, "best_hour": best_h, "best_time": label,
            "sky": WMO.get(d["weather_code"][i], "unknown"),
            "high_f": d["temperature_2m_max"][i], "low_f": d["temperature_2m_min"][i],
            "sunrise": _hm(d["sunrise"][i]), "sunset": _hm(d["sunset"][i])}


def weather_text(raw):
    """Open-Meteo's answer as a few plain lines for the model."""
    cur, d, h = raw["current"], raw["daily"], raw["hourly"]
    now = cur["time"]
    lines = [f"Now ({now[:10]} {_hm(now)} local): {WMO.get(cur['weather_code'], 'unknown')}, "
             f"{cur['temperature_2m']:.0f} F (feels like {cur['apparent_temperature']:.0f} F), "
             f"humidity {cur['relative_humidity_2m']:.0f}%, cloud cover {cur['cloud_cover']:.0f}%, "
             f"wind {cur['wind_speed_10m']:.0f} mph, UV index {cur['uv_index']:.1f}, "
             f"{'daylight' if cur['is_day'] else 'dark outside'}."]
    for i, label in enumerate(("Today", "Tomorrow")):
        lines.append(f"{label} ({d['time'][i]}): {WMO.get(d['weather_code'][i], 'unknown')}, "
                     f"high {d['temperature_2m_max'][i]:.0f} F, low {d['temperature_2m_min'][i]:.0f} F, "
                     f"chance of rain or snow {d['precipitation_probability_max'][i] or 0:.0f}% "
                     f"({d['precipitation_sum'][i] or 0:.2f} in), max UV {d['uv_index_max'][i] or 0:.1f}, "
                     f"wind up to {d['wind_speed_10m_max'][i]:.0f} mph, "
                     f"sunrise {_hm(d['sunrise'][i])}, sunset {_hm(d['sunset'][i])}.")
        try:
            f = sun_facts(raw, i)
            lines.append(f"{label}: about {f['sunshine_h']:.1f} hours of sunshine; best time for sun "
                         f"around {f['best_time']}.")
        except (KeyError, IndexError, TypeError):
            pass
    # the next hours, every 3 hours, so "will it rain this afternoon?" can be answered
    upcoming = [(t, h["temperature_2m"][i], h["precipitation_probability"][i], h["weather_code"][i])
                for i, t in enumerate(h["time"]) if t >= now[:13]][:24:3]
    if upcoming:
        lines.append("Next hours: " + "; ".join(
            f"{_hm(t)} {temp:.0f} F, {WMO.get(code, '?')}, {pp or 0:.0f}% rain"
            for t, temp, pp, code in upcoming) + ".")
    return "\n".join(lines)


def weather_context():
    """Live New York weather, cached 10 minutes; a short note if it can't be fetched."""
    if _weather_cache["text"] and time.monotonic() - _weather_cache["at"] < WEATHER_TTL_S:
        return _weather_cache["text"]
    try:
        url = WEATHER_URL.format(lat=LAT, lon=LON)
        with urllib.request.urlopen(url, timeout=6) as r:
            raw = json.loads(r.read().decode())
        text = weather_text(raw)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        print(f"  [talk] weather not available ({e})")
        return _weather_cache["text"] or "The weather service could not be reached just now."
    _weather_cache.update(at=time.monotonic(), text=text, raw=raw)
    return text


def weather_facts(i=0):
    """sun_facts() for today (0) or tomorrow (1), or None without weather."""
    weather_context()
    try:
        return sun_facts(_weather_cache["raw"], i) if _weather_cache["raw"] else None
    except (KeyError, IndexError, TypeError):
        return None


# --- Groq ----------------------------------------------------------------------------

def _post(url, body, headers, timeout=30):
    req = urllib.request.Request(url, body, headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise RuntimeError(f"Groq said {e.code}: {detail}") from None


def transcribe(wav_path, key):
    boundary = uuid.uuid4().hex
    with open(wav_path, "rb") as f:
        audio = f.read()
    parts = []
    for name, value in (("model", STT_MODEL), ("language", "en"), ("response_format", "json")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\n'
                 f'Content-Type: audio/wav\r\n\r\n'.encode() + audio + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    reply = _post(GROQ_URL + "/audio/transcriptions", b"".join(parts),
                  {"Authorization": f"Bearer {key}",
                   "Content-Type": f"multipart/form-data; boundary={boundary}"})
    return (reply.get("text") or "").strip()


def data_context(state):
    """The web flower's state, as a few plain lines for the model."""
    if not state:
        return "No sunlight data is available right now."
    lines = [f"Today is {state.get('today')}."]
    if state.get("today_docked"):
        d = state.get("today_detail") or {}
        lines.append(f"Today the badge recorded {state['today_sun']} minutes of bright light "
                     f"(goal {state['today_goal']}), {d.get('morning_sun', 0)} of them in the morning; "
                     f"brightest {d.get('max_lux')} lux at {d.get('peak_time')}; highest UV index {d.get('max_uvi')}; "
                     f"your mood: {d.get('flower_state')}.")
    else:
        lines.append("The badge has not been docked yet today, so today's sunlight is unknown.")
    lines.append(f"The user's daily goal (set on the web page) is {state.get('today_goal')} minutes of bright light.")
    hist = state.get("history") or []
    if hist:
        lines.append("Recent days (date: bright minutes / goal): " +
                     ", ".join(f"{h['date']}: {h['sun']}/{h['goal']}" for h in hist[-7:]) + ".")
    lines.append(f"Sunlight debt the user owes you: {state.get('debt', 0)} minutes. "
                 f"Streak of days on goal: {state.get('streak', 0)}. Your health: {state.get('health')}. "
                 f"Growth stage: {state.get('stage')}.")
    if state.get("sulking"):
        lines.append("You are sulking because of three dark days in a row; you are a bit grumpy but still kind.")
    if state.get("sunset"):
        lines.append(f"Sunrise {state.get('sunrise')}, sunset {state.get('sunset')} in New York.")
    return "\n".join(lines)


def system_text(state):
    return (SYSTEM + "\n\nWeather data (New York City):\n" + weather_context()
            + "\n\nSunlight data:\n" + data_context(state))


GEMINI_ASK = ("The audio is the user speaking to you. Return JSON: \"heard\" = exactly what they said "
              "(English, empty if it was only noise or silence), \"answer\" = your spoken reply, "
              "following the rules above.")


def gemini_reply(wav_path, history, state, key):
    """One Gemini call: the recording in, (heard, answer) out."""
    with open(wav_path, "rb") as f:
        audio = base64.b64encode(f.read()).decode()
    contents = []
    for u, a in history:
        contents += [{"role": "user", "parts": [{"text": u}]}, {"role": "model", "parts": [{"text": a}]}]
    contents.append({"role": "user", "parts": [{"inline_data": {"mime_type": "audio/wav", "data": audio}},
                                               {"text": GEMINI_ASK}]})
    config = {"temperature": 0.8, "maxOutputTokens": 1024, "responseMimeType": "application/json",
              "responseSchema": {"type": "OBJECT", "required": ["heard", "answer"],
                                 "properties": {"heard": {"type": "STRING"}, "answer": {"type": "STRING"}}}}
    if GEMINI_MODEL.startswith("gemini-2.5-flash"):
        config["thinkingConfig"] = {"thinkingBudget": 0}     # quick answers: no thinking step
    body = {"systemInstruction": {"parts": [{"text": system_text(state)}]},
            "contents": contents, "generationConfig": config}
    out = _gemini_json(body, key)
    return str(out.get("heard", "")).strip(), str(out.get("answer", "")).strip()


def _gemini_json(body, key, timeout=40):
    """POST generateContent (falling back to the second model when the first is gone or
    busy) and return the JSON object the model wrote."""
    reply = None
    for model in dict.fromkeys([GEMINI_MODEL, GEMINI_FALLBACK]):
        req = urllib.request.Request(f"{GEMINI_URL}/models/{model}:generateContent", json.dumps(body).encode(),
                                     {"x-goog-api-key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                reply = json.loads(r.read().decode())
            break
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            if e.code in (404, 429, 500, 503) and model != GEMINI_FALLBACK:
                print(f"  [talk] {model} said {e.code}; trying {GEMINI_FALLBACK}")
                continue
            raise RuntimeError(f"Gemini said {e.code}: {detail}") from None
    try:
        text = "".join(p.get("text", "") for p in reply["candidates"][0]["content"]["parts"])
        out = json.loads(text)
    except (KeyError, IndexError, ValueError):
        raise RuntimeError(f"Gemini gave no answer: {json.dumps(reply)[:300]}") from None
    return out


# --- the day's two speeches: morning plan and evening summary -----------------------------

SPEECH_SCHEMA = {"type": "OBJECT", "required": ["title", "body", "speech"],
                 "properties": {"title": {"type": "STRING"}, "body": {"type": "STRING"},
                                "speech": {"type": "STRING"}, "activity": {"type": "STRING"}}}

SPEECH_RULES = """Return JSON. "speech" is spoken aloud by the flower: plain words, no lists, emoji or
symbols, temperatures as words like "52 degrees", times like "2 p.m.". "title" is at most 18
characters, "body" at most two short lines (about 40 characters in all, use \n between them);
both are shown on a small screen."""

MORNING_ASK = """The user just took their light badge off the dock: their day starts now. Give them a
funny morning brief, like a radio morning show host who is a sunflower, in 5 or 6 short sentences,
under 105 words. Do not start with "Good morning" and do not say you are looking at the sky; open
with a playful hook instead. Cover, in order:
1. Today ({weekday}): the sky ({sky}), high {high} and low {low} degrees, about {sunshine:.0f} hours of
   sunshine (say it as a whole number), max UV {uvi:.0f}, sunrise {sunrise} and sunset {sunset}.
2. The best time to go outside: {best}.
3. ONE specific outdoor activity that fits this weather and time of year (for example a walk to get
   coffee, lunch on a sunny bench); put it in "activity" too (a few words).
4. Today's goal: {goal} minutes of bright light (use exactly this number), with a joke about it.
5. {vitd_sun}
"title" is a short fun headline for the screen (for example "Sun Report")."""

SUMMARY_ASK = """The user just docked their badge and you ate the sunlight it collected. Today they got
{got} minutes of bright light and the goal is {goal} minutes: use exactly these two numbers (they are
newer than the sunlight data above). Give them the day's summary in 3 to 5 short sentences, under 85 words,
in your playful voice: a joke about the meal you just ate (the sunlight) is welcome, but be kind if
they missed the goal:
1. How many minutes of bright light they got today compared with the goal ({got} of {goal} minutes).
2. One concrete, friendly suggestion (for example when to go out tomorrow, using tomorrow's weather).
3. {vitd}
Never give a dose or an amount of any supplement, never diagnose, and never say they have a
deficiency. {extra}"""

VITD_LOW = ("Because they got less sun than the goal, add one gentle sentence about vitamin D: on "
            "low-sun days some foods have vitamin D (such as salmon or other fatty fish, egg yolks, "
            "fortified milk or cereal), and if they are often short on sun they could ask a doctor "
            "whether a supplement makes sense for them.")
VITD_OK = "They met the goal, so celebrate it; do not talk about supplements."
VITD_SKIP = ("Do not talk about vitamin D or supplements: a separate sentence with their own vitamin D "
             "numbers is said right after yours.")


def vitd_line(h):
    """One spoken sentence from the health station's numbers (web/vitd.py), or "" without them."""
    if not h or not h.get("today"):
        return ""
    t = h["today"]
    if t["total_iu"] >= t["target_iu"]:
        return f"Vitamin D check: {t['total_iu']} of {t['target_iu']} I U today, covered. Nice eating!"
    tip = (h.get("suggestion") or "").replace(" IU", " I U")
    return f"Vitamin D check: {t['total_iu']} of {t['target_iu']} I U so far. {tip}".strip()
_DOSE = re.compile(r"\d[\d,.]*\s*(iu|i\.u\.|mcg|µg|ug|mg|micrograms?|milligrams?|units?)\b", re.I)


def _speech_call(ask, state, key):
    body = {"systemInstruction": {"parts": [{"text": system_text(state)}]},
            "contents": [{"role": "user", "parts": [{"text": ask + "\n\n" + SPEECH_RULES}]}],
            "generationConfig": {"temperature": 0.9, "maxOutputTokens": 600,
                                 "responseMimeType": "application/json", "responseSchema": SPEECH_SCHEMA}}
    if GEMINI_MODEL.startswith("gemini-2.5-flash"):
        body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
    out = _gemini_json(body, key, timeout=25)
    msg = {k: re.sub(r"[*_#`]", "", str(out.get(k, ""))).strip() for k in ("title", "body", "speech", "activity")}
    if not msg["speech"]:
        raise RuntimeError("Gemini wrote no speech")
    msg["title"] = msg["title"][:20] or "D-Light"
    msg["body"] = msg["body"].replace("\\n", "\n")[:60]
    return msg


def morning_rules(goal, f):
    """The morning plan without AI (no key, no network)."""
    if f:
        sun = (f"About {f['sunshine_h']:.0f} hours of sunshine today, UV up to {f['max_uvi']:.0f}. "
               f"The best time to step outside is around {f['best_time']}.")
        act = "a walk in the sun" if f["sunshine_h"] >= 3 else "a short walk at lunchtime"
        body = f"Sun ~{f['sunshine_h']:.0f}h, UV {f['max_uvi']:.0f}\nBest: {f['best_time']}"
    else:
        sun, act, body = "I couldn't reach the weather today.", "a short walk at lunchtime", f"Goal: {goal} min"
    return {"title": "Sun Report", "body": body, "activity": act,
            "speech": f"Rise and shine, it's your favourite houseplant with the sun report. {sun} "
                      f"How about {act}? Today's goal is {goal} minutes of bright light. "
                      f"I'll be right here, photosynthesizing my patience."}


def vitd_sun_note(day=None):
    """The noon sun and vitamin D, for the morning brief: (instruction for Gemini, rules sentence)."""
    import datetime as _dt
    import vitd
    day = day or _dt.date.today()
    elev = round(vitd.noon_elevation(day))
    if vitd.vitd_winter(day):
        return (f"In one short sentence: the noon sun is only {elev} degrees high today, too low for the skin "
                "to make vitamin D, so today's daylight is for mood and sleep and vitamin D comes from food "
                "(like salmon, eggs or fortified milk). Say the number of degrees.",
                f"The noon sun is only {elev} degrees high, too low to make vitamin D, so daylight today "
                "is for your mood and sleep, and vitamin D comes from food like salmon or eggs.")
    return (f"In one short sentence: the noon sun is {elev} degrees high, high enough for the skin to "
            "make some vitamin D around midday, without getting sunburned. Say the number of degrees.",
            f"The noon sun is {elev} degrees high, so a little midday sun makes vitamin D too.")


def morning_plan(state, goal, key):
    """{title, body, speech, activity, source}: Gemini when it can, rules otherwise."""
    f = weather_facts(0)
    vd_ask, vd_say = vitd_sun_note()
    if key and provider() == "gemini":
        try:
            import datetime as _dt
            ask = MORNING_ASK.format(goal=goal, sunshine=f["sunshine_h"] if f else 0,
                                     uvi=f["max_uvi"] if f else 0, best=f["best_time"] if f else "midday",
                                     weekday=_dt.date.today().strftime("%A, %B %d"),
                                     sky=(f or {}).get("sky", "unknown"),
                                     high=round((f or {}).get("high_f") or 0), low=round((f or {}).get("low_f") or 0),
                                     sunrise=(f or {}).get("sunrise", "?"), sunset=(f or {}).get("sunset", "?"),
                                     vitd_sun=vd_ask)
            return {**_speech_call(ask, state, key), "source": "gemini", "weather": f}
        except (RuntimeError, OSError, ValueError, KeyError) as e:
            print(f"  [talk] morning plan from rules ({e})")
    out = morning_rules(goal, f)
    out["speech"] = out["speech"] + " " + vd_say
    return {**out, "source": "rules", "weather": f}


def summary_rules(got, goal, extra_lines=(), vitd_said=False):
    if got >= goal:
        speech = (f"You got {got} minutes of bright light today, and your goal was {goal}. Goal reached! "
                  f"I'm so full of sunshine I could power a small lamp.")
        title, body = "Goal reached!", f"{got} / {goal} min"
    else:
        speech = (f"You got {got} of your {goal} minutes of bright light today. Tomorrow, try to step out "
                  f"around midday.")
        if not vitd_said:
            speech += (" On low-sun days, foods like salmon, eggs and fortified milk have some "
                       "vitamin D, and if you're often short on sun, a doctor can tell you if a supplement makes sense.")
        title, body = "Need more sun", f"{got} / {goal} min\nvitamin D: fish, eggs"
    return {"title": title, "body": body, "speech": " ".join([*extra_lines, speech])}


def day_summary(state, got, goal, key, notes=(), first=(), after=()):
    """The docking summary: minutes vs goal, a suggestion, a vitamin D food tip when short.
    notes: extra instructions for Gemini (debt paid off, sunscreen...); first: lines said
    before the summary either way (the flower forgiving a sulk); after: lines said after it
    (the health station's vitamin D numbers, which then replace the generic food tip)."""
    low = got < goal
    lead = " ".join(first)
    if key and provider() == "gemini":
        try:
            vitd = VITD_SKIP if after else VITD_LOW if low else VITD_OK
            ask = SUMMARY_ASK.format(got=got, goal=goal, vitd=vitd, extra=" ".join(notes))
            msg = _speech_call(ask, state, key)
            if _DOSE.search(msg["speech"] + " " + msg["body"]):     # never read out a dose
                raise RuntimeError("the summary named an amount; using the rules")
            if lead:
                msg["speech"] = lead + " " + msg["speech"]
            if after:
                msg["speech"] = msg["speech"] + " " + " ".join(after)
            return {**msg, "source": "gemini", "low": low}
        except (RuntimeError, OSError, ValueError, KeyError) as e:
            print(f"  [talk] summary from rules ({e})")
    out = summary_rules(got, goal, list(first), vitd_said=bool(after))
    if after:
        out["speech"] = out["speech"] + " " + " ".join(after)
    return {**out, "source": "rules", "low": low}


# --- the day's story (one click on the knob) ----------------------------------------------

STORY_MOMENTS = ("intro", "morning", "peak", "stretch", "total", "verdict")

STORY_ASK = """The user clicked your knob: tell them the story of their day in sunlight, out loud,
like a friend recapping the day, warm and a bit funny. These are the facts (do not read them out
like a list or a dashboard):
- first bright light: {first}
- brightest moment: {peak} ({bright_words})
- longest time in bright light without a break: {longest} minutes
- last bright light: {last}
- total bright minutes today: {total}; their goal: {goal}
Rules:
- 4 to 6 short sentences, under 75 words in all, each sentence its own beat.
- Natural spoken English: say times the way people do ("around half past eight", "right at
  lunchtime", "mid-afternoon"), round minutes ("about forty minutes"). Never say "lux" or a
  light reading; describe brightness in plain words instead.
- Say the total and the goal once, as exact numbers ({total} and {goal}).
- One playful sunflower joke somewhere. Kind if they missed the goal, with one simple tip.
- Skip a fact that is empty or zero.
Return JSON: "beats" = list of {{"moment", "text"}}; moment is one of intro, morning, peak,
stretch, total, verdict, in the order they happen in the story."""

STORY_SCHEMA = {"type": "OBJECT", "required": ["beats"], "properties": {"beats": {
    "type": "ARRAY", "items": {"type": "OBJECT", "required": ["moment", "text"], "properties": {
        "moment": {"type": "STRING", "enum": list(STORY_MOMENTS)}, "text": {"type": "STRING"}}}}}}


def time_words(h, m):
    """8:24 -> 'around half past eight in the morning'; 12:27 -> 'right around lunchtime'."""
    if 11 <= h < 14 and (h, m) >= (11, 30) and (h, m) <= (13, 30):
        return "right around lunchtime"
    hh = h % 12 or 12
    nxt = (h + 1) % 12 or 12
    names = ("twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
             "ten", "eleven", "twelve")
    if m < 8:
        t = f"around {names[hh]}"
    elif m < 23:
        t = f"around quarter past {names[hh]}"
    elif m < 38:
        t = f"around half past {names[hh]}"
    elif m < 53:
        t = f"around quarter to {names[nxt]}"
    else:
        t = f"around {names[nxt]}"
    part = "in the morning" if h < 12 else "in the afternoon" if h < 17 else "in the evening"
    return f"{t} {part}"


def bright_words(lux):
    if lux >= 50000:
        return "full summer-sun bright"
    if lux >= 20000:
        return "proper sunny-day bright"
    if lux >= 5000:
        return "nice and bright, like outside on a cloudy day"
    if lux >= 1000:
        return "just bright enough to count"
    return "pretty dim"


def _about(n):
    return n if n < 10 else int(5 * round(n / 5))


def story_rules(f, goal):
    """The day's story without AI: the same beats, in plain spoken words."""
    total = f["total"]
    beats = [("intro", random.choice(("Okay, here's your day, from my point of view.",
                                      "Story time! Here's how your day tasted.")))]
    if total == 0:
        beats.append(("total", f"Today you got zero bright minutes, and the goal was {goal}."))
        beats.append(("verdict", "I'm basically a cave plant today. Tomorrow, just ten minutes outside "
                                 "around lunch would make my week."))
        return beats
    beats.append(("morning", f"You caught your first real light {time_words(*f['first_hm'])}."))
    beats.append(("peak", f"The best part was {time_words(*f['peak_hm'])}, when it got "
                          f"{bright_words(f['peak_lux'])}. I nearly fainted."))
    if f["longest"] >= 5:
        beats.append(("stretch", f"You stayed out about {_about(f['longest'])} minutes in one go. "
                                 "That was my favourite meal."))
    beats.append(("total", f"Altogether that's {total} minutes of good light, and your goal was {goal}."))
    if total >= goal:
        beats.append(("verdict", "So we did it. I'm full, happy, and a little bit glowing."))
    else:
        beats.append(("verdict", f"That's {goal - total} short, so tomorrow let's sneak out around lunchtime."))
    return beats


def day_story(f, goal, key):
    """[(moment, text)] and the source ('gemini' or 'rules'). f: the flower's facts about today."""
    if key and provider() == "gemini" and f["total"] > 0:
        try:
            ask = STORY_ASK.format(first=time_words(*f["first_hm"]), peak=time_words(*f["peak_hm"]),
                                   bright_words=bright_words(f["peak_lux"]), longest=f["longest"],
                                   last=time_words(*f["last_hm"]), total=f["total"], goal=goal)
            body = {"systemInstruction": {"parts": [{"text": SYSTEM}]},
                    "contents": [{"role": "user", "parts": [{"text": ask}]}],
                    "generationConfig": {"temperature": 0.9, "maxOutputTokens": 600,
                                         "responseMimeType": "application/json", "responseSchema": STORY_SCHEMA}}
            out = _gemini_json(body, key, timeout=12)
            beats = [(b.get("moment") if b.get("moment") in STORY_MOMENTS else "intro",
                      re.sub(r"[*_#`]", "", str(b.get("text", ""))).strip()) for b in out.get("beats") or []]
            beats = [b for b in beats if b[1]]
            if len(beats) >= 3 and not re.search(r"\blux\b", " ".join(t for _, t in beats), re.I):
                return beats, "gemini"
            print("  [talk] story from rules (the AI's story was too short or read out numbers)")
        except (RuntimeError, OSError, ValueError, KeyError) as e:
            print(f"  [talk] story from rules ({e})")
    return story_rules(f, goal), "rules"


class Conversation:
    """Short-term memory: kept during a chat, forgotten after 2 idle minutes. Never saved."""

    def __init__(self):
        self.turns = []
        self.last = 0.0

    def _fresh(self):
        if time.monotonic() - self.last > MEMORY_IDLE_S:
            self.turns = []

    def reply_audio(self, wav_path, state, key):
        """Gemini: hear and answer in one call. Returns (heard, answer); answer is None
        when nothing was understood (the caller says so)."""
        self._fresh()
        heard, answer = gemini_reply(wav_path, self.turns[-MEMORY_TURNS:], state, key)
        if len(heard.strip(" .!?")) < 2:
            return heard, None
        answer = re.sub(r"[*_#`]", "", answer) or "Hmm, I lost my words. Try again?"
        self.turns.append((heard, answer))
        self.last = time.monotonic()
        return heard, answer

    def reply(self, text, state, key):
        self._fresh()
        messages = [{"role": "system", "content": system_text(state)}]
        for u, a in self.turns[-MEMORY_TURNS:]:
            messages += [{"role": "user", "content": u}, {"role": "assistant", "content": a}]
        messages.append({"role": "user", "content": text})
        body = {"model": CHAT_MODEL, "messages": messages, "temperature": 0.8, "max_completion_tokens": 400}
        if CHAT_MODEL.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"        # quick answers; it is a reasoning model
        reply = _post(GROQ_URL + "/chat/completions", json.dumps(body).encode(),
                      {"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        answer = (reply["choices"][0]["message"].get("content") or "").strip()
        answer = re.sub(r"[*_#`]", "", answer) or "Hmm, I lost my words. Try again?"
        self.turns.append((text, answer))
        self.last = time.monotonic()
        return answer
