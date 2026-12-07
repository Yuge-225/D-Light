#!/usr/bin/env python3
"""D-Light rhythm game on jarvis (the Care Controller): the Sun Goal unlocks a Rhythm Round.

    # on jarvis, once per boot (both programs want the screen and the stick):
    sudo systemctl stop piscreen.service        # and stop jarvis_care.py if it runs
    ~/venv/bin/python ~/dlight_rhythm/jarvis_rhythm.py --url http://<sunflower-pi>:8000

    # on a Mac, no hardware: arrow keys / WASD + a terminal picture (q quits)
    python3 jarvis_rhythm.py --fake --url http://127.0.0.1:8000

A poller thread reads the web flower's GET /api/state every --poll-s seconds and
hands each answer to the main loop through a queue; the main thread alone owns the
screen, the stick and the music. The first answer on a given `today` with
`today_sun` >= 30 (the Sun Goal) starts one round (the Unlock, remembered in
--state across restarts). Later that day, pressing the stick on the idle screen
starts a Replay. A double-click on the stick plays a round at any time (for demos). Grades S/A/B ask the Sunflower to celebrate. The Mini PiTFT's top
button quits.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import queue
import shutil
import signal
import subprocess
from urllib.parse import urlparse
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from dlight_rhythm.contract import Direction, InputEvent              # noqa: E402
from dlight_rhythm.trigger import SUN_GOAL_MIN, FlowerClient, UnlockState   # noqa: E402

IDLE_HZ = 20              # idle loop rate: stick, buttons, queue
IDLE_DRAW_FPS = 5         # idle screen redraws at most this often, and only on a change
IDLE_ANIM_FPS = 8         # with the animation on: redraws this often, change or not
IP_SHOW_S = 120           # the address line shows this long after start (and while offline)
PROBE_EVERY_S = 5.0       # retry a missing joystick this often
DOUBLE_CLICK_S = 0.6      # two stick presses this close: play a round now, Sun Goal or not
CELEBRATE_GRADES = ("S", "A", "B")
HARDWARE_ERRORS = (ImportError, OSError, RuntimeError, ValueError, AttributeError, NotImplementedError)

# The care controller's palette (screen.py), for the small "No joystick" banner.
_BG = (27, 21, 12)
_BAD = (232, 112, 84)


def say(msg: str) -> None:
    # "\r\n" on a terminal: KeyboardInput may hold it in raw mode, where "\n" does not return the carriage.
    print(f"[rhythm] {msg}", end="\r\n" if sys.stdout.isatty() else "\n", flush=True)


# ---- small adapters -------------------------------------------------------------------

class TftButtons:
    """The Mini PiTFT's two buttons, GPIO 23 (top) and 24 (bottom), active low (as in jarvis_care.py)."""

    def __init__(self):
        import board
        import digitalio
        self.pins = []
        for p in (board.D23, board.D24):
            b = digitalio.DigitalInOut(p)
            b.switch_to_input(pull=digitalio.Pull.UP)
            self.pins.append(b)

    def read(self) -> list[bool]:
        try:
            return [not b.value for b in self.pins]
        except (OSError, RuntimeError):
            return [False, False]


class NoButtons:
    def read(self) -> list[bool]:
        return [False, False]


class NoInput:
    """No stick at all: nothing ever fires."""
    def poll(self) -> list[InputEvent]:
        return []

    def held(self):
        return None

    def close(self) -> None:
        pass


