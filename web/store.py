"""What only the web flower keeps: the daily goal and the event list.

The sunlight itself lives in the sunflower program's data folder and is only
read (sunflower_data.py). This file is web/data/web_state.json; delete it to
start over.
"""

import json
import os
import threading
import time


class Store:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.data = self._load()

    def _load(self):
        data = {}
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        data.setdefault("promises", {})    # date -> goal minutes (old per-day promises; read only)
        data.setdefault("goals", [])       # [{"from": date, "minutes": n}]: the goal set on the page
        data.setdefault("events", [])      # feed / promise events for the page
        data.setdefault("next_event_id", 1)
        data.setdefault("health_profile", None)   # vitamin D profile (skin type, exposure, age, supplement)
        data.setdefault("vitd_log", [])           # food / supplement entries [{id, date, food, name, iu, at}]
        return data

    def _save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)

    def add_event(self, kind, **fields):
        with self.lock:
            ev = {"id": self.data["next_event_id"], "type": kind, "at": time.time(), **fields}
            self.data["next_event_id"] += 1
            self.data["events"] = (self.data["events"] + [ev])[-200:]
            self._save()
            return ev

    def set_promise(self, date, minutes):
        with self.lock:
            self.data["promises"][date] = int(minutes)
        return self.add_event("promise", date=date, minutes=int(minutes))

    def set_goal(self, date, minutes):
        """The page's goal, from `date` on. Days before keep the goal they had."""
        with self.lock:
            goals = [g for g in self.data["goals"] if g["from"] < date]
            self.data["goals"] = goals + [{"from": date, "minutes": int(minutes)}]
            self.data["promises"].pop(date, None)
        return self.add_event("goal", date=date, minutes=int(minutes))

    def new_day(self, date):
        """Reset for a demo: forget today's chats, morning plan and summary (past days stay)."""
        with self.lock:
            self.data["promises"].pop(date, None)
            self.data["events"] = [e for e in self.data["events"]
                                   if not (e["type"] in ("chat", "morning", "summary") and _day_of(e) == date)]
            self._save()

    def clear_promises(self):
        with self.lock:
            self.data["promises"] = {}
            self._save()

    # ---- vitamin D health station (jarvis, web page) -----------------------------------
    def set_health_profile(self, profile):
        with self.lock:
            self.data["health_profile"] = profile
            self._save()

    def add_vitd(self, entry):
        with self.lock:
            entry = {"id": self.data["next_event_id"], **entry}
            self.data["next_event_id"] += 1
            self.data["vitd_log"] = (self.data["vitd_log"] + [entry])[-500:]
            self._save()
            return entry

    def clear_vitd(self, source):
        """Drop every entry from one source (the demo week)."""
        with self.lock:
            before = len(self.data["vitd_log"])
            self.data["vitd_log"] = [e for e in self.data["vitd_log"] if e.get("source") != source]
            self._save()
            return before - len(self.data["vitd_log"])

    def undo_vitd(self, date):
        """Remove today's last entry; returns it, or None."""
        with self.lock:
            log = self.data["vitd_log"]
            for i in range(len(log) - 1, -1, -1):
                if log[i]["date"] == date:
                    gone = log.pop(i)
                    self._save()
                    return gone
        return None

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def events_since(self, since):
        with self.lock:
            return [e for e in self.data["events"] if e["id"] > since]


def _day_of(ev):
    return ev.get("date") or time.strftime("%Y-%m-%d", time.localtime(ev["at"]))
