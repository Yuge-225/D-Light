"""Text-to-speech through the USB speaker (espeak-ng). Never blocks the main loop."""

from __future__ import annotations

import os
import shutil
import subprocess

from .. import config as C


class Voice:
    def __init__(self, sim: bool = False):
        self.sim = sim
        self.proc = None
        self.available = sim or shutil.which(C.TTS_COMMAND[0]) is not None
        if not self.available:
            print(f"[voice] {C.TTS_COMMAND[0]} not found; falling back to screen only")

    def say(self, text: str):
        print(f"  [speaker] {text}")
        if self.sim or not self.available:
            return
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()     # newest message wins
        env = dict(os.environ)
        # Over SSH or from a service, the audio server (PipeWire) is only found via this.
        env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
        self.proc = subprocess.Popen(C.TTS_COMMAND + [text], env=env,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @property
    def busy(self) -> bool:
        return self.proc is not None and self.proc.poll() is None
