"""Read-only access to the existing OfficeHub360 tables.

EVERY query against an application table lives in this file, and every one is
a SELECT. The database role used here (officehub_agent) has no write grants on
these tables, so even a bug cannot modify the app's data.
"""
from __future__ import annotations

import time as _time
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Dict, List, Optional

from ..domain.shift import ShiftBook
from .pg import Pg


def _norm_id(v: Any) -> str:
    return str(v or "").strip().upper()


def _epoch_to_local(v: Any, tz: tzinfo) -> Optional[datetime]:
    try:
        ts = int(float(v))
        if ts <= 0:
            return None
        return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(tz)
    except (TypeError, ValueError):
        return None


def _hours_between(a: Any, b: Any) -> Optional[float]:
    if not isinstance(a, datetime) or not isinstance(b, datetime):
        return None
    if (a.tzinfo is None) != (b.tzinfo is None):
        a, b = a.replace(tzinfo=None), b.replace(tzinfo=None)
    return round(max(0.0, (b - a).total_seconds() / 3600), 2)


def _hms_to_local(day: date, v: Any, tz: tzinfo) -> Optional[datetime]:
    """Attendance stores IST wall-clock strings like '10:04:12' (or ISO)."""
    s = str(v or "").strip()
    if not s:
        return None
    try:
        if "T" in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return dt.astimezone(tz) if dt.tzinfo else dt.replace(tzinfo=tz)
        parts = [int(p) for p in s.split(":")[:3]]
        while len(parts) < 3:
            parts.append(0)
        return datetime(day.year, day.month, day.day, parts[0], parts[1], parts[2], tzinfo=tz)
    except Exception:
        return None


class ReadOnlyRepo:
    """Interface shared by the Postgres and demo implementations."""

    tz: tzinfo

    def employees(self) -> List[Dict[str, Any]]: ...
    def access_levels(self) -> Dict[str, Dict[str, Any]]: ...
    def shift_book(self) -> ShiftBook: ...
    def holiday_on(self, day: date) -> Optional[str]: ...
    def attendance_on(self, day: date) -> Dict[str, Dict[str, Any]]: ...
    def leaves_overlapping(self, start: date, end: date) -> List[Dict[str, Any]]: ...
    def permissions_on(self, day: date) -> List[Dict[str, Any]]: ...
    def managers(self) -> Dict[str, List[str]]: ...
    def open_tasks(self, employee_id: str, due_until: date) -> List[Dict[str, Any]]: ...
    def hours_logged(self, day: date) -> Dict[str, float]: ...

    # ---- history & extra modules (self-learning plan, Document 1 section 3) ----
    # employee_id=None means "everyone" so a daily scan is one query, not N.
    def attendance_history(self, employee_id: Optional[str], days: int,
                           end: Optional[date] = None) -> List[Dict[str, Any]]: ...
    def leave_decisions_history(self, manager_id: Optional[str], days: int,
                                end: Optional[date] = None) -> List[Dict[str, Any]]: ...
    def permission_history(self, employee_id: Optional[str], days: int,
                           end: Optional[date] = None) -> List[Dict[str, Any]]: ...
    def task_velocity(self, scope_id: str, weeks: int, end: Optional[date] = None) -> Dict[str, Any]: ...
    def leave_balance(self, employee_id: str) -> Dict[str, Any]: ...
    def compoff_balance(self, employee_id: Optional[str] = None) -> List[Dict[str, Any]]: ...
    def assets_for(self, employee_id: Optional[str] = None) -> List[Dict[str, Any]]: ...
    def onboarding_status(self, employee_id: Optional[str] = None) -> List[Dict[str, Any]]: ...
    def faceauth_failures(self, day: date) -> List[Dict[str, Any]]: ...
    def projects(self) -> List[Dict[str, Any]]: ...
    def all_open_tasks(self) -> List[Dict[str, Any]]: ...
    def hours_logged_between(self, start: date, end: date) -> Dict[str, Dict[str, float]]: ...
    def join_dates(self) -> Dict[str, Optional[date]]: ...


def _hist_window(days: int, end: Optional[date], tz: tzinfo):
    """Inclusive [start, end] covering `days` calendar days ending at `end` (default today)."""
    end = end or datetime.now(tz).date()
    return end - timedelta(days=max(1, int(days)) - 1), end


