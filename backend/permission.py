# permission.py - Hour-based "Permission" short-leave module
#
# Employees apply for a same-day permission window (start_time-end_time).
# Approval is AUDIT-ONLY - it does not gate anything. Regardless of
# Pending/Approved/Rejected status, once the permission's start_time arrives
# (checked by a background scheduler tick), the employee's active attendance
# session is force-checked-out ("paused") using the exact same logic as a
# manual checkout. There is NO auto-resume at end_time - the employee must
# click Check In again themselves.

import os
import random
import string
import threading
import traceback
from datetime import datetime, date, time as dtime, timezone, timedelta

from flask import Blueprint, request, jsonify

from dataverse_helper import (
    create_record,
    update_record,
    get_record,
    query_records,
    get_employee_name,
    get_employee_email,
    get_l2_l3_emails,
)
from mail_app import send_email
import callers

try:
    from zoneinfo import ZoneInfo
except ImportError:
    from pytz import timezone as ZoneInfo

permission_bp = Blueprint('permission', __name__, url_prefix='/api/permissions')

PERMISSION_ENTITY = "crc6f_permissions"
PERMISSION_TZ = os.getenv("AUTO_CHECKOUT_TZ", "Asia/Calcutta")

# Scheduler tick interval (seconds). Any permission whose start_time has
# passed since the last tick will be processed on the next one, so this
# controls the worst-case delay before the pause actually happens.
_TICK_SECONDS = 60

_scheduler_timer = None
_scheduler_running = False


def _get_biz_tz():
    try:
        return ZoneInfo(PERMISSION_TZ)
    except Exception:
        try:
            return ZoneInfo("Asia/Calcutta")
        except Exception:
            return timezone(timedelta(hours=5, minutes=30))


def _now_local():
    return datetime.now(timezone.utc).astimezone(_get_biz_tz())


def _normalize_employee_id(value):
    return str(value or "").strip().upper()


def generate_permission_id():
    random_part = ''.join(random.choices(string.ascii_uppercase + string.digits, k=7))
    return f"PRM-{random_part}"


def _parse_time_str(value):
    """Parse 'HH:MM' or 'HH:MM:SS' into a datetime.time, or None."""
    if not value:
        return None
    raw = str(value).strip()
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(raw, fmt).time()
        except ValueError:
            continue
    return None


def _normalize_permission_row(row):
    if not row:
        return {}
    return {
        "id": row.get("crc6f_permissionid"),
        "permission_id": row.get("crc6f_permission_code"),
        "employee_id": row.get("crc6f_employeeid"),
        "date": str(row.get("crc6f_date") or "")[:10],
        "start_time": str(row.get("crc6f_starttime") or "")[:5],
        "end_time": str(row.get("crc6f_endtime") or "")[:5],
        "reason": row.get("crc6f_reason") or "",
        "status": row.get("crc6f_status") or "Pending",
        "approved_by": row.get("crc6f_approvedby"),
        "approved_on": row.get("crc6f_approvedon"),
        "rejection_reason": row.get("crc6f_rejectionreason") or "",
        "paused_at": row.get("crc6f_pausedat"),
        "created_at": row.get("created_at") or row.get("createdon"),
        "compensation_mode": row.get("crc6f_compensationmode") or "none",
        "makeup_date": str(row.get("crc6f_makeupdate") or "")[:10] or None,
        "compensation_hours": float(row.get("crc6f_compensationhours") or 0),
        "compensated": bool(row.get("crc6f_compensated") or False),
        "compensated_at": row.get("crc6f_compensatedat"),
        "applied_by": row.get("crc6f_appliedby") or None,
        "applied_for_others": bool(row.get("crc6f_appliedforothers") or False),
        # 18 plan P1: one computed compensation status for every screen
        "compensation": compute_compensation_status(row),
    }


def _get_employee_work_week(employee_id):
    try:
        global RESOLVE_SHIFT_FUNC
        if not RESOLVE_SHIFT_FUNC:
            return "mon-sat"
        _resolve_employee_shift = RESOLVE_SHIFT_FUNC
        shift = _resolve_employee_shift(employee_id) or {}
        return str(shift.get("work_week") or "mon-sat").strip().lower()
    except Exception:
        return "mon-sat"


def _current_work_week_range(employee_id, on_date):
    """Return (week_start, week_end) dates for the work week containing on_date."""
    work_week = _get_employee_work_week(employee_id)
    week_start = on_date - timedelta(days=on_date.weekday())  # Monday
    week_end = week_start + timedelta(days=4 if work_week == "mon-fri" else 5)  # Fri or Sat
    return week_start, week_end


# ================== COMPENSATION (18 plan, P1) ==================
#
# A permission with compensation_mode 'today' or 'week' owes its own duration in hours. Those hours are made up by
# working past the employee's normal (base) shift end on the makeup day. The checkout handler credits that time at
# once (apply_checkout_compensation); the scheduler is a safety net for makeup days that are already over.
# compute_compensation_status() is the one place that decides pending / partial / completed / overdue / cancelled.

COMP_LOG_ENTITY = "crc6f_permission_compensation_log"
COMP_STATUSES = ("not_required", "pending", "partial", "completed", "overdue", "cancelled")
OPEN_COMP_STATUSES = ("pending", "partial", "overdue")
# Columns added by sql/018_officehub360_enhancements.sql. When the SQL hasn't been run yet, writes fall back to the
# old columns so nothing breaks.
_NEW_COMP_COLUMNS = ("crc6f_compensatedhours", "crc6f_compensationstatus", "crc6f_compensationdeadline",
                     "crc6f_lastcompensationcheck")


def _comp_tolerance_hours():
    try:
        return max(0.0, float(os.getenv("PERMISSION_COMP_TOLERANCE_MIN", "5"))) / 60.0
    except ValueError:
        return 5 / 60.0