class LineInput:
    """--fake when stdin is not a terminal (a pipe, a test): one line at a time.
    w/a/s/d = up/left/down/right, space or an empty line = the stick's button, q = quit."""

    KEYS = {"w": Direction.UP, "a": Direction.LEFT, "s": Direction.DOWN, "d": Direction.RIGHT}

    def __init__(self, stream=None, clock=time.monotonic):
        self.stream = stream if stream is not None else sys.stdin
        self.clock = clock
        self.quit = False
        self._q: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            for line in self.stream:
                content = line.rstrip("\r\n")
                if not content.strip():          # an empty line (or only spaces) = one press
                    self._q.put(InputEvent(self.clock(), None))
                    continue
                for ch in content.lower():
                    if ch in self.KEYS:
                        self._q.put(InputEvent(self.clock(), self.KEYS[ch]))
                    elif ch == " ":
                        self._q.put(InputEvent(self.clock(), None))
                    elif ch == "q":
                        self.quit = True
                        self._q.put(InputEvent(self.clock(), None))
        except (OSError, ValueError):
            pass

    def poll(self) -> list[InputEvent]:
        out = []
        while True:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                return out

    def held(self):
        return None

    def close(self) -> None:
        pass


DANCE_PORT = 8767         # the Sunflower listens here (UDP) to move with the round


class DanceLink:
    """Tells the Sunflower about the round as it plays, so its head, leaves, face and
    speaker go with the beat: one small UDP datagram per event, never waited for (a lost
    one only skips a nod). Times go as wall-clock seconds: both Pis keep NTP time."""

    def __init__(self, host: str | None, port: int = DANCE_PORT, clock=time.monotonic):
        import socket
        self.addr = (host, port) if host else None
        self.clock = clock
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if host else None
        self.sent = 0

    def __call__(self, kind: str, **info) -> None:
        if self.sock is None:
            return
        msg = {"ev": kind, **info}
        if "t0" in msg:                  # the game's clock -> wall clock
            msg["t0"] = time.time() + (msg["t0"] - self.clock())
        try:
            self.sock.sendto(json.dumps(msg).encode(), self.addr)
            self.sent += 1
        except OSError:
            pass


def start_state_poller(client, inbox: queue.Queue, stop: threading.Event, every_s: float) -> threading.Thread:
    """The only thing the poller does is ask and enqueue; the main loop decides."""
    def loop():
        while not stop.is_set():
            try:
                s = client.state()
            except Exception as e:  # noqa: BLE001 - state() should never raise; if it does, the poller must live on
                say(f"flower poll failed ({type(e).__name__}: {e}); treating the flower as offline")
                s = None
            inbox.put(("state", s))
            stop.wait(every_s)
    t = threading.Thread(target=loop, name="flower-poller", daemon=True)
    t.start()
    return t


def _no_joystick_banner(img) -> None:
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.load_default(12)
    except TypeError:                      # Pillow < 10.1
        f = ImageFont.load_default()
    w, h = img.size
    d.rectangle((0, h - 18, w, h), fill=_BG)
    text = "No joystick"
    tw = d.textlength(text, font=f)
    d.text(((w - tw) / 2, h - 16), text, font=f, fill=_BAD)


# ---- the program ----------------------------------------------------------------------

