"""Which employees are active (18 plan, P0 and P3).

Inactive employees (crc6f_activeflag = false) are left out of every list, picker, dashboard, chat and scheduler,
except the Login Activity monitor and the Employees page when it asks for them. The set is kept for 60 seconds.
"""
import time

import callers

EMPLOYEE_ENTITY = "crc6f_table12s"
_CACHE = {"at": 0.0, "active": frozenset(), "known": frozenset()}
_TTL = 60.0


def _truthy(value) -> bool:
    if value is None or value == "":
        return True  # the column default is TRUE; an empty value is not "inactive"
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "1", "yes", "active", "t")


def normalize(emp_id) -> str:
    return callers.emp_id(emp_id)


def _load(fresh: bool = False):
    if not fresh and _CACHE["at"] and time.monotonic() - _CACHE["at"] < _TTL:
        return _CACHE
    from dataverse_helper import query_records

    rows = query_records(EMPLOYEE_ENTITY, select="crc6f_employeeid,crc6f_activeflag") or []
    active, known = set(), set()
    for r in rows:
        eid = normalize(r.get("crc6f_employeeid"))
        if not eid:
            continue
        known.add(eid)
        if _truthy(r.get("crc6f_activeflag")):
            active.add(eid)
    _CACHE.update(at=time.monotonic(), active=frozenset(active), known=frozenset(known))
    return _CACHE


def clear_cache():
    _CACHE.update(at=0.0, active=frozenset(), known=frozenset())


def active_employee_ids(fresh: bool = False) -> frozenset:
    try:
        return _load(fresh)["active"]
    except Exception as exc:  # a failed read must never hide everyone
        print(f"[EMPLOYEE-SCOPE] Could not read active employees: {type(exc).__name__}")
        return frozenset()


def is_active(emp_id, fresh: bool = False) -> bool:
    """True for an active employee. An ID we can't find, or a failed read, counts as active (fail open)."""
    eid = normalize(emp_id)
    if not eid:
        return False
    try:
        data = _load(fresh)
    except Exception:
        return True
    if eid not in data["known"]:
        return True
    return eid in data["active"]


def is_inactive(emp_id, fresh: bool = False) -> bool:
    eid = normalize(emp_id)
    if not eid:
        return False
    try:
        data = _load(fresh)
    except Exception:
        return False
    return eid in data["known"] and eid not in data["active"]


def filter_active(rows, key="crc6f_employeeid"):
    """Rows whose employee is not inactive. `key` is a field name or a function that returns the ID."""
    out = []
    for r in rows or []:
        value = key(r) if callable(key) else (r.get(key) if isinstance(r, dict) else r)
        if not is_inactive(value):
            out.append(r)
    return out


def include_inactive_requested(req) -> bool:
    try:
        return str(req.args.get("include_inactive", "")).strip().lower() in ("1", "true", "yes")
    except Exception:
        return False


# ------------------------------------------------------------------ org-wide lists (18 plan, D5)
# GET routes whose top-level lists name employees. Rows of inactive employees are taken out unless the request asks
# for one employee (?employee_id=...) or for everyone (?include_inactive=true). The Login Activity monitor is not
# listed here, so it keeps showing everyone.
FILTERED_LIST_ROUTES = {
    "/api/leaves/pending",
    "/api/comp-off/requests",
    "/api/comp-off",
    "/api/permissions",
    "/api/permissions/compensation-due",
    "/api/admin/active-tasks",
}
_EMP_KEYS = ("employee_id", "employeeId", "crc6f_employeeid", "emp_id", "empId", "user_id")


def _row_employee(row):
    if not isinstance(row, dict):
        return None
    for k in _EMP_KEYS:
        if row.get(k):
            return row.get(k)
    return None


def filter_payload(payload):
    """Remove inactive employees' rows from every top-level list of dicts; fix a matching 'count'."""
    if not isinstance(payload, dict):
        return payload, 0
    removed = 0
    for key, value in list(payload.items()):
        if isinstance(value, list) and value and all(isinstance(r, dict) for r in value):
            kept = [r for r in value if not is_inactive(_row_employee(r))]
            if len(kept) != len(value):
                removed += len(value) - len(kept)
                payload[key] = kept
                if isinstance(payload.get("count"), int):
                    payload["count"] = len(kept)
    return payload, removed


def install_inactive_filter(app):
    import json
    from flask import request

    @app.after_request
    def _hide_inactive(response):
        try:
            rule = request.url_rule.rule if request.url_rule else None
            if (request.method != "GET" or rule not in FILTERED_LIST_ROUTES or response.status_code != 200
                    or not response.is_json or include_inactive_requested(request)
                    or request.args.get("employee_id") or request.args.get("employeeId")):
                return response
            payload, removed = filter_payload(response.get_json())
            if removed:
                response.set_data(json.dumps(payload))
        except Exception as exc:  # a filter problem never breaks the answer
            print(f"[EMPLOYEE-SCOPE] list filter skipped: {type(exc).__name__}")
        return response
