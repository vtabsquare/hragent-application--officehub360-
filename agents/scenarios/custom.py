"""Scenarios an admin adds from the page (16 plan, Phase G).

    describe -> a filled form -> preview (nothing is sent) -> save (off) -> switch on

What to look for is a read query with the same protection as the prompt box (core/safe_query.py). The limits: at most
every 5 minutes, at most 25 people in one run (more than that switches it off and tells the admins), and only changes the
action engine already knows can be offered. Every change of a scenario is a new version; old ones stay in the history.
The agents may suggest a better limit. They never change a scenario themselves.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from ..core import safe_query as sq
from ..core.alert_actions import Case, button, reassign
from ..core.requests_desk import Refused, norm
from .catalog import Scenario

MOST = 25
AGENTS = ("attendance", "leave", "permission", "timesheet", "project", "employee", "settings")
TOLD = {"person": "The person", "manager": "The reporting manager", "project_manager": "The project manager", "admins": "The admins"}
SEVERITY = {"info": "Info", "warning": "Warning", "critical": "Critical"}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


# ------------------------------------------------------------------ what the agent can offer
def _tasks(c: Case) -> List[Dict[str, Any]]:
    tid = c.ctx.get("row", {}).get("task_id")
    if tid:
        return [t for t in c.repo.all_open_tasks() if str(t["task_id"]) == str(tid)]
    return c.overdue(emp=c.emp) if c.emp else []


def extend(c):
    return button("New dates", "task.change", [{"task": t["task_id"], "due_date": max(c.today, t.get("due_date") or c.today) + timedelta(days=7)} for t in _tasks(c)], ("due_date",),
                  icon="fa-calendar-day", sub="A week is suggested")


def new_owner(c):
    rows = _tasks(c)
    return button("Give to someone else", "task.change", [{"task": t["task_id"]} for t in rows], ("employee",), icon="fa-user-pen") if rows else reassign(c)


def remind(c):
    if not c.emp:
        return []
    return button("Send a message", "message.send", [{"employee": c.emp, "text": f"Hi {c.rt.actions.name(c.emp).split()[0]}, please have a look: {c.ctx.get('title')}."}], ("text",), icon="fa-paper-plane",
                  sub="You can change the words first")


def for_person(label: str, action: str, *ask, icon="fa-pen", **fixed):
    return lambda c: button(label, action, [{"employee": c.emp, **fixed}] if c.emp else [], ask, icon=icon)


def leave(decision):
    def make(c):
        x = c.ctx.get("row", {}).get("leave_id")
        live = x and c.emp and any(str(r["leave_id"]) == str(x) and r["status"] == "pending" for r in c.repo.all_leaves())
        return button("Approve" if decision == "approve" else "Reject", "leave.decide", [{"employee": c.emp, "leave": x, "decision": decision}] if live else [],
                      () if decision == "approve" else ("reason",), icon="fa-check" if decision == "approve" else "fa-xmark")
    return make


def asset_back(c):
    a = c.ctx.get("row", {}).get("asset_id")
    return button("Mark as returned", "asset.return", [{"asset": a}] if a else [], icon="fa-rotate-left")


def project_date(c):
    p = c.ctx.get("row", {}).get("project_id")
    return button("Change the end date", "project.change", [{"project": p}] if p else [], ("end_date",), icon="fa-calendar-day")


def correct_day(c):
    d = str(c.ctx.get("row", {}).get("date") or "")[:10]
    return button("Correct the day", "attendance.correct", [{"employee": c.emp, "date": d}] if c.emp and re.fullmatch(r"\d{4}-\d\d-\d\d", d) else [], ("check_in", "check_out"), icon="fa-clock")


#: key: (label in the form, the action behind it, one of these columns has to be in the result, how the button is made)
OFFERS: Dict[str, tuple] = {
    "extend": ("Extend", "task.change", ("task_id", "employee_id"), extend),
    "reassign": ("Reassign", "task.change", ("task_id", "employee_id"), new_owner),
    "remind": ("Remind", "message.send", ("employee_id",), remind),
    "approve_leave": ("Approve the leave", "leave.decide", ("leave_id",), leave("approve")),
    "reject_leave": ("Reject the leave", "leave.decide", ("leave_id",), leave("reject")),
    "correct_day": ("Correct the day", "attendance.correct", ("date",), correct_day),
    "shift": ("Change the shift", "shift.change", ("employee_id",), for_person("Change the shift", "shift.change", "preset", "start", "end", icon="fa-business-time")),
    "manager": ("Set the manager", "manager.set", ("employee_id",), for_person("Choose a manager", "manager.set", "manager", icon="fa-sitemap")),
    "unlock": ("Unlock the account", "account.unlock", ("employee_id",), for_person("Unlock", "account.unlock", icon="fa-unlock")),
    "switch_off": ("Switch the account off", "account.status", ("employee_id",), for_person("Switch the account off", "account.status", icon="fa-user-slash", status="Inactive")),
    "balance": ("Correct the leave balance", "leave.balance", ("employee_id",), for_person("Correct the balance", "leave.balance", "casual", "sick", icon="fa-scale-balanced")),
    "asset_return": ("Mark the asset as returned", "asset.return", ("asset_id",), asset_back),
    "project_date": ("Change the project's end date", "project.change", ("project_id",), project_date),
}


# ------------------------------------------------------------------ ready-made checks
def _ready(label, agent, sql, n, name, message, offers, told="manager", words=(), severity="warning", unit=""):
    return {"label": label, "agent": agent, "sql": sql, "n": n, "name": name, "message": message, "offers": list(offers), "told": told, "words": words, "severity": severity, "unit": unit}


ACTIVE = "employee_id IN (SELECT employee_id FROM employees WHERE active = 1)"
READY: Dict[str, Dict[str, Any]] = {
    "overdue_tasks": _ready("People with at least this many overdue tasks", "project",
                            "SELECT p.employee_id, p.employee_name AS name, COUNT(*) AS count, GROUP_CONCAT(t.task_id, ', ') AS tasks FROM tasks t JOIN task_people p ON p.task_id = t.task_id "
                            "WHERE t.overdue = 1 GROUP BY p.employee_id, p.employee_name HAVING COUNT(*) >= :n", 3, "Too many overdue tasks", "{name} has {count} overdue tasks",
                            ("extend", "reassign", "remind"), words=("overdue task", "late task", "tasks overdue"), unit="tasks"),
    "late_days": _ready("People who were late on at least this many days this month", "attendance",
                        f"SELECT employee_id, employee_name AS name, COUNT(*) AS count, MAX(date) AS last_time FROM attendance WHERE late = 1 AND date >= :month_start AND {ACTIVE} GROUP BY employee_id, employee_name HAVING COUNT(*) >= :n",
                        3, "Often late", "{name} was late on {count} days this month", ("remind", "shift"), words=("late more", "is late", "was late", "late on", "comes late", "late this month"), unit="days"),
    "no_record": _ready("People with at least this many working days without a check-in this month", "attendance",
                        "SELECT employee_id, employee_name AS name, COUNT(*) AS count, MAX(date) AS last_day FROM attendance WHERE status = 'No record' AND date >= :month_start AND date < :today GROUP BY employee_id, employee_name HAVING COUNT(*) >= :n",
                        2, "Days without a check-in", "{name} has {count} working days without a check-in this month", ("remind",), words=("check-in", "check in", "checked in", "no record", "absent without"), unit="days"),
    "no_timesheet": _ready("People who haven't submitted last week's timesheet", "timesheet",
                           "SELECT employee_id, employee_name AS name, hours FROM timesheet_weeks WHERE week_start = :last_week_start AND submitted = 0", None, "Timesheet not submitted", "{name} hasn't submitted last week's timesheet",
                           ("remind",), words=("timesheet",)),
    "task_due": _ready("Tasks that are due within this many days and not started", "project",
                       "SELECT t.task_id, t.task_name, t.due_date, t.project_id, t.project_name, p.employee_id, p.employee_name AS name FROM tasks t JOIN task_people p ON p.task_id = t.task_id "
                       "WHERE t.is_open = 1 AND t.status IN ('new', 'open', 'not started') AND t.due_date BETWEEN :today AND date(:today, '+' || :n || ' days')", 2, "Due soon and not started",
                       "{task_id} {task_name} is due on {due_date} and {name} hasn't started", ("extend", "reassign", "remind"), words=("not started", "hasn't started", "due soon", "due within"), unit="days"),
    "leave_waiting": _ready("Leave requests that have waited at least this many days", "leave",
                            "SELECT leave_id, employee_id, employee_name AS name, leave_type, start_date, end_date, requested_on FROM leaves WHERE status = 'pending' AND requested_on <= date(:today, '-' || :n || ' days')", 2,
                            "Leave request waiting", "{name}'s {leave_type} from {start_date} has waited since {requested_on}", ("approve_leave", "reject_leave"), words=("leave request", "leave wait", "pending leave"), unit="days"),
    "low_leave": _ready("People with this many casual leave days left, or fewer", "leave",
                        f"SELECT employee_id, employee_name AS name, casual_left AS count FROM leave_balances WHERE casual_left <= :n AND {ACTIVE}", 1, "Little leave left", "{name} has {count} casual leave days left", ("balance",),
                        told="person", words=("leave left", "leave balance", "casual leave"), severity="info", unit="days"),
    "project_end": _ready("Projects that end within this many days and still have open tasks", "project",
                          "SELECT p.project_id, p.project_name, p.end_date, COUNT(t.task_id) AS count FROM projects p JOIN tasks t ON t.project_id = p.project_id AND t.is_open = 1 "
                          "WHERE p.status = 'active' AND p.end_date BETWEEN :today AND date(:today, '+' || :n || ' days') GROUP BY p.project_id, p.project_name, p.end_date", 7, "Project ends soon",
                          "{project_name} ends on {end_date} with {count} open tasks", ("project_date",), told="project_manager", words=("project end", "projects end", "project is ending", "end of a project"), unit="days"),
    "long_hours": _ready("People who worked more than this many hours last week", "attendance",
                         "SELECT employee_id, employee_name AS name, ROUND(SUM(hours), 1) AS count FROM attendance WHERE date BETWEEN :last_week_start AND :last_week_end GROUP BY employee_id, employee_name HAVING SUM(hours) > :n", 55,
                         "Very long week", "{name} was at work for {count} hours last week", ("remind",), words=("hours a week", "hours last week", "overtime", "long hours", "hours in a week"), unit="hours"),
    "no_manager": _ready("Active people without a reporting manager", "employee",
                         "SELECT employee_id, employee_name AS name, department FROM employees WHERE active = 1 AND manager_id IS NULL AND employee_id NOT IN (SELECT employee_id FROM accounts WHERE level = 'L5')", None, "No reporting manager",
                         "{name} has no reporting manager", ("manager",), told="admins", words=("no reporting manager", "no manager", "without a manager", "without a reporting")),
    "asset_left": _ready("Assets that are still with people who left", "employee",
                         "SELECT asset_id, asset_name, employee_id, employee_name AS name FROM assets WHERE employee_id IS NOT NULL AND COALESCE(employee_active, 0) = 0", None, "Asset with someone who left",
                         "{asset_name} {asset_id} is still with {name}, who left", ("asset_return",), told="admins", words=("laptop", "asset")),
    "failed_sign_ins": _ready("Accounts with at least this many wrong passwords that aren't locked yet", "settings",
                              "SELECT employee_id, employee_name AS name, failed_sign_ins AS count FROM accounts WHERE status = 'active' AND failed_sign_ins >= :n", 2, "Wrong passwords", "{name} typed {count} wrong passwords",
                              ("remind",), told="admins", words=("wrong password", "failed sign", "failed login"), severity="info", unit="passwords"),
}


def moments(today: date) -> Dict[str, str]:
    """Days a check can use by name, so it stays right tomorrow."""
    monday, first = today - timedelta(days=today.weekday()), today.replace(day=1)
    last = first - timedelta(days=1)
    return {k: v.isoformat() for k, v in {"today": today, "yesterday": today - timedelta(days=1), "week_start": monday, "last_week_start": monday - timedelta(days=7), "last_week_end": monday - timedelta(days=1),
                                          "month_start": first, "last_month_start": last.replace(day=1), "last_month_end": last, "year_start": today.replace(month=1, day=1)}.items()}


def look(rt, rule: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    scope = sq.Scope(rt, None)
    params = {**moments(scope.today), **({"n": rule["n"]} if rule.get("n") is not None else {})}
    res = sq.run(scope, rule["sql"], params, limit=200)
    for r in res["rows"]:
        if not r.get("name") and r.get("employee_name"):
            r["name"] = r["employee_name"]
    return res


# ------------------------------------------------------------------ the form
def clean(rt, raw: Dict[str, Any]) -> Dict[str, Any]:
    """Checks every field of the form. Raises Refused with what is wrong, in words."""
    if not isinstance(raw, dict):
        raise Refused("Please fill in the form.")
    s = lambda k, n: " ".join(str(raw.get(k) or "").split())[:n]  # noqa: E731
    out = {"name": s("name", 80), "message": s("message", 300), "agent": s("agent", 20), "severity": s("severity", 10), "told": s("told", 20), "check": s("check", 40) or "own"}
    if not out["name"]:
        raise Refused("Please give it a name.")
    ready = READY.get(out["check"])
    out["sql"] = ready["sql"] if ready else sq.tidy(raw.get("sql") or "")
    n = raw.get("n")
    if ready and ready["n"] is not None or (not ready and n not in (None, "")):
        try:
            n = float(n if n not in (None, "") else ready["n"])
        except (TypeError, ValueError):
            raise Refused("The limit has to be a number.")
        if not 0 <= n <= 10000:
            raise Refused("The limit has to be between 0 and 10,000.")
        out["n"] = int(n) if n == int(n) else n
    else:
        out["n"] = None
    if out["agent"] not in AGENTS:
        raise Refused("Please choose the agent that looks after it.")
    if out["severity"] not in SEVERITY:
        raise Refused("Please choose how important it is.")
    if out["told"] not in TOLD:
        raise Refused("Please choose who is told.")
    if not out["message"]:
        raise Refused("Please write the message.")
    out["every"] = s("every", 10) or "daily"
    if out["every"] not in ("minutes", "daily", "weekly"):
        raise Refused("Please choose how often it looks.")
    try:
        out["minutes"] = int(raw.get("minutes") or 30)
        out["day"] = int(raw.get("day") or 0)
        out["repeat_days"] = int(raw.get("repeat_days") or 1)
    except (TypeError, ValueError):
        raise Refused("Please use whole numbers.")
    if out["every"] == "minutes" and not 5 <= out["minutes"] <= 1440:
        raise Refused("It can look every 5 minutes at most, and at least once a day.")
    out["at"] = s("at", 5) or "10:00"
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", out["at"]):
        raise Refused("Please give the time as hours and minutes, for example 10:00.")
    if not 0 <= out["day"] <= 6:
        raise Refused("Please choose a day of the week.")
    if not 1 <= out["repeat_days"] <= 365:
        raise Refused("“Don’t repeat for” has to be between 1 and 365 days.")
    offers = raw.get("offers") if isinstance(raw.get("offers"), list) else []
    if any(o not in OFFERS for o in offers):
        raise Refused("One of the buttons isn’t something the agents can do.")
    out["offers"] = list(dict.fromkeys(offers))
    cols = look(rt, out)["columns"]
    cols = cols + (["name"] if "employee_name" in cols and "name" not in cols else [])
    if out["told"] in ("person", "manager") and "employee_id" not in cols:
        raise Refused("This check doesn’t say which person it is about, so only the admins or the project manager can be told.")
    if out["told"] == "project_manager" and not {"project_id", "task_id"} & set(cols):
        raise Refused("This check doesn’t say which project it is about, so the project manager can’t be told.")
    for o in out["offers"]:
        if not set(OFFERS[o][2]) & set(cols):
            raise Refused(f"“{OFFERS[o][0]}” doesn’t fit this check, because the result has no {OFFERS[o][2][0].replace('_', ' ').replace(' id', '')}.")
    unknown = [w for w in re.findall(r"\{(\w+)\}", out["message"]) if w not in cols]
    if unknown or re.search(r"[{}]", re.sub(r"\{\w+\}", "", out["message"])):
        raise Refused(f"The message uses {{{unknown[0] if unknown else ''}}}, which isn’t in the result. You can use: {', '.join('{' + c + '}' for c in cols)}.")
    return out


def words(rule: Dict[str, Any], row: Dict[str, Any]) -> str:
    def value(m):
        v = row.get(m[1])
        if re.fullmatch(r"\d{4}-\d\d-\d\d", str(v or "")):
            d = date.fromisoformat(v)
            return f"{d.day} {d:%b}"
        return str(int(v) if isinstance(v, float) and v == int(v) else "" if v is None else v)
    return re.sub(r"\{(\w+)\}", value, rule["message"])


def key_of(row: Dict[str, Any]) -> str:
    for k in ("leave_id", "task_id", "asset_id", "request_id", "project_id", "employee_id"):
        if row.get(k):
            extra = f":{row['employee_id']}" if k == "task_id" and row.get("employee_id") else f":{row['date']}" if k == "employee_id" and row.get("date") else ""
            return f"{row[k]}{extra}"
    return ":".join(str(v) for v in list(row.values())[:2])[:80]


def recipients(rt, rule: Dict[str, Any], row: Dict[str, Any]) -> List[str]:
    eng, emp = rt.actions, norm(row.get("employee_id"))
    out: List[str] = []
    if rule["told"] == "person" and emp:
        out = [emp]
    elif rule["told"] == "manager" and emp:
        out = [norm(m) for m in rt.repo.managers().get(emp, []) if norm(m) != emp]
    elif rule["told"] == "project_manager":
        pid = row.get("project_id") or next((t["project_id"] for t in rt.repo.all_tasks() if str(t["task_id"]) == str(row.get("task_id"))), None)
        out = [norm(p["manager_id"]) for p in rt.repo.projects() if str(p["project_id"]) == str(pid) and p.get("manager_id")]
    people = eng.people()
    out = [e for e in out if (people.get(e) or {}).get("active", False)]
    return out or ([] if rule["told"] == "person" else eng.admins())  # nobody to tell: the admins, so it isn't lost


def how_often(rule: Dict[str, Any]) -> str:
    return f"Every {rule['minutes']} minutes" if rule["every"] == "minutes" else f"Every day at {rule['at']}" if rule["every"] == "daily" else f"Every {DAYS[rule['day']]} at {rule['at']}"


def preview(rt, raw: Dict[str, Any]) -> Dict[str, Any]:
    """What it would find right now and the exact popup. Nothing is sent or stored."""
    rule = clean(rt, raw)
    res, eng = look(rt, rule), rt.actions
    first = res["rows"][0] if res["rows"] else None
    n = len(res["rows"])
    return {"rule": rule, "count": n, "more": res["more"], "too_many": n > MOST, "table": sq.table({**res, "rows": res["rows"][:MOST]}), "sql": rule["sql"],
            "how_often": how_often(rule), "popup": {"title": rule["name"], "body": words(rule, first), "to": [eng.label(e) for e in recipients(rt, rule, first)][:5],
                                                  "buttons": [OFFERS[o][0] for o in rule["offers"]]} if first else None,
            "warning": f"This would alert about {'more than ' if res['more'] else ''}{n} people or records at once. Above {MOST} it stops itself, so please make it narrower." if n > MOST else ""}


# ------------------------------------------------------------------ the running scenario
class Custom(Scenario):
    custom = True
    default_enabled = False

    def __init__(self, row: Dict[str, Any]):
        self.row, self.rule = row, row["rule"]
        self.id, self.name, self.description, self.agent = row["id"], row["name"], row["description"], self.rule["agent"]
        self.audience = {"person": "employee", "manager": "manager", "project_manager": "pm", "admins": "l3"}[self.rule["told"]]
        self.offers_text = f"The popup offers: {', '.join(OFFERS[o][0] for o in self.rule['offers'])}. Nothing is saved until somebody confirms." if self.rule["offers"] else "I only tell them, a person has to decide."
        self.defaults: Dict[str, Any] = {}

    def due(self, sup, now: datetime) -> bool:
        r, last = self.rule, sup.last_runs.get(self.id)
        if r["every"] == "minutes":
            return not last or now - last >= timedelta(minutes=max(5, r["minutes"]))
        local = now.astimezone(sup.rt.settings.tz) if now.tzinfo else now
        if local.strftime("%H:%M") < r["at"] or (r["every"] == "weekly" and local.weekday() != r["day"]):
            return False
        return not last or (last.astimezone(sup.rt.settings.tz) if last.tzinfo else last).date() != local.date()

    def detect(self, sup, now, day, cfg):
        rt = sup.rt
        if not rt.settings.custom_enabled or not self.due(sup, now):
            return 0
        sup.last_runs[self.id] = now
        rows = look(rt, self.rule)["rows"]
        since = day - timedelta(days=self.rule["repeat_days"] - 1)
        raised = {(w.get("context") or {}).get("case_key") for w in rt.store.workflows_in_range(since, day, scenario_id=self.id, limit=5000)}
        fresh = {key_of(r): r for r in rows if key_of(r) not in raised}
        if len(fresh) > MOST:
            rt.customs.stop(self, len(fresh))
            return 0
        new = 0
        for key, r in fresh.items():
            emp = norm(r.get("employee_id")) or None
            ctx = {"title": self.name, "body": words(self.rule, r), "case_key": key, "row": r, "told": recipients(rt, self.rule, r), "version": self.row["version"],
                   "employee_name": rt.actions.name(emp) if emp else None}
            new += 1 if sup.start_workflow(self.id, day, emp, key, ctx, now) else 0
        if new:
            rt.router.report(self.agent, "supervisor", f"{self.id}: {new} new case(s) - {self.name.lower()}", {}, None)
        return new

    def step(self, sup, wf, now, cfg):
        rt, ctx = sup.rt, wf["context"]
        told, people = ctx.get("told") or [], rt.actions.people()
        if told:
            rt.router.call(self.agent, "communication", "notify", {
                "recipients": [{"employee_id": e, "name": rt.actions.name(e), "email": (people.get(e) or {}).get("email"), "audience": "request"} for e in told],
                "template": "request", "context": {"severity": self.rule["severity"], "title": ctx["title"], "body": ctx["body"]}, "via": ["in_app"], "tag": "custom"}, wf["workflow_id"])
        sup.transition(wf, "INFORMED" if told else "NO_RECIPIENT", f"Told {', '.join(rt.actions.name(e) for e in told[:4]) or 'nobody'}", agent=self.agent, outcome="INFORMED" if told else "NO_RECIPIENT")

    def offer(self, c: Case) -> List[Dict[str, Any]]:
        asked = any(f["action"] == "not_applicable" for f in c.rt.store.feedback_for(workflow_id=c.wf["workflow_id"]))
        return [b for o in self.rule["offers"] for b in OFFERS[o][3](c)] + ([] if asked else [{"answer": "not_useful", "label": "Not useful", "sub": "Helps to find a better limit", "icon": "fa-thumbs-down"}])

    def answer(self, sup, wf, user, key: str) -> bool:
        me = norm(user["employee_id"])
        mine = next((n for n in sup.rt.store.notifications_for(me, limit=200) if n.get("workflow_id") == wf["workflow_id"]), None)
        if key != "not_useful" or not mine:
            return False
        sup.rt.store.add_feedback({"notification_id": mine["id"], "workflow_id": wf["workflow_id"], "employee_id": me, "action": "not_applicable"})
        sup.rt.store.update_notification(mine["id"], read_at=sup.rt.now())
        return True


# ------------------------------------------------------------------ keeping them
class Customs:
    """Adds, changes, switches and remembers the scenarios of rt."""

    def __init__(self, rt):
        self.rt = rt

    def off(self) -> str:
        if not self.rt.settings.custom_enabled:
            return "Adding scenarios is switched off."
        if not self.rt.store.changes_ready:
            return "Adding scenarios needs database migration 008 first."
        if not getattr(self.rt, "has_extended", False):
            return "Adding scenarios needs the portal’s real data."
        return ""

    def _need(self):
        if why := self.off():
            raise Refused(why, 503)

    def load(self) -> None:
        if self.off():
            return
        for row in self.rt.store.customs():
            try:
                self._place(row)
            except Exception as exc:  # one broken scenario never stops the others
                print(f"[AGENTS] {row.get('id')} could not be loaded: {type(exc).__name__}: {exc}")

    def _place(self, row) -> None:
        sup, sid = self.rt.supervisor, row["id"]
        if isinstance(row.get("rule"), str):
            row = {**row, "rule": json.loads(row["rule"])}
        if row["state"] == "retired":
            sup.scenarios = {k: v for k, v in sup.scenarios.items() if k != sid}
        else:
            sup.scenarios = {**sup.scenarios, sid: Custom(row)}  # a new dict: a round that is running keeps the old one
        sup.last_runs.pop(sid, None)
        self.rt.store.upsert_scenario(sid, row["name"], row["state"] == "on", False, {}, row["created_by"], overwrite=True)

    def _row(self, sid: str) -> Dict[str, Any]:
        row = next((r for r in self.rt.store.customs() if r["id"] == sid), None)
        if not row:
            raise Refused("Not found.", 404)
        return row

    def save(self, user, body: Dict[str, Any]) -> Dict[str, Any]:
        """A new scenario, or a new version of one. Always switched off: switching on is a separate step."""
        self._need()
        rule, me, sid = clean(self.rt, body.get("rule") or {}), norm(user["employee_id"]), str(body.get("id") or "")
        version = 1
        if sid:
            old = self._row(sid)
            if old["state"] == "retired":
                raise Refused("This scenario was retired. Please add a new one.", 409)
            version = int(old["version"]) + 1
        else:
            rows = self.rt.store.customs()
            sid = f"USR-{max([int(r['id'].split('-')[1]) for r in rows] or [0]) + 1:03d}"
        text = " ".join(str(body.get("description") or "").split())[:600] or f"{rule['name']}: {READY[rule['check']]['label'] if rule['check'] in READY else rule['message']}"
        row = {"id": sid, "version": version, "name": rule["name"], "description": text, "rule": rule, "state": "off", "created_by": me, "created_at": self.rt.now()}
        self.rt.store.save_custom(row)
        self._place(row)
        self.rt.store.audit(me, "scenario.custom_save", sid, {"version": version, "name": rule["name"]})
        return self.view(row)

    def state(self, user, sid: str, state: str) -> Dict[str, Any]:
        self._need()
        if state not in ("on", "off", "retired"):
            raise Refused("Please choose on, off or retired.")
        row = self._row(sid)
        if row["state"] == "retired":
            raise Refused("This scenario was retired. Please add a new one.", 409)
        if state == "on":
            p = preview(self.rt, row["rule"])
            if p["too_many"]:
                raise Refused(p["warning"], 409)
        row = {**row, "state": state}
        self.rt.store.save_custom(row)
        self._place(row)
        self.rt.store.audit(norm(user["employee_id"]), f"scenario.custom_{state}", sid, {"version": row["version"]})
        return self.view(row)

    def stop(self, sc: Custom, n: int) -> None:
        """More than 25 at once is usually a mistake in the check: it switches itself off and says so. Nobody is alerted."""
        row = {**self._row(sc.id), "state": "off"}
        self.rt.store.save_custom(row)
        self._place(row)
        self.rt.store.audit("agents", "scenario.custom_stopped", sc.id, {"found": n})
        self.rt.actions.tell(list(dict.fromkeys([norm(row["created_by"]), *self.rt.actions.admins()])), f"{sc.id}-v{row['version']}-stopped-{self.rt.now():%Y%m%d%H%M}", "warning", f"“{sc.name}” was switched off",
                             f"It would have sent {n} alerts in one go. At most {MOST} are allowed, so nobody was alerted. Please make it narrower and switch it on again.", sc.agent)

    def view(self, row: Dict[str, Any]) -> Dict[str, Any]:
        r = row["rule"]
        return {**row, "by": self.rt.actions.name(row["created_by"]), "how_often": how_often(r), "told": TOLD[r["told"]], "look_for": READY[r["check"]]["label"] if r["check"] in READY else "Own check",
                "buttons": [OFFERS[o][0] for o in r["offers"]]}

    def info(self) -> Dict[str, Any]:
        rows = self.rt.store.customs(True) if self.rt.store.changes_ready else []
        latest = {r["id"]: r for r in rows}
        agents = self.rt.router.agents
        return {"off": self.off(), "scenarios": [{**self.view(r), "versions": [{k: v[k] for k in ("version", "name", "created_at")} | {"by": self.rt.actions.name(v["created_by"]), "rule": v["rule"]}
                                                                              for v in rows if v["id"] == i][::-1]} for i, r in latest.items()],
                "suggestions": self.suggestions() if not self.off() else [],
                "checks": [{"key": k, **{f: r[f] for f in ("label", "agent", "n", "name", "message", "offers", "told", "severity", "unit")}} for k, r in READY.items()],
                "offers": [{"key": k, "label": v[0]} for k, v in OFFERS.items()], "told": TOLD, "severity": SEVERITY, "days": DAYS,
                "agents": [{"key": k, "name": agents[k].name} for k in AGENTS if k in agents], "most": MOST}

    # -------------------------------------------------------------- describing it
    def draft(self, text: str) -> Dict[str, Any]:
        """One sentence -> a filled form. The ready-made checks first; Gemini only for something else."""
        self._need()
        text = " ".join(str(text or "").split())[:500]
        if len(text) < 8:
            raise Refused("Please describe it in a sentence, for example: When someone has 3 or more overdue tasks, tell their manager and offer to extend.")
        rule = from_words(text)
        source = "ready"
        if not rule:
            s = self.rt.settings
            if not (s.prompt_llm and s.gemini_api_key):
                return {"rule": None, "note": "I couldn’t work that out by myself. Please choose what to look for from the list, and change the rest as you like."}
            from ..llm.scenario_draft import draft

            rule = draft(s, text, sq.schema(True), {k: v[0] for k, v in OFFERS.items()})
            source = "gemini"
            if not rule:
                return {"rule": None, "note": "The language service doesn’t answer or didn’t understand it. Please choose what to look for from the list."}
        try:
            return {"rule": clean(self.rt, rule), "note": "Please check every field before you save." if source == "ready" else "This check was written for your sentence. Please look at the preview carefully before you save."}
        except Refused as exc:
            return {"rule": rule, "note": f"Please check this first: {exc}"}

    # ---------------------------------------------------------------- learning
    def suggestions(self) -> List[Dict[str, Any]]:
        """With enough cases: most people said "not useful", so a higher limit or a weekly look may be better. Only a suggestion."""
        out, done = [], self.rt.store.get_policy("custom.declined", {}) or {}
        today = self.rt.now().date()
        for row in self.rt.store.customs():
            if row["state"] != "on":
                continue
            rule, key = row["rule"], f"{row['id']}:{row['version']}"
            if key in done:
                continue
            cases = [w for w in self.rt.store.workflows_in_range(today - timedelta(days=60), today, scenario_id=row["id"], limit=2000) if (w.get("context") or {}).get("version") == row["version"]]
            no = sum(1 for w in cases if any(f["action"] == "not_applicable" for f in self.rt.store.feedback_for(workflow_id=w["workflow_id"])))
            if len(cases) < 10 or no * 2 < len(cases):
                continue
            if rule.get("n") is not None and rule["check"] not in ("low_leave",):
                step = max(1, round(rule["n"] * 0.25))
                change, text = {"n": rule["n"] + step}, f"Raise the limit from {rule['n']} to {rule['n'] + step}"
            elif rule["every"] != "weekly":
                change, text = {"every": "weekly", "day": 0}, "Look once a week, on Monday, instead"
            else:
                change, text = {"repeat_days": min(365, rule["repeat_days"] * 2)}, f"Repeat after {min(365, rule['repeat_days'] * 2)} days instead of {rule['repeat_days']}"
            out.append({"id": key, "scenario": row["id"], "name": row["name"], "agent": rule["agent"], "text": text, "change": change, "why": f"{no} of the last {len(cases)} alerts were answered with “not useful”."})
        return out

    def decide(self, user, key: str, approve: bool) -> Dict[str, Any]:
        self._need()
        s = next((x for x in self.suggestions() if x["id"] == key), None)
        if not s:
            raise Refused("This suggestion is no longer open.", 409)
        me = norm(user["employee_id"])
        if not approve:
            self.rt.store.set_policy("custom.declined", {**(self.rt.store.get_policy("custom.declined", {}) or {}), key: me}, me)
            return {"declined": True}
        row = self._row(s["scenario"])
        saved = self.save(user, {"id": row["id"], "description": row["description"], "rule": {**row["rule"], **s["change"]}})
        return self.state(user, saved["id"], "on")


NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}


def from_words(text: str) -> Optional[Dict[str, Any]]:
    """The ready-made check that fits the sentence, with the number, the people and the buttons it names."""
    t = text.lower().replace("’", "'")
    hits = [(max(len(w) for w in r["words"] if w in t), k) for k, r in READY.items() if any(w in t for w in r["words"])]
    if not hits:
        return None
    key = max(hits)[1]
    r = READY[key]
    num = re.search(r"\b(\d+(?:\.\d+)?|" + "|".join(NUM) + r")\b(?!\s*(?:am|pm|:))", re.sub(r"\b\d{1,2}:\d\d\b|\bevery \d+ minutes\b|\bat \d{1,2}\b", "", t))
    n = r["n"]
    if n is not None and num:
        n = NUM.get(num[1]) or float(num[1])
        if re.search(r"more than\s+" + num[1], t) and key not in ("long_hours",):
            n += 1
    told = next((k for k, w in (("project_manager", r"project manager"), ("admins", r"\b(admins?|hr)\b"), ("manager", r"manager|team lead"), ("person", r"tell (them|the person|him|her|the employee)|remind them|let them know")) if re.search(w, t)), r["told"])
    if key == "no_manager":
        told = r["told"]
    offers = [k for k, w in (("extend", "extend"), ("reassign", "reassign|someone else"), ("remind", "remind|send a message"), ("approve_leave", "approve"), ("reject_leave", "reject"), ("shift", "change the shift|change their shift"),
                             ("manager", "set the manager|choose a manager"), ("asset_return", "returned"), ("project_date", "end date")) if re.search(w, t) and (set(OFFERS[k][2]) & {"employee_id"} or k in r["offers"])]
    every, minutes, day, at = "daily", 30, 0, "10:00"
    if m := re.search(r"every (\d+) minutes", t):
        every, minutes = "minutes", max(5, int(m[1]))
    elif "every hour" in t or "hourly" in t:
        every, minutes = "minutes", 60
    elif m := re.search(r"every (monday|tuesday|wednesday|thursday|friday|saturday|sunday)", t):
        every, day = "weekly", [d.lower() for d in DAYS].index(m[1])
    elif "weekly" in t or "every week" in t or "once a week" in t:
        every = "weekly"
    if m := re.search(r"\bat (\d{1,2})(?::(\d\d))?\s*(am|pm)?", t):
        h = int(m[1]) % 12 + (12 if m[3] == "pm" else 0) if m[3] else int(m[1])
        if h < 24:
            at = f"{h:02d}:{m[2] or '00'}"
    sev = "critical" if re.search(r"critical|urgent", t) else r["severity"]
    return {"check": key, "name": r["name"], "agent": r["agent"], "n": n, "told": told, "severity": sev, "message": r["message"], "offers": offers or r["offers"], "every": every, "minutes": minutes, "day": day, "at": at,
            "repeat_days": 7 if every == "weekly" else 3}
