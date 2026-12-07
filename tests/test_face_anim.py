"""The animated OLED faces (sunflower/hw/face_anim.py) and Face.tick: no hardware."""

import unittest

from sunflower import config as C
from sunflower.hw import face as face_mod
from sunflower.hw.face_anim import H, MOODS, W, render


class RenderTest(unittest.TestCase):
    def test_every_mood_draws_and_moves(self):
        for mood in MOODS:
            with self.subTest(mood=mood):
                frames = {render(mood, i / 8).tobytes() for i in range(48)}
                img = render(mood, 0.3)
                self.assertEqual(img.size, (W, H))
                self.assertTrue(any(img.getdata()), "blank face")
                if mood != "blink":
                    self.assertGreater(len(frames), 1, "this face never moves")

    def test_eyes_follow_the_person(self):
        self.assertNotEqual(render("neutral", 0.5, -1.0).tobytes(), render("neutral", 0.5, 1.0).tobytes())

    def test_unknown_face_falls_back_to_neutral(self):
        self.assertEqual(render("what", 0.5, 0.0).tobytes(), render("neutral", 0.5, 0.0).tobytes())

    def test_text_stays_on_screen(self):
        """Words end at the right edge whatever Pillow's built-in font size is."""
        for mood, t in (("happy", 0.1), ("sulky", 0.1), ("eat_shut", 0.1), ("surprised", 0.1)):
            img = render(mood, t)
            self.assertTrue(any(img.getpixel((x, y)) for x in range(W - 12, W) for y in range(H)), mood)


class FakeOled:
    def __init__(self):
        self.writes = 0

    def image(self, img):
        pass

    def show(self):
        self.writes += 1


class TickTest(unittest.TestCase):
    def face(self):
        f = face_mod.Face(sim=True)
        f.sim, f.oled = False, FakeOled()
        return f

    def test_tick_writes_only_when_the_picture_changes(self):
        f = self.face()
        f.show("neutral")
        f.shown_at = 0.0
        start = f.oled.writes
        for i in range(1, 40):             # 0.2 s steps: the first 0.14 s blink is already over
            f.tick(1.0 + i * 0.02, None)   # 0.78 s at 50 Hz: only the magic eye's slow spin
        self.assertLess(f.oled.writes - start, 40 * C.FACE_FPS / 50 + 2)

    def test_tick_is_rate_limited_and_skips_other_screens(self):
        f = self.face()
        f.show("happy")
        f.shown_at = 0.0
        n = f.oled.writes
        for i in range(100):
            f.tick(10 + i * 0.01, None)   # 1 s at 100 Hz
        self.assertLessEqual(f.oled.writes - n, C.FACE_FPS + 1)
        f.current = "card"
        n = f.oled.writes
        for i in range(50):
            f.tick(20 + i * 0.5, None)
        self.assertEqual(f.oled.writes, n)


if __name__ == "__main__":
    unittest.main()
