"""Daily recurring meetings in Internal Works (22 plan, step 4 B1).

A meeting is set up once (crc6f_meetings). Each day it runs gets its own record with a copy of the name, time and length
(crc6f_meeting_days), so later edits never change the past. Each person's start and stop is a session
(crc6f_meeting_sessions). Meetings are not tasks, so they can't be overdue and don't fill the task lists.

The day's record is made the first time anything asks for it. The time goes into the same timesheet as task time, marked
as a meeting. One person has one running timer: starting a meeting stops and saves a running task, and the reverse.
"""
import os
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

import callers
import daily
import employee_scope
import time_tracking
from daily import Invalid, table

bp_meetings = Blueprint("meetings", __name__, url_prefix="/api")

MEETINGS, DAYS, SESSIONS = "crc6f_meetings", "crc6f_meeting_days", "crc6f_meeting_sessions"
START_WINDOW = timedelta(minutes=5)   # a meeting starts by itself up to this long after its time
WARN_BEFORE = timedelta(minutes=5)    # "extend?" is asked this long before the planned end
TICK_SECONDS = 20

_day_lock = threading.Lock()
_person_locks = defaultdict(threading.RLock)


# ------------------------------------------------------------------ small helpers
def person_lock(employee):
    return _person_locks[callers.emp_id(employee)]


def _now():
    return datetime.now(timezone.utc)


def _dt(value):
    if not value:
        return None
    d = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _one(name, **eq):
    q = table(name).select("*")
    for k, v in eq.items():
        q = q.eq(k, v)
    rows = q.limit(1).execute().data or []
    return rows[0] if rows else None


def _duplicate(error):
    return "23505" in str(error) or "duplicate key" in str(error)


def _tell(employee, what):
    """Ask this person's open pages to refresh. Never blocks or fails the action."""
    def send():
        try:
            import requests
            requests.post(f"{os.getenv('SOCKET_SERVER_URL', 'http://localhost:4001')}/emit", timeout=2,
                          json={"event": "meeting:changed", "data": {"employee_id": employee, "what": what}})
        except Exception:
            pass
    threading.Thread(target=send, daemon=True).start()


def log_columns(code):
    """Extra timesheet columns for a meeting row."""
    row = _one(MEETINGS, code=str(code or ""))
    return {"crc6f_entrykind": "meeting", **({"crc6f_meetingid": row["id"]} if row else {})}


# ------------------------------------------------------------------ the day's records
def day_rows(day, meetings=None):
    """{meeting id: record} for a day. Today's missing records are created; other days are only read."""
    have = {r["meeting_id"]: r for r in table(DAYS).select("*").eq("meeting_date", day.isoformat()).execute().data or []}
    if day != daily.now_ist().date():
        return have
    if meetings is None:
        meetings = table(MEETINGS).select("*").execute().data or []
    wanted = [m for m in meetings if m.get("is_active") and m["id"] not in have and daily.runs_on(m, day)]
    if not wanted:
        return have
    with _day_lock:
        for m in wanted:
            row = _one(DAYS, meeting_id=m["id"], meeting_date=day.isoformat())
            if not row:
                try:
                    row = table(DAYS).insert({"meeting_id": m["id"], "meeting_date": day.isoformat(), "name": m["name"],
                                              "start_time": m["start_time"], "planned_minutes": m["planned_minutes"]
                                              }).execute().data[0]
                except Exception as exc:  # another server process made it first
                    if not _duplicate(exc):
                        raise
                    row = _one(DAYS, meeting_id=m["id"], meeting_date=day.isoformat())
            have[m["id"]] = row
    return have


def _sessions(day_ids, employee=None):
    if not day_ids:
        return []
    out, offset = [], 0
    while True:
        q = table(SESSIONS).select("*").in_("meeting_day_id", list(day_ids))
        if employee:
            q = q.eq("employee_id", employee)
        rows = q.order("started_at").order("id").range(offset, offset + 999).execute().data or []
        out += rows
        if len(rows) < 1000:
            return out
        offset += 1000


