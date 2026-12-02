# D-Light web flower

A tamagotchi-style sunflower in the browser, fed by the sunlight the badge collects. The **physical flower** does the real-time reactions. The **web flower** shows the long view: growth stage, today against the goal, the promise, sunlight debt, streak, the last 14 days, achievements and an hour-by-hour replay of the day.

It changes nothing in the badge, the bridge or the sunflower program. It only **reads** the sunflower's data folder.

## How the data moves

```
badge (1 record/min, ESP32)
   │  docked on the magnetic USB-C cable
   ▼
badge_dock.py --loop [--demo]                    badge/dock/
   │  POST :8765/api/sync  {"samples":[{"t","lux","uvi"}]}
   ▼
sunflower program (Yuge-225/D-Light), or flower_demo.py around it
   │  stores <data>/samples/YYYY-MM-DD.jsonl, reacts on the real flower
   ▼
web/app.py reads those files (every 1.5 s)  ──►  GET /api/state  ──►  browser (every 3 s)
```

- **The same numbers as the flower.** With `SUNFLOWER_REPO` set, the web imports the sunflower's own `config.py` and `summarize()`: bright light ≥ 1,000 lux, "enough" = 30 minutes, morning before 12:00, the same gap rule. Without it, copies of those numbers are used (in `sunflower_data.py`).
- **Feeding animation.** When a day file changes, from a real dock or a demo day, the page plays the feeding animation.
- **Demo days work too.** `flower_demo.py` replaces today's samples for `demo sunny` / `demo dark`; the web sees the new file and follows.

## Four displays, one flower

| State | 1. Physical flower | 2. Web flower | 3. Voice | 4. OLED face |
| --- | --- | --- | --- | --- |
| New day of data | pecks, 1 bite per 15 bright min* | sunlight-particle animation | the day's reaction | `eat_open` / `eat_shut`* |
| happy / okay / droopy / too much | the teammates' gestures | colour, droop, face | "Yum, sunshine!" / "So hungry..." | happy / neutral / sad / worried |
| Promise | | set it on the page | "Promise kept!" or "I'm a little disappointed."* | |
| Debt | | the debt card | "You still owe me N minutes."* | |
| Sulking (3 dark days) | turns **away** from whoever comes near, head low* | turns its back | "Hmph. Three dark days in a row..."* | `sulky`* |
| Sulking ends | | | "Okay... I forgive you."* | |
| Joy | Jason's jubilant routine | happy bounce | "SUNSHINE!!" | surprised, happy |
| Talking* | perks up to listen, nods when it answers | the conversation card | answers aloud from the sunlight data | surprised → neutral → happy |
| Night (20:00) | sleep | dark screen, eyes closed | "Good night" | sleepy |

\* added by `flower_plus.py`. Everything else was already in the sunflower program or Jason's wrapper.

`flower_plus.py` starts the sunflower the same way as Jason's `flower_demo.py`, with all of its demo commands, and adds the starred rows. It reads promises, debt and sulking from the web flower every 5 s. If the web flower is not running, the physical flower behaves exactly like `flower_demo.py`. No file of the teammates' and no line of `flower_demo.py` is changed.

## Talking to the flower

**Double-click the knob** (one click keeps its old job), press **🎤 Talk** on the web page, or type `talk`. The flower perks up and listens for 5 seconds through the webcam's microphone, then answers aloud in one or two sentences, using today's and the past week's sunlight, the promise, the debt and its mood. The page shows what it heard and what it said.

It uses **Groq** for both steps: Whisper (`whisper-large-v3-turbo`) turns speech into text, and `openai/gpt-oss-20b` writes the answer. Groq's free plan needs no credit card, and one key covers both. As of December 2026 the free limits are 20 transcriptions a minute and 2,000 a day, and 30 answers a minute and 1,000 a day.

**Set up once:**

1. Sign up at https://console.groq.com, then open **API Keys** and create a key.
2. Put it on the Pi:
   ```bash
   echo 'gsk_...your key...' > ~/dlight_badge/groq_key.txt && chmod 600 ~/dlight_badge/groq_key.txt
   ```
   Or set `GROQ_API_KEY`. Never commit the key to GitHub.
