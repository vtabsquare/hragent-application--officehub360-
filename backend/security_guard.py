"""Caller check for the backend's write actions (05 plan stage 2, 16 plan A2).

For every POST, PUT, PATCH and DELETE it works out who is calling, from the signed token only, and refuses the
request when they may not make it. Whatever it refuses, or would refuse, is written to logs/security_guard.log,
without bodies, query strings, tokens or email addresses.

    AUTH_MODE=enforce        refuse (the default)
    AUTH_MODE=log            record only, refuse nothing
    AUTH_MODE=off            turn it off
    AUTH_ENFORCE_GROUPS=...  refuse only in these groups, record the rest; for switching on one group at a time:
                             admin,approve,settings,team,hr,manage,self,signed_in

Approvals, role changes, password resets and unlocking check the caller themselves as well, so AUTH_MODE
never opens those.

Read the results:  python security_guard.py
"""

import json
import logging
import os
import re
from collections import Counter
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

import jwt
from flask import jsonify, request

import callers
import roles

DEFAULT_LOG = Path(__file__).resolve().parent / "logs" / "security_guard.log"
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# Reachable without signing in, by design.
PUBLIC = {"/api/health", "/api/login", "/api/forgot-password", "/api/reset-password", "/api/auth/face-verified",
          # the onboarding app's server; refuses anything not signed with ONBOARDING_SYNC_SECRET (onboarding_sync.py)
          "/api/integrations/onboarding/intern"}

# Screens whose data only an admin may read. Other reads are not checked here.
ADMIN_READS = {"/api/login-accounts"}

# What our own servers may call with the internal key instead of a person's sign-in.
SERVICE_ROUTES = re.compile(r"^(/api/attendance/auto-status$|/chat/)")

# (group, methods or None for any, pattern matched against the route template).
# The first match wins; a route that matches nothing only needs a signed-in user.
RULES = [
    ("admin", None, r"^/api/admin/"),
    ("admin", None, r"^/api/(backfill-leave-balances|sync-leave-allocations|reset-attempts)$"),
    ("admin", None, r"^/api/(deleted-employees|role-permissions|custom-roles|login-accounts|team-management|debug)(/|$)"),
    ("admin", None, r"^/api/(auth/force-logout|projects/bulk-delete|employees/bulk)$"),
    ("admin", {"DELETE"}, r"^/api/employees/<[^>]+>$"),
    ("settings", None, r"^/api/(shift-presets|shift-settings|faceauth-settings|holidays|leave-allocation-types)(/|$)"),
    ("approve", None, r"/(approve|reject)(/<[^>]+>)?$"),
    ("hr", None, r"^/api/(employees|interns|onboarding|assets)(/|$)"),
    # correcting somebody's attendance or balance: a manager for their own team, never for themselves
    ("team", None, r"^/api/employee-leave-allocation(/|$)"),
    ("team", {"POST"}, r"^/api/attendance/manual-edit$"),
    ("team", {"PUT"}, r"^/api/(comp-off/<[^>]+>|login-activity)$"),
    ("team", None, r"^/api/v2/attendance/force-close-stale/"),
    ("self", None, r"^/api/(v2/attendance/)?(checkin|checkout)$"),
    ("self", None, r"^/(api/apply-leave|apply_leave)$"),
    ("self", {"POST"}, r"^/api/(permissions|comp-off/requests)$"),
    ("self", None, r"^/api/(time-entries|time-tracker)/"),
    ("self", None, r"^/api/(attendance/(submit|submit-to-inbox))$"),
    # tasks only need a signed-in user: contributors update their own
    ("signed_in", None, r"^/api/(tasks/|projects/<[^>]+>/tasks$)"),
    # plan 20 (4): team leads see the Version button (canCreateBoards), so they may create and edit versions and
    # pick their section; deleting a version stays with managers and admins
    ("lead", {"POST"}, r"^/api/projects/<[^>]+>/boards$"),
    ("lead", {"PATCH"}, r"^/api/boards/<[^>]+>$"),
    ("lead", {"PUT"}, r"^/api/projects/<[^>]+>/versions/<[^>]+>/section$"),
    # 22 plan (v1.2): bulk task assignment is for team leads, managers and admins
    ("lead", {"POST"}, r"^/api/projects/<[^>]+>/tasks/assign$"),
    # your own meeting timer and checklist ticks; setting them up needs a manager or admin
    ("self", {"POST"}, r"^/api/meetings/<[^>]+>/(start|stop|extend)$"),
    ("manage", {"POST", "PATCH"}, r"^/api/meetings(/|$)"),
    ("self", {"POST"}, r"^/api/checklists/<[^>]+>/toggle$"),
    ("manage", {"POST", "PATCH"}, r"^/api/checklists(/|$)"),
    ("manage", None, r"^/api/(clients|projects|boards|contributors)(/|$)"),
]

# Fields naming the person a "self" request is about.
SUBJECT_FIELDS = ("employee_id", "employeeId", "emp_id", "empId", "user_id", "applied_by")


