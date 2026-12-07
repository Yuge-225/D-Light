"""Short sound effects on the flower's speaker (the rhythm game's hits, combos, the end).

Made here as tiny WAV files the first time (no files to ship), played with pw-play in the
background. They never stop the voice, and a new one does not wait for the last.
"""

from __future__ import annotations

import math
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

RATE = 22050

# name: list of (frequency Hz, seconds); 0 Hz = silence
SOUNDS = {
    "perfect": [(1568, 0.05), (2093, 0.09)],               # a bright "ding-ding"
    "good": [(1047, 0.07)],                                 # a soft tick
    "miss": [(220, 0.08)],                                  # a low "bonk"
    "combo": [(1047, 0.06), (1319, 0.06), (1568, 0.06), (2093, 0.14)],   # an arpeggio up
    "fanfare": [(784, 0.1), (1047, 0.1), (1319, 0.1), (1568, 0.28)],
    "sparkle": [(2637, 0.04), (3136, 0.04), (2637, 0.04), (3520, 0.08)],  # the flashlight
    "boing": [(330, 0.05), (440, 0.05), (330, 0.08)],                     # dizzy
    "song": [(784, 0.16), (988, 0.16), (1175, 0.16), (988, 0.16), (1047, 0.24), (0, 0.08),
             (880, 0.16), (1047, 0.16), (1319, 0.24), (0, 0.08), (1175, 0.16), (1047, 0.16),
             (988, 0.16), (880, 0.16), (784, 0.32), (0, 0.1), (1568, 0.12), (1319, 0.12),
             (1568, 0.36)],                                                 # a happy sun dance
    "whistle": "WHISTLE",                                                 # made by _whistle()
    "hum": [(523, 0.16), (659, 0.16), (784, 0.24), (659, 0.12), (698, 0.16),
            (587, 0.16), (523, 0.32)],                                    # humming while it turns
}


# a jaunty little whistled tune: (start Hz, end Hz, seconds); slides make it sound whistled
WHISTLE_TUNE = [(1175, 1568, 0.16), (1568, 1568, 0.18), (0, 0, 0.05), (1397, 1319, 0.14),
                (1319, 1175, 0.14), (0, 0, 0.05), (1175, 1047, 0.12), (1319, 1568, 0.2),
                (0, 0, 0.12), (1568, 2093, 0.12), (2093, 1760, 0.32)]


def _whistle(path: Path, volume: float = 0.28):
    """A pure tone with vibrato that slides between notes: a whistle, not a beep."""
    frames, ph = bytearray(), 0.0
    for f0, f1, dur in WHISTLE_TUNE:
        n = int(RATE * dur)
        for i in range(n):
            k = i / max(1, n - 1)
            f = f0 + (f1 - f0) * k
            env = min(1.0, i / 300) * min(1.0, (n - i) / 300) if f0 else 0.0
            ph += 2 * math.pi * f * (1 + 0.012 * math.sin(2 * math.pi * 6 * i / RATE)) / RATE
            frames += struct.pack("<h", int(32767 * volume * env * math.sin(ph)))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))


def _make(path: Path, notes, volume: float = 0.35):
    frames = bytearray()
    for freq, dur in notes:
        n = int(RATE * dur)
        for i in range(n):
            env = min(1.0, i / 120) * min(1.0, (n - i) / (n * 0.6))   # quick attack, soft tail
            v = math.sin(2 * math.pi * freq * i / RATE) if freq else 0.0
            v += 0.3 * math.sin(4 * math.pi * freq * i / RATE) if freq else 0.0
            frames += struct.pack("<h", int(32767 * volume * env * v / 1.3))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(frames))


class Sfx:
    def __init__(self, sim: bool = False):
        self.sim = sim
        self.dir = Path(tempfile.gettempdir()) / "dlight_sfx"
        self.player = None if sim else shutil.which("pw-play") or shutil.which("aplay")
        self.played: list[str] = []

    def play(self, name: str):
        if name not in SOUNDS:
            return
        self.played.append(name)
        if self.sim or not self.player:
            print(f"  [sfx] {name}")
            return
        path = self.dir / f"{name}.wav"
        try:
            if not path.exists():
                self.dir.mkdir(parents=True, exist_ok=True)
                if SOUNDS[name] == "WHISTLE":
                    _whistle(path)
                else:
                    _make(path, SOUNDS[name])
            from .voice import _audio_env
            subprocess.Popen([self.player, str(path)], env=_audio_env(),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            print(f"  [sfx] {name} not played: {e}")
