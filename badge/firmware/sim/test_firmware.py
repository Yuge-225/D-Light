"""Checks of the badge firmware on fake hardware (see fake_badge.py).

    python3 test_firmware.py

These run the real code.py. They show the logic holds together; they do not
show that the real board behaves the same (buttons, screen, sleep, sensor).
"""

import struct
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "dock"))

import badge_dock  # noqa: E402
from fake_badge import BOOT_S, Badge  # noqa: E402

D1, D2 = 0, 1
DEMO_SCREEN = {"joy": ["DEMO", "JOY", "dock me", "hold key", "= cancel"],
               "sunny": ["DEMO", "SUNNY", "dock me", "hold key", "= cancel"],
               "dark": ["DEMO", "DARK", "dock me", "hold key", "= cancel"]}


def new_badge(**kw):
    b = Badge(**kw)
    b.t0 = b.clock
    return b


def connect(b, at):
    b.at(at, lambda b: setattr(b, "serial_connected", True))


def disconnect(b, at):
    b.at(at, lambda b: setattr(b, "serial_connected", False))


def type_at(b, at, text):
    b.at(at, lambda b: b.type(text + "\r\n"))


def stored(b):
    return [ln for ln in b.lines() if ln.startswith("stored #")]


def events(b):
    return [ln for ln in b.lines() if ln.startswith("EVT ")]


def demo_in_sleep_memory(b):
    magic, _, _, _, demo, until = struct.unpack_from("<BIIIBI", b.sleep_memory, 0)
    return magic, demo, until


class FirmwareCase(unittest.TestCase):
    def check_clean(self, b):
        """No test may leave a pin claimed at sleep, or a screen or sensor error."""
        bad = [ln for ln in b.lines()
               if "pin alarm" in ln or "screen error" in ln or "sensor error" in ln or ln.startswith("ERR uv")]
        self.assertEqual(bad, [])


class Logging(FirmwareCase):
    def test_one_record_a_minute_and_a_dark_screen(self):
        b = new_badge()
        b.run(seconds=305)
        self.assertEqual(len(stored(b)), 6)  # at 0, 60, ... 300 s
        self.assertIn("(after reset)", stored(b)[0])
        self.assertEqual([s for _, s in b.screens], [None])  # switched off at start, never lit
        self.assertEqual(b.boots, 6)  # a real deep sleep between samples
        self.assertEqual(events(b), [])
        self.check_clean(b)

    def test_out_in_the_sun_the_badge_soaks_and_keeps_logging(self):
        b = new_badge()
        b.lux = lambda t: 10000.0 if t < b.t0 + 200 else 50.0   # sun for 200 s, then indoors
        b.run(seconds=300)
        soaking = [(t, s) for t, s in b.screens if s and s[0] == "Soaking up"]
        self.assertTrue(soaking, b.screens)
        self.assertGreaterEqual(len(stored(b)), 5)            # records kept their schedule
        after = [s for t, s in b.screens if s and t > b.t0 + 200]
        self.assertTrue(after and after[0][0] == "D-Light", after)   # back to today's screen
        self.check_clean(b)

    def test_dump_still_parses_with_the_bridge(self):
        b = new_badge()
        b.lux = lambda t: 2400.0
        connect(b, b.t0 + 130)
        type_at(b, b.t0 + 200, "DUMP")
        b.run(seconds=210)
        dump = [ln for ln in b.lines()
                if ln.startswith(("BEGIN", "END")) or ln[:1].isdigit() or ln.startswith("seq,")]
        header, records = badge_dock.parse_dump(dump)
        self.assertEqual(len(records), 4)
        self.assertEqual(records[-1]["lux"], 2400.0)
        self.assertEqual(header["interval_s"], "60")
        self.check_clean(b)


