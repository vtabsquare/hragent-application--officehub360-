"""Read-only access to the app's REAL data through Supabase's web API.

Used when AGENTS_DATA_SOURCE=supabase. Safety rules, enforced in code:
  * the only HTTP call that exists here is GET (PostgREST turns that into SELECT),
  * only the tables and columns listed in TABLES can be asked for (never the
    password column, never "*"),
  * the agents' own notes are kept in their own memory store (agents/db/sqlite_store.py), so nothing at
    all is written to the app's tables,
  * verification reads can be made fresh: invalidate() drops every cached read, so a re-check after a
    person says "fixed it" looks at the data as it is now, not as it was 45 seconds ago.

The rows are also normalised to the shapes the agents expect, because the app
stores a task's assignee as "EMP001:Full Name[, ...]", a project's manager as a
name, and some asset owners as "EMP-001".
"""
from __future__ import annotations

import re
import threading
import time as _time
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..domain.shift import ShiftBook
from .readonly_repo import ReadOnlyRepo, _epoch_to_local, _hist_window, _hms_to_local, _hours_between

TABLES: Dict[str, Tuple[str, ...]] = {
    "crc6f_table12s": ("crc6f_table12id", "crc6f_employeeid", "crc6f_firstname", "crc6f_lastname", "crc6f_email",
                       "crc6f_department", "crc6f_designation", "crc6f_activeflag", "crc6f_doj",
                       "crc6f_lastfaceverifiedat", "crc6f_lastfacealertlevel", "crc6f_employeeflag",
                       "crc6f_faceauthrequired"),
    "crc6f_hr_login_detailses": ("crc6f_hr_login_detailsid", "crc6f_username", "crc6f_userid", "crc6f_accesslevel",
                                 "crc6f_user_status", "crc6f_loginattempts", "crc6f_last_login"),
    "employee_shift_settings": ("employee_id", "shift_start", "shift_end", "grace_minutes", "tolerance_minutes",
                                "work_week", "preset_id", "updated_at"),
    "shift_presets": ("id", "name", "shift_start", "shift_end", "work_week", "grace_minutes", "tolerance_minutes"),
    "crc6f_hr_holidayses": ("crc6f_hr_holidaysid", "crc6f_date", "crc6f_holidayname"),
    "crc6f_table13s": ("crc6f_table13id", "crc6f_employeeid", "crc6f_date", "crc6f_checkin", "crc6f_checkout",
                       "crc6f_status", "crc6f_duration_intext", "crc6f_attendanceid"),
    "crc6f_hr_loginactivitytbs": ("crc6f_hr_loginactivitytbid", "crc6f_employeeid", "crc6f_date",
                                  "crc6f_checkin_timestamp", "crc6f_checkout_timestamp",
                                  "crc6f_checkinlocation"),
    "crc6f_table14s": ("crc6f_table14id", "crc6f_leaveid", "crc6f_employeeid", "crc6f_leavetype", "crc6f_startdate",
                       "crc6f_enddate", "crc6f_totaldays", "crc6f_dayduration", "crc6f_status", "crc6f_reason",
                       "crc6f_approvedby", "crc6f_rejectionreason", "created_at", "updated_at"),
    "crc6f_permissions": ("crc6f_permissionid", "crc6f_permission_code", "crc6f_employeeid", "crc6f_date",
                          "crc6f_starttime", "crc6f_endtime", "crc6f_status", "crc6f_reason", "crc6f_pausedat",
                          "crc6f_approvedby", "crc6f_rejectionreason", "crc6f_compensationmode", "crc6f_makeupdate",
                          "crc6f_compensationhours", "crc6f_compensated", "crc6f_appliedby",
                          "crc6f_appliedforothers", "created_at",
                          # 18 plan P1 (read only when the 018 SQL has been run, see all_permissions)
                          "crc6f_compensatedhours", "crc6f_compensationstatus"),
    "crc6f_compensatoryrequests": ("crc6f_compensatoryrequestid", "crc6f_employeeid", "crc6f_workdate",
                                   "crc6f_dateworked", "crc6f_totaldays", "crc6f_status", "crc6f_approvedby",
                                   "crc6f_approvedon", "crc6f_credited", "created_at"),
    "crc6f_hr_leavemangements": ("crc6f_hr_leavemangementid", "crc6f_employeeid", "crc6f_cl", "crc6f_sl",
                                 "crc6f_compoff", "crc6f_total", "crc6f_actualtotal", "crc6f_leaveallocationtype"),
    "crc6f_hierarchies": ("crc6f_hr_hierarchyid", "crc6f_employeeid", "crc6f_managerid"),
    "crc6f_hr_timesheetlogs": ("crc6f_hr_timesheetlogid", "crc6f_employeeid", "crc6f_workdate", "crc6f_projectid",
                               "crc6f_taskid", "crc6f_taskname", "crc6f_hoursworked"),
    "crc6f_hr_taskdetailses": ("crc6f_hr_taskdetailsid", "crc6f_taskid", "crc6f_taskname", "crc6f_taskdescription",
                               "crc6f_taskpriority", "crc6f_taskstatus", "crc6f_assignedto", "crc6f_duedate",
                               "crc6f_projectid", "created_at", "updated_at", "crc6f_phaseplan", "crc6f_development",
                               "crc6f_testing", "crc6f_deployment"),
    "crc6f_hr_projectheaders": ("crc6f_hr_projectheaderid", "crc6f_projectid", "crc6f_projectname", "crc6f_client",
                                "crc6f_manager", "crc6f_startdate", "crc6f_enddate", "crc6f_projectstatus",
                                "crc6f_estimationcost", "crc6f_projectdescription"),
    "crc6f_hr_projectcontributorses": ("crc6f_hr_projectcontributorsid", "crc6f_projectid", "crc6f_employeeid",
                                       "crc6f_billingtype", "crc6f_hourlyrate"),
    "crc6f_hr_clients": ("crc6f_hr_clientsid", "crc6f_clientid", "crc6f_clientname", "crc6f_companyname",
                         "crc6f_email", "crc6f_phone"),
    "crc6f_hr_assetdetailses": ("crc6f_hr_assetdetailsid", "crc6f_assetid", "crc6f_assetname", "crc6f_serialnumber",
                                "crc6f_assetcategory", "crc6f_assetstatus", "crc6f_assignedto", "crc6f_employeeid",
                                "crc6f_assignedon"),
    "crc6f_hr_onboardings": ("crc6f_hr_onboardingid", "crc6f_firstname", "crc6f_lastname", "crc6f_email",
                             "crc6f_department", "crc6f_doj", "crc6f_progresssteps", "crc6f_documentsstatus",
                             "crc6f_offerpmail", "crc6f_offerpmailreply", "crc6f_convertedtoemployee"),
    # 11 plan, phase 3 and interns: reads only, nothing secret
    "role_permissions": ("role_key", "permission_type", "permission_key", "enabled"),
    "crc6f_hr_interndetailses": ("crc6f_hr_interndetailsid", "crc6f_internid", "crc6f_employeeid",
                                 "crc6f_unpaidstart", "crc6f_unpaidend", "crc6f_paidtrainingstart",
                                 "crc6f_paidtrainingend", "crc6f_paidtrainingsalary", "crc6f_probationstart",
                                 "crc6f_probationend", "crc6f_probationsalary", "crc6f_postprobstart",
                                 "crc6f_postprobend", "crc6f_postprobsalary"),
}
# 16 plan, F3: read by the prompt box only, and only after migration 008 gave read access. Nothing breaks without it.
EXTRA_TABLES: Dict[str, Tuple[str, ...]] = {
    "crc6f_hr_projectdetailses": ("crc6f_hr_projectdetailsid", "crc6f_projectid", "crc6f_boardid", "crc6f_boardname",
                                  "crc6f_boarddescription", "crc6f_boardstatus", "crc6f_updatedate"),
    "crc6f_hr_projectcolumns": ("crc6f_hr_projectcolumnid", "crc6f_boardid", "crc6f_columnname"),
    "crc6f_hr_onboardingprogresslogs": ("crc6f_hr_onboardingprogresslogid", "crc6f_onboardingid", "crc6f_progresssteps",
                                        "crc6f_stagenumber", "crc6f_timestamps"),
}
PHASES = (("plan", "crc6f_phaseplan"), ("development", "crc6f_development"), ("testing", "crc6f_testing"),
          ("deployment", "crc6f_deployment"))
