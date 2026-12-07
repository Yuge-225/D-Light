"""audio.py: SubprocessMusic says why when the player fails (review R2/F1), and never raises.

The "player" is a small sh script, so no sound plays and no real pw-play is needed.
"""

import io
import os
import time
import unittest
from contextlib import redirect_stdout

import rhythm_testutil as U
from dlight_rhythm import audio
from dlight_rhythm.contract import MusicPlayer

FAILS = ["sh", "-c", "echo 'pw-play: failed to connect to PipeWire' >&2; exit 1", "player"]
PLAYS = ["sh", "-c", "exec sleep 30", "player"]


class SubprocessMusicTest(unittest.TestCase):
    def setUp(self):
        self.dir = U.make_tmpdir(self)
        self.wav = os.path.join(self.dir, "song.wav")
        with open(self.wav, "wb") as f:
            f.write(b"RIFF")

    def music(self, cmd):
        m = audio.SubprocessMusic(cmd, latency_s=0.0)
        self.assertIsInstance(m, MusicPlayer)
        self.addCleanup(m.stop)
        return m

    def wait_exit(self, m):
        self.assertTrue(U.wait_until(lambda: m._proc is not None and m._proc.poll() is not None, 5.0))

    def test_dead_player_reason_printed_by_is_playing(self):
        m = self.music(FAILS)
        out = io.StringIO()
        with redirect_stdout(out):
            m.start(self.wav)
            self.wait_exit(m)
            self.assertFalse(m.is_playing())
            self.assertFalse(m.is_playing())
            m.stop()
        lines = [ln for ln in out.getvalue().splitlines() if "exited with code 1" in ln]
        self.assertEqual(len(lines), 1, out.getvalue())
        self.assertTrue(lines[0].startswith("[rhythm] "))
        self.assertIn("failed to connect to PipeWire", lines[0])

    def test_dead_player_reason_printed_by_stop(self):
        m = self.music(FAILS)
        out = io.StringIO()
        with redirect_stdout(out):
            m.start(self.wav)
            self.wait_exit(m)
            m.stop()          # nobody asked is_playing(): stop() must not drop the exit code
        self.assertIn("exited with code 1: pw-play: failed to connect to PipeWire", out.getvalue())

    def test_player_we_stop_is_not_an_error(self):
        m = self.music(PLAYS)
        out = io.StringIO()
        with redirect_stdout(out):
            m.start(self.wav)
            time.sleep(0.05)
            self.assertTrue(m.is_playing())
            m.stop()
            self.assertFalse(m.is_playing())
        self.assertNotIn("exited", out.getvalue())

    def test_player_that_finishes_fine_is_quiet(self):
        m = self.music(["sh", "-c", "exit 0", "player"])
        out = io.StringIO()
        with redirect_stdout(out):
            m.start(self.wav)
            self.wait_exit(m)
            self.assertFalse(m.is_playing())
            m.stop()
        self.assertEqual(out.getvalue(), "")

    def test_start_returns_now_plus_latency(self):
        m = audio.SubprocessMusic(PLAYS, latency_s=0.25)
        self.addCleanup(m.stop)
        t = time.monotonic()
        t0 = m.start(self.wav)
        self.assertGreaterEqual(t0 - t, 0.25)
        self.assertLess(t0 - t, 0.25 + 0.5)


if __name__ == "__main__":
    unittest.main()
