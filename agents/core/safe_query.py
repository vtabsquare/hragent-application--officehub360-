"""Answers a question with a read query that can't do any harm (16 plan, F3).

The query never reaches the portal's database. For every question the rows this person may see are copied into a small
temporary database in memory, the query runs there, and the copy is thrown away. So a query can't change anything, can't
find another team's rows (they aren't in the copy) and can't find a password (it is never read). It may only be one
SELECT, runs for at most 3 seconds and shows at most 500 rows.

The same tables feed the scenarios people add themselves (scenarios/custom.py).
"""
from __future__ import annotations

import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple

from .requests_desk import Refused, norm

MAX_ROWS, MAX_SECONDS, HISTORY_DAYS, WEEKS = 500, 3.0, 400, 12
DONE = ("done", "completed", "closed", "cancelled", "canceled")
CODES = {"P": "Present", "HL": "Half day", "A": "Absent"}
#: functions a query may use; everything else is refused
FUNCTIONS = set("""abs avg coalesce count date datetime group_concat ifnull iif instr julianday length like lower ltrim max min nullif
replace round rtrim strftime substr substring sum time total trim upper""".split())

T, N, D, B = "TEXT", "REAL", "TEXT", "INTEGER"  # text, number, date (2026-12-15), yes or no (1 or 0)


class Scope:
    """Whose rows are in the copy."""

    def __init__(self, rt, user: Optional[Dict[str, Any]]):
        self.rt, self.repo, self.now, self.tz = rt, rt.repo, rt.now(), rt.settings.tz
        self.today: date = self.now.astimezone(self.tz).date() if self.now.tzinfo else self.now.date()
        eng = rt.actions
        self.people = eng.people()
        self.me = norm(user["employee_id"]) if user else ""
        self.all = user is None or eng.is_admin(user)
        self.team = {e for e in self.people if e != self.me and eng.in_team(self.me, e)} if user else set()
        self.seen: Set[str] = set(self.people) if self.all else self.team | {self.me}
        #: "my team": the people who report to this person; for an admin nobody reports to, everyone
        self.mine = self.team or (set(self.people) if self.all else set())
        self._once: Dict[str, Any] = {}

    def once(self, key: str, fn: Callable[[], Any]) -> Any:
        if key not in self._once:
            self._once[key] = fn()
        return self._once[key]

    def name(self, emp: Any) -> str:
        return (self.people.get(norm(emp)) or {}).get("name") or str(emp or "")

    def who(self, emp: Any) -> Tuple[str, str, int]:
        e = norm(emp)
        return e, self.name(e), int(e in self.mine)

    @property
    def projects(self) -> Dict[str, Dict[str, Any]]:
        """Every project for an admin; for a manager their own ones and the ones their team works on."""
        def build():
            rows = {str(p["project_id"]): p for p in self.repo.projects()}
            if self.all:
                return rows
            works = {str(c["project_id"]) for c in self.repo.contributors() if norm(c["employee_id"]) in self.seen}
            return {k: p for k, p in rows.items() if norm(p.get("manager_id")) == self.me or k in works}
        return self.once("projects", build)

    def manages(self, pid: Any) -> bool:
        return self.all or norm((self.projects.get(str(pid)) or {}).get("manager_id")) == self.me

    def project_name(self, pid: Any) -> str:
        return (self.projects.get(str(pid)) or {}).get("name") or str(pid or "")


def _hm(v: Any, tz) -> Optional[str]:
    return v.astimezone(tz).strftime("%H:%M") if isinstance(v, datetime) else None


def _day(v: Any) -> Optional[str]:
    return v.isoformat()[:10] if isinstance(v, (date, datetime)) else (str(v)[:10] if v else None)


def _state(v: Any) -> str:
    v = str(v or "").strip().lower()
    return {"accepted": "approved", "canceled": "cancelled", "declined": "rejected"}.get(v, v)


# ---------------------------------------------------------------- where the rows come from
def employees(s: Scope):
    boss = s.repo.managers()
    for e, p in s.people.items():
        if e in s.seen:
            m = next((norm(x) for x in boss.get(e, []) if norm(x) and norm(x) != e), None)
            yield (*s.who(e), p.get("email"), p.get("department"), p.get("designation"), p.get("flag") or "Employee",
                   int(bool(p.get("active", True))), _day(p.get("doj")), m, s.name(m) if m else None, int(bool(p.get("faceauth_required"))))