INTERN_PHASES = (("Unpaid internship", "unpaid", None), ("Paid internship", "paidtraining", "paidtraining"),
                 ("Probation", "probation", "probation"), ("Post probation", "postprob", "postprob"))

DONE_STATUSES = ("done", "completed", "closed", "cancelled", "canceled")
PAGE = 1000


def _hand_code(row: Dict[str, Any]) -> str:
    """The status an admin chose for this day (P, HL or A), or the stored one; "" when the hours decide."""
    m = re.search(r"\[MANUAL:(\w+)\]", str(row.get("crc6f_duration_intext") or ""))
    code = (m.group(1) if m else str(row.get("crc6f_status") or "")).strip().upper()
    return {"H": "HL"}.get(code, code) if code in ("P", "HL", "H", "A") else ""


def _by_hand(row: Dict[str, Any]) -> bool:
    """An admin marked this day by hand: the stored 09:00-18:00 are placeholders, unless real times were given."""
    text = str(row.get("crc6f_duration_intext") or "").upper()
    return "[MANUAL" in text and "[TIMES]" not in text


class RestReader:
    """GET-only client for the allow-listed tables."""

    def __init__(self, url: str, key: str, session: Any = None, ttl_seconds: float = 45.0):
        if not url or not key:
            raise RuntimeError("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set "
                               "(required when AGENTS_DATA_SOURCE=supabase)")
        if session is None:
            import requests

            session = requests.Session()
        self._base = url.rstrip("/") + "/rest/v1/"
        self._headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        self._session = session
        self._ttl = ttl_seconds
        self._cache: Dict[Any, Tuple[float, list]] = {}
        self._lock = threading.RLock()
        self.fetches = 0  # real network reads made so far (a test and the health check can see fresh reads happen)

    def invalidate(self) -> None:
        """Forget every cached read: the next read of any table goes to Supabase."""
        with self._lock:
            self._cache.clear()

    def rows(self, table: str, columns: Sequence[str] = (), filters: Sequence[Tuple[str, str]] = ()) -> List[Dict[str, Any]]:
        allowed = TABLES.get(table) or EXTRA_TABLES.get(table)
        if not allowed:
            raise PermissionError(f"table {table!r} is not on the agents' read list")
        cols = tuple(columns) or allowed
        extra = [c for c in cols if c not in allowed] + [c for c, _ in filters if c not in allowed]
        if extra:
            raise PermissionError(f"column(s) {extra} of {table} are not on the agents' read list")
        key = (table, cols, tuple(filters))
        with self._lock:
            hit = self._cache.get(key)
            if hit and _time.monotonic() - hit[0] < self._ttl:
                return hit[1]
            out: List[Dict[str, Any]] = []
            while True:
                params = [("select", ",".join(cols)), ("order", allowed[0]), ("limit", str(PAGE)),
                          ("offset", str(len(out)))] + list(filters)
                self.fetches += 1
                resp = self._session.get(self._base + table, params=params, headers=self._headers, timeout=30)
                if resp.status_code >= 300:
                    raise RuntimeError(f"read of {table} failed: HTTP {resp.status_code}")
                batch = resp.json()
                out.extend(batch)
                if len(batch) < PAGE:
                    break
            self._cache[key] = (_time.monotonic(), out)
            return out


