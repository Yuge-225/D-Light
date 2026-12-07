# Proposed hook: the rhythm game's Unlock inside `jarvis_care.py`

Status: a proposal, **not applied anywhere**. The care controller belongs to its author; this is for the team to decide. Until then, `jarvis_rhythm.py` runs the game on its own, and `jarvis_care.py` must be stopped while it runs (both want the Mini PiTFT and the stick). See `../docs/adr/0002-rhythm-game-runs-on-the-care-controller.md`.

## What it changes

Only `jarvis_care.py`, about 145 added lines; `flow.py`, `screen.py`, `joystick.py` and `client.py` stay as they are.

1. **`RhythmHook`** loads the `dlight_rhythm` package from `~/dlight_rhythm` (or `$DLIGHT_RHYTHM_DIR`). If it is not there, the controller prints one line and runs exactly as before. It builds the song in a background thread at startup (the first build takes a few seconds on the Pi, after that it is cached).
2. **On each `("state", ...)`** from the existing poller, after `flow.on_state(data)`: if the controller is on its **home** screen and `UnlockState.should_unlock(today, today_sun)` is true (the first poll of a day with `today_sun >= 30`, the Sun Goal, not `today_goal`), it plays one Rhythm Round with `play_round(...)`, then returns to the home screen. If someone is in the middle of watering, it waits; the next poll 3 s later asks again.
3. **Adapters around the controller's own objects**, so there is a single owner of the hardware:
   - `CareStick` turns its `Joystick` into the game's `InputSource` using its own `Axes` (so `--x-sign/--y-sign` apply), `Nav` (one direction per push, re-armed near the centre) and `Edge` (the stick's press).
   - `CareScreen` hands the game's 135×240 frames to its `TftScreen` (or `PngScreen` with `--fake`) and leaves the screen on afterwards. A worker thread does the push and always takes the newest frame, because the controller's `TftScreen.show()` is `disp.image()`, which converts every pixel in Python when numpy is missing (about 17 ms per frame on a Mac, more on the Pi, plus the SPI transfer). If the game loop waited for that, it could not read the stick meanwhile: `CareStick` stamps a push with the time it reads it, so presses would be judged late and a quick left-right swing could be missed. `CareScreen.close()` pushes the last frame and stops the worker before the controller draws again.
   - The Mini PiTFT's top button (its existing "back") stops a round early.
4. After the round: the result goes into the same state file `jarvis_rhythm.py` uses (`~/dlight_rhythm/state.json`, so the two never unlock twice on one day), and a Grade of S, A or B posts `{"cmd": "joy"}` to `/api/demo/flower` in a thread.
5. Two new options: `--no-rhythm` (turn it off) and `--rhythm-state PATH`.

Not included: Replays and Forced Rounds from the care controller. They need a menu item, which means editing `flow.py` and `screen.py` (ADR-0002 defers that).

## While a round plays

The round runs on the controller's main thread for about a minute. If the controller is killed with SIGTERM (`kill <pid>`, `systemctl stop`) during a round, Python ends at once: `jarvis_care.py` has no SIGTERM handler, so the `pw-play` child is not stopped and plays the rest of the song (about 50 s) on its own. Ctrl-C is fine. A one-line fix the team may want anyway: `signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))` at the start of `main()`. During that time the poller keeps queueing states (they are handled afterwards; `should_unlock` is already false for that day), the screen shows only the game, and no care action can be sent. Music comes from jarvis's speaker through `pw-play`/`aplay` (`dlight_rhythm/audio.py`); set `DLIGHT_RHYTHM_LATENCY_S` from `python3 -m dlight_rhythm --calibrate` if the arrows feel early or late.

## The diff

Against the copy of `jarvis_care.py` taken from jarvis on December 2, 2026 (SHA-1 `170aa9ff73675a2683fba9899533180faa08be01`). Apply on jarvis, in `~/dlight_care/`, after a backup:

```
cp jarvis_care.py jarvis_care.py.bak
patch -p1 < jarvis_care_rhythm.diff      # the block below, saved as a file
```

