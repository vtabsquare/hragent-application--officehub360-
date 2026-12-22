"""18 plan P6, P7 and P9: version sections for the VTAB tracker, starter Internal categories, and task marks for the
My Attendance calendar.

Versions: the app already keeps a project's versions as boards (crc6f_hr_projectdetailses), and tasks belong to a
board. crc6f_hr_projectversions stores, per board, which section it is in (current / next / closed) and its order,
so every existing version and task appears in the tracker without moving any data.
"""
import uuid
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request

import callers
import project_rules

bp_projects_extra = Blueprint("projects_extra", __name__, url_prefix="/api")

VERSIONS = "crc6f_hr_projectversions"
BOARDS = "crc6f_hr_projectdetailses"
SECTIONS = ("current", "next", "closed")
DEFAULT_INTERNAL_CATEGORIES = ["Python Meetings", "Client Meetings", "Internal Team Meetings", "Administrative",
                               "Documentation", "Follow-ups", "Ad-hoc"]


def _q(entity, **filters):
    from dataverse_helper import query_records
    return query_records(entity, filters=filters or None) or []


def _error(message, status):
    return jsonify({"success": False, "error": message}), status


def _require_manager():
    who = callers.require_caller()
    if not (who["is_admin"] or who["is_manager"]):
        raise callers.NotAllowed("Only a manager or admin can do this.")
    return who


def _require_version_editor():
    """Plan 20 (4.2): the same people who see the Version button (canCreateBoards in pages/projects.js) may also
    choose its section: admins, managers and team leads (L4)."""
    import roles
    who = callers.require_caller()
    if not (who["is_admin"] or who["is_manager"] or who.get("level") == roles.TEAM_LEAD):
        raise callers.NotAllowed("Only a team lead, manager or admin can change version sections.")
    return who


# ------------------------------------------------------------------ versions
def _sections(project_code):
    try:
        return {r.get("crc6f_versionid"): r for r in _q(VERSIONS, crc6f_projectid=project_code)}
    except Exception:
        return None  # table not created yet (sql/018)


@bp_projects_extra.route("/projects/<project_code>/versions", methods=["GET"])
def list_versions(project_code):
    """Boards of the project with their section. A board with no section yet is 'next', except that when the project
    has no current version the most recently created open board is shown as current."""
    try:
        boards = _q(BOARDS, crc6f_projectid=project_code)
        stored = _sections(project_code)
        by_board = {}  # plan 20 (1): one pass over the project's tasks instead of one pass per board
        for t in project_rules.project_tasks(project_code):
            by_board.setdefault(t.get("crc6f_boardid"), []).append(t)
        out = []
        for b in boards:
            bid = b.get("crc6f_boardid")
            meta = (stored or {}).get(bid) or {}
            board_tasks = by_board.get(bid, [])
            vmeta = meta.get("metadata") or {}
            start_date = (str(vmeta.get("start_date") or "").strip()[:10]) or (str(b.get("crc6f_updatedate") or "").strip()[:10]) or None
            end_date = (str(vmeta.get("end_date") or "").strip()[:10]) or None
            out.append({
                "version_id": bid, "guid": b.get("crc6f_hr_projectdetailsid"), "name": b.get("crc6f_boardname") or bid,
                "description": b.get("crc6f_description") or b.get("crc6f_boarddescription") or "",
                "section_type": meta.get("crc6f_sectiontype") or None, "sort_order": meta.get("crc6f_sortorder") or 0,
                "start_date": start_date, "end_date": end_date,
                "created_at": b.get("created_at"), "task_count": len(board_tasks),
                "done_count": sum(1 for t in board_tasks if project_rules.is_done(t.get("crc6f_taskstatus"))),
            })
        if out and not any(v["section_type"] == "current" for v in out):
            unset = [v for v in out if not v["section_type"]]
            if unset:
                max(unset, key=lambda v: str(v.get("created_at") or ""))["section_type"] = "current"
        for v in out:
            v["section_type"] = v["section_type"] or "next"
        order = {s: i for i, s in enumerate(SECTIONS)}
        out.sort(key=lambda v: (order[v["section_type"]], v["sort_order"], str(v.get("created_at") or "")))
        return jsonify({"success": True, "versions": out, "sections_saved": stored is not None}), 200
    except Exception as e:
        return _error(str(e), 500)


