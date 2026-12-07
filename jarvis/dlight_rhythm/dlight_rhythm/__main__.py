"""Mac / dev CLI for the rhythm game. Only Forced Rounds: the Unlock lives in jarvis_rhythm.py.

    python3 -m dlight_rhythm --force                          # arrow keys + terminal picture + speaker
    python3 -m dlight_rhythm --force --input auto --screen null --no-audio   # smoke test, grade S
    python3 -m dlight_rhythm --force --input auto --screen png --png-dir /tmp/x --no-audio
    python3 -m dlight_rhythm --export-chart chart.json
    python3 -m dlight_rhythm --calibrate [--input joystick]   # speaker latency -> DLIGHT_RHYTHM_LATENCY_S
    python3 -m dlight_rhythm --joystick-test                  # on jarvis: print stick edges for 20 s

Exit 0 after a round (the Result is printed as one JSON line), 2 on bad arguments, 1 if nothing could run.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import signal
import statistics
import struct
import sys
import tempfile
import time
import wave

EXIT_OK, EXIT_FAIL, EXIT_USAGE = 0, 1, 2
HARDWARE_ERRORS = (ImportError, OSError, RuntimeError, ValueError, AttributeError, NotImplementedError)

CAL_BPM = 120.0
CAL_BEATS = 16
CAL_LEAD_S = 1.0          # silence before the first click
CAL_KEEP_S = 0.20         # presses further than this from a click are ignored
JOYSTICK_TEST_S = 20.0
SAMPLE_RATE = 22_050
TIME_SCALE_ENV = "DLIGHT_RHYTHM_TIME_SCALE"   # tests only: run a round N times faster than real time


def say(msg: str, raw: bool = False) -> None:
    # raw: the terminal may be in raw mode (KeyboardInput), where "\n" alone does not return the carriage
    print(f"[rhythm] {msg}", end="\r\n" if raw else "\n", flush=True)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python3 -m dlight_rhythm",
        description="D-Light rhythm game, dev CLI. Plays a Forced Round (no Sun Goal needed).",
        epilog="On jarvis, the program with the Unlock is jarvis_rhythm.py.")
    ap.add_argument("--force", action="store_true", help="play one Forced Round now (required to play)")
    ap.add_argument("--input", choices=("keyboard", "auto", "joystick"), default="keyboard",
                    help="keyboard: arrows/WASD, q quits; auto: perfect autoplay; joystick: Qwiic stick (jarvis)")
    ap.add_argument("--screen", choices=("terminal", "png", "null", "tft"), default="terminal",
                    help="where frames go (tft = Mini PiTFT on jarvis)")
    ap.add_argument("--png-dir", metavar="DIR", help="folder for --screen png frames")
    ap.add_argument("--no-audio", action="store_true", help="no music (the round keeps the same timing)")
    ap.add_argument("--chart", metavar="FILE", help="play this Chart JSON instead of the generated song")
    ap.add_argument("--wav", metavar="FILE", help="the WAV that goes with --chart")
    ap.add_argument("--export-chart", metavar="FILE", help="write the generated Chart as JSON and exit")
    ap.add_argument("--calibrate", action="store_true",
                    help="click track: press any direction on each click; prints DLIGHT_RHYTHM_LATENCY_S")
    ap.add_argument("--joystick-test", action="store_true", help="print joystick edge events for 20 s")
    ap.add_argument("--rotation", type=int, choices=(0, 180), default=0, help="--screen tft rotation")
    ap.add_argument("--invert-x", action="store_true", help="joystick: swap left and right")
    ap.add_argument("--invert-y", action="store_true", help="joystick: swap up and down")
    return ap


# ---- adapters, each with a printed fallback -----------------------------------------------

def make_screen(kind: str, png_dir: str | None, rotation: int = 0):
    from . import screens
    if kind == "tft":
        try:
            return screens.TftScreen(rotation=rotation)
        except HARDWARE_ERRORS as e:
            say(f"Mini PiTFT not available ({e}); using the terminal instead")
            kind = "terminal"
    if kind == "png":
        out = png_dir or os.path.join(tempfile.gettempdir(), "dlight_rhythm_png")
        try:
            os.makedirs(out, exist_ok=True)
            say(f"frames go to {out}")
            return screens.PngScreen(out)
        except OSError as e:
            say(f"cannot write frames to {out} ({e}); discarding frames")
            return screens.NullScreen()
    if kind == "null":
        return screens.NullScreen()
    return screens.TerminalScreen()


def make_joystick(invert_x: bool = False, invert_y: bool = False):
    """JoystickInput on board.I2C(), or None (with the reason printed)."""
    try:
        import board  # noqa: F401  (Blinka; only on the Pi)
        from .inputs import JoystickInput, probe_joystick
        i2c = board.I2C()
        if not probe_joystick(i2c):
            say("no Qwiic joystick answers at 0x20 (check the cable)")
            return None
        return JoystickInput(i2c, invert_x=invert_x, invert_y=invert_y)
    except HARDWARE_ERRORS as e:
        say(f"joystick not available ({type(e).__name__}: {e})")
        return None


def make_input(kind: str, chart, clock, invert_x: bool = False, invert_y: bool = False):
    from . import inputs
    if kind == "joystick":
        stick = make_joystick(invert_x, invert_y)
        if stick is not None:
            return stick
        kind = "keyboard" if sys.stdin.isatty() else "auto"
        say(f"falling back to {kind} input")
    if kind == "keyboard":
        try:
            return inputs.KeyboardInput()
        except (RuntimeError, OSError) as e:
            say(f"keyboard input not available ({e}); autoplaying instead")
    # start_time is set by play_round right after the music starts; until then nothing fires.
    return inputs.AutoPlayInput(chart, clock, None)


def load_song(chart_path: str | None, wav_path: str | None):
    """(wav_path or None, Chart). Raises ValueError/OSError with a readable message."""
    if chart_path:
        from . import chart as chart_io
        ch = chart_io.load(chart_path)
        if wav_path and not os.path.exists(wav_path):
            raise OSError(f"--wav {wav_path} does not exist")
        return wav_path, ch
    from .song import cached_song
    return cached_song()


class ScaledClock:
    """A monotonic clock running `scale` times faster than real time (tests: a whole autoplayed
    round in a few seconds). Only for the round's own timing; never for a person playing."""

    def __init__(self, scale: float):
        self.scale = scale
        self._origin = time.monotonic()

    def now(self) -> float:
        return self._origin + (time.monotonic() - self._origin) * self.scale

    def sleep(self, s: float) -> None:
        if s > 0:
            time.sleep(s / self.scale)

    def from_monotonic(self, t: float) -> float:
        """A time.monotonic() value on this clock."""
        return self._origin + (t - self._origin) * self.scale