class JarvisRhythm:
    """Idle screen, Unlock, Replay and Forced Rounds. Everything it touches is passed in,
    so tests drive it with fakes; main() wires up the real hardware.

    input_factory() -> InputSource or None builds the stick (retried while missing);
    auto=True plays rounds with AutoPlayInput (demos, tests) while the stick still
    drives the idle screen."""

    def __init__(self, *, client, unlock, screen, music, chart, wav_path, clock,
                 input_factory=None, auto: bool = False, buttons=None, celebrate: bool = True,
                 play=None, show_result_s: float = 4.0, goal: float = SUN_GOAL_MIN, dance=None,
                 animate: bool = False, ip: str | None = None, ip_lookup=None):
        if play is None:
            from dlight_rhythm.game import play_round as play
        self.client, self.unlock, self.screen, self.music = client, unlock, screen, music
        self.chart, self.wav_path, self.clock = chart, wav_path, clock
        self.input_factory = input_factory
        self.auto = auto
        self.buttons = buttons or NoButtons()
        self.celebrate_on = celebrate
        self.play = play
        self.show_result_s = show_result_s
        self.goal = goal
        self.animate, self.ip = animate, ip
        self.ip_lookup = ip_lookup       # () -> address or None; asked again until it answers
        self.dance = dance               # DanceLink: the Sunflower moves with the round
        self._next_ip_try = -math.inf
        self._t0 = clock.now()

        self.inbox: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.quit = False
        self.inp = None
        self._next_probe = 0.0
        self._stick_warned = False
        self._unlock_wait_said = False
        self._top_was = True             # a button held at start does not count as a press
        self._press_at = None            # the last stick press on the idle screen (double-click)
        self.last_state: dict | None = None   # last good /api/state answer
        self.online = False
        self.busy = False
        self.rounds: list[tuple[str, object]] = []   # (kind, Result), for tests and logs
        self.celebrations: list[threading.Thread] = []
        self._last_draw = -math.inf
        self._last_view = None
        self._ensure_input(force=True)

    # ---- inputs -----------------------------------------------------------------------
    def _ensure_input(self, force: bool = False) -> None:
        if self.inp is not None and getattr(self.inp, "lost", False):
            say("joystick lost; will look for it again")
            self._close_input()
        if self.inp is not None or self.input_factory is None:
            return
        now = self.clock.now()
        if not force and now < self._next_probe:
            return
        self._next_probe = now + PROBE_EVERY_S
        try:
            self.inp = self.input_factory()
        except HARDWARE_ERRORS as e:
            self.inp = None
            if not self._stick_warned:
                say(f"joystick not available ({type(e).__name__}: {e})")
        if self.inp is None and not self._stick_warned:
            say("no joystick: the idle screen says so; Unlock waits for a stick" +
                ("" if self.auto else " (or use --auto)"))
            self._stick_warned = True
        elif self.inp is not None and self._stick_warned:
            say("joystick found")
            self._stick_warned = False
            self._last_view = None

    def _close_input(self) -> None:
        if self.inp is not None:
            try:
                self.inp.close()
            except (OSError, RuntimeError):
                pass
        self.inp = None

    @property
    def has_stick(self) -> bool:
        return self.inp is not None

    def can_play(self) -> bool:
        return self.auto or self.has_stick

    def stick_ok(self) -> bool:
        """The stick answers right now: present, not lost, and its last read worked. An Unlock
        is spent once per day, so it waits for this; a stick pulled a moment ago has a few
        failed reads before it counts as lost."""
        if self.auto:
            return True
        self._ensure_input()
        inp = self.inp
        return inp is not None and not getattr(inp, "lost", False) and not getattr(inp, "failures", 0)

    def _top_pressed(self) -> bool:
        """Edge of the Mini PiTFT's top button."""
        now = bool(self.buttons.read()[0])
        hit = now and not self._top_was
        self._top_was = now
        return hit

    # ---- what happens -----------------------------------------------------------------
    def today(self) -> str:
        if self.last_state:
            return self.last_state["today"]
        return dt.date.today().isoformat()

    def replay_allowed(self) -> bool:
        """The last good state reached the Sun Goal (it is the current `today` as far as we know)."""
        return bool(self.last_state) and self.last_state["today_sun"] >= self.goal

    def on_state(self, s: dict | None) -> str | None:
        """One /api/state answer (None = offline). Returns "unlock" if it started a round."""
        if s is None:
            self.online = False
            return None
        self.online, self.last_state = True, s
        if not self.unlock.should_unlock(s["today"], s["today_sun"], self.goal):
            return None
        if self.busy:
            return None                  # cannot happen in one thread; the state is seen again in 3 s
        if not self.stick_ok():
            if not self._unlock_wait_said:
                say("Sun Goal reached, but the joystick is not answering: the Unlock waits for it")
                self._unlock_wait_said = True
            return None                  # not marked: the Unlock waits until a stick is back
        self._unlock_wait_said = False
        say(f"Unlock: {s['today_sun']:.0f} sun minutes on {s['today']}")
        self.unlock.mark_unlocked(s["today"])
        self.play_round("unlock")
        return "unlock"

    def on_press(self, now: float) -> str | None:
        """One stick press on the idle screen. A second press within DOUBLE_CLICK_S plays a
        round right away, even before the Sun Goal; a single press is a Replay as before."""
        prev, self._press_at = self._press_at, now
        if prev is not None and now - prev <= DOUBLE_CLICK_S:
            self._press_at = None
            if self.busy or not self.can_play():
                return None
            say("double-click: playing a round now")
            self.play_round("forced")
            return "forced"
        return self.on_button()

    def on_button(self) -> str | None:
        if self.busy or not self.replay_allowed() or not self.can_play():
            if not self.replay_allowed():
                say("stick pressed: the Sun Goal is not reached yet today")
            return None
        self.play_round("replay")
        return "replay"

    def play_round(self, kind: str):
        """Plays one round on this thread. Never two at once."""
        if self.busy:
            say(f"{kind} round ignored: a round is already playing")
            return None
        self.busy = True
        try:
            if self.auto:
                from dlight_rhythm.inputs import AutoPlayInput
                inp = AutoPlayInput(self.chart, self.clock, None)   # play_round sets start_time
            else:
                inp = self.inp or NoInput()
            say(f"{kind} round: {self.chart.title!r}")
            self._top_was = True
            try:
                kw = {"on_event": self.dance} if self.dance is not None else {}
                result = self.play(self.chart, self.wav_path, self.music, inp, self.screen, self.clock,
                                   show_result_s=self.show_result_s, should_abort=self._should_abort, **kw)
            except (OSError, RuntimeError) as e:
                say(f"{kind} round stopped: {e}")
                return None
            finally:
                if self.auto:
                    inp.close()
                try:
                    self.music.stop()
                except (OSError, RuntimeError):
                    pass
            if self.inp is not None and self.inp is not inp:
                self.inp.poll()          # presses made during an autoplayed round do not start a Replay
            self.rounds.append((kind, result))
            self.unlock.record_round(self.today(), kind, result)
            say(f"{kind} round done: {json.dumps(result.to_dict())}")
            pushes = getattr(self.screen, "pushes", 0)
            if pushes:
                say(f"TFT so far: {pushes} frames pushed, {self.screen.mean_push_s * 1000:.1f} ms each "
                    f"on average, slowest {self.screen.push_s_max * 1000:.1f} ms")
            if self.celebrate_on and result.grade in CELEBRATE_GRADES and not result.aborted:
                self._celebrate()
            return result
        finally:
            self.busy = False
            self._last_view = None       # the idle screen is drawn again at once

    def play_forced(self):
        """--force: one Forced Round, but only if somebody can play it (a stick, or --auto)."""
        if not self.can_play():
            say("Forced Round skipped: no joystick (plug it in, or use --auto / --fake)")
            return None
        return self.play_round("forced")

    def _should_abort(self) -> bool:
        if self.stop.is_set():
            return True
        if self._top_pressed():
            say("top button: stopping the round and quitting")
            self.quit = True
            return True
        return False

    def _celebrate(self) -> None:
        def ask():
            if self.client.celebrate():
                say("asked the Sunflower to celebrate")
        t = threading.Thread(target=ask, name="celebrate", daemon=True)
        t.start()
        self.celebrations.append(t)

    # ---- the idle loop ----------------------------------------------------------------
    def should_quit(self) -> bool:
        return self.quit or self.stop.is_set() or bool(self.inp is not None and getattr(self.inp, "quit", False))

    def step(self) -> None:
        """One idle-loop iteration: queue, stick, buttons, screen."""
        while not self.should_quit():
            try:
                kind, data = self.inbox.get_nowait()
            except queue.Empty:
                break
            if kind == "state":
                self.on_state(data)
        if self.should_quit():
            return
        if self._top_pressed():
            say("top button: quitting")
            self.quit = True
            return
        self._ensure_input()
        if self.inp is not None:
            events = self.inp.poll()
            if self.should_quit():
                return
            for ev in events:
                if ev.direction is None and ev.pressed and self.on_press(time.monotonic()):
                    break                        # a round played: later presses were old
        self.draw_idle()

    def draw_idle(self, force: bool = False) -> None:
        now = self.clock.now()
        if not force and now - self._last_draw < 1.0 / (IDLE_ANIM_FPS if self.animate else IDLE_DRAW_FPS):
            return
        s = self.last_state
        view = (None if s is None else round(s["today_sun"], 1), self.replay_allowed(), self.online,
                self.has_stick or self.auto)
        if not force and not self.animate and view == self._last_view:
            return
        from dlight_rhythm import render
        img = render.new_image(self.screen.width, self.screen.height)
        notice = None if self.has_stick else "No joystick"
        extra = {}
        if self.animate:
            extra["t"] = now - self._t0
        if self.ip is None and self.ip_lookup is not None and now >= self._next_ip_try:
            self._next_ip_try = now + 5.0     # at boot the Wi-Fi comes up after we start
            self.ip = self.ip_lookup()
            if self.ip:
                say(f"this Pi's address: {self.ip} (on the idle screen for {IP_SHOW_S} s after start)")
        if self.ip and (now - self._t0 < IP_SHOW_S or not self.online):
            extra["ip"] = self.ip
        try:
            render.draw_idle(img, view[0], self.goal, view[1], self.online, notice=notice, **extra)
        except TypeError:                # a renderer without the notice keyword
            render.draw_idle(img, view[0], self.goal, view[1], self.online)
            if notice:
                _no_joystick_banner(img)
        try:
            self.screen.show(img)
        except (OSError, RuntimeError) as e:
            say(f"screen error: {e}")
        self._last_view, self._last_draw = view, now

    def run(self) -> None:
        while not self.should_quit():
            self.step()
            self.clock.sleep(1.0 / IDLE_HZ)

    def close(self) -> None:
        self.stop.set()
        for t in self.celebrations:
            t.join(timeout=1.0)
        for close in (self.music.stop, self._close_input, self.screen.close):
            try:
                close()
            except (OSError, RuntimeError):
                pass