_COMP_COLUMNS_018 = ("crc6f_compensatedhours", "crc6f_compensationstatus")


# ---------------------------------------------------------------- normalising
def norm_id(v: Any) -> str:
    s = str(v or "").strip().upper()
    return re.sub(r"^EMP-(\d+)$", r"EMP\1", s)


def _date(v: Any) -> Optional[date]:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _ts(v: Any) -> Optional[datetime]:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _name_key(v: Any) -> str:
    return re.sub(r"[^a-z]", "", str(v or "").lower())


def _num(v: Any) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


class SupabaseReadOnlyRepo(ReadOnlyRepo):
    #: scenarios/extended.py only registers its checks for repos that set this
    extended = True

    def __init__(self, reader: RestReader, tz: tzinfo):
        self.api = reader
        self.tz = tz

    def assert_read_only(self) -> bool:
        return True  # by construction: RestReader has no way to write

    def invalidate(self) -> None:
        self.api.invalidate()

    # ------------------------------------------------------------- people
    def employees(self):
        out = []
        for r in self.api.rows("crc6f_table12s"):
            emp = norm_id(r["crc6f_employeeid"])
            first = (r.get("crc6f_firstname") or "").strip()
            last = (r.get("crc6f_lastname") or "").strip()
            out.append({"employee_id": emp, "first_name": first or emp, "name": f"{first} {last}".strip() or emp,
                        "email": (r.get("crc6f_email") or "").strip(), "department": r.get("crc6f_department"),
                        "designation": r.get("crc6f_designation"), "active": r.get("crc6f_activeflag") is not False,
                        "flag": str(r.get("crc6f_employeeflag") or "Employee").strip(), "doj": _date(r.get("crc6f_doj")),
                        "faceauth_required": bool(r.get("crc6f_faceauthrequired")),
                        "face_alert": str(r.get("crc6f_lastfacealertlevel") or "").strip().lower()})
        return out

    def _resolver(self):
        """Turns "EMP001:Name", "EMP-001" or a bare name into an employee id."""
        full: Dict[str, List[str]] = {}
        first: Dict[str, List[str]] = {}
        for e in self.employees():
            full.setdefault(_name_key(e["name"]), []).append(e["employee_id"])
            first.setdefault(_name_key(e["first_name"]), []).append(e["employee_id"])

        def resolve(text: Any) -> Optional[str]:
            s = str(text or "").strip()
            m = re.search(r"EMP-?\d+", s, re.I)
            if m:
                return norm_id(m.group(0))
            key = _name_key(s)
            if not key:
                return None
            for table in (full, first):
                if len(table.get(key, [])) == 1:  # never guess between two people
                    return table[key][0]
            return None

        return resolve

    def _logins(self):
        """(employee id, login row). Linked the way the app links them at sign-in: the login's
        username is the employee's email; its own "USER-..." id is only a fallback."""
        by_email = {e["email"].lower(): e["employee_id"] for e in self.employees() if e.get("email")}
        for r in self.api.rows("crc6f_hr_login_detailses"):
            emp = by_email.get(str(r.get("crc6f_username") or "").strip().lower()) or norm_id(r.get("crc6f_userid"))
            if emp:
                yield emp, r

    def access_levels(self):
        out = {}
        for emp, r in self._logins():
            lvl = str(r.get("crc6f_accesslevel") or "L1").strip().upper().replace(" ", "")
            out[emp] = {"level": lvl if lvl in ("L1", "L2", "L3", "L4", "L5") else "L1",
                        "status": str(r.get("crc6f_user_status") or "active").lower()}
        return out

    def managers(self):
        out: Dict[str, List[str]] = {}
        for r in self.api.rows("crc6f_hierarchies"):
            out.setdefault(norm_id(r["crc6f_employeeid"]), []).append(norm_id(r["crc6f_managerid"]))
        return out

    def join_dates(self):
        return {norm_id(r["crc6f_employeeid"]): _date(r.get("crc6f_doj")) for r in self.api.rows("crc6f_table12s")}

    # --------------------------------------------------------- attendance
    def shift_book(self):
        return ShiftBook(self.api.rows("employee_shift_settings"), self.api.rows("shift_presets"))

    def holiday_on(self, day):
        return next((h["name"] for h in self.holidays() if h["date"] == day), None)

    def holidays(self):
        return [{"date": _date(r.get("crc6f_date")), "name": r.get("crc6f_holidayname")}
                for r in self.api.rows("crc6f_hr_holidayses") if _date(r.get("crc6f_date"))]

    def attendance_on(self, day):
        out: Dict[str, Dict[str, Any]] = {}
        for r in self.api.rows("crc6f_table13s", filters=[("crc6f_date", f"eq.{day}")]):
            out[norm_id(r["crc6f_employeeid"])] = {
                "checkin_at": _hms_to_local(day, r.get("crc6f_checkin"), self.tz),
                "checkout_at": _hms_to_local(day, r.get("crc6f_checkout"), self.tz),
                "status": r.get("crc6f_status"), "active": False, "manual": _by_hand(r)}
        sessions = self.api.rows("crc6f_hr_loginactivitytbs", filters=[("crc6f_date", f"eq.{day}")])
        for r in sorted(sessions, key=lambda x: x.get("crc6f_checkin_timestamp") or 0):
            emp = norm_id(r["crc6f_employeeid"])
            cin = _epoch_to_local(r.get("crc6f_checkin_timestamp"), self.tz)
            cout = _epoch_to_local(r.get("crc6f_checkout_timestamp"), self.tz)
            snap = out.setdefault(emp, {"checkin_at": None, "checkout_at": None, "status": None, "active": False})
            if cin and snap["checkin_at"] is None:
                snap["checkin_at"] = cin
            snap["active"] = bool(cin and not cout)
            snap["last_session_start"] = cin
            # time already worked before this session; the Attendance Monitor's expected checkout uses it
            snap["base_seconds"] = int(r.get("crc6f_base_seconds") or 0)
            if cout and not snap.get("manual"):
                snap["checkout_at"] = cout
        if any(s.get("active") for s in out.values()):
            owed = self._owed_comp_hours(day)
            for emp, s in out.items():
                if s.get("active"):
                    s["owed_comp_hours"] = owed.get(emp, 0.0)
        return out

    def _owed_comp_hours(self, day) -> Dict[str, float]:
        """Permission make-up hours still owed on `day`, as the Attendance Monitor adds them to the expected checkout."""
        owed: Dict[str, float] = {}
        try:
            for p in self.all_permissions():
                if p.get("makeup_date") == day and not p.get("compensated") and p.get("mode") not in ("", "none"):
                    left = p.get("remaining_hours")
                    left = float(p.get("makeup_hours") or 0) if left is None else float(left)
                    owed[p["employee_id"]] = owed.get(p["employee_id"], 0.0) + left
        except Exception:
            return {}
        return owed

    def attendance_history(self, employee_id, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        rows = self.api.rows("crc6f_table13s", filters=[("crc6f_date", f"gte.{start}"), ("crc6f_date", f"lte.{end}")])
        out = []
        for r in rows:
            emp, day = norm_id(r["crc6f_employeeid"]), _date(r.get("crc6f_date"))
            if not day or (employee_id and emp != norm_id(employee_id)):
                continue
            hand = _by_hand(r)  # no real times: leave them out of lateness and hours sums
            out.append({"employee_id": emp, "date": day, "status": r.get("crc6f_status"), "manual": hand,
                        "code": _hand_code(r), "report": str(r.get("crc6f_attendanceid") or "").startswith("SUBMIT-"),
                        "checkin_at": None if hand else _hms_to_local(day, r.get("crc6f_checkin"), self.tz),
                        "checkout_at": None if hand else _hms_to_local(day, r.get("crc6f_checkout"), self.tz)})
        return sorted(out, key=lambda x: x["date"])

    def faceauth_failures(self, day):
        att = self.attendance_on(day)
        out = []
        for r in self.api.rows("crc6f_table12s"):
            level = str(r.get("crc6f_lastfacealertlevel") or "").lower()
            emp = norm_id(r["crc6f_employeeid"])
            if level in ("overdue", "missed") and (att.get(emp) or {}).get("active"):
                out.append({"employee_id": emp, "level": level, "last_verified_at": _ts(r.get("crc6f_lastfaceverifiedat"))})
        return out

    # -------------------------------------------------- leave / permission
    def all_leaves(self):
        out = []
        for r in self.api.rows("crc6f_table14s"):
            out.append({"leave_id": r.get("crc6f_leaveid"), "employee_id": norm_id(r.get("crc6f_employeeid")),
                        "leave_type": r.get("crc6f_leavetype"), "start_date": _date(r.get("crc6f_startdate")),
                        "end_date": _date(r.get("crc6f_enddate")) or _date(r.get("crc6f_startdate")),
                        "total_days": _num(r.get("crc6f_totaldays")),
                        "day_duration": r.get("crc6f_dayduration") or "Full Day",
                        "status": str(r.get("crc6f_status") or "pending").strip().lower(),
                        "reason": r.get("crc6f_reason"), "approver_id": norm_id(r.get("crc6f_approvedby")) or None,
                        "rejection_reason": (r.get("crc6f_rejectionreason") or "").strip(),
                        "created_at": _ts(r.get("created_at")), "updated_at": _ts(r.get("updated_at"))})
        return [x for x in out if x["start_date"]]

    def leaves_overlapping(self, start, end):
        return [dict(x) for x in self.all_leaves() if x["start_date"] <= end and x["end_date"] >= start]

    def leave_decisions_history(self, manager_id, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        out = []
        for x in self.all_leaves():
            created = x["created_at"]
            if not created or not (start <= created.astimezone(self.tz).date() <= end):
                continue
            if manager_id and x["approver_id"] != norm_id(manager_id):
                continue
            decided = x["updated_at"] if x["status"] != "pending" else None
            out.append({**x, "decided_at": decided,
                        "hours_to_decide": _hours_between(created, decided) if decided else None})
        return out

    def all_permissions(self):
        out = []
        cols = TABLES["crc6f_permissions"]
        try:
            rows = self.api.rows("crc6f_permissions", cols)
        except RuntimeError:  # the 018 compensation columns are not in this database yet
            rows = self.api.rows("crc6f_permissions", tuple(c for c in cols if c not in _COMP_COLUMNS_018))
        for r in rows:
            owed = _num(r.get("crc6f_compensationhours")) or 0.0
            done = _num(r.get("crc6f_compensatedhours")) or 0.0
            comp_status = str(r.get("crc6f_compensationstatus") or "").strip().lower()
            out.append({"code": r.get("crc6f_permission_code"), "employee_id": norm_id(r.get("crc6f_employeeid")),
                        "date": _date(r.get("crc6f_date")), "start_time": str(r.get("crc6f_starttime") or "")[:5],
                        "end_time": str(r.get("crc6f_endtime") or "")[:5],
                        "status": str(r.get("crc6f_status") or "pending").strip().lower(),
                        "reason": r.get("crc6f_reason"), "paused_at": r.get("crc6f_pausedat"),
                        "approver_id": norm_id(r.get("crc6f_approvedby")) or None,
                        "rejection_reason": (r.get("crc6f_rejectionreason") or "").strip(),
                        "mode": str(r.get("crc6f_compensationmode") or "").lower(),
                        "makeup_date": _date(r.get("crc6f_makeupdate")),
                        "makeup_hours": _num(r.get("crc6f_compensationhours")),
                        # made up = the old flag, or the 018 status / hours say nothing is owed any more
                        "compensated": bool(r.get("crc6f_compensated")) or comp_status in ("completed", "cancelled", "not_required")
                                       or (owed > 0 and done >= owed - 5 / 60.0),
                        "compensated_hours": done, "remaining_hours": max(0.0, round(owed - done, 2)),
                        "compensation_status": comp_status or None,
                        "applied_by": norm_id(r.get("crc6f_appliedby")) or None,
                        "for_others": bool(r.get("crc6f_appliedforothers")), "created_at": _ts(r.get("created_at"))})
        return [x for x in out if x["date"]]

    def permissions_on(self, day):
        return [dict(p) for p in self.all_permissions() if p["date"] == day]

    def permission_history(self, employee_id, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        rows = [dict(p) for p in self.all_permissions() if start <= p["date"] <= end
                and (not employee_id or p["employee_id"] == norm_id(employee_id))]
        return sorted(rows, key=lambda p: p["date"])

    def compoff_requests(self):
        out = []
        for r in self.api.rows("crc6f_compensatoryrequests"):
            out.append({"employee_id": norm_id(r.get("crc6f_employeeid")),
                        "work_date": _date(r.get("crc6f_workdate")) or _date(r.get("crc6f_dateworked")),
                        "days": _num(r.get("crc6f_totaldays")) or 1.0,
                        "status": str(r.get("crc6f_status") or "pending").strip().lower(),
                        "approver_id": norm_id(r.get("crc6f_approvedby")) or None,
                        "approved_on": _ts(r.get("crc6f_approvedon")), "credited": r.get("crc6f_credited"),
                        "created_at": _ts(r.get("created_at"))})
        return out

    def balances(self):
        return [{"employee_id": norm_id(r.get("crc6f_employeeid")), "cl": _num(r.get("crc6f_cl")),
                 "sl": _num(r.get("crc6f_sl")), "compoff": _num(r.get("crc6f_compoff")),
                 "total": _num(r.get("crc6f_total")), "actual_total": _num(r.get("crc6f_actualtotal")),
                 "allocation_type": r.get("crc6f_leaveallocationtype")}
                for r in self.api.rows("crc6f_hr_leavemangements")]

    def leave_balance(self, employee_id):
        row = next((b for b in self.balances() if b["employee_id"] == norm_id(employee_id)), None)
        return {k: v for k, v in row.items() if k != "employee_id"} if row else {}

    def compoff_balance(self, employee_id=None):
        out: Dict[str, Dict[str, Any]] = {}
        want = norm_id(employee_id) if employee_id else None
        for b in self.balances():
            if not want or b["employee_id"] == want:
                out[b["employee_id"]] = {"employee_id": b["employee_id"], "balance": b["compoff"] or 0.0, "earned": []}
        for r in self.compoff_requests():
            if r["status"] in ("approved", "accepted") and (not want or r["employee_id"] == want):
                row = out.setdefault(r["employee_id"], {"employee_id": r["employee_id"], "balance": 0.0, "earned": []})
                row["earned"].append({"work_date": r["work_date"], "days": r["days"], "approved_on": r["approved_on"]})
        return list(out.values())

    # ------------------------------------------------------- tasks / hours
    def all_tasks(self):
        resolve = self._resolver()
        out = []
        for r in self.api.rows("crc6f_hr_taskdetailses"):
            ids = []
            for part in str(r.get("crc6f_assignedto") or "").split(","):
                emp = resolve(part)
                if emp and emp not in ids:
                    ids.append(emp)
            out.append({"task_id": r.get("crc6f_taskid"), "name": r.get("crc6f_taskname"),
                        "status": str(r.get("crc6f_taskstatus") or "").strip().lower(),
                        "priority": r.get("crc6f_taskpriority"), "due_date": _date(r.get("crc6f_duedate")),
                        "project_id": r.get("crc6f_projectid"), "assignee_ids": ids,
                        "assignee_id": ids[0] if ids else None,
                        "has_description": bool(str(r.get("crc6f_taskdescription") or "").strip()),
                        "phases": {k: str(r.get(col) or "").strip().lower() for k, col in PHASES if r.get(col)},
                        "created_at": _ts(r.get("created_at")), "updated_at": _ts(r.get("updated_at"))})
        return out

    def all_open_tasks(self):
        return [dict(t) for t in self.all_tasks() if t["status"] not in DONE_STATUSES]

    def open_tasks(self, employee_id, due_until):
        emp = norm_id(employee_id)
        rows = [t for t in self.all_open_tasks() if emp in t["assignee_ids"] and t["due_date"] and t["due_date"] <= due_until]
        return sorted(rows, key=lambda t: t["due_date"])[:10]

    def task_velocity(self, scope_id, weeks, end=None):
        start, end = _hist_window(int(weeks) * 7, end, self.tz)
        sid = norm_id(scope_id)
        managed = {p["project_id"] for p in self.projects() if p["manager_id"] == sid}
        by_week: Dict[str, int] = {}
        for t in self.all_tasks():
            when = t["updated_at"].astimezone(self.tz).date() if t["updated_at"] else None
            if t["status"] not in ("done", "completed", "closed") or not when or not (start <= when <= end):
                continue
            if str(t["project_id"]).upper() != sid and sid not in t["assignee_ids"] and t["project_id"] not in managed:
                continue
            wk = (when - timedelta(days=when.weekday())).isoformat()
            by_week[wk] = by_week.get(wk, 0) + 1
        total = sum(by_week.values())
        return {"scope_id": sid, "weeks": int(weeks), "closed_by_week": by_week, "closed_total": total,
                "per_week": round(total / max(1, int(weeks)), 2)}

    def timesheets(self, start, end):
        rows = self.api.rows("crc6f_hr_timesheetlogs",
                             filters=[("crc6f_workdate", f"gte.{start}"), ("crc6f_workdate", f"lte.{end}")])
        return [{"employee_id": norm_id(r.get("crc6f_employeeid")), "date": _date(r.get("crc6f_workdate")),
                 "hours": _num(r.get("crc6f_hoursworked")) or 0.0, "project_id": r.get("crc6f_projectid"),
                 "task_id": r.get("crc6f_taskid"), "task_name": r.get("crc6f_taskname"),
                 # the row's own id, so learning can tell a trimmed entry from a removed or moved one
                 "entry_id": r.get("crc6f_hr_timesheetlogid")} for r in rows]

    def timesheet_task_ids(self):
        """Every task id that has any time logged against it, ever."""
        return {r.get("crc6f_taskid") for r in self.api.rows("crc6f_hr_timesheetlogs", ("crc6f_taskid",))}

    def hours_logged(self, day):
        out: Dict[str, float] = {}
        for r in self.timesheets(day, day):
            out[r["employee_id"]] = out.get(r["employee_id"], 0.0) + r["hours"]
        return out

    def hours_logged_between(self, start, end):
        out: Dict[str, Dict[str, float]] = {}
        for r in self.timesheets(start, end):
            days = out.setdefault(r["employee_id"], {})
            key = r["date"].isoformat()
            days[key] = days.get(key, 0.0) + r["hours"]
        return out

    # -------------------------------------------------- projects / clients
    def projects(self):
        resolve = self._resolver()
        return [{"project_id": r.get("crc6f_projectid"), "name": r.get("crc6f_projectname"),
                 "manager_id": resolve(r.get("crc6f_manager")), "manager_name": (r.get("crc6f_manager") or "").strip(),
                 "client": (r.get("crc6f_client") or "").strip(), "start_date": _date(r.get("crc6f_startdate")),
                 "end_date": _date(r.get("crc6f_enddate")),
                 "status": str(r.get("crc6f_projectstatus") or "active").strip().lower(),
                 "estimate": _num(r.get("crc6f_estimationcost")) or 0.0,
                 "description": (r.get("crc6f_projectdescription") or "").strip()}
                for r in self.api.rows("crc6f_hr_projectheaders")]

    def contributors(self):
        return [{"project_id": r.get("crc6f_projectid"), "employee_id": norm_id(r.get("crc6f_employeeid")),
                 "billing": str(r.get("crc6f_billingtype") or "").lower(), "rate": _num(r.get("crc6f_hourlyrate")) or 0.0}
                for r in self.api.rows("crc6f_hr_projectcontributorses")]

    def clients(self):
        return [{"client_id": r.get("crc6f_clientid"), "name": (r.get("crc6f_clientname") or "").strip(),
                 "company": (r.get("crc6f_companyname") or "").strip(),
                 "email": (r.get("crc6f_email") or "").strip().lower(), "phone": (r.get("crc6f_phone") or "").strip()}
                for r in self.api.rows("crc6f_hr_clients")]

    # --------------------------------------------- accounts / shifts / assets
    def accounts(self):
        """Login accounts without any secret: status, failed attempts, last sign-in."""
        return [{"employee_id": emp,
                 "status": str(r.get("crc6f_user_status") or "active").lower(),
                 "level": str(r.get("crc6f_accesslevel") or "L1").upper().replace(" ", ""),
                 "attempts": int(r.get("crc6f_loginattempts") or 0), "last_login": _ts(r.get("crc6f_last_login"))}
                for emp, r in self._logins()]

    def shift_assignments(self):
        return [{"employee_id": norm_id(r.get("employee_id")), "updated_at": _ts(r.get("updated_at"))}
                for r in self.api.rows("employee_shift_settings")]

    def assets_all(self):
        return [{"asset_id": r.get("crc6f_assetid"), "name": r.get("crc6f_assetname"),
                 "category": r.get("crc6f_assetcategory"), "serial": (r.get("crc6f_serialnumber") or "").strip(),
                 "status": str(r.get("crc6f_assetstatus") or "").strip().lower(),
                 "employee_id": norm_id(r.get("crc6f_employeeid")) or None, "assigned_to": r.get("crc6f_assignedto"),
                 "assigned_on": _date(r.get("crc6f_assignedon"))}
                for r in self.api.rows("crc6f_hr_assetdetailses")]

    def assets_for(self, employee_id=None):
        rows = [a for a in self.assets_all() if a["employee_id"]]
        return [a for a in rows if not employee_id or a["employee_id"] == norm_id(employee_id)]

    # ---------------------------------------------- 11 plan: new reads
    def attendance_submissions(self):
        """Monthly attendance reports. The app stores each as a marker row in the attendance table
        (id SUBMIT-<emp>-<yyyy>-<mm>, text "sub:<status>|<emp>|<yyyy-mm>|<stamp>|reason")."""
        out = []
        for r in self.api.rows("crc6f_table13s", filters=[("crc6f_attendanceid", "like.SUBMIT-*")]):
            marker = str(r.get("crc6f_attendanceid") or "")
            m = re.match(r"SUBMIT-(.+)-(\d{4})-(\d{2})$", marker)
            if not m:
                continue
            parts = str(r.get("crc6f_duration_intext") or "").split("|")
            status = parts[0].split(":", 1)[1].strip().lower() if parts and ":" in parts[0] else "pending"
            stamp = None
            if len(parts) > 3 and re.fullmatch(r"\d{14}", parts[3].strip()):
                stamp = datetime.strptime(parts[3].strip(), "%Y%m%d%H%M%S").replace(tzinfo=self.tz)
            out.append({"employee_id": norm_id(m.group(1)), "year": int(m.group(2)), "month": int(m.group(3)),
                        "status": status, "changed_at": stamp})
        return out

    def login_locations(self, days, end=None):
        start, end = _hist_window(days, end, self.tz)
        rows = self.api.rows("crc6f_hr_loginactivitytbs",
                             filters=[("crc6f_date", f"gte.{start}"), ("crc6f_date", f"lte.{end}")])
        return [{"employee_id": norm_id(r.get("crc6f_employeeid")), "date": _date(r.get("crc6f_date")),
                 "at": _epoch_to_local(r.get("crc6f_checkin_timestamp"), self.tz),
                 "location": str(r.get("crc6f_checkinlocation") or "").strip()} for r in rows]

    # ------------------------------------------ 16 plan, F3: small tables for questions, after migration 008
    def boards(self):
        return [{"board_id": r.get("crc6f_boardid"), "name": r.get("crc6f_boardname"), "project_id": r.get("crc6f_projectid"),
                 "status": r.get("crc6f_boardstatus"), "description": r.get("crc6f_boarddescription"),
                 "updated": _date(r.get("crc6f_updatedate"))} for r in self.api.rows("crc6f_hr_projectdetailses")]

    def board_columns(self):
        return [{"board_id": r.get("crc6f_boardid"), "name": r.get("crc6f_columnname")}
                for r in self.api.rows("crc6f_hr_projectcolumns")]

    def onboarding_log(self):
        return [{"onboarding_id": str(r.get("crc6f_onboardingid")), "step": r.get("crc6f_progresssteps"),
                 "stage": r.get("crc6f_stagenumber"), "at": _ts(r.get("crc6f_timestamps"))}
                for r in self.api.rows("crc6f_hr_onboardingprogresslogs")]

    def shift_presets(self):
        return [{"id": str(r.get("id")), "name": r.get("name"), "start": r.get("shift_start"), "end": r.get("shift_end"),
                 "work_week": r.get("work_week"), "grace": r.get("grace_minutes"), "tolerance": r.get("tolerance_minutes")}
                for r in self.api.rows("shift_presets")]

    def role_permissions(self):
        return [{"role": str(r.get("role_key") or "").upper(), "type": r.get("permission_type"),
                 "key": r.get("permission_key"), "enabled": bool(r.get("enabled"))}
                for r in self.api.rows("role_permissions")]

    def intern_records(self):
        out = []
        for r in self.api.rows("crc6f_hr_interndetailses"):
            phases = []
            for title, key, pay in INTERN_PHASES:
                start, end = _date(r.get(f"crc6f_{key}start")), _date(r.get(f"crc6f_{key}end"))
                if start or end:
                    phases.append({"name": title, "start": start, "end": end, "paid": bool(pay),
                                   "salary": _num(r.get(f"crc6f_{pay}salary")) if pay else None})
            out.append({"intern_id": r.get("crc6f_internid"), "employee_id": norm_id(r.get("crc6f_employeeid")),
                        "phases": phases})
        return out

    def onboarding_status(self, employee_id=None):
        rows = []
        for r in self.api.rows("crc6f_hr_onboardings"):
            if r.get("crc6f_convertedtoemployee"):
                continue
            first, last = (r.get("crc6f_firstname") or "").strip(), (r.get("crc6f_lastname") or "").strip()
            rows.append({"onboarding_id": str(r.get("crc6f_hr_onboardingid")), "first_name": first, "last_name": last,
                         "name": f"{first} {last}".strip(), "email": r.get("crc6f_email"),
                         "department": r.get("crc6f_department"), "doj": _date(r.get("crc6f_doj")),
                         "progress_step": r.get("crc6f_progresssteps"), "documents_status": r.get("crc6f_documentsstatus"),
                         "offer_mail": r.get("crc6f_offerpmail"), "offer_reply": r.get("crc6f_offerpmailreply"),
                         "converted": False})
        if employee_id:
            emails = {e["email"].lower() for e in self.employees()
                      if e["employee_id"] == norm_id(employee_id) and e.get("email")}
            rows = [r for r in rows if str(r.get("email") or "").lower() in emails]
        return rows
