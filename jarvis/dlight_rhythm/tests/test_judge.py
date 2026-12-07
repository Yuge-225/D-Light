"""judge.py: Judge, pure judging and scoring (CONTRACT.md "judge.py")."""

import unittest

import rhythm_testutil as U
from dlight_rhythm.contract import (
    GOOD_WINDOW_S, LEAD_IN_S, PERFECT_WINDOW_S, Chart, Direction, Note, Verdict,
)
from dlight_rhythm.judge import Judge

UP, DOWN, LEFT, RIGHT = Direction.UP, Direction.DOWN, Direction.LEFT, Direction.RIGHT


def zero_chart():
    """First note at song time 0.0, so press - note_time is exact at the window edges."""
    return U.simple_chart([(0.0, UP), (1.0, DOWN), (2.0, LEFT), (3.0, RIGHT)], duration_s=4.0)


class WindowTest(unittest.TestCase):
    def test_exact_hit_is_perfect(self):
        j = Judge(zero_chart())
        r = j.press(1.0, DOWN)
        self.assertEqual(r.verdict, Verdict.PERFECT)
        self.assertEqual(r.note, Note(1.0, DOWN))
        self.assertAlmostEqual(r.error_s, 0.0)

    def test_perfect_boundary_inclusive(self):
        j = Judge(zero_chart())
        r = j.press(PERFECT_WINDOW_S, UP)          # err == 0.080 exactly
        self.assertEqual(r.verdict, Verdict.PERFECT)
        self.assertAlmostEqual(r.error_s, PERFECT_WINDOW_S)

    def test_just_past_perfect_is_good(self):
        j = Judge(zero_chart())
        r = j.press(PERFECT_WINDOW_S + 0.0005, UP)
        self.assertEqual(r.verdict, Verdict.GOOD)

    def test_good_boundary_inclusive(self):
        j = Judge(zero_chart())
        r = j.press(GOOD_WINDOW_S, UP)             # err == 0.160 exactly
        self.assertIsNotNone(r)
        self.assertEqual(r.verdict, Verdict.GOOD)
        self.assertAlmostEqual(r.error_s, GOOD_WINDOW_S)

    def test_just_past_good_is_stray(self):
        j = Judge(zero_chart())
        self.assertIsNone(j.press(GOOD_WINDOW_S + 0.0005, UP))
        # The note's window has closed by now, so time alone makes it a MISS; the press adds nothing.
        j.advance(GOOD_WINDOW_S + 0.0005)
        self.assertEqual(j.result().miss, 1, "a stray press must not add a penalty")

    def test_early_side(self):
        j = Judge(zero_chart())
        r = j.press(1.0 - PERFECT_WINDOW_S + 1e-6, DOWN)
        self.assertEqual(r.verdict, Verdict.PERFECT)
        self.assertLess(r.error_s, 0.0, "error_s = press - note: early is negative")
        j = Judge(zero_chart())
        r = j.press(1.0 - GOOD_WINDOW_S + 1e-6, DOWN)
        self.assertEqual(r.verdict, Verdict.GOOD)
        j = Judge(zero_chart())
        self.assertIsNone(j.press(1.0 - GOOD_WINDOW_S - 1e-4, DOWN))

    def test_late_side_nonzero_note(self):
        j = Judge(zero_chart())
        r = j.press(2.0 + PERFECT_WINDOW_S - 1e-6, LEFT)
        self.assertEqual(r.verdict, Verdict.PERFECT)
        self.assertGreater(r.error_s, 0.0)
        j = Judge(zero_chart())
        r = j.press(2.0 + GOOD_WINDOW_S - 1e-6, LEFT)
        self.assertEqual(r.verdict, Verdict.GOOD)

    def test_wrong_direction_is_miss_with_error(self):
        j = Judge(zero_chart())
        j.press(0.0, UP)
        r = j.press(1.02, UP)
        self.assertEqual(r.verdict, Verdict.MISS)
        self.assertEqual(r.note, Note(1.0, DOWN))
        self.assertIsNotNone(r.error_s)
        self.assertAlmostEqual(r.error_s, 0.02)
        # The note is used up: the right direction now finds nothing.
        self.assertIsNone(j.press(1.03, DOWN))
        self.assertEqual(j.result().miss, 1)

    def test_stray_press_far_from_notes(self):
        j = Judge(zero_chart())
        j.press(0.0, UP)
        self.assertIsNone(j.press(0.5, LEFT))      # between notes
        res = j.result()
        self.assertEqual((res.perfect, res.good, res.miss), (1, 0, 0))
        # A stray press after the song only costs what time already cost.
        j2, j3 = Judge(zero_chart()), Judge(zero_chart())
        self.assertIsNone(j2.press(5.0, LEFT))
        j2.advance(5.0)
        j3.advance(5.0)
        self.assertEqual(j2.result(), j3.result())

    def test_earliest_unjudged_note_wins(self):
        c = U.simple_chart([(1.0, UP), (1.2, UP)], duration_s=2.0)
        j = Judge(c)
        r = j.press(1.1, UP)
        self.assertEqual(r.note, Note(1.0, UP))
        self.assertEqual(r.verdict, Verdict.GOOD)
        r2 = j.press(1.2, UP)
        self.assertEqual(r2.note, Note(1.2, UP))
        self.assertEqual(r2.verdict, Verdict.PERFECT)

    def test_each_note_judged_once(self):
        j = Judge(zero_chart())
        self.assertIsNotNone(j.press(1.0, DOWN))
        self.assertIsNone(j.press(1.01, DOWN))


