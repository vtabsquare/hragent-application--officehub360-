"""Project and task rules shared by the project, contributor, board and My Tasks routes (18 plan, P3 and P6).

* A task may only be assigned to active contributors of its project.
* A contributor with open tasks can't be removed until the tasks are reassigned.
* Every status change goes through set_task_status(), which also keeps crc6f_completedon in step.
* Projects are 'realtime' (default) or 'internal'; tasks carry a copy of the category.

Everything here works when sql/018 has not been run yet: the new columns are only written when they exist.
"""
import re
from datetime import datetime, timezone, date

import callers

PROJECTS = "crc6f_hr_projectheaders"
CONTRIBUTORS = "crc6f_hr_projectcontributorses"
TASKS = "crc6f_hr_taskdetailses"

CATEGORIES = ("realtime", "internal")
DONE_STATUSES = {"done", "completed", "complete", "closed"}
CLOSED_STATUSES = DONE_STATUSES | {"cancelled", "canceled", "deleted"}
NEW_TASK_COLUMNS = ("crc6f_startdate", "crc6f_completedon", "crc6f_projectcategory", "crc6f_versionid")
_ID_RX = re.compile(r"^(?:EMP)?-?\d+$", re.I)


class RuleError(Exception):
    def __init__(self, message, status=400, **extra):
        super().__init__(message)
        self.message, self.status, self.extra = message, status, extra

    def body(self):
        return {"success": False, "error": self.message, **self.extra}


def _q(entity, **filters):
    from dataverse_helper import query_records
    return query_records(entity, filters=filters or None) or []


def is_done(status) -> bool:
    return str(status or "").strip().lower() in DONE_STATUSES


def is_closed(status) -> bool:
    return str(status or "").strip().lower() in CLOSED_STATUSES


def parse_assignees(value):
    """'EMP001:Asha, EMP002:Ravi' -> ['EMP001', 'EMP002']. Tokens that are only a name are left out."""
    out = []
    for token in str(value or "").split(","):
        token = token.strip()
        if not token:
            continue
        head = token.split(":", 1)[0].strip()
        if _ID_RX.match(head):
            eid = callers.emp_id(head)
            if eid and eid not in out:
                out.append(eid)
    return out


def assigned_to_matches(value, employee_id, aliases=None) -> bool:
    """Exact ID match (EMP001 never matches EMP0012). Plan 20 (3): when aliases (the employee's full name and email,
    lower case) are given, a token that holds no ID at all also matches on an exact, case-insensitive name or email.
    A token like 'EMP002:Asha' is judged on its ID only, so a namesake never matches."""
    if callers.emp_id(employee_id) in parse_assignees(value):
        return True
    if not aliases:
        return False
    wanted = {str(a).strip().lower() for a in aliases if str(a or "").strip()}
    for token in str(value or "").split(","):
        token = token.strip()
        head = token.split(":", 1)[0].strip()
        if token and not _ID_RX.match(head) and token.lower() in wanted:
            return True
    return False


# ------------------------------------------------------------------ projects
def project_row(project_code):
    rows = _q(PROJECTS, crc6f_projectid=project_code)
    return rows[0] if rows else None


def project_category(project_or_code) -> str:
    row = project_or_code if isinstance(project_or_code, dict) else project_row(project_or_code)
    value = str((row or {}).get("crc6f_projectcategory") or "realtime").strip().lower()
    return value if value in CATEGORIES else "realtime"


def normalize_category(value, default="realtime"):
    v = str(value or "").strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if v in ("", "none"):
        return default
    if v in ("realtime", "rt", "project", "client"):
        return "realtime"
    if v in ("internal", "internalworks", "adminworks", "admin", "other", "others"):
        return "internal"
    raise RuleError("category must be 'realtime' or 'internal'.")


def contributor_ids(project_code):
    return {callers.emp_id(r.get("crc6f_employeeid")) for r in _q(CONTRIBUTORS, crc6f_projectid=project_code)} - {""}


def project_tasks(project_code):
    return _q(TASKS, crc6f_projectid=project_code)


def open_tasks_for(project_code, employee_id):
    eid = callers.emp_id(employee_id)
    return [t for t in project_tasks(project_code)
            if not is_closed(t.get("crc6f_taskstatus")) and eid in parse_assignees(t.get("crc6f_assignedto"))]