def _as_date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _num(value, default=0.0):
    try:
        return float(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


def compensation_deadline(row):
    """The makeup day: the permission day itself for mode 'today', otherwise the chosen makeup date."""
    row = row or {}
    mode = str(row.get("crc6f_compensationmode") or "none").strip().lower()
    if mode == "today":
        return _as_date(row.get("crc6f_makeupdate")) or _as_date(row.get("crc6f_date"))
    return (_as_date(row.get("crc6f_makeupdate")) or _as_date(row.get("crc6f_compensationdeadline"))
            or (_as_date(row.get("crc6f_date")) if mode == "week" else None))


def compute_compensation_status(row, today=None):
    """Single source of truth for a permission's compensation state. Overdue is worked out here, never trusted
    from the database, so a row can never be stuck as overdue."""
    row = row or {}
    today = _as_date(today) or _now_local().date()
    mode = str(row.get("crc6f_compensationmode") or "none").strip().lower()
    owed = round(_num(row.get("crc6f_compensationhours")), 2)
    done = round(_num(row.get("crc6f_compensatedhours")), 2)
    if row.get("crc6f_compensated") and done < owed:
        done = owed  # rows marked done before the hours column existed
    remaining = max(0.0, round(owed - done, 2))
    deadline = compensation_deadline(row)
    request_status = str(row.get("crc6f_status") or "").strip().lower()
    stored = str(row.get("crc6f_compensationstatus") or "").strip().lower()

    if request_status.startswith("cancel") or request_status.startswith("reject") or stored == "cancelled":
        status = "cancelled"
    elif mode == "none" or owed <= 0:
        status = "not_required"
    elif remaining <= _comp_tolerance_hours() + 1e-9:
        status = "completed"
    elif deadline and deadline < today:
        status = "overdue"
    elif done > 0:
        status = "partial"
    else:
        status = "pending"
    return {
        "status": status,
        "required_hours": owed,
        "compensated_hours": min(done, owed) if owed else done,
        "remaining_hours": 0.0 if status in ("completed", "not_required", "cancelled") else remaining,
        "deadline": deadline.isoformat() if deadline else None,
    }


def _is_missing_column_error(err):
    text = str(err or "").lower()
    return any(c in text for c in _NEW_COMP_COLUMNS) or ("column" in text and ("does not exist" in text or "schema cache" in text))


_COMP_SCHEMA = {"missing": False}


def _save_permission(record_id, payload):
    """update_record, but drops the 018 columns and retries when the SQL hasn't been run yet."""
    if _COMP_SCHEMA["missing"]:
        legacy = {k: v for k, v in payload.items() if k not in _NEW_COMP_COLUMNS}
        return update_record(PERMISSION_ENTITY, record_id, legacy) if legacy else None
    try:
        return update_record(PERMISSION_ENTITY, record_id, payload)
    except Exception as err:
        if not _is_missing_column_error(err):
            raise
        _COMP_SCHEMA["missing"] = True
        print("[PERMISSION] 018 compensation columns are missing - run sql/018_officehub360_enhancements.sql. "
              "Saving the old columns only until the server restarts.")
        legacy = {k: v for k, v in payload.items() if k not in _NEW_COMP_COLUMNS}
        return update_record(PERMISSION_ENTITY, record_id, legacy) if legacy else None


def _log_compensation(row, event_type, hours, before, after, reason=None, performed_by=None):
    """Best effort: a failed log write never stops the credit itself."""
    try:
        create_record(COMP_LOG_ENTITY, {
            "permission_id": row.get("crc6f_permissionid"),
            "employee_id": _normalize_employee_id(row.get("crc6f_employeeid")),
            "event_type": event_type,
            "hours_credited": round(float(hours or 0), 2),
            "before_json": before,
            "after_json": after,
            "reason": reason,
            "performed_by": performed_by,
        })
    except Exception as err:
        print(f"[PERMISSION] Could not write compensation log ({event_type}): {type(err).__name__}: {err}")


def _compensation_log(permission_uuid):
    try:
        rows = query_records(COMP_LOG_ENTITY, filters={"permission_id": permission_uuid}) or []
        return sorted(rows, key=lambda r: str(r.get("created_at") or ""))
    except Exception:
        return []


def _shift_funcs():
    import sys
    resolve, duration = RESOLVE_SHIFT_FUNC, SHIFT_DURATION_FUNC
    if not resolve or not duration:
        mod = sys.modules.get('unified_server') or sys.modules.get('__main__')
        if mod and hasattr(mod, '_resolve_employee_shift'):
            resolve = resolve or mod._resolve_employee_shift
            duration = duration or mod._shift_duration_minutes_from_times
    return resolve, duration


def _base_shift_window(employee_id, on_date):
    """(start, end) of the employee's normal shift on on_date, as aware datetimes in the business time zone.
    Uses the configured shift, never the expected checkout that was pushed later for owed hours. A shift whose end
    is not after its start runs past midnight."""
    resolve, _ = _shift_funcs()
    shift = {}
    try:
        shift = (resolve(employee_id) if resolve else None) or {}
    except Exception as err:
        print(f"[PERMISSION] Shift lookup failed for {employee_id}: {err}")
    start_t = _parse_time_str(shift.get("shift_start")) or dtime(9, 0)
    end_t = _parse_time_str(shift.get("shift_end")) or dtime(18, 0)
    tz = _get_biz_tz()
    start = datetime.combine(on_date, start_t).replace(tzinfo=tz)
    end = datetime.combine(on_date, end_t).replace(tzinfo=tz)
    if end <= start:
        end += timedelta(days=1)
    return start, end


def _permission_seconds(row):
    s, e = _parse_time_str(row.get("crc6f_starttime")), _parse_time_str(row.get("crc6f_endtime"))
    if not s or not e:
        return 0
    return max(0, (e.hour * 3600 + e.minute * 60 + e.second) - (s.hour * 3600 + s.minute * 60 + s.second))


def _open_permissions_for_makeup_day(employee_id, makeup_day):
    """The employee's permissions still owing hours whose makeup day is makeup_day, oldest first."""
    employee_id = _normalize_employee_id(employee_id)
    rows = query_records(PERMISSION_ENTITY, filters={"crc6f_employeeid": employee_id}) or []
    out = []
    for row in rows:
        if compensation_deadline(row) != makeup_day:
            continue
        info = compute_compensation_status(row, today=makeup_day)
        if info["status"] in ("pending", "partial", "overdue"):
            out.append(row)
    out.sort(key=lambda r: (str(r.get("crc6f_date") or ""), str(r.get("crc6f_starttime") or ""),
                            str(r.get("created_at") or "")))
    return out


def _apply_credit(row, credit_hours, event_type, reason=None, performed_by=None, set_total=None):
    """Add credit_hours (or set the total to set_total) to one permission, save it, log it, and upgrade the
    original day to Present when it is complete. Returns a short summary for the caller."""
    owed = round(_num(row.get("crc6f_compensationhours")), 2)
    before_info = compute_compensation_status(row)
    already = before_info["compensated_hours"]
    new_total = set_total if set_total is not None else already + max(0.0, credit_hours)
    new_total = round(min(owed, max(0.0, new_total)), 2)
    credited = round(new_total - already, 2)
    after_row = dict(row, crc6f_compensatedhours=new_total)
    if new_total < owed:
        after_row["crc6f_compensated"] = False
    after_info = compute_compensation_status(after_row)
    status = after_info["status"]
    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "crc6f_compensatedhours": new_total,
        "crc6f_compensationstatus": status,
        "crc6f_lastcompensationcheck": now_iso,
    }
    deadline = compensation_deadline(row)
    if deadline:
        payload["crc6f_compensationdeadline"] = deadline.isoformat()
    if status == "completed":
        payload["crc6f_compensated"] = True
        if not row.get("crc6f_compensatedat"):
            payload["crc6f_compensatedat"] = now_iso
    elif row.get("crc6f_compensated"):
        payload["crc6f_compensated"] = False
        payload["crc6f_compensatedat"] = None

    changed = credited != 0 or before_info["status"] != status or str(row.get("crc6f_compensationstatus") or "") != status
    if changed:
        _save_permission(row.get("crc6f_permissionid"), payload)
        row.update(payload)
        _log_compensation(row, event_type, credited, {"compensated_hours": already, "status": before_info["status"]},
                          {"compensated_hours": new_total, "status": status}, reason, performed_by)
        if status == "completed" and before_info["status"] != "completed":
            permission_date = str(row.get("crc6f_date") or "")[:10]
            if permission_date:
                _upgrade_attendance_status_to_present(_normalize_employee_id(row.get("crc6f_employeeid")), permission_date)
    return {
        "id": row.get("crc6f_permissionid"),
        "permission_code": row.get("crc6f_permission_code"),
        "permission_date": str(row.get("crc6f_date") or "")[:10],
        "credited_hours": credited,
        "compensated_hours": new_total,
        "required_hours": owed,
        "remaining_hours": after_info["remaining_hours"],
        "status": status,
    }


