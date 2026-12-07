# D-Light: sunflower

The desk sunflower (Raspberry Pi 5) and, in [`badge/`](badge/), the wearable badge
that measures the day's light (built by the badge team, copied from their branch).

## Run

```bash
python3 -m sunflower.app --sim        # laptop, no hardware
python3 -m sunflower.app              # on the Pi
python3 -m pytest -q tests            # tests (no hardware needed)
```

Type commands while it runs: `m` morning (+ promise), `promise 40`, `t` replay today, `h winter|short|cloudy|sunny|beach`
(pretend the badge synced that kind of day), `n` night advice, `[` / `]` scrub back / forward through the week (the knob), `r` hear about that day,
`p` toggle a simulated person (tracking), `w` fill a demo week, `s` status, `q` quit.

### Update the Pi

`~/IDD_Final_Project` on the Pi is a git checkout of this repository (branch
`day-flow-web-badge`). Push from your computer first, then on the Pi:

```bash
cd ~/IDD_Final_Project && git pull && systemctl --user restart sunflower dlight-web badge-dock
```

### A demo day

1. Web page (port 8000): set the **Daily goal**, then press **New day** twice (today's
   sunlight is backed up to `reset_backups/`, past days stay).
2. Take the badge off the dock: the flower wakes up and says the sunshine hours, UV, best
   time, an activity Gemini suggests and the goal.
3. Press **D1** on the badge: the screen shows the light live (try a flashlight).
4. Dock it: the badge sends its data, the flower drinks and eats, the page animates. The
   leaves show the goal: met = they flap up and down and stay up; missed = they droop.
5. The flower says one summary (Gemini): minutes against the goal, a suggestion, and when
   short, foods with vitamin D and "ask a doctor". While the badge is docked, the page's
   **Live light** chart shows its sensor with the peak.

Leaves alone (for testing): `curl -X POST localhost:8766/demo -d '{"cmd":"leaves_happy"}'`
(also `leaves_sad`, `leaves_rest`, `leaves_wake`, `leaves_wave`). Check one servo channel:
`tools/servo_channel_test.py --channel 2`; find the leaf angles: `tools/calibrate_leaves.py`
(both with the flower stopped). Four servos share the pHAT's USB-C: give it 5 V / 3 A or more.

New badge firmware: copy `badge/firmware/dlight_pet.py`, then `code.py`, to the
`CIRCUITPY` drive. If the Pi mounts it read-only ("Write Protect is on"), stop
`badge-dock`, reset the badge (`microcontroller.reset()` on its console), and copy again.

Change code here and push, not on the Pi, so the two never drift apart. Data, logs and the
Gemini key live in `~/dlight_badge/`, outside the checkout, so a pull never touches them.

### Start at every boot (Pi)

`bash deploy/install_service.sh` (once, on the Pi) installs three user services:

| Service | Runs | Logs |
|---|---|---|
| `dlight-web` | the team's web flower `web/app.py` on **port 8000** (tamagotchi, growth, debt, sulking, 14 days, replay, demo buttons); it only reads `~/dlight_badge/demo_data` | `journalctl --user-unit dlight-web -f` |
| `sunflower` | the flower through `web/flower_plus.py` (the team's add-ons: the day starts when the badge leaves the dock (weather + a Gemini plan + the web page's goal), eating, one Gemini summary on docking, debt, sulking, talking) around the badge team's demo wrapper `badge/dock/demo/flower_demo.py` (`demo sunny`, `demo dark`, `joy`), data in `~/dlight_badge/demo_data` | `journalctl --user-unit sunflower -f` |
| `badge-dock` | `badge/dock/badge_dock.py --loop --demo`: dock the badge on its USB cable and its records go to the flower; a badge long-pressed for a demo day acts it out | `journalctl --user-unit badge-dock -f` |

Stop both before running a `tools/*` test or the badge team's `start_demo.sh` (they share the
I2C devices, the servos and port 8765): `systemctl --user stop badge-dock sunflower`, and
`systemctl --user start sunflower badge-dock` afterwards.
If the OLED is unplugged the flower keeps running and logs its faces; plug it back in
and restart the service.

### Second Pi (jarvis): rhythm game

A second Pi 5 with the joystick, a Mini PiTFT and its own speaker plays the optional rhythm
game once the day's sun reaches 30 minutes, reading this Pi's web page. Code and how to run it:
[`jarvis/`](jarvis/README.md).

## Hardware

| Part | Connection | Code |
|------|------------|------|
| 2 servos, pan-tilt (MG90S) | Servo pHAT ch 0 = pan, ch 1 = tilt; servo power from the pHAT USB-C | `sunflower/hw/servos.py`, `sunflower/motions.py` |
| 2 servos, arm leaves | Servo pHAT ch 2 = left leaf, ch 3 = right leaf (mirrored); angles from `tools/calibrate_leaves.py` in `config.py` | `sunflower/hw/leaves.py` |
| 3× VCNL4040 (left/center/right) | Qwiic mux 0x70, channels 3/6/7 | `sunflower/hw/proximity.py`, `sunflower/tracker.py` |
| Rotary encoder (week review) | mux channel 5, 0x36 (Adafruit seesaw 4991) | `sunflower/hw/knob.py` |
| OLED 128×32 face + week bars | mux channel 1, 0x3C | `sunflower/hw/face.py` |
| Mini PiTFT 240×135 + buttons A/B | SPI, GPIO 23/24 (not attached yet: header is used by the pHAT) | `sunflower/hw/screen.py` |
| USB speaker (UACDemoV1.0) | any USB port; Piper voice `en_US-hfc_female-medium`, volume 50% (`espeak-ng` as fallback) | `sunflower/hw/voice.py` |

