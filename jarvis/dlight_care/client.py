"""The care controller's link to the web flower (web/app.py on the sunflower Pi).

Standard library only. Every call returns instead of raising, so a dropped
network shows as "offline" on jarvis's screen and never crashes the loop.
"""

import json
import urllib.error
import urllib.request


class Client:
    def __init__(self, base_url, timeout=6.0):
        self.base = base_url.rstrip("/")
        self.timeout = timeout

    def _call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data, {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read().decode()).get("error")
            except (ValueError, AttributeError):
                detail = None
            return {"ok": False, "error": detail or f"HTTP {e.code}"}
        except (urllib.error.URLError, OSError, ValueError) as e:
            return {"ok": False, "offline": True, "error": str(getattr(e, "reason", e))}

    def state(self):
        """/api/state, or {"ok": False, "offline": True, ...}."""
        s = self._call("/api/state")
        if "ok" not in s:
            s["ok"] = True
        return s

    def care(self, action, ml=None):
        body = {"action": action, "source": "jarvis"}
        if ml is not None:
            body["ml"] = int(ml)
        return self._call("/api/care", body)