def _session_already_credited(row, session_key):
    if not session_key:
        return False
    return any(str(r.get("reason") or "") == session_key and r.get("event_type") == "auto_checkout"
               for r in _compensation_log(row.get("crc6f_permissionid")))


def apply_checkout_compensation(employee_id, checkout_dt=None, session_checkin_dt=None, makeup_day=None):
    """Called right after a successful checkout (D4). Credits the part of the session that was worked after the
    employee's base shift end to the permissions whose makeup day this is, oldest first. Completed ones turn the
    original day from HL to P at once. Never raises: checkout must not fail because of this."""
    try:
        employee_id = _normalize_employee_id(employee_id)
        tz = _get_biz_tz()
        checkout_dt = checkout_dt or _now_local()
        if checkout_dt.tzinfo is None:
            checkout_dt = checkout_dt.replace(tzinfo=tz)
        checkout_dt = checkout_dt.astimezone(tz)
        if session_checkin_dt is not None and session_checkin_dt.tzinfo is None:
            session_checkin_dt = session_checkin_dt.replace(tzinfo=tz)
        makeup_day = _as_date(makeup_day) or (session_checkin_dt.astimezone(tz).date() if session_checkin_dt
                                              else checkout_dt.date())
        rows = _open_permissions_for_makeup_day(employee_id, makeup_day)
        if not rows:
            return []
        _, shift_end = _base_shift_window(employee_id, makeup_day)
        work_from = max(shift_end, session_checkin_dt.astimezone(tz)) if session_checkin_dt else shift_end
        extra_hours = max(0.0, (checkout_dt - work_from).total_seconds() / 3600.0)
        session_key = (f"session:{employee_id}:{int(session_checkin_dt.timestamp())}" if session_checkin_dt else None)
        results = []
        for row in rows:
            info = compute_compensation_status(row, today=makeup_day)
            if session_key and _session_already_credited(row, session_key):
                continue
            give = min(extra_hours, info["remaining_hours"])
            if give <= 0:
                results.append({"id": row.get("crc6f_permissionid"), "permission_code": row.get("crc6f_permission_code"),
                                "credited_hours": 0.0, "remaining_hours": info["remaining_hours"],
                                "compensated_hours": info["compensated_hours"], "required_hours": info["required_hours"],
                                "status": info["status"], "permission_date": str(row.get("crc6f_date") or "")[:10]})
                continue
            extra_hours -= give
            results.append(_apply_credit(row, give, "auto_checkout", reason=session_key))
        if any(r.get("credited_hours") for r in results):
            _notify_compensation_change(employee_id, results)
        return results
    except Exception as err:
        print(f"[PERMISSION] Checkout compensation failed for {employee_id}: {type(err).__name__}: {err}")
        traceback.print_exc()
        return []


def _notify_compensation_change(employee_id, results):
    """Tell the employee's screens that their permission changed. The agents read crc6f_compensationstatus and
    crc6f_compensatedhours, so they stop asking for time that has been made up."""
    try:
        from attendance_service_v2 import emit_attendance_changed
        emit_attendance_changed(employee_id, "permission_compensation")
    except Exception:
        pass
    try:
        done = [r for r in results if r.get("status") == "completed"]
        print(f"[PERMISSION] {employee_id}: compensation credited "
              f"{sum(r.get('credited_hours') or 0 for r in results):.2f}h, {len(done)} completed")
    except Exception:
        pass


def compensation_message(results):
    """One short line for the checkout toast, or ''."""
    credited = [r for r in results or [] if (r.get("credited_hours") or 0) > 0]
    if not credited:
        return ""

    def hm(hours):
        m = int(round(float(hours or 0) * 60))
        return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"

    if all(r["status"] == "completed" for r in credited):
        days = ", ".join(sorted({r.get("permission_date") or "" for r in credited}))
        return f"{hm(sum(r['required_hours'] for r in credited))} permission compensated - {days} marked Present"
    left = sum(r.get("remaining_hours") or 0 for r in credited)
    return f"{hm(sum(r['credited_hours'] for r in credited))} compensated, {hm(left)} remaining"


