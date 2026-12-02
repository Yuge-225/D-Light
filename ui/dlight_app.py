#!/usr/bin/env python3
"""D-Light laptop app: a Tamagotchi-style window for the sunflower.

    python3 ui/dlight_app.py                    # flower at raspberrypi.local
    python3 ui/dlight_app.py --host 10.0.0.12   # or its IP (remembered for next time)
    python3 ui/dlight_app.py --host 127.0.0.1   # a flower running on this laptop (--sim)

Standard library only (tkinter). It talks to the flower's HTTP server on port 8765:
GET /api/state every 2 s, GET /api/today for the replay, POST /api/promise and /api/replay.

Buttons (like a Tamagotchi):  A = promise   B = replay today   C = week
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import threading
import time
import tkinter as tk
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from tkinter import simpledialog

PORT = 8765
PREFS = Path.home() / ".dlight_app.json"

# ---- look ------------------------------------------------------------------------------------
SHELL = "#f6c445"         # egg-shaped body
SHELL_DARK = "#d99a1e"
LCD_BG = "#c9d7a3"        # old LCD green
LCD_DIM = "#b3c28d"
INK = "#2b3320"
PETAL = {"happy": "#ffcf1f", "okay": "#f2c230", "droopy": "#c9a54a", "too_much": "#ffb01f",
         None: "#d9bf5a"}
SEED = "#6b4a1f"
STEM = "#4f8a2c"
POT = "#3b8fd1"
SUN = "#ff9d1c"
PX = 8                    # one LCD pixel
GW, GH = 30, 28           # LCD size in pixels
FY = 4                    # the pet sits this many pixels down (room for the stats row)


# ---- talking to the flower ---------------------------------------------------------------------
class Flower:
    def __init__(self, host: str):
        self.base = f"http://{host}:{PORT}"

    def get(self, path: str) -> dict:
        with urllib.request.urlopen(self.base + path, timeout=4) as r:
            return json.load(r)

    def post(self, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(self.base + path, json.dumps(body or {}).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.load(r)


# ---- pixel drawing on the LCD -------------------------------------------------------------------
class LCD:
    def __init__(self, canvas: tk.Canvas, x0: int, y0: int):
        self.c, self.x0, self.y0 = canvas, x0, y0
        self.tag = "lcd"

    def clear(self):
        self.c.delete(self.tag)
        self.c.create_rectangle(self.x0, self.y0, self.x0 + GW * PX, self.y0 + GH * PX,
                                fill=LCD_BG, outline=INK, width=3, tags=self.tag)

    def px(self, x: int, y: int, color: str = INK):
        if 0 <= x < GW and 0 <= y < GH:
            X, Y = self.x0 + x * PX, self.y0 + y * PX
            self.c.create_rectangle(X + 1, Y + 1, X + PX, Y + PX, fill=color, outline="", tags=self.tag)

    def disc(self, cx: float, cy: float, r: float, color: str):
        for y in range(int(cy - r) - 1, int(cy + r) + 2):
            for x in range(int(cx - r) - 1, int(cx + r) + 2):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    self.px(x, y, color)

    def text(self, x: int, y: int, s: str, size: int = 10, anchor: str = "nw", color: str = INK):
        self.c.create_text(self.x0 + x * PX, self.y0 + y * PX, text=s, anchor=anchor, fill=color,
                           font=("Menlo", size, "bold"), tags=self.tag)

    def bar(self, x: int, y: int, w: int, frac: float, color: str = INK):
        for i in range(w):
            self.px(x + i, y, color if i < round(w * max(0.0, min(1.0, frac))) else LCD_DIM)

    # the pet ------------------------------------------------------------------------------------
    def flower(self, lift: float, state: str | None, face: str, sleepy: bool = False):
        """lift 0..1: how high the head is (droopy = low and bent to the side)."""
        # pot
        for y in range(19, 23):
            inset = (y - 19) // 2
            for x in range(9 + inset, 21 - inset):
                self.px(x, y + FY, POT)
        for x in range(8, 22):
            self.px(x, 18 + FY, POT)
        # stem: straight up, bending over when the head is low
        top = 18 - (4 + round(lift * 8))                  # 6..14 above the pot
        bend = max(0.0, 0.45 - lift) / 0.45               # 0 = upright, 1 = fully drooped
        hx, hy = 15, top
        for y in range(17, top - 1, -1):
            k = (17 - y) / max(1, 17 - top)
            x = 15 + round(bend * 4 * k * k)
            self.px(x, y + FY, STEM)
            hx, hy = x, y + FY
        self.px(14, 15 + FY, STEM); self.px(13, 14 + FY, STEM)      # leaves
        self.px(16, 13 + FY, STEM); self.px(17, 12 + FY, STEM)
        cx, cy = hx + round(bend * 2), hy - 3 + round(bend * 3)
        self.disc(cx, cy, 4.6, PETAL.get(state, PETAL[None]))
        self.disc(cx, cy, 2.6, SEED)
        # face on the seed disc
        eye = INK if face not in ("happy",) else "#ffe9a8"
        if sleepy or face in ("sleepy", "blink"):
            self.px(cx - 1, cy - 1, "#ffe9a8"); self.px(cx + 1, cy - 1, "#ffe9a8")
        elif face == "happy":
            self.px(cx - 1, cy - 1, eye); self.px(cx + 1, cy - 1, eye)
            self.px(cx - 1, cy + 1, "#ffe9a8"); self.px(cx, cy + 1, "#ffe9a8"); self.px(cx + 1, cy + 1, "#ffe9a8")
        elif face in ("sad", "worried"):
            self.px(cx - 1, cy - 1, "#ffe9a8"); self.px(cx + 1, cy - 1, "#ffe9a8")
            self.px(cx - 1, cy + 2, "#ffe9a8"); self.px(cx, cy + 1, "#ffe9a8"); self.px(cx + 1, cy + 2, "#ffe9a8")
        else:
            self.px(cx - 1, cy - 1, "#ffe9a8"); self.px(cx + 1, cy - 1, "#ffe9a8")
            self.px(cx, cy + 1, "#ffe9a8")
        if sleepy:
            self.text(cx + 4, cy - 6, "z z", 9)

    def sun(self, x: float, y: float):
        self.disc(x, y, 1.6, SUN)
        for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3)):
            self.px(round(x + dx), round(y + dy), SUN)


def lift_for(state: str | None, score: float | None) -> float:
    if state is None or score is None:
        return 0.45
    if state == "too_much":
        return 0.85
    return 0.08 + 0.87 * min(1.0, score)


FACE_FOR = {"happy": "happy", "okay": "neutral", "droopy": "sad", "too_much": "worried", None: "neutral"}


# ---- the window ------------------------------------------------------------------------------------
class App:
    W, H = 420, 640

    def __init__(self, root: tk.Tk, flower: Flower, host: str):
        self.root, self.flower, self.host = root, flower, host
        root.title("D-Light")
        root.configure(bg="#fff7e0")
        root.resizable(False, False)
        self.c = tk.Canvas(root, width=self.W, height=self.H, bg="#fff7e0", highlightthickness=0)
        self.c.pack()
        self.view = "pet"              # pet | week | replay
        self.state: dict | None = None
        self.online = False
        self.inbox: queue.Queue = queue.Queue()
        self.replay_frames: list = []
        self.replay_i = 0
        self._draw_shell()
        self.lcd = LCD(self.c, (self.W - GW * PX) // 2, 120)
        self.render()
        self._poll()
        root.after(100, self._pump)

    # -- frame ---------------------------------------------------------------------------------
    def _draw_shell(self):
        c = self.c
        c.create_oval(20, 20, self.W - 20, self.H - 20, fill=SHELL, outline=SHELL_DARK, width=6)
        c.create_text(self.W // 2, 78, text="D-LIGHT", font=("Menlo", 22, "bold"), fill="#7a4b00")
        c.create_text(self.W // 2, 100, text="sunflower friend", font=("Menlo", 10), fill="#7a4b00")
        for i, (label, cb) in enumerate((("A\npromise", self.on_promise), ("B\nreplay", self.on_replay),
                                         ("C\nweek", self.on_week))):
            x = self.W // 2 + (i - 1) * 90
            y = 500 + (12 if i == 1 else 0)
            b = c.create_oval(x - 24, y - 24, x + 24, y + 24, fill="#e2572b", outline="#9c3412", width=3)
            t = c.create_text(x, y + 40, text=label.replace("\n", " "), font=("Menlo", 10, "bold"), fill="#7a4b00")
            for item in (b, t):
                c.tag_bind(item, "<Button-1>", lambda e, f=cb: f())
        self.msg = c.create_text(self.W // 2, 410, text="", width=320, justify="center",
                                 font=("Menlo", 11), fill="#4a3000")
        self.status = c.create_text(self.W // 2, 590, text="", font=("Menlo", 9), fill="#7a4b00")

    # -- networking in the background ------------------------------------------------------------
    def _bg(self, fn, done=None):
        def run():
            try:
                res = fn()
                self.inbox.put(("ok", done, res))
            except (urllib.error.URLError, OSError, ValueError) as e:
                self.inbox.put(("err", None, e))
        threading.Thread(target=run, daemon=True).start()

    def _poll(self):
        self._bg(lambda: self.flower.get("/api/state"), self._got_state)
        self.root.after(2000, self._poll)

    def _pump(self):
        try:
            while True:
                kind, done, res = self.inbox.get_nowait()
                if kind == "ok":
                    self.online = True
                    if done:
                        done(res)
                else:
                    self.online = False
                    self.render()
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _got_state(self, st: dict):
        self.state = st
        if self.view != "replay":
            self.render()

    # -- buttons -----------------------------------------------------------------------------------
    def on_promise(self):
        cur = (self.state or {}).get("promise_min") or 30
        v = simpledialog.askinteger("Sun promise", "Minutes of sunlight you will collect today:",
                                    initialvalue=cur, minvalue=5, maxvalue=180, parent=self.root)
        if v:
            self._bg(lambda: self.flower.post("/api/promise", {"minutes": v}),
                     lambda r: self._say(f"Promise sent: {v} min. The flower will confirm."))

    def on_replay(self):
        def start(today):
            frames = today.get("timeline") or []
            if not frames:
                self._say("No badge data today yet: dock the badge first.")
                return
            self.replay_frames, self.replay_i = frames, 0
            self.replay_target = today.get("target_min") or 30
            self.replay_step_ms = int(1000 * max(0.25, today.get("replay_seconds", 16) / len(frames)))
            self.view = "replay"
            self._bg(lambda: self.flower.post("/api/replay"))      # the flower plays it too
            self._replay_tick()
        self._bg(lambda: self.flower.get("/api/today"), start)

    def on_week(self):
        self.view = "pet" if self.view == "week" else "week"
        self.render()

    def _say(self, text: str):
        self.c.itemconfigure(self.msg, text=text)

    # -- screens ---------------------------------------------------------------------------------------
    def render(self):
        self.lcd.clear()
        host = f"{self.host}:{PORT}"
        self.c.itemconfigure(self.status, text=("connected to " if self.online else "looking for the flower at ") + host)
        st = self.state
        if not self.online and st is None:
            self.lcd.flower(0.3, None, "sleepy", sleepy=True)
            self.lcd.text(1, 1, "no flower yet", 10)
            self._say("Is the flower on? Same Wi-Fi?\nStart with --host <its IP>.")
            return
        if self.view == "week":
            return self._render_week(st)
        self._render_pet(st)

    def _render_pet(self, st: dict):
        today = st.get("today") or {}
        state, score = today.get("state"), today.get("score")
        mins = today.get("bright_minutes") or 0
        target = st.get("target_min") or 30
        vitd, vitd_t = today.get("vitd_iu") or 0, st.get("vitd_target_iu") or 600
        night = st.get("mode") == "idle" and (st.get("face") == "sleepy")
        self.lcd.flower(lift_for(state, score), state, FACE_FOR.get(state, "neutral"), sleepy=night)
        # stats row, Tamagotchi style
        self.lcd.text(1, 0.3, "SUN", 9)
        self.lcd.bar(5, 1, 10, mins / max(1, target), SUN)
        self.lcd.text(16, 0.3, f"{mins:.0f}/{target:.0f}m", 9)
        self.lcd.text(1, 2.3, "VIT D", 9)
        self.lcd.bar(7, 3, 8, vitd / max(1, vitd_t), "#7a5cc4")
        self.lcd.text(16, 2.3, f"~{vitd:.0f}IU", 9)
        promise = st.get("promise_min")
        choosing = st.get("promise_choosing")
        if choosing:
            line = f"choosing promise: {choosing} min (turn the knob)"
        elif promise:
            line = f"today's promise: {promise} min"
        else:
            line = "no promise yet (A to make one)"
        badge = {True: "badge on the dock", False: "badge is out with you", None: ""}[st.get("badge_docked")]
        scr = st.get("screen") or {}
        words = (scr.get("title", "") + "  " + scr.get("body", "").replace("\n", " · ")).strip()
        self._say(f"{words}\n{line}" + (f"\n{badge}" if badge else ""))

    def _render_week(self, st: dict):
        week = st.get("week") or []
        self.lcd.text(1, 0.3, "THIS WEEK  (min bright light)", 9)
        top, base = 4, 24
        for i, d in enumerate(week):
            x = 1 + i * 4
            m, p = d.get("bright_minutes"), d.get("promise_min") or 30
            if m is None:
                self.lcd.px(x + 1, base, LCD_DIM)
            else:
                h = round((base - top) * min(1.0, m / 60))
                for y in range(base - h, base + 1):
                    for dx in (0, 1, 2):
                        self.lcd.px(x + dx, y, SUN if m >= p else INK)
            py = base - round((base - top) * min(1.0, p / 60))       # promise marker
            self.lcd.px(x - 1 if i else x, py, "#e2572b")
            day = d.get("day", "")
            lab = "now" if d.get("label") == "Today" else (
                "MoTuWeThFrSaSu"[2 * date.fromisoformat(day).weekday():][:2] if day else "")
            self.lcd.text(x + 1.5, 25.2, lab, 8, anchor="n")
        self._say("Orange bars: promise kept. Red dot: that day's promise.\nPress C to go back.")

    def _replay_tick(self):
        if self.view != "replay":
            return
        if self.replay_i >= len(self.replay_frames):
            self.view = "pet"
            self.render()
            return
        fr = self.replay_frames[self.replay_i]
        n = len(self.replay_frames)
        self.lcd.clear()
        k = self.replay_i / max(1, n - 1)
        self.lcd.sun(2 + k * (GW - 5), 6 - 4 * (1 - (2 * k - 1) ** 2))     # the sun crosses the sky
        face = "happy" if fr["outside"] else ("neutral" if fr["level"] > 0.45 else "sleepy")
        state = "happy" if fr["outside"] else ("okay" if fr["level"] > 0.45 else None)
        self.lcd.flower(0.1 + 0.85 * fr["level"], state, face)
        self.lcd.text(GW - 1, 0.3, fr["clock"], 11, anchor="ne")
        self.lcd.bar(1, GH - 1, GW - 2, fr["total_bright_min"] / max(1, self.replay_target), SUN)
        self._say(f"Replay today  {fr['clock']}\n{fr['total_bright_min']:.0f} of {self.replay_target:.0f} "
                  f"min bright light{'  · outside!' if fr['outside'] else ''}")
        self.replay_i += 1
        self.root.after(self.replay_step_ms, self._replay_tick)


def main():
    prefs = {}
    try:
        prefs = json.loads(PREFS.read_text())
    except (OSError, ValueError):
        pass
    ap = argparse.ArgumentParser(description="D-Light laptop app")
    ap.add_argument("--host", default=os.environ.get("DLIGHT_HOST") or prefs.get("host") or "raspberrypi.local",
                    help="the flower's address (remembered)")
    args = ap.parse_args()
    try:
        PREFS.write_text(json.dumps({"host": args.host}))
    except OSError:
        pass
    root = tk.Tk()
    App(root, Flower(args.host), args.host)
    root.mainloop()


if __name__ == "__main__":
    main()
