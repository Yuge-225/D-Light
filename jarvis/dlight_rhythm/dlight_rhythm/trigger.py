"""When a Rhythm Round may start, and the link to the web flower.

- `UnlockState`: the once-a-day Unlock rule, kept in a small JSON file so a
  restart of jarvis does not unlock a second time on the same day.
- `FlowerClient`: `GET /api/state` (today, today_sun) and
  `POST /api/demo/flower {"cmd": "joy"}` on the web flower (web/app.py on the
  Sunflower's Pi).

Standard library only. Nothing here raises on a bad file or a dropped network:
it prints one `[rhythm]` line and falls back.
"""

from __future__ import annotations

import datetime as _dt
import http.client
import json
import math
import os
import tempfile
import urllib.error
import urllib.request

from .contract import Result

SUN_GOAL_MIN = 30          # the Sun Goal: fixed, deliberately not the user's promise (today_goal)
KEEP_ROUNDS = 50
ROUND_KINDS = ("unlock", "replay", "forced")


def _say(msg: str) -> None:
    print(f"[rhythm] {msg}", flush=True)


def _is_number(v) -> bool:
    """A real, finite number (JSON can carry 1e999 -> inf, NaN, or an int too big for a float)."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(float(v))
    except (OverflowError, ValueError):
        return False


class UnlockState:
    """The per-day Unlock record: {"last_unlock_day": "YYYY-MM-DD", "rounds": [...]}.

    The file is read once, at construction. The in-memory copy is the truth for
    this process, so an unwritable file still unlocks only once per day while the
    program runs; it just forgets across restarts (and says so, once)."""

    def __init__(self, path: str):
        self.path = os.path.abspath(os.path.expanduser(path))
        self._warned: set[str] = set()
        self.last_unlock_day: str | None = None
        self.rounds: list[dict] = []
        self._load()

    # ---- the rule -------------------------------------------------------------------
    def should_unlock(self, day: str, today_sun: float, goal: float = SUN_GOAL_MIN) -> bool:
        """True iff today_sun >= goal and day != last_unlock_day."""
        if not isinstance(day, str) or not day or not _is_number(today_sun) or not _is_number(goal):
            return False
        return today_sun >= goal and day != self.last_unlock_day

    def mark_unlocked(self, day: str) -> None:
        self.last_unlock_day = day
        self._save()

    def record_round(self, day: str, kind: str, result: Result) -> None:
        entry = {"day": day, "kind": kind,
                 "at": _dt.datetime.now().astimezone().isoformat(timespec="seconds")}
        try:
            entry.update(result.to_dict())
        except AttributeError:
            self._warn("result", f"record_round got {type(result).__name__}, not a Result; saved without scores")
        self.rounds.append(entry)
        del self.rounds[:-KEEP_ROUNDS]
        self._save()

    # ---- file -----------------------------------------------------------------------
    def _warn(self, key: str, msg: str) -> None:
        if key not in self._warned:
            self._warned.add(key)
            _say(msg)

    def _load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            self._warn("missing", f"no unlock state yet at {self.path}; starting fresh")
            return
        except (OSError, ValueError) as e:
            self._warn("corrupt", f"unlock state {self.path} unreadable ({e}); treating as never unlocked")
            return
        day = data.get("last_unlock_day") if isinstance(data, dict) else None
        rounds = data.get("rounds", []) if isinstance(data, dict) else None
        if not isinstance(data, dict) or not (day is None or isinstance(day, str)) or not isinstance(rounds, list):
            self._warn("corrupt", f"unlock state {self.path} has an unexpected shape; treating as never unlocked")
            return
        self.last_unlock_day = day or None
        self.rounds = [r for r in rounds if isinstance(r, dict)][-KEEP_ROUNDS:]

    def _save(self) -> None:
        data = {"last_unlock_day": self.last_unlock_day, "rounds": self.rounds}
        folder = os.path.dirname(self.path)
        tmp = None
        try:
            os.makedirs(folder, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".state-", suffix=".tmp", dir=folder)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            tmp = None
        except (OSError, ValueError, TypeError) as e:
            self._warn("unwritable", f"cannot write unlock state {self.path} ({e}); "
                                     "keeping it in memory only (a restart may unlock again today)")
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass


class FlowerClient:
    """The web flower's HTTP API. urllib only; every call returns, never raises.

    Proxies from the environment are ignored on purpose: the flower is on the
    local network, and a campus proxy variable would send the request elsewhere."""

    def __init__(self, base_url: str, timeout: float = 4.0):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self._online: bool | None = None     # last reachability, to print only on changes

    def _request(self, path: str, body: dict | None = None):
        """(status, parsed JSON or None). status 0 = no answer."""
        data = None if body is None else json.dumps(body).encode()
        try:
            req = urllib.request.Request(self.base + path, data, {"Content-Type": "application/json"},
                                         method="GET" if body is None else "POST")
            with self._opener.open(req, timeout=self.timeout) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            try:
                raw = e.read()
            except (OSError, http.client.HTTPException):
                raw = b""
            status = e.code
        except (OSError, ValueError, http.client.HTTPException) as e:   # URLError, timeout, bad URL
            return 0, str(getattr(e, "reason", e))
        try:
            return status, json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):   # RecursionError: absurdly deep nesting
            return status, None

    def _reachable(self, ok: bool, why: str = "") -> None:
        if ok != self._online:
            _say(f"web flower at {self.base} " + ("reachable" if ok else f"not usable: {why}"))
            self._online = ok

    def state(self) -> dict | None:
        """GET /api/state -> {"today": "YYYY-MM-DD", "today_sun": float}, or None if offline or odd."""
        status, data = self._request("/api/state")
        if status == 0:
            self._reachable(False, f"offline ({data})")
            return None
        if status != 200 or not isinstance(data, dict):
            self._reachable(False, f"HTTP {status}" + ("" if isinstance(data, dict) else ", not JSON"))
            return None
        today, sun = data.get("today"), data.get("today_sun")
        if not isinstance(today, str) or not today or not _is_number(sun):
            self._reachable(False, "answer has no usable today / today_sun")
            return None
        self._reachable(True)
        return {"today": today, "today_sun": float(sun)}

    def celebrate(self) -> bool:
        """POST /api/demo/flower {"cmd": "joy"}: True on HTTP 200 with "ok": true."""
        status, data = self._request("/api/demo/flower", {"cmd": "joy"})
        ok = status == 200 and isinstance(data, dict) and data.get("ok") is True
        if not ok:
            why = data if status == 0 else (data.get("error") if isinstance(data, dict) else None) or f"HTTP {status}"
            _say(f"celebrate failed: {why}")
        return ok
