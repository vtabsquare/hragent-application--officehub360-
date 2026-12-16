"""The current values behind a change an agent prepares (16 plan, 4.1: show the old value, read back the result).

GET /api/agent-records/<kind>?...   always read from the database, never from a screen's cache.

An admin may read every kind. A manager gets rows about their own team only, and the project records a manager can
already open. Nobody else. Columns that hold a password, token or code are never in the answer. This file only reads.
"""
import re

from flask import Blueprint, jsonify, request

import callers
from supabase_helper import get_supabase, query_records

bp = Blueprint("agent_records", __name__)
SECRET = re.compile(r"password|passwd|token|secret|otp|pin_?code_?hash", re.I)

# kind: (table, {query parameter: column}, column with the employee, readable by every manager)
TABLES = {
    "login": ("crc6f_hr_login_detailses", {"id": "crc6f_hr_login_detailsid"}, None, False),
    "employee": ("crc6f_table12s", {"employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "shift": ("employee_shift_settings", {"employee_id": "employee_id"}, "employee_id", False),
    "preset": ("shift_presets", {"id": "id"}, None, True),
    "holiday": ("crc6f_hr_holidayses", {"id": "crc6f_hr_holidaysid", "date": "crc6f_date"}, None, True),
    "role_permission": ("role_permissions", {"role": "role_key", "key": "permission_key"}, None, True),
    "hierarchy": ("crc6f_hierarchies", {"employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "intern": ("crc6f_hr_interndetailses", {"id": "crc6f_internid", "employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "onboarding": ("crc6f_hr_onboardings", {"id": "crc6f_hr_onboardingid"}, None, False),
    "asset": ("crc6f_hr_assetdetailses", {"id": "crc6f_assetid"}, "crc6f_employeeid", False),
    "attendance": ("crc6f_table13s", {"employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "attendance_month": ("crc6f_table13s", {"id": "crc6f_attendanceid"}, "crc6f_employeeid", False),
    "leave": ("crc6f_table14s", {"id": "crc6f_leaveid", "employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "leave_balance": ("crc6f_hr_leavemangements", {"employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "permission": ("crc6f_permissions", {"id": "crc6f_permissionid", "employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "compoff": ("crc6f_compensatoryrequests", {"id": "crc6f_compensatoryrequestid", "employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "time_log": ("crc6f_hr_timesheetlogs", {"employee_id": "crc6f_employeeid"}, "crc6f_employeeid", False),
    "task": ("crc6f_hr_taskdetailses", {"id": "crc6f_hr_taskdetailsid", "task_id": "crc6f_taskid", "project": "crc6f_projectid"}, None, True),
    "project": ("crc6f_hr_projectheaders", {"id": "crc6f_hr_projectheaderid", "project": "crc6f_projectid"}, None, True),
    "client": ("crc6f_hr_clients", {"id": "crc6f_hr_clientsid", "client": "crc6f_clientid"}, None, True),
    "contributor": ("crc6f_hr_projectcontributorses", {"project": "crc6f_projectid", "employee_id": "crc6f_employeeid"}, None, True),
}
DATE_COLUMN = {"attendance": "crc6f_date", "time_log": "crc6f_workdate"}
LIMIT = 500


def _clean(row):
    return {k: v for k, v in row.items() if not SECRET.search(k)}


def _logins(args, who):
    """A login account belongs to the employee with the same email, as at sign-in."""
    wanted = callers.emp_id(args.get("employee_id"))
    people = {}
    for p in query_records("crc6f_table12s", select="crc6f_employeeid,crc6f_email"):
        if p.get("crc6f_email"):
            people[str(p["crc6f_email"]).strip().lower()] = callers.emp_id(p.get("crc6f_employeeid"))
    out = []
    for r in query_records("crc6f_hr_login_detailses"):
        emp = people.get(str(r.get("crc6f_username") or "").strip().lower()) or callers.emp_id(r.get("crc6f_userid"))
        if (wanted and emp != wanted) or (args.get("id") and r.get("crc6f_hr_login_detailsid") != args.get("id")):
            continue
        if who["is_admin"] or callers.manages(who["employee_id"], emp):
            out.append({**_clean(r), "employee_id": emp})
    return out


def _files(kind, args, who):
    if kind == "leave_type":
        from unified_server import _read_leave_types

        return [t for t in _read_leave_types() if not args.get("name") or t.get("type") == args["name"]]
    from time_tracking import _read_ts_entries

    rows = [r for r in _read_ts_entries() if all(not args.get(k) or str(r.get(k)) == args[k] for k in ("id", "status", "employee_id"))]
    return [_clean(r) for r in rows if who["is_admin"] or callers.manages(who["employee_id"], r.get("employee_id"))]


def read(kind, args, who):
    if kind == "login":
        return _logins(args, who)
    if kind in ("leave_type", "timesheet"):
        return _files(kind, args, who)
    table, params, person, open_to_managers = TABLES[kind]
    if not who["is_admin"] and not person and not open_to_managers:
        raise callers.NotAllowed("Only an admin can do this.")
    q, narrowed = get_supabase().table(table).select("*"), False
    for name, column in params.items():
        if args.get(name):
            value = callers.emp_id(args[name]) if name == "employee_id" else args[name]
            if kind == "asset" and name == "employee_id":
                continue  # some asset owners are stored as EMP-001; compared below
            q, narrowed = q.eq(column, value), True
    day = args.get("date")
    if day and kind in DATE_COLUMN:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise callers.NotAllowed("That date isn't valid.", 400)
        q = q.gte(DATE_COLUMN[kind], day).lte(DATE_COLUMN[kind], day + "T23:59:59")
    if not narrowed and kind in ("attendance", "time_log", "leave", "attendance_month"):
        raise callers.NotAllowed("Please say whose record or which record.", 400)
    rows = q.limit(LIMIT).execute().data or []
    if kind == "asset" and args.get("employee_id"):
        rows = [r for r in rows if callers.emp_id(r.get("crc6f_employeeid")) == callers.emp_id(args["employee_id"])]
    if kind == "attendance":
        rows = [r for r in rows if not str(r.get("crc6f_attendanceid") or "").startswith("SUBMIT-")]
    if person and not who["is_admin"]:
        rows = [r for r in rows if callers.manages(who["employee_id"], r.get(person))]
    return [_clean(r) for r in rows]


@bp.route("/api/agent-records/<kind>", methods=["GET"])
def agent_records(kind):
    try:
        who = callers.require_caller()
        if not who["is_manager"] and not who["is_admin"]:
            raise callers.NotAllowed("Only a manager or admin can do this.")
        if kind not in TABLES and kind not in ("leave_type", "timesheet"):
            return jsonify({"success": False, "error": "Unknown record."}), 404
        return jsonify({"success": True, "records": read(kind, {k: v.strip() for k, v in request.args.items()}, who)})
    except callers.NotAllowed as no:
        return no.response()
    except Exception as exc:
        print(f"[AGENT-RECORDS] {kind}: {type(exc).__name__}: {exc}")
        return jsonify({"success": False, "error": "That record couldn't be read. Please try again."}), 500
