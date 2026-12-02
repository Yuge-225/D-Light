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
sunlight the user collects with a light badge they wear during the day. You are cheerful,
warm and a little dramatic, like a pet plant. Rules:
- Answer whatever the user asks: the weather, their sunlight, everyday questions, general
  knowledge, a joke, small talk. Actually answer the question first; you may add one short
  sunflower-flavoured remark after.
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
               "precipitation_sum,uv_index_max,sunrise,sunset,wind_speed_10m_max"
               "&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch"
               "&timezone=auto&forecast_days=2")
WEATHER_TTL_S = 600
_weather_cache = {"at": 0.0, "text": None}

WMO = {0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "freezing fog",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
       61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers",
       81: "showers", 82: "violent showers", 85: "snow showers", 86: "heavy snow showers",
       95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail"}


def _hm(iso):
    return iso[11:16] if iso and len(iso) >= 16 else "?"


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
            text = weather_text(json.loads(r.read().decode()))
    except (OSError, ValueError, KeyError, TypeError, IndexError) as e:
        print(f"  [talk] weather not available ({e})")
        return _weather_cache["text"] or "The weather service could not be reached just now."
    _weather_cache.update(at=time.monotonic(), text=text)
    return text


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
    if state.get("today_promised"):
        lines.append(f"This morning the user promised {state['today_goal']} minutes of bright light.")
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
    reply = None
    for model in dict.fromkeys([GEMINI_MODEL, GEMINI_FALLBACK]):
        req = urllib.request.Request(f"{GEMINI_URL}/models/{model}:generateContent", json.dumps(body).encode(),
                                     {"x-goog-api-key": key, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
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
    return str(out.get("heard", "")).strip(), str(out.get("answer", "")).strip()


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