class Buttons(FirmwareCase):
    def test_short_press_shows_status_for_8_s(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 90, hold=0.4)
        b.run(seconds=150)
        lit = [(t - b.t0, s) for t, s in b.screens if s]
        self.assertEqual(len(lit), 1)
        self.assertEqual(lit[0][1][0], "D-Light")
        off = [t - b.t0 for t, s in b.screens if s is None and t > b.t0 + 90]
        self.assertAlmostEqual(off[0] - lit[0][0], 8.0, delta=0.1)
        self.assertEqual(events(b), [])
        self.assertEqual(demo_in_sleep_memory(b)[1], 0)
        self.assertEqual(len(stored(b)), 3)  # the press took no sample and moved none
        self.check_clean(b)

    def test_the_sunflower_moves_and_a_press_flips_to_the_numbers(self):
        from fake_badge import _Bitmap
        b = new_badge()
        _Bitmap.total_writes = 0
        b.press(D1, at=b.t0 + 90, hold=0.4)        # wakes: the sunflower page
        b.press(D2, at=b.t0 + 93, hold=0.3)        # flip: the numbers
        b.press(D1, at=b.t0 + 96, hold=0.3)        # flip back
        b.run(seconds=150)
        lit = [s for t, s in b.screens if s]
        self.assertEqual(lit[0], ["D-Light", "0 min", "(pet)", "need sun"])
        self.assertEqual(lit[1][:2], ["D-Light", "bright"])
        self.assertEqual(lit[2][2], "(pet)")
        on = [t - b.t0 for t, s in b.screens if s][0]
        off = [t - b.t0 for t, s in b.screens if s is None and t > b.t0 + 90][0]
        self.assertAlmostEqual(off - 96, 8.0, delta=0.6)   # each press keeps it on 8 s more
        self.assertGreater(_Bitmap.total_writes, 200)     # the sunflower was animated
        self.assertEqual(events(b), [])                    # short presses set no demo day
        self.check_clean(b)

    def test_long_press_d1_asks_for_sunny_and_stays_awake(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 90, hold=3.5)
        b.run(seconds=280)
        self.assertEqual(events(b), ["EVT demo=sunny"])
        when = [t - b.t0 for t, ln in b.out if ln.startswith("EVT")][0]
        self.assertAlmostEqual(when - 90, BOOT_S + 1.5, delta=0.1)  # 2 s less the 0.5 s credit
        self.assertEqual(b.screen, DEMO_SCREEN["sunny"])
        self.assertEqual(demo_in_sleep_memory(b)[:2], (0xD2, 1))
        self.assertEqual(b.boots, 3)  # 0 s, 60 s, the press; awake since then
        self.assertEqual(len(stored(b)), 5)  # 0, 60, 120, 180, 240: logging went on while awake
        self.check_clean(b)

    def test_long_press_d2_asks_for_dark(self):
        b = new_badge()
        b.press(D2, at=b.t0 + 70, hold=4.0)
        b.run(seconds=100)
        self.assertEqual(events(b), ["EVT demo=dark"])
        self.assertEqual(b.screen, DEMO_SCREEN["dark"])
        self.check_clean(b)

    def test_holding_on_gives_one_toggle_only(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 70, hold=20.0)
        b.run(seconds=110)
        self.assertEqual(events(b), ["EVT demo=sunny"])
        self.check_clean(b)

    def test_same_button_again_cancels_and_the_badge_sleeps_again(self):
        b = new_badge()
        b.press(D2, at=b.t0 + 70, hold=3.5)
        b.press(D2, at=b.t0 + 90, hold=2.5)
        b.run(seconds=200)
        self.assertEqual(events(b), ["EVT demo=dark", "EVT demo=-"])
        self.assertIn(["DEMO", "OFF"], [s for _, s in b.screens])
        self.assertIsNone(b.screen)
        self.assertEqual(demo_in_sleep_memory(b)[1], 0)
        self.assertGreaterEqual(b.boots, 4)  # deep sleep again after the cancel
        self.check_clean(b)

    def test_other_button_switches_the_day(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 70, hold=3.5)
        b.press(D2, at=b.t0 + 90, hold=2.5)
        b.run(seconds=110)
        self.assertEqual(events(b), ["EVT demo=sunny", "EVT demo=dark"])
        self.assertEqual(b.screen, DEMO_SCREEN["dark"])
        self.check_clean(b)

    def test_both_buttons_together_ask_for_joy_once(self):
        for lag in (0.0, 0.15, 0.6):  # the second finger lands a little later
            b = new_badge()
            b.press(D1, at=b.t0 + 70, hold=5.0)
            b.press(D2, at=b.t0 + 70 + lag, hold=5.0)
            b.run(seconds=100)
            self.assertEqual(events(b), ["EVT demo=joy"], lag)
            self.assertEqual(b.screen, DEMO_SCREEN["joy"])
            self.assertEqual(demo_in_sleep_memory(b)[:2], (0xD2, 3))
            self.check_clean(b)

    def test_both_again_cancels_joy_and_one_button_switches_from_it(self):
        b = new_badge()
        for at in (70, 80, 105):
            b.press(D1, at=b.t0 + at, hold=3.5)
            b.press(D2, at=b.t0 + at, hold=3.5)
        b.press(D2, at=b.t0 + 95, hold=3.5)
        b.press(D1, at=b.t0 + 115, hold=2.5)
        b.run(seconds=125)
        self.assertEqual(events(b), ["EVT demo=joy", "EVT demo=-", "EVT demo=dark", "EVT demo=joy", "EVT demo=sunny"])
        self.check_clean(b)

    def test_joy_while_docked_and_over_serial(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        b.press(D2, at=b.t0 + 70, hold=2.6)
        b.press(D1, at=b.t0 + 70.1, hold=2.6)
        type_at(b, b.t0 + 80, "DEMO DONE")
        type_at(b, b.t0 + 81, "DEMO JOY")
        type_at(b, b.t0 + 82, "STATUS")
        b.run(seconds=85)
        self.assertEqual(events(b), ["EVT demo=joy"])
        self.assertIn("OK demo=joy", b.lines())
        last = [ln for ln in b.lines() if ln.startswith("OK records=")][-1]
        self.assertEqual(badge_dock.parse_status(last)["demo"], "joy")
        self.check_clean(b)

    def test_status_screen_says_demo_while_a_day_is_set(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 70, hold=3.5)
        connect(b, b.t0 + 80)
        type_at(b, b.t0 + 85, "SCREEN")
        b.run(seconds=90)
        self.assertEqual(b.screen[0], "DEMO SUNNY")
        self.check_clean(b)

    def test_after_a_simulated_sleep_a_tap_is_short_and_a_hold_is_long(self):
        # On USB power without a terminal CircuitPython only pretends to sleep,
        # and time.monotonic() does not restart.
        b = new_badge()
        b.usb_connected = True
        b.press(D1, at=b.t0 + 70, hold=0.4)
        b.press(D1, at=b.t0 + 90, hold=2.6)
        after_tap = []
        b.at(b.t0 + 85, lambda b: after_tap.append((events(b), b.fake_sleeps)))
        b.run(seconds=100)
        self.assertEqual(after_tap[0][0], [])
        self.assertGreater(after_tap[0][1], 0)
        self.assertEqual(events(b), ["EVT demo=sunny"])
        self.check_clean(b)

    def test_tap_just_under_the_limit_is_short_from_real_sleep(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 70, hold=BOOT_S + 1.3)
        b.run(seconds=100)
        self.assertEqual(events(b), [])
        self.check_clean(b)


class DemoDay(FirmwareCase):
    def test_not_docked_within_10_minutes_it_is_dropped(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 70, hold=3.5)
        at_600 = []
        b.at(b.t0 + 600, lambda b: at_600.append((b.screen, b.boots)))
        b.run(seconds=800)
        self.assertEqual(at_600[0][0], DEMO_SCREEN["sunny"])
        self.assertIsNone(b.screen)
        self.assertEqual(demo_in_sleep_memory(b)[1], 0)
        self.assertGreater(b.boots, at_600[0][1])  # sleeping between samples again
        self.assertEqual(len(stored(b)), 14)  # 0 .. 780 s, none missed
        self.check_clean(b)

    def test_reset_drops_it(self):
        b = new_badge()
        b.press(D1, at=b.t0 + 70, hold=3.5)
        b.run(seconds=100)
        b.power_cycle()
        b.run(seconds=30)
        self.assertIsNone(b.screen)
        self.assertEqual(demo_in_sleep_memory(b)[1], 0)
        self.check_clean(b)

    def test_sleep_memory_from_the_older_firmware_is_ignored(self):
        b = new_badge()
        b.sleep_memory[0:13] = struct.pack("<BIII", 0xD1, int(b.t0) + 60, 3, 7)
        b.sleep_memory[13:18] = b"\x02\xff\xff\xff\xff"  # would read as "dark, never expires"
        b.run(seconds=70)
        self.assertEqual(demo_in_sleep_memory(b)[:2], (0xD2, 0))
        self.assertIsNone(b.screen)
        self.check_clean(b)

    def test_dock_reads_the_day_and_done_clears_it(self):
        b = new_badge()
        b.press(D2, at=b.t0 + 70, hold=3.5)
        connect(b, b.t0 + 100)  # snapped onto the cable
        type_at(b, b.t0 + 100.5, "STATUS")
        type_at(b, b.t0 + 101, "DEMO DONE")
        type_at(b, b.t0 + 101.5, "STATUS")
        disconnect(b, b.t0 + 110)
        b.run(seconds=140)
        status = [ln for ln in b.lines() if ln.startswith("OK records=")]
        self.assertEqual(len(status), 2)
        self.assertEqual(badge_dock.parse_status(status[0][3:])["demo"], "dark")
        when = [t - b.t0 for t, ln in b.out if ln.startswith("OK records=")][0]
        self.assertLess(when - 100.5, 0.2)  # awake: answered at once, not at the next minute
        self.assertIn("OK demo=-", b.lines())
        self.assertEqual(badge_dock.parse_status(status[1][3:])["demo"], "-")
        self.assertIsNone(b.screen)
        self.assertEqual(demo_in_sleep_memory(b)[1], 0)
        self.check_clean(b)

    def test_serial_commands_set_and_clear_it(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        for i, cmd in enumerate(["DEMO", "DEMO SUNNY", "DEMO", "demo dark", "DEMO OFF", "DEMO MOON", "DEMO SUNNY NOW"]):
            type_at(b, b.t0 + 70 + i, cmd)
        b.run(seconds=80)
        replies = [ln for ln in b.lines() if "demo" in ln.lower() and ln.startswith(("OK demo", "ERR"))]
        self.assertEqual(replies[:5], ["OK demo=-", "OK demo=sunny", "OK demo=sunny", "OK demo=dark", "OK demo=-"])
        self.assertTrue(replies[5].startswith("ERR use DEMO"))
        self.assertTrue(replies[6].startswith("ERR use DEMO"))
        self.assertEqual(b.screen[2], "(pet)")  # on the cable the sunflower stays on (was: dark)
        self.check_clean(b)

    def test_goal_from_the_sunflower_shows_today_against_the_promise(self):
        b = new_badge()
        b.lux = lambda t: 10000.0                 # full sun all the time: every record counts in full
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 250, "GOAL 30 2")       # promise 30 min; 2 minutes since midnight
        b.press(D1, at=b.t0 + 255, hold=0.4)
        type_at(b, b.t0 + 280, "GOAL 0 0")
        type_at(b, b.t0 + 281, "GOAL 30 99999")
        b.run(seconds=290)
        replies = [ln for ln in b.lines() if ln.startswith(("OK goal", "ERR use GOAL"))]
        self.assertTrue(replies[0].startswith("OK goal=30 "), replies)
        self.assertTrue(replies[0].endswith("today_bright=2"), replies)
        self.assertTrue(replies[1].startswith("OK goal=0 "), replies)
        self.assertTrue(replies[2].startswith("ERR use GOAL"), replies)
        lit = [s for t, s in b.screens if s and t > b.t0 + 250]
        self.assertEqual(lit[0], ["D-Light", "2/30 min", "(pet)", "need sun"])
        self.assertEqual(struct.unpack_from("<BHI", b.sleep_memory, 64)[:2], (0x6F, 0))
        self.check_clean(b)

    def test_on_the_cable_the_sunflower_stays_on_and_goes_dark_off_it(self):
        from fake_badge import _Bitmap
        b = new_badge()
        connect(b, b.t0 + 5)
        disconnect(b, b.t0 + 120)
        _Bitmap.total_writes = 0
        b.run(seconds=200)
        lit = [(t - b.t0, s) for t, s in b.screens if s]
        self.assertTrue(lit and lit[0][1][2] == "(pet)" and lit[0][0] < 70)
        dark = [t - b.t0 for t, s in b.screens if s is None and t > b.t0 + 100]
        self.assertTrue(dark and dark[0] < 125)            # dark again once off the cable
        self.assertGreater(_Bitmap.total_writes, 150)      # it kept moving while docked
        self.check_clean(b)

    def test_sending_plays_while_the_console_still_answers(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 70, "SENDING 20 480 65")
        type_at(b, b.t0 + 75, "STATUS")
        type_at(b, b.t0 + 92, "SYNCED 480 65")
        b.run(seconds=110)
        self.assertIn("OK sending 20 s records=480 minutes=65", b.lines())
        answered = [t - b.t0 for t, ln in b.out if ln.startswith("OK records=")]
        self.assertTrue(answered and answered[0] < 80, answered)       # not blocked by the animation
        shown = [s for t, s in b.screens if s]
        self.assertIn(["Sending", "0/65 min", "(pet)", "to the flower"], shown)
        self.assertTrue(any(s[0] == "Sent!" for s in shown))
        self.assertEqual(shown[-1][0], "D-Light")                       # back to rest afterwards
        self.check_clean(b)

    def test_simdump_sends_a_generated_day_the_bridge_can_read(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 70, "SIMDUMP SUNNY 900")        # 15:00: 07:00..14:59 = 480 records
        type_at(b, b.t0 + 80, "SIMDUMP MOON 900")
        type_at(b, b.t0 + 81, "SYNCED 480 70")
        b.run(seconds=95)
        lines = b.lines()
        start = next(i for i, ln in enumerate(lines) if ln.startswith("BEGIN ") and "sim=sunny" in ln)
        end = next(i for i, ln in enumerate(lines) if i > start and ln.startswith("END "))
        header, records = badge_dock.parse_dump(lines[start:end + 1])
        self.assertEqual(len(records), 480)
        self.assertEqual(int(header["next_seq"]), 480)     # last record is "now"
        bright = sum(1 for r in records if r["lux"] >= 1000)
        self.assertTrue(60 <= bright <= 90, bright)
        self.assertTrue(any(ln.startswith("OK simdump sunny count=480") for ln in lines))
        self.assertTrue(any(ln.startswith("ERR use SIMDUMP") for ln in lines))
        self.assertTrue(any(ln.startswith("OK synced records=480") for ln in lines))
        self.assertIn(["Sent!", "70 min sun", "(pet)", "to the flower"], [s for t, s in b.screens])
        self.assertFalse([ln for ln in lines if ln.startswith("stored #") and "sim" in ln])
        self.check_clean(b)

    def test_the_badge_glows_gold_while_it_feeds_the_flower(self):
        """DUMP, SIMDUMP and the SYNCED animation light the NeoPixel gold (powered); after
        each it is dark and its power is cut, so it never stays lit or drains the battery."""
        b = new_badge()
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 70, "DUMP")
        type_at(b, b.t0 + 75, "SIMDUMP SUNNY 900")
        type_at(b, b.t0 + 80, "SYNCED 480 70")
        b.run(seconds=95)
        lit = [(t, grb, on) for t, grb, on in b.glow if any(grb)]
        self.assertTrue(lit, "never glowed")
        self.assertTrue(all(on for _, _, on in lit), "lit without NeoPixel power")
        self.assertTrue(all(g < r and bl == 0 for _, (g, r, bl), _ in lit), "not gold")
        for when in (70, 75, 80):              # each command lit it
            self.assertTrue(any(b.t0 + when <= t < b.t0 + when + 5 for t, _, _ in lit), when)
        pulses = {grb for t, grb, _ in lit if t >= b.t0 + 80}
        self.assertGreater(len(pulses), 2, "SYNCED should pulse")
        self.assertEqual(b.glow[-1][1], (0, 0, 0))
        self.assertFalse(b.neopixel_power_on(), "NeoPixel power left on")
        self.check_clean(b)

    def test_long_press_while_docked_is_announced(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        b.press(D1, at=b.t0 + 70, hold=2.5)
        type_at(b, b.t0 + 75, "STATUS")
        b.run(seconds=85)
        self.assertEqual(events(b), ["EVT demo=sunny"])
        when = [t - b.t0 for t, ln in b.out if ln.startswith("EVT")][0]
        self.assertAlmostEqual(when - 70, 2.0, delta=0.15)  # awake, so the 2 s are exact
        self.assertEqual(b.screen, DEMO_SCREEN["sunny"])
        self.check_clean(b)


class UvWatch(FirmwareCase):
    def uv_lines(self, b, start=0.0, end=1e9):
        return [(t - b.t0, int(ln[3:])) for t, ln in b.out
                if ln.startswith("UV ") and start <= t - b.t0 < end]

    def lux_lines(self, b, start=0.0, end=1e9):
        return [(t - b.t0, int(ln[4:])) for t, ln in b.out
                if ln.startswith("LUX ") and start <= t - b.t0 < end]

    def test_watch_prints_lux_three_times_then_uv(self):
        b = new_badge()
        b.uv = lambda t: 900 if b.t0 + 80 <= t < b.t0 + 83 else 4
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 70, "WATCH ON")
        type_at(b, b.t0 + 72, "STATUS")
        b.run(seconds=90)
        self.assertIn("OK watch=1", b.lines())
        self.assertIn("watch=1", [ln for ln in b.lines() if ln.startswith("OK records=")][0])
        # 1 line in 4 is UV, the other 3 are LUX (the fake board takes ~1.6 s per round,
        # since switching the sensor between lux and UV takes a moment)
        rate = len(self.uv_lines(b, 71, 81)) / 10
        self.assertTrue(0.45 <= rate <= 1.1, rate)
        rate = len(self.lux_lines(b, 71, 81)) / 10
        self.assertTrue(1.4 <= rate <= 3.2, rate)
        self.assertEqual({v for _, v in self.uv_lines(b, 71, 79.5)}, {4})
        self.assertEqual({v for _, v in self.uv_lines(b, 80.5, 82.9)}, {900})
        self.assertEqual({v for _, v in self.uv_lines(b, 83.5, 90)}, {4})
        self.check_clean(b)

    def test_bright_light_on_the_dock_soaks_up_then_back_to_today(self):
        b = new_badge()
        b.lux = lambda t: 20000.0 if b.t0 + 80 <= t < b.t0 + 100 else 100.0
        connect(b, b.t0 + 5)
        for at in (70, 85, 95, 105):
            type_at(b, b.t0 + at, "WATCH ON")
        b.run(seconds=115)
        soak = [t - b.t0 for t, s in b.screens if s and s[0] == "Soaking up"]
        self.assertTrue(soak and 80 <= soak[0] < 86, soak)
        rest = [t - b.t0 for t, s in b.screens if s and s[0] == "D-Light" and t - b.t0 > soak[0]]
        self.assertTrue(rest and 100 <= rest[0] < 108, rest)           # dark again: today's screen
        self.check_clean(b)

    def test_logging_goes_on_under_the_watch_and_the_watch_resumes(self):
        b = new_badge()
        b.uv = lambda t: 7
        connect(b, b.t0 + 5)
        for k in range(8):
            type_at(b, b.t0 + 70 + 10 * k, "WATCH ON")  # the bridge's keep-alive
        b.run(seconds=150)
        self.assertEqual(len(stored(b)), 3)  # 0, 60, 120 s
        self.assertIn("uvs=7", stored(b)[2])
        self.assertGreater(len(self.uv_lines(b, 122, 130)), 3)  # back after the 120 s sample
        self.check_clean(b)

    def test_watch_stops_without_a_keep_alive_and_on_off(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 70, "WATCH ON")
        type_at(b, b.t0 + 130, "WATCH ON")
        type_at(b, b.t0 + 135, "WATCH OFF")
        type_at(b, b.t0 + 140, "WATCH SOMETIMES")
        b.run(seconds=150)
        self.assertGreater(len(self.uv_lines(b, 70, 100)), 12)
        self.assertEqual(self.uv_lines(b, 101, 130), [])  # 30 s after the last WATCH ON
        self.assertGreater(len(self.uv_lines(b, 130, 135)), 1)
        self.assertEqual(self.uv_lines(b, 135.5, 150), [])
        self.assertIn("OK watch=0", b.lines())
        self.assertIn("ERR use WATCH ON or WATCH OFF", b.lines())
        self.check_clean(b)

    def test_nothing_is_printed_when_no_host_listens(self):
        b = new_badge()
        b.uv = lambda t: 5000  # a UV torch on a badge that is not docked
        b.press(D1, at=b.t0 + 70, hold=3.5)  # even awake with a demo day set
        b.run(seconds=200)
        self.assertEqual(self.uv_lines(b), [])
        self.check_clean(b)

    def test_watch_ends_when_the_host_goes(self):
        b = new_badge()
        connect(b, b.t0 + 5)
        type_at(b, b.t0 + 70, "WATCH ON")
        disconnect(b, b.t0 + 75)
        connect(b, b.t0 + 200)
        b.run(seconds=215)
        self.assertEqual(self.uv_lines(b, 75.5), [])
        self.check_clean(b)


if __name__ == "__main__":
    unittest.main(verbosity=2)
