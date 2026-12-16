"""Is the database there, and does the portal answer? (16 plan, SYS-01 and SYS-02)

Asked at the start of every round. When the database is away nothing can be stored, so this alert lives in memory: it is
pushed to the admins known from the last good round and served with their notifications until the database is back.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

import requests as http

from ..delivery import channels
from .requests_desk import norm

LIVE_ID = 900000001


class Watch:
    def __init__(self, rt):
        self.rt = rt
        self.admins: List[str] = []
        self.last_contact: Optional[datetime] = None
        self.db_since: Optional[datetime] = None  # set after the second failure in a row: one slow answer is no outage
        self.portal_since: Optional[datetime] = None
        self._db_fails = self._portal_fails = 0
        self._db_first = self._portal_first = None
        self.reach_portal = self._ask_portal

    def _ask_portal(self) -> bool:
        try:
            http.get(f"{self.rt.settings.portal_api_url}/", timeout=4)
            return True  # any answer will do: the server is there
        except http.RequestException:
            return False

    def check(self) -> bool:
        """False: the database can't be reached now, so this round is left out."""
        now = self.rt.now()
        try:
            self.rt.repo.employees()
            self.admins = self.rt.actions.admins() or self.admins
            self.last_contact, self.db_since, self._db_fails = now, None, 0
        except Exception as exc:
            print(f"[AGENTS] the database can't be reached: {type(exc).__name__}")
            self._db_fails += 1
            self._db_first = self._db_first if self._db_fails > 1 else now
            if self._db_fails == 2:
                self.db_since = self._db_first
                for e in self.admins:
                    self.rt.background(channels.push_socket, self.rt.settings.socket_server_url, e, self.row())
            return False
        if self.rt.has_extended:
            up = self.reach_portal()
            self._portal_fails = 0 if up else self._portal_fails + 1
            self._portal_first = self._portal_first if self._portal_fails > 1 else now
            self.portal_since = self._portal_first if self._portal_fails >= 2 else None
        return True

    def row(self) -> Dict[str, Any]:
        tz = self.rt.settings.tz
        last = f"{self.last_contact.astimezone(tz):%d %b, %H:%M}" if self.last_contact else "not since the agents started"
        return {"id": LIVE_ID, "live": True, "workflow_id": None, "scenario_id": "SYS-01", "severity": "critical", "audience": "request",
                "title": "The database can’t be reached", "created_at": self.db_since.isoformat() if self.db_since else None,
                "body": "Nobody can open or save records until it is back. Check the Supabase project and its status page. I keep trying.",
                "facts": [{"label": "Last contact", "value": last}], "offers": [], "read_at": None}

    def rows(self, user) -> List[Dict[str, Any]]:
        return [self.row()] if self.db_since and (user.get("is_admin") or norm(user["employee_id"]) in self.admins) else []
