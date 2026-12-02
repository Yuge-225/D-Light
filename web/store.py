"""What only the web flower keeps: promises and the event list.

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
        data.setdefault("promises", {})    # date -> goal minutes
        data.setdefault("events", [])      # feed / promise events for the page
        data.setdefault("next_event_id", 1)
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

    def clear_promises(self):
        with self.lock:
            self.data["promises"] = {}
            self._save()

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.data))

    def events_since(self, since):
        with self.lock:
            return [e for e in self.data["events"] if e["id"] > since]