@bp_projects_extra.route("/projects/<project_code>/versions/<version_id>/section", methods=["PUT"])
def set_version_section(project_code, version_id):
    """{section_type, sort_order?}. Making one 'current' moves the previous current version to 'closed'."""
    try:
        _require_version_editor()
        if project_rules.project_category(project_code) == "internal":
            return _error("Internal projects have no versions.", 409)
        body = request.get_json(silent=True) or {}
        section = str(body.get("section_type") or "").lower()
        if section not in SECTIONS:
            return _error("section_type must be current, next or closed.", 400)
        stored = _sections(project_code)
        if stored is None:
            return _error("Version sections need the 018 database update first (sql/018_officehub360_enhancements.sql).", 409)
        from dataverse_helper import create_record, update_record
        who = callers.current() or {}

        def save(vid, sec, sort=None):
            row = stored.get(vid)
            data = {"crc6f_sectiontype": sec}
            if sort is not None:
                data["crc6f_sortorder"] = int(sort)
            if row:
                update_record(VERSIONS, row.get("crc6f_hr_projectversionid"), data)
            else:
                board = next((b for b in _q(BOARDS, crc6f_projectid=project_code) if b.get("crc6f_boardid") == vid), {})
                create_record(VERSIONS, {"crc6f_versionid": vid, "crc6f_projectid": project_code,
                                         "crc6f_versionname": board.get("crc6f_boardname") or vid,
                                         "created_by": who.get("employee_id"), "crc6f_sortorder": int(sort or 0), **data})

        if section == "current":
            for vid, row in stored.items():
                if vid != version_id and row.get("crc6f_sectiontype") == "current":
                    save(vid, "closed")
        save(version_id, section, body.get("sort_order"))
        return jsonify({"success": True}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        return _error(str(e), 500)


# ------------------------------------------------------------------ internal categories
@bp_projects_extra.route("/projects/internal/default-categories", methods=["POST"])
def create_default_internal_categories():
    """Creates the starter Internal work categories. Safe to run again: names that exist are skipped."""
    try:
        _require_manager()
        from dataverse_helper import create_record
        existing = {str(p.get("crc6f_projectname") or "").strip().lower() for p in _q(project_rules.PROJECTS)}
        ids = {str(p.get("crc6f_projectid") or "") for p in _q(project_rules.PROJECTS)}
        created, skipped = [], []
        n = 1
        for name in DEFAULT_INTERNAL_CATEGORIES:
            if name.lower() in existing:
                skipped.append(name)
                continue
            while f"INT{n:03d}" in ids:
                n += 1
            pid = f"INT{n:03d}"
            ids.add(pid)
            create_record(project_rules.PROJECTS, {"crc6f_projectid": pid, "crc6f_projectname": name,
                                                   "crc6f_projectstatus": "Active", "crc6f_projectcategory": "internal"})
            created.append({"project_id": pid, "name": name})
        return jsonify({"success": True, "created": created, "skipped": skipped}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        if "crc6f_projectcategory" in str(e):
            return _error("Internal categories need the 018 database update first (sql/018_officehub360_enhancements.sql).", 409)
        return _error(str(e), 500)


# ------------------------------------------------------------------ calendar task marks (P9)
def _d(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def build_task_calendar(tasks, start, end, today=None):
    """Per date: {completed, overdue, due, active} task ids, plus the task list. Rules:
    completed -> its completedon date; due -> its due date while open and not overdue; overdue -> only on its due date
    when the due date is before today and the task isn't done; active -> each day from start to due for open tasks
    whose due date is in/after the visible range."""
    today = today or datetime.now().date()
    days = {}

    def mark(d, kind, tid):
        if d and start <= d <= end:
            bucket = days.setdefault(d.isoformat(), {"completed": [], "overdue": [], "due": [], "active": []})
            if tid not in bucket[kind]:
                bucket[kind].append(tid)

    items = []
    for t in tasks:
        tid = t.get("crc6f_taskid") or t.get("crc6f_hr_taskdetailsid")
        status = t.get("crc6f_taskstatus")
        done = project_rules.is_done(status)
        if project_rules.is_closed(status) and not done:
            continue  # cancelled / deleted
        completed = _d(t.get("crc6f_completedon")) or (_d(t.get("updated_at")) if done else None)
        due = _d(t.get("crc6f_duedate"))
        begin = _d(t.get("crc6f_startdate")) or _d(t.get("crc6f_assigneddate")) or _d(t.get("created_at"))
        overdue = project_rules.is_overdue(t, today)
        if done:
            mark(completed, "completed", tid)
        elif overdue:
            mark(due, "overdue", tid)
        elif due:
            mark(due, "due", tid)
        if not done and begin and due and due > begin and due >= start:
            d = max(begin, start)
            while d <= min(due, end):
                mark(d, "active", tid)
                d += timedelta(days=1)
        items.append({"task_id": tid, "guid": t.get("crc6f_hr_taskdetailsid"), "name": t.get("crc6f_taskname"),
                      "status": status, "project_id": t.get("crc6f_projectid"),
                      "category": t.get("crc6f_projectcategory"), "start_date": begin.isoformat() if begin else None,
                      "due_date": due.isoformat() if due else None,
                      "completed_on": completed.isoformat() if completed else None, "is_overdue": overdue})
    return days, items


def _employee_aliases(employee):
    """Full name and email of the employee, lower case, for tasks that were assigned by name or email."""
    try:
        from supabase_helper import EMPLOYEE_ENTITY
        rows = _q(EMPLOYEE_ENTITY, crc6f_employeeid=employee)
    except Exception:
        rows = []
    out = set()
    for r in rows[:1]:
        first, last = str(r.get("crc6f_firstname") or "").strip(), str(r.get("crc6f_lastname") or "").strip()
        for value in (f"{first} {last}".strip(), r.get("crc6f_email"), r.get("crc6f_officialemail")):
            if value and str(value).strip():
                out.add(str(value).strip().lower())
    return out


def _tasks_for_employee(employee, aliases):
    """Plan 20 (1): ask the database only for tasks whose assignee text mentions this person, instead of reading
    the whole task table on every month. The exact check is still done in Python afterwards."""
    from dataverse_helper import query_records_filtered
    digits = employee[3:] if employee.upper().startswith("EMP") else employee
    terms = {employee, f"EMP-{digits}"} | {a for a in aliases if len(a) >= 3}
    seen, out = set(), []
    for term in terms:
        safe = term.replace("%", "")  # "_" is a one-letter wildcard here; the exact check below still applies
        for t in query_records_filtered(project_rules.TASKS, "crc6f_assignedto", "ilike", f"%{safe}%") or []:
            key = t.get("crc6f_hr_taskdetailsid") or t.get("crc6f_taskid") or id(t)
            if key not in seen:
                seen.add(key)
                out.append(t)
    return out


def _hidden_project_ids():
    """IDs of deleted or inactive projects only (statecode != 0), not every project column."""
    from dataverse_helper import query_records_filtered
    rows = query_records_filtered(project_rules.PROJECTS, "statecode", "neq", 0, select="crc6f_projectid,statecode")
    return {str(p.get("crc6f_projectid")) for p in rows or [] if int(p.get("statecode") or 0) != 0}


@bp_projects_extra.route("/my-tasks/calendar", methods=["GET"])
def my_tasks_calendar():
    """?from=YYYY-MM-DD&to=YYYY-MM-DD[&employee_id=] - a manager may ask for their own team."""
    try:
        who = callers.require_caller()
        employee = callers.act_for(request.args.get("employee_id") or who["employee_id"])
        start, end = _d(request.args.get("from")), _d(request.args.get("to"))
        if not start or not end or end < start or (end - start).days > 62:
            return _error("from and to are required (YYYY-MM-DD, at most 62 days apart).", 400)
        hidden = _hidden_project_ids()
        aliases = _employee_aliases(employee)
        tasks = [t for t in _tasks_for_employee(employee, aliases)
                 if project_rules.assigned_to_matches(t.get("crc6f_assignedto"), employee, aliases)
                 and str(t.get("crc6f_projectid")) not in hidden]
        days, items = build_task_calendar(tasks, start, end)
        return jsonify({"success": True, "employee_id": employee, "from": start.isoformat(), "to": end.isoformat(),
                        "days": days, "tasks": items}), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        return _error(str(e), 500)


@bp_projects_extra.route("/my-projects/calendar", methods=["GET"])
def my_projects_calendar():
    """?from=YYYY-MM-DD&to=YYYY-MM-DD[&employee_id=] - projects the employee contributes to or manages,
    whose start/end range overlaps the requested span."""
    try:
        who = callers.require_caller()
        employee = callers.act_for(request.args.get("employee_id") or who["employee_id"])
        start, end = _d(request.args.get("from")), _d(request.args.get("to"))
        if not start or not end or end < start or (end - start).days > 62:
            return _error("from and to are required (YYYY-MM-DD, at most 62 days apart).", 400)

        aliases = _employee_aliases(employee)
        contrib_rows = _q(project_rules.CONTRIBUTORS, crc6f_employeeid=employee)
        member_pids = {str(r.get("crc6f_projectid") or "") for r in contrib_rows if r.get("crc6f_projectid")}

        all_projects = _q(project_rules.PROJECTS)
        try:
            all_boards = _q(BOARDS)
        except Exception:
            all_boards = []
        try:
            all_vmeta = _q(VERSIONS)
        except Exception:
            all_vmeta = []
        boards_by_pid = {}
        for b in all_boards:
            bpid = str(b.get("crc6f_projectid") or "")
            if bpid:
                boards_by_pid.setdefault(bpid, []).append(b)
        vmeta_by_vid = {str(r.get("crc6f_versionid") or ""): r for r in all_vmeta if r.get("crc6f_versionid")}

        items = []
        for p in all_projects:
            if int(p.get("statecode") or 0) != 0:
                continue
            status = str(p.get("crc6f_projectstatus") or "Active").strip()
            if status.lower() in ("cancelled", "canceled", "deleted"):
                continue
            pid = str(p.get("crc6f_projectid") or "")
            if not pid or pid == "INT-MEETINGS":  # 22 plan: only holds meeting time, never shown as a project
                continue
            mgr = str(p.get("crc6f_manager") or "").strip()
            is_member = pid in member_pids or project_rules.assigned_to_matches(mgr, employee, aliases)
            if not is_member:
                continue

            pname = p.get("crc6f_projectname") or pid
            category = project_rules.project_category(p)
            client = p.get("crc6f_client") or ""
            version_items_added = False

            for b in boards_by_pid.get(pid, []):
                bid = str(b.get("crc6f_boardid") or "")
                if not bid:
                    continue
                vrow = vmeta_by_vid.get(bid) or {}
                vmeta = vrow.get("metadata") or {}
                v_start = _d(vmeta.get("start_date"))
                v_end = _d(vmeta.get("end_date"))
                if not v_start:
                    continue
                v_status = str(b.get("crc6f_boardstatus") or status or "Active").strip()
                if v_status.lower() in ("cancelled", "canceled", "deleted"):
                    continue
                v_active = v_status.lower() == "active"
                v_ongoing = v_active and v_end is None
                v_eff_end = v_end or (end if v_active else v_start)
                if v_eff_end < start or v_start > end:
                    continue
                v_name = str(b.get("crc6f_boardname") or bid).strip()
                version_items_added = True
                items.append({
                    "item_key": f"{pid}:{bid}",
                    "project_id": pid,
                    "version_id": bid,
                    "version_name": v_name,
                    "name": f"{pname} · {v_name}",
                    "project_name": pname,
                    "category": category,
                    "status": v_status,
                    "client": client,
                    "manager": mgr,
                    "start_date": v_start.isoformat(),
                    "end_date": v_end.isoformat() if v_end else None,
                    "is_ongoing": v_ongoing,
                })

            if version_items_added:
                continue

            p_start = _d(p.get("crc6f_startdate"))
            p_end = _d(p.get("crc6f_enddate"))
            if not p_start:
                continue
            is_active = status.lower() == "active"
            is_ongoing = is_active and p_end is None
            effective_end = p_end or (end if is_active else p_start)
            if effective_end < start or p_start > end:
                continue

            items.append({
                "item_key": pid,
                "project_id": pid,
                "name": pname,
                "project_name": pname,
                "category": category,
                "status": status,
                "client": client,
                "manager": mgr,
                "start_date": p_start.isoformat(),
                "end_date": p_end.isoformat() if p_end else None,
                "is_ongoing": is_ongoing,
            })

        items.sort(key=lambda x: (x["start_date"], x["project_id"], x.get("version_id") or ""))
        return jsonify({
            "success": True,
            "employee_id": employee,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "projects": items,
        }), 200
    except callers.NotAllowed as no:
        return no.response()
    except Exception as e:
        return _error(str(e), 500)
