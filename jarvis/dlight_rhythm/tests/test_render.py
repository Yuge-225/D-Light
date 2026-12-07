"""render.py and screens.py: drawing never raises and keeps the image size (135x240, 240x135, 128x64)."""

import io
import os
import time
import unittest
from contextlib import redirect_stdout

import rhythm_testutil as U
from dlight_rhythm import render, screens
from dlight_rhythm.contract import (
    GOOD_WINDOW_S, LEAD_IN_S, Direction, FrameState, Note, Result, Screen, Verdict,
)

SIZES = ((135, 240), (240, 135), (128, 64))


def colours(img):
    return len(set(img.getdata()))


class RenderTest(unittest.TestCase):
    def test_lanes(self):
        self.assertEqual(render.LANES, (Direction.LEFT, Direction.DOWN, Direction.UP, Direction.RIGHT))

    def test_new_image(self):
        img = render.new_image()
        self.assertEqual(img.size, (135, 240))
        self.assertEqual(img.mode, "RGB")
        for w, h in SIZES:
            img = render.new_image(w, h)
            self.assertEqual(img.size, (w, h))
            self.assertEqual(img.mode, "RGB")
            self.assertEqual(colours(img), 1, "a new image is plain background")

    def frame_states(self):
        t = 10.0
        notes = [Note(t - GOOD_WINDOW_S, Direction.LEFT), Note(t, Direction.DOWN),
                 Note(t + 0.4, Direction.UP), Note(t + 0.9, Direction.RIGHT), Note(t + LEAD_IN_S, Direction.LEFT)]
        yield FrameState(song_t=0.0)
        yield FrameState(song_t=t, visible=notes, held=Direction.UP, score=12345, combo=7, progress=0.5)
        for v in Verdict:
            yield FrameState(song_t=t, visible=notes[:2], last_verdict=v, last_verdict_age_s=0.1,
                             held=Direction.LEFT, score=50, combo=4, progress=0.25)
        yield FrameState(song_t=t, visible=notes, last_verdict=Verdict.MISS, last_verdict_age_s=2.0,
                         score=999999, combo=999, progress=1.0)
        yield FrameState(song_t=60.0, progress=1.0)

    def test_draw_frame_all_sizes(self):
        for w, h in SIZES:
            for i, s in enumerate(self.frame_states()):
                with self.subTest(size=(w, h), state=i):
                    img = render.new_image(w, h)
                    self.assertIsNone(render.draw_frame(img, s))
                    self.assertEqual(img.size, (w, h))
                    self.assertEqual(img.mode, "RGB")
                    self.assertGreater(colours(img), 1, "frame drew nothing")

    def test_note_changes_the_frame(self):
        empty, with_note = render.new_image(), render.new_image()
        render.draw_frame(empty, FrameState(song_t=5.0))
        render.draw_frame(with_note, FrameState(song_t=5.0, visible=[Note(5.8, Direction.UP)]))
        self.assertNotEqual(list(empty.getdata()), list(with_note.getdata()))

    def test_held_changes_the_frame(self):
        a, b = render.new_image(), render.new_image()
        render.draw_frame(a, FrameState(song_t=5.0))
        render.draw_frame(b, FrameState(song_t=5.0, held=Direction.RIGHT))
        self.assertNotEqual(list(a.getdata()), list(b.getdata()))

    def test_draw_idle_all_sizes(self):
        cases = [
            dict(today_sun=None, goal=30, unlocked_today=False, online=False),
            dict(today_sun=0, goal=30, unlocked_today=False, online=True),
            dict(today_sun=18, goal=30, unlocked_today=False, online=True),
            dict(today_sun=29.9, goal=30, unlocked_today=False, online=True),
            dict(today_sun=30, goal=30, unlocked_today=True, online=True),
            dict(today_sun=245.5, goal=30, unlocked_today=True, online=True),
            dict(today_sun=45, goal=30, unlocked_today=True, online=False),
            dict(today_sun=float("inf"), goal=30, unlocked_today=True, online=True),   # review F3
            dict(today_sun=float("nan"), goal=30, unlocked_today=False, online=True),
        ]
        for w, h in SIZES:
            for kw in cases:
                with self.subTest(size=(w, h), **kw):
                    img = render.new_image(w, h)
                    render.draw_idle(img, kw["today_sun"], kw["goal"], kw["unlocked_today"], kw["online"])
                    self.assertEqual(img.size, (w, h))
                    self.assertGreater(colours(img), 1)

    def test_idle_non_finite_sun_shows_as_unknown(self):
        a, b = render.new_image(), render.new_image()
        render.draw_idle(a, float("inf"), 30, False, True)
        render.draw_idle(b, None, 30, False, True)
        self.assertEqual(list(a.getdata()), list(b.getdata()))

    def test_idle_differs_before_and_after_goal(self):
        a, b = render.new_image(), render.new_image()
        render.draw_idle(a, 18, 30, False, True)
        render.draw_idle(b, 35, 30, True, True)
        self.assertNotEqual(list(a.getdata()), list(b.getdata()))

    def test_idle_animation_moves_and_fits_all_sizes(self):
        """t= animates (sway, blink, ring light, sparkles); every size and state still draws."""
        for w, h in SIZES:
            for kw in (dict(today_sun=12, unlocked_today=False, online=True),
                       dict(today_sun=34, unlocked_today=True, online=True),
                       dict(today_sun=None, unlocked_today=False, online=False)):
                with self.subTest(size=(w, h), **kw):
                    frames = []
                    for t in (0.0, 0.7, 1.9, 4.25):
                        img = render.new_image(w, h)
                        render.draw_idle(img, kw["today_sun"], 30, kw["unlocked_today"], kw["online"],
                                         t=t, ip="10.0.0.7")
                        self.assertEqual(img.size, (w, h))
                        frames.append(list(img.getdata()))
                    self.assertGreater(len({tuple(f) for f in frames}), 1, "the idle screen does not move")

    def test_idle_without_t_is_the_still_picture(self):
        a, b = render.new_image(), render.new_image()
        render.draw_idle(a, 18, 30, False, True)
        render.draw_idle(b, 18, 30, False, True, t=None, ip=None)
        self.assertEqual(list(a.getdata()), list(b.getdata()))

    def test_idle_ip_line_changes_the_picture(self):
        a, b = render.new_image(), render.new_image()
        render.draw_idle(a, 18, 30, False, True)
        render.draw_idle(b, 18, 30, False, True, ip="10.56.130.16")
        self.assertNotEqual(list(a.getdata()), list(b.getdata()))

    def test_draw_countdown_all_sizes(self):
        for w, h in SIZES:
            imgs = []
            for n in (3, 2, 1):
                img = render.new_image(w, h)
                render.draw_countdown(img, n, "Sunflower Stomp, a very long song title indeed")
                self.assertEqual(img.size, (w, h))
                self.assertGreater(colours(img), 1)
                imgs.append(list(img.getdata()))
            self.assertNotEqual(imgs[0], imgs[2], "digits 3 and 1 look the same")

    def test_draw_result_all_sizes(self):
        results = [
            Result(perfect=80, good=5, miss=0, score=8250, max_score=8500, max_combo=85, grade="S"),
            Result(perfect=0, good=0, miss=85, score=0, max_score=8500, max_combo=0, grade="C"),
            Result(perfect=10, good=3, miss=2, score=1150, max_score=1500, max_combo=9, grade="B", aborted=True),
            Result(),
        ]
        for w, h in SIZES:
            for r in results:
                with self.subTest(size=(w, h), grade=r.grade):
                    img = render.new_image(w, h)
                    render.draw_result(img, r)
                    self.assertEqual(img.size, (w, h))
                    self.assertGreater(colours(img), 1)


