# jarvis: the second Pi (rhythm game + care controller)

The second Raspberry Pi 5 ("jarvis") sits next to the sunflower. It has the Qwiic joystick
(I2C 0x20, no mux), a Mini PiTFT (135×240) and its own USB speaker. It reads the
sunflower Pi's web page (`http://<sunflower Pi>:8000/api/state`) over Wi-Fi.

Copied from jarvis on 2026-12-07 (`~/dlight_rhythm`, `~/dlight_care`); until then they were
not in Git. Logs and `state.json` (the day's rounds) stay on the Pi.

| Folder | What | Status |
|---|---|---|
| [`dlight_rhythm/`](dlight_rhythm/) | The optional rhythm game: once `today_sun` reaches 30 min, arrows fall on the PiTFT to a generated chiptune, the joystick hits them; grade S/A/B makes the sunflower do `joy`. Spec: [`CONTRACT.md`](dlight_rhythm/CONTRACT.md). | Used. 174 tests. |
| [`dlight_care/`](dlight_care/) | Care controller: water / new soil / pet the flower with the stick. | Not used for now. It calls `POST /api/care`, which `web/app.py` does not have (404). |

The two programs both want the screen and the stick: run one at a time.
`CONTRACT.md` links to `CONTEXT.md` and `docs/adr/`, which were not on jarvis.

## Run

At boot (installed once on jarvis): the game runs as the user service `dlight-rhythm` and
shows the swaying sunflower idle screen (its address shows for the first 2 minutes, and
while the flower is offline). It replaces the course's text screen (`piscreen.service`).

```bash
bash ~/dlight_rhythm/deploy/install_service.sh http://<sunflower Pi>:8000   # once
journalctl --user-unit dlight-rhythm -f                                      # logs
```

Update jarvis from this repo (from the Mac, then restart):

```bash
rsync -a --exclude logs --exclude state.json --exclude __pycache__ jarvis/dlight_rhythm/ pi@<jarvis>:dlight_rhythm/
ssh pi@<jarvis> systemctl --user restart dlight-rhythm
```

By hand instead (stop the service first: `systemctl --user stop dlight-rhythm`):
`~/venv/bin/python ~/dlight_rhythm/jarvis_rhythm.py --url http://<sunflower Pi>:8000 --force`
plays a round now; `--no-anim` gives the still idle screen.

On a Mac, no hardware (arrow keys): `cd jarvis/dlight_rhythm && python3 -m dlight_rhythm --force`.

Tests: `cd jarvis/dlight_rhythm && python3 -m unittest discover -s tests` (all pass on jarvis;
on a Mac `test_dead_player_is_reported` can fail, it fakes PipeWire's `pw-play`).
