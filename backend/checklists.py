"""Day-to-day checklists in Internal Works (22 plan, step 4 B2).

A checklist item has no due date and no timer and never appears in My Tasks. Ticks are stored per person and per India
date, so every new day starts unticked and earlier days stay as they were. The Time Tracker Agent asks /pending once
the reminder time has passed.
"""
from collections import defaultdict
from datetime import datetime

from flask import Blueprint, jsonify, request

import callers
import daily
import employee_scope
import time_tracking
from daily import Invalid, table

bp_checklists = Blueprint("checklists", __name__, url_prefix="/api")

ITEMS, DONE = "crc6f_checklist_items", "crc6f_checklist_completions"


def _now_iso():
    return daily.now_ist().isoformat()


def _completions(item_ids, day, employee=None):
    if not item_ids:
        return []
    out, offset = [], 0
    while True:
        q = table(DONE).select("*").eq("check_date", day.isoformat()).in_("item_id", list(item_ids))
        if employee:
            q = q.eq("employee_id", employee)
        rows = q.order("id").range(offset, offset + 999).execute().data or []
        out += rows
        if len(rows) < 1000:
            return out
        offset += 1000


def _existed(item, day):
    """An item isn't listed on days before it was added."""
    made = item.get("created_at")
    return not made or datetime.fromisoformat(str(made).replace("Z", "+00:00")) \
        .astimezone(daily.IST).date() <= day


def _shown(item, done):
    return {"id": item["id"], "project_id": item["project_id"], "title": item["title"],
            "reminder_time": daily.hhmm(item.get("reminder_time")), "weekdays": item.get("weekdays"),
            "skip_holidays": item.get("skip_holidays", True), "assignees": item.get("assignees") or [],
            "is_active": bool(item.get("is_active")), "sort_order": item.get("sort_order") or 0,
            "done": bool(done), "completed_at": done.get("completed_at") if done else None}


@bp_checklists.route("/checklists", methods=["GET"])
def list_checklists():
    """?project_id=&date=YYYY-MM-DD: the signed-in person's items for that day.
    ?manage=1: every item, paused ones too. ?team=1: who has ticked what (own team, or everyone for an admin)."""
    try:
        who = callers.require_caller()
        me = who["employee_id"]
        today = daily.now_ist().date()
        day = daily.read_date(request.args.get("date"), today)
        q = table(ITEMS).select("*")
        if request.args.get("project_id"):
            q = q.eq("project_id", request.args["project_id"])
        items = sorted(q.execute().data or [], key=lambda i: (i.get("sort_order") or 0, str(i.get("created_at") or "")))
        reply = {"success": True, "date": day.isoformat(), "today": today.isoformat(), "can_manage": daily.is_editor(who),
                 "tracked": callers.is_tracked(me)}

        if request.args.get("manage"):
            daily.require_editor()
            return jsonify({**reply, "items": [_shown(i, None) for i in items]})

        listed = [i for i in items if i.get("is_active") and day <= today and _existed(i, day) and daily.runs_on(i, day)]
        if request.args.get("team"):
            daily.require_editor()
            people = daily.active_people()
            if not who["is_admin"]:
                mine = {me, *time_tracking.team_of(me)}
                people = {e: n for e, n in people.items() if e in mine}
            ticked = defaultdict(set)
            for c in _completions([i["id"] for i in listed], day):
                ticked[c["item_id"]].add(callers.emp_id(c["employee_id"]))
            team = []
            for i in listed:
                asked = {e: n for e, n in people.items() if daily.is_for(i.get("assignees"), e)}
                team.append({"id": i["id"], "title": i["title"], "total": len(asked),
                             "done": sorted(n for e, n in asked.items() if e in ticked[i["id"]]),
                             "open": sorted(n for e, n in asked.items() if e not in ticked[i["id"]])})
            return jsonify({**reply, "items": team})

        done = {c["item_id"]: c for c in _completions([i["id"] for i in items], day, me)}
        # something ticked that day stays in its history, even when the item was paused or given to others later
        out = [_shown(i, done.get(i["id"])) for i in items
               if i["id"] in done or (i in listed and daily.is_for(i.get("assignees"), me))]
        return jsonify({**reply, "items": out})
    except Exception as exc:
        return daily.answer(exc)


