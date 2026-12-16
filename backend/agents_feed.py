"""Read-only feed for the VTAB Agents (11_SCENARIOS_IMPLEMENTATION_PLAN.md, enabler E3).

Some application data lives in backend files, not in the database: weekly timesheet submissions,
running task timers, the backup log, the sign-in event log, leave allocation types and the
deleted-employee archive. The agents read the database only, so this blueprint lets them see
those files. It only reads; nothing here changes a file or a record.

Safety:
  * Switched off unless AGENTS_FEED_TOKEN is set. Then every call must carry the header
    "X-Agents-Feed-Token" with that value; anything else gets 404, as if the route did not exist.
  * GET only. Each feed returns the few fields a check needs: no descriptions, comments, IP
    addresses, user agents, passwords, contact details or OneDrive links.
  * It reads the files with its own small reader, so loading it has no side effects on the app.
"""
from __future__ import annotations

import csv
import hmac
import json
import os
from typing import Any, Callable, Dict, List

from flask import Blueprint, abort, jsonify, request

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {
    "timesheet_entries": os.path.join(HERE, "_data", "timesheet_entries.json"),
    "time_entries": os.path.join(HERE, "_data", "time_entries.json"),
    "auth_events": os.path.join(HERE, "storage", "auth_session_events.json"),
    "backup_config": os.path.join(HERE, "backup_config.json"),
    "allocation_types": os.path.join(HERE, "data", "leave_allocation_types.json"),
    "deleted_employees": os.path.join(HERE, "Deleted_employees.csv"),
}

bp_agents_feed = Blueprint("agents_feed", __name__)


def _json(path: str, default: Any) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _upper(v: Any) -> str:
    return str(v or "").strip().upper()


def timesheet_submissions() -> List[Dict[str, Any]]:
    rows = _json(FILES["timesheet_entries"], [])
    rows = rows.get("submissions", []) if isinstance(rows, dict) else rows
    return [{"id": r.get("id"), "employee_id": _upper(r.get("employee_id")), "date": str(r.get("date") or "")[:10],
             "project_id": r.get("project_id"), "task_id": r.get("task_id"), "hours": r.get("hours_worked"),
             "status": str(r.get("status") or "").strip().lower(), "submitted_at": r.get("submitted_at"),
             "decided_at": r.get("decided_at"), "decided_by": _upper(r.get("decided_by")) or None}
            for r in rows if isinstance(r, dict)]


def running_timers() -> List[Dict[str, Any]]:
    rows = _json(FILES["time_entries"], [])
    return [{"id": r.get("id"), "employee_id": _upper(r.get("user_id")), "task_guid": r.get("task_guid"),
             "start": r.get("start")} for r in rows if isinstance(r, dict) and r.get("start") and not r.get("end")]


def timer_history() -> List[Dict[str, Any]]:
    rows = _json(FILES["time_entries"], [])
    return [{"employee_id": _upper(r.get("user_id")), "task_guid": r.get("task_guid"), "start": r.get("start"),
             "end": r.get("end")} for r in rows[-5000:] if isinstance(r, dict) and r.get("start")]


def backup_status() -> Dict[str, Any]:
    cfg = _json(FILES["backup_config"], {})
    hist = cfg.get("history") if isinstance(cfg.get("history"), list) else []
    return {"enabled": cfg.get("enabled", True), "frequency": cfg.get("frequency"),
            "day_of_month": cfg.get("day_of_month"), "interval_days": cfg.get("interval_days"),
            "last_backup_date": cfg.get("last_backup_date"), "last_backup_status": cfg.get("last_backup_status"),
            "history": [{"at": h.get("timestamp") or h.get("date") or h.get("at"),
                         "status": h.get("status") or ("success" if h.get("success") else None),
                         "purged": h.get("records_purged")}
                        for h in hist[:20] if isinstance(h, dict)]}


def auth_events() -> List[Dict[str, Any]]:
    rows = _json(FILES["auth_events"], [])
    return [{"event": str(r.get("event_type") or "").lower(), "employee_id": _upper(r.get("employee_id")),
             "at": r.get("occurred_at_utc"), "source": r.get("source")}
            for r in (rows[-3000:] if isinstance(rows, list) else []) if isinstance(r, dict)]


def allocation_types() -> List[Dict[str, Any]]:
    rows = _json(FILES["allocation_types"], [])
    return [{"type": r.get("type"), "experience": r.get("experience"), "cl": r.get("casualLeave"),
             "sl": r.get("sickLeave"), "total": r.get("totalQuota")} for r in rows if isinstance(r, dict)]


def deleted_employees() -> List[Dict[str, Any]]:
    out = []
    try:
        with open(FILES["deleted_employees"], newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                emp = next((r[k] for k in r if k and "employee" in k.lower() and "id" in k.lower()), "")
                when = next((r[k] for k in r if k and "deleted" in k.lower()), "")
                if emp:
                    out.append({"employee_id": _upper(emp), "deleted_at": when or None})
    except Exception:
        return []
    return out


def portal_events() -> List[Dict[str, Any]]:
    """Errors, failed mails, changed passwords and nightly jobs (portal_log.py): time, page and type only."""
    import portal_log

    return portal_log.read()


def security_refusals() -> List[Dict[str, Any]]:
    """Who was refused where (security_guard.py), without addresses or browsers."""
    import security_guard

    rows = []
    try:
        with open(os.getenv("AUTH_LOG_FILE") or security_guard.DEFAULT_LOG, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()[-3000:]
    except OSError:
        return []
    for line in lines:
        try:
            r = json.loads(line)
            rows.append({k: r.get(k) for k in ("at", "who", "route", "status")})
        except ValueError:
            continue
    return rows


FEEDS: Dict[str, Callable[[], Any]] = {
    "portal_events": portal_events, "security_refusals": security_refusals,
    "timesheet_submissions": timesheet_submissions, "running_timers": running_timers, "timer_history": timer_history,
    "backup_status": backup_status, "auth_events": auth_events, "allocation_types": allocation_types,
    "deleted_employees": deleted_employees,
}


@bp_agents_feed.route("/api/agents-feed/<name>", methods=["GET"])
def agents_feed(name: str):
    token = os.getenv("AGENTS_FEED_TOKEN", "")
    given = request.headers.get("X-Agents-Feed-Token", "")
    if not token or not hmac.compare_digest(token, given) or name not in FEEDS:
        abort(404)
    return jsonify({"success": True, "name": name, "data": FEEDS[name]()})