def _running(employee):
    rows = table(SESSIONS).select("*").eq("employee_id", employee).is_("ended_at", "null").limit(1).execute().data
    return rows[0] if rows else None


def _seconds(session, now):
    return max(0, int(((_dt(session.get("ended_at")) or now) - _dt(session["started_at"])).total_seconds()))


def _shown(session, day_row, code):
    end = _dt(session.get("planned_end_at"))
    prompted = _dt(session.get("extend_prompted_for"))
    return {"session_id": session["id"], "day_id": session["meeting_day_id"], "meeting_id": day_row["meeting_id"],
            "code": code, "name": day_row["name"], "started_at": _dt(session["started_at"]).isoformat(),
            "planned_end_at": end.isoformat() if end else None, "auto_started": bool(session.get("auto_started")),
            "prompt_answered": bool(end and prompted == end)}


# ------------------------------------------------------------------ start and stop
def _save_time(session):
    """Put a finished session in the timesheet. Left unsaved when that fails, so it can be tried again."""
    seconds = _seconds(session, _now())
    saved = True
    if seconds > 0:
        day_row = _one(DAYS, id=session["meeting_day_id"])
        meeting = _one(MEETINGS, id=day_row["meeting_id"])
        _, saved, error = time_tracking.save_timesheet_segment(
            session["employee_id"], _dt(session["started_at"]).astimezone(daily.IST).date().isoformat(), seconds,
            project_id=time_tracking.MEETING_PROJECT, task_id=meeting["code"], task_name=day_row["name"],
            billing_type="Non-billable", keep_local=False,
            extra={"crc6f_entrykind": "meeting", "crc6f_meetingid": meeting["id"]})
        if not saved:
            print(f"[MEETINGS] Time not saved yet for session {session['id']}: {str(error)[:200]}")
    if saved:
        table(SESSIONS).update({"timesheet_saved": True}).eq("id", session["id"]).execute()
    return saved


def _stop(session, stop_iso=None):
    end = max(_dt(stop_iso) or _now(), _dt(session["started_at"])).isoformat()
    hit = table(SESSIONS).update({"ended_at": end}).eq("id", session["id"]).is_("ended_at", "null").execute().data
    if not hit:
        return None  # already stopped somewhere else
    session = {**session, "ended_at": end}
    saved = _save_time(session)
    _tell(session["employee_id"], "stopped")
    return {"session_id": session["id"], "seconds": _seconds(session, _now()), "timesheet_saved": saved}


def stop_running_for(employee, stop_iso=None):
    """Stop and save this person's running meeting, if any. Used when a task starts and at every checkout."""
    employee = callers.emp_id(employee)
    if not employee:
        return None
    with _person_locks[employee]:
        try:
            session = _running(employee)
        except Exception as exc:
            if daily.needs_update(exc):
                return None
            raise
        return _stop(session, stop_iso) if session else None


def retry_unsaved(employee=None):
    q = table(SESSIONS).select("*").eq("timesheet_saved", False).not_.is_("ended_at", "null")
    if employee:
        q = q.eq("employee_id", employee)
    for session in q.limit(50).execute().data or []:
        with _person_locks[session["employee_id"]]:
            fresh = _one(SESSIONS, id=session["id"])
            if fresh and fresh.get("ended_at") and not fresh.get("timesheet_saved"):
                _save_time(fresh)


def _start(employee, day_row, auto=False):
    """(session, paused task or None). One running timer per person, so whatever else runs is saved first."""
    with _person_locks[employee]:
        current = _running(employee)
        if current and current["meeting_day_id"] == day_row["id"]:
            return current, None
        if auto and _sessions([day_row["id"]], employee):
            return None, None  # it already ran today; stopping it means "I'm done"
        if auto and employee not in daily.checked_in_ids(employee):
            return None, None  # checked out a moment ago
        if current:
            _stop(current)
        now = _now()
        tasks = time_tracking.stop_running_tasks(employee, now.isoformat())
        row = {"meeting_day_id": day_row["id"], "employee_id": employee, "started_at": now.isoformat(),
               "planned_end_at": (now + timedelta(minutes=int(day_row.get("planned_minutes") or 30))).isoformat(),
               "auto_started": auto, "timesheet_saved": False}
        try:
            session = table(SESSIONS).insert(row).execute().data[0]
        except Exception as exc:
            if not _duplicate(exc):
                raise
            session = _running(employee)
        _tell(employee, "auto_started" if auto else "started")
        return session, (tasks[0] if tasks else None)


