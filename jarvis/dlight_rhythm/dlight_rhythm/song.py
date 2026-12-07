"""The rhythm game's song: one score, rendered to a chiptune WAV and to a Chart.

"Sunny Boing Boing", 132 BPM, about 51 s:

    bars  0-1   intro      bass bounce and drums, no notes to hit
    bars  2-9   hook       C major, an eight-bar "do-do-SOL, mi-sol-LA" earworm
    bars 10-17  call/resp  a hollow square calls "sun, sun, sun-ny", a nasal scooped pulse answers;
                           ends in a drum roll on A that pivots to the new key
    bars 18-25  hook again  up a whole step (D major)
    bars 26-27  tag        the hook's first bar once more and a long high D with a crash

Pure standard library: per-note sample blocks are synthesised once with simple loops, cached
(the hook repeats, so most notes are reused), mixed into one integer buffer and written with the
wave module. Chart notes sit on lead-melody onsets; their direction follows the melody.
"""

from __future__ import annotations

import hashlib
import io
import math
import os
import random
import sys
import tempfile
import wave
from array import array
from dataclasses import dataclass

from .contract import MIN_NOTE_GAP_S, Chart, Direction, Note
from . import chart as chart_mod

SAMPLE_RATE = 22050
BPM = 132.0
TITLE = "Sunny Boing Boing"
GENERATOR_VERSION = "sunny-boing-1"
STEPS_PER_BAR = 8                      # the grid is eighth notes
STEP_S = 60.0 / BPM / 2.0              # one eighth note, about 0.227 s
TOTAL_BARS = 28
TAIL_S = 0.25                          # a little room after the last bar for the crash to ring out

# --------------------------------------------------------------------------------------------
# The score
# --------------------------------------------------------------------------------------------

_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _midi(name: str) -> int:
    """"C5" -> 72, "F#4" -> 66, "Bb4" -> 70."""
    pc = _PC[name[0]]
    rest = name[1:]
    if rest[:1] == "#":
        pc += 1
        rest = rest[1:]
    elif rest[:1] == "b":
        pc -= 1
        rest = rest[1:]
    return 12 * (int(rest) + 1) + pc


def _root_pc(chord: str) -> int:
    """Pitch class of a chord name's root: "Am" -> 9, "F#m" -> 6."""
    pc = _PC[chord[0]]
    if chord[1:2] == "#":
        pc += 1
    elif chord[1:2] == "b":
        pc -= 1
    return pc % 12


@dataclass(frozen=True)
class _LeadNote:
    step: int          # absolute eighth-note step from song start
    length: int        # in steps
    midi: int
    timbre: str        # "call" (hollow 50 % square), "resp" (nasal 12.5 % pulse with a scoop up)
    charted: bool      # becomes a Chart note


@dataclass(frozen=True)
class _Score:
    lead: tuple[_LeadNote, ...]
    bass: tuple[tuple[int, int, int], ...]     # (step, length, midi)
    drums: tuple[tuple[int, str, float], ...]  # (step, kind, volume 0..1)
    total_steps: int


# Phrases: (step within the 2-bar phrase, length in steps, note name).
_HOOK_1 = ((0, 1, "C5"), (1, 1, "C5"), (2, 2, "G5"), (4, 1, "E5"), (5, 1, "G5"), (6, 2, "A5"),
           (8, 1, "G5"), (9, 1, "E5"), (10, 1, "C5"), (11, 1, "D5"), (12, 2, "E5"), (14, 2, "C5"))
_HOOK_2 = ((0, 1, "C5"), (1, 1, "C5"), (2, 2, "G5"), (4, 1, "E5"), (5, 1, "G5"), (6, 2, "A5"),
           (8, 2, "C6"), (10, 1, "A5"), (11, 1, "G5"), (12, 1, "E5"), (13, 1, "D5"), (14, 2, "C5"))
# Chords per bar; a tuple splits the bar into two halves.
_HOOK_CHORDS = ("C", "Am", "F", ("G", "C"))