class ScaledMusic:
    """A MusicPlayer whose start() answers on a ScaledClock (players answer in time.monotonic())."""

    def __init__(self, player, clock: ScaledClock):
        self.player, self.clock = player, clock

    def start(self, wav_path: str) -> float:
        return self.clock.from_monotonic(self.player.start(wav_path))

    def stop(self) -> None:
        self.player.stop()

    def is_playing(self) -> bool:
        return self.player.is_playing()


def make_clock():
    """MonotonicClock, or a ScaledClock when DLIGHT_RHYTHM_TIME_SCALE (tests) asks for one."""
    from .game import MonotonicClock
    raw = os.environ.get(TIME_SCALE_ENV, "").strip()
    if raw:
        try:
            scale = float(raw)
        except ValueError:
            scale = 0.0
        if 1.0 < scale <= 100.0:
            say(f"{TIME_SCALE_ENV}={scale:g}: the round runs {scale:g}x faster than real time (tests only)")
            return ScaledClock(scale)
        if scale != 1.0:
            say(f"ignoring {TIME_SCALE_ENV}={raw!r} (use a number from 1 to 100)")
    return MonotonicClock()


def report_screen(screen) -> None:
    """After a round on the TFT: how long its pushes took (they run beside the game loop)."""
    pushes = getattr(screen, "pushes", 0)
    if pushes:
        say(f"TFT: {pushes} frames pushed, {screen.mean_push_s * 1000:.1f} ms each on average, "
            f"slowest {screen.push_s_max * 1000:.1f} ms")