def auto_start_due(only=None):
    """Start each meeting for the people who are checked in when its time comes. Safe to call as often as you like."""
    if os.getenv("DAILY_MEETINGS", "on").strip().lower() in ("off", "false", "0"):
        return 0
    now = daily.now_ist()
    meetings = [m for m in table(MEETINGS).select("*").eq("is_active", True).execute().data or [] if m.get("auto_start")]
    rows = day_rows(now.date(), meetings) if meetings else {}
    started, present = 0, None
    for m in sorted(meetings, key=lambda m: str(m["start_time"])):
        row = rows.get(m["id"])
        if not row:
            continue
        hour, minute = daily.hhmm(row["start_time"]).split(":")
        begins = now.replace(hour=int(hour), minute=int(minute), second=0, microsecond=0)
        if not begins <= now < begins + START_WINDOW:
            continue
        if present is None:
            present = daily.checked_in_ids(only)
        done = {callers.emp_id(s["employee_id"]) for s in _sessions([row["id"]], only)}
        for employee in sorted(present - done):
            if daily.is_for(m.get("attendees"), employee) and callers.is_counted(employee):
                try:
                    started += bool(_start(employee, row, auto=True)[0])
                except Exception as exc:  # one person's problem never stops the others
                    print(f"[MEETINGS] Auto-start failed for one person: {type(exc).__name__}")
    return started


# ------------------------------------------------------------------ routes
@bp_meetings.route("/meetings", methods=["GET"])
def list_meetings():
    """?date=YYYY-MM-DD: that day's meetings for the signed-in person. ?manage=1: every meeting, for the set-up window."""
    try:
        who = callers.require_caller()
        me = who["employee_id"]
        if request.args.get("manage"):
            daily.require_editor()
            rows = table(MEETINGS).select("*").order("start_time").execute().data or []
            return jsonify({"success": True, "meetings": [{**r, "start_time": daily.hhmm(r["start_time"])} for r in rows]})

        today = daily.now_ist().date()
        day = daily.read_date(request.args.get("date"), today)
        tracked = callers.is_tracked(me)
        if day == today and tracked:
            for step in (auto_start_due, retry_unsaved):  # the timer thread does this too; this covers a restart
                try:
                    step(me)
                except Exception as exc:
                    if daily.needs_update(exc):
                        raise
                    print(f"[MEETINGS] {step.__name__}: {type(exc).__name__}")

        now = _now()
        templates = {m["id"]: m for m in table(MEETINGS).select("*").execute().data or []}
        rows = day_rows(day, list(templates.values()))
        by_day = defaultdict(list)
        for s in _sessions([r["id"] for r in rows.values()], me):
            by_day[s["meeting_day_id"]].append(s)
        out = []
        for mid, r in rows.items():
            m, mine = templates.get(mid) or {}, by_day.get(r["id"], [])
            # a meeting that is paused, or that isn't for me any more, stays visible where I have time on it
            if not mine and not (daily.is_for(m.get("attendees"), me) and (m.get("is_active") or day != today)):
                continue
            live = next((s for s in mine if not s.get("ended_at")), None)
            out.append({"day_id": r["id"], "meeting_id": mid, "code": m.get("code"), "name": r["name"],
                        "project_id": m.get("project_id"), "start_time": daily.hhmm(r["start_time"]),
                        "planned_minutes": r["planned_minutes"], "auto_start": bool(m.get("auto_start")),
                        "is_active": bool(m.get("is_active")),
                        "total_seconds": sum(_seconds(s, now) for s in mine if s.get("ended_at")),
                        "unsaved": any(s.get("ended_at") and not s.get("timesheet_saved") for s in mine),
                        "running": _shown(live, r, m.get("code")) if live else None})
        out.sort(key=lambda x: (x["start_time"], x["name"]))

        running = next((x["running"] for x in out if x["running"]), None)
        if day == today and not running and tracked:  # left running from an earlier day
            s = _running(me)
            r = _one(DAYS, id=s["meeting_day_id"]) if s else None
            running = _shown(s, r, (templates.get(r["meeting_id"]) or {}).get("code")) if r else None
        return jsonify({"success": True, "date": day.isoformat(), "today": today.isoformat(), "server_now": now.isoformat(),
                        "meetings": out, "running": running, "tracked": tracked, "can_manage": daily.is_editor(who)})
    except Exception as exc:
        return daily.answer(exc)