GROUPS = ("admin", "approve", "settings", "team", "hr", "manage", "lead", "self", "signed_in")

WHY = {
    "no_token": "Please sign in again.", "bad_or_expired_token": "Your sign-in has expired. Please sign in again.",
    "not_a_login_token": "Please sign in again.", "no_employee_id": "Your account has no employee record. Please ask your admin.",
    "needs_admin": "Only an admin can do this.", "needs_manager_or_admin": "Only a manager or admin can do this.",
    "needs_manager": "Only a manager or admin can do this.",
    "needs_lead": "Only a team lead, manager or admin can do this.",
    "acting_for_someone_else": "You can only do this for yourself.",
    "own_record": "You can't correct your own record. Please ask your manager or an admin.",
    "not_own_team": "You can only do this for your own team.",
}


def group_for(method: str, route: str) -> str:
    if route in PUBLIC:
        return "public"
    for group, methods, pattern in RULES:
        if (methods is None or method in methods) and re.search(pattern, route):
            return group
    return "signed_in"


def _norm(value) -> str:
    return callers.emp_id(value)


def would_refuse(group: str, authorization: str, subjects, secret: str, algorithm: str):
    """Return (reasons, employee_id, level). No reasons means it would be allowed."""
    if group == "public":
        return [], None, None
    token = authorization[7:].strip() if authorization.startswith("Bearer ") else ""
    if not token:
        return ["no_token"], None, None
    try:
        claims = jwt.decode(token, secret, algorithms=[algorithm])
    except Exception:
        return ["bad_or_expired_token"], None, None

    who = claims.get("employee_id")
    if claims.get("purpose") or (not who and not claims.get("access_level")):
        # a password link or first-login pass: signed with the same secret, but not a login
        return ["not_a_login_token"], None, None

    level = roles.normalize_level(claims.get("access_level") or claims.get("role"))
    is_admin = roles.is_admin(level)
    is_hr = roles.is_manager(level)
    is_manager = is_hr or bool(claims.get("is_manager"))

    reasons = [] if who else ["no_employee_id"]
    if group == "admin" and not is_admin:
        reasons.append("needs_admin")
    elif group in ("hr", "settings", "team") and not is_hr:
        reasons.append("needs_manager_or_admin")
    elif group == "team" and not is_admin and who:
        if any(_norm(s) == _norm(who) for s in subjects):
            reasons.append("own_record")
        elif not all(_manages(who, s) for s in subjects):
            reasons.append("not_own_team")
    elif group in ("approve", "manage") and not is_manager:
        reasons.append("needs_manager")
    elif group == "lead" and not is_manager and level != roles.TEAM_LEAD:
        reasons.append("needs_lead")
    elif group == "self" and who and not is_admin:
        others = [s for s in subjects if _norm(s) != _norm(who)]
        if others and not is_manager:
            reasons.append("acting_for_someone_else")
        elif others and not all(_manages(who, s) for s in others):
            reasons.append("not_own_team")
    return reasons, who, level


def _manages(manager, employee) -> bool:
    try:
        return callers.manages(manager, employee)
    except Exception as exc:
        print(f"[SECURITY] Could not read team management: {type(exc).__name__}")
        return False


# What a super admin doesn't have, because nobody tracks them (16 plan, B3). Checking out and stopping a timer stay
# possible, so a session that was open when they got the role can still be closed.
UNTRACKED = [
    ("POST", r"^/api/(v2/attendance/)?checkin$", "Checking in"),
    ("POST", r"^/(api/apply-leave|apply_leave)$", "Leave"),
    ("POST", r"^/api/permissions$", "Permission"),
    ("POST", r"^/api/comp-off/requests$", "Comp-off"),
    ("POST", r"^/api/time-entries/start$", "The task timer"),
    ("POST", r"^/api/time-tracker/(task-log|timesheet/submit)$", "The timesheet"),
    ("PUT", r"^/api/time-tracker/logs/exact$", "The timesheet"),
    ("POST", r"^/api/meetings/<[^>]+>/start$", "The meeting timer"),
    ("POST", r"^/api/checklists/<[^>]+>/toggle$", "The daily checklist"),
    ("POST", r"^/api/attendance/submit(-to-inbox)?$", "Submitting attendance"),
]


def install_untracked(app) -> None:
    """Works whatever AUTH_MODE says: it is a rule of the role, not a check of the caller."""
    @app.before_request
    def _super_admins_are_not_tracked():
        if request.url_rule is None or request.method not in WRITE_METHODS:
            return None
        what = next((w for m, p, w in UNTRACKED if m == request.method and re.search(p, request.url_rule.rule)), None)
        if not what:
            return None
        who = callers.current()
        subjects = _subjects() or ([who["employee_id"]] if who else [])
        if all(callers.is_tracked(s) for s in subjects):
            return None
        why = f"{what} isn't available for a full-access admin, because full-access admins aren't tracked."
        return jsonify({"success": False, "status": "error", "error": why, "message": why, "code": "NOT_TRACKED"}), 403