class ScreensTest(unittest.TestCase):
    def test_null_screen_counts(self):
        s = screens.NullScreen()
        self.assertIsInstance(s, Screen)
        self.assertEqual((s.width, s.height), (135, 240))
        for _ in range(3):
            s.show(render.new_image())
        self.assertEqual(s.frames, 3)
        s.close()
        s2 = screens.NullScreen(240, 135)
        self.assertEqual((s2.width, s2.height), (240, 135))

    def test_png_screen_every_nth(self):
        d = U.make_tmpdir(self)
        s = screens.PngScreen(d, every=2)
        self.assertEqual((s.width, s.height), (135, 240))
        for _ in range(4):
            img = render.new_image()
            render.draw_countdown(img, 3, "x")
            s.show(img)
        pngs = sorted(f for f in os.listdir(d) if f.endswith(".png"))
        self.assertEqual(len(pngs), 2, "every=2 over 4 frames")
        s.close()   # may also keep the last frame
        pngs = sorted(f for f in os.listdir(d) if f.endswith(".png"))
        self.assertGreaterEqual(len(pngs), 2)
        self.assertTrue(all(f.startswith("frame_") and len(f) == len("frame_00001.png") for f in pngs), pngs)
        from PIL import Image
        with Image.open(os.path.join(d, pngs[0])) as im:
            self.assertEqual(im.size, (135, 240))


