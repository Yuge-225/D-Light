"""The care controller's screens and what each input does there.

No hardware and no network here: the main loop feeds in stick moves, presses
and the server's replies, and reads back `view()` to draw. That keeps every
path testable on the Mac (test_controller.py).

    home ──press──► water ──press──► sending ──reply──► result ──press/5 s──► home
      │                                ▲
      ├──press on Soil──► confirm ─────┘
      └──press on Pet───────────────── (sent at once)
    The back button (the Mini PiTFT's top button) returns home from water and confirm.
"""

from joystick import WaterDial

MENU = ("water", "soil", "pet")
RESULT_S = 6.0
SENDING_TIMEOUT_S = 12.0

# How each outcome is shown on jarvis: (headline, tone). tone picks the colour.
OUTCOMES = {
    "just_right": ("Perfect!", "good"),
    "too_little": ("Too little", "warn"),
    "too_much": ("Too much", "warn"),
    "drowning": ("Drowning!", "bad"),
    "fresh": ("Fresh soil", "good"),
    "wasted": ("Not needed", "warn"),
    "delighted": ("Delighted", "good"),
    "hint_dry": ("Thirsty", "warn"),
    "hint_soggy": ("Soggy", "warn"),
    "hint_soil": ("Tired soil", "warn"),
    "hint_sad": ("Needs sun", "warn"),
    "refused": ("Sulking", "bad"),
    "enough": ("Enough!", "warn"),
}


class Flow:
    def __init__(self, ml_per_turn=50, max_ml=400):
        self.screen = "home"
        self.cursor = 0
        self.dial = WaterDial(ml_per_turn=ml_per_turn, max_ml=max_ml)
        self.server = None          # last /api/state, or None before the first answer
        self.online = False
        self.request = None         # (action, ml) waiting for the main loop to send
        self.sending = None         # the action last sent
        self.sent_at = 0.0
        self.result = None          # the /api/care reply being shown
        self.result_at = 0.0
        self.error = None

    # ---- inputs -------------------------------------------------------------------
    def on_state(self, s):
        """A /api/state reply (or an offline marker) arrived."""
        if s.get("ok") is False:
            self.online = False
            self.error = s.get("error")
        else:
            self.online, self.server, self.error = True, s, None

    def on_nav(self, direction):
        if self.screen == "home" and direction in ("up", "down"):
            self.cursor = (self.cursor + (1 if direction == "down" else -1)) % len(MENU)

    def on_turn(self, right, down, now):
        if self.screen == "water":
            self.dial.feed(right, down, now)

    def on_press(self, now):
        if self.screen == "home":
            if not self.online:
                return
            action = MENU[self.cursor]
            if action == "water":
                self.dial.reset()
                self.screen = "water"
            elif action == "soil":
                self.screen = "confirm"
            else:
                self._send("pet", None, now)
        elif self.screen == "water":
            if self.dial.amount > 0:
                self._send("water", self.dial.amount, now)
        elif self.screen == "confirm":
            self._send("soil", None, now)
        elif self.screen == "result":
            self.screen = "home"

    def on_back(self):
        if self.screen in ("water", "confirm", "result"):
            self.screen = "home"

    def on_reply(self, reply, now):
        """The /api/care reply arrived (from the main loop's worker thread)."""
        if self.screen != "sending":
            return
        if reply.get("ok"):
            self.result = reply
            if self.server is not None and reply.get("care"):
                self.server = dict(self.server, care=reply["care"])
        else:
            self.result = {"ok": False, "error": reply.get("error", "no answer")}
            if reply.get("offline"):
                self.online = False
        self.screen, self.result_at = "result", now

    def tick(self, now):
        if self.screen == "result" and now - self.result_at > RESULT_S:
            self.screen = "home"
        if self.screen == "sending" and now - self.sent_at > SENDING_TIMEOUT_S:
            self.on_reply({"ok": False, "error": "no answer from the flower"}, now)

    def take_request(self):
        r, self.request = self.request, None
        return r

    def _send(self, action, ml, now):
        self.request = (action, ml)
        self.sending = action
        self.screen, self.sent_at = "sending", now
        self.result = None

    # ---- output -------------------------------------------------------------------
    def care(self):
        return (self.server or {}).get("care")

    def view(self):
        """Everything the screen needs, as plain data."""
        c = self.care()
        v = {"screen": self.screen, "online": self.online, "error": self.error,
             "menu": MENU, "cursor": self.cursor, "care": c,
             "mood": (self.server or {}).get("health"), "sulking": bool((self.server or {}).get("sulking"))}
        if c and (self.screen == "water" or (self.screen == "sending" and self.sending == "water")):
            ml = self.dial.amount
            v["ml"] = ml
            v["max_ml"] = c.get("max_pour_ml", 400)
            v["after"] = c["moisture"] + ml * 100 / c.get("pot_ml", 400)
        if self.screen == "sending" and self.request is None:
            v["sending"] = True
        if self.screen == "result" and self.result:
            r = self.result
            if r.get("ok"):
                head, tone = OUTCOMES.get(r["outcome"], (r["outcome"], "warn"))
                v.update(headline=head, tone=tone, line=r["line"], action=r["action"],
                         ml=r.get("ml"), flower_moved=r.get("flower_moved"))
            else:
                v.update(headline="Couldn't reach", tone="bad", line=r.get("error", ""), action=None)
        return v