def accounts(s: Scope):
    names = {"L1": "Employee", "L2": "Manager", "L3": "Admin", "L4": "Team lead", "L5": "Super admin"}
    for a in s.repo.accounts():
        if norm(a["employee_id"]) in s.seen:
            yield (*s.who(a["employee_id"]), a["level"], names.get(a["level"], a["level"]), a["status"], a["attempts"],
                   a["last_login"].astimezone(s.tz).strftime("%Y-%m-%d %H:%M") if a.get("last_login") else None)


def shifts(s: Scope):
    book = s.repo.shift_book()
    own = {norm(r["employee_id"]) for r in s.repo.shift_assignments()}
    for e in s.seen:
        if e in s.people:
            x = book.for_employee(e)
            yield (*s.who(e), x.preset_name or "Own times", x.shift_start, x.shift_end, x.work_week, int(e in own))


def attendance(s: Scope):
    """One row for each person and day: what was recorded, and for working days without a record "On leave" or "No record"."""
    start, book = s.today - timedelta(days=HISTORY_DAYS), s.repo.shift_book()
    holidays = {h["date"] for h in s.repo.holidays()}
    leave: Dict[Tuple[str, date], str] = {}
    for x in s.repo.all_leaves():
        if x["status"] in ("approved", "accepted") and norm(x["employee_id"]) in s.seen:
            d = max(x["start_date"], start)
            while d <= min(x["end_date"] or x["start_date"], s.today):
                leave[(norm(x["employee_id"]), d)] = "half" if "half" in str(x["day_duration"]).lower() else "full"
                d += timedelta(days=1)
    rows: Dict[Tuple[str, date], Dict[str, Any]] = {}
    for r in s.repo.attendance_history(None, HISTORY_DAYS, s.today):
        key = (norm(r["employee_id"]), r["date"])
        if key[0] in s.seen and not r.get("report") and (r.get("checkin_at") or r.get("code") or r.get("manual")):
            rows[key] = r if not (rows.get(key) or {}).get("checkin_at") else rows[key]
    for e, r in s.repo.attendance_on(s.today).items():
        if norm(e) in s.seen and r.get("checkin_at") and not (rows.get((norm(e), s.today)) or {}).get("manual"):
            rows[(norm(e), s.today)] = {**(rows.get((norm(e), s.today)) or {}), **r, "code": ""}
    for (e, d), r in rows.items():
        x = book.for_employee(e)
        a, b = r.get("checkin_at"), r.get("checkout_at")
        a, b = (a.astimezone(s.tz) if a else None), (b.astimezone(s.tz) if b else None)
        hours = round(max(0.0, (b - a).total_seconds() / 3600), 2) if a and b else None
        late = int((a - x.start_at(d, s.tz)).total_seconds() // 60) if a and x.is_working_day(d) and d not in holidays and (e, d) not in leave else 0
        code = r.get("code")
        if not code and hours is not None:
            full = ((x.end_at(d, s.tz) - x.start_at(d, s.tz)).total_seconds() / 60 - x.tolerance_minutes) / 60
            code = "P" if hours >= full else "HL" if hours >= full / 2 else "A"
        status = CODES.get(code) or ("Checked in" if a and d == s.today else "No check-out" if a else "Present")
        yield (*s.who(e), d.isoformat(), d.strftime("%A"), status, _hm(a, s.tz), _hm(b, s.tz), hours, max(0, late) if late > int(x.grace_minutes or 15) else 0,
               int(late > int(x.grace_minutes or 15)), int(bool(r.get("manual"))))
    first = {}
    for e, d in rows:
        first[e] = min(first.get(e, d), d)
    for e in s.seen:
        p, x = s.people.get(e) or {}, book.for_employee(e)
        if not p.get("active", True) or s.rt.actions.level(e) == "L5":
            continue  # super admins aren't tracked
        joined = p.get("doj") if isinstance(p.get("doj"), date) else None
        d = max(start, first.get(e, s.today - timedelta(days=62)), joined or start)
        while d <= s.today:
            if (e, d) not in rows and d not in holidays and x.is_working_day(d):
                yield (*s.who(e), d.isoformat(), d.strftime("%A"), "On leave" if leave.get((e, d)) == "full" else "No record", None, None, None, 0, 0, 0)
            d += timedelta(days=1)


def check_ins(s: Scope):
    for r in s.repo.login_locations(90, s.today):
        if norm(r["employee_id"]) in s.seen:
            yield (*s.who(r["employee_id"]), _day(r["date"]), _hm(r.get("at"), s.tz), r["location"])


def leaves(s: Scope):
    for x in s.repo.all_leaves():
        if norm(x["employee_id"]) in s.seen:
            yield (*s.who(x["employee_id"]), x["leave_id"], x["leave_type"], _day(x["start_date"]), _day(x["end_date"]), x["total_days"],
                   int("half" in str(x["day_duration"]).lower()), _state(x["status"]), x.get("reason"), s.name(x["approver_id"]) if x.get("approver_id") else None,
                   x.get("rejection_reason") or None, _day(x.get("created_at")))


def balances(s: Scope):
    for b in s.repo.balances():
        if norm(b["employee_id"]) in s.seen:
            yield (*s.who(b["employee_id"]), b["cl"], b["sl"], b["compoff"], b["actual_total"])


def permissions(s: Scope):
    for p in s.repo.all_permissions():
        if norm(p["employee_id"]) in s.seen:
            yield (*s.who(p["employee_id"]), p["code"], _day(p["date"]), _day(p.get("created_at")), p["start_time"], p["end_time"], _state(p["status"]), p.get("reason"))


def compoffs(s: Scope):
    for c in s.repo.compoff_requests():
        if norm(c["employee_id"]) in s.seen:
            yield (*s.who(c["employee_id"]), _day(c["work_date"]), c["days"], _state(c["status"]))


def timesheets(s: Scope):
    tasks = {str(t["task_id"]): t.get("name") for t in s.repo.all_tasks()}
    for t in s.repo.timesheets(s.today - timedelta(days=HISTORY_DAYS), s.today + timedelta(days=1)):
        if norm(t["employee_id"]) in s.seen:
            yield (*s.who(t["employee_id"]), _day(t["date"]), t["project_id"], s.project_name(t["project_id"]), t["task_id"],
                   t.get("task_name") or tasks.get(str(t["task_id"])), t["hours"])


def timesheet_weeks(s: Scope):
    """The last weeks, one row for each person and week, starting on Monday."""
    monday = s.today - timedelta(days=s.today.weekday())
    hours = s.repo.hours_logged_between(monday - timedelta(weeks=WEEKS), s.today)
    sheet = s.rt.router.agents.get("timesheet")
    for w in range(WEEKS + 1):
        a = monday - timedelta(weeks=w)
        b = a + timedelta(days=6)
        done = sheet._submitted_between(a, b) if sheet else None
        for e in s.seen:
            if not (s.people.get(e) or {}).get("active", True) or s.rt.actions.level(e) == "L5":
                continue
            h = round(sum(v for d, v in (hours.get(e) or {}).items() if a.isoformat() <= d <= b.isoformat()), 2)
            yield (*s.who(e), a.isoformat(), b.isoformat(), h, int(e in done if done is not None else h >= 1))


def _tasks(s: Scope):
    for t in s.repo.all_tasks():
        who = [norm(e) for e in (t.get("assignee_ids") or [t.get("assignee_id")]) if e]
        if s.all or s.manages(t.get("project_id")) or any(e in s.seen for e in who):
            yield t, who


def tasks(s: Scope):
    for t, who in _tasks(s):
        left = t["status"] not in DONE
        late = (s.today - t["due_date"]).days if t.get("due_date") and left else 0
        yield (t["task_id"], t["name"], t["status"], t.get("priority"), _day(t.get("due_date")), int(left), int(late > 0), max(0, late), t["project_id"],
               s.project_name(t["project_id"]), ", ".join(who), ", ".join(s.name(e) for e in who), int(any(e in s.mine for e in who)), _day(t.get("created_at")))


def task_people(s: Scope):
    for t, who in _tasks(s):
        for e in who:
            if e in s.seen or s.manages(t.get("project_id")):
                yield (t["task_id"], *s.who(e))


def projects(s: Scope):
    for k, p in s.projects.items():
        yield (k, p["name"], norm(p.get("manager_id")) or None, s.name(p["manager_id"]) if p.get("manager_id") else p.get("manager_name"), p.get("client"),
               _day(p.get("start_date")), _day(p.get("end_date")), p["status"], p.get("description"))


def contributors(s: Scope):
    for c in s.repo.contributors():
        if norm(c["employee_id"]) in s.seen or (str(c["project_id"]) in s.projects and s.manages(c["project_id"])):
            yield (c["project_id"], s.project_name(c["project_id"]), *s.who(c["employee_id"]), c["billing"], c["rate"])


def clients(s: Scope):
    mine = {str(p.get("client") or "").strip().casefold() for p in s.projects.values()}
    for c in s.repo.clients():
        if s.all or c["name"].casefold() in mine or (c["company"] and c["company"].casefold() in mine):
            yield (c["client_id"], c["name"], c["company"], c["email"], c["phone"])


def assets(s: Scope):
    for a in s.repo.assets_all():
        e = norm(a.get("employee_id"))
        if s.all or e in s.seen:
            yield (a["asset_id"], a["name"], a["category"], a["serial"], a["status"], e or None, s.name(e) if e else None,
                   int(bool((s.people.get(e) or {}).get("active", False))) if e else None, _day(a.get("assigned_on")))


def interns(s: Scope):
    for i in s.repo.intern_records():
        if norm(i["employee_id"]) in s.seen:
            for p in i["phases"]:
                now = bool(p["start"] and p["start"] <= s.today and (not p["end"] or s.today <= p["end"]))
                yield (*s.who(i["employee_id"]), p["name"], _day(p["start"]), _day(p["end"]), int(now), p["salary"])


def onboarding(s: Scope):
    for o in s.repo.onboarding_status():
        yield (o["onboarding_id"], o["name"], o["email"], o["department"], _day(o["doj"]), str(o["progress_step"] or ""), o["documents_status"])


def onboarding_log(s: Scope):
    names = {o["onboarding_id"]: o["name"] for o in s.repo.onboarding_status()}
    for r in s.repo.onboarding_log():
        yield (r["onboarding_id"], names.get(r["onboarding_id"]), r["step"], r["stage"], _day(r["at"]))


def boards(s: Scope):
    cols: Dict[str, List[str]] = {}
    for c in s.repo.board_columns():
        cols.setdefault(str(c["board_id"]), []).append(str(c["name"] or ""))
    for b in s.repo.boards():
        if s.all or str(b["project_id"]) in s.projects:
            yield (b["board_id"], b["name"], b["project_id"], s.project_name(b["project_id"]), b["status"], ", ".join(cols.get(str(b["board_id"]), [])), _day(b["updated"]))


def holidays(s: Scope):
    for h in s.repo.holidays():
        yield (_day(h["date"]), h["date"].strftime("%A"), h["name"])


def presets(s: Scope):
    for p in s.repo.shift_presets():
        yield (p["name"], str(p["start"] or "")[:5], str(p["end"] or "")[:5], p["work_week"], p["grace"])


def role_permissions(s: Scope):
    for r in s.repo.role_permissions():
        yield (r["role"], r["type"], r["key"], int(r["enabled"]))


PERSON = [("employee_id", T), ("employee_name", T), ("in_my_team", B)]
#: table: (what it is, agent, columns, rows, for admins only)
TABLES: Dict[str, tuple] = {
    "employees": ("everyone, also people who left (active = 0); type is Employee or Intern; manager_id is empty without a reporting manager", "employee",
                  PERSON + [("email", T), ("department", T), ("designation", T), ("type", T), ("active", B), ("joined", D), ("manager_id", T), ("manager_name", T), ("face_check", B)], employees, False),
    "accounts": ("login accounts; level L1 employee, L2 manager, L3 admin, L4 team lead, L5 super admin; status active, inactive or locked", "settings",
                 PERSON + [("level", T), ("role", T), ("status", T), ("failed_sign_ins", N), ("last_sign_in", D)], accounts, False),
    "shifts": ("each person's shift; work_week is mon-fri or mon-sat; has_own_setting = 0 means the standard times", "settings",
               PERSON + [("preset", T), ("start", T), ("end", T), ("work_week", T), ("has_own_setting", B)], shifts, False),
    "attendance": ("one row per person and day, the last 400 days; status: Present, Half day, Absent, Checked in, No check-out, On leave, No record; times are HH:MM; late = 1 when after the grace time", "attendance",
                   PERSON + [("date", D), ("weekday", T), ("status", T), ("check_in", T), ("check_out", T), ("hours", N), ("minutes_late", N), ("late", B), ("set_by_hand", B)], attendance, False),
    "check_ins": ("places people checked in from, the last 90 days", "attendance", PERSON + [("date", D), ("time", T), ("place", T)], check_ins, False),
    "leaves": ("leave requests; status pending, approved, rejected or cancelled", "leave",
               PERSON + [("leave_id", T), ("leave_type", T), ("start_date", D), ("end_date", D), ("days", N), ("half_day", B), ("status", T), ("reason", T), ("approver", T), ("rejection_reason", T), ("requested_on", D)], leaves, False),
    "leave_balances": ("days of leave left", "leave", PERSON + [("casual_left", N), ("sick_left", N), ("compoff_left", N), ("total_left", N)], balances, False),
    "permissions": ("short permissions of a few hours; status pending, approved or rejected", "permission",
                    PERSON + [("request_id", T), ("date", D), ("requested_on", D), ("start_time", T), ("end_time", T), ("status", T), ("reason", T)], permissions, False),
    "compoff_requests": ("comp-off requests; status pending, approved or rejected", "permission", PERSON + [("worked_on", D), ("days", N), ("status", T)], compoffs, False),
    "timesheets": ("hours logged on tasks, one row per entry", "timesheet", PERSON + [("date", D), ("project_id", T), ("project_name", T), ("task_id", T), ("task_name", T), ("hours", N)], timesheets, False),
    "timesheet_weeks": ("the last 12 weeks, one row per person and week, also with no hours; submitted = 1 when the timesheet was handed in", "timesheet",
                        PERSON + [("week_start", D), ("week_end", D), ("hours", N), ("submitted", B)], timesheet_weeks, False),
    "tasks": ("one row per task; is_open = 0 when finished; assignee_ids and assignee_names are lists in text", "project",
              [("task_id", T), ("task_name", T), ("status", T), ("priority", T), ("due_date", D), ("is_open", B), ("overdue", B), ("days_overdue", N), ("project_id", T), ("project_name", T), ("assignee_ids", T),
               ("assignee_names", T), ("in_my_team", B), ("created", D)], tasks, False),
    "task_people": ("one row per task and person working on it; join with tasks on task_id", "project", [("task_id", T)] + PERSON, task_people, False),
    "projects": ("projects", "project", [("project_id", T), ("project_name", T), ("manager_id", T), ("manager_name", T), ("client", T), ("start_date", D), ("end_date", D), ("status", T), ("description", T)], projects, False),
    "project_people": ("who works on which project", "project", [("project_id", T), ("project_name", T)] + PERSON + [("billing", T), ("hourly_rate", N)], contributors, False),
    "project_boards": ("the boards of a project with the names of their columns", "project", [("board_id", T), ("board_name", T), ("project_id", T), ("project_name", T), ("status", T), ("columns", T), ("updated", D)], boards, False),
    "clients": ("clients", "project", [("client_id", T), ("client_name", T), ("company", T), ("email", T), ("phone", T)], clients, False),
    "assets": ("laptops and other things; employee_active = 0 when the person left", "employee",
               [("asset_id", T), ("asset_name", T), ("category", T), ("serial_number", T), ("status", T), ("employee_id", T), ("employee_name", T), ("employee_active", B), ("given_on", D)], assets, False),
    "interns": ("one row per intern and phase; is_now = 1 for the phase that runs today", "employee", PERSON + [("phase", T), ("start_date", D), ("end_date", D), ("is_now", B), ("pay", N)], interns, False),
    "holidays": ("company holidays", "settings", [("date", D), ("weekday", T), ("holiday_name", T)], holidays, False),
    "shift_presets": ("ready-made shifts", "settings", [("preset", T), ("start", T), ("end", T), ("work_week", T), ("grace_minutes", N)], presets, False),
    "onboarding": ("people who are about to join", "employee", [("onboarding_id", T), ("person", T), ("email", T), ("department", T), ("joining", D), ("step", T), ("documents", T)], onboarding, True),
    "onboarding_log": ("finished onboarding steps", "employee", [("onboarding_id", T), ("person", T), ("step", T), ("stage", N), ("date", D)], onboarding_log, True),
    "role_permissions": ("which pages a role can open", "settings", [("role", T), ("kind", T), ("page", T), ("allowed", B)], role_permissions, True),
}
PAY = {("interns", "pay"), ("project_people", "hourly_rate")}
YES_NO = {c for _, _, cols, _, _ in TABLES.values() for c, t in cols if t == "INTEGER"}


def columns(table: str, admin: bool) -> List[Tuple[str, str]]:
    return [(c, t) for c, t in TABLES[table][2] if admin or (table, c) not in PAY]


def schema(admin: bool) -> str:
    """The tables and columns as Gemini gets them. Names only, never a record."""
    return "\n".join(f"{t}({', '.join(c for c, _ in columns(t, admin))}): {TABLES[t][0]}" for t in TABLES if admin or not TABLES[t][4])


# ---------------------------------------------------------------- running it
def tidy(sql: str) -> str:
    sql = str(sql or "").strip().rstrip(";").strip()
    if not re.match(r"(?i)(select|with)\b", sql) or len(sql) > 4000:
        raise Refused("That isn’t a question I can look up.")
    return sql


def _guard(action, a, b, *_):
    if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK if str(b or "").lower() in FUNCTIONS else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY


def used_tables(sql: str) -> List[str]:
    words = set(re.findall(r"[a-z_]+", re.sub(r"'(?:[^']|'')*'", " ", sql.lower())))
    return [t for t in TABLES if t in words]


def run(scope: Scope, sql: str, params: Optional[Dict[str, Any]] = None, limit: int = MAX_ROWS) -> Dict[str, Any]:
    """{columns, rows, more, tables}. Raises Refused with words a person understands; the reason for the planner is in .detail."""
    sql = tidy(sql)
    tables = used_tables(sql)
    if not scope.all and any(TABLES[t][4] for t in tables):
        raise Refused("Only an admin can look that up.", 403)
    db = sqlite3.connect(":memory:", isolation_level=None)
    try:
        for t in TABLES:
            if TABLES[t][4] and not scope.all:
                continue
            cols = columns(t, scope.all)
            db.execute(f"CREATE TABLE {t} ({', '.join(f'{chr(34)}{c}{chr(34)} {k}' for c, k in cols)})")
            if t in tables:
                keep = [i for i, (c, _) in enumerate(TABLES[t][2]) if scope.all or (t, c) not in PAY]
                try:
                    rows = [tuple(r[i] for i in keep) for r in TABLES[t][3](scope)]
                except Exception as exc:
                    print(f"[PROMPT] {t} could not be read: {type(exc).__name__}: {exc}")
                    raise Refused(f"The agents can’t read {t.replace('_', ' ')} right now. " + (
                        "They need read access first (database script 008)." if t in ("project_boards", "onboarding_log") else "Please try again in a minute."), 503)
                db.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(cols))})", rows)
        db.execute("PRAGMA query_only=ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        db.set_authorizer(_guard)
        until = time.monotonic() + MAX_SECONDS
        db.set_progress_handler(lambda: int(time.monotonic() > until), 2000)
        try:
            cur = db.execute(sql, {k: v for k, v in (params or {}).items()})
            got = cur.fetchmany(limit + 1)
        except sqlite3.OperationalError as exc:
            if "interrupt" in str(exc):
                raise Refused("That question takes too long. Please ask for a shorter period or fewer people.")
            raise _unclear(exc)
        except (sqlite3.DatabaseError, sqlite3.Warning, sqlite3.ProgrammingError, MemoryError, OverflowError) as exc:
            raise _unclear(exc)
        names, out = [], []
        for d in cur.description or []:
            n, k = d[0], 2
            while n in names:
                n, k = f"{d[0]}_{k}", k + 1
            names.append(n)
        out = [dict(zip(names, r)) for r in got[:limit]]
        return {"columns": names, "rows": out, "more": len(got) > limit, "tables": tables}
    finally:
        db.close()


def _unclear(exc) -> Refused:
    r = Refused("I couldn’t work out how to look that up. Please say it in another way.")
    r.detail = str(exc)[:200]
    return r


LABELS = {"employee_id": "ID", "employee_name": "Name", "in_my_team": "In my team", "is_open": "Open", "is_now": "Now", "task_id": "Task", "task_name": "Task name", "leave_id": "Request",
          "project_id": "Project ID", "project_name": "Project", "hours": "Hours", "set_by_hand": "Set by hand", "assignee_names": "Assigned to", "assignee_ids": "Assigned IDs", "compoff_left": "Comp-off left"}


def label(col: str) -> str:
    return LABELS.get(col) or col.replace("_", " ").strip().capitalize()


def table(result: Dict[str, Any]) -> Dict[str, Any]:
    """Ready for the screen: labels, and what kind of value a column holds."""
    cols = []
    for c in result["columns"]:
        vals = [r[c] for r in result["rows"] if r[c] is not None]
        kind = "yes" if c in YES_NO and all(v in (0, 1) for v in vals) else "number" if vals and all(isinstance(v, (int, float)) for v in vals) else \
            "date" if vals and all(re.fullmatch(r"\d{4}-\d\d-\d\d", str(v)) for v in vals) else "text"
        cols.append({"key": c, "label": label(c), "type": kind})
    return {"columns": cols, "rows": result["rows"], "more": result["more"], "count": len(result["rows"])}


def read_in_words(tables: Iterable[str]) -> str:
    return ", ".join(t.replace("_", " ") for t in tables) or "nothing"
