"""What each of the 145 alerts offers to do (15 plan, section 6; 16 plan, D5).

    does       the person's own action. The assistant on their screen carries it out after Yes.
    approval   drafted by the person, decided by their manager; the manager's popup gets the button.
    decide     approve, change or reject in the popup itself.
    form       a filled-in change with old and new values, then Confirm.
    tell       only tells or asks, because a person has to decide.

A button never saves. It hands the fields to the action engine (core/actions.py), which shows the old and the new value
and waits for Confirm. `page` is where the same thing is done by hand; a few alerts have only that, and say why.
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional

from .requests_desk import CLOSED, norm

MAX_ITEMS = 12


class Case:
    """The alert, and what it is about: looked up in the data as it is now, not as it was when the alert was sent."""

    def __init__(self, rt, wf):
        self.rt, self.repo, self.wf, self.ctx = rt, rt.repo, wf, wf.get("context") or {}
        self.emp = norm(wf.get("employee_id")) or None
        self.key = str(wf.get("idempotency_key") or "").split(":", 2)[-1] or str(self.ctx.get("case_key") or "")
        self.parts = self.key.split(":")
        self.text = json.dumps({k: v for k, v in self.ctx.items() if k not in ("learn", "asked_ids", "metrics")}, default=str, ensure_ascii=False)
        self.today = rt.now().date()

    def has(self, token: Any) -> bool:
        return bool(token) and re.search(r"(?<![\w-])" + re.escape(str(token)) + r"(?![\w-])", self.text) is not None

    def people(self) -> List[str]:
        rows = [p for p in self.repo.employees() if p.get("active", True)]
        out = [p["employee_id"] for p in rows if self.has(p["employee_id"]) or (p.get("name") and " " in p["name"].strip() and self.has(p["name"].strip()))]
        manager = norm(self.ctx.get("manager_id"))
        return [e for e in out if norm(e) != manager or norm(e) == self.emp]

    def tasks(self) -> List[Dict[str, Any]]:
        rows = self.repo.all_open_tasks()
        hit = [t for t in rows if self.has(t.get("task_id"))]
        pid = self.project()
        return hit or [t for t in rows if pid and str(t.get("project_id")) == pid and t.get("name") and self.has(t["name"])]

    def overdue(self, pid: Optional[str] = None, emp: Optional[str] = None) -> List[Dict[str, Any]]:
        return [t for t in self.repo.all_open_tasks() if t.get("due_date") and t["due_date"] < self.today
                and (not pid or str(t.get("project_id")) == pid) and (not emp or emp in [norm(e) for e in t.get("assignee_ids") or [t.get("assignee_id")]])]

    def project(self) -> Optional[str]:
        ids = {str(p["project_id"]) for p in self.repo.projects()}
        return next((str(v) for v in (self.ctx.get("project_id"), *self.parts) if str(v) in ids), None)

    def projects(self) -> List[str]:
        own = self.project()
        return [own] if own else [str(p["project_id"]) for p in self.repo.projects() if self.has(p["project_id"]) or (p.get("name") and self.has(p["name"]))]

    def leave(self) -> List[Dict[str, Any]]:
        ids = {str(p) for p in self.parts}
        rows = getattr(self.repo, "all_leaves", lambda: self.repo.leaves_overlapping(self.today - timedelta(days=60), self.today + timedelta(days=366)))()
        hit = [x for x in rows if x["status"] == "pending" and (str(x["leave_id"]) in ids or self.has(x["leave_id"]))]
        return hit or [x for x in rows if x["status"] == "pending" and self.emp and norm(x["employee_id"]) == self.emp][:3]

    def accounts(self, *states) -> List[str]:
        rows = {a["employee_id"]: a for a in getattr(self.repo, "accounts", list)()}
        return [e for e, a in rows.items() if e and a["status"] in states and (self.has(e) or self.has(self.rt.actions.name(e)))]

    def boss(self, emp: str) -> Optional[str]:
        """A suggestion only: who most people in the same department report to."""
        people = {norm(p["employee_id"]): p for p in self.repo.employees() if p.get("active", True)}
        dept = (people.get(norm(emp)) or {}).get("department")
        votes: Dict[str, int] = {}
        for e, ms in self.repo.managers().items():
            if dept and (people.get(norm(e)) or {}).get("department") == dept:
                for m in ms:
                    if norm(m) in people and norm(m) != norm(emp):
                        votes[norm(m)] = votes.get(norm(m), 0) + 1
        return max(votes, key=votes.get) if votes else None


def button(label: str, action: str, items: List[Dict[str, Any]], ask=(), sub: str = "", icon: str = "fa-pen") -> List[Dict[str, Any]]:
    """ask: the fields the person still fills in or may change; empty = straight to the old and new values."""
    items = [{k: (v.isoformat() if isinstance(v, date) else v) for k, v in i.items() if v not in (None, "")} for i in items][:MAX_ITEMS]
    return [{"label": label, "sub": sub, "icon": icon, "action": action, "items": items, "ask": list(ask)}] if items else []


def yes_no(action: str, items: List[Dict[str, Any]], names: Callable[[Dict[str, Any]], str] = lambda i: "") -> List[Dict[str, Any]]:
    out = []
    for i in items[:3]:
        about = names(i)
        out += button(f"Approve{about}", action, [{**i, "decision": "approve"}], icon="fa-check", sub="Shows it once more before it is saved")
        out += button(f"Reject{about}", action, [{**i, "decision": "reject"}], ("reason",), icon="fa-xmark", sub="Asks for a reason")
    return out


# ------------------------------------------------------------------------------------------ decisions
def leave(c: Case):
    rows = c.leave()
    several = len(rows) > 1
    return yes_no("leave.decide", [{"employee": x["employee_id"], "leave": x["leave_id"]} for x in rows],
                  lambda i: f" {i['leave']}" if several else "") + button(
        "Change the dates", "leave.change", [{"employee": x["employee_id"], "leave": x["leave_id"], "start": x["start_date"], "end": x["end_date"]} for x in rows[:1]],
        ("start", "end"), icon="fa-calendar-day")


def permission(c: Case, emp=None, code=None):
    emp, code = emp or c.emp, code or c.parts[-1]
    rows = [p for p in getattr(c.repo, "all_permissions", list)() if p.get("code") == code and p["status"] == "pending"]
    return yes_no("permission.decide", [{"employee": emp, "request": code}] if rows and emp else [])


def compoff(c: Case, emp=None, day=None):
    emp, day = emp or c.emp, day or c.parts[-1]
    rows = [r for r in getattr(c.repo, "compoff_requests", list)() if norm(r["employee_id"]) == norm(emp) and str(r["work_date"]) == day and r["status"] == "pending"]
    return yes_no("compoff.decide", [{"employee": emp, "date": day}] if rows else [])


def any_request(c: Case):
    kind = c.parts[0].lower()
    emp, ref = (c.parts + ["", ""])[1:3]
    if kind.startswith("p"):
        return permission(c, emp, ref)
    if kind.startswith("c"):
        return compoff(c, emp, ref)
    return leave(c)


def month(c: Case):
    rows = [r for r in getattr(c.repo, "attendance_submissions", list)() if r["status"] == "pending" and (c.has(c.rt.actions.name(r["employee_id"])) or c.has(r["employee_id"]))]
    return yes_no("attendance.month", [{"employee": r["employee_id"], "month": f"{r['year']}-{r['month']:02d}"} for r in rows],
                  lambda i: f" {c.rt.actions.name(i['employee'])}, {i['month']}" if len(rows) > 1 else "")


def timesheet(c: Case):
    return yes_no("timesheet.decide", [{"employee": c.emp, "week": c.parts[-1]}] if c.emp else [])


def team_week(c: Case):
    """H12: the normal weeks can be approved together; whatever looks unusual is opened and decided alone."""
    normal = [ln.split(":")[0].strip() for ln in str(c.ctx.get("draft") or "").splitlines()[1:] if re.search(r": \d+(\.\d+)?h$", ln)]
    ids = {p["name"]: p["employee_id"] for p in c.repo.employees() if p.get("name")}
    return button("Approve the normal weeks", "timesheet.decide", [{"employee": ids[n], "week": c.parts[-1], "decision": "approve"} for n in normal if n in ids],
                  icon="fa-check-double", sub="One line for each person; take off any you want to look at")


# ------------------------------------------------------------------------------------------ work
def _t(t, **more):
    return {"task": t["task_id"], **more}


def late_tasks(c: Case):
    rows = c.overdue(c.project()) or c.tasks()
    return button("New dates", "task.change", [_t(t, due_date=c.today + timedelta(days=7)) for t in rows], ("due_date",), icon="fa-calendar-day", sub="A week is suggested") + \
        button("New owners", "task.change", [_t(t) for t in rows], ("employee",), icon="fa-user-pen")


def reassign(c: Case):
    rows = c.tasks()
    if not rows and c.emp:
        rows = [t for t in c.repo.all_open_tasks() if c.emp in [norm(e) for e in t.get("assignee_ids") or [t.get("assignee_id")]]
                and (not c.project() or str(t["project_id"]) == c.project())]
    if not rows and c.project():
        who = {norm(e) for e in c.people()}
        rows = [t for t in c.repo.all_open_tasks() if str(t["project_id"]) == c.project() and who & {norm(e) for e in t.get("assignee_ids") or [t.get("assignee_id")]}]
    return button("Give to someone else", "task.change", [_t(t) for t in rows], ("employee",), icon="fa-user-pen")


def reassign_or_move(c: Case):
    return reassign(c) + button("Move the date", "task.change", [_t(t, due_date=c.today + timedelta(days=7)) for t in c.tasks()], ("due_date",), icon="fa-calendar-day")


def no_date(c: Case):
    pid = c.project()
    ends = {str(p["project_id"]): p.get("end_date") for p in c.repo.projects()}
    rows = [t for t in c.repo.all_open_tasks() if not t.get("due_date") and str(t["project_id"]) == pid]
    due = min(filter(None, (ends.get(pid), c.today + timedelta(days=14)))) if rows else c.today
    return button("Set due dates", "task.change", [_t(t, due_date=max(due, c.today)) for t in rows], ("due_date",), icon="fa-calendar-plus")


def same_day(c: Case):
    rows = [t for t in c.repo.all_open_tasks() if c.emp and c.emp in [norm(e) for e in t.get("assignee_ids") or [t.get("assignee_id")]] and str(t.get("due_date")) == c.parts[-1]]
    rows.sort(key=lambda t: {"high": 0, "medium": 1}.get(str(t.get("priority")).lower(), 2))
    return button("Spread the dates", "task.change", [_t(t, due_date=t["due_date"] + timedelta(days=i // 2 + 1)) for i, t in enumerate(rows[2:])], ("due_date",),
                  icon="fa-calendar-week", sub="The two most important ones stay")


def phases(c: Case):
    return button("Change the phases", "task.change", [_t(t) for t in c.tasks()], ("phase_plan", "development", "testing", "deployment"), icon="fa-bars-progress")


def outsiders(c: Case):
    inside = {norm(r["employee_id"]) for r in getattr(c.repo, "contributors", list)() if str(r["project_id"]) == c.project()}
    who = [e for e in c.people() if norm(e) not in inside]
    if not who and c.project():
        who = sorted({e for t in c.repo.all_open_tasks() if str(t["project_id"]) == c.project() for e in t.get("assignee_ids") or [] if norm(e) not in inside})
    return button("Add to the project", "contributor.add", [{"project": c.project(), "employee": e} for e in who] if c.project() else [], icon="fa-user-plus")


def closed_project(c: Case):
    rows = [t for t in c.repo.all_open_tasks() if str(t["project_id"]) == c.project()]
    return button("Close the tasks", "task.change", [_t(t, status="Completed") for t in rows], icon="fa-check-double") + \
        button("Open the project again", "project.change", [{"project": c.project(), "status": "Active"}] if c.project() else [], icon="fa-rotate-left")


def drafted_tasks(c: Case):
    names = [re.sub(r"^\d+\.\s*", "", x).strip() for x in str(c.ctx.get("draft") or "").splitlines() if x.strip()]
    return button("Create these tasks", "task.new", [{"project": c.project(), "name": n, "due_date": c.today + timedelta(days=14)} for n in names] if c.project() else [],
                  ("name", "employee", "due_date"), icon="fa-list-check", sub="Choose who does each one; take off what you don’t want")


def project(label, *ask, icon="fa-diagram-project", **fixed):
    def make(c: Case):
        return button(label, "project.change", [{"project": p, **{k: (v(c) if callable(v) else v) for k, v in fixed.items()}} for p in c.projects()], ask, icon=icon)
    return make


# ------------------------------------------------------------------------------------------ people
def message(text: str):
    def make(c: Case):
        who = [e for e in c.people()] or ([c.emp] if c.emp else [])
        return button("Send a message", "message.send", [{"employee": e, "text": text.format(name=c.rt.actions.name(e).split()[0])} for e in who], ("text",),
                      icon="fa-paper-plane", sub="You can change the words first")
    return make


def manager(c: Case):
    above = {norm(k) for k, v in c.repo.managers().items() if v}
    who = c.people()
    who = [e for e in who if norm(e) not in above] or ([c.emp] if c.emp else who)
    return button("Choose a manager", "manager.set", [{"employee": e, "manager": c.boss(e)} for e in who], ("manager",), icon="fa-sitemap",
                  sub="The usual manager of that department is suggested")


def each(label, action, ask=(), icon="fa-pen", **fixed):
    def make(c: Case):
        who = ([c.emp] if c.emp else []) or c.people()
        return button(label, action, [{"employee": e, **fixed} for e in who], ask, icon=icon)
    return make


def accounts(label, action, *states, **fixed):
    return lambda c: button(label, action, [{"employee": e, **fixed} for e in c.accounts(*states)], icon="fa-user-lock")


def assets(c: Case):
    rows = [a for a in getattr(c.repo, "assets_all", c.repo.assets_for)() if c.has(a["asset_id"]) or str(a["asset_id"]) == c.key]
    held = [a for a in rows if a.get("employee_id")]
    return button("Mark as returned", "asset.return", [{"asset": a["asset_id"]} for a in held], icon="fa-rotate-left") + \
        button("Give to someone", "asset.assign", [{"asset": a["asset_id"]} for a in rows if not a.get("employee_id")], ("employee",), icon="fa-laptop")


def checkout(c: Case):
    """Yesterday's sessions that were never closed, or were closed by the system at midnight."""
    day = next((p for p in reversed(c.parts) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p)), (c.today - timedelta(days=1)).isoformat())
    items = []
    for e in ([c.emp] if c.emp else c.people()):
        end = c.repo.shift_book().for_employee(e).shift_end
        items.append({"employee": e, "date": day, "check_out": end})
    return button("Correct the check-out", "attendance.correct", items, ("check_out",), icon="fa-clock", sub="The end of the shift is suggested")


