"""Tasks vs. Meetings time (22 plan, step 5). Reads the same rows as My Timesheet, so the totals always agree.
Meetings are only the daily recurring meetings (crc6f_entrykind = 'meeting'); everything else counts as Tasks."""
from collections import defaultdict
from datetime import timedelta

from flask import Blueprint, jsonify, request

import callers
import daily
import time_tracking as tt
from daily import Invalid

bp_time_summary = Blueprint("time_summary", __name__, url_prefix="/api")


def span(name, day):
    """First and last date of the range that holds this day. Weeks run Monday to Sunday."""
    if name == "today":
        return day, day
    if name == "week":
        monday = day - timedelta(days=day.weekday())
        return monday, monday + timedelta(days=6)
    if name == "month":
        first = day.replace(day=1)
        return first, (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    raise Invalid("range must be today, week or month.")


def _rejected_keys():
    """Timesheet lines that were rejected and not sent again: (employee, date, project, task)."""
    latest = {}
    for r in tt._read_ts_entries():
        for key in tt._log_keys({**r, "work_date": r.get("date")}):
            latest.setdefault(key, set()).add(str(r.get("status") or "").strip().lower())
    return {k for k, states in latest.items() if states == {"rejected"}}


def _split(logs):
    meetings = sum(int(r.get("seconds") or 0) for r in logs if r.get("entry_kind") == "meeting")
    return sum(int(r.get("seconds") or 0) for r in logs) - meetings, meetings


def _hours(seconds):
    return round(seconds / 3600, 4)


def summarise(logs, first, last, names, slots):
    """The figures for a list of logs. names: {employee: name}; slots: meeting set-ups for the averages."""
    tasks, meetings = _split(logs)
    total = tasks + meetings
    task_pct = round(tasks / total * 100) if total else 0
    by_day, by_person, by_slot = defaultdict(list), defaultdict(list), defaultdict(lambda: defaultdict(int))
    for r in logs:
        person = callers.emp_id(r.get("employee_id"))
        by_day[tt._safe_date_part(r.get("work_date"))].append(r)
        by_person[person].append(r)
        if r.get("entry_kind") == "meeting" and int(r.get("seconds") or 0) > 0:
            by_slot[str(r.get("task_id") or "")][(person, tt._safe_date_part(r.get("work_date")))] += int(r["seconds"])

    def line(rows):
        t, m = _split(rows)
        return {"task_seconds": t, "meeting_seconds": m, "task_hours": _hours(t), "meeting_hours": _hours(m)}

    days = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]
    out_slots = []
    for code in sorted(set(by_slot) | set(slots), key=lambda c: (daily.hhmm(slots.get(c, {}).get("start_time")) or "99", c)):
        times, slot = by_slot.get(code, {}), slots.get(code) or {}
        if not times and not slot.get("is_active"):
            continue
        out_slots.append({"code": code, "name": slot.get("name") or code, "start_time": daily.hhmm(slot.get("start_time")),
                          "entries_count": len(times),
                          "avg_minutes": round(sum(times.values()) / len(times) / 60, 1) if times else None})
    return {
        "totals": {"total_seconds": total, "task_seconds": tasks, "meeting_seconds": meetings,
                   "total_hours": _hours(total), "task_hours": _hours(tasks), "meeting_hours": _hours(meetings),
                   "task_pct": task_pct, "meeting_pct": 100 - task_pct if total else 0},
        "by_day": [{"date": d, **line(by_day.get(d, []))} for d in days],
        "by_person": sorted(({"employee_id": e, "name": names.get(e) or e, **line(rows)} for e, rows in by_person.items()),
                            key=lambda p: -(p["task_seconds"] + p["meeting_seconds"])),
        "meeting_slots": out_slots,
    }


@bp_time_summary.route("/time-summary", methods=["GET"])
def time_summary():
    """?range=today|week|month&date=YYYY-MM-DD&employee_id=ID or ALL. Employees and team leads see themselves, a manager
    their own team, an admin everyone. Rejected time and timers that are still running are left out."""
    try:
        who = callers.require_caller()
        me = who["employee_id"]
        first, last = span((request.args.get("range") or "week").lower(),
                           daily.read_date(request.args.get("date"), daily.now_ist().date()))
        asked = (request.args.get("employee_id") or me).strip()
        everyone = asked.upper() == "ALL"
        sees_others = who["is_admin"] or who["is_manager"]
        if everyone and not sees_others:
            raise callers.NotAllowed("You can only see your own time.")
        people = {me: who["name"]}
        if sees_others:
            people = daily.active_people()
            if not who["is_admin"]:
                team = {me, *tt.team_of(me)}
                people = {e: n for e, n in people.items() if e in team}
        wanted = sorted(people) if everyone else [callers.act_for(asked)]

        logs, _, _ = tt.read_logs(wanted, first.isoformat(), last.isoformat())
        refused = _rejected_keys()
        rejected = [r for r in logs if str(r.get("approval_status") or "").lower() == "rejected"
                    or any(k in refused for k in tt._log_keys(r))]
        gone = {id(r) for r in rejected}
        kept = [r for r in logs if id(r) not in gone]
        try:
            slots = {m["code"]: m for m in daily.table("crc6f_meetings").select("*").execute().data or []}
        except Exception as exc:  # sql/019 not run yet: everything is task time
            if not daily.needs_update(exc):
                raise
            slots = {}
        return jsonify({
            "success": True, "range": {"from": first.isoformat(), "to": last.isoformat()},
            "employee_id": "ALL" if everyone else wanted[0], "can_see_others": sees_others,
            "people": [{"employee_id": e, "name": n} for e, n in sorted(people.items(), key=lambda p: p[1].lower())],
            "rejected_seconds": sum(int(r.get("seconds") or 0) for r in rejected),
            **summarise(kept, first, last, people, slots)})
    except Exception as exc:
        return daily.answer(exc)