class AdvanceTest(unittest.TestCase):
    def test_advance_misses_after_good_window(self):
        j = Judge(zero_chart())
        self.assertEqual(j.advance(GOOD_WINDOW_S), [], "at exactly note + GOOD the note is still live")
        misses = j.advance(GOOD_WINDOW_S + 0.001)
        self.assertEqual(len(misses), 1)
        self.assertEqual(misses[0].note, Note(0.0, UP))
        self.assertEqual(misses[0].verdict, Verdict.MISS)
        self.assertIsNone(misses[0].error_s)
        self.assertEqual(j.advance(GOOD_WINDOW_S + 0.002), [], "no double miss")
        self.assertIsNone(j.press(GOOD_WINDOW_S + 0.002, UP))

    def test_advance_many_and_done(self):
        j = Judge(zero_chart())
        self.assertFalse(j.done)
        misses = j.advance(2.5)
        self.assertEqual([m.note.t for m in misses], [0.0, 1.0, 2.0])
        self.assertFalse(j.done)
        j.press(3.0, RIGHT)
        self.assertTrue(j.done)
        res = j.result()
        self.assertEqual((res.perfect, res.good, res.miss), (1, 0, 3))

    def test_advance_skips_judged(self):
        j = Judge(zero_chart())
        j.press(0.0, UP)
        self.assertEqual(j.advance(0.5), [])

    def test_visible_window(self):
        c = U.simple_chart([(0.0, UP), (1.0, DOWN), (2.0, LEFT), (3.0, RIGHT)], duration_s=4.0)
        j = Judge(c)
        vis = j.visible(0.5)
        self.assertEqual([n.t for n in vis], [1.0, 2.0])  # 0.0 < 0.5-0.16; 3.0 > 0.5+1.6
        vis = j.visible(0.1)
        self.assertIn(Note(0.0, UP), vis)
        self.assertIn(Note(1.0, DOWN), vis)
        j.press(1.0, DOWN)
        self.assertNotIn(Note(1.0, DOWN), j.visible(0.9))
        # Upper edge: note_time == song_t + LEAD_IN_S is visible.
        self.assertIn(Note(2.0, LEFT), j.visible(2.0 - LEAD_IN_S + 1e-9))


