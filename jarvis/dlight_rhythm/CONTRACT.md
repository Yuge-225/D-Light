# Rhythm game: build contract

The spec every implementer works from. Types live in [`dlight_rhythm/contract.py`](dlight_rhythm/contract.py) and are frozen. Terms (Sun Goal, Unlock, Replay, Forced Round, Rhythm Round, Chart, Judgement, Grade, Care Controller, Sunflower) are defined in [`../CONTEXT.md`](../CONTEXT.md). Where it runs and why: [`../docs/adr/0002-rhythm-game-runs-on-the-care-controller.md`](../docs/adr/0002-rhythm-game-runs-on-the-care-controller.md) (ADR-0001 is superseded).

## What it does

The Care Controller (Pi 5 "jarvis") polls the web flower's `GET <url>/api/state` every 3 s. The first time on a given `today` that `today_sun` reaches 30 (the Sun Goal; deliberately not `today_goal`, which follows the user's promise), it plays a Rhythm Round: a generated chiptune plays from jarvis's own speaker, arrows fall down four colour lanes on the 135×240 Mini PiTFT, and the player pushes the Qwiic joystick in the arrow's direction as it reaches the hit row. About 45–60 s later the screen shows the Grade; S/A/B also asks the Sunflower to celebrate (`POST <url>/api/demo/flower {"cmd":"joy"}`). Pressing the joystick on the idle screen later that day starts a Replay. `--force` starts a Forced Round at once. On a Mac, `python3 -m dlight_rhythm --force` plays it in the terminal with the arrow keys.

## Facts about jarvis (checked December 2, 2026)

