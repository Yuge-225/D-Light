"""chart.py: validate, JSON round-trip, load/save (CONTRACT.md "chart.py")."""

import json
import os
import unittest

import rhythm_testutil as U
from dlight_rhythm import chart as chart_mod
from dlight_rhythm.contract import MIN_NOTE_GAP_S, Chart, Direction, Note


def _chart(notes, duration=10.0, offset=0.0):
    return Chart(title="t", bpm=128.0, notes=tuple(notes), duration_s=duration, audio_offset_s=offset)


class ValidateTest(unittest.TestCase):
    def test_valid_chart_passes(self):
        c = _chart([Note(0.0, Direction.UP), Note(0.5, Direction.DOWN), Note(10.0, Direction.LEFT)])
        self.assertIsNone(chart_mod.validate(c))

    def test_empty_chart_passes(self):
        chart_mod.validate(_chart([]))

    def test_unsorted_rejected(self):
        c = _chart([Note(2.0, Direction.UP), Note(1.0, Direction.DOWN)])
        with self.assertRaises(ValueError):
            chart_mod.validate(c)

    def test_gap_below_min_rejected(self):
        c = _chart([Note(1.0, Direction.UP), Note(1.0 + MIN_NOTE_GAP_S / 2, Direction.DOWN)])
        with self.assertRaises(ValueError):
            chart_mod.validate(c)

    def test_duplicate_time_rejected(self):
        c = _chart([Note(1.0, Direction.UP), Note(1.0, Direction.DOWN)])
        with self.assertRaises(ValueError):
            chart_mod.validate(c)

    def test_gap_comfortably_above_min_passes(self):
        c = _chart([Note(1.0, Direction.UP), Note(1.0 + MIN_NOTE_GAP_S + 0.01, Direction.DOWN)])
        chart_mod.validate(c)

    def test_negative_time_rejected(self):
        with self.assertRaises(ValueError):
            chart_mod.validate(_chart([Note(-0.1, Direction.UP)]))

    def test_after_duration_rejected(self):
        with self.assertRaises(ValueError):
            chart_mod.validate(_chart([Note(10.5, Direction.UP)], duration=10.0))


class JsonTest(unittest.TestCase):
    def setUp(self):
        self.c = Chart(title="Sun Dance", bpm=132.0,
                       notes=(Note(1.0, Direction.UP), Note(1.5, Direction.DOWN),
                              Note(2.25, Direction.LEFT), Note(3.0, Direction.RIGHT)),
                       duration_s=4.0, audio_offset_s=0.03)

    def test_to_json_shape(self):
        d = json.loads(chart_mod.to_json(self.c))
        for key in ("title", "bpm", "duration_s", "audio_offset_s", "notes"):
            self.assertIn(key, d)
        self.assertEqual(d["title"], "Sun Dance")
        self.assertEqual(d["notes"][0], {"t": 1.0, "d": "up"})
        self.assertEqual([n["d"] for n in d["notes"]], ["up", "down", "left", "right"])

    def test_round_trip_equal(self):
        back = chart_mod.from_json(chart_mod.to_json(self.c))
        self.assertEqual(back, self.c)
        self.assertIsInstance(back.notes, tuple)
        self.assertIsInstance(back.notes[0].direction, Direction)

    def test_from_handwritten_json(self):
        text = json.dumps({"title": "x", "bpm": 120, "duration_s": 3, "audio_offset_s": 0,
                           "notes": [{"t": 0.5, "d": "left"}, {"t": 1, "d": "right"}]})
        c = chart_mod.from_json(text)
        self.assertEqual(c.notes, (Note(0.5, Direction.LEFT), Note(1.0, Direction.RIGHT)))
        self.assertEqual(c.duration_s, 3)

    def test_from_json_validates(self):
        text = json.dumps({"title": "x", "bpm": 120, "duration_s": 3, "audio_offset_s": 0,
                           "notes": [{"t": 2.0, "d": "up"}, {"t": 1.0, "d": "up"}]})
        with self.assertRaises(ValueError):
            chart_mod.from_json(text)

    def test_from_json_bad_direction(self):
        text = json.dumps({"title": "x", "bpm": 120, "duration_s": 3, "audio_offset_s": 0,
                           "notes": [{"t": 1.0, "d": "sideways"}]})
        with self.assertRaises(ValueError):
            chart_mod.from_json(text)

    def test_save_load_round_trip(self):
        d = U.make_tmpdir(self)
        path = os.path.join(d, "chart.json")
        chart_mod.save(self.c, path)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(chart_mod.load(path), self.c)


if __name__ == "__main__":
    unittest.main()