# ---- wiring -----------------------------------------------------------------------------

def _warn_competitors() -> None:
    """The boot screen and the care controller both drive the TFT/stick; say so if they run."""
    if shutil.which("systemctl"):
        try:
            if subprocess.run(["systemctl", "is-active", "--quiet", "piscreen.service"],
                              timeout=3).returncode == 0:
                say("piscreen.service is running and will fight over the TFT: "
                    "sudo systemctl stop piscreen.service")
        except (OSError, subprocess.SubprocessError):
            pass
    if shutil.which("pgrep"):
        try:
            if subprocess.run(["pgrep", "-f", "jarvis_care.py"], capture_output=True, timeout=3).returncode == 0:
                say("jarvis_care.py is running and wants the same screen and stick; stop it first")
        except (OSError, subprocess.SubprocessError):
            pass


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default=os.environ.get("DLIGHT_WEB_URL", "http://127.0.0.1:8000"),
                    help="the web flower on the Sunflower's Pi (default: $DLIGHT_WEB_URL or %(default)s)")
    ap.add_argument("--state", default="~/dlight_rhythm/state.json",
                    help="per-day Unlock record (default %(default)s)")
    ap.add_argument("--force", action="store_true", help="play one Forced Round at start")
    ap.add_argument("--fake", action="store_true",
                    help="no hardware: keyboard (or stdin lines) + terminal picture")
    ap.add_argument("--auto", action="store_true",
                    help="rounds play themselves perfectly (demos, tests); the stick still starts Replays")
    ap.add_argument("--rotation", type=int, choices=(0, 180), default=0, help="turn the TFT picture round")
    ap.add_argument("--invert-x", action="store_true", help="joystick: swap left and right")
    ap.add_argument("--invert-y", action="store_true", help="joystick: swap up and down")
    ap.add_argument("--no-audio", action="store_true", help="no music")
    ap.add_argument("--no-anim", action="store_true", help="a still idle screen (no swaying flower)")
    ap.add_argument("--no-dance", action="store_true", help="do not tell the Sunflower to move with the beat")
    ap.add_argument("--no-celebrate", action="store_true", help="never ask the Sunflower to celebrate")
    ap.add_argument("--poll-s", type=float, default=3.0, help="seconds between /api/state polls (default 3)")
    return ap