- Raspberry Pi 5, Python 3.11.2 in `~/venv` (has `board`, `adafruit_rgb_display`, Pillow). `pw-play` and `aplay` exist. No USB speaker was attached at that time (only HDMI audio); the team will plug one in.
- Qwiic Joystick at 0x20 on the plain I2C bus (`board.I2C()`, no mux), firmware v2.6, rest about x=510 y=514. Register 0x03 gives 5 bytes: X (2), Y (2), button (0 = pressed); X/Y are 10-bit left-aligned (`((b0<<8)|b1)>>6`). Pushing the stick "up" lowers Y (the teammate's fake joystick uses y = 512-450 for up).
- Mini PiTFT ST7789, 135×240 portrait: `st7789.ST7789(board.SPI(), cs=DigitalInOut(board.D5), dc=DigitalInOut(board.D25), rst=None, baudrate=64_000_000, width=135, height=240, x_offset=53, y_offset=40)`, backlight `board.D22`, buttons on GPIO 23 (top) and 24 (bottom), active low. `disp.image(img, rotation)`.
- `piscreen.service` (course boot screen) drives the TFT at boot and must be stopped before our program uses it.
- The team's care controller lives in `~/dlight_care/` on jarvis (`jarvis_care.py`, `flow.py`, `joystick.py`, `screen.py`, `client.py`), not in Git. A read-only copy for reference: see the path given in your brief. Reuse its palette and style (dark soil background, sun yellow, leaf green), never edit it.

## Layout and ownership

Each file has one owner. Do not edit a file you do not own; if you need something from another file, code against the signature below.

| File | Owner | Content |
| --- | --- | --- |
| `dlight_rhythm/contract.py` | lead (frozen) | types, constants, ports |
| `dlight_rhythm/song.py` | music | generated chiptune: WAV + Chart from one score |
| `dlight_rhythm/chart.py` | music | Chart JSON load/save/validate |
| `dlight_rhythm/audio.py` | music | MusicPlayer implementations |
| `dlight_rhythm/inputs.py` | input | KeyboardInput, JoystickInput, ScriptedInput, AutoPlayInput |
| `dlight_rhythm/render.py` | render | PIL drawing: idle, countdown, frame, result |
| `dlight_rhythm/screens.py` | render | TftScreen, TerminalScreen, PngScreen, NullScreen |
| `dlight_rhythm/judge.py` | judge | Judge: pure judging and scoring |
| `dlight_rhythm/game.py` | judge | `play_round()`: the round's loop; MonotonicClock |
| `dlight_rhythm/trigger.py` | integration | Unlock rule, per-day state file, web flower client |
| `dlight_rhythm/__main__.py` | integration | Mac/dev CLI |
| `jarvis_rhythm.py` | integration | the program that runs on jarvis |
| `JARVIS_CARE_HOOK.md` | integration | proposed hook for the team's `jarvis_care.py` (not applied) |
| `tests/` | tests | `python3 -m unittest discover -s tests` |

`dlight_rhythm/__init__.py` exists and stays a docstring only.

## Global rules

- Python 3.11 compatible. Standard library + Pillow only. No pygame, numpy, pytest, requests. Tests use `unittest`.
- Nothing in `dlight_rhythm/` imports the Sunflower's code, the care controller's code, or a hardware library at module level. `board`, `busio`, `digitalio`, `adafruit_*` are imported lazily inside `JoystickInput`, `TftScreen` and `jarvis_rhythm.py` only.
- Every hardware or network failure (`OSError`, `ValueError`, `urllib.error.URLError`, missing `pw-play`, missing fonts) is caught at the adapter and turned into one clear printed line plus a fallback; it never crashes the program.
- All prints go to stdout with a `[rhythm]` prefix.

## Module specs

### `song.py` (music)

```python
def build_song(seed: int = 7) -> tuple[bytes, Chart]
    # Deterministic. Returns a complete 16-bit mono PCM WAV file (22,050 Hz) as bytes, and the Chart
    # derived from the same score. 45-60 s, 120-150 BPM, a catchy, silly ("魔性") repeating hook:
    # square-wave lead, triangle bass, noise hi-hat, 2 bars of intro with no notes. Notes sit on
    # lead-melody onsets; direction follows the melody (higher than the previous note -> UP, lower ->
    # DOWN, same pitch -> alternate LEFT/RIGHT). Respects MIN_NOTE_GAP_S. 60-110 notes.
def cached_song(cache_dir: str | None = None) -> tuple[str, Chart]
    # Writes the WAV once to cache_dir (default ~/.cache/dlight_rhythm/), named by a hash of the
    # generator version + seed, and returns (wav_path, chart). Falls back to the system temp dir if the
    # cache dir is unwritable. Pure Python must render it in under 10 s on a Pi 5 (aim < 2 s on a Mac).
```

### `chart.py` (music)

```python
def validate(chart: Chart) -> None          # ValueError: unsorted, gap < MIN_NOTE_GAP_S, note outside [0, duration]
def to_json(chart: Chart) -> str            # {"title","bpm","duration_s","audio_offset_s","notes":[{"t":..,"d":"up"}..]}
def from_json(text: str) -> Chart           # inverse; validates
def load(path: str) -> Chart
def save(chart: Chart, path: str) -> None
```

### `audio.py` (music)

```python
class SubprocessMusic:  # implements MusicPlayer
    def __init__(self, command: list[str] | None = None, latency_s: float | None = None)
    # command None -> first found of: ["pw-play"], ["aplay", "-q"], ["afplay"] (shutil.which).
    # Sets XDG_RUNTIME_DIR=/run/user/<uid> if missing (needed under systemd/SSH for PipeWire).
    # latency_s None -> env DLIGHT_RHYTHM_LATENCY_S, else 0.12 for pw-play/aplay, 0.05 for afplay.
    # start() returns the clock time of song t=0: time just after Popen + latency_s. stop() terminates
    # only its own process (never pkill) and waits briefly; never raises. Also stopped at exit (atexit).
class NullMusic:        # silent; start() returns now; is_playing() False
def make_player(no_audio: bool = False) -> MusicPlayer  # NullMusic if no_audio or no command found (prints why)
```

### `inputs.py` (input)

All classes implement `InputSource`; event times come from `time.monotonic()` (or the given clock).

```python
class ScriptedInput:   # tests: __init__(events: list[InputEvent], clock); poll() returns those with t <= clock.now()
class AutoPlayInput:   # demo: __init__(chart, clock, start_time, error_s=0.0); fires each note's direction at
                       # start_time + note.t + chart.audio_offset_s + error_s. start_time may be set later
                       # via .start_time = ... (play_round sets it after music.start()).
class KeyboardInput:   # terminal arrow keys (ESC [ A/B/C/D, possibly split across reads), WASD, space/Enter =
                       # button, q = quit (poll returns a button event and sets .quit=True). termios/tty raw mode
                       # on stdin + select; restores the terminal in close(), atexit and on SIGTERM. Raises
                       # RuntimeError if stdin is not a TTY. Each key press is one edge event; held() returns the
                       # last direction for 0.15 s.
class JoystickInput:   # SparkFun Qwiic Joystick via Blinka
    def __init__(self, i2c=None, address: int = 0x20, *, invert_x: bool = False, invert_y: bool = False,
                 threshold: int = 300, release: int = 150)
    # i2c: duck-typed (try_lock/unlock/writeto_then_readfrom), None -> board.I2C(). ONE 5-byte read of
    # register 0x03 per poll, under the bus lock (spin on try_lock with a 50 ms timeout -> treat as failed
    # read). Center 512. A direction fires when the dominant axis leaves center by > threshold; nothing
    # fires again until both axes are back within `release`. Up = Y toward 0 unless invert_y; Right = X
    # toward 1023 unless invert_x (check on the real stick; the CLI has a calibrate mode). Button fires on
    # the released -> pressed edge. OSError on a read -> no events; after 20 consecutive failures .lost = True.
def probe_joystick(i2c, address: int = 0x20) -> bool   # True if a 1-byte read of the version register works
```

### `render.py` (render)

Pure PIL, mode "RGB". Must look good at 135×240 portrait (the real screen) and stay correct (no exceptions, nothing off-screen) at 240×135 and 128×64. Palette from the care controller's `screen.py` (BG soil, SUN, LEAF, INK, MUTED, BAD, WATER); fonts: DejaVu (Pi) / Arial (Mac) via a small cached loader like theirs, falling back to `ImageFont.load_default()`.

```python
LANES = (Direction.LEFT, Direction.DOWN, Direction.UP, Direction.RIGHT)   # left to right, DDR order
def draw_frame(img, s: FrameState) -> None
    # Four lanes. Hit row near the bottom (about y = h - 40) with four outlined arrow targets; a target
    # fills while s.held is its direction. Each visible Note is a filled arrow (~26 px) in its lane, colour
    # per direction, at y = hit_y - (note.t - s.song_t) / LEAD_IN_S * (hit_y - top), top below a small
    # header (score left, combo right when >= 5). Verdict flash ("PERFECT" sun yellow / "GOOD" leaf green /
    # "MISS" red) above the hit row for 0.4 s. Thin progress bar along the bottom edge.
def draw_idle(img, today_sun: float | None, goal: float, unlocked_today: bool, online: bool) -> None
    # A sunflower-ish sun icon, "18 / 30 min" and a progress ring or bar; "Reach 30 sun minutes to unlock
    # the dance!" before the goal; "Press the stick to dance again" after; "Flower offline" when not online.
def draw_countdown(img, n: int, title: str) -> None   # big digit n (3,2,1), song title small
def draw_result(img, r: Result) -> None               # big grade letter, P/G/M counts, max combo, accuracy %
def new_image(w: int = 135, h: int = 240)             # Image.new("RGB", (w, h), BG)
```

### `screens.py` (render)

All implement `Screen` (`width`, `height`, `show(img)`, `close()`).

```python
class TftScreen:      # __init__(rotation: int = 0): the Mini PiTFT, set up exactly as in "Facts about jarvis"
                      # (lazy hardware imports). show() = disp.image(img, rotation). close() blanks the screen
                      # and turns the backlight off. Any OSError/RuntimeError in show() -> print once, .failed = True,
                      # further show() calls are no-ops.
class TerminalScreen: # __init__(w=135, h=240, cols=None): downsamples the RGB image to the terminal (half-block
                      # glyphs with 24-bit ANSI colour), redraws in place with cursor-home, at most ~20 redraws/s.
                      # close() moves the cursor below the drawing and resets colours.
class PngScreen:      # __init__(out_dir, w=135, h=240, every=10): saves every Nth frame as frame_00001.png
class NullScreen:     # __init__(w=135, h=240): discards frames, counts them in .frames
```

### `judge.py` (judge)

Pure, no clock, no I/O.

```python
class Judge:
    def __init__(self, chart: Chart)
    def press(self, song_t: float, direction: Direction) -> Judgement | None
        # The earliest unjudged note with |song_t - note_time| <= GOOD_WINDOW_S (note_time = note.t +
        # chart.audio_offset_s). None: stray press, no penalty. Same direction: PERFECT if |err| <=
        # PERFECT_WINDOW_S else GOOD. Wrong direction: that note becomes MISS (error_s set).
    def advance(self, song_t: float) -> list[Judgement]   # unjudged notes with note_time + GOOD < song_t -> MISS
    def visible(self, song_t: float) -> list[Note]         # unjudged notes, note_time in [song_t - GOOD, song_t + LEAD_IN_S]
    @property
    def done(self) -> bool
    def result(self) -> Result   # counts, score, max_score = 100 * notes, max_combo (MISS resets combo), grade
```

### `game.py` (judge)

```python
class MonotonicClock:  # now() = time.monotonic(); sleep = time.sleep
def play_round(chart: Chart, wav_path: str | None, music: MusicPlayer, inp: InputSource, screen: Screen,
               clock: Clock | None = None, *, fps: float = 30.0, poll_hz: float = 200.0,
               show_result_s: float = 4.0, should_abort=None) -> Result
    # 1. countdown: draw_countdown 3,2,1 over COUNTDOWN_S (input polled and discarded).
    # 2. t0 = music.start(wav_path) (or clock.now() if wav_path is None); if inp has attribute start_time,
    #    set it to t0. song_t = clock.now() - t0.
    # 3. loop until judge.done and song_t >= chart.duration_s, or quit/abort: poll input every iteration
    #    (judge each direction event at its own time: ev.t - t0), judge.advance(song_t), render only when
    #    1/fps has passed since the last render (a slow screen never delays input), sleep the remainder of
    #    1/poll_hz. Button events are ignored during a round. getattr(inp, "quit", False), getattr(inp,
    #    "lost", False) or should_abort() -> stop music, Result.aborted = True.
    # 4. music.stop(); draw_result and show it for show_result_s (polling input; any button press skips);
    #    return judge.result() with the aborted flag.
    # Exceptions from adapters (OSError, RuntimeError) abort the round cleanly; music is always stopped
    # (try/finally). Programming errors inside this file propagate.
```

### `trigger.py` (integration)

```python
SUN_GOAL_MIN = 30
class UnlockState:
    def __init__(self, path: str)        # JSON {"last_unlock_day": "YYYY-MM-DD", "rounds": [...]}
    def should_unlock(self, day: str, today_sun: float, goal: float = SUN_GOAL_MIN) -> bool
        # True iff today_sun >= goal and day != last_unlock_day.
    def mark_unlocked(self, day: str) -> None     # atomic write (tmp + os.replace), creates the folder
    def record_round(self, day: str, kind: str, result: Result) -> None   # kind "unlock"|"replay"|"forced"; keeps last 50
    # A corrupt, missing or unwritable state file reads as "never unlocked", prints once, never raises.
class FlowerClient:
    def __init__(self, base_url: str, timeout: float = 4.0)
    def state(self) -> dict | None       # GET /api/state -> {"today": str, "today_sun": float} or None if offline/bad
    def celebrate(self) -> bool          # POST /api/demo/flower {"cmd":"joy"}; True on HTTP 200 and ok
    # urllib only; never raises.
```

### `__main__.py` (integration)

`python3 -m dlight_rhythm [--force] [--input keyboard|auto|joystick] [--screen terminal|png|null|tft] [--png-dir DIR] [--no-audio] [--chart FILE --wav FILE] [--export-chart FILE] [--calibrate] [--joystick-test]`

- `--force` is required to play (the CLI only does Forced Rounds). Without it, print a short help.
- Defaults: keyboard input, terminal screen, generated song via `cached_song()`, `make_player()`.
- `--export-chart FILE` writes the generated Chart as JSON and exits.
- `--calibrate`: a 120 BPM click track (generated) for 16 beats; the player presses any direction on each click; prints the median press error and the `DLIGHT_RHYTHM_LATENCY_S` value to use (sign: if presses land late, music is heard later than assumed -> increase latency).
- `--joystick-test`: prints direction/button edge events from `JoystickInput` for 20 s, so the axes can be checked on jarvis.
- Exit 0 after a round (prints `Result.to_dict()` as one JSON line), 2 on bad arguments.

### `jarvis_rhythm.py` (integration)

The program for jarvis, at the top of the `rhythm/` folder. It puts its own folder on `sys.path` so `dlight_rhythm` is found wherever it is started from.

```
sudo systemctl stop piscreen.service        # once per boot; also stop jarvis_care.py if it runs
~/venv/bin/python ~/dlight_rhythm/jarvis_rhythm.py --url http://<sunflower-pi>:8000
python3 jarvis_rhythm.py --fake --url http://127.0.0.1:8000     # Mac: keyboard + terminal screen
```

- Options: `--url` (default env `DLIGHT_WEB_URL`, else `http://127.0.0.1:8000`), `--state` (default `~/dlight_rhythm/state.json`), `--force` (play one Forced Round at start), `--fake` (KeyboardInput + TerminalScreen, no hardware), `--rotation 0|180`, `--invert-x`, `--invert-y`, `--no-audio`, `--no-celebrate`, `--poll-s` (default 3).
- A poller thread calls `FlowerClient.state()` every `--poll-s` seconds and hands results to the main loop through a queue. The main thread owns the screen, the stick and the music.
- Idle loop at ~20 Hz: draw `draw_idle` when something changed (at most 5 fps), poll the stick, the TFT's top button (GPIO 23) quits the program cleanly.
- Unlock: on a state with `UnlockState.should_unlock(state["today"], state["today_sun"])` -> `mark_unlocked`, then a round of kind "unlock". Replay: a joystick button press on the idle screen while `today_sun >= 30` for the current `today` -> kind "replay". Never two rounds at once; a state that arrives mid-round waits.
- After each round: `record_round`, and for S/A/B (unless `--no-celebrate`) `FlowerClient.celebrate()` in a thread.
- Missing joystick: print once, idle screen says "No joystick"; Forced Round with `--fake` still works. Missing TFT: fall back to TerminalScreen with a printed reason. Missing network: idle shows "Flower offline", no Unlock.
- Ctrl-C / SIGTERM: stop music, blank the screen, restore the terminal, exit 0.

### `JARVIS_CARE_HOOK.md` (integration)

A short, exact proposal (unified diff against the read-only copy of `jarvis_care.py`, plus explanation) for running a Rhythm Round from inside the team's care controller: on each `("state", ...)` from its poller, check `UnlockState.should_unlock`; when true, call `play_round(...)` with an adapter around its `Joystick` object and its `TftScreen` object, then return to its home screen. Not applied anywhere; it is for the team to decide.

## Done means

- `python3 -m unittest discover -s tests` passes on a Mac (Python 3.13) with no hardware, in under 30 s.
- `python3 -m dlight_rhythm --force --input auto --screen null --no-audio` exits 0 with grade S.
- `python3 -m dlight_rhythm --force --input auto --screen png --png-dir /tmp/x --no-audio` writes legible 135×240 frames.
- `jarvis_rhythm.py --fake` against a small fake web flower (a test spins one up with `http.server` on a free port) unlocks exactly once per `today`, not at 29 minutes, replays on a button press, and calls celebrate for S/A/B.
- Hardware behaviour (stick axes, TFT frame rate, speaker latency) is verified later on jarvis by a person; nothing in this repo claims it until then.
