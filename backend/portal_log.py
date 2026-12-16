"""A small log of what went wrong in the portal, for the agents' critical alerts (16 plan, G3: SEC-05, SYS-03 to 05).

One line per event in logs/portal_events.log: time, kind, page and error type. No names, addresses, texts or values
from a request. The one exception is a changed password, which says whose account it was (the employee ID only).
A file and not a table, so it also works while the database doesn't. Writing here never affects the portal's answer.
"""
import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent / "logs" / "portal_events.log"


def path() -> Path:
    return Path(os.getenv("PORTAL_EVENTS_FILE") or DEFAULT)


def note(kind: str, **fields) -> None:
    """kind: error {page, type} | email_failed {type, people} | password_changed {employee_id} | job {name, ok}"""
    try:
        p = path()
        log = logging.getLogger(f"portal_events:{p}")
        if not log.handlers:
            p.parent.mkdir(parents=True, exist_ok=True)
            handler = RotatingFileHandler(p, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            log.addHandler(handler)
            log.setLevel(logging.INFO)
            log.propagate = False
        row = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": kind}
        log.info(json.dumps({**row, **{k: v if isinstance(v, (bool, int)) else str(v)[:120] for k, v in fields.items()}}))
    except Exception as exc:
        print(f"[EVENTS] Could not be noted: {type(exc).__name__}")


def read(limit: int = 2000):
    rows = []
    for p in (path().with_name(path().name + ".1"), path()):
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines[-limit:]:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows[-limit:]


def install(app) -> None:
    from flask import g, got_request_exception, request

    def crashed(_, exception, **__):
        g.error_type = type(exception).__name__

    @app.after_request
    def _note_errors(resp):
        if resp.status_code >= 500 and request.url_rule is not None:
            note("error", page=f"{request.method} {request.url_rule.rule}", type=g.get("error_type") or f"HTTP {resp.status_code}")
        return resp

    got_request_exception.connect(crashed, app, weak=False)