def shift(c: Case):
    presets = getattr(c.repo, "shift_presets", list)()
    who = ([c.emp] if c.emp else []) or c.people()
    return button("Give a shift" if not c.emp else "Change the shift", "shift.change", [{"employee": e, "preset": (presets[0]["name"] if presets and not c.emp else None)} for e in who],
                  ("preset", "start", "end"), icon="fa-business-time")


def balance(label, *ask, **fixed):
    return lambda c: button(label, "leave.balance", [{"employee": e, **fixed} for e in c.people()], ask, icon="fa-scale-balanced")


def holidays(c: Case):
    return button("Add a holiday", "holiday.add", [{"name": " "}], ("date", "name"), icon="fa-calendar-plus", sub="The dates have to come from you")


def intern(*ask, **fixed):
    return lambda c: button("Change the phase", "intern.change", [{"employee": c.emp, **fixed}] if c.emp else [], ask, icon="fa-graduation-cap")


# ------------------------------------------------------------------------------------------ the table
DOES, APPROVAL, DECIDE, FORM, TELL = "does", "approval", "decide", "form", "tell"
_own = "in the assistant on the person’s own screen"


def _(kind, make=None, page="", why=""):
    return {"kind": kind, "make": make, "page": page, "why": why}


ALERTS: Dict[str, Dict[str, Any]] = {
    # the person's own action: features/assistant/alertActions.js
    **{k: _(DOES, page="", why=_own) for k in (
        "ATT-01", "ATT-02", "A8", "A11", "A13", "H3", "H8", "H10", "H11", "H13", "K8", "K9", "K10", "K13", "K15", "PRM-01", "V8", "V9", "V11", "O1", "COMPOFF-01", "M3")},
    # drafted by the person; what their manager can do about it straight away
    "K6": _(APPROVAL, late_tasks), "K7": _(APPROVAL, why=_own), "A5": _(APPROVAL, why=_own), "A6": _(APPROVAL, why=_own),
    "A7": _(APPROVAL, checkout), "A9": _(APPROVAL, each("Correct the day", "attendance.correct", ("date", "status"))), "A12": _(APPROVAL, why=_own),
    "V6": _(APPROVAL, reassign), "S2": _(APPROVAL, shift), "M5": _(APPROVAL, permission), "S9": _(APPROVAL, assets),
    # approve, change or reject in the popup
    "LEV-01": _(DECIDE, leave), "LEV-03": _(DECIDE, leave), "V5": _(DECIDE, leave), "V7": _(DECIDE, leave), "Q3": _(DECIDE, any_request), "Q4": _(DECIDE, any_request),
    "M4": _(DECIDE, permission), "M6": _(DECIDE, permission), "O2": _(DECIDE, compoff), "A13B": _(DECIDE, month), "H9": _(DECIDE, timesheet), "H12": _(DECIDE, team_week),
    "R3": _(DECIDE, page="#/inbox", why="the requests belong to several people; each one is decided in the inbox"),
    "P13": _(DECIDE, reassign), "PRJ-01": _(DECIDE, late_tasks), "PRJ-02": _(DECIDE, reassign), "PRJ-03": _(DECIDE, reassign), "K11": _(DECIDE, no_date), "K12": _(DECIDE, same_day),
    "Z1": _(DECIDE, reassign_or_move), "P11": _(DECIDE, reassign), "P7": _(DECIDE, lambda c: phases(c) + reassign(c)), "P8": _(DECIDE, phases), "P12": _(DECIDE, outsiders),
    "T1": _(DECIDE, closed_project), "T2": _(DECIDE, lambda c: outsiders(c) + reassign(c)), "P15": _(DECIDE, drafted_tasks),
    "TS-05": _(DECIDE, message("Hi {name}, your timesheet for this week isn’t in yet. Could you submit it today?")),
    "TS-06": _(DECIDE, message("Hi {name}, your logged hours and your attendance don’t match this week. Could you have a look at your timesheet?")),
    "H4": _(DECIDE, message("Hi {name}, your logged hours are often below your attendance. Is something missing on your timesheet?")),
    "H6": _(DECIDE, message("Hi {name}, one day on your timesheet has very many hours. Could you check it and correct it if needed?")),
    "Q5": _(DECIDE, lambda c: button("Send the reason", "message.send", [{"employee": c.emp, "text": "Your request was rejected because: "}] if c.emp else [], ("text",), icon="fa-paper-plane")),
    "E5": _(DECIDE, message("Congratulations on your work anniversary, {name}! Thank you for everything you do here.")),
    # a filled-in change, then Confirm
    "S1": _(FORM, shift), "V13": _(FORM, balance("Set up leave", "casual", "sick", casual=6, sick=6)),
    "V14": _(FORM, page="#/leave-settings", why="the reset touches everyone at once; it is started on its own page"),
    "O4": _(FORM, page="#/compoff", why="the credit is given by approving the request again on the comp-off page"),
    "O5": _(FORM, holidays), "O7": _(FORM, page="#/attendance-holidays", why="one of the double entries has to be deleted, which agents never do"),
    "P2": _(FORM, project("New end date", "end_date", end_date=lambda c: c.today + timedelta(days=14))), "P4": _(FORM, project("New end date", "end_date", end_date=lambda c: c.today + timedelta(days=14))),
    "P16": _(FORM, project("New end date", "end_date")), "P9": _(FORM, project("Fill in what is missing", "manager", "end_date")), "P10": _(FORM, project("Change the status", "status")),
    "C2": _(FORM, page="#/time-projects", why="an agent never suggests an amount of money"), "C3": _(FORM, page="#/time-clients", why="getting back to a client is up to a person"),
    "C4": _(FORM, lambda c: button("Complete the client", "client.change", [{"client": x["client_id"] or x["name"]} for x in getattr(c.repo, "clients", list)() if x["name"] and c.has(x["name"])],
                                   ("email", "phone"), icon="fa-address-card")),
    "C7": _(FORM, project("Choose the client", "client")), "C5": _(FORM, page="#/time-clients", why="the summary is drafted to copy; you send it yourself"),
    "EMP-01": _(FORM, manager), "EMP-02": _(FORM, manager), "R9": _(FORM, manager), "R5": _(FORM, manager), "R4": _(FORM, manager),
    "EMP-03": _(FORM, each("Change the role", "account.role", ("role",), role="L2")), "F4": _(FORM, accounts("Unlock", "account.unlock", "locked")),
    "F5": _(FORM, lambda c: button("Switch off these accounts", "account.status", [{"employee": e, "status": "Inactive"} for e in inactive(c)], icon="fa-user-slash")),
    "F6": _(FORM, accounts("Switch off these accounts", "account.status", "active", status="Inactive")), "R7": _(FORM, each("Change roles", "account.role", ("role",))),
    "ASSET-01": _(FORM, assets), "S5": _(FORM, assets), "ONB-01": _(FORM, page="#/onboarding", why="the open steps need documents or mails that are handled on the page"),
    "I1": _(FORM, intern("phase", "start", "end")), "I2": _(FORM, intern("phase", "start", "end")), "I3": _(FORM, intern("phase", "salary")),
    "I5": _(FORM, page="#/interns", why="two records disagree; a person has to say which one is right"), "E4": _(FORM, page="#/employees", why="leftovers are deleted by hand; agents never delete"),
    "L2": _(FORM, balance("Give the days back", "add_casual", add_casual=1)), "L3": _(FORM, page="#/attendance-team", why="the portal has no “holiday” mark to set; the day is looked at by hand"),
    "FACEAUTH-01": _(FORM, page="#/faceauth-admin", why="a new photo has to be taken by the person"),
    "POL-01": _(FORM, page="#/agent-ops", why="both rules are shown side by side on the agents page"), "POL-02": _(FORM, page="#/agent-ops", why="a rule is changed on the agents page"),
    "G3": _(FORM, checkout),
    # tells or asks only
    **{k: _(TELL) for k in (
        "ATT-03", "ATT-04", "A10", "A15", "A16", "S3", "S4", "S7", "F3", "F7", "F8", "PRM-02", "LEV-02", "LEV-04", "V10", "H7", "K14", "P14", "C1", "C6", "O6", "Z2", "Z3", "D4", "D3",
        "D6", "I4", "L1", "Q6", "R6", "G2", "G4", "G5", "EOD-01", "ANL-02", "ANL-03", "DIG-01", "LRN-01", "LRN-02")},
}


