# D-Light badge: demo mode for the final show (SUN-12). Logic only; code.py
# does the buttons, the screen and the serial lines.
#
# A long press on D1 asks for a "sunny" day, a long press on D2 for a "dark"
# one, and D1 and D2 held together ask for "joy", the flower's jubilant
# routine. The badge only carries that wish to the dock: the bridge on the Pi
# reads it and tells the sunflower. No record on the badge is changed.

NONE = 0
SUNNY = 1
DARK = 2
JOY = 3
MODES = (SUNNY, DARK, JOY)
NAMES = ("-", "sunny", "dark", "joy")

LONG_PRESS_S = 2.0  # hold a button this long to toggle a demo day
TTL_S = 600  # a demo day that is not docked within this time is dropped

WATCH_PERIOD_S = 0.25  # docked watch: one line this often (3 x "LUX", then "UV")
WATCH_KEEPALIVE_S = 30  # the watch stops unless the bridge asks again within this


def name(mode):
    return NAMES[mode] if 0 <= mode < len(NAMES) else NAMES[NONE]


def parse(word):
    """'SUNNY' / 'DARK' / 'OFF' (any case) to a mode, or None."""
    w = word.upper()
    if w == "OFF":
        return NONE
    for mode in MODES:
        if w == NAMES[mode].upper():
            return mode
    return None


def toggled(mode, button, both=False):
    """New mode after a long press. Button 0 (D1) is sunny, button 1 (D2) is
    dark, both together are joy. Holding the same again cancels it."""
    want = JOY if both else (SUNNY if button == 0 else DARK)
    return NONE if mode == want else want


class Presses:
    """Tells a long press from a short one, for a few buttons at once.

    update() returns ("down", i) when button i goes down and ("long", i) once
    it has been held for hold_s. After a long press the button has to be
    released before it can give another one."""

    def __init__(self, n, hold_s=LONG_PRESS_S):
        self.hold_s = hold_s
        self.since = [None] * n
        self.fired = [False] * n

    def down(self, i):
        return self.since[i] is not None

    def consume(self, i):
        """Button i took part in a two-button press: it gives no long press
        of its own until it has been released."""
        self.fired[i] = True

    def preload(self, i, since):
        """Button i is known to be down since `since` (it woke the badge)."""
        self.since[i] = since

    def update(self, values, now):
        events = []
        for i, down in enumerate(values):
            if not down:
                self.since[i] = None
                self.fired[i] = False
            elif self.since[i] is None:
                self.since[i] = now
                events.append(("down", i))
            elif not self.fired[i] and now - self.since[i] >= self.hold_s:
                self.fired[i] = True
                events.append(("long", i))
        return events
