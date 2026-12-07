"""The Mac/dev CLI as a subprocess: `python3 -m dlight_rhythm --force --input auto --screen null --no-audio`.

The rounds here run with DLIGHT_RHYTHM_TIME_SCALE=10 (the whole ~55 s round in about 6 s), so the
suite stays under the contract's 30 s; the real-time run is the "Done means" command itself.
Set DLIGHT_RHYTHM_SKIP_SLOW=1 to skip the full-song round.

HOME and TMPDIR point at a temp folder so the song cache stays out of the real home folder.
"""

import json
import os
import signal
import subprocess
import sys
import time
import unittest

import rhythm_testutil as U
from dlight_rhythm import chart as chart_mod


def result_lines(stdout):
    out = []
    for ln in stdout.splitlines():
        ln = ln.strip()
        if ln.startswith("{"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and "grade" in d:
                out.append(d)
    return out


class CliTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = U.make_tmpdir(prefix="dlight_rhythm_cli_home_")
        cls.env = dict(os.environ, HOME=cls.home, TMPDIR=cls.home, PYTHONDONTWRITEBYTECODE="1")
        cls.env.pop("DLIGHT_RHYTHM_LATENCY_S", None)

    @classmethod
    def tearDownClass(cls):
        import shutil
        shutil.rmtree(cls.home, True)

    def run_cli(self, *args, timeout=120, env=None):
        return subprocess.run([sys.executable, "-m", "dlight_rhythm", *args], cwd=U.ROOT, env=env or self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)

    def fast_env(self, **extra):
        return dict(self.env, DLIGHT_RHYTHM_TIME_SCALE="10", **extra)

    def fake_player(self, script):
        """A folder with a fake `pw-play` (a sh script) to put first on PATH."""
        d = U.make_tmpdir(self)
        path = os.path.join(d, "pw-play")
        with open(path, "w") as f:
            f.write("#!/bin/sh\n" + script + "\n")
        os.chmod(path, 0o755)
        return d

    @unittest.skipIf(os.environ.get("DLIGHT_RHYTHM_SKIP_SLOW"), "plays the whole generated song (~6 s at 10x)")
    def test_autoplay_round_grade_s(self):
        t = time.monotonic()
        p = self.run_cli("--force", "--input", "auto", "--screen", "null", "--no-audio", env=self.fast_env())
        elapsed = time.monotonic() - t
        # the song is ~51 s: at 10x the round must still take ~5 s (it really ran, it did not end at once)
        self.assertGreater(elapsed, 4.0, f"round ended after {elapsed:.1f} s:\n{p.stdout[-2000:]}")
        self.assertEqual(p.returncode, 0, f"stdout:\n{p.stdout[-2000:]}\nstderr:\n{p.stderr[-2000:]}")
        results = result_lines(p.stdout)
        self.assertEqual(len(results), 1, p.stdout[-2000:])
        r = results[0]
        self.assertEqual(r["grade"], "S", r)
        self.assertFalse(r["aborted"])
        self.assertEqual(r["miss"], 0)
        self.assertGreaterEqual(r["perfect"] + r["good"], 60)
        for key in ("perfect", "good", "miss", "score", "max_score", "max_combo", "grade", "accuracy", "aborted"):
            self.assertIn(key, r)
        for ln in p.stdout.splitlines():
            if ln.strip() and not ln.strip().startswith("{"):
                self.assertTrue(ln.startswith("[rhythm]"), f"print without [rhythm] prefix: {ln!r}")

    def test_dead_player_is_reported(self):
        """Review R2/F1: pw-play that cannot reach PipeWire prints why; the round still ends."""
        bin_dir = self.fake_player("echo 'failed to connect to PipeWire' >&2; exit 1")
        chart = os.path.join(self.home, "short.json")
        wav = os.path.join(self.home, "short.wav")
        chart_mod.save(U.simple_chart([(0.5, U.Direction.UP), (1.0, U.Direction.DOWN)], duration_s=1.5), chart)
        with open(wav, "wb") as f:
            f.write(b"RIFF")
        env = self.fast_env(PATH=bin_dir + os.pathsep + self.env.get("PATH", ""))
        p = self.run_cli("--force", "--input", "auto", "--screen", "null", "--chart", chart, "--wav", wav,
                         env=env, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("pw-play exited with code 1: failed to connect to PipeWire", p.stdout)

    def test_sigterm_stops_the_music_player(self):
        """Review F2: `kill <pid>` of the CLI must not leave pw-play playing on its own."""
        pid_file = os.path.join(self.home, "player.pid")
        bin_dir = self.fake_player(f'echo $$ > "{pid_file}"; exec sleep 60')
        env = self.fast_env(PATH=bin_dir + os.pathsep + self.env.get("PATH", ""))
        proc = subprocess.Popen([sys.executable, "-m", "dlight_rhythm", "--force", "--input", "auto",
                                 "--screen", "null"], cwd=U.ROOT, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(U.wait_until(lambda: os.path.exists(pid_file) and open(pid_file).read().strip(), 30.0),
                        "the fake player never started")
        player = int(open(pid_file).read())
        self.addCleanup(self._kill_quietly, player)
        time.sleep(0.2)
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=20)
        self.assertNotEqual(proc.returncode, -signal.SIGTERM, "SIGTERM killed Python without cleanup:\n" + out)
        self.assertTrue(U.wait_until(lambda: not self._alive(player), 3.0),
                        "the music player outlived the CLI:\n" + out)

    @staticmethod
    def _alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True

    @staticmethod
    def _kill_quietly(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass

    def test_bad_arguments_exit_2(self):
        p = self.run_cli("--force", "--input", "bogus", timeout=30)
        self.assertEqual(p.returncode, 2)

    def test_without_force_does_not_play(self):
        p = self.run_cli("--input", "auto", "--screen", "null", "--no-audio", timeout=30)
        self.assertEqual(result_lines(p.stdout), [], "played a round without --force")
        self.assertTrue((p.stdout + p.stderr).strip(), "should print a short help")

    def test_export_chart(self):
        out = os.path.join(self.home, "chart.json")
        p = self.run_cli("--export-chart", out, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        c = chart_mod.load(out)
        self.assertGreaterEqual(len(c.notes), 60)


if __name__ == "__main__":
    unittest.main()