def inactive(c: Case) -> List[str]:
    gone = {norm(p["employee_id"]) for p in c.repo.employees() if not p.get("active", True)}
    return [e for e in c.accounts("active") if norm(e) in gone]


def _about(rt, item: Dict[str, Any]) -> str:
    """One line of a button's form, in words."""
    if item.get("employee") and not item.get("task"):
        extra = item.get("date") or item.get("leave") or item.get("month") or item.get("week") or item.get("request")
        return rt.actions.label(item["employee"]) + (f", {extra}" if extra else "")
    if item.get("task"):
        t = next((t for t in rt.repo.all_open_tasks() if str(t["task_id"]) == str(item["task"])), {})
        due = f", due {t['due_date']:%d %b}" if t.get("due_date") else ""
        return f"{t.get('name') or item['task']} ({item['task']}){due}"
    if item.get("project"):
        return next((p["name"] for p in rt.repo.projects() if str(p["project_id"]) == str(item["project"])), str(item["project"]))
    return str(item.get("asset") or item.get("client") or item.get("key") or item.get("name") or "").strip()


def _may(rt, user, action, item, ask) -> bool:
    """A first look only, so nobody sees a button that can't work for them. The engine checks everything again."""
    eng, emp = rt.actions, item.get("employee")
    if "employee" in ask:
        emp = None  # the person it goes to, still to be chosen
    if emp and norm(emp) == norm(user["employee_id"]) and not action.own_ok:
        return False
    if eng.is_admin(user):
        return True
    if action.who == "admin" and not action.asks:
        return False
    return not emp or action.agent == "project" or eng.in_team(user["employee_id"], emp)