# Call and response, one bar each: (bar offset, timbre, notes, chord).
_CALL_RESPONSE = (
    (0, "call", ((0, 1, "A5"), (2, 1, "A5"), (4, 1, "A5"), (5, 1, "G5"), (6, 2, "F5")), "F"),
    (1, "resp", ((0, 1, "D5"), (1, 1, "D5"), (2, 1, "B4"), (3, 1, "D5"), (4, 2, "G5"),
                 (6, 1, "F5"), (7, 1, "D5")), "G"),
    (2, "call", ((0, 1, "G5"), (2, 1, "G5"), (4, 1, "G5"), (5, 1, "F5"), (6, 2, "E5")), "Em"),
    (3, "resp", ((0, 1, "C5"), (1, 1, "C5"), (2, 1, "A4"), (3, 1, "C5"), (4, 2, "E5"),
                 (6, 1, "D5"), (7, 1, "C5")), "Am"),
    (4, "call", ((0, 1, "A5"), (2, 1, "A5"), (4, 1, "A5"), (5, 1, "C6"), (6, 2, "A5")), "F"),
    (5, "resp", ((0, 1, "B4"), (1, 1, "B4"), (2, 1, "D5"), (3, 1, "B4"), (4, 2, "G4"),
                 (6, 2, "G4")), "G"),
    (6, "call", ((0, 1, "C5"), (1, 1, "E5"), (2, 1, "G5"), (3, 1, "C6"), (4, 2, "G5"),
                 (6, 2, "E5")), "C"),
    # The pivot: a silly four-times A over an A chord, then the hook lands a whole step up.
    (7, "resp", ((0, 1, "A4"), (1, 1, "C#5"), (2, 1, "E5"), (3, 1, "G5"), (4, 1, "A5"),
                 (5, 1, "A5"), (6, 1, "A5"), (7, 1, "A5")), "A"),
)

_TAG = ((0, 1, "C5"), (1, 1, "C5"), (2, 2, "G5"), (4, 1, "E5"), (5, 1, "G5"), (6, 2, "A5"),
        (8, 6, "C6"))

# Bar layout.
_INTRO_BARS = (0, 1)
_HOOK_BAR = 2
_CALL_BAR = 10
_HOOK2_BAR = 18
_TAG_BAR = 26
_KEY_CHANGE = 2  # semitones, for bars 18 onwards