def adafruit_bytes(img):
    """What adafruit_rgb_display's image() sends without numpy (its per-pixel color565 loop)."""
    w, h = img.size
    px = bytearray(w * h * 2)
    for i in range(w):
        for j in range(h):
            r, g, b = img.getpixel((i, j))[:3]
            c = (r & 0xF8) << 8 | (g & 0xFC) << 3 | b >> 3
            px[2 * (j * w + i)] = c >> 8
            px[2 * (j * w + i) + 1] = c & 0xFF
    return bytes(px)


class SlowDisp:
    """A fake ST7789: every push takes `push_s` of real time, like an SPI transfer."""

    def __init__(self, push_s=0.06, block=True, fail=None):
        self.push_s = push_s
        self.blocks = []        # (x0, y0, x1, y1, data)
        self.images = []        # (image, rotation)
        self.fail = fail
        if not block:
            self._block = None  # a library without _block: calling it raises TypeError

    def _block(self, x0, y0, x1, y1, data=None):
        if self.fail:
            raise self.fail
        time.sleep(self.push_s)
        self.blocks.append((x0, y0, x1, y1, bytes(data)))

    def image(self, img, rotation=None):
        if self.fail:
            raise self.fail
        time.sleep(self.push_s)
        self.images.append((img.copy(), rotation))


class Backlight:
    value = True