3. Plug the webcam into the Pi and check that it shows up: `arecord -l`. The flower picks the capture device whose name looks like a camera. To force one, set `DLIGHT_MIC=plughw:3,0`, using the card and device numbers from `arecord -l`.
4. Test the microphone alone: `arecord -D plughw:3,0 -f S16_LE -r 16000 -c 1 -d 3 /tmp/t.wav && pw-play /tmp/t.wav`

**Memory and privacy:** the conversation is remembered for follow-up questions until 2 minutes of silence, then forgotten. It is never written to disk by the flower. The web page keeps the last few exchanges in `data/web_state.json`, and the recording is sent to Groq.

| Variable | Default | Meaning |
| --- | --- | --- |
| `GROQ_API_KEY` | `~/dlight_badge/groq_key.txt` | The key |
| `DLIGHT_MIC` | auto | ALSA capture device |
| `DLIGHT_RECORD_S` | `5` | Seconds to listen |
| `DLIGHT_CHAT_MODEL` | `openai/gpt-oss-20b` | Any Groq chat model |

## Run on the Pi

```bash
pip install flask        # in the sunflower's .venv, or add --break-system-packages
cd ~/dlight_web          # this folder
SUNFLOWER_REPO=~/IDD_Final_Project python3 app.py
```

Open `http://<pi-address>:8000` on a phone or laptop on the same network. `hostname -I` prints the address. Use a phone hotspot if campus Wi-Fi keeps devices apart.

**All three at once** (web flower, physical flower through `flower_plus.py`, dock bridge):

```bash
~/dlight_web/start_all.sh                 # data: ~/dlight_badge/demo_data; logs: ~/dlight_badge/logs/
```

It expects the sunflower repository at `/home/pi/IDD_Final_Project` (set `SUNFLOWER_REPO` to change it) and Jason's files in `~/dlight_badge/`, as in his DEMO.md. Stop everything with `~/dlight_badge/stop_flower.sh; pkill -f dlight_web/app.py; pkill -f badge_dock.py`.

**Or one by one**, in any order:

```bash
cd ~/IDD_Final_Project && .venv/bin/python ~/dlight_web/flower_plus.py --no-tft --data ~/dlight_badge/demo_data
python3 ~/dlight_badge/badge_dock.py --loop --demo
SUNFLOWER_REPO=~/IDD_Final_Project python3 ~/dlight_web/app.py
```

`flower_plus.py` takes every option of `flower_demo.py`, plus `--web URL` (default `http://127.0.0.1:8000`). Extra keyboard commands: `sulk` acts sulking out once, `web` prints what the web flower says.

### Which data folder it reads

By default the first of these that exists: `~/dlight_badge/demo_data` (the demo wrapper's folder), then `$SUNFLOWER_REPO/data`. Set `DLIGHT_SUNFLOWER_DATA=/path/to/data` to choose. It prints the folder at start-up, and the page's `/api/state` shows it as `data_folder`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SUNFLOWER_REPO` | (none) | The sunflower repository, to use its own rules |
| `DLIGHT_SUNFLOWER_DATA` | see above | The sunflower's data folder |
| `DLIGHT_DEMO_URL` | `http://127.0.0.1:8766` | `flower_demo.py`'s endpoint |
| `DLIGHT_FAKE_GENERATOR` | `../badge/tools/fake_badge_data.py` | For "Fill last week" |
| `DLIGHT_ALLOW_FAKE` | off | Set to `1` to allow "Fill last week" in a folder whose path has no "demo" in it |
| `PORT` | `8000` | Web port |

## Demo controls (bottom of the page)

| Button | What happens |
| --- | --- |
| ☀ Sunny day / ☁ Dark day | Same as a long press on D1 / D2 followed by a dock: asks `flower_demo.py` for that day. The physical flower acts it out; the page plays the feeding animation. |
| ✦ Joy | The flower's jubilant routine, and a happy bounce on the page. Changes no data. |
| Fill last week | Writes 6 made-up days before today: sunny, sunny, overcast, then 3 dark days. The flower starts out wilting and sulking, and a Sunny day cheers it up. **Only allowed in a demo folder**, never the real one. |
| Clear promises | Removes the web's promises. Sunlight data is never deleted by the web. |

Suggested 1-minute show: **Fill last week** (the flower is wilting and sulking, 139 minutes of debt) → set a **promise** → long-press D1 on the badge and dock it, or press **Sunny day** (both flowers eat, debt drops, sulking stops) → press **replay** on the device.

## Rules (tune in `pet.py`)

| What | Rule |
| --- | --- |
| Daily goal | the day's promise, else 30 min (the flower's `BRIGHT_TARGET_MIN`) |
| Growth | total bright minutes: seed 0 → sprout 30 → bud 120 → bloom 300 → giant 600 |
| Health | average of the last 3 days against their goals: thriving / okay / thirsty / wilting |
| Sulking | the last 3 days all under half the goal |
| Debt | each day: debt × 1.10 + goal − bright minutes, never below 0 |
| Night | 20:00–06:00, the flower's own routine (December sunset is 16:30, before anyone docks) |

