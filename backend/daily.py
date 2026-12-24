"""Shared by the daily meetings and the day-to-day checklists (22 plan, v1.2): India dates, working days, who an item
is for, and a readable answer when sql/019 has not been run yet."""
import re
import time
from datetime import date, datetime, timedelta, timezone

from flask import jsonify

import callers
import employee_scope

IST = timezone(timedelta(hours=5, minutes=30))
LOGIN_ACTIVITY = "crc6f_hr_loginactivitytbs"
HOLIDAYS = "crc6f_hr_holidayses"
LEAVES = "crc6f_table14s"
ALL_DAYS = [1, 2, 3, 4, 5, 6]
_holidays = {}


class Invalid(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def now_ist():
    return datetime.now(IST)


def table(name):
    from supabase_helper import get_supabase
    return get_supabase().table(name)


def needs_update(error) -> bool:
    """True when the database doesn't have the 019 tables or columns."""
    text = str(error)
    return "PGRST205" in text or "PGRST204" in text or "42P01" in text or "42703" in text \
        or "Could not find the" in text or ("relation" in text and "does not exist" in text)


def answer(error):
    """The response for anything a route raised."""
    if isinstance(error, callers.NotAllowed):
        return error.response()
    if isinstance(error, Invalid):
        return jsonify({"success": False, "error": error.message}), error.status
    if needs_update(error):
        return jsonify({"success": False, "code": "NEEDS_019", "error": "Needs the 019 database update "
                        "(sql/019_officehub360_v1_2.sql). Please ask your admin."}), 409
    if "22P02" in str(error):  # an id that isn't one
        return jsonify({"success": False, "error": "Not found."}), 404
    import traceback
    print(f"[DAILY] {type(error).__name__}: {str(error)[:300]}", flush=True)
    traceback.print_exc()
    return jsonify({"success": False, "error": "Something went wrong. Please try again."}), 500


def is_editor(who) -> bool:
    return bool(who["is_admin"] or who["is_manager"])


def require_editor():
    who = callers.require_caller()
    if not is_editor(who):
        raise callers.NotAllowed("Only a manager or admin can do this.")
    return who


# ------------------------------------------------------------------ reading what was typed
def read_date(value, default=None) -> date:
    if not value and default:
        return default
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise Invalid("date must be YYYY-MM-DD.")


def read_name(value, what="name", longest=200) -> str:
    text = str(value or "").strip()
    if not text or len(text) > longest:
        raise Invalid(f"Enter a {what} of at most {longest} characters.")
    return text


def read_time(value) -> str:
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?", str(value or "").strip())
    if not m:
        raise Invalid("Enter a time as HH:MM.")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def read_weekdays(value) -> list:
    try:
        days = sorted({int(d) for d in value})
    except (TypeError, ValueError):
        days = []
    if not days or days[0] < 1 or days[-1] > 7:
        raise Invalid("Choose at least one day of the week.")
    return days


def read_people(value) -> list:
    """Employee IDs, or an empty list for everyone."""
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise Invalid("People must be a list of employee IDs.")
    people = list(dict.fromkeys(callers.emp_id(v) for v in value if callers.emp_id(v)))
    inactive = [p for p in people if employee_scope.is_inactive(p)]
    if inactive:
        raise Invalid(f"Employee is inactive: {', '.join(inactive)}.")
    return people


def hhmm(value) -> str:
    return str(value or "")[:5]


# ------------------------------------------------------------------ when and for whom
def is_holiday(day: date) -> bool:
    hit = _holidays.get(day)
    if hit and time.monotonic() - hit[0] < 300:
        return hit[1]
    try:
        found = bool(table(HOLIDAYS).select("crc6f_date").gte("crc6f_date", day.isoformat())
                     .lt("crc6f_date", (day + timedelta(days=1)).isoformat()).limit(1).execute().data)
    except Exception as exc:
        print(f"[DAILY] Could not read the holidays: {type(exc).__name__}")
        return False
    if len(_holidays) > 100:
        _holidays.clear()
    _holidays[day] = (time.monotonic(), found)
    return found


def runs_on(row, day: date) -> bool:
    if day.isoweekday() not in [int(d) for d in row.get("weekdays") or ALL_DAYS]:
        return False
    return not (row.get("skip_holidays", True) and is_holiday(day))


def is_for(people, employee) -> bool:
    return not people or callers.emp_id(employee) in {callers.emp_id(p) for p in people}


def checked_in_ids(employee=None) -> set:
    """Who has an open check-in today (India date)."""
    today = now_ist().date()
    out, offset = set(), 0
    while True:
        q = table(LOGIN_ACTIVITY).select("crc6f_employeeid,crc6f_checkin_timestamp,crc6f_checkout_timestamp") \
            .gte("crc6f_date", today.isoformat()).lt("crc6f_date", (today + timedelta(days=1)).isoformat())
        if employee:
            q = q.eq("crc6f_employeeid", callers.emp_id(employee))
        rows = q.order("crc6f_employeeid").range(offset, offset + 999).execute().data or []
        out |= {callers.emp_id(r.get("crc6f_employeeid")) for r in rows
                if r.get("crc6f_checkin_timestamp") and not r.get("crc6f_checkout_timestamp")}
        if len(rows) < 1000:
            return out
        offset += 1000


def on_full_day_leave(employee, day: date) -> bool:
    try:
        rows = table(LEAVES).select("crc6f_status,crc6f_dayduration").eq("crc6f_employeeid", callers.emp_id(employee)) \
            .lte("crc6f_startdate", day.isoformat()).gte("crc6f_enddate", day.isoformat()).execute().data or []
    except Exception as exc:
        print(f"[DAILY] Could not read leave: {type(exc).__name__}")
        return False
    return any(str(r.get("crc6f_status") or "").lower() == "approved"
               and not str(r.get("crc6f_dayduration") or "").lower().startswith("half") for r in rows)


def active_people() -> dict:
    """{employee ID: name} for everyone who is active and tracked."""
    out, offset = {}, 0
    while True:
        rows = table("crc6f_table12s").select("crc6f_employeeid,crc6f_firstname,crc6f_lastname") \
            .order("crc6f_employeeid").range(offset, offset + 999).execute().data or []
        for r in rows:
            eid = callers.emp_id(r.get("crc6f_employeeid"))
            if eid and callers.is_counted(eid):
                out[eid] = f"{r.get('crc6f_firstname') or ''} {r.get('crc6f_lastname') or ''}".strip() or eid
        if len(rows) < 1000:
            return out
        offset += 1000


def internal_project(project_id, mode):
    """The internal category an item belongs to; it must be of the right type."""
    import project_rules
    row = project_rules.project_row(str(project_id or "").strip())
    if not row or project_rules.project_category(row) != "internal":
        raise Invalid("Choose an Internal Works category.")
    if str(row.get("crc6f_internalmode") or "standard") != mode:
        raise Invalid("That category is of a different type.")
    return row["crc6f_projectid"]