def _build_score(seed: int) -> _Score:
    lead: list[_LeadNote] = []
    chords: dict[int, str] = {}   # half-bar index -> chord name

    def set_chord(bar: int, chord, shift: int) -> None:
        halves = chord if isinstance(chord, tuple) else (chord, chord)
        for h, name in enumerate(halves):
            chords[bar * 2 + h] = _transpose_chord(name, shift)

    def hook(bar: int, shift: int, density) -> None:
        for i, phrase in enumerate((_HOOK_1, _HOOK_2, _HOOK_1, _HOOK_2)):
            pbar = bar + 2 * i
            for s, ln, name in phrase:
                lead.append(_LeadNote((pbar * STEPS_PER_BAR) + s, ln, _midi(name) + shift, "call",
                                      density(i, s)))
            set_chord(pbar, _HOOK_CHORDS[(2 * i) % 4], shift)
            set_chord(pbar + 1, _HOOK_CHORDS[(2 * i + 1) % 4], shift)

    # Hook in C. The first pass is sparse (half-note pulses), the second on every quarter beat.
    hook(_HOOK_BAR, 0, lambda i, s: s % 4 == 0 if i < 2 else s % 2 == 0)

    # Call and response on quarter beats; the pivot bar ends in four quick A's (left-right-left-right).
    for off, timbre, notes, chord in _CALL_RESPONSE:
        bar = _CALL_BAR + off
        pivot = off == 7
        for s, ln, name in notes:
            lead.append(_LeadNote(bar * STEPS_PER_BAR + s, ln, _midi(name), timbre,
                                  s % 2 == 0 or (pivot and s >= 4)))
        set_chord(bar, chord, 0)

    # Hook up a whole step, on quarter beats; in the second half the "do-do" pickup is doubled too.
    hook(_HOOK2_BAR, _KEY_CHANGE, lambda i, s: s % 2 == 0 or (i >= 2 and s == 1))

    # Tag in D.
    for s, ln, name in _TAG:
        lead.append(_LeadNote(_TAG_BAR * STEPS_PER_BAR + s, ln, _midi(name) + _KEY_CHANGE, "call",
                              s % 2 == 0))
    set_chord(_TAG_BAR, "D", 0)
    set_chord(_TAG_BAR + 1, "D", 0)
    for bar in _INTRO_BARS:
        set_chord(bar, "C", 0)

    # Bass: triangle bounce on every eighth, root / octave / fifth / octave per half bar.
    bass: list[tuple[int, int, int]] = []
    last_step = (_TAG_BAR + 1) * STEPS_PER_BAR   # the final bar holds one long note
    for half in range(TOTAL_BARS * 2):
        step0 = half * 4
        root = 45 + (_root_pc(chords[half]) - 9) % 12          # A2 .. G#3, audible on a small speaker
        if step0 >= last_step:
            if step0 == last_step:
                bass.append((step0, 4, root))
            continue
        for k, iv in enumerate((0, 12, 7, 12)):
            bass.append((step0 + k, 1, root + iv))

    # Drums. The seed only varies a few ghost hats (and the noise); the chart never depends on it.
    rng = random.Random(seed * 7919 + 1)
    drums: list[tuple[int, str, float]] = []
    for bar in range(TOTAL_BARS):
        b = bar * STEPS_PER_BAR
        if bar == TOTAL_BARS - 1:
            drums.append((b, "kick", 1.0))
            drums.append((b, "crash", 1.0))
            continue
        for s in range(STEPS_PER_BAR):
            drums.append((b + s, "hat", 0.55 if s % 2 == 0 else 0.9))
        if bar >= 1:
            drums.append((b, "kick", 1.0))
            drums.append((b + 4, "kick", 0.9))
            drums.append((b + 2, "snare", 0.9))
            drums.append((b + 6, "snare", 0.9))
            if bar >= _CALL_BAR and rng.random() < 0.5:
                drums.append((b + 7, "kick", 0.6))       # a bouncy pickup kick, here and there
        if bar == _HOOK2_BAR - 1:                        # drum roll into the key change
            for s in (4, 5, 6, 7):
                drums.append((b + s, "snare", 0.55 + 0.12 * (s - 4)))
        if bar in (_HOOK_BAR, _CALL_BAR, _HOOK2_BAR):
            drums.append((b, "crash", 0.7))

    return _Score(tuple(lead), tuple(bass), tuple(drums), TOTAL_BARS * STEPS_PER_BAR)


def _transpose_chord(name: str, shift: int) -> str:
    if shift == 0:
        return name
    names = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
    pc = _root_pc(name)
    quality = name[2:] if name[1:2] in ("#", "b") else name[1:]
    return names[(pc + shift) % 12] + quality


# --------------------------------------------------------------------------------------------
# Score -> Chart
# --------------------------------------------------------------------------------------------

def _chart_from_score(score: _Score) -> Chart:
    notes: list[Note] = []
    prev_midi: int | None = None
    # Same pitch alternates LEFT, RIGHT, LEFT ... over the whole chart: `flip` is never reset, so a
    # run of repeated notes starts on whichever side is next (the pivot's four quick A5s chart as
    # UP, RIGHT, LEFT, RIGHT: the first A5 is higher than the E5 before it, so it is UP).
    flip = False
    last_t = -1.0
    for ln in sorted(score.lead, key=lambda n: n.step):
        if not ln.charted:
            continue
        t = round(ln.step * STEP_S, 4)
        if notes and t - last_t < MIN_NOTE_GAP_S:
            continue
        if prev_midi is None or ln.midi == prev_midi:
            d = Direction.RIGHT if flip else Direction.LEFT
            flip = not flip
        elif ln.midi > prev_midi:
            d = Direction.UP
        else:
            d = Direction.DOWN
        notes.append(Note(t, d))
        prev_midi = ln.midi
        last_t = t
    duration = round(score.total_steps * STEP_S + TAIL_S, 4)
    c = Chart(title=TITLE, bpm=BPM, notes=tuple(notes), duration_s=duration, audio_offset_s=0.0)
    chart_mod.validate(c)
    return c


