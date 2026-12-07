"""Music players: play the song's WAV through a command-line player, or stay silent.

On jarvis (Pi 5, PipeWire) the first choice is `pw-play`, then `aplay -q`; on a Mac `afplay`.
start() returns the time.monotonic() value at which song time 0 should be heard: just after the
player process starts, plus a latency estimate (env DLIGHT_RHYTHM_LATENCY_S overrides it; the
CLI's --calibrate mode measures it).
"""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import tempfile
import time
from typing import Optional

from .contract import MusicPlayer

CANDIDATES = (["pw-play"], ["aplay", "-q"], ["afplay"])
DEFAULT_LATENCY_S = {"pw-play": 0.12, "aplay": 0.12, "afplay": 0.05}
FALLBACK_LATENCY_S = 0.10
LATENCY_ENV = "DLIGHT_RHYTHM_LATENCY_S"


def _say(msg: str) -> None:
    print(f"[rhythm] {msg}", flush=True)


def find_command() -> Optional[list[str]]:
    """The first player found on PATH, as a command list, or None."""
    for cmd in CANDIDATES:
        if shutil.which(cmd[0]):
            return list(cmd)
    return None


def _latency_for(command: list[str]) -> float:
    raw = os.environ.get(LATENCY_ENV)
    if raw is not None and raw.strip():
        try:
            return float(raw)
        except ValueError:
            _say(f"ignoring {LATENCY_ENV}={raw!r} (not a number)")
    return DEFAULT_LATENCY_S.get(os.path.basename(command[0]), FALLBACK_LATENCY_S)


class SubprocessMusic:
    """Plays a WAV with an external player process. Implements MusicPlayer; never raises."""

    def __init__(self, command: list[str] | None = None, latency_s: float | None = None):
        self.command: Optional[list[str]] = list(command) if command else find_command()
        if self.command is None:
            _say("no audio player found (pw-play, aplay, afplay); music will be silent")
        self.latency_s: float = (float(latency_s) if latency_s is not None
                                 else _latency_for(self.command) if self.command else 0.0)
        self._proc: Optional[subprocess.Popen] = None
        self._err = None               # the player's stderr (a temp file), read when it fails
        self._reported_exit = False
        atexit.register(self.stop)

    def _env(self) -> dict:
        env = dict(os.environ)
        # Under systemd or a bare SSH session PipeWire's socket is only found through this.
        if "XDG_RUNTIME_DIR" not in env and hasattr(os, "getuid"):
            env["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
        return env

    def start(self, wav_path: str) -> float:
        self.stop()
        if self.command is None:
            return time.monotonic()
        if not wav_path or not os.path.isfile(wav_path):
            _say(f"song file not found: {wav_path!r}; playing silently")
            return time.monotonic()
        try:
            self._err = tempfile.TemporaryFile()
        except OSError:
            self._err = None
        try:
            self._proc = subprocess.Popen(self.command + [wav_path], stdin=subprocess.DEVNULL,
                                          stdout=subprocess.DEVNULL,
                                          stderr=self._err if self._err is not None else subprocess.DEVNULL,
                                          env=self._env())
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            _say(f"could not start {self.command[0]} ({e}); playing silently")
            self._proc = None
            self._close_err()
            return time.monotonic()
        self._reported_exit = False
        return time.monotonic() + self.latency_s

    def _close_err(self) -> None:
        err, self._err = self._err, None
        if err is not None:
            try:
                err.close()
            except OSError:
                pass

    def _stderr_tail(self) -> str:
        """The last non-empty line the player wrote to stderr, or ""."""
        err = self._err
        if err is None:
            return ""
        try:
            err.seek(0)
            data = err.read()[-4096:]
        except (OSError, ValueError):
            return ""
        lines = [ln.strip() for ln in data.decode("utf-8", "replace").splitlines() if ln.strip()]
        return lines[-1][:200] if lines else ""

    def _report_exit(self, code: int) -> None:
        """One printed line when the player ended by itself with an error (not when we stopped it)."""
        if code == 0 or self._reported_exit:
            return
        self._reported_exit = True
        tail = self._stderr_tail()
        _say(f"{self.command[0] if self.command else 'player'} exited with code {code}"
             + (f": {tail}" if tail else "")
             + " (no sound? check the speaker, and that XDG_RUNTIME_DIR points at this user's PipeWire session)")

    def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            code = proc.poll()
            if code is None:
                proc.terminate()          # only our own child, never pkill
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=0.5)
            else:
                self._report_exit(code)   # it had already ended by itself: say so if it failed
        except Exception as e:  # noqa: BLE001 - stop() must never raise (it also runs at exit)
            try:
                _say(f"could not stop the music player cleanly ({e})")
            except Exception:  # noqa: BLE001
                pass
        finally:
            self._close_err()

    def is_playing(self) -> bool:
        proc = self._proc
        if proc is None:
            return False
        try:
            code = proc.poll()
        except Exception:  # noqa: BLE001
            return False
        if code is None:
            return True
        self._report_exit(code)
        return False


class NullMusic:
    """Silent player: start() returns now."""

    def start(self, wav_path: str) -> float:
        return time.monotonic()

    def stop(self) -> None:
        pass

    def is_playing(self) -> bool:
        return False


def make_player(no_audio: bool = False) -> MusicPlayer:
    """SubprocessMusic with the first player found, else NullMusic (and says why)."""
    if no_audio:
        _say("audio off (--no-audio)")
        return NullMusic()
    cmd = find_command()
    if cmd is None:
        _say("no audio player found (pw-play, aplay, afplay); playing silently")
        return NullMusic()
    player = SubprocessMusic(cmd)
    _say(f"audio: {' '.join(cmd)} (latency estimate {player.latency_s:.3f} s)")
    return player