## API

| Method | Path | Use |
| --- | --- | --- |
| GET | `/api/state` | Everything the page shows |
| GET | `/api/events?since=<id>` | `feed`, `promise`, `joy`, `week`, `reset` events |
| POST | `/api/promise` | `{"minutes": 45}` |
| POST | `/api/demo/flower` | `{"cmd": "sunny" \| "dark" \| "joy" \| "talk"}`, forwarded to the flower |
| POST | `/api/chat` | `{"heard", "answer"}`: flower_plus.py reports each exchange |
| POST | `/api/demo/week` | Fill the 6 days before today (demo folder only) |
| POST | `/api/demo/reset` | Clear promises |

## Files

| File | What |
| --- | --- |
| `app.py` | Flask server, folder watcher, API, demo buttons |
| `flower_plus.py` | Starts the physical flower with Jason's demo wrapper plus eating, promise, debt, sulking and talking |
| `talk.py` | Microphone, Groq speech-to-text and chat, short-term memory |
| `start_all.sh` | Starts the web flower, the physical flower and the bridge on the Pi |
| `sunflower_data.py` | Reads `<data>/samples/*.jsonl` with the sunflower's rules |
| `pet.py` | Tamagotchi rules and the flower's lines |
| `store.py` | `data/web_state.json`: promises and events only |
| `static/index.html` | The whole page in one file; works without internet |

## Tested (December 1, 2026, on a Linux computer, no hardware)

The sunflower program in `--sim --offline` mode, through `flower_demo.py`, with a separate data folder:

- `badge_dock.py --replay demo/synthetic_good_sun.txt --end-now`: 240 records stored by the sunflower; the web read 45 bright minutes and "happy" within 2 s, the same as the flower.
- Sunny / Dark / Joy from the web page: the wrapper ran each one ("Yum, sunshine!", "So hungry...", "SUNSHINE!!"), and the page followed.
- Fill last week, then Dark today: wilting, sulking, 139 minutes owed. Then Sunny: 65 minutes, sulking stops, 74 owed.

`flower_plus.py`, same setup (sunflower `--sim --offline`, simulated person):

- Dark day with 3 dark days before it: no eating, "So hungry...", then "You promised 45 minutes. The badge says 0. I'm a little disappointed." and "You still owe me 154 minutes of sunlight."
- Person arrives while sulking: face `sulky`, head to pan −47° (away from them), lift 0.31, the sulk line. Person leaves: head back to centre.
- Sunny day: 4 bites for 65 minutes, "Yum, sunshine!", then "Okay... I forgive you.", "Promise kept!", "You still owe me 89 minutes."
- The new faces were drawn at the OLED's 128×32 and looked at; not yet on the real OLED.

Talking, with a stand-in Groq server and a recorded silence instead of the microphone: the web page's Talk button reached the flower, the request carried the right model, key and audio file, the chat request carried the day's data, the week, the debt and the sulking, and the answer was spoken and shown on the page. The double-click and the microphone choice (webcam over the USB speaker) were checked in code. **Not tried with the real Groq service or a real microphone.**

**Not tested yet:** on the Pi, with the real servos and OLED, with a real long press, or with the real badge docked. Run the sulk turn first with a hand near the flower: it moves the pan servo to 50°, inside the flower's own 60° limit.