def _fields(body, creating):
    """Checked columns from the request; only the ones it sent when editing."""
    out = {}
    if creating or "name" in body:
        out["name"] = daily.read_name(body.get("name"))
    if creating or "start_time" in body:
        out["start_time"] = daily.read_time(body.get("start_time"))
    if creating or "planned_minutes" in body:
        try:
            out["planned_minutes"] = int(body.get("planned_minutes") or 30)
        except (TypeError, ValueError):
            out["planned_minutes"] = 0
        if not 5 <= out["planned_minutes"] <= 480:
            raise Invalid("Enter a length between 5 and 480 minutes.")
    if creating or "weekdays" in body:
        out["weekdays"] = daily.read_weekdays(body.get("weekdays") or (daily.ALL_DAYS if creating else None))
    if "attendees" in body:
        out["attendees"] = daily.read_people(body["attendees"])
    for key in ("skip_holidays", "auto_start", "is_active"):
        if key in body:
            if not isinstance(body[key], bool):
                raise Invalid(f"{key} must be true or false.")
            out[key] = body[key]
    if creating or "project_id" in body:
        out["project_id"] = daily.internal_project(body.get("project_id") or time_tracking.MEETING_PROJECT, "recurring")
    return out


@bp_meetings.route("/meetings", methods=["POST"])
def create_meeting():
    try:
        who = daily.require_editor()
        row = {**_fields(request.get_json(silent=True) or {}, True), "created_by": who["employee_id"]}
        for _ in range(5):
            numbers = [int(r["code"][3:]) for r in table(MEETINGS).select("code").execute().data or []
                       if str(r.get("code") or "")[:3] == "MTG" and str(r["code"])[3:].isdigit()]
            try:
                saved = table(MEETINGS).insert({"is_active": True, "auto_start": True, "skip_holidays": True, **row,
                                                "code": f"MTG{max(numbers, default=0) + 1:03d}"}).execute().data[0]
                return jsonify({"success": True, "meeting": saved}), 201
            except Exception as exc:
                if not _duplicate(exc):
                    raise
        raise Invalid("Could not save the meeting. Please try again.", 409)
    except Exception as exc:
        return daily.answer(exc)


@bp_meetings.route("/meetings/<meeting_id>", methods=["PATCH"])
def update_meeting(meeting_id):
    """Edit, pause (is_active false) or resume. Past days keep their own copy. Today changes only while nobody has
    started the meeting yet."""
    try:
        daily.require_editor()
        meeting = _one(MEETINGS, id=meeting_id)
        if not meeting:
            raise Invalid("Meeting not found.", 404)
        change = _fields(request.get_json(silent=True) or {}, False)
        if not change:
            raise Invalid("Nothing to change.")
        saved = table(MEETINGS).update({**change, "updated_at": _now().isoformat()}).eq("id", meeting_id).execute().data[0]
        today = _one(DAYS, meeting_id=meeting_id, meeting_date=daily.now_ist().date().isoformat())
        copied = {k: change[k] for k in ("name", "start_time", "planned_minutes") if k in change}
        if today and copied and not _sessions([today["id"]]):
            table(DAYS).update(copied).eq("id", today["id"]).execute()
        return jsonify({"success": True, "meeting": saved})
    except Exception as exc:
        return daily.answer(exc)


