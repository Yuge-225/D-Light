"""On-disk storage: raw badge samples per day, and one record per day (summary + advice given)."""

from __future__ import annotations

import json
import os
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import config as C
from .exposure import Sample


class Store:
    def __init__(self, data_dir: Path = C.DATA_DIR):
        self.dir = Path(data_dir)
        (self.dir / "samples").mkdir(parents=True, exist_ok=True)
        self.history_path = self.dir / "history.json"
        self._lock = threading.Lock()

    # ---- samples -------------------------------------------------------------
    def _samples_path(self, day: str) -> Path:
        return self.dir / "samples" / f"{day}.jsonl"

    def load_samples(self, day: str) -> list[Sample]:
        path = self._samples_path(day)
        if not path.exists():
            return []
        out = []
        for line in path.read_text(errors="replace").splitlines():
            if line.strip(" \x00�"):
                try:
                    d = json.loads(line)
                    out.append(Sample(d["t"], d["lux"], d["uvi"]))
                except (ValueError, KeyError, TypeError):
                    # a power cut mid-write leaves a half line or zero bytes: skip it
                    print(f"  [store] skipped a broken line in {path.name}")
        return out

    def add_samples(self, samples: list[Sample]) -> dict[str, int]:
        """Append samples to their day files, skipping timestamps already stored.
        Returns {day: number_added}."""
        by_day: dict[str, list[Sample]] = {}
        for s in samples:
            by_day.setdefault(datetime.fromtimestamp(s.t).date().isoformat(), []).append(s)
        added = {}
        with self._lock:
            for day, new in by_day.items():
                seen = {int(s.t) for s in self.load_samples(day)}
                fresh = []
                for s in sorted(new, key=lambda s: s.t):
                    if int(s.t) not in seen:
                        seen.add(int(s.t))
                        fresh.append(s)
                path = self._samples_path(day)
                broken_tail = path.exists() and path.stat().st_size and not path.read_bytes().endswith(b"\n")
                with path.open("a") as f:
                    if broken_tail:            # don't glue new records onto a half-written line
                        f.write("\n")
                    for s in fresh:
                        f.write(json.dumps({"t": s.t, "lux": s.lux, "uvi": s.uvi}) + "\n")
                    f.flush()
                    os.fsync(f.fileno())       # on disk now: a power cut can't eat it
                added[day] = len(fresh)
        return added

    def backup_day(self, day: str) -> Path | None:
        """Keep the day's samples aside (once) before a generated demo day replaces them."""
        src = self._samples_path(day)
        dst = src.with_name(f"{day}.before-demo.jsonl")
        if src.exists() and not dst.exists():
            dst.write_bytes(src.read_bytes())
            return dst
        return None

    def restore_day(self, day: str) -> bool:
        """Put back the samples kept by backup_day (the real day after a demo)."""
        src = self._samples_path(day).with_name(f"{day}.before-demo.jsonl")
        if not src.exists():
            return False
        self._samples_path(day).write_bytes(src.read_bytes())
        src.unlink()
        return True

    def clear_day(self, day: str) -> None:
        self._samples_path(day).unlink(missing_ok=True)

    # ---- daily history -------------------------------------------------------
    def _load_history(self) -> dict:
        if self.history_path.exists():
            try:
                return json.loads(self.history_path.read_text(errors="replace"))
            except ValueError:            # emptied by a power cut before writes were atomic
                print(f"  [store] {self.history_path.name} is broken; starting it again")
        return {}

    def _save_history(self, hist: dict) -> None:
        """Write a new file and swap it in, so a power cut leaves the old or the new one."""
        tmp = self.history_path.with_suffix(".tmp")
        with tmp.open("w") as f:
            f.write(json.dumps(hist, indent=1, sort_keys=True))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.history_path)

    def update_day(self, day: str, **fields) -> dict:
        with self._lock:
            hist = self._load_history()
            rec = hist.setdefault(day, {})
            rec.update(fields)
            self._save_history(hist)
            return rec

    def clear_fields(self, day: str, *fields) -> dict:
        """Remove fields from a day's record (e.g. a promise, to start the day's demo again)."""
        with self._lock:
            hist = self._load_history()
            rec = hist.setdefault(day, {})
            for f in fields:
                rec.pop(f, None)
            self._save_history(hist)
            return rec

    def get_day(self, day: str) -> dict:
        return self._load_history().get(day, {})

    def last_days(self, n: int, until: date | None = None) -> list[dict]:
        """Records for the n days ending at `until` (inclusive); missing days are {}."""
        until = until or date.today()
        hist = self._load_history()
        return [hist.get((until - timedelta(days=i)).isoformat(), {}) for i in range(n - 1, -1, -1)]
