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