@bp_meetings.route("/meetings/<day_id>/start", methods=["POST"])
def start_meeting(day_id):
    try:
        me = callers.require_caller()["employee_id"]
        if not callers.is_tracked(me):
            raise callers.NotAllowed("The meeting timer isn't available for a full-access admin.")
        row = _one(DAYS, id=day_id)
        meeting = _one(MEETINGS, id=row["meeting_id"]) if row else None
        if not meeting:
            raise Invalid("Meeting not found.", 404)
        if str(row["meeting_date"])[:10] != daily.now_ist().date().isoformat():
            raise Invalid("Only today's meetings can be started.", 409)
        if not meeting.get("is_active"):
            raise Invalid("This meeting is paused.", 409)
        if not daily.is_for(meeting.get("attendees"), me) or employee_scope.is_inactive(me):
            raise callers.NotAllowed("This meeting isn't set up for you.")
        if me not in daily.checked_in_ids(me):
            raise Invalid("Please check in first.", 409)
        session, paused = _start(me, row)
        return jsonify({"success": True, "running": _shown(session, row, meeting["code"]), "paused_task": paused})
    except Exception as exc:
        return daily.answer(exc)


def _my_session(session_id):
    me = callers.require_caller()["employee_id"]
    session = _one(SESSIONS, id=session_id)
    if not session or callers.emp_id(session["employee_id"]) != me:
        raise Invalid("That meeting timer wasn't found.", 404)
    return session


@bp_meetings.route("/meetings/<session_id>/extend", methods=["POST"])
def extend_meeting(session_id):
    """{minutes: 5 | 10} moves the planned end. {dismiss: true} only closes the question: the timer keeps running."""
    try:
        body = request.get_json(silent=True) or {}
        with _person_locks[callers.require_caller()["employee_id"]]:
            session = _my_session(session_id)
            if session.get("ended_at"):
                raise Invalid("This meeting has already been stopped.", 409)
            end = _dt(session.get("planned_end_at")) or _now()
            if body.get("dismiss") is True:
                change = {"extend_prompted_for": end.isoformat()}
            elif body.get("minutes") in (5, 10):
                # when it already ran over, count from now; otherwise the new end could still be in the past
                change = {"planned_end_at": (max(end, _now()) + timedelta(minutes=body["minutes"])).isoformat(),
                          "extend_prompted_for": None}
            else:
                raise Invalid("minutes must be 5 or 10.")
            table(SESSIONS).update(change).eq("id", session_id).execute()
        row = _one(DAYS, id=session["meeting_day_id"])
        code = (_one(MEETINGS, id=row["meeting_id"]) or {}).get("code")
        return jsonify({"success": True, "running": _shown({**session, **change}, row, code)})
    except Exception as exc:
        return daily.answer(exc)


@bp_meetings.route("/meetings/<session_id>/stop", methods=["POST"])
def stop_meeting(session_id):
    try:
        me = callers.require_caller()["employee_id"]
        with _person_locks[me]:
            session = _my_session(session_id)
            result = None if session.get("ended_at") else _stop(session)
        return jsonify({"success": True, "already_stopped": result is None, **(result or {})})
    except Exception as exc:
        return daily.answer(exc)


# ------------------------------------------------------------------ the timer thread
_thread = None


def setup_meeting_scheduler():
    """Starts meetings on time for people whose browser is closed, and retries time that wasn't saved."""
    global _thread
    if _thread:
        return

    def loop():
        import time
        while True:
            pause = TICK_SECONDS
            try:
                auto_start_due()
                retry_unsaved()
            except Exception as exc:
                if daily.needs_update(exc):
                    pause = 300  # sql/019 has not been run yet
                else:
                    print(f"[MEETINGS] Timer check failed: {type(exc).__name__}")
            time.sleep(pause)

    _thread = threading.Thread(target=loop, daemon=True, name="daily-meetings")
    _thread.start()
