"""song.py: deterministic chiptune + Chart (CONTRACT.md "song.py")."""

import io
import os
import tempfile
import time
import unittest
import wave

import rhythm_testutil as U
from dlight_rhythm import chart as chart_mod
from dlight_rhythm import song
from dlight_rhythm.contract import MIN_NOTE_GAP_S, Direction

EPS = 1e-9


class BuildSongTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = time.monotonic()
        cls.wav, cls.chart = song.build_song(7)
        cls.build_s = time.monotonic() - t

    def test_deterministic(self):
        wav2, chart2 = song.build_song(7)
        self.assertEqual(wav2, self.wav)
        self.assertEqual(chart2, self.chart)

    def test_default_seed_is_7(self):
        wav2, chart2 = song.build_song()
        self.assertEqual(chart2, self.chart)
        self.assertEqual(wav2, self.wav)

    def test_same_pitch_sides_alternate_over_the_whole_chart(self):
        """Review T3: `flip` is shared, so LEFT/RIGHT alternate across the chart, not per run.
        The pivot's four quick A5s are therefore UP, RIGHT, LEFT, RIGHT."""
        sides = [n.direction for n in self.chart.notes if n.direction in (Direction.LEFT, Direction.RIGHT)]
        self.assertGreater(len(sides), 4)
        for i, d in enumerate(sides):
            self.assertEqual(d, Direction.LEFT if i % 2 == 0 else Direction.RIGHT, f"side note {i}")
        pivot = [n.direction for n in self.chart.notes if 31.8 <= n.t <= 32.51]
        self.assertEqual(pivot, [Direction.UP, Direction.RIGHT, Direction.LEFT, Direction.RIGHT])

    def test_wav_format(self):
        with wave.open(io.BytesIO(self.wav)) as w:
            self.assertEqual(w.getnchannels(), 1)
            self.assertEqual(w.getsampwidth(), 2)
            self.assertEqual(w.getframerate(), 22050)
            seconds = w.getnframes() / w.getframerate()
        self.assertGreaterEqual(seconds, 45.0)
        self.assertLessEqual(seconds, 60.0)
        # The chart's duration is the song's length.
        self.assertAlmostEqual(seconds, self.chart.duration_s, delta=0.5)

    def test_wav_not_silent(self):
        with wave.open(io.BytesIO(self.wav)) as w:
            frames = w.readframes(w.getnframes())
        self.assertGreater(len(set(frames[: 22050 * 2 * 10])), 10)

    def test_duration_and_bpm(self):
        self.assertGreaterEqual(self.chart.duration_s, 45.0)
        self.assertLessEqual(self.chart.duration_s, 60.0)
        self.assertGreaterEqual(self.chart.bpm, 120.0)
        self.assertLessEqual(self.chart.bpm, 150.0)
        self.assertTrue(self.chart.title)

    def test_note_count(self):
        self.assertGreaterEqual(len(self.chart.notes), 60)
        self.assertLessEqual(len(self.chart.notes), 110)

    def test_sorted_with_min_gap(self):
        ts = [n.t for n in self.chart.notes]
        self.assertEqual(ts, sorted(ts))
        gaps = [b - a for a, b in zip(ts, ts[1:])]
        self.assertGreaterEqual(min(gaps), MIN_NOTE_GAP_S - EPS)

    def test_all_four_directions(self):
        self.assertEqual({n.direction for n in self.chart.notes}, set(Direction))

    def test_notes_inside_song(self):
        for n in self.chart.notes:
            self.assertGreaterEqual(n.t + self.chart.audio_offset_s, 0.0)
            self.assertLessEqual(n.t, self.chart.duration_s)

    def test_two_bar_intro_without_notes(self):
        bar_s = 4 * 60.0 / self.chart.bpm   # 4/4 assumed
        self.assertGreaterEqual(self.chart.notes[0].t, 2 * bar_s - 0.01)

    def test_chart_validates(self):
        chart_mod.validate(self.chart)
        self.assertEqual(chart_mod.from_json(chart_mod.to_json(self.chart)), self.chart)

    def test_build_is_fast_enough(self):
        # Contract: aim < 2 s on a Mac, must be < 10 s on a Pi 5. Allow a slow CI Mac.
        self.assertLess(self.build_s, 10.0)


class CachedSongTest(unittest.TestCase):
    def test_writes_once_and_reuses(self):
        d = U.make_tmpdir(self)
        path, chart = song.cached_song(d)
        self.assertTrue(os.path.isfile(path))
        self.assertTrue(os.path.abspath(path).startswith(os.path.abspath(d)))
        with wave.open(path) as w:
            self.assertEqual(w.getframerate(), 22050)
        _, built = song.build_song(7)
        self.assertEqual(chart, built)
        mtime = os.stat(path).st_mtime_ns
        t = time.monotonic()
        path2, chart2 = song.cached_song(d)
        self.assertEqual(path2, path)
        self.assertEqual(chart2, chart)
        self.assertEqual(os.stat(path).st_mtime_ns, mtime, "cached WAV was rewritten")
        self.assertLess(time.monotonic() - t, 10.0)

    def test_unwritable_cache_falls_back_to_temp(self):
        d = U.make_tmpdir(self)
        blocker = os.path.join(d, "not_a_dir")
        with open(blocker, "w") as f:
            f.write("x")
        fake_tmp = os.path.join(d, "systemtmp")
        os.mkdir(fake_tmp)
        old = tempfile.tempdir
        tempfile.tempdir = fake_tmp
        try:
            path, chart = song.cached_song(os.path.join(blocker, "cache"))
        finally:
            tempfile.tempdir = old
        self.assertTrue(os.path.isfile(path))
        self.assertGreater(len(chart.notes), 0)


if __name__ == "__main__":
    unittest.main()