Wiring rules we learned the hard way:

* **Pi power**: the official 27 W supply goes into the **Pi's own USB-C**, never the pHAT's.
  Powering the whole Pi through the pHAT froze it whenever both servos moved.
* **Only the Servo pHAT goes on a mux "Main" port.** Every other Qwiic board goes on a
  mux channel. The OLED on Main added pull-up resistors that made the VCNL4040 reads fail.
* Each board's channel/address lives in `sunflower/config.py`; `tools/prox_test.py` finds the sensors.

Voice model (once, about 60 MB, from the official Piper voice library):

```bash
mkdir -p ~/piper-voices && cd ~/piper-voices && B=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/hfc_female/medium && curl -fLO $B/en_US-hfc_female-medium.onnx && curl -fLO $B/en_US-hfc_female-medium.onnx.json
```

Run on the Pi without the PiTFT, with a demo week:

```bash
.venv/bin/python -m sunflower.app --no-tft --no-server --data ~/dlight_demo --demo-week
```

Whole-flower check without a laptop: `.venv/bin/python -u tools/self_test.py`
(the flower talks you through speaker, OLED, each sensor, tracking, knob and
lift, then reads out PASS/FAIL).

Project overview, test log and next steps: [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

First time on the Pi: run `python3 tools/calibrate_servos.py` and put the angles
into `sunflower/config.py` (`PAN_CENTER_DEG`, `TILT_DOWN_DEG`, `TILT_UP_DEG`).
`python3 tools/preview_faces.py` renders all OLED faces to `docs/faces.png`.

## How it decides

`sunflower/logic/exposure.py` turns a day of samples (lux + UV index, one per
minute) into:

* **bright minutes** (lux ≥ 1000), target 30 min: for mood and the body clock
* **UV dose → vitamin D estimate** (rough; face + hands, skin type II–III), target 600 IU
* **score** = 0.7·light + 0.3·vitamin D. Light counts more because winter UV in
  New York is usually too weak to make vitamin D at all.

Head height follows the score: ≥ 0.7 happy (lift), ≥ 0.35 okay, below that droop.
A UV dose ≥ 2 SED triggers the sunscreen reminder. Five low-sun days in a
week trigger "ask a doctor to check vitamin D". The flower only estimates and
suggests; it does not diagnose.

## A day with D-Light

1. **Morning**, badge on the dock: walk up to the flower. It reads the weather, then asks for
   today's **sun promise**: turn the knob (5 min a click), press to promise (or set it in the
   laptop app). It reminds you to take the badge; taking it off the dock = "have a sunny day!".
2. **Back at the desk**: dock the badge. Its records go to the flower within seconds.
3. **Four ways to see the day**, all measured against the promise: the flower's **movement**
   (head up / droop), its **face** on the OLED, its **voice** ("You promised 40 minutes and got
   41. Promise kept!"), and the **laptop app**, a Tamagotchi-style window.
4. **Replay today**: press the knob (or B in the app). The head sweeps across like the sun and
   rises with the light, the OLED shows the clock and the minutes filling up; the app plays
   the same timeline.
5. **Night**: walking up after 20:00 gives the summary and one piece of advice, with a
   suggested promise for tomorrow. The knob scrolls back through the week any time.

### Web flower (main page)

Open `http://<the Pi's IP>:8000/`. This is the team's page, copied from their repo into `web/`
(see `web/README.md` and `web/SOURCE.md`). Its Sunny / Dark / Joy buttons make the real flower
act through the demo wrapper on :8766.

### Flower's own dashboard (older)

Still served at `http://<the Pi's IP>:8765/` on a phone or laptop on the same Wi-Fi. The flower serves
it itself (`ui/web/index.html`, no internet needed): the pet, today's minutes vs the promise,
vitamin D, badge battery and last sync, a replay chart (play it on the flower and the page
together), and the week. The promise can be set there, or "Ask on the flower" starts the
knob question. Anyone on the network can open it; there is no login.

The **OLED** shows a "Today 41/40m · promise kept!" card for 4 s every 20 s, between faces.
The **badge**: a short press on D1 or D2 shows `today/goal 12/35`. The bridge sends it
the promise (`GOAL <minutes> <minutes since midnight>`) on every dock and when the promise
changes while it is docked. Needs the badge firmware from `badge/firmware/` (Dec 1 or later).

### Laptop app

```bash
python3 ui/dlight_app.py --host <the Pi's IP>     # remembered after the first time
```

Standard library only (tkinter). Buttons: **A** promise, **B** replay today, **C** week.
It reads `GET /api/state` and `/api/today` and sends `POST /api/promise` / `/api/replay`
to the flower on port 8765. Same Wi-Fi as the Pi.

![laptop app: pet, week, replay](docs/app_preview.png)

## Badge interface

The badge (ESP32-S3, CircuitPython, [`badge/firmware/`](badge/firmware/)) logs light and UV
once a minute. Docked on the Pi's USB, the bridge [`badge/dock/badge_dock.py`](badge/dock/badge_dock.py)
reads it over serial and POSTs the records to `:8765/api/sync` (see
[docs/badge_api.md](docs/badge_api.md)). `tools/fake_badge.py` sends a fake day the same way.

Demo for visitors ([badge/dock/demo/DEMO.md](badge/dock/demo/DEMO.md)): hold **D1** until the
badge shows `DEMO SUNNY` (or **D2** for `DEMO DARK`), then dock it: the flower acts out that day.
These are generated days, not measured ones.
