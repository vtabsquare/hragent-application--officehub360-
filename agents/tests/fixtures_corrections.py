"""A tiny real-data organisation for the learning-from-corrections tests (06 plan).

EMP015 has a 10-hour shift (09:00-19:00). A timer was left running on Monday
7 Dec, so that day shows 12.5 hours. Everything goes through the same GET-only
reader as production, with rows shaped like the real tables.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone

from agents.config import Settings
from agents.core.runtime import Runtime
from agents.db.store import MemoryStore
from agents.db.supabase_repo import RestReader, SupabaseReadOnlyRepo

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 8, 11, 0, tzinfo=IST)  # Tuesday


def _person(emp, first, active=True):
    return {"crc6f_employeeid": emp, "crc6f_firstname": first, "crc6f_lastname": "Test",
            "crc6f_email": f"{first.lower()}@test.local", "crc6f_activeflag": active}


def _login(n, first, level="L1"):
    return {"crc6f_userid": f"USER-{n:03d}", "crc6f_username": f"{first.lower()}@test.local",
            "crc6f_accesslevel": level, "crc6f_user_status": "Active"}


def _log(rid, emp, day, hours, task="T1"):
    return {"crc6f_hr_timesheetlogid": rid, "crc6f_employeeid": emp, "crc6f_workdate": day,
            "crc6f_projectid": "P1", "crc6f_taskid": task, "crc6f_taskname": "Build", "crc6f_hoursworked": hours}


BASE_TABLES = {
    "crc6f_table12s": [_person("EMP001", "Asha"), _person("EMP003", "Mina"), _person("EMP015", "Kiran"),
                       _person("EMP016", "Devi")],
    "crc6f_hr_login_detailses": [_login(1, "Asha", "L3"), _login(3, "Mina", "L2"), _login(15, "Kiran"),
                                 _login(16, "Devi")],
    "crc6f_hierarchies": [{"crc6f_employeeid": "EMP015", "crc6f_managerid": "EMP003"},
                          {"crc6f_employeeid": "EMP016", "crc6f_managerid": "EMP003"}],
    "employee_shift_settings": [{"employee_id": "EMP015", "shift_start": "09:00", "shift_end": "19:00",
                                 "grace_minutes": 15, "work_week": "mon-sat"}],
    "crc6f_hr_timesheetlogs": [
        _log("TL-1", "EMP015", "2026-12-07", 8.0, "T1"),
        _log("TL-2", "EMP015", "2026-12-07", 4.5, "T2"),   # the timer that ran past shift end
        _log("TL-3", "EMP015", "2026-12-05", 9.0, "T1"),
    ],
}


class Resp:
    status_code = 200

    def __init__(self, rows):
        self._rows = rows

    def json(self):
        return self._rows


class Session:
    """GET only, over a mutable copy of the tables (so a test can 'fix' a row in the app)."""

    def __init__(self, tables):
        self.tables = tables

    def get(self, url, params=None, headers=None, timeout=None):
        table = url.rsplit("/", 1)[1]
        q = dict((k, v) for k, v in params if k in ("select", "limit", "offset"))
        rows = list(self.tables.get(table, []))
        for col, cond in params:
            if col in ("select", "limit", "offset", "order"):
                continue
            op, val = cond.split(".", 1)
            test = {"eq": lambda a: a == val, "gte": lambda a: a >= val, "lte": lambda a: a <= val}[op]
            rows = [r for r in rows if test(str(r.get(col)))]
        cols = q["select"].split(",")
        start = int(q["offset"])
        return Resp([{c: r.get(c) for c in cols} for r in rows][start:start + int(q["limit"])])


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, minutes):
        self.t += timedelta(minutes=minutes)


def make(now=NOW, store=None, capture=True, apply=True, shadow=False, ttl=0, session=None):
    """The service as production runs it: real-data repo (GET only), live (not shadow), in-app only, no pilot
    list. The last value returned is kept as None so older call sites that unpack four values still work."""
    tables = copy.deepcopy(BASE_TABLES)
    s = Settings()
    s.data_source, s.global_shadow, s.email_enabled, s.llm_enabled = "supabase", shadow, False, False
    s.socket_server_url, s.run_now = "", True
    s.learning_capture, s.learning_apply = capture, apply
    clock = Clock(now)
    repo = SupabaseReadOnlyRepo(RestReader("http://test.local", "k", session=session or Session(tables), ttl_seconds=ttl), IST)
    rt = Runtime(settings=s, repo=repo, store=store or MemoryStore(), clock=clock)
    return rt, clock, tables, None


def cases(rt, sid, emp=None):
    return [w for w in rt.store.list_workflows(limit=5000)
            if w["scenario_id"] == sid and (emp is None or w.get("employee_id") == emp)]


def notes_for(rt, emp, wid=None):
    return [n for n in rt.store.recent_notifications(5000)
            if n["recipient_id"] == emp and (wid is None or n.get("workflow_id") == wid)]