```diff
--- a/jarvis_care.py
+++ b/jarvis_care.py
@@ -35,8 +35,138 @@
 LOOP_HZ = 50
 DRAW_HZ = 12
 STATE_EVERY_S = 3.0
+RHYTHM_DIR = os.path.expanduser(os.environ.get("DLIGHT_RHYTHM_DIR", "~/dlight_rhythm"))
+
+
+class CareStick:
+    """The rhythm game's InputSource, made from this controller's Joystick, Axes, Nav and Edge:
+    one push = one direction event, re-armed near the centre; the stick's press = the button."""
+
+    def __init__(self, joy, axes):
+        self.joy, self.axes, self.nav, self.press = joy, axes, Nav(), Edge()
+        self.press.was = True            # the press that is still held does not count
+        self._held = None
+
+    def poll(self):
+        from dlight_rhythm.contract import Direction, InputEvent
+        now = time.monotonic()
+        try:
+            x, y, pressed = self.joy.read()
+        except OSError:
+            return []
+        right, down = self.axes(x, y)
+        events = []
+        d = self.nav.feed(right, down)
+        if d:
+            events.append(InputEvent(now, Direction(d)))
+        if max(abs(right), abs(down)) < self.nav.fire:
+            self._held = None
+        elif abs(down) >= abs(right):
+            self._held = Direction.DOWN if down > 0 else Direction.UP
+        else:
+            self._held = Direction.RIGHT if right > 0 else Direction.LEFT
+        if self.press.feed(pressed):
+            events.append(InputEvent(now, None))
+        return events
+
+    def held(self):
+        return self._held
+
+    def close(self):
+        pass
+
+
+class CareScreen:
+    """The rhythm game's Screen over this controller's TftScreen / PngScreen (kept open after).
+    A worker thread does the push and always takes the newest frame: a TFT push without numpy
+    takes tens of ms, and while it ran the game could not read the stick (late or lost presses)."""
+    width, height = screen.W, screen.H
+
+    def __init__(self, out):
+        self.out, self.frame, self.done = out, None, False
+        self.cv = threading.Condition()
+        self.worker = threading.Thread(target=self.run, daemon=True)
+        self.worker.start()
+
+    def show(self, img):
+        with self.cv:
+            self.frame = img
+            self.cv.notify()
+
+    def run(self):
+        while True:
+            with self.cv:
+                while self.frame is None and not self.done:
+                    self.cv.wait()
+                img, self.frame = self.frame, None
+            if img is None:
+                return                   # closed, and the last frame is on the screen
+            try:
+                self.out.show(img)
+            except Exception as e:
+                print(f"rhythm: screen error ({e})")
+
+    def close(self):
+        """Push the last frame, then stop: afterwards only the controller draws."""
+        with self.cv:
+            self.done = True
+            self.cv.notify()
+        self.worker.join(timeout=3.0)
 
 
+class RhythmHook:
+    """The Unlock of the rhythm game (~/dlight_rhythm), played inside the care controller.
+    Raises ImportError if the package is not there; then the controller runs without it."""
+
+    def __init__(self, url, state_path):
+        if RHYTHM_DIR not in sys.path:
+            sys.path.append(RHYTHM_DIR)
+        from dlight_rhythm.audio import make_player
+        from dlight_rhythm.game import MonotonicClock
+        from dlight_rhythm.trigger import FlowerClient, UnlockState
+        self.unlock, self.flower = UnlockState(state_path), FlowerClient(url)
+        self.music, self.clock = make_player(), MonotonicClock()
+        self.song, self.lock = None, threading.Lock()
+        threading.Thread(target=self.prepare, daemon=True).start()   # the first build takes a few s
+
+    def prepare(self):
+        from dlight_rhythm.song import cached_song
+        with self.lock:
+            if self.song is None:
+                try:
+                    self.song = cached_song()
+                except (OSError, ValueError) as e:
+                    print(f"rhythm: no song ({e})")
+        return self.song
+
+    def wants(self, s):
+        """True on the first /api/state of a day with today_sun >= 30 (the Sun Goal)."""
+        return bool(s) and s.get("ok") is not False and \
+            self.unlock.should_unlock(s.get("today"), s.get("today_sun"))
+
+    def play(self, joy, axes, out, today, should_abort):
+        from dlight_rhythm.game import play_round
+        song = self.prepare()
+        if song is None:
+            return None
+        wav, chart = song
+        self.unlock.mark_unlocked(today)
+        scr = CareScreen(out)
+        try:
+            result = play_round(chart, wav, self.music, CareStick(joy, axes), scr, self.clock,
+                                should_abort=should_abort)
+        except (OSError, RuntimeError) as e:
+            print(f"rhythm: round stopped ({e})")
+            return None
+        finally:
+            scr.close()
+        self.unlock.record_round(today, "unlock", result)
+        print(f"rhythm: grade {result.grade}, {result.perfect} perfect / {result.good} good / {result.miss} miss")
+        if result.grade in ("S", "A", "B") and not result.aborted:
+            threading.Thread(target=self.flower.celebrate, daemon=True).start()
+        return result
+
+
 class TftButtons:
     """The Mini PiTFT's two buttons, GPIO 23 (top) and 24 (bottom), active low."""
 
@@ -137,6 +267,9 @@
     ap.add_argument("--y-sign", type=int, default=1, choices=(-1, 1))
     ap.add_argument("--ml-per-turn", type=int, default=50)
     ap.add_argument("--calibrate", type=float, nargs="?", const=60.0, metavar="SECONDS")
+    ap.add_argument("--no-rhythm", action="store_true", help="never start the rhythm game's Unlock round")
+    ap.add_argument("--rhythm-state", default="~/dlight_rhythm/state.json",
+                    help="the rhythm game's per-day Unlock record (shared with jarvis_rhythm.py)")
     args = ap.parse_args(argv)
 
     joy = FakeJoystick() if args.fake else Joystick()
@@ -153,6 +286,12 @@
     flow = Flow(ml_per_turn=args.ml_per_turn)
     axes, nav, press = Axes(x_sign=args.x_sign, y_sign=args.y_sign), Nav(), Edge()
     back = Edge()
+    rhythm = None
+    if not args.no_rhythm:
+        try:
+            rhythm = RhythmHook(args.url, args.rhythm_state)
+        except ImportError as e:
+            print(f"rhythm game off ({e}); install it in {RHYTHM_DIR}")
     start_state_poller(client, inbox, stop)
     if args.fake:
         threading.Thread(target=key_reader, args=(joy, inbox), daemon=True).start()
@@ -179,6 +318,13 @@
                 kind, data = inbox.get()
                 if kind == "state":
                     flow.on_state(data)
+                    # Only from the home screen, so a pour in progress is never cut off;
+                    # otherwise the next state (3 s later) asks again.
+                    if rhythm and flow.screen == "home" and rhythm.wants(data):
+                        print("rhythm: Sun Goal reached, playing the Unlock round")
+                        rhythm.play(joy, axes, out, data["today"], lambda: back.feed(buttons.read()[0]))
+                        press.was = back.was = True   # a press that ended the round is not a menu press
+                        last_view = None              # draw the home screen again
                 elif kind == "reply":
                     flow.on_reply(data, now)
                     r = flow.result or {}
```

## How it was checked, and what was not

- On a Mac (Python 3.13, no hardware): the diff applies cleanly with `patch -p1` to the reference copy, the result compiles, and the patched controller in `--fake` mode, against a small fake web flower reporting `today_sun = 30`, played exactly one Unlock round, wrote it to the state file, did not celebrate for that run's Grade C (nobody pressed anything) and went back to its loop until stopped. That run only shows that the round starts and ends: no input was given.
- The `--fake` keyboard of `jarvis_care.py` cannot test the game's input. Its `key_reader` only pushes up and down (`w`/`s`) and has no `a`/`d`, so in the patched controller's `--fake` mode every LEFT and RIGHT note (20 of the 97) is unplayable. `CareStick` was checked on its own instead, by setting the controller's `FakeJoystick` x/y/pressed directly: up, left, right, down and the press came out in that order. `CareScreen` was checked with a display whose push takes 60 ms: `show()` returned at once, frames were coalesced, and `close()` left the newest frame on the screen.
- **Not checked:** anything on jarvis itself. The stick directions (`--x-sign/--y-sign`), the TFT frame rate during a round (and whether the worker thread's pushes slow the stick reads through the GIL), the speaker and its latency, and the top button during a round all need a person on the real device.