def recompute_compensation_from_attendance(row):
    """Hours this permission has made up according to the attendance actually recorded on its makeup day:
    time worked that day beyond the normal shift (less any permission time taken that same day), shared with the
    employee's other permissions due that day, oldest first."""
    employee_id = _normalize_employee_id(row.get("crc6f_employeeid"))
    day = compensation_deadline(row)
    if not employee_id or not day:
        return 0.0, {}
    _, duration = _shift_funcs()
    start, end = _base_shift_window(employee_id, day)
    shift_seconds = int((end - start).total_seconds())
    try:
        resolve, _ = _shift_funcs()
        shift = (resolve(employee_id) if resolve else None) or {}
        minutes = duration(shift.get("shift_start"), shift.get("shift_end")) if duration else None
        if minutes and minutes > 0:
            shift_seconds = int(minutes * 60)
    except Exception:
        pass
    same_day_rows = query_records(PERMISSION_ENTITY, filters={"crc6f_employeeid": employee_id}) or []
    lost = sum(_permission_seconds(r) for r in same_day_rows if _as_date(r.get("crc6f_date")) == day
               and not str(r.get("crc6f_status") or "").lower().startswith(("cancel", "reject")))
    worked = _get_worked_seconds_for_date(employee_id, day.isoformat())
    extra_hours = max(0.0, (worked - max(0, shift_seconds - lost)) / 3600.0)
    detail = {"makeup_date": day.isoformat(), "worked_hours": round(worked / 3600.0, 2),
              "shift_hours": round(shift_seconds / 3600.0, 2), "permission_hours_that_day": round(lost / 3600.0, 2),
              "extra_hours": round(extra_hours, 2)}
    due_same_day = [r for r in same_day_rows if compensation_deadline(r) == day
                    and compute_compensation_status(r, today=day)["status"] not in ("cancelled", "not_required")]
    due_same_day.sort(key=lambda r: (str(r.get("crc6f_date") or ""), str(r.get("crc6f_starttime") or ""),
                                     str(r.get("created_at") or "")))
    pool = extra_hours
    for r in due_same_day:
        give = min(pool, _num(r.get("crc6f_compensationhours")))
        if r.get("crc6f_permissionid") == row.get("crc6f_permissionid"):
            return round(give, 2), detail
        pool = max(0.0, pool - give)
    return 0.0, detail


# ================== ROUTES ==================