# ------------------------------------------------------------------ checks
def check_can_add_contributor(employee_id):
    import employee_scope
    if employee_scope.is_inactive(employee_id):
        raise RuleError("Employee is inactive and can't be added to a project.", 400, code="EMPLOYEE_INACTIVE")


def check_can_remove_contributor(project_code, employee_id):
    tasks = open_tasks_for(project_code, employee_id)
    if tasks:
        raise RuleError(
            f"{employee_id} still has {len(tasks)} open task(s) in this project. Reassign them first.", 409,
            code="CONTRIBUTOR_HAS_OPEN_TASKS",
            tasks=[{"task_id": t.get("crc6f_taskid"), "task_name": t.get("crc6f_taskname"),
                    "status": t.get("crc6f_taskstatus")} for t in tasks])


def assignee_problems(project_code, employee_ids):
    """{employee: RuleError} for the people who can't be given tasks here. Everyone must be an active employee. For
    Real-Time projects they must also be a contributor of the project; Internal Works allow any active employee."""
    import employee_scope
    out = {e: RuleError(f"Employee is inactive: {e}.", 400, code="EMPLOYEE_INACTIVE")
           for e in employee_ids if employee_scope.is_inactive(e)}
    rest = [e for e in employee_ids if e not in out]
    if rest and project_category(project_code) != "internal":
        members = contributor_ids(project_code)
        out.update({e: RuleError(f"{e} is not a contributor of this project. Add them to the project first.",
                                 400, code="NOT_A_CONTRIBUTOR") for e in rest if e not in members})
    return out


def check_assignees(project_code, assigned_to, previous=None):
    """Raises when a newly assigned person may not be given this project's tasks. People already on the task (previous)
    are not checked again, so existing tasks keep working."""
    wanted = parse_assignees(assigned_to)
    before = set(parse_assignees(previous))
    problems = assignee_problems(project_code, [e for e in wanted if e not in before])
    if problems:
        raise next(iter(problems.values()))
    return wanted


# ------------------------------------------------------------------ task status
def task_status_payload(status, current=None):
    """Columns to write for a status change: completedon is set when a task is done and cleared when reopened.
    (The 018 trigger does the same in the database; this keeps it right when the trigger isn't there.)"""
    payload = {"crc6f_taskstatus": status}
    if is_done(status):
        if not (current or {}).get("crc6f_completedon"):
            payload["crc6f_completedon"] = datetime.now(timezone.utc).isoformat()
    elif (current or {}).get("crc6f_completedon"):
        payload["crc6f_completedon"] = None
    return payload


def save_task(task_guid, payload):
    """update_record, dropping the 018 task columns when the database doesn't have them yet."""
    from dataverse_helper import update_record
    try:
        return update_record(TASKS, task_guid, payload)
    except Exception as err:
        text = str(err).lower()
        missing = [c for c in NEW_TASK_COLUMNS if c in payload and c in text]
        if not missing:
            raise
        return update_record(TASKS, task_guid, {k: v for k, v in payload.items() if k not in NEW_TASK_COLUMNS})


def set_task_status(task_guid, status, actor=None):
    """The one way to change a task's status, from the board, My Tasks or a timer. Returns the saved row."""
    from dataverse_helper import get_record
    current = get_record(TASKS, task_guid) or {}
    payload = task_status_payload(status, current)
    save_task(task_guid, payload)
    current.update(payload)
    try:
        from attendance_service_v2 import emit_attendance_changed  # reuses the socket bridge
        for emp in parse_assignees(current.get("crc6f_assignedto")):
            emit_attendance_changed(emp, "task_status")
    except Exception:
        pass
    return current


def is_overdue(task, today=None) -> bool:
    """Overdue only when the due date is before today and the task is not done."""
    today = today or datetime.now().date()
    due = str(task.get("crc6f_duedate") or task.get("due_date") or "")[:10]
    status = task.get("crc6f_taskstatus") or task.get("task_status")
    if not due or is_closed(status):
        return False
    try:
        return date.fromisoformat(due) < today
    except ValueError:
        return False