@bp_checklists.route("/checklists/pending", methods=["GET"])
def pending_checklists():
    """What the Time Tracker Agent should remind the signed-in person about now: items still unticked after their
    reminder time. Empty for people who aren't checked in, are on full-day leave, or aren't tracked."""
    try:
        me = callers.require_caller()["employee_id"]
        now = daily.now_ist()
        today = now.date()
        items = []
        if callers.is_counted(me):
            due = [i for i in table(ITEMS).select("*").eq("is_active", True).execute().data or []
                   if daily.is_for(i.get("assignees"), me) and daily.runs_on(i, today)
                   and daily.hhmm(i.get("reminder_time") or "17:30") <= now.strftime("%H:%M")]
            if due and me in daily.checked_in_ids(me) and not daily.on_full_day_leave(me, today):
                done = {c["item_id"] for c in _completions([i["id"] for i in due], today, me)}
                items = [{"id": i["id"], "title": i["title"], "project_id": i["project_id"]} for i in due
                         if i["id"] not in done]
        return jsonify({"success": True, "date": today.isoformat(), "items": items})
    except Exception as exc:
        return daily.answer(exc)


def _fields(body, creating):
    out = {}
    if creating or "title" in body:
        out["title"] = daily.read_name(body.get("title"), "title", 250)
    if creating or "weekdays" in body:
        out["weekdays"] = daily.read_weekdays(body.get("weekdays") or (daily.ALL_DAYS if creating else None))
    if creating or "reminder_time" in body:
        out["reminder_time"] = daily.read_time(body.get("reminder_time") or "17:30")
    if "assignees" in body:
        out["assignees"] = daily.read_people(body["assignees"])
    for key in ("skip_holidays", "is_active"):
        if key in body:
            if not isinstance(body[key], bool):
                raise Invalid(f"{key} must be true or false.")
            out[key] = body[key]
    if "sort_order" in body:
        try:
            out["sort_order"] = int(body["sort_order"])
        except (TypeError, ValueError):
            raise Invalid("sort_order must be a number.")
    return out


@bp_checklists.route("/checklists", methods=["POST"])
def create_item():
    try:
        who = daily.require_editor()
        body = request.get_json(silent=True) or {}
        row = {"is_active": True, "skip_holidays": True, **_fields(body, True), "created_by": who["employee_id"],
               "project_id": daily.internal_project(body.get("project_id"), "checklist"), "created_at": _now_iso()}
        return jsonify({"success": True, "item": table(ITEMS).insert(row).execute().data[0]}), 201
    except Exception as exc:
        return daily.answer(exc)


@bp_checklists.route("/checklists/<item_id>", methods=["PATCH"])
def update_item(item_id):
    """Edit, pause (is_active false) or resume. There is no delete, so the history stays."""
    try:
        daily.require_editor()
        change = _fields(request.get_json(silent=True) or {}, False)
        if not change:
            raise Invalid("Nothing to change.")
        rows = table(ITEMS).update({**change, "updated_at": _now_iso()}).eq("id", item_id).execute().data
        if not rows:
            raise Invalid("Checklist item not found.", 404)
        return jsonify({"success": True, "item": rows[0]})
    except Exception as exc:
        return daily.answer(exc)


@bp_checklists.route("/checklists/<item_id>/toggle", methods=["POST"])
def toggle_item(item_id):
    """{done: true | false} for the signed-in person, always for today (India date)."""
    try:
        me = callers.require_caller()["employee_id"]
        done = (request.get_json(silent=True) or {}).get("done")
        if not isinstance(done, bool):
            raise Invalid("done must be true or false.")
        if not callers.is_tracked(me):
            raise callers.NotAllowed("The daily checklist isn't available for a full-access admin.")
        today = daily.now_ist().date()
        found = table(ITEMS).select("*").eq("id", item_id).limit(1).execute().data
        if not found:
            raise Invalid("Checklist item not found.", 404)
        item = found[0]
        if not item.get("is_active") or not daily.runs_on(item, today):
            raise Invalid("This item isn't on today's list.", 409)
        if not daily.is_for(item.get("assignees"), me) or employee_scope.is_inactive(me):
            raise callers.NotAllowed("This item isn't on your list.")
        old = _completions([item_id], today, me)
        if done and not old:
            try:
                old = table(DONE).insert({"item_id": item_id, "employee_id": me, "check_date": today.isoformat(),
                                          "completed_at": _now_iso()}).execute().data
            except Exception as exc:  # ticked twice at the same moment
                if "23505" not in str(exc):
                    raise
                old = _completions([item_id], today, me)
        elif not done and old:
            table(DONE).delete().eq("item_id", item_id).eq("employee_id", me).eq("check_date", today.isoformat()).execute()
            old = []
        return jsonify({"success": True, "item": _shown(item, old[0] if old else None)})
    except Exception as exc:
        return daily.answer(exc)