class ScoreTest(unittest.TestCase):
    def _play(self, verdicts):
        """verdicts: string like 'PPGM' -> one note each (0.5 s apart), judged that way."""
        c = U.grid_chart(len(verdicts), start=1.0, gap=0.5)
        j = Judge(c)
        for note, v in zip(c.notes, verdicts):
            if v == "P":
                self.assertEqual(j.press(note.t, note.direction).verdict, Verdict.PERFECT)
            elif v == "G":
                self.assertEqual(j.press(note.t + 0.12, note.direction).verdict, Verdict.GOOD)
            elif v == "W":  # wrong direction
                wrong = [d for d in Direction if d != note.direction][0]
                self.assertEqual(j.press(note.t, wrong).verdict, Verdict.MISS)
            else:  # "M": let it pass
                j.advance(note.t + GOOD_WINDOW_S + 0.01)
        j.advance(c.notes[-1].t + 1.0)
        self.assertTrue(j.done)
        return j.result()

    def test_score_and_counts(self):
        r = self._play("PPGMP")
        self.assertEqual((r.perfect, r.good, r.miss), (3, 1, 1))
        self.assertEqual(r.score, 350)
        self.assertEqual(r.max_score, 500)
        self.assertAlmostEqual(r.accuracy, 0.7)

    def test_combo_reset_by_miss(self):
        r = self._play("PPMPPPGM")
        self.assertEqual(r.max_combo, 4)

    def test_combo_reset_by_wrong_direction(self):
        r = self._play("PPPWPP")
        self.assertEqual(r.max_combo, 3)

    def test_good_keeps_combo(self):
        r = self._play("PGPG")
        self.assertEqual(r.max_combo, 4)

    def test_stray_press_does_not_break_combo(self):
        c = U.grid_chart(3, start=1.0, gap=1.0)
        j = Judge(c)
        j.press(c.notes[0].t, c.notes[0].direction)
        self.assertIsNone(j.press(c.notes[0].t + 0.5, Direction.UP))
        j.press(c.notes[1].t, c.notes[1].direction)
        j.press(c.notes[2].t, c.notes[2].direction)
        self.assertEqual(j.result().max_combo, 3)

    def test_grade_thresholds(self):
        cases = [
            ("P" * 20, "S"),
            ("P" * 18 + "G" * 2, "S"),        # 0.95 exactly
            ("P" * 18 + "G" + "M", "A"),      # 0.925
            ("P" * 17 + "M" * 3, "A"),        # 0.85 exactly
            ("P" * 16 + "G" + "M" * 3, "B"),  # 0.825
            ("P" * 14 + "M" * 6, "B"),        # 0.70 exactly
            ("P" * 13 + "G" + "M" * 6, "C"),  # 0.675
            ("M" * 20, "C"),
        ]
        for verdicts, grade in cases:
            with self.subTest(verdicts=verdicts):
                r = self._play(verdicts)
                self.assertEqual(r.grade, grade, f"accuracy {r.accuracy}")

    def test_all_miss_result(self):
        r = self._play("MMMM")
        self.assertEqual(r.score, 0)
        self.assertEqual(r.max_combo, 0)
        self.assertEqual(r.accuracy, 0.0)
        self.assertFalse(r.aborted)


class AudioOffsetTest(unittest.TestCase):
    def setUp(self):
        self.c = Chart(title="o", bpm=120.0, notes=(Note(1.0, UP), Note(2.0, DOWN)),
                       duration_s=3.0, audio_offset_s=0.25)

    def test_press_uses_offset(self):
        j = Judge(self.c)
        self.assertIsNone(j.press(1.0, UP), "1.0 is 0.25 s before the shifted note")
        r = j.press(1.25, UP)
        self.assertEqual(r.verdict, Verdict.PERFECT)
        self.assertAlmostEqual(r.error_s, 0.0)

    def test_advance_uses_offset(self):
        j = Judge(self.c)
        self.assertEqual(j.advance(1.0 + GOOD_WINDOW_S + 0.01), [])
        self.assertEqual(len(j.advance(1.25 + GOOD_WINDOW_S + 0.01)), 1)

    def test_visible_uses_offset(self):
        j = Judge(self.c)
        self.assertIn(Note(1.0, UP), j.visible(1.25 + GOOD_WINDOW_S - 0.01))
        self.assertNotIn(Note(2.0, DOWN), j.visible(2.25 - LEAD_IN_S - 0.05))
        self.assertIn(Note(2.0, DOWN), j.visible(2.25 - LEAD_IN_S + 0.05))


if __name__ == "__main__":
    unittest.main()