class PostgresReadOnlyRepo(ReadOnlyRepo):
    def __init__(self, pg: Pg, tz: tzinfo):
        self.pg = pg
        self.tz = tz

    def employees(self):
        rows = self.pg.all(
            """SELECT crc6f_employeeid AS employee_id, crc6f_firstname AS first_name,
                      crc6f_lastname AS last_name, crc6f_email AS email,
                      crc6f_department AS department, crc6f_designation AS designation,
                      COALESCE(crc6f_activeflag, TRUE) AS active
                 FROM public.crc6f_table12s"""
        )
        out = []
        for r in rows:
            first = (r.get("first_name") or "").strip()
            last = (r.get("last_name") or "").strip()
            out.append({
                "employee_id": _norm_id(r["employee_id"]),
                "first_name": first or _norm_id(r["employee_id"]),
                "name": (f"{first} {last}".strip() or _norm_id(r["employee_id"])),
                "email": (r.get("email") or "").strip(),
                "department": r.get("department"),
                "designation": r.get("designation"),
                "active": bool(r.get("active")),
            })
        return out

    def access_levels(self):
        rows = self.pg.all(
            """SELECT crc6f_userid AS employee_id, crc6f_accesslevel AS level,
                      crc6f_user_status AS status
                 FROM public.crc6f_hr_login_detailses WHERE crc6f_userid IS NOT NULL"""
        )
        out = {}
        for r in rows:
            lvl = str(r.get("level") or "L1").strip().upper().replace(" ", "")
            out[_norm_id(r["employee_id"])] = {"level": lvl if lvl in ("L1", "L2", "L3", "L4", "L5") else "L1",
                                              "status": str(r.get("status") or "active").lower()}
        return out

    def shift_book(self):
        try:
            emp_rows = self.pg.all(
                """SELECT employee_id, shift_start::text AS shift_start, shift_end::text AS shift_end,
                          grace_minutes, tolerance_minutes, work_week, preset_id::text AS preset_id
                     FROM public.employee_shift_settings"""
            )
        except Exception:  # older DBs without tolerance/preset columns
            emp_rows = self.pg.all(
                """SELECT employee_id, shift_start::text AS shift_start, shift_end::text AS shift_end,
                          grace_minutes, work_week FROM public.employee_shift_settings"""
            )
        try:
            presets = self.pg.all(
                """SELECT id::text AS id, name, shift_start::text AS shift_start, shift_end::text AS shift_end,
                          work_week, grace_minutes, tolerance_minutes FROM public.shift_presets"""
            )
        except Exception:
            presets = []
        return ShiftBook(emp_rows, presets)

    def holiday_on(self, day):
        r = self.pg.one("SELECT crc6f_holidayname AS name FROM public.crc6f_hr_holidayses WHERE crc6f_date = %s", (day,))
        return r["name"] if r else None

    def attendance_on(self, day):
        out: Dict[str, Dict[str, Any]] = {}
        for r in self.pg.all(
            """SELECT crc6f_employeeid AS employee_id, crc6f_checkin::text AS checkin,
                      crc6f_checkout::text AS checkout, crc6f_status AS status
                 FROM public.crc6f_table13s WHERE crc6f_date = %s""", (day,)
        ):
            emp = _norm_id(r["employee_id"])
            out[emp] = {
                "checkin_at": _hms_to_local(day, r.get("checkin"), self.tz),
                "checkout_at": _hms_to_local(day, r.get("checkout"), self.tz),
                "status": r.get("status"),
                "active": False,
            }
        for r in self.pg.all(
            """SELECT crc6f_employeeid AS employee_id, crc6f_checkin_timestamp AS cin,
                      crc6f_checkout_timestamp AS cout
                 FROM public.crc6f_hr_loginactivitytbs WHERE crc6f_date = %s""", (day,)
        ):
            emp = _norm_id(r["employee_id"])
            cin = _epoch_to_local(r.get("cin"), self.tz)
            cout = _epoch_to_local(r.get("cout"), self.tz)
            snap = out.setdefault(emp, {"checkin_at": None, "checkout_at": None, "status": None, "active": False})
            if cin and snap["checkin_at"] is None:
                snap["checkin_at"] = cin
            snap["active"] = bool(cin and not cout)
            snap["last_session_start"] = cin
            if cout:
                snap["checkout_at"] = cout
        return out

    def leaves_overlapping(self, start, end):
        rows = self.pg.all(
            """SELECT crc6f_leaveid AS leave_id, crc6f_employeeid AS employee_id, crc6f_leavetype AS leave_type,
                      crc6f_startdate AS start_date, crc6f_enddate AS end_date, crc6f_totaldays AS total_days,
                      COALESCE(crc6f_dayduration, 'Full Day') AS day_duration, crc6f_status AS status,
                      crc6f_reason AS reason, created_at
                 FROM public.crc6f_table14s
                WHERE crc6f_startdate <= %s AND crc6f_enddate >= %s""", (end, start)
        )
        for r in rows:
            r["employee_id"] = _norm_id(r["employee_id"])
            r["status"] = str(r.get("status") or "pending").strip().lower()
            r["total_days"] = float(r["total_days"]) if r.get("total_days") is not None else None
        return rows

    def permissions_on(self, day):
        rows = self.pg.all(
            """SELECT crc6f_permission_code AS code, crc6f_employeeid AS employee_id, crc6f_date AS date,
                      crc6f_starttime::text AS start_time, crc6f_endtime::text AS end_time,
                      crc6f_status AS status, crc6f_reason AS reason, crc6f_pausedat AS paused_at
                 FROM public.crc6f_permissions WHERE crc6f_date = %s""", (day,)
        )
        for r in rows:
            r["employee_id"] = _norm_id(r["employee_id"])
            r["status"] = str(r.get("status") or "pending").strip().lower()
            r["start_time"] = str(r["start_time"])[:5]
            r["end_time"] = str(r["end_time"])[:5]
        return rows

    def managers(self):
        out: Dict[str, List[str]] = {}
        for r in self.pg.all("SELECT crc6f_employeeid AS e, crc6f_managerid AS m FROM public.crc6f_hierarchies"):
            out.setdefault(_norm_id(r["e"]), []).append(_norm_id(r["m"]))
        return out

    def open_tasks(self, employee_id, due_until):
        return self.pg.all(
            """SELECT crc6f_taskid AS task_id, crc6f_taskname AS name, crc6f_duedate AS due_date,
                      crc6f_taskpriority AS priority, crc6f_projectid AS project_id
                 FROM public.crc6f_hr_taskdetailses
                WHERE upper(crc6f_assignedto) = %s AND crc6f_duedate IS NOT NULL AND crc6f_duedate <= %s
                  AND lower(coalesce(crc6f_taskstatus,'')) NOT IN ('done','completed','closed')
                ORDER BY crc6f_duedate LIMIT 10""", (_norm_id(employee_id), due_until)
        )

    def hours_logged(self, day):
        rows = self.pg.all(
            """SELECT crc6f_employeeid AS e, COALESCE(SUM(crc6f_hoursworked),0) AS h
                 FROM public.crc6f_hr_timesheetlogs WHERE crc6f_workdate = %s GROUP BY 1""", (day,)
        )
        return {_norm_id(r["e"]): float(r["h"]) for r in rows}

    # ------------------------------------------------- history / extra modules
    def attendance_history(self, employee_id, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        sql = ("""SELECT crc6f_employeeid AS employee_id, crc6f_date AS day, crc6f_checkin::text AS checkin,
                         crc6f_checkout::text AS checkout, crc6f_status AS status
                    FROM public.crc6f_table13s WHERE crc6f_date BETWEEN %s AND %s""")
        args: list = [start, end]
        if employee_id:
            sql += " AND upper(crc6f_employeeid) = %s"
            args.append(_norm_id(employee_id))
        out = []
        for r in self.pg.all(sql + " ORDER BY crc6f_date", args):
            day = r["day"] if isinstance(r["day"], date) else date.fromisoformat(str(r["day"])[:10])
            out.append({"employee_id": _norm_id(r["employee_id"]), "date": day,
                        "checkin_at": _hms_to_local(day, r.get("checkin"), self.tz),
                        "checkout_at": _hms_to_local(day, r.get("checkout"), self.tz), "status": r.get("status")})
        return out

    def leave_decisions_history(self, manager_id, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        sql = ("""SELECT crc6f_leaveid AS leave_id, crc6f_employeeid AS employee_id, crc6f_approvedby AS approver_id,
                         crc6f_leavetype AS leave_type, crc6f_status AS status, crc6f_startdate AS start_date,
                         crc6f_totaldays AS total_days, created_at, updated_at AS decided_at
                    FROM public.crc6f_table14s
                   WHERE created_at::date BETWEEN %s AND %s""")
        args: list = [start, end]
        if manager_id:
            sql += " AND upper(crc6f_approvedby) = %s"
            args.append(_norm_id(manager_id))
        rows = self.pg.all(sql, args)
        for r in rows:
            r["employee_id"] = _norm_id(r["employee_id"])
            r["approver_id"] = _norm_id(r.get("approver_id")) or None
            r["status"] = str(r.get("status") or "pending").strip().lower()
            r["total_days"] = float(r["total_days"]) if r.get("total_days") is not None else None
            r["hours_to_decide"] = _hours_between(r.get("created_at"), r.get("decided_at")) if r["status"] != "pending" else None
        return rows

    def permission_history(self, employee_id, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        sql = ("""SELECT crc6f_permission_code AS code, crc6f_employeeid AS employee_id, crc6f_date AS date,
                         crc6f_starttime::text AS start_time, crc6f_endtime::text AS end_time,
                         crc6f_status AS status, crc6f_reason AS reason
                    FROM public.crc6f_permissions WHERE crc6f_date BETWEEN %s AND %s""")
        args: list = [start, end]
        if employee_id:
            sql += " AND upper(crc6f_employeeid) = %s"
            args.append(_norm_id(employee_id))
        rows = self.pg.all(sql + " ORDER BY crc6f_date", args)
        for r in rows:
            r["employee_id"] = _norm_id(r["employee_id"])
            r["status"] = str(r.get("status") or "pending").strip().lower()
            r["start_time"] = str(r["start_time"])[:5]
            r["end_time"] = str(r["end_time"])[:5]
        return rows

    def task_velocity(self, scope_id, weeks, end=None):
        start, end = _hist_window(int(weeks) * 7, end, self.tz)
        sid = _norm_id(scope_id)
        rows = self.pg.all(
            """SELECT date_trunc('week', updated_at)::date AS wk, count(*) AS n
                 FROM public.crc6f_hr_taskdetailses
                WHERE lower(coalesce(crc6f_taskstatus,'')) IN ('done','completed','closed')
                  AND updated_at::date BETWEEN %s AND %s
                  AND (upper(crc6f_projectid) = %s OR upper(crc6f_assignedto) = %s
                       OR crc6f_projectid IN (SELECT crc6f_projectid FROM public.crc6f_hr_projectheaders
                                               WHERE upper(crc6f_manager) = %s))
                GROUP BY 1 ORDER BY 1""", (start, end, sid, sid, sid))
        by_week = {str(r["wk"]): int(r["n"]) for r in rows}
        total = sum(by_week.values())
        return {"scope_id": sid, "weeks": int(weeks), "closed_by_week": by_week,
                "closed_total": total, "per_week": round(total / max(1, int(weeks)), 2)}

    def leave_balance(self, employee_id):
        r = self.pg.one(
            """SELECT crc6f_cl AS cl, crc6f_sl AS sl, crc6f_compoff AS compoff, crc6f_total AS total,
                      crc6f_actualtotal AS actual_total, crc6f_leaveallocationtype AS allocation_type
                 FROM public.crc6f_hr_leavemangements WHERE upper(crc6f_employeeid) = %s""", (_norm_id(employee_id),))
        if not r:
            return {}
        return {k: (float(v) if k != "allocation_type" and v is not None else v) for k, v in r.items()}

    def compoff_balance(self, employee_id=None):
        bal_sql = "SELECT crc6f_employeeid AS e, crc6f_compoff AS c FROM public.crc6f_hr_leavemangements"
        req_sql = ("""SELECT crc6f_employeeid AS e, COALESCE(crc6f_workdate, crc6f_dateworked) AS work_date,
                             crc6f_totaldays AS days, crc6f_approvedon AS approved_on
                        FROM public.crc6f_compensatoryrequests
                       WHERE lower(coalesce(crc6f_status,'')) IN ('approved','accepted')""")
        args: list = []
        if employee_id:
            bal_sql += " WHERE upper(crc6f_employeeid) = %s"
            req_sql += " AND upper(crc6f_employeeid) = %s"
            args.append(_norm_id(employee_id))
        out: Dict[str, Dict[str, Any]] = {}
        for r in self.pg.all(bal_sql, args):
            out[_norm_id(r["e"])] = {"employee_id": _norm_id(r["e"]), "balance": float(r["c"] or 0), "earned": []}
        for r in self.pg.all(req_sql + " ORDER BY 2", args):
            row = out.setdefault(_norm_id(r["e"]), {"employee_id": _norm_id(r["e"]), "balance": 0.0, "earned": []})
            row["earned"].append({"work_date": r.get("work_date"), "days": float(r.get("days") or 1),
                                  "approved_on": r.get("approved_on")})
        return list(out.values())

    def assets_for(self, employee_id=None):
        sql = ("""SELECT crc6f_assetid AS asset_id, crc6f_assetname AS name, crc6f_assetcategory AS category,
                         crc6f_assetstatus AS status, crc6f_employeeid AS employee_id, crc6f_assignedto AS assigned_to,
                         crc6f_assignedon AS assigned_on
                    FROM public.crc6f_hr_assetdetailses WHERE crc6f_employeeid IS NOT NULL""")
        args: list = []
        if employee_id:
            sql += " AND upper(crc6f_employeeid) = %s"
            args.append(_norm_id(employee_id))
        rows = self.pg.all(sql, args)
        for r in rows:
            r["employee_id"] = _norm_id(r["employee_id"])
            r["status"] = str(r.get("status") or "").strip().lower()
        return rows

    def onboarding_status(self, employee_id=None):
        rows = self.pg.all(
            """SELECT crc6f_hr_onboardingid::text AS onboarding_id, crc6f_firstname AS first_name,
                      crc6f_lastname AS last_name, crc6f_email AS email, crc6f_department AS department,
                      crc6f_doj AS doj, crc6f_progresssteps AS progress_step, crc6f_documentsstatus AS documents_status,
                      crc6f_offerpmail AS offer_mail, crc6f_offerpmailreply AS offer_reply,
                      COALESCE(crc6f_convertedtoemployee, FALSE) AS converted
                 FROM public.crc6f_hr_onboardings
                WHERE COALESCE(crc6f_convertedtoemployee, FALSE) = FALSE""")
        for r in rows:
            r["name"] = f"{(r.get('first_name') or '').strip()} {(r.get('last_name') or '').strip()}".strip()
        if employee_id:  # onboarding rows are keyed by email until converted
            emails = {e["email"].lower() for e in self.employees() if e["employee_id"] == _norm_id(employee_id) and e.get("email")}
            rows = [r for r in rows if str(r.get("email") or "").lower() in emails]
        return rows

    def faceauth_failures(self, day):
        """No failure log exists; the app persists the re-verification state per employee
        (backend/face_auth_alert_scheduler.py). overdue/missed while checked in = failing."""
        try:
            rows = self.pg.all(
                """SELECT crc6f_employeeid AS employee_id, crc6f_lastfaceverifiedat AS last_verified_at,
                          lower(coalesce(crc6f_lastfacealertlevel,'')) AS level
                     FROM public.crc6f_table12s
                    WHERE lower(coalesce(crc6f_lastfacealertlevel,'')) IN ('overdue','missed')""")
        except Exception:  # face-auth columns not migrated on this database
            return []
        att = self.attendance_on(day)
        out = []
        for r in rows:
            emp = _norm_id(r["employee_id"])
            if (att.get(emp) or {}).get("active"):
                out.append({"employee_id": emp, "level": r["level"], "last_verified_at": r.get("last_verified_at")})
        return out

    def projects(self):
        rows = self.pg.all(
            """SELECT crc6f_projectid AS project_id, crc6f_projectname AS name, crc6f_manager AS manager_id,
                      crc6f_startdate AS start_date, crc6f_enddate AS end_date, crc6f_projectstatus AS status
                 FROM public.crc6f_hr_projectheaders""")
        for r in rows:
            r["manager_id"] = _norm_id(r.get("manager_id")) or None
            r["status"] = str(r.get("status") or "active").strip().lower()
        return rows

    def all_open_tasks(self):
        rows = self.pg.all(
            """SELECT crc6f_taskid AS task_id, crc6f_taskname AS name, crc6f_assignedto AS assignee_id,
                      crc6f_duedate AS due_date, crc6f_projectid AS project_id, crc6f_taskpriority AS priority,
                      crc6f_taskstatus AS status
                 FROM public.crc6f_hr_taskdetailses
                WHERE lower(coalesce(crc6f_taskstatus,'')) NOT IN ('done','completed','closed')""")
        for r in rows:
            r["assignee_id"] = _norm_id(r.get("assignee_id")) or None
        return rows

    def hours_logged_between(self, start, end):
        out: Dict[str, Dict[str, float]] = {}
        for r in self.pg.all(
            """SELECT crc6f_employeeid AS e, crc6f_workdate AS d, COALESCE(SUM(crc6f_hoursworked),0) AS h
                 FROM public.crc6f_hr_timesheetlogs WHERE crc6f_workdate BETWEEN %s AND %s GROUP BY 1, 2""", (start, end)):
            out.setdefault(_norm_id(r["e"]), {})[str(r["d"])[:10]] = float(r["h"])
        return out

    def join_dates(self):
        return {_norm_id(r["e"]): r.get("doj") for r in
                self.pg.all("SELECT crc6f_employeeid AS e, crc6f_doj AS doj FROM public.crc6f_table12s")}

    # ---------------------------------------------------------------- safety
    def assert_read_only(self) -> bool:
        """Prove at startup that the role cannot write to an app table."""
        try:
            self.pg.execute("UPDATE public.crc6f_table13s SET crc6f_status = crc6f_status WHERE FALSE")
        except Exception as exc:
            if "permission denied" in str(exc).lower():
                return True
            raise
        return False


class CachedRepo(ReadOnlyRepo):
    """Memoises repo reads for a few seconds so one tick never repeats a query."""

    def __init__(self, inner: ReadOnlyRepo, ttl_seconds: float = 20.0):
        self._inner = inner
        self._ttl = ttl_seconds
        self._cache: Dict[Any, Any] = {}
        self.tz = inner.tz

    def _get(self, key, fn):
        hit = self._cache.get(key)
        now = _time.monotonic()
        if hit and now - hit[0] < self._ttl:
            return hit[1]
        val = fn()
        self._cache[key] = (now, val)
        return val

    def invalidate(self):
        """Drop this cache and, when the repo underneath has its own (the Supabase reader), that one too."""
        self._cache.clear()
        inner = getattr(self._inner, "invalidate", None)
        if callable(inner):
            inner()

    def employees(self): return self._get(("emp",), self._inner.employees)
    def access_levels(self): return self._get(("acl",), self._inner.access_levels)
    def shift_book(self): return self._get(("shift",), self._inner.shift_book)
    def holiday_on(self, day): return self._get(("hol", day), lambda: self._inner.holiday_on(day))
    def attendance_on(self, day): return self._get(("att", day), lambda: self._inner.attendance_on(day))
    def leaves_overlapping(self, s, e): return self._get(("lv", s, e), lambda: self._inner.leaves_overlapping(s, e))
    def permissions_on(self, day): return self._get(("perm", day), lambda: self._inner.permissions_on(day))
    def managers(self): return self._get(("mgr",), self._inner.managers)
    def open_tasks(self, emp, until): return self._get(("task", emp, until), lambda: self._inner.open_tasks(emp, until))
    def hours_logged(self, day): return self._get(("hrs", day), lambda: self._inner.hours_logged(day))
    def attendance_history(self, emp, days, end=None):
        return self._get(("atth", emp, days, end), lambda: self._inner.attendance_history(emp, days, end))
    def leave_decisions_history(self, mgr, days, end=None):
        return self._get(("lvh", mgr, days, end), lambda: self._inner.leave_decisions_history(mgr, days, end))
    def permission_history(self, emp, days, end=None):
        return self._get(("prmh", emp, days, end), lambda: self._inner.permission_history(emp, days, end))
    def task_velocity(self, scope_id, weeks, end=None):
        return self._get(("vel", scope_id, weeks, end), lambda: self._inner.task_velocity(scope_id, weeks, end))
    def leave_balance(self, emp): return self._get(("lbal", emp), lambda: self._inner.leave_balance(emp))
    def compoff_balance(self, emp=None): return self._get(("cbal", emp), lambda: self._inner.compoff_balance(emp))
    def assets_for(self, emp=None): return self._get(("asset", emp), lambda: self._inner.assets_for(emp))
    def onboarding_status(self, emp=None): return self._get(("onb", emp), lambda: self._inner.onboarding_status(emp))
    def faceauth_failures(self, day): return self._get(("face", day), lambda: self._inner.faceauth_failures(day))
    def projects(self): return self._get(("proj",), self._inner.projects)
    def all_open_tasks(self): return self._get(("tasks",), self._inner.all_open_tasks)
    def hours_logged_between(self, s, e): return self._get(("hrsb", s, e), lambda: self._inner.hours_logged_between(s, e))
    def join_dates(self): return self._get(("doj",), self._inner.join_dates)

    def __getattr__(self, item):
        return getattr(self._inner, item)