def offers(rt, user: Dict[str, Any], n: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The buttons for one notification and one person, from the data as it is now: nothing this person may not do, and
    nothing that was already decided. Each is one of
        {label, sub, icon, action, title, items, fields}   a change; `fields` are still to be filled in or checked
        {label, sub, icon, answer} | {label, icon, page} | {label, sub, icon, card}"""
    wf = rt.store.get_workflow(n["workflow_id"]) if n.get("workflow_id") else None
    if not wf or wf.get("drill") or n.get("audience") == "employee" or not rt.actions.is_manager(user):
        return []
    sc = rt.supervisor.scenarios.get(wf["scenario_id"])
    if getattr(sc, "critical", False):  # only for the people who were asked, not for those who were only told
        if wf["status"] != "open" or norm(user["employee_id"]) not in (wf["context"].get("told") or []):
            return []
        make = sc.offer
    else:
        make = getattr(sc, "offer", None) or (ALERTS.get(wf["scenario_id"]) or {}).get("make")
    out, off = [], rt.actions.off()
    for o in make(Case(rt, wf)) if make else []:
        if o.get("card") and off:
            continue
        if not o.get("action"):
            out.append({**o, **({"workflow_id": wf["workflow_id"]} if o.get("answer") else {})})
            continue
        a = rt.actions.actions[o["action"]]
        items = [{**f, "_title": _about(rt, f)} for f in o["items"] if _may(rt, user, a, f, o["ask"])] if not off else []
        if items:
            out.append({k: v for k, v in o.items() if k != "ask"} | {
                "items": items, "title": a.title, "workflow_id": wf["workflow_id"], "needs_admin": a.who == "admin" and not rt.actions.is_admin(user),
                "fields": [{"name": fn, "label": lb, "type": t, "required": req} for fn, lb, t, req in a.fields if fn in o["ask"]]})
    return out