def _on_sigterm(signum, frame):
    raise KeyboardInterrupt     # unwinds through play_round's finally: music stopped, screen and input closed


def install_sigterm() -> None:
    """`kill <pid>` stops like Ctrl-C, so the player child and the screen are cleaned up.
    (KeyboardInput chains to this handler after restoring the terminal.)"""
    try:
        signal.signal(signal.SIGTERM, _on_sigterm)
    except (ValueError, OSError):    # not the main thread
        pass


# ---- modes -----------------------------------------------------------------------------

def play(args) -> int:
    from .audio import make_player
    from .game import play_round
    try:
        wav, ch = load_song(args.chart, args.wav)
    except (OSError, ValueError) as e:
        say(f"cannot load the song: {e}")
        return EXIT_USAGE if args.chart else EXIT_FAIL
    if wav is None and not args.no_audio:
        say("no --wav given: playing the chart silently")
    clock = make_clock()
    music = make_player(no_audio=args.no_audio or wav is None)
    if isinstance(clock, ScaledClock):
        music = ScaledMusic(music, clock)
    screen = make_screen(args.screen, args.png_dir, args.rotation)
    inp = make_input(args.input, ch, clock, args.invert_x, args.invert_y)
    say(f"Forced Round: {ch.title!r}, {len(ch.notes)} notes, {ch.duration_s:.0f} s")
    result = None
    try:
        result = play_round(ch, wav, music, inp, screen, clock)
    except (OSError, RuntimeError) as e:
        say(f"round stopped: {e}")
    except KeyboardInterrupt:
        say("interrupted")
    finally:
        for close in (music.stop, inp.close, screen.close):
            try:
                close()
            except (OSError, RuntimeError):
                pass
    report_screen(screen)
    if result is None:
        return EXIT_FAIL
    # One plain JSON line (no prefix), so scripts can json.loads() the last line of stdout.
    print(json.dumps(result.to_dict()), flush=True)
    return EXIT_OK


def export_chart(path: str) -> int:
    from . import chart as chart_io
    from .song import cached_song
    try:
        _, ch = cached_song()
        chart_io.save(ch, path)
    except (OSError, ValueError) as e:
        say(f"cannot export the chart: {e}")
        return EXIT_FAIL
    say(f"wrote {len(ch.notes)} notes to {path}")
    return EXIT_OK


def click_track_wav(path: str, bpm: float = CAL_BPM, beats: int = CAL_BEATS, lead_s: float = CAL_LEAD_S) -> list[float]:
    """Writes a click track; returns the song time of each click."""
    beat = 60.0 / bpm
    clicks = [lead_s + i * beat for i in range(beats)]
    n = int((clicks[-1] + beat) * SAMPLE_RATE)
    samples = [0] * n
    click_len = int(0.03 * SAMPLE_RATE)
    for i, t in enumerate(clicks):
        freq = 2000.0 if i % 4 == 0 else 1500.0
        start = int(t * SAMPLE_RATE)
        for k in range(click_len):
            if start + k < n:
                env = math.exp(-k / (0.006 * SAMPLE_RATE))
                samples[start + k] = int(20000 * env * math.sin(2 * math.pi * freq * k / SAMPLE_RATE))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(struct.pack(f"<{n}h", *samples))
    return clicks


def press_errors(press_song_times: list[float], clicks: list[float], keep_s: float = CAL_KEEP_S) -> list[float]:
    """Error (press - nearest click) of every press within keep_s of a click, one per click."""
    errs: dict[int, float] = {}
    for t in press_song_times:
        i = min(range(len(clicks)), key=lambda k: abs(t - clicks[k]))
        e = t - clicks[i]
        if abs(e) <= keep_s and i not in errs:
            errs[i] = e
    return [errs[i] for i in sorted(errs)]