def _fake_screen():
    from dlight_rhythm import screens
    if sys.stdout.isatty():
        return screens.TerminalScreen()
    say("stdout is not a terminal: frames are discarded")
    return screens.NullScreen()


def _real_screen(rotation: int):
    from dlight_rhythm import screens
    try:
        return screens.TftScreen(rotation=rotation)
    except HARDWARE_ERRORS as e:
        say(f"Mini PiTFT not available ({type(e).__name__}: {e}); using the terminal instead")
        return _fake_screen()


def _fake_input_factory():
    def make():
        if sys.stdin.isatty():
            from dlight_rhythm.inputs import KeyboardInput
            return KeyboardInput()
        say("stdin is not a terminal: reading lines (w/a/s/d, empty line = press, q = quit)")
        return LineInput()
    return make


def _stick_factory(invert_x: bool, invert_y: bool):
    def make():
        import board
        from dlight_rhythm.inputs import JoystickInput, probe_joystick
        i2c = board.I2C()
        if not probe_joystick(i2c):
            return None
        return JoystickInput(i2c, invert_x=invert_x, invert_y=invert_y)
    return make


def my_address(url: str) -> str | None:
    """This Pi's address on the network that reaches the flower (no packet is sent)."""
    import socket
    from urllib.parse import urlparse
    host = urlparse(url).hostname or "10.255.255.255"
    if host in ("127.0.0.1", "localhost"):
        host = "10.255.255.255"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
            so.connect((host, 9))
            ip = so.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") or ip == "0.0.0.0" else ip


