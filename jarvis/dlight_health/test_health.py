"""jarvis health station: first-run profile, logging, undo, timeouts (no hardware, no network).

    cd jarvis/dlight_health && python3 -m unittest test_health
"""

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "web"))

import jarvis_health as J            # noqa: E402
import vitd                          # noqa: E402
from dlight_rhythm.contract import Direction   # noqa: E402

import datetime as dt                # noqa: E402

DAY = dt.date(2026, 12, 9)


class FakeClient:
    """The web API, in memory, with the real vitamin D maths."""

    def __init__(self, profile=None):
        self.profile = profile
        self.log_entries = []
        self.n = 0

    def _h(self):
        return vitd.report(DAY, {}, self.log_entries, self.profile)

    def health(self):
        return copy.deepcopy(self._h())

    def log(self, food):
        e = vitd.add_entry([], DAY, food, vitd.clean_profile(self.profile)["supplement_iu"], 1.0)
        self.n += 1
        self.log_entries.append({"id": self.n, **e})
        return self.health()

    def undo(self):
        if self.log_entries:
            self.log_entries.pop()
        return self.health()

    def set_profile(self, p):
        self.profile = vitd.clean_profile({**p, "set": True})
        return self.health()


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


class StationTest(unittest.TestCase):
    def test_first_run_asks_the_eight_questions_then_saves(self):
        c, clock = FakeClient(), Clock()
        s = J.Station(c, clock, sync=True)
        s.refresh()
        self.assertEqual(s.view, "setup")
        self.assertEqual(len(J.QUESTIONS), 8)
        s.on_event(Direction.DOWN); s.on_event(Direction.DOWN); s.on_event(Direction.DOWN)
        s.on_event(None)                            # skin: default light brown, three down -> very dark
        s.on_event(Direction.DOWN); s.on_event(None)   # exposure: forearms
        s.on_event(Direction.DOWN); s.on_event(None)   # age: 18 to 70
        s.on_event(Direction.DOWN); s.on_event(None)   # sunscreen: yes
        s.on_event(Direction.UP); s.on_event(None)     # diet: wraps to vegan
        s.on_event(None)                            # BMI: no
        s.on_event(Direction.LEFT)                  # back one question...
        s.on_event(None)                            # ...and again: BMI no
        s.on_event(None)                            # absorption: no
        s.on_event(Direction.DOWN); s.on_event(Direction.DOWN); s.on_event(None)   # 1000 IU
        self.assertEqual(s.view, "home")
        self.assertEqual(c.profile, {"skin": 6, "exposure": "forearms", "age": "under70",
                                     "supplement_iu": 1000, "sunscreen": True, "diet": "vegan",
                                     "bmi30": False, "absorption": False, "set": True})
        self.assertEqual([k for k, _, _ in s.foods()], ["mushrooms", "plant_milk", "cereal", "done"])
        clock.t += 1000
        s.tick()
        self.assertEqual(s.view, "home")

    def test_daily_checkin_sun_pill_food_undo_result(self):
        c, clock = FakeClient({"skin": 3, "set": True, "supplement_iu": 1000}), Clock()
        s = J.Station(c, clock, sync=True)
        s.refresh()
        self.assertEqual(s.view, "home")
        s.on_event(None)
        self.assertEqual(s.view, "sun")
        clock.t += 1
        s.on_event(None)
        self.assertEqual(s.view, "pill")
        s.on_event(None)                            # Yes: the pill
        self.assertEqual(s.view, "food")
        self.assertEqual(s.h["today"]["supplement_iu"], 1000)
        s.on_event(None)                            # the first food: salmon
        s.on_event(Direction.RIGHT); s.on_event(None)   # trout
        self.assertEqual(s.h["today"]["food_iu"], 570 + 645)
        self.assertEqual([k for k, _ in s.added], ["supplement", "salmon", "trout"])
        s.on_event(Direction.LEFT); s.on_event(Direction.LEFT); s.on_event(Direction.LEFT)  # Done, Undo
        self.assertEqual(s.foods()[s.sel][0], "undo")
        s.on_event(None)
        self.assertEqual(s.h["today"]["food_iu"], 570)
        s.on_event(Direction.RIGHT)
        self.assertEqual(s.foods()[s.sel][0], "done")
        s.on_event(None)
        self.assertEqual(s.view, "result")
        for t in (0.0, 0.7, 1.6, 3.0):            # every step draws, mid-animation too
            for v in ("home", "sun", "pill", "food", "result", "setup"):
                s.view = v
                s.frame(s.t0 + t)
        s.view = "pill"
        s.on_event(None)                            # pill already logged: straight on
        self.assertEqual(s.view, "food")

    def test_double_click_on_home_opens_the_profile(self):
        c, clock = FakeClient({"skin": 2, "set": True}), Clock()
        s = J.Station(c, clock, sync=True)
        s.refresh()
        s.on_event(None); clock.t += 0.2; s.on_event(None)
        self.assertEqual((s.view, s.step, s.sel), ("setup", 0, 1))   # current answer preselected
        s.on_event(Direction.LEFT)                  # back out without changing anything
        self.assertEqual(s.view, "home")
        s.on_event(None); clock.t += 1.0; s.on_event(None)          # two slow presses: the check-in
        self.assertEqual(s.view, "pill")

    def test_no_pill_and_timeout_and_offline(self):
        c, clock = FakeClient({"set": True}), Clock()
        s = J.Station(c, clock, sync=True)
        s.refresh()
        s.on_event(None); clock.t += 1; s.on_event(None)
        s.on_event(Direction.RIGHT); s.on_event(None)   # No
        self.assertEqual(s.view, "food")
        self.assertEqual(s.h["today"]["supplement_iu"], 0)
        clock.t += J.HOME_AFTER_S + 1
        s.tick()
        self.assertEqual(s.view, "home")
        s.h = None
        s.frame()


if __name__ == "__main__":
    unittest.main()
