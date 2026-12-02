"""Text-to-speech through the USB speaker. Never blocks the main loop.

Uses Piper (natural neural voice, offline) when its model is installed, and falls
back to espeak-ng (robotic, but always there). The newest message interrupts the
one still playing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

from .. import config as C


def _audio_env() -> dict:
    env = dict(os.environ)
    # Over SSH or from a service, the audio server (PipeWire) is only found via this.
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    return env


class Voice:
    def __init__(self, sim: bool = False):
        self.sim = sim
        self.proc = None
        self.piper = None
        self._lock = threading.Lock()
        self._gen = 0                       # increases with every say(); stale threads stop
        self.wav = Path(tempfile.gettempdir()) / "dlight_voice.wav"
        if sim:
            self.available = True
            return
        self.espeak = shutil.which(C.TTS_COMMAND[0]) is not None
        if C.TTS_ENGINE == "piper" and Path(C.PIPER_MODEL).exists():
            try:
                from piper import PiperVoice
                self.piper = PiperVoice.load(str(C.PIPER_MODEL))
            except Exception as e:          # a broken install should not silence the flower
                print(f"[voice] piper failed to load ({e}); using espeak-ng")
        elif C.TTS_ENGINE == "piper":
            print(f"[voice] piper model not found at {C.PIPER_MODEL}; using espeak-ng")
        self.available = self.piper is not None or self.espeak
        if not self.available:
            print("[voice] no TTS found; falling back to screen only")
        self._set_volume()

    def _set_volume(self):
        try:
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", str(C.SPEAKER_VOLUME)],
                           env=_audio_env(), timeout=3, capture_output=True)
        except (OSError, subprocess.SubprocessError):
            pass

    def _stop_playing(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def say(self, text: str):
        print(f"  [speaker] {text}")
        if self.sim or not self.available:
            return
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._stop_playing()            # newest message wins
            if self.piper is None:
                self._play([*C.TTS_COMMAND, text])
                return
        threading.Thread(target=self._say_piper, args=(text, gen), daemon=True).start()

    def _say_piper(self, text: str, gen: int):
        tmp = self.wav.with_suffix(f".{gen}.wav")
        try:
            with wave.open(str(tmp), "wb") as w:
                self.piper.synthesize_wav(text, w)
            with self._lock:
                if gen != self._gen:        # a newer message arrived while synthesizing
                    return
                tmp.replace(self.wav)
                self._play(["pw-play", str(self.wav)])
        except Exception as e:
            print(f"[voice] piper error ({e}); using espeak-ng")
            with self._lock:
                if self.espeak and gen == self._gen:
                    self._play([*C.TTS_COMMAND, text])
        finally:
            tmp.unlink(missing_ok=True)

    def stop(self):
        """Stop what is playing and drop a line still being synthesized."""
        with self._lock:
            self._gen += 1
            self._stop_playing()

    def _play(self, cmd: list[str]):
        self.proc = subprocess.Popen(cmd, env=_audio_env(),
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @property
    def busy(self) -> bool:
        return self.proc is not None and self.proc.poll() is None