class TftScreenTest(unittest.TestCase):
    """TftScreen with a fake display (no Blinka). Review T1/R1: a blocking show() stopped the game
    loop from reading the stick for a whole SPI push."""

    def make(self, **kw):
        disp = kw.pop("disp", None) or SlowDisp()
        bl = Backlight()
        with redirect_stdout(io.StringIO()) as out:
            s = screens.TftScreen(disp=disp, backlight=bl, **kw)
        self.addCleanup(s.close)
        return s, disp, bl, out

    def frame(self, t=1.0):
        img = render.new_image()
        render.draw_frame(img, FrameState(song_t=t, visible=[Note(t + 0.5, Direction.UP)], score=300))
        return img

    def test_show_does_not_wait_for_the_push(self):
        s, disp, _, _ = self.make()
        self.assertIsInstance(s, Screen)
        worst = 0.0
        frames = [self.frame(1.0 + i / 30) for i in range(8)]
        for img in frames:
            t = time.monotonic()
            s.show(img)
            worst = max(worst, time.monotonic() - t)
        self.assertLess(worst, 0.02, "show() waited for a 60 ms push")
        self.assertTrue(s.flush(3.0))
        self.assertGreaterEqual(len(disp.blocks), 1)
        self.assertLess(len(disp.blocks), len(frames), "frames shown during a push should be coalesced")
        self.assertEqual(disp.blocks[-1][4], adafruit_bytes(frames[-1]), "the newest frame is the one left on screen")
        self.assertGreater(s.mean_push_s, 0.05)
        self.assertGreater(s.latency_s, 0.0)

    def test_fast_push_matches_adafruit_image(self):
        for rotation in (0, 180):
            s, disp, _, _ = self.make(rotation=rotation, disp=SlowDisp(push_s=0.0))
            img = self.frame()
            s.show(img)
            self.assertTrue(s.flush(3.0))
            x0, y0, x1, y1, data = disp.blocks[-1]
            self.assertEqual((x0, y0, x1, y1), (0, 0, 134, 239))
            expected = img.rotate(rotation, expand=True) if rotation else img
            self.assertEqual(data, adafruit_bytes(expected), f"rotation {rotation}")
            self.assertEqual(disp.images, [])

    def test_pack_rgb565_random_pixels(self):
        import random
        from PIL import Image
        rnd = random.Random(5)
        img = Image.frombytes("RGB", (17, 9), bytes(rnd.randrange(256) for _ in range(17 * 9 * 3)))
        self.assertEqual(screens.pack_rgb565(img), adafruit_bytes(img))

    def test_falls_back_to_disp_image(self):
        s, disp, _, out = self.make(disp=SlowDisp(push_s=0.0, block=False))
        with redirect_stdout(out):
            s.show(self.frame())
            self.assertTrue(s.flush(3.0))
        self.assertFalse(s.fast)
        self.assertEqual(len(disp.images), 1)
        self.assertEqual(disp.images[0][1], 0)
        self.assertIn("using disp.image()", out.getvalue())

    def test_fast_off_uses_disp_image(self):
        s, disp, _, _ = self.make(disp=SlowDisp(push_s=0.0), fast=False)
        s.show(self.frame())
        self.assertTrue(s.flush(3.0))
        self.assertEqual((len(disp.images), len(disp.blocks)), (1, 0))

    def test_push_error_stops_drawing_once(self):
        s, disp, _, out = self.make(disp=SlowDisp(push_s=0.0, fail=OSError("spi gone")))
        with redirect_stdout(out):
            s.show(self.frame())
            s.flush(3.0)
            U.wait_until(lambda: s.failed, 2.0)
            s.show(self.frame())
            s.flush(1.0)
        self.assertTrue(s.failed)
        self.assertEqual(out.getvalue().count("TFT stopped working"), 1)

    def test_close_blanks_and_turns_backlight_off(self):
        s, disp, bl, _ = self.make(disp=SlowDisp(push_s=0.0))
        s.show(self.frame())
        s.close()
        self.assertFalse(bl.value)
        self.assertFalse(s._worker.is_alive())
        img, rot = disp.images[-1]
        self.assertEqual(img.getextrema(), ((0, 0), (0, 0), (0, 0)))
        before = (len(disp.blocks), len(disp.images))
        s.show(self.frame())        # after close: ignored
        time.sleep(0.05)
        self.assertEqual((len(disp.blocks), len(disp.images)), before)

    def test_env_turns_fast_path_off(self):
        old = os.environ.get("DLIGHT_RHYTHM_TFT_FAST")
        os.environ["DLIGHT_RHYTHM_TFT_FAST"] = "0"
        try:
            s, _, _, _ = self.make(disp=SlowDisp(push_s=0.0))
        finally:
            if old is None:
                os.environ.pop("DLIGHT_RHYTHM_TFT_FAST", None)
            else:
                os.environ["DLIGHT_RHYTHM_TFT_FAST"] = old
        self.assertFalse(s.fast)


if __name__ == "__main__":
    unittest.main()