def calibrate(args) -> int:
    from .audio import make_player
    from .game import MonotonicClock
    path = os.path.join(tempfile.gettempdir(), "dlight_rhythm_click.wav")
    try:
        clicks = click_track_wav(path)
    except OSError as e:
        say(f"cannot write the click track: {e}")
        return EXIT_FAIL
    clock = MonotonicClock()
    music = make_player(no_audio=args.no_audio)
    if type(music).__name__ == "NullMusic":
        say("no audio player: calibration needs the speaker, the result will be meaningless")
    if args.input == "joystick":
        inp = make_joystick(args.invert_x, args.invert_y)
    else:
        from .inputs import KeyboardInput
        try:
            inp = KeyboardInput()
        except (RuntimeError, OSError) as e:
            say(f"keyboard input not available ({e})")
            inp = None
    if inp is None:
        say("calibration needs a real input: run it in a terminal, or with --input joystick")
        return EXIT_FAIL
    say(f"{CAL_BEATS} clicks at {CAL_BPM:.0f} BPM after {CAL_LEAD_S:.0f} s: push any direction on each click.",
        raw=args.input != "joystick")
    presses = []
    try:
        t0 = music.start(path)
        end = t0 + clicks[-1] + 1.0
        while clock.now() < end and not getattr(inp, "quit", False):
            for ev in inp.poll():
                if ev.direction is not None:
                    presses.append(ev.t - t0)
            clock.sleep(0.005)
    except KeyboardInterrupt:
        pass
    finally:
        music.stop()
        inp.close()
    errs = press_errors(presses, clicks)
    if len(errs) < 4:
        say(f"only {len(errs)} presses near a click; try again")
        return EXIT_FAIL
    med = statistics.median(errs)
    current = getattr(music, "latency_s", None)
    if current is None:
        current = float(os.environ.get("DLIGHT_RHYTHM_LATENCY_S", "0") or 0)
    say(f"{len(errs)} presses, median {med * 1000:+.0f} ms ({'late' if med > 0 else 'early'}), "
        f"spread {statistics.pstdev(errs) * 1000:.0f} ms; current latency {current:.3f} s")
    say(f"use: export DLIGHT_RHYTHM_LATENCY_S={max(0.0, current + med):.3f}")
    return EXIT_OK


def joystick_test(args) -> int:
    stick = make_joystick(args.invert_x, args.invert_y)
    if stick is None:
        return EXIT_FAIL
    say(f"joystick test for {JOYSTICK_TEST_S:.0f} s: push each way and press. Ctrl-C stops.")
    start = time.monotonic()
    try:
        while time.monotonic() - start < JOYSTICK_TEST_S:
            for ev in stick.poll():
                what = "button" if ev.direction is None else ev.direction.value
                say(f"{ev.t - start:6.2f} s  {what}")
            if getattr(stick, "lost", False):
                say("joystick lost (20 failed reads in a row)")
                return EXIT_FAIL
            time.sleep(0.01)
    except KeyboardInterrupt:
        pass
    finally:
        stick.close()
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:          # argparse: --help -> 0, bad arguments -> 2
        return int(e.code or 0)
    if args.wav and not args.chart:
        say("--wav needs --chart (the generated song brings its own WAV)")
        return EXIT_USAGE
    install_sigterm()
    if args.export_chart:
        return export_chart(args.export_chart)
    if args.calibrate:
        return calibrate(args)
    if args.joystick_test:
        return joystick_test(args)
    if not args.force:
        ap.print_usage()
        say("nothing to do: add --force to play a Forced Round "
            "(or --export-chart, --calibrate, --joystick-test). --help lists everything.")
        return EXIT_USAGE
    return play(args)


if __name__ == "__main__":
    sys.exit(main())