def _subjects():
    """Employee ids named in the address or the request body. Values are compared, never logged."""
    body = None
    path_id = (request.view_args or {}).get("employee_id")
    if request.is_json:
        body = request.get_json(silent=True)
    elif request.mimetype in ("multipart/form-data", "application/x-www-form-urlencoded"):
        body = request.form
    found = [path_id]
    if hasattr(body, "get"):
        found += [body.get(f) for f in SUBJECT_FIELDS]
        for row in body.get("entries") or [] if request.is_json else []:
            if isinstance(row, dict):
                found += [row.get(f) for f in SUBJECT_FIELDS]
    # only values that look like an employee id, so names and emails are not compared
    return [v for v in found if isinstance(v, str) and re.match(r"^\s*([A-Za-z]{2,6}-?)?\d+\s*$", v)]


def _logger(path: Path) -> logging.Logger:
    path.parent.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger(f"security_guard:{path}")
    if not log.handlers:
        handler = RotatingFileHandler(path, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False
    return log


def _enforced(mode: str) -> set:
    """The groups that are refused, not just recorded."""
    if mode != "enforce":
        return set()
    named = {g.strip().lower() for g in os.getenv("AUTH_ENFORCE_GROUPS", "").split(",") if g.strip()}
    return (named & set(GROUPS)) if named else set(GROUPS)


def install(app, log_path=None) -> bool:
    """Hook the check into a Flask app. Returns False when it is switched off."""
    mode = os.getenv("AUTH_MODE", "enforce").strip().lower()
    secret = os.getenv("JWT_SECRET")
    algorithm = os.getenv("JWT_ALGORITHM", "HS512")
    if mode == "off" or not secret:
        print("[SECURITY] Caller check is OFF." + ("" if secret else " JWT_SECRET is not set."))
        return False
    if mode not in ("log", "enforce"):
        print(f"[SECURITY] AUTH_MODE={mode!r} isn't known; enforcing.")
        mode = "enforce"
    enforced = _enforced(mode)

    path = Path(log_path or os.getenv("AUTH_LOG_FILE") or DEFAULT_LOG)
    log = _logger(path)

    def record(route, status, group, reasons, who, level):
        forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        log.info(json.dumps({
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "method": request.method, "route": route, "status": status,
            "group": group, "reasons": reasons, "who": who, "level": level,
            "from": forwarded or request.remote_addr,
            "client": request.headers.get("User-Agent", "")[:80],
        }))

    @app.before_request
    def _check_caller():
        if request.url_rule is None:
            return None
        route = request.url_rule.rule
        if request.method in WRITE_METHODS:
            group = group_for(request.method, route)
        elif request.method == "GET" and route in ADMIN_READS:
            group = "admin"
        else:
            return None
        if SERVICE_ROUTES.search(route) and callers.is_internal():
            return None
        try:
            reasons, who, level = would_refuse(
                group, request.headers.get("Authorization", ""),
                _subjects() if group in ("self", "team") else [], secret, algorithm)
        except Exception as exc:
            print(f"[SECURITY] Could not check a request: {type(exc).__name__}")
            if group not in enforced:
                return None
            return jsonify({"success": False, "error": "Your sign-in couldn't be checked. Please try again.",
                            "code": "AUTH_CHECK_FAILED"}), 503
        if not reasons:
            return None
        blocked = group in enforced
        status = 401 if reasons[0] in ("no_token", "bad_or_expired_token", "not_a_login_token") else 403
        try:
            record(route, status if blocked else "allowed", group, reasons, who, level)
        except Exception as exc:  # recording must never affect the answer
            print(f"[SECURITY] Could not record a request: {type(exc).__name__}")
        if not blocked:
            return None
        why = WHY.get(reasons[0], "You are not allowed to do this.")
        return jsonify({"success": False, "status": "error", "error": why, "message": why,
                        "code": "NOT_SIGNED_IN" if status == 401 else "NOT_ALLOWED"}), status

    print(f"[SECURITY] Caller check is on ({mode}). Refusing in: {', '.join(g for g in GROUPS if g in enforced) or 'nothing'}. Log: {path}")
    return True


def summarise(path: Path) -> str:
    counts, total = Counter(), 0
    for file in sorted(path.parent.glob(path.name + "*")):
        for line in file.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                row = json.loads(line)
                counts[(row["method"], row["route"], ", ".join(row["reasons"]))] += 1
                total += 1
            except (ValueError, KeyError):
                continue
    if not total:
        return f"Nothing recorded yet in {path}"
    lines = [f"{total} request(s) refused, or that would have been refused:", ""]
    lines += [f"{n:6}  {method:6} {route}  ({why})" for (method, route, why), n in counts.most_common()]
    return "\n".join(lines)


if __name__ == "__main__":
    print(summarise(Path(os.getenv("AUTH_LOG_FILE") or DEFAULT_LOG)))