def _on_sigterm(signum, frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code or 0)
    if args.poll_s <= 0:
        say("--poll-s must be > 0")
        return 2

    from dlight_rhythm.audio import make_player
    from dlight_rhythm.game import MonotonicClock
    from dlight_rhythm.song import cached_song

    if not args.fake:
        _warn_competitors()
    try:
        wav_path, chart = cached_song()
    except (OSError, ValueError) as e:
        say(f"cannot build the song: {e}")
        return 1
    clock = MonotonicClock()
    screen = _fake_screen() if args.fake else _real_screen(args.rotation)
    buttons = NoButtons()
    if not args.fake:
        try:
            buttons = TftButtons()
        except HARDWARE_ERRORS as e:
            say(f"TFT buttons not available ({type(e).__name__}: {e}); Ctrl-C quits")
    app = JarvisRhythm(
        client=FlowerClient(args.url), unlock=UnlockState(args.state), screen=screen,
        music=make_player(no_audio=args.no_audio), chart=chart, wav_path=wav_path, clock=clock,
        input_factory=_fake_input_factory() if args.fake else _stick_factory(args.invert_x, args.invert_y),
        auto=args.auto, buttons=buttons, celebrate=not args.no_celebrate,
        animate=not args.no_anim, ip_lookup=lambda: my_address(args.url),
        dance=None if args.no_dance else DanceLink(urlparse(args.url).hostname, clock=clock.now))

    signal.signal(signal.SIGTERM, _on_sigterm)
    say(f"web flower at {app.client.base}; Unlock at {SUN_GOAL_MIN} sun minutes; "
        f"state in {app.unlock.path}")
    try:
        start_state_poller(app.client, app.inbox, app.stop, args.poll_s)
        app.draw_idle(force=True)
        if args.force:
            app.play_forced()
        app.run()
    except KeyboardInterrupt:
        say("stopping")
    finally:
        app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