@permission_bp.route('', methods=['GET'])
def list_permissions():
    """List permission requests, optionally filtered by employee_id/status/date."""
    try:
        employee_id = _normalize_employee_id(request.args.get('employee_id', ''))
        status_filter = str(request.args.get('status') or '').strip()
        date_filter = str(request.args.get('date') or '').strip()

        filters = {}
        if employee_id:
            filters["crc6f_employeeid"] = employee_id
        if status_filter:
            filters["crc6f_status"] = status_filter
        if date_filter:
            filters["crc6f_date"] = date_filter

        rows = query_records(
            PERMISSION_ENTITY,
            filters=filters or None,
            order_by="created_at",
            order_desc=True,
        )
        requests_out = [_normalize_permission_row(r) for r in rows]
        return jsonify({"success": True, "requests": requests_out, "count": len(requests_out)}), 200
    except Exception as e:
        print(f"[ERROR] Failed to list permission requests: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e), "requests": []}), 500


@permission_bp.route('', methods=['POST'])
def create_permission():
    """Apply for a same-day hour-based permission."""
    employee_id = ""
    reason = ""
    start_time_str = ""
    end_time_str = ""
    date_str = ""
    try:
        now_local = _now_local()
        data = request.get_json() or {}
        employee_id = _normalize_employee_id(data.get('employee_id') or data.get('employeeId'))
        date_str = str(data.get('date') or '').strip()
        start_time_str = str(data.get('start_time') or data.get('startTime') or '').strip()
        end_time_str = str(data.get('end_time') or data.get('endTime') or '').strip()
        reason = str(data.get('reason') or '').strip()
        compensation_mode = str(data.get('compensation_mode') or data.get('compensationMode') or 'none').strip().lower()
        makeup_date_str = str(data.get('makeup_date') or data.get('makeupDate') or '').strip()

        # "Apply for Others": an admin logging a permission on behalf of another
        # employee (e.g. the employee informed they'd be out but never submitted
        # the request themselves). This is the only case allowed to backdate the
        # start time to earlier *today* - everything else about the request
        # (same-day only, compensation rules) still applies as normal.
        applied_by = _normalize_employee_id(data.get('applied_by') or data.get('appliedBy'))
        applied_for_others = bool(data.get('applied_for_others') or data.get('appliedForOthers'))

        if not employee_id:
            return jsonify({"success": False, "error": "employee_id is required"}), 400
        if not date_str:
            return jsonify({"success": False, "error": "date is required"}), 400
        if not start_time_str or not end_time_str:
            return jsonify({"success": False, "error": "start_time and end_time are required"}), 400
        if compensation_mode not in ("none", "today", "week"):
            return jsonify({"success": False, "error": "compensation_mode must be 'none', 'today', or 'week'"}), 400

        start_t = _parse_time_str(start_time_str)
        end_t = _parse_time_str(end_time_str)
        if not start_t or not end_t:
            return jsonify({"success": False, "error": "start_time/end_time must be in HH:MM format"}), 400
        if end_t <= start_t:
            return jsonify({"success": False, "error": "end_time must be after start_time"}), 400

        try:
            req_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"success": False, "error": "date must be in YYYY-MM-DD format"}), 400

        # Past times are rejected server-side too (UI already disables them),
        # Compensation hours owed = the permission's own duration.
        duration_seconds = (
            (end_t.hour * 3600 + end_t.minute * 60 + end_t.second)
            - (start_t.hour * 3600 + start_t.minute * 60 + start_t.second)
        )
        compensation_hours = round(duration_seconds / 3600.0, 2)

        makeup_date = None
        if compensation_mode == "today":
            makeup_date = req_date
        elif compensation_mode == "week":
            if not makeup_date_str:
                return jsonify({"success": False, "error": "makeup_date is required when compensation_mode is 'week'"}), 400
            try:
                makeup_date = datetime.strptime(makeup_date_str, "%Y-%m-%d").date()
            except ValueError:
                return jsonify({"success": False, "error": "makeup_date must be in YYYY-MM-DD format"}), 400
            if makeup_date < now_local.date():
                return jsonify({"success": False, "error": "makeup_date cannot be in the past"}), 400
            if makeup_date.weekday() == 6:
                return jsonify({"success": False, "error": "makeup_date cannot be a Sunday"}), 400
            week_start, week_end = _current_work_week_range(employee_id, req_date)
            if not (week_start <= makeup_date <= week_end):
                return jsonify({
                    "success": False,
                    "error": f"makeup_date must be within the current work week ({week_start.isoformat()} to {week_end.isoformat()})",
                }), 400

        payload = {
            "crc6f_permission_code": generate_permission_id(),
            "crc6f_employeeid": employee_id,
            "crc6f_date": req_date.isoformat(),
            "crc6f_starttime": start_t.strftime("%H:%M:%S"),
            "crc6f_endtime": end_t.strftime("%H:%M:%S"),
            "crc6f_status": "Pending",
            "crc6f_compensationmode": compensation_mode,
            "crc6f_compensationhours": compensation_hours if compensation_mode != "none" else 0,
            "crc6f_compensated": False,
        }
        if makeup_date:
            payload["crc6f_makeupdate"] = makeup_date.isoformat()
        if reason:
            payload["crc6f_reason"] = reason
        if applied_for_others:
            payload["crc6f_appliedforothers"] = True
            if applied_by:
                payload["crc6f_appliedby"] = applied_by

        created = create_record(PERMISSION_ENTITY, payload)
        normalized = _normalize_permission_row(created or payload)

        # If the window's start time has already passed (backdated "apply for
        # others" entry), don't wait for the next scheduler tick - pause the
        # employee's attendance (if an active session exists) immediately so
        # the record-keeping reflects reality right away.
        if applied_for_others and req_date == now_local.date() and now_local.time() >= start_t:
            try:
                _process_single_due_permission(created or payload, normalized.get("id"))
            except Exception as immediate_err:
                print(f"[PERMISSION] Immediate processing failed for backdated request: {immediate_err}")
                traceback.print_exc()

        try:
            if employee_id:
                emp_name = get_employee_name(employee_id) or employee_id
                recipients = get_l2_l3_emails()
                recipient_emails = [r["email"] for r in recipients if r.get("email")]
                if recipient_emails:
                    send_email(
                        subject=f"Permission Request: {emp_name} ({employee_id})",
                        recipients=recipient_emails,
                        body=(
                            f"Employee {emp_name} ({employee_id}) has submitted a Permission request "
                            f"for {date_str} from {start_time_str} to {end_time_str}. "
                            f"Reason: {reason or 'Not provided'}. Please review in HR Tool."
                        ),
                        html=f"""
                        <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;">
                            <h2 style="color:#1a73e8;">🕒 New Permission Request</h2>
                            <table style="width:100%;border-collapse:collapse;">
                                <tr><td style="padding:8px;font-weight:bold;">Employee</td><td style="padding:8px;">{emp_name} ({employee_id})</td></tr>
                                <tr style="background:#f8f9fa;"><td style="padding:8px;font-weight:bold;">Date</td><td style="padding:8px;">{date_str}</td></tr>
                                <tr><td style="padding:8px;font-weight:bold;">Time</td><td style="padding:8px;">{start_time_str} - {end_time_str}</td></tr>
                                <tr style="background:#f8f9fa;"><td style="padding:8px;font-weight:bold;">Reason</td><td style="padding:8px;">{reason or 'Not provided'}</td></tr>
                            </table>
                            <p style="margin-top:16px;color:#5f6368;">Note: attendance already auto-pauses at the start time regardless of approval; this is for record-keeping.</p>
                        </div>
                        """,
                        async_send=True,
                    )
        except Exception as mail_err:
            print(f"[WARN] Failed to send permission request email: {mail_err}")
            traceback.print_exc()

        return jsonify({
            "success": True,
            "message": "Permission request submitted successfully",
            "request": normalized,
        }), 201
    except Exception as e:
        print(f"[ERROR] Failed to create permission request: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@permission_bp.route('/<request_id>/approve', methods=['POST'])
def approve_permission(request_id):
    """Audit-only approval. Does not affect the auto-pause behavior."""
    try:
        row = get_record(PERMISSION_ENTITY, request_id)
        if not row:
            return jsonify({"success": False, "error": "Permission request not found"}), 404
        approved_by = callers.decide_as(row.get("crc6f_employeeid"))  # from the sign-in, never from the request

        update_record(PERMISSION_ENTITY, request_id, {
            "crc6f_status": "Approved",
            "crc6f_approvedby": approved_by,
            "crc6f_approvedon": datetime.now(timezone.utc).isoformat(),
        })
        return jsonify({"success": True, "message": "Permission request approved", "request_id": request_id}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        print(f"[ERROR] Failed to approve permission request {request_id}: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@permission_bp.route('/<request_id>/reject', methods=['POST'])
def reject_permission(request_id):
    """Audit-only rejection. Does not affect the auto-pause behavior."""
    try:
        data = request.get_json() or {}
        rejection_reason = str(data.get('reason') or '').strip()
        row = get_record(PERMISSION_ENTITY, request_id)
        if not row:
            return jsonify({"success": False, "error": "Permission request not found"}), 404
        rejected_by = callers.decide_as(row.get("crc6f_employeeid"))

        update_record(PERMISSION_ENTITY, request_id, {
            "crc6f_status": "Rejected",
            "crc6f_rejectionreason": rejection_reason,
            "crc6f_approvedby": rejected_by,
        })
        return jsonify({"success": True, "message": "Permission request rejected", "request_id": request_id}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        print(f"[ERROR] Failed to reject permission request {request_id}: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@permission_bp.route('/compensation-due', methods=['GET'])
def list_compensation_due():
    """
    Org-wide list of permission compensations for the Admin Dashboard's Permission Monitor.
    Status comes from compute_compensation_status(): pending / partial / completed / overdue / cancelled.
    ?status=pending,partial,overdue (default: the open ones). ?status=all returns every row that owes hours.
    Inactive employees are left out (18 plan, D5).
    """
    try:
        wanted_raw = str(request.args.get('status') or '').strip().lower()
        if wanted_raw in ('', 'open'):
            wanted = set(OPEN_COMP_STATUSES)
        elif wanted_raw == 'all':
            wanted = set(COMP_STATUSES) - {"not_required"}
        else:
            wanted = {w.strip() for w in wanted_raw.split(',') if w.strip() in COMP_STATUSES}
        rows = query_records(PERMISSION_ENTITY) or []
        today = _now_local().date()
        try:
            import employee_scope
        except Exception:
            employee_scope = None
        due = []
        for row in rows:
            info = compute_compensation_status(row, today)
            if info["status"] not in wanted:
                continue
            employee_id = _normalize_employee_id(row.get("crc6f_employeeid"))
            if employee_scope and employee_scope.is_inactive(employee_id):
                continue
            due.append({
                "id": row.get("crc6f_permissionid"),
                "permission_id": row.get("crc6f_permission_code"),
                "employee_id": employee_id,
                "employee_name": get_employee_name(employee_id) or employee_id,
                "permission_date": str(row.get("crc6f_date") or "")[:10],
                "start_time": str(row.get("crc6f_starttime") or "")[:5],
                "end_time": str(row.get("crc6f_endtime") or "")[:5],
                "hours_due": info["required_hours"],
                "required_hours": info["required_hours"],
                "compensated_hours": info["compensated_hours"],
                "remaining_hours": info["remaining_hours"],
                "makeup_date": info["deadline"],
                "deadline": info["deadline"],
                "compensation_mode": str(row.get("crc6f_compensationmode") or "none").strip().lower(),
                "status": info["status"],
                "overdue": info["status"] == "overdue",
            })
        order = {"overdue": 0, "partial": 1, "pending": 2, "completed": 3, "cancelled": 4}
        due.sort(key=lambda r: (order.get(r["status"], 9), r.get("makeup_date") or "", r.get("employee_id") or ""))
        counts = {}
        for r in due:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        return jsonify({"success": True, "due": due, "count": len(due), "counts": counts}), 200
    except Exception as e:
        print(f"[ERROR] Failed to list compensation-due: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e), "due": []}), 500


def _require_monitor_access():
    """The same access the Admin Dashboard's Permission Monitor has."""
    return callers.require_page("admin_dashboard", "view_admin_dashboard")


def _find_permission(request_id):
    row = None
    try:
        row = get_record(PERMISSION_ENTITY, request_id)
    except Exception:
        row = None
    if not row:
        rows = query_records(PERMISSION_ENTITY, filters={"crc6f_permission_code": request_id}) or []
        row = rows[0] if rows else None
    return row


def _attendance_summary(employee_id, date_str):
    if not date_str:
        return None
    try:
        from attendance_service_v2 import fetch_attendance_record, FIELD_STATUS, FIELD_CHECKIN, FIELD_CHECKOUT
        att = fetch_attendance_record(employee_id, date_str) or {}
    except Exception:
        att = {}
    worked = _get_worked_seconds_for_date(employee_id, date_str)
    return {
        "date": date_str,
        "status": att.get("crc6f_status"),
        "check_in": att.get("crc6f_checkin"),
        "check_out": att.get("crc6f_checkout"),
        "worked_hours": round(worked / 3600.0, 2),
    }


def _compensation_detail(row):
    employee_id = _normalize_employee_id(row.get("crc6f_employeeid"))
    info = compute_compensation_status(row)
    permission_date = str(row.get("crc6f_date") or "")[:10]
    log = [{
        "event_type": r.get("event_type"),
        "hours_credited": _num(r.get("hours_credited")),
        "before": r.get("before_json"),
        "after": r.get("after_json"),
        "reason": r.get("reason"),
        "performed_by": r.get("performed_by"),
        "created_at": r.get("created_at"),
    } for r in _compensation_log(row.get("crc6f_permissionid"))]
    return {
        "permission": _normalize_permission_row(row),
        "employee_name": get_employee_name(employee_id) or employee_id,
        "compensation": info,
        "attendance": {
            "permission_day": _attendance_summary(employee_id, permission_date),
            "makeup_day": _attendance_summary(employee_id, info["deadline"]) if info["deadline"] else None,
        },
        "log": log,
    }


@permission_bp.route('/<request_id>/compensation', methods=['GET'])
def get_compensation_detail(request_id):
    try:
        _require_monitor_access()
        row = _find_permission(request_id)
        if not row:
            return jsonify({"success": False, "error": "Permission not found"}), 404
        return jsonify({"success": True, **_compensation_detail(row)}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@permission_bp.route('/<request_id>/compensation/recalculate', methods=['POST'])
def recalculate_compensation(request_id):
    """Re-read the makeup day's attendance and set the credited hours from it."""
    try:
        who = _require_monitor_access()
        row = _find_permission(request_id)
        if not row:
            return jsonify({"success": False, "error": "Permission not found"}), 404
        if compute_compensation_status(row)["status"] in ("cancelled", "not_required"):
            return jsonify({"success": False, "error": "This permission owes no compensation."}), 409
        hours, detail = recompute_compensation_from_attendance(row)
        result = _apply_credit(row, 0, "recalculate", reason=f"Recalculated from attendance: {detail}",
                               performed_by=who["employee_id"], set_total=hours)
        return jsonify({"success": True, "result": result, "basis": detail, **_compensation_detail(row)}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@permission_bp.route('/<request_id>/compensation', methods=['PATCH'])
def correct_compensation(request_id):
    """Admin correction: {compensated_hours?, status?, makeup_date?, reason}. 'overdue' is never set by hand."""
    try:
        who = _require_monitor_access()
        row = _find_permission(request_id)
        if not row:
            return jsonify({"success": False, "error": "Permission not found"}), 404
        if _normalize_employee_id(row.get("crc6f_employeeid")) == who["employee_id"]:
            return jsonify({"success": False, "error": "You can't correct your own permission. Please ask another admin."}), 403
        data = request.get_json(silent=True) or {}
        reason = str(data.get("reason") or "").strip()
        if not reason:
            return jsonify({"success": False, "error": "A reason is required for a correction."}), 400
        owed = round(_num(row.get("crc6f_compensationhours")), 2)
        status = str(data.get("status") or "").strip().lower() or None
        if status == "overdue":
            return jsonify({"success": False, "error": "Overdue is worked out from the makeup date and can't be set by hand."}), 400
        if status and status not in ("pending", "partial", "completed", "cancelled"):
            return jsonify({"success": False, "error": f"Unknown status '{status}'."}), 400

        hours = data.get("compensated_hours")
        if hours not in (None, ""):
            try:
                hours = round(float(hours), 2)
            except (TypeError, ValueError):
                return jsonify({"success": False, "error": "compensated_hours must be a number."}), 400
            if hours < 0 or hours > owed:
                return jsonify({"success": False, "error": f"compensated_hours must be between 0 and {owed}."}), 400
        else:
            hours = None

        before = compute_compensation_status(row)
        extra = {}
        makeup = data.get("makeup_date")
        if makeup:
            makeup_d = _as_date(makeup)
            if not makeup_d:
                return jsonify({"success": False, "error": "makeup_date must be YYYY-MM-DD."}), 400
            extra = {"crc6f_makeupdate": makeup_d.isoformat(), "crc6f_compensationdeadline": makeup_d.isoformat()}
            if str(row.get("crc6f_compensationmode") or "").lower() == "today" and makeup_d != _as_date(row.get("crc6f_date")):
                extra["crc6f_compensationmode"] = "week"
            _save_permission(row.get("crc6f_permissionid"), extra)
            row.update(extra)

        if status == "cancelled":
            payload = {"crc6f_compensationstatus": "cancelled", "crc6f_lastcompensationcheck": datetime.now(timezone.utc).isoformat()}
            _save_permission(row.get("crc6f_permissionid"), payload)
            row.update(payload)
            after = compute_compensation_status(row)
            _log_compensation(row, "admin_correction", 0, {"compensated_hours": before["compensated_hours"], "status": before["status"], **extra},
                              {"compensated_hours": after["compensated_hours"], "status": "cancelled"}, reason, who["employee_id"])
            return jsonify({"success": True, **_compensation_detail(row)}), 200

        if status == "completed":
            hours = owed
        elif status == "pending" and hours is None:
            hours = 0.0
        elif status == "partial" and (hours is None or hours <= 0 or hours >= owed):
            return jsonify({"success": False, "error": "For 'partial', give compensated_hours above 0 and below the owed hours."}), 400
        if str(row.get("crc6f_compensationstatus") or "").lower() == "cancelled":
            row["crc6f_compensationstatus"] = "pending"  # reopening a cancelled one
        result = _apply_credit(row, 0, "admin_correction", reason=reason, performed_by=who["employee_id"],
                               set_total=before["compensated_hours"] if hours is None else hours)
        return jsonify({"success": True, "result": result, **_compensation_detail(row)}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e)}), 500


@permission_bp.route('/active/<employee_id>', methods=['GET'])
def get_active_permission(employee_id):
    """
    Return today's permission window (if any) that the employee is currently
    inside of, for the dashboard "On Permission until X" banner.
    """
    try:
        employee_id = _normalize_employee_id(employee_id)
        now_local = _now_local()
        today_str = now_local.date().isoformat()

        rows = query_records(
            PERMISSION_ENTITY,
            filters={"crc6f_employeeid": employee_id, "crc6f_date": today_str},
        )

        active = None
        for row in rows:
            start_t = _parse_time_str(row.get("crc6f_starttime"))
            end_t = _parse_time_str(row.get("crc6f_endtime"))
            if not start_t or not end_t:
                continue
            if start_t <= now_local.time() <= end_t:
                active = row
                break

        if not active:
            return jsonify({"success": True, "active": False}), 200

        normalized = _normalize_permission_row(active)
        return jsonify({"success": True, "active": True, "request": normalized}), 200
    except Exception as e:
        print(f"[ERROR] Failed to get active permission for {employee_id}: {e}")
        traceback.print_exc()
        return jsonify({"success": False, "error": str(e), "active": False}), 500


# ================== AUTO-PAUSE SCHEDULER ==================

def _process_single_due_permission(row, record_id=None):
    """
    Force-checkout the employee tied to a single permission row (if they have
    an active session), then mark the permission as processed either way so
    it is never retried by the scheduler. Shared by the scheduler tick and
    the "apply for others" immediate-processing path for backdated entries.
    """
    from attendance_service_v2 import perform_checkout_v2

    employee_id = _normalize_employee_id(row.get("crc6f_employeeid"))
    record_id = record_id or row.get("crc6f_permissionid")
    if not employee_id or not record_id:
        return
    try:
        now_utc = int(datetime.now(timezone.utc).timestamp())
        pause_end = int(row.get("crc6f_pauseend") or 0)
        if pause_end > 0 and now_utc >= pause_end:
            print(f"[PERMISSION-SCHEDULER] Permission {row.get('crc6f_permission_code')} is for a past time. Skipping auto-pause.")
        else:
            result = perform_checkout_v2(employee_id, tz_name=PERMISSION_TZ)
            if result.get("success"):
                print(f"[PERMISSION-SCHEDULER] Auto-paused attendance for {employee_id} "
                      f"(permission {row.get('crc6f_permission_code')})")
            elif result.get("error") == "NO_ACTIVE_SESSION":
                print(f"[PERMISSION-SCHEDULER] {employee_id} had no active session at permission "
                      f"start time - nothing to pause ({row.get('crc6f_permission_code')})")
            else:
                print(f"[PERMISSION-SCHEDULER] Checkout failed for {employee_id}: {result.get('error')}")
    except Exception as checkout_err:
        print(f"[PERMISSION-SCHEDULER] Error force-checking-out {employee_id}: {checkout_err}")
        traceback.print_exc()
    finally:
        # Mark processed regardless of outcome so we never retry/spam.
        try:
            update_record(PERMISSION_ENTITY, record_id, {
                "crc6f_pausedat": datetime.now(timezone.utc).isoformat(),
            })
        except Exception as mark_err:
            print(f"[PERMISSION-SCHEDULER] Failed to mark permission {record_id} as paused: {mark_err}")


def _process_due_permissions():
    """
    Find today's permissions whose start_time has arrived and that haven't
    been processed yet (crc6f_pausedat IS NULL). Force-checkout any employee
    with an active session, then mark the permission as processed either way
    so it is never retried.
    """
    try:
        now_local = _now_local()
        today_str = now_local.date().isoformat()

        rows = query_records(PERMISSION_ENTITY, filters={"crc6f_date": today_str})
        due_rows = []
        for row in rows:
            if row.get("crc6f_pausedat"):
                continue
            start_t = _parse_time_str(row.get("crc6f_starttime"))
            if not start_t:
                continue
            if now_local.time() >= start_t:
                due_rows.append(row)

        for row in due_rows:
            _process_single_due_permission(row)
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] Tick error: {e}")
        traceback.print_exc()


def _get_worked_seconds_for_date(employee_id, date_str):
    """Best-effort total worked seconds for an employee on a given date.
    Uses the live login-activity row if the session is still open/from that
    day, otherwise falls back to the stored attendance record's duration."""
    from attendance_service_v2 import (
        fetch_login_activity, fetch_attendance_record,
        LA_FIELD_CHECKIN_TS, LA_FIELD_CHECKOUT_TS, LA_FIELD_BASE_SECONDS, LA_FIELD_TOTAL_SECONDS,
        FIELD_DURATION,
    )
    try:
        la = fetch_login_activity(employee_id, date_str)
        if la:
            checkin_ts = la.get(LA_FIELD_CHECKIN_TS)
            checkout_ts = la.get(LA_FIELD_CHECKOUT_TS)
            base_seconds = int(la.get(LA_FIELD_BASE_SECONDS) or 0)
            total_stored = int(la.get(LA_FIELD_TOTAL_SECONDS) or 0)
            if checkin_ts and not checkout_ts:
                now_ts = int(datetime.now(timezone.utc).timestamp())
                return base_seconds + max(0, now_ts - int(checkin_ts))
            if total_stored:
                return total_stored
            return base_seconds
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] login_activity lookup failed for {employee_id} on {date_str}: {e}")

    try:
        att = fetch_attendance_record(employee_id, date_str)
        if att:
            return int(float(att.get(FIELD_DURATION) or 0) * 3600)
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] attendance_record lookup failed for {employee_id} on {date_str}: {e}")
    return 0


def _upgrade_attendance_status_to_present(employee_id, date_str):
    """
    Retroactively upgrade the ORIGINAL permission day's attendance status to
    Present once its compensation has been fulfilled on the makeup day. The
    permission day itself is short by the permission's duration (attendance
    auto-paused during that window), so without this it would otherwise stay
    stuck at Half-day/Absent even after the employee has made up the hours.
    """
    from attendance_service_v2 import fetch_attendance_record, ATTENDANCE_ENTITY, FIELD_RECORD_ID, FIELD_STATUS

    try:
        att = fetch_attendance_record(employee_id, date_str)
        if not att:
            return
        record_id = att.get(FIELD_RECORD_ID) or att.get("crc6f_table13id")
        if not record_id or att.get(FIELD_STATUS) == "P":
            return
        update_record(ATTENDANCE_ENTITY, record_id, {FIELD_STATUS: "P"})
        print(f"[PERMISSION-SCHEDULER] Upgraded {employee_id} attendance on {date_str} to Present "
              f"(compensation fulfilled)")
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] Failed to upgrade attendance status for {employee_id} on {date_str}: {e}")


# Makeup days older than this are not re-read from attendance on every tick (use Recalculate for those).
_COMP_RECHECK_DAYS = int(os.getenv("PERMISSION_COMP_RECHECK_DAYS", "14") or 14)


def _process_compensation_fulfillment():
    """
    Safety net for the checkout credit (18 plan, P1). For every permission whose makeup day is over and that still
    owes hours, credit the time the attendance shows was worked beyond the normal shift that day. It never lowers
    what is already credited, so it can't undo a checkout credit or count the same time twice. It also saves the
    computed status, so rows whose deadline passed show as overdue, and the original day turns Present when the
    hours are complete. Missed or regularised checkouts are caught here on the next tick.
    """
    try:
        today = _now_local().date()
        rows = query_records(PERMISSION_ENTITY, filters={"crc6f_compensated": False}) or []
        for row in rows:
            try:
                info = compute_compensation_status(row, today)
                if info["status"] not in ("pending", "partial", "overdue"):
                    stored = str(row.get("crc6f_compensationstatus") or "").lower()
                    if info["status"] == "completed" and stored != "completed" and not _COMP_SCHEMA["missing"]:
                        _apply_credit(row, 0, "scheduler")
                    continue
                deadline = _as_date(info["deadline"])
                if not deadline or deadline >= today:
                    continue  # makeup day not over: the checkout credit handles it
                hours = 0.0
                if (today - deadline).days <= _COMP_RECHECK_DAYS:
                    hours, _detail = recompute_compensation_from_attendance(row)
                if hours > info["compensated_hours"] + 0.009:
                    _apply_credit(row, 0, "scheduler", reason="Makeup day over; credited from attendance",
                                  set_total=hours)
                elif not _COMP_SCHEMA["missing"] and str(row.get("crc6f_compensationstatus") or "").lower() != info["status"]:
                    _save_permission(row.get("crc6f_permissionid"), {
                        "crc6f_compensationstatus": info["status"],
                        "crc6f_lastcompensationcheck": datetime.now(timezone.utc).isoformat(),
                    })
            except Exception as row_err:
                print(f"[PERMISSION-SCHEDULER] Compensation check failed for {row.get('crc6f_permission_code')}: {row_err}")
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] Compensation fulfillment check error: {e}")
        traceback.print_exc()


def _tick():
    global _scheduler_timer
    if not _scheduler_running:
        return
    try:
        _process_due_permissions()
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] Unexpected tick error: {e}")
        traceback.print_exc()
    try:
        _process_compensation_fulfillment()
    except Exception as e:
        print(f"[PERMISSION-SCHEDULER] Unexpected compensation-tick error: {e}")
        traceback.print_exc()
    finally:
        if _scheduler_running:
            _scheduler_timer = threading.Timer(_TICK_SECONDS, _tick)
            _scheduler_timer.daemon = True
            _scheduler_timer.start()


# Global pointers to avoid circular imports
RESOLVE_SHIFT_FUNC = None
SHIFT_DURATION_FUNC = None

def setup_permission_scheduler(app=None, resolve_func=None, duration_func=None):
    """Start the permission auto-pause scheduler. Safe to call multiple times."""
    global _scheduler_running, RESOLVE_SHIFT_FUNC, SHIFT_DURATION_FUNC
    
    if resolve_func: RESOLVE_SHIFT_FUNC = resolve_func
    if duration_func: SHIFT_DURATION_FUNC = duration_func

    if _scheduler_running:
        print("[PERMISSION-SCHEDULER] Already running, skipping duplicate setup")
        return

    _scheduler_running = True
    print(f"[PERMISSION-SCHEDULER] Starting auto-pause scheduler (every {_TICK_SECONDS}s, timezone: {PERMISSION_TZ})")
    _tick()

    if app:
        app._permission_scheduler_running = True


def shutdown_permission_scheduler():
    global _scheduler_timer, _scheduler_running
    _scheduler_running = False
    if _scheduler_timer:
        _scheduler_timer.cancel()
        _scheduler_timer = None
    print("[PERMISSION-SCHEDULER] Shutdown complete")
