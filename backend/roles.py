"""One place for what a role is and what it may do (16 plan, Phases A5 and B).

Levels are stored as L1 to L5 in the login settings. Their order is by rank, not by number:
employee (L1) < team lead (L4) < manager (L2) < admin (L3) < super admin (L5).
Admin rights come from the access level only: never from a job title, an employee ID or an email address.
"""

EMPLOYEE, MANAGER, ADMIN, TEAM_LEAD, SUPER_ADMIN = "L1", "L2", "L3", "L4", "L5"
LEVELS = (EMPLOYEE, MANAGER, ADMIN, TEAM_LEAD, SUPER_ADMIN)
RANK = {EMPLOYEE: 1, TEAM_LEAD: 2, MANAGER: 3, ADMIN: 4, SUPER_ADMIN: 5}
NAMES = {EMPLOYEE: "Employee", TEAM_LEAD: "Team Lead", MANAGER: "Manager", ADMIN: "Admin", SUPER_ADMIN: "Admin (full access)"}

#: pages the super admin has, and the personal ones they never have (16 plan, 2.2)
SUPER_ADMIN_APPLICATIONS = [
    "home", "admin_dashboard", "employee", "employees", "interns", "team_management", "inbox", "onboarding",
    "time_tracker", "time_team_timesheet", "time_clients", "time_projects", "attendance_tracker", "attendance_team",
    "attendance_holidays", "leave_tracker", "leave_team", "assets", "settings", "leave_settings", "shift_settings",
    "login_settings", "faceauth_settings", "role_settings", "faceauth_admin", "attendance_monitor"]
PERSONAL_APPLICATIONS = ["attendance_my", "time_my_tasks", "time_my_timesheet", "leave_my", "permission", "compoff"]


def normalize_level(value) -> str:
    """The stored value as L1 to L5; anything the portal does not know is an ordinary employee."""
    level = str(value or "").strip().upper().replace(" ", "")
    return level if level in LEVELS else EMPLOYEE


def rank(level) -> int:
    return RANK[normalize_level(level)]


def is_super_admin(level) -> bool:
    return normalize_level(level) == SUPER_ADMIN


def is_admin(level) -> bool:
    return rank(level) >= RANK[ADMIN]


def is_manager(level) -> bool:
    return rank(level) >= RANK[MANAGER]


def flags(level, designation=None) -> dict:
    """What goes into the sign-in token. A manager's job title still marks a manager, as it always has; the
    team-management table then decides whose requests they may touch. It never marks an admin."""
    return {"is_admin": is_admin(level), "is_super_admin": is_super_admin(level),
            "is_manager": is_manager(level) or "manager" in str(designation or "").lower()}


def role_change_refusal(actor_level, actor_id, target_id, old, new, super_admins_left: int) -> str:
    """Why this role change is not allowed, or "" when it is.
    super_admins_left: active super admins other than the person being changed."""
    old, new = normalize_level(old), normalize_level(new)
    if old == new:
        return ""
    if not is_admin(actor_level):
        return "Only an admin or full-access admin can change a role."
    if actor_id and target_id and str(actor_id).upper() == str(target_id).upper() and rank(new) > rank(old):
        return "You can't raise your own role."
    if old == SUPER_ADMIN:
        if not is_super_admin(actor_level):
            return "Only a full-access admin can change a full-access admin's role."
        if super_admins_left < 1:
            return "This is the last active full-access admin. Make someone else full-access admin first."
    if new == SUPER_ADMIN and super_admins_left >= 1 and not is_super_admin(actor_level):
        return "There is already a full-access admin. Only a full-access admin can add another."
    return ""
