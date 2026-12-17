"""Who is calling, and may they decide this? (16 plan, A2 and A3)

The answer always comes from the signed token, never from a name in the request body. Every approve and reject
route uses decide_as(), so "own team only" and "never your own request" are written once.
"""
import hashlib
import hmac
import os
import re
import time

import jwt
from flask import g, has_request_context, jsonify, request

import roles


class NotAllowed(Exception):
    def __init__(self, message, status=403):
        super().__init__(message)
        self.message, self.status = message, status

    def response(self):
        return jsonify({"success": False, "status": "error", "error": self.message, "message": self.message}), self.status


def emp_id(value) -> str:
    """EMP-014, emp14 and 14 are all EMP014."""
    s = str(value or "").strip().upper()
    m = re.fullmatch(r"(?:EMP)?-?(\d+)", s)
    return f"EMP{int(m.group(1)):03d}" if m else s


def read_token(authorization: str):
    """The person in a Bearer header, or None. Only a token that names an employee is a sign-in: password links
    and first-login passes are signed with the same key and are refused here."""
    token = authorization[7:].strip() if str(authorization or "").startswith("Bearer ") else ""
    secret = os.getenv("JWT_SECRET")
    if not token or not secret:
        return None
    try:
        claims = jwt.decode(token, secret, algorithms=[os.getenv("JWT_ALGORITHM", "HS512")])
    except Exception:
        return None
    who = emp_id(claims.get("employee_id"))
    if not who or claims.get("purpose"):
        return None
    level = roles.normalize_level(claims.get("access_level") or claims.get("role"))
    return {"employee_id": who, "level": level, "name": claims.get("name") or who, "email": claims.get("email") or "",
            "designation": claims.get("designation") or "", "face_verified": bool(claims.get("face_verified")),
            "is_admin": roles.is_admin(level), "is_super_admin": roles.is_super_admin(level),
            "is_manager": roles.is_manager(level) or bool(claims.get("is_manager"))}


def current():
    if not has_request_context():
        return None
    if not hasattr(g, "portal_caller"):
        g.portal_caller = read_token(request.headers.get("Authorization", ""))
    return g.portal_caller


# ------------------------------------------------------------ our own servers
def service_key() -> str:
    """The key our own servers use between themselves. INTERNAL_SERVICE_KEY when set; otherwise made from
    JWT_SECRET, which the socket server can do as well."""
    key = os.getenv("INTERNAL_SERVICE_KEY", "").strip()
    secret = os.getenv("JWT_SECRET", "")
    return key or (hmac.new(secret.encode(), b"portal-internal", hashlib.sha256).hexdigest() if secret else "")


def is_internal() -> bool:
    key = service_key()
    return bool(key) and hmac.compare_digest(request.headers.get("X-Portal-Service", "").encode(), key.encode())


def forward_sign_in() -> dict:
    """Headers for a call the portal makes to itself: it runs as the same signed-in person."""
    value = request.headers.get("Authorization", "") if has_request_context() else ""
    return {"Authorization": value} if value else {}


def require_caller():
    who = current()
    if not who:
        raise NotAllowed("Please sign in again.", 401)
    return who


def require_admin():
    who = require_caller()
    if not who["is_admin"]:
        raise NotAllowed("Only an admin can do this.")
    return who


def require_page(*permissions):
    """An admin, or a role that was given one of these pages in Role Settings."""
    who = require_caller()
    if who["is_admin"]:
        return who
    from supabase_helper import query_records

    rows = query_records("role_permissions", filters={"role_key": who["level"], "enabled": True})
    if any(r.get("permission_key") in permissions for r in rows):
        return who
    raise NotAllowed("Admin access required")


# ------------------------------------------------------------------ team
def _managers():
    """{employee: {their managers}} from team management; read once per request."""
    cached = getattr(g, "portal_managers", None) if has_request_context() else None
    if cached is not None:
        return cached
    from supabase_helper import query_records

    out = {}
    for row in query_records("crc6f_hierarchies"):
        emp, boss = emp_id(row.get("crc6f_employeeid")), emp_id(row.get("crc6f_managerid"))
        if emp and boss:
            out.setdefault(emp, set()).add(boss)
    if has_request_context():
        g.portal_managers = out
    return out


def manages(manager, employee) -> bool:
    """True when the manager is above this employee, directly or further up."""
    manager, employee = emp_id(manager), emp_id(employee)
    above, seen, level = _managers(), {employee}, {employee}
    while level:
        level = {b for e in level for b in above.get(e, ())} - seen
        if manager in level:
            return True
        seen |= level
    return False


def decide_as(employee) -> str:
    """The signed-in person's ID when they may decide this employee's request; otherwise NotAllowed."""
    who = require_caller()
    subject = emp_id(employee)
    if not subject:
        raise NotAllowed("I can't tell whose request this is, so it can't be decided.", 409)
    if who["employee_id"] == subject:
        raise NotAllowed("You can't decide your own request. Please ask your manager or an admin.")
    if who["is_admin"]:
        return who["employee_id"]
    if who["is_manager"] and manages(who["employee_id"], subject):
        return who["employee_id"]
    raise NotAllowed("You can only decide requests from your own team.")


def act_for(employee) -> str:
    """The employee ID this request may be about: yourself, your own team, or anyone for an admin."""
    who = require_caller()
    subject = emp_id(employee) or who["employee_id"]
    if subject == who["employee_id"] or who["is_admin"] or (who["is_manager"] and manages(who["employee_id"], subject)):
        return subject
    raise NotAllowed("You can only do this for yourself or your own team.")


# ------------------------------------------------------- not tracked (16 plan, B3)
_super_admins = {"at": 0.0, "ids": frozenset()}


def super_admin_ids(fresh: bool = False) -> frozenset:
    """Employee IDs of every super admin. They are left out of tracking, counts and reminders. Kept for a minute."""
    from supabase_helper import query_records

    if not fresh and time.monotonic() - _super_admins["at"] < 60 and _super_admins["at"]:
        return _super_admins["ids"]
    try:
        logins = [r for r in query_records("crc6f_hr_login_detailses")
                  if roles.is_super_admin(r.get("crc6f_accesslevel"))]
        ids = set()
        if logins:
            mails = {str(r.get("crc6f_username") or "").strip().lower() for r in logins} - {""}
            ids = {emp_id(r.get("crc6f_userid")) for r in logins}
            ids |= {emp_id(p.get("crc6f_employeeid"))
                    for p in query_records("crc6f_table12s", select="crc6f_employeeid,crc6f_email")
                    if str(p.get("crc6f_email") or "").strip().lower() in mails}
        _super_admins.update(at=time.monotonic(), ids=frozenset(i for i in ids if i))
    except Exception as exc:
        print(f"[ROLES] Could not read the super admins: {type(exc).__name__}")
    return _super_admins["ids"]


def is_tracked(employee) -> bool:
    return emp_id(employee) not in super_admin_ids()


def is_counted(employee) -> bool:
    """Tracked and not inactive (18 plan, D5): who dashboards, monitors and reminders count. The Login Activity
    monitor keeps using is_tracked(), so inactive employees stay visible there."""
    if not is_tracked(employee):
        return False
    try:
        import employee_scope
        return not employee_scope.is_inactive(employee)
    except Exception:
        return True
