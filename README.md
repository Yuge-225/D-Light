# D-Light: sunflower

The desk sunflower (Raspberry Pi 5). The badge is built separately; until it is
ready the flower runs on simulated days of sunlight data.

## Run

```bash
python3 -m sunflower.app --sim        # laptop, no hardware
python3 -m sunflower.app              # on the Pi
python3 -m pytest -q tests            # tests (no hardware needed)
```

Type commands while it runs: `m` morning, `h winter|short|cloudy|sunny|beach`
(pretend the badge synced that kind of day), `n` night advice, `[` / `]` scrub back / forward through the week (the knob), `r` hear about that day,
`p` toggle a simulated person (tracking), `w` fill a demo week, `s` status, `q` quit.

## Hardware

| Part | Connection | Code |
|------|------------|------|
| 2 servos, pan-tilt (MG90S) | Servo pHAT ch 0 = pan, ch 1 = tilt; servo power from the pHAT USB-C | `sunflower/hw/servos.py`, `sunflower/motions.py` |
| 3× VCNL4040 (left/center/right) | Qwiic mux 0x70, channels 3/6/7 | `sunflower/hw/proximity.py`, `sunflower/tracker.py` |
| Rotary encoder (week review) | mux channel 5, 0x36 (Adafruit seesaw 4991) | `sunflower/hw/knob.py` |
| OLED 128×32 face + week bars | mux channel 2, 0x3C | `sunflower/hw/face.py` |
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

## Badge interface

When the badge is ready it POSTs to the Pi at `:8765/api/sync`: see
[docs/badge_api.md](docs/badge_api.md). `tools/fake_badge.py` sends a fake day the
same way.
