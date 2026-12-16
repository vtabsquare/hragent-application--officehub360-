"""Client for the application's read-only agents feed (backend/agents_feed.py, 11 plan enabler E3).

The application keeps a few things in backend files instead of the database: weekly timesheet
submissions, running timers, the backup log, sign-in events, leave allocation types and the
deleted-employee archive. The backend exposes them through GET /api/agents-feed/<name>, which is
off unless the backend has AGENTS_FEED_TOKEN set. This client only ever sends GET.

Not configured (AGENTS_APP_FEED_URL empty) means the checks that need it are switched off and
show why in the Operations Room.
"""
from __future__ import annotations

import threading
import time as _time
from typing import Any, Dict, Optional, Tuple

FEED_NAMES = ("timesheet_submissions", "running_timers", "timer_history", "backup_status", "auth_events",
              "allocation_types", "deleted_employees", "portal_events", "security_refusals")


class AppFeed:
    def __init__(self, url: str, token: str, session: Any = None, ttl_seconds: float = 45.0):
        if session is None:
            import requests

            session = requests.Session()
        self._base = url.rstrip("/") + "/api/agents-feed/"
        self._headers = {"X-Agents-Feed-Token": token}
        self._session = session
        self._ttl = ttl_seconds
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self._lock = threading.RLock()

    def invalidate(self) -> None:
        with self._lock:
            self._cache.clear()

    def get(self, name: str) -> Any:
        if name not in FEED_NAMES:
            raise PermissionError(f"feed {name!r} is not on the agents' read list")
        with self._lock:
            hit = self._cache.get(name)
            if hit and _time.monotonic() - hit[0] < self._ttl:
                return hit[1]
            resp = self._session.get(self._base + name, headers=self._headers, timeout=20)
            if resp.status_code != 200:
                raise RuntimeError(f"agents feed {name}: HTTP {resp.status_code}")
            data = resp.json().get("data")
            self._cache[name] = (_time.monotonic(), data)
            return data


def build_feed(settings) -> Optional[AppFeed]:
    url, token = getattr(settings, "app_feed_url", ""), getattr(settings, "app_feed_token", "")
    return AppFeed(url, token) if url and token else None