# --------------------------------------------------------------------------------------------
# Synthesis
# --------------------------------------------------------------------------------------------

def _freq(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def _lead_block(midi: int, length_steps: int, timbre: str) -> list[int]:
    """A square (call) or narrow pulse with a scoop up (resp), staccato, vibrato on long notes."""
    sr = SAMPLE_RATE
    gate = 0.86 if timbre == "call" else 0.72
    n = int(length_steps * STEP_S * gate * sr)
    duty = 0.5 if timbre == "call" else 0.125
    amp = 5200.0 if timbre == "call" else 6200.0     # narrow pulses sound quieter, so push them
    f0 = _freq(midi)
    attack = int(0.003 * sr)
    release = int(0.012 * sr)
    vib_start = int(0.14 * sr)
    vib = length_steps >= 2
    scoop = int(0.045 * sr) if timbre == "resp" else 0
    out = [0] * n
    ph = 0.0
    inv_sr = 1.0 / sr
    two_pi_vib = 2.0 * math.pi * 6.0 * inv_sr
    for i in range(n):
        f = f0
        if i < scoop:
            f = f0 * 2.0 ** (-2.0 * (1.0 - i / scoop) / 12.0)
        elif vib and i > vib_start:
            f = f0 * (1.0 + 0.012 * math.sin((i - vib_start) * two_pi_vib))
        ph += f * inv_sr
        if ph >= 1.0:
            ph -= 1.0
        # A bouncy pluck: loud at the start, settles to 60 %.
        env = 0.6 + 0.4 * math.exp(-i * inv_sr / 0.07)
        if i < attack:
            env *= i / attack
        elif i > n - release:
            env *= (n - i) / release
        out[i] = int(amp * env) if ph < duty else -int(amp * env)
    return out


def _bass_block(midi: int, length_steps: int) -> list[int]:
    sr = SAMPLE_RATE
    n = int(length_steps * STEP_S * (0.62 if length_steps == 1 else 0.95) * sr)
    f = _freq(midi)
    amp = 8500.0
    release = int(0.015 * sr)
    out = [0] * n
    ph = 0.0
    inc = f / sr
    for i in range(n):
        ph += inc
        if ph >= 1.0:
            ph -= 1.0
        tri = 4.0 * ph - 1.0 if ph < 0.5 else 3.0 - 4.0 * ph
        env = 0.75 + 0.25 * math.exp(-i / (0.05 * sr))
        if i < 60:
            env *= i / 60.0
        elif i > n - release:
            env *= (n - i) / release
        out[i] = int(amp * env * tri)
    return out


def _drum_block(kind: str, rng: random.Random) -> list[int]:
    sr = SAMPLE_RATE
    if kind == "hat":
        n = int(0.045 * sr)
        out = [0] * n
        prev = 0.0
        for i in range(n):
            x = rng.uniform(-1.0, 1.0)
            hp = x - prev            # crude high-pass: a hiss, not a rumble
            prev = x
            out[i] = int(2600.0 * hp * math.exp(-i / (0.011 * sr)))
        return out
    if kind == "kick":
        n = int(0.16 * sr)
        out = [0] * n
        ph = 0.0
        for i in range(n):
            t = i / sr
            f = 55.0 + 110.0 * math.exp(-t / 0.03)
            ph += 2.0 * math.pi * f / sr
            out[i] = int(11000.0 * math.sin(ph) * math.exp(-t / 0.06))
        return out
    if kind == "snare":
        n = int(0.14 * sr)
        out = [0] * n
        ph = 0.0
        for i in range(n):
            t = i / sr
            ph += 2.0 * math.pi * 190.0 / sr
            body = 0.35 * math.sin(ph) * math.exp(-t / 0.03)
            noise = rng.uniform(-1.0, 1.0) * math.exp(-t / 0.045)
            out[i] = int(6000.0 * (body + noise))
        return out
    if kind == "crash":
        n = int(0.9 * sr)
        out = [0] * n
        prev = 0.0
        for i in range(n):
            x = rng.uniform(-1.0, 1.0)
            hp = x - 0.6 * prev
            prev = x
            out[i] = int(2400.0 * hp * math.exp(-i / (0.28 * sr)))
        return out
    raise ValueError(f"unknown drum {kind!r}")


def _add(mix: list[int], start: int, block, vol: float = 1.0) -> None:
    end = min(start + len(block), len(mix))
    if end <= start:
        return
    if vol == 1.0:
        mix[start:end] = [a + b for a, b in zip(mix[start:end], block)]
    else:
        mix[start:end] = [a + int(b * vol) for a, b in zip(mix[start:end], block)]


def _render(score: _Score, seed: int) -> bytes:
    sr = SAMPLE_RATE
    total = int((score.total_steps * STEP_S + TAIL_S) * sr)
    mix = [0] * total
    rng = random.Random(seed)

    lead_cache: dict[tuple, list[int]] = {}
    for ln in score.lead:
        key = (ln.midi, ln.length, ln.timbre)
        blk = lead_cache.get(key)
        if blk is None:
            blk = lead_cache[key] = _lead_block(ln.midi, ln.length, ln.timbre)
        _add(mix, int(round(ln.step * STEP_S * sr)), blk)

    bass_cache: dict[tuple, list[int]] = {}
    for step, length, midi in score.bass:
        key = (midi, length)
        blk = bass_cache.get(key)
        if blk is None:
            blk = bass_cache[key] = _bass_block(midi, length)
        _add(mix, int(round(step * STEP_S * sr)), blk)

    # Two takes per drum so repeated hits are not machine-identical; picked deterministically.
    drum_cache = {k: (_drum_block(k, rng), _drum_block(k, rng)) for k in ("hat", "kick", "snare", "crash")}
    for i, (step, kind, vol) in enumerate(score.drums):
        _add(mix, int(round(step * STEP_S * sr)), drum_cache[kind][i % 2], vol)

    pcm = array("h", [32767 if v > 32767 else (-32768 if v < -32768 else v) for v in mix])
    if sys.byteorder == "big":
        pcm.byteswap()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


# --------------------------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------------------------

def build_chart(seed: int = 7) -> Chart:
    """The Chart only (fast, no audio). Same as build_song(seed)[1]."""
    return _chart_from_score(_build_score(seed))


def build_song(seed: int = 7) -> tuple[bytes, Chart]:
    """Deterministic: a complete 16-bit mono 22,050 Hz WAV file as bytes, and its Chart."""
    score = _build_score(seed)
    return _render(score, seed), _chart_from_score(score)


def _cache_name(seed: int) -> str:
    h = hashlib.sha256(f"{GENERATOR_VERSION}:{seed}:{SAMPLE_RATE}".encode()).hexdigest()[:12]
    return f"dlight_song_{h}.wav"


def cached_song(cache_dir: str | None = None, seed: int = 7) -> tuple[str, Chart]:
    """Write the WAV once (named by generator version + seed) and return (wav_path, chart).

    Default folder ~/.cache/dlight_rhythm/; falls back to the system temp folder if that one
    cannot be written.
    """
    chart = build_chart(seed)
    name = _cache_name(seed)
    dirs = [cache_dir or os.path.join(os.path.expanduser("~"), ".cache", "dlight_rhythm"),
            tempfile.gettempdir()]
    for i, d in enumerate(dirs):
        path = os.path.join(d, name)
        try:
            if os.path.isfile(path) and os.path.getsize(path) > 44:
                return path, chart
            os.makedirs(d, exist_ok=True)
            data = build_song(seed)[0]
            tmp = f"{path}.{os.getpid()}.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
            return path, chart
        except OSError as e:
            if i + 1 < len(dirs):
                print(f"[rhythm] cannot write song cache in {d} ({e}); using {dirs[i + 1]}", flush=True)
            else:
                raise
    raise OSError("no writable folder for the song")  # not reached
