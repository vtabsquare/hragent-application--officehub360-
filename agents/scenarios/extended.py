"""Catalogue checks (04_SCENARIO_CATALOG.md) that run on the app's real data.

Registered only when the data source offers the extra reads (SupabaseReadOnlyRepo),
so demo mode, the Postgres mode and the original scenarios are untouched.

Every check is a plain rule: read, compare, tell the right person. IDs match the
catalogue. Onboarding, offboarding, employee records and interns are left out.
"""
from __future__ import annotations

import re

from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from ..core.bus import Capability
from ..core.supervisor import CORRELATION_SKIP
from ..domain.shift import shift_duration_minutes
from ..learning.adapters import adapter_for
from .catalog import PatternScenario, _delivery, _names

Case = Dict[str, Any]
CLOSED_PROJECT = ("completed", "closed", "cancelled", "canceled")
DEAD_LEAVE = ("rejected", "canceled", "cancelled")


# ====================================================================== facts
class Env:
    """The facts one check run needs, read once and reused."""

    def __init__(self, sup, day: date, now: datetime):
        self.sup, self.rt, self.repo = sup, sup.rt, sup.rt.repo
        self.day, self.now, self.tz = day, now, sup.rt.settings.tz
        self.people = {e["employee_id"]: e for e in self.repo.employees()}
        acl = self.repo.access_levels()
        self.level = {e: (acl.get(e) or {}).get("level", "L1") for e in self.people}
        self.active = {e for e, p in self.people.items()
                       if p.get("active") and (acl.get(e) or {}).get("status", "active") in ("active", "", None)
                       and self.level[e] != "L5"}
        self.book = self.repo.shift_book()
        self.holidays = {h["date"]: h["name"] for h in self.repo.holidays()}
        self._cache: Dict[str, Any] = {}

    def once(self, key: str, fn: Callable[[], Any]) -> Any:
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def name(self, emp: Optional[str]) -> str:
        return (self.people.get(emp) or {}).get("name") or str(emp or "-")

    def manager_of(self, emp: str) -> Optional[str]:
        return next((m for m in self.repo.managers().get(emp, []) if m != emp), None)

    def works_on(self, emp: str, d: date) -> bool:
        return d not in self.holidays and self.book.for_employee(emp).is_working_day(d)

    def previous_working_day(self) -> date:
        d = self.day - timedelta(days=1)
        while d.weekday() == 6 or d in self.holidays:
            d -= timedelta(days=1)
        return d

    def leaves(self) -> List[Dict[str, Any]]:
        return self.once("leaves", self.repo.all_leaves)

    def on_leave(self, d: date, full_day_only: bool = False) -> set:
        return {x["employee_id"] for x in self.leaves()
                if x["status"] == "approved" and x["start_date"] <= d <= x["end_date"]
                and not (full_day_only and "half" in str(x["day_duration"]).lower())}

    def tasks(self) -> List[Dict[str, Any]]:
        return self.once("tasks", lambda: _numbered(self.repo.all_tasks()))

    def open_tasks(self) -> List[Dict[str, Any]]:
        return self.once("open_tasks", lambda: _numbered(self.repo.all_open_tasks()))

    def projects(self) -> List[Dict[str, Any]]:
        return self.once("projects", self.repo.projects)

    def live_projects(self) -> List[Dict[str, Any]]:
        return [p for p in self.projects() if p["status"] not in CLOSED_PROJECT]

    def project_name(self, pid: str) -> str:
        return next((p["name"] for p in self.projects() if p["project_id"] == pid), pid)

    def contributors(self) -> Dict[str, set]:
        def build():
            out: Dict[str, set] = {}
            for c in self.repo.contributors():
                out.setdefault(c["project_id"], set()).add(c["employee_id"])
            return out
        return self.once("contributors", build)

    def attendance(self, days: int) -> List[Dict[str, Any]]:
        return self.once(f"att{days}", lambda: self.repo.attendance_history(None, days, self.day))

    def attended(self, days: int) -> Dict[tuple, float]:
        """(employee, date) -> hours between check-in and check-out."""
        out = {}
        for r in self.attendance(days):
            cin, cout = r.get("checkin_at"), r.get("checkout_at")
            if cin and cout and cout > cin:
                out[(r["employee_id"], r["date"])] = round((cout - cin).total_seconds() / 3600, 1)
        return out

    def logged(self, start: date, end: date) -> Dict[tuple, float]:
        out: Dict[tuple, float] = {}
        for r in self.repo.timesheets(start, end):
            key = (r["employee_id"], r["date"])
            out[key] = round(out.get(key, 0.0) + r["hours"], 2)
        return out

    def shift_hours(self, emp: str) -> Optional[float]:
        s = self.book.for_employee(emp)
        mins = shift_duration_minutes(s.shift_start, s.shift_end)
        return round(mins / 60, 2) if mins else None


def _numbered(tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every alert names a task with its number: "TASK042 Payroll export"."""
    return [{**t, "name": " ".join(str(x) for x in (t.get("task_id"), t.get("name")) if x)}
            if t.get("task_id") and str(t.get("name") or "") != str(t["task_id"]) else t for t in tasks]


def _iso(v: Any) -> Optional[datetime]:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _d(v: Optional[date]) -> str:
    return v.strftime("%d %b %Y") if v else "-"


def _list(items: List[str], limit: int = 6) -> str:
    return "; ".join(items[:limit]) + (f" (+{len(items) - limit} more)" if len(items) > limit else "")


def _case(key: str, title: str, body: str, facts: Optional[List[tuple]] = None, *, emp: Optional[str] = None,
          label: Optional[str] = None, manager: Optional[str] = None) -> Case:
    return {"key": key, "employee_id": emp,
            "context": {"title": title, "body": body, "employee_name": label, "manager_id": manager,
                        "facts": [{"label": k, "value": str(v)} for k, v in (facts or [])]}}


def _personal(env: Env, emp: str, key: str, title: str, body: str, facts=None) -> Case:
    c = _case(key, title, body, facts, emp=emp, label=env.name(emp))
    c["context"]["employee_id"] = emp
    return c


def _rollup(env: Env, key: str, title: str, body: str, items: List[str], label: str) -> List[Case]:
    if not items:
        return []
    c = _case(key, title.format(n=len(items)), body, [("Items", _list(items, 10))], label=label)
    c["context"]["items"] = list(items)[:300]  # so the follow-up can check item by item
    c["context"]["metrics"] = {"items": len(items)}
    return [c]


# ================================================================= attendance
def late_today(env: Env, cfg) -> List[Case]:
    day, out = env.day, []
    perms = {p["employee_id"] for p in env.repo.permissions_on(day) if p["status"] != "rejected"}
    leave = env.on_leave(day)
    for emp, snap in env.repo.attendance_on(day).items():
        cin = snap.get("checkin_at")
        if (emp not in env.active or not cin or snap.get("manual") or emp in perms or emp in leave
                or not env.works_on(emp, day)):
            continue
        shift = env.book.for_employee(emp)
        mins = int((cin - shift.start_at(day, env.tz)).total_seconds() // 60)
        if int(shift.grace_minutes) < mins <= 240:
            out.append(_personal(env, emp, f"{emp}:{day}", "You checked in late today - what happened?",
                                 f"You checked in {mins} minutes after your {shift.shift_start} shift started. "
                                 f"A short reason keeps the record fair.", [("Checked in", cin.strftime("%H:%M")),
                                                                            ("Date", _d(day))]))
    return out


def left_early(env: Env, cfg) -> List[Case]:
    day, out = env.previous_working_day(), []
    excused = env.on_leave(day) | {p["employee_id"] for p in env.repo.permissions_on(day) if p["status"] != "rejected"}
    for emp, snap in env.repo.attendance_on(day).items():
        cout = snap.get("checkout_at")
        if (emp not in env.active or not cout or snap.get("active") or snap.get("manual") or emp in excused
                or not env.works_on(emp, day)):
            continue
        shift = env.book.for_employee(emp)
        early = int((shift.end_at(day, env.tz) - cout).total_seconds() // 60)
        if early >= int(cfg["early_minutes"]):
            out.append(_personal(env, emp, f"{emp}:{day}", f"You left early on {_d(day)} - what happened?",
                                 f"Your check-out was {early} minutes before your {shift.shift_end} shift end, with no "
                                 f"leave or permission on record.", [("Checked out", cout.strftime("%H:%M"))]))
    return out


def worked_day_off(env: Env, cfg) -> List[Case]:
    claimed = {(r["employee_id"], r["work_date"]) for r in env.repo.compoff_requests() if r["status"] not in DEAD_LEAVE}
    out = []
    for (emp, d), hours in env.attended(8).items():
        if emp not in env.active or d == env.day or env.works_on(emp, d) or hours < float(cfg["min_hours"]):
            continue
        if (emp, d) not in claimed:
            why = env.holidays.get(d) or d.strftime("%A")
            out.append(_personal(env, emp, f"{emp}:{d}", "You worked on a day off - claim comp-off?",
                                 f"You worked {hours} hours on {_d(d)} ({why}) and there is no comp-off request for it.",
                                 [("Date", _d(d)), ("Hours", hours)]))
    return out


def present_on_leave(env: Env, cfg) -> List[Case]:
    leave = env.on_leave(env.day, full_day_only=True)
    return [_personal(env, emp, f"{emp}:{env.day}", f"{env.name(emp)} checked in while on approved leave",
                      "There is both a check-in and an approved full-day leave today. Either the leave should be "
                      "cancelled or the check-in is a mistake.", [("Date", _d(env.day))])
            for emp, s in env.repo.attendance_on(env.day).items() if emp in leave and s.get("checkin_at")]


def absent_no_request(env: Env, cfg) -> List[Case]:
    day = env.previous_working_day()
    att = env.repo.attendance_on(day)
    if not att:
        return []  # nobody at all has a record: a data problem, not an absence
    asked = {x["employee_id"] for x in env.leaves()
             if x["status"] not in DEAD_LEAVE and x["start_date"] <= day <= x["end_date"]}
    asked |= {p["employee_id"] for p in env.repo.permissions_on(day) if p["status"] != "rejected"}
    return [_personal(env, emp, f"{emp}:{day}", f"No attendance on {_d(day)} - apply for leave?",
                      f"There is no check-in and no leave request for {_d(day)}. If you were away, please apply for "
                      f"leave; if you worked, ask for an attendance correction.", [("Date", _d(day))])
            for emp in sorted(env.active) if env.works_on(emp, day) and emp not in att and emp not in asked]


def month_end_gaps(env: Env, cfg) -> List[Case]:
    if env.day.day < int(cfg["from_day_of_month"]):
        return []
    gaps: Dict[str, List[str]] = {}
    for r in env.attendance(env.day.day):
        if (r["date"] < env.day and r.get("checkin_at") and not r.get("checkout_at") and not r.get("manual")
                and r["employee_id"] in env.active):
            gaps.setdefault(r["employee_id"], []).append(r["date"].strftime("%d %b"))
    return [_personal(env, emp, f"{emp}:{env.day:%Y-%m}", f"{len(days)} day(s) to fix before month end",
                      "These days have a check-in but no check-out. Please get them corrected before submitting.",
                      [("Days", _list(days, 12))]) for emp, days in sorted(gaps.items())]


def sustained_overtime(env: Env, cfg) -> List[Case]:
    monday = env.day - timedelta(days=env.day.weekday())
    weeks = int(cfg["weeks"])
    hours: Dict[str, List[float]] = {}
    for (emp, d), h in env.attended(7 * weeks + 7).items():
        idx = (monday - d).days - 1
        if 0 <= idx < 7 * weeks:
            hours.setdefault(emp, [0.0] * weeks)[idx // 7] += h
    return [_personal(env, emp, emp, f"{env.name(emp)} has had long weeks lately",
                      f"More than {cfg['weekly_hours']} attended hours in each of the last {weeks} weeks. A check-in "
                      f"about workload may help. This is a support prompt, not a performance measure.",
                      [("Weekly hours", ", ".join(f"{w:.0f}" for w in reversed(ws)))])
            for emp, ws in sorted(hours.items()) if emp in env.active and min(ws) > float(cfg["weekly_hours"])]


def no_shift(env: Env, cfg) -> List[Case]:
    have = {r["employee_id"] for r in env.repo.shift_assignments()}
    return _rollup(env, "no-shift", "{n} active employee(s) have no shift assigned",
                   "The default 09:00-18:00 Monday to Saturday shift is applied to them silently, including for lateness.",
                   [f"{env.name(e)} ({e})" for e in sorted(env.active - have)], "Shifts")


def shift_changed(env: Env, cfg) -> List[Case]:
    since = env.now - timedelta(hours=24)
    out = []
    for r in env.repo.shift_assignments():
        emp, when = r["employee_id"], r["updated_at"]
        if emp in env.active and when and when >= since:
            s = env.book.for_employee(emp)
            out.append(_personal(env, emp, f"{emp}:{when:%Y%m%d%H%M}", "Your shift settings were updated",
                                 f"Your shift is now {s.shift_start} to {s.shift_end} with {s.grace_minutes} minutes' "
                                 f"grace. Lateness is counted against this.", [("Work week", s.work_week)]))
    return out


# ============================================================ login security
def failed_logins(env: Env, cfg) -> List[Case]:
    rows = [a for a in env.repo.accounts() if a["attempts"] >= int(cfg["min_attempts"]) or a["status"] == "locked"]
    return _rollup(env, "failed-logins", "{n} account(s) with repeated failed sign-ins",
                   "Check with the person that it was them, then unlock or reset the password.",
                   [f"{env.name(a['employee_id'])}: {a['attempts']} failed, {a['status']}" for a in rows], "Sign-in security")


def inactive_with_login(env: Env, cfg) -> List[Case]:
    rows = [a for a in env.repo.accounts() if a["status"] == "active"
            and a["employee_id"] in env.people and not env.people[a["employee_id"]].get("active")]
    return _rollup(env, "inactive-login", "{n} inactive employee(s) can still sign in",
                   "Their employee record is inactive but the login account is still enabled.",
                   [f"{env.name(a['employee_id'])} ({a['employee_id']})" for a in rows], "Sign-in security")


def unused_accounts(env: Env, cfg) -> List[Case]:
    cutoff = env.now - timedelta(days=int(cfg["idle_days"]))
    rows = [a for a in env.repo.accounts() if a["status"] == "active" and a["last_login"] and a["last_login"] < cutoff]
    return _rollup(env, "unused", "{n} enabled account(s) not used recently",
                   f"No sign-in for {cfg['idle_days']} days or more. Disable the ones no longer needed.",
                   [f"{env.name(a['employee_id'])}: last {_d(a['last_login'].date())}" for a in rows], "Sign-in security")


# ====================================================================== tasks
def _by_assignee(env: Env, tasks: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for t in tasks:
        for emp in t["assignee_ids"]:
            if emp in env.active:
                out.setdefault(emp, []).append(t)
    return out


def overdue_reason(env: Env, cfg) -> List[Case]:
    late = [t for t in env.open_tasks() if t["due_date"] and t["due_date"] < env.day]
    return [_personal(env, emp, emp, f"{len(ts)} task(s) overdue - what is holding them up?",
                      "Pick the closest reason. Your manager sees it, so help can be arranged.",
                      [("Tasks", _list([f"{t['name']} (due {_d(t['due_date'])})" for t in ts], 4))])
            for emp, ts in sorted(_by_assignee(env, late).items())]


def done_without_time(env: Env, cfg) -> List[Case]:
    since = env.now - timedelta(days=int(cfg["days"]))
    logged = env.repo.timesheet_task_ids()
    trackers = {r["employee_id"] for r in env.repo.timesheets(env.day - timedelta(days=30), env.day)}
    done = [t for t in env.tasks() if t["status"] == "completed" and t["updated_at"] and t["updated_at"] >= since
            and t["task_id"] not in logged]
    return [_personal(env, emp, f"{emp}:{env.day}", f"{len(ts)} finished task(s) have no time logged",
                      "If you spent time on them, add it so the project hours are right.",
                      [("Tasks", _list([str(t["name"]) for t in ts], 5))])
            for emp, ts in sorted(_by_assignee(env, done).items()) if emp in trackers]


def stale_tasks(env: Env, cfg) -> List[Case]:
    days = int(cfg["idle_days"])
    cutoff = env.now - timedelta(days=days)
    recent = {r["task_id"] for r in env.repo.timesheets(env.day - timedelta(days=days), env.day)}
    idle = [t for t in env.open_tasks() if t["status"] == "in progress" and t["task_id"] not in recent
            and t["updated_at"] and t["updated_at"] < cutoff]
    return [_personal(env, emp, emp, f"{len(ts)} task(s) in progress with no recent activity",
                      f"Nothing has been logged or changed for {days} days. Update the status if they are finished, "
                      f"paused or blocked.", [("Tasks", _list([str(t["name"]) for t in ts], 5))])
            for emp, ts in sorted(_by_assignee(env, idle).items())]


def tasks_without_dates(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.live_projects():
        missing = [t for t in env.open_tasks() if t["project_id"] == p["project_id"] and not t["due_date"]]
        if missing:
            out.append(_case(p["project_id"], f"{p['name']}: {len(missing)} open task(s) have no due date",
                             "Tasks without a due date can never be reported as late.",
                             [("Tasks", _list([str(t["name"]) for t in missing]))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def deadline_pileup(env: Env, cfg) -> List[Case]:
    soon = [t for t in env.open_tasks() if t["due_date"] and env.day <= t["due_date"] <= env.day + timedelta(days=7)]
    out = []
    for emp, ts in sorted(_by_assignee(env, soon).items()):
        by_day: Dict[date, int] = {}
        for t in ts:
            by_day[t["due_date"]] = by_day.get(t["due_date"], 0) + 1
        for d, n in sorted(by_day.items()):
            if n >= int(cfg["min_tasks"]):
                out.append(_personal(env, emp, f"{emp}:{d}", f"{env.name(emp)} has {n} tasks due on {_d(d)}",
                                     "Consider moving some dates or sharing the work.", [("Date", _d(d)), ("Tasks", n)]))
    return out


# ================================================================= timesheets
def unlogged_hours(env: Env, cfg) -> List[Case]:
    day = env.previous_working_day()
    logged = env.logged(day, day)
    out = []
    for (emp, d), hours in env.attended((env.day - day).days + 1).items():
        if d != day or emp not in env.active or hours < float(cfg["min_attended"]):
            continue
        got = logged.get((emp, d), 0.0)
        if hours - got >= float(cfg["min_gap_hours"]):
            c = _personal(env, emp, f"{emp}:{day}", f"{hours - got:.1f} hours not logged on {_d(day)}",
                          f"You attended {hours} hours and logged {got:g}. What was the rest of the time spent on?",
                          [("Attended", f"{hours}h"), ("Logged", f"{got:g}h")])
            c["context"]["metrics"] = {"gap_hours": round(hours - got, 2), "attended": hours, "logged": got,
                                       "weekday": day.strftime("%a")}
            out.append(c)
    return out


def _short_days(env: Env, span: int, gap: float) -> Dict[str, List[date]]:
    start = env.day - timedelta(days=span)
    logged = env.logged(start, env.day)
    out: Dict[str, List[date]] = {}
    for (emp, d), hours in env.attended(span + 1).items():
        if emp in env.active and start <= d < env.day and hours >= 4 and hours - logged.get((emp, d), 0.0) >= gap:
            out.setdefault(emp, []).append(d)
    return out


def short_logging_pattern(env: Env, cfg) -> List[Case]:
    return [_personal(env, emp, emp, f"{env.name(emp)} often logs fewer hours than attended",
                      f"{len(days)} days in the last two weeks had {cfg['min_gap_hours']}+ hours not logged. They may "
                      f"be in meetings or support work that has no task.",
                      [("Days", _list([d.strftime("%d %b") for d in sorted(days)], 10))])
            for emp, days in sorted(_short_days(env, 14, float(cfg["min_gap_hours"])).items())
            if len(days) >= int(cfg["min_days"])]


def implausible_hours(env: Env, cfg) -> List[Case]:
    out = []
    for (emp, d), h in sorted(env.logged(env.day - timedelta(days=7), env.day).items()):
        if h > float(cfg["max_hours"]):
            c = _personal(env, emp, f"{emp}:{d}", f"{env.name(emp)} logged {h:g} hours on {_d(d)}",
                          "That is more than a working day usually holds. A timer may have been left running.",
                          [("Date", _d(d)), ("Logged", f"{h:g}h")])
            c["context"].update(over_days=[d.isoformat()], metrics={"max_logged": h, "weekday": d.strftime("%a")})
            out.append(c)
    return out


def logged_over_shift(env: Env, cfg) -> List[Case]:
    """H13: more hours logged than this person's own shift length (EMP015: a 10-hour shift, 12.5 logged).
    One case per person per week, listing the days. H6 keeps the fixed 14-hour rule for leads."""
    tol, start = float(cfg["tolerance_hours"]), env.day - timedelta(days=int(cfg["days"]))
    # permission time made up on a day is extra time that day, as the Attendance Monitor's expected checkout counts it
    makeup: Dict[tuple, float] = {}
    try:
        for p in env.repo.all_permissions():
            if p.get("makeup_date") and str(p.get("mode") or "none") not in ("", "none"):
                k = (p["employee_id"], p["makeup_date"])
                makeup[k] = makeup.get(k, 0.0) + float(p.get("makeup_hours") or 0)
    except Exception:  # a repository without permissions: plain shift length
        makeup = {}
    over: Dict[str, List[tuple]] = {}
    for (emp, d), h in sorted(env.logged(start, env.day).items()):
        if emp not in env.active or not env.works_on(emp, d):
            continue
        sh = env.shift_hours(emp)
        if sh and h > sh + makeup.get((emp, d), 0.0) + tol:
            over.setdefault(emp, []).append((d, h))
    if not over:
        return []
    longest: Dict[tuple, float] = {}
    for r in env.repo.timesheets(start, env.day):
        k = (r["employee_id"], r["date"])
        longest[k] = max(longest.get(k, 0.0), float(r["hours"] or 0))
    wk = f"{env.day.isocalendar()[0]}W{env.day.isocalendar()[1]:02d}"
    out = []
    for emp, days in sorted(over.items()):
        shift = env.book.for_employee(emp)
        sh = env.shift_hours(emp)
        worst_d, worst_h = max(days, key=lambda x: x[1])
        c = _personal(env, emp, f"{emp}:{wk}",
                      f"Your shift is {sh:g} hours, but {len(days)} day(s) show more",
                      f"Your shift is {sh:g} hours ({shift.shift_start} to {shift.shift_end}), and {len(days)} day(s) "
                      f"recently show more time logged. Please check and correct them.",
                      [("Days", _list([f"{d.strftime('%a %d %b')}: {h:g}h" for d, h in days], 7)),
                       ("Shift", f"{sh:g}h")])
        c["context"]["over_days"] = [d.isoformat() for d, _ in days]
        c["context"]["metrics"] = {
            "shift_hours": sh, "max_logged": worst_h, "days_over": len(days), "excess_hours": round(worst_h - sh, 2),
            "weekday": worst_d.strftime("%a"),
            "long_single_entry": any(longest.get((emp, d), 0) >= 0.8 * sh for d, _ in days)}
        out.append(c)
    return out


def timer_past_shift_end(env: Env, cfg) -> List[Case]:
    """K15: a task timer still running after shift end.

    The backend keeps running task timers in a local file, not in Supabase. The agents never read that
    file directly: they read it through the application's read-only feed (backend/agents_feed.py, 11 plan
    E3), which is off unless AGENTS_APP_FEED_URL and the token are set. Without it this reports nothing
    and the Operations Room says why."""
    from .coverage import running_timer_past_shift

    return running_timer_past_shift(env, cfg)


def copied_hours(env: Env, cfg) -> List[Case]:
    need = int(cfg["same_days"])
    per: Dict[str, List[tuple]] = {}
    for (emp, d), h in env.logged(env.day - timedelta(days=21), env.day).items():
        if h > 0:
            per.setdefault(emp, []).append((d, h))
    out = []
    for emp, rows in sorted(per.items()):
        run, last = 0, None
        for d, h in sorted(rows):
            run, last = (run + 1 if h == last else 1), h
            if run >= need and emp in env.active:
                out.append(_personal(env, emp, emp, f"{env.name(emp)}: identical hours on {need} days running",
                                     f"Exactly {h:g} hours each day. It may be normal, or entries copied forward.",
                                     [("Hours", f"{h:g}h"), ("Latest", _d(d))]))
                break
    return out


def hours_on_leave(env: Env, cfg) -> List[Case]:
    out = []
    for (emp, d), h in sorted(env.logged(env.day - timedelta(days=7), env.day).items()):
        if h > 0 and emp in env.active and emp in env.on_leave(d, full_day_only=True):
            out.append(_personal(env, emp, f"{emp}:{d}", f"Time logged on your leave day, {_d(d)}",
                                 f"{h:g} hours are logged on a day you had approved leave. Please correct the entry "
                                 f"or the leave.", [("Date", _d(d))]))
    return out


# =================================================================== projects
def past_end_date(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.live_projects():
        if p["end_date"] and p["end_date"] < env.day:
            open_n = sum(1 for t in env.open_tasks() if t["project_id"] == p["project_id"])
            c = _case(p["project_id"], f"{p['name']} is {(env.day - p['end_date']).days} days past its end date",
                      "The project is still open. What is the reason for the delay, and what is the new date?",
                      [("End date", _d(p["end_date"])), ("Open tasks", open_n), ("Manager", p["manager_name"] or "-")],
                      label=p["name"], manager=p["manager_id"])
            c["ask_who"] = [p["manager_id"]] if p["manager_id"] else []
            out.append(c)
    return out


def finish_forecast(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.live_projects():
        end = p["end_date"]
        open_n = sum(1 for t in env.open_tasks() if t["project_id"] == p["project_id"])
        if not end or end < env.day or not open_n:
            continue
        pace = env.repo.task_velocity(p["project_id"], 4, env.day)["per_week"]
        finish = env.day + timedelta(weeks=open_n / pace) if pace else None
        if finish and finish <= end:
            continue
        if not finish and (end - env.day).days > 30:
            continue
        when = f"around {_d(finish)}" if finish else "unknown - nothing was closed in the last 4 weeks"
        out.append(_case(p["project_id"], f"{p['name']} is likely to miss {_d(end)}",
                         f"{open_n} task(s) are open and about {pace:g} are closed a week.",
                         [("Likely finish", when), ("End date", _d(end))], label=p["name"], manager=p["manager_id"]))
    return out


def project_setup_gaps(env: Env, cfg) -> List[Case]:
    items = []
    for p in env.live_projects():
        gaps = [g for g, bad in (("manager", not p["manager_id"]), ("end date", not p["end_date"]),
                                 ("contributors", not env.contributors().get(p["project_id"])),
                                 ("tasks", not any(t["project_id"] == p["project_id"] for t in env.tasks()))) if bad]
        if gaps:
            items.append(f"{p['name']}: no {', '.join(gaps)}")
    return _rollup(env, "setup", "{n} active project(s) are missing basics",
                   "Without these the agents cannot warn about deadlines or know whom to ask.", items, "Projects")


def project_no_time(env: Env, cfg) -> List[Case]:
    days = int(cfg["idle_days"])
    used = {r["project_id"] for r in env.repo.timesheets(env.day - timedelta(days=days), env.day) if r["hours"] > 0}
    return [_case(p["project_id"], f"No time logged on {p['name']} for {days} days",
                  "If work has stopped, change the project status; if not, hours are going unrecorded.",
                  [("Status", p["status"])], label=p["name"], manager=p["manager_id"])
            for p in env.live_projects() if p["project_id"] not in used
            and (not p["start_date"] or (env.day - p["start_date"]).days >= days)]


def contributor_unavailable(env: Env, cfg) -> List[Case]:
    out = []
    ahead = [env.day + timedelta(days=i) for i in range(14)]
    away = {d: env.on_leave(d, full_day_only=True) for d in ahead}
    for p in env.live_projects():
        issues = []
        for emp in sorted(env.contributors().get(p["project_id"], ())):
            n = sum(1 for d in ahead if emp in away[d])
            if emp in env.people and emp not in env.active:
                issues.append(f"{env.name(emp)} is inactive")
            elif n >= int(cfg["min_leave_days"]):
                issues.append(f"{env.name(emp)} is on leave {n} of the next 14 days")
        if issues:
            out.append(_case(p["project_id"], f"{p['name']}: {len(issues)} contributor(s) unavailable",
                             "Check that their work is covered.", [("Who", _list(issues))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def outsider_time(env: Env, cfg) -> List[Case]:
    seen: Dict[str, Dict[str, float]] = {}
    for r in env.repo.timesheets(env.day - timedelta(days=7), env.day):
        seen.setdefault(r["project_id"], {}).setdefault(r["employee_id"], 0.0)
        seen[r["project_id"]][r["employee_id"]] += r["hours"]
    out = []
    for p in env.live_projects():
        team = env.contributors().get(p["project_id"])
        if not team:
            continue
        extra = {e: h for e, h in seen.get(p["project_id"], {}).items() if e not in team and e != p["manager_id"] and h}
        if extra:
            out.append(_case(p["project_id"], f"{p['name']}: time logged by people not on the project",
                             "Add them as contributors, or correct the entries.",
                             [("Who", _list([f"{env.name(e)} {h:.1f}h" for e, h in sorted(extra.items())]))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def weekly_status(env: Env, cfg) -> List[Case]:
    since = env.now - timedelta(days=7)
    sheets = env.repo.timesheets(env.day - timedelta(days=7), env.day)
    out = []
    for p in env.live_projects():
        pid = p["project_id"]
        mine = [t for t in env.tasks() if t["project_id"] == pid]
        closed = sum(1 for t in mine if t["status"] == "completed" and t["updated_at"] and t["updated_at"] >= since)
        open_tasks = [t for t in env.open_tasks() if t["project_id"] == pid]
        overdue = sum(1 for t in open_tasks if t["due_date"] and t["due_date"] < env.day)
        hours = sum(r["hours"] for r in sheets if r["project_id"] == pid)
        if closed or hours or open_tasks:
            out.append(_case(pid, f"{p['name']}: weekly status", "Drafted from tasks and logged hours.",
                             [("Closed this week", closed), ("Hours logged", f"{hours:.1f}"),
                              ("Open", len(open_tasks)), ("Overdue", overdue), ("End date", _d(p["end_date"]))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def holiday_near_deadline(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.live_projects():
        end = p["end_date"]
        if not end or not env.day <= end <= env.day + timedelta(days=21):
            continue
        near = [f"{name} ({_d(d)})" for d, name in sorted(env.holidays.items()) if max(env.day, end - timedelta(days=7)) <= d <= end]
        if near:
            out.append(_case(f"{p['project_id']}:{end}", f"Holiday in {p['name']}'s final week",
                             "There are fewer working days than the calendar suggests.",
                             [("Holiday", _list(near)), ("End date", _d(end))], label=p["name"], manager=p["manager_id"]))
    return out


# ============================================================= clients/billing
def missing_rates(env: Env, cfg) -> List[Case]:
    per: Dict[str, int] = {}
    live = {p["project_id"] for p in env.live_projects()}
    for c in env.repo.contributors():
        if c["billing"] == "billable" and c["rate"] <= 0 and c["project_id"] in live:
            per[c["project_id"]] = per.get(c["project_id"], 0) + 1
    return _rollup(env, "rates", "{n} billable project(s) have contributors with no hourly rate",
                   "Cost against estimate cannot be calculated until rates are filled in.",
                   [f"{env.project_name(pid)}: {n} person(s)" for pid, n in sorted(per.items())], "Billing")


def idle_clients(env: Env, cfg) -> List[Case]:
    active = {p["client"].lower() for p in env.live_projects() if p["client"]}
    return _rollup(env, "idle-clients", "{n} client(s) with no active project",
                   "Follow up, or archive the record.",
                   [c["name"] or c["client_id"] for c in env.repo.clients()
                    if c["name"].lower() not in active and c["company"].lower() not in active], "Clients")


def client_record_problems(env: Env, cfg) -> List[Case]:
    rows = env.repo.clients()
    items = []
    for field, label in (("name", "name"), ("email", "email")):
        seen: Dict[str, List[str]] = {}
        for c in rows:
            if c[field]:
                seen.setdefault(c[field].lower(), []).append(c["client_id"])
        items += [f"same {label}: {', '.join(ids)}" for ids in seen.values() if len(ids) > 1]
    items += [f"{c['client_id']}: no email or phone" for c in rows if not c["email"] and not c["phone"]]
    return _rollup(env, "client-records", "{n} client record problem(s)", "Duplicates or missing contact details.",
                   items, "Clients")


# ====================================================================== leave
def overlapping_leave(env: Env, cfg) -> List[Case]:
    live: Dict[str, List[Dict[str, Any]]] = {}
    for x in env.leaves():
        if x["status"] not in DEAD_LEAVE and x["end_date"] >= env.day - timedelta(days=7):
            live.setdefault(x["employee_id"], []).append(x)
    out = []
    for emp, rows in sorted(live.items()):
        rows.sort(key=lambda x: x["start_date"])
        for a, b in zip(rows, rows[1:]):
            both_half = "half" in str(a["day_duration"]).lower() and "half" in str(b["day_duration"]).lower()
            if b["start_date"] <= a["end_date"] and not both_half:
                out.append(_personal(env, emp, f"{emp}:{a['leave_id']}:{b['leave_id']}",
                                     f"{env.name(emp)} has two leave requests for the same dates",
                                     "One of them should be cancelled so the balance is not charged twice.",
                                     [("Requests", f"{a['leave_id']} and {b['leave_id']}"), ("From", _d(b["start_date"]))]))
    return out


def leave_cover(env: Env, cfg) -> List[Case]:
    out = []
    for x in env.leaves():
        emp = x["employee_id"]
        if x["status"] in DEAD_LEAVE or emp not in env.active or not env.day < x["start_date"] <= env.day + timedelta(days=7):
            continue
        due = [t for t in env.open_tasks() if emp in t["assignee_ids"] and t["due_date"]
               and x["start_date"] <= t["due_date"] <= x["end_date"]]
        if due:
            out.append(_personal(env, emp, f"{emp}:{x['leave_id']}", "Who covers your tasks during your leave?",
                                 f"{len(due)} task(s) fall due between {_d(x['start_date'])} and {_d(x['end_date'])}.",
                                 [("Tasks", _list([str(t["name"]) for t in due], 4))]))
    return out


def unused_balance(env: Env, cfg) -> List[Case]:
    if env.day.month not in (5, 6):
        return []
    out = []
    for b in env.repo.balances():
        left = (b["cl"] or 0) + (b["sl"] or 0)
        if b["employee_id"] in env.active and left >= float(cfg["min_days"]):
            out.append(_personal(env, b["employee_id"], f"{b['employee_id']}:{env.day.year}",
                                 f"You have {left:g} leave day(s) before the 30 June reset",
                                 "Plan them with your manager if you intend to use them.",
                                 [("Casual", b["cl"]), ("Sick", b["sl"])]))
    return out


def no_balance_setup(env: Env, cfg) -> List[Case]:
    rows = {b["employee_id"]: b for b in env.repo.balances()}
    return _rollup(env, "balances", "{n} active employee(s) have no leave allocation set up",
                   "They have no balance record or no allocation type, so leave limits cannot be checked.",
                   [f"{env.name(e)} ({e})" for e in sorted(env.active)
                    if e not in rows or not rows[e]["allocation_type"]], "Leave setup")


# ======================================================== permission, comp-off
def makeup_overdue(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.repo.all_permissions():
        emp = p["employee_id"]
        if p["status"] != "approved" or p["compensated"] or p["mode"] in ("", "none") or emp not in env.active:
            continue
        due = p["makeup_date"] or p["date"] + timedelta(days=7 if p["mode"] == "week" else 0)
        if env.day - timedelta(days=30) <= due < env.day:
            out.append(_personal(env, emp, f"{emp}:{p['code']}", f"{env.name(emp)}: permission time not made up",
                                 f"The permission on {_d(p['date'])} was to be made up by {_d(due)} and is not marked done.",
                                 [("Permission", f"{p['start_time']} - {p['end_time']}"), ("Hours", p["makeup_hours"] or "-")]))
    return out


def permission_pending(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.repo.permissions_on(env.day):
        if p["status"] != "pending" or not p["start_time"]:
            continue
        hh, mm = (int(x) for x in p["start_time"].split(":"))
        start = datetime(env.day.year, env.day.month, env.day.day, hh, mm, tzinfo=env.tz)
        if start - env.now <= timedelta(hours=2):
            out.append(_personal(env, p["employee_id"], f"{p['employee_id']}:{p['code']}",
                                 f"Permission for {env.name(p['employee_id'])} still pending",
                                 "It starts soon or has already started. Please approve or reject it.",
                                 [("Time", f"{p['start_time']} - {p['end_time']}")]))
    return out


def permission_for_others(env: Env, cfg) -> List[Case]:
    return [_personal(env, p["employee_id"], f"{p['employee_id']}:{p['code']}", "A permission was raised in your name",
                      f"{env.name(p['applied_by'])} applied it for you for {_d(p['date'])}. Tell HR if you did not "
                      f"expect it.", [("Time", f"{p['start_time']} - {p['end_time']}")])
            for p in env.repo.all_permissions()
            if p["for_others"] and p["applied_by"] and p["applied_by"] != p["employee_id"] and p["date"] >= env.day]


def compoff_without_attendance(env: Env, cfg) -> List[Case]:
    out = []
    for r in env.repo.compoff_requests():
        emp, d = r["employee_id"], r["work_date"]
        if r["status"] == "pending" and d and d <= env.day and not env.repo.attendance_on(d).get(emp):
            out.append(_personal(env, emp, f"{emp}:{d}", f"Comp-off claim with no attendance on {_d(d)}",
                                 f"{env.name(emp)} claims comp-off for a day with no check-in. Please confirm before "
                                 f"approving.", [("Date claimed", _d(d))]))
    return out


def compoff_not_credited(env: Env, cfg) -> List[Case]:
    return _rollup(env, "credit", "{n} approved comp-off request(s) not credited",
                   "Approved but the balance was never updated.",
                   [f"{env.name(r['employee_id'])}: {_d(r['work_date'])}" for r in env.repo.compoff_requests()
                    if r["status"] == "approved" and r["credited"] is False], "Comp-off")


def next_year_holidays(env: Env, cfg) -> List[Case]:
    if env.day.month < int(cfg["from_month"]) or any(d.year == env.day.year + 1 for d in env.holidays):
        return []
    return [_case(f"holidays:{env.day.year + 1}", f"The {env.day.year + 1} holiday list has not been entered",
                  "Attendance and deadline checks will treat January holidays as working days.", label="Holidays")]


# ====================================================== hierarchy and assets
def too_many_reports(env: Env, cfg) -> List[Case]:
    teams: Dict[str, int] = {}
    for emp, mgrs in env.repo.managers().items():
        if emp in env.active:
            for m in mgrs:
                teams[m] = teams.get(m, 0) + 1
    return _rollup(env, "span", "{n} manager(s) with a very large team",
                   f"More than {cfg['max_reports']} direct reports.",
                   [f"{env.name(m)}: {n}" for m, n in sorted(teams.items()) if n > int(cfg["max_reports"])], "Hierarchy")


def reporting_loops(env: Env, cfg) -> List[Case]:
    graph = env.repo.managers()
    bad = []
    for emp in sorted(graph):
        seen, frontier = set(), list(graph.get(emp, []))
        while frontier:
            m = frontier.pop()
            if m == emp:
                bad.append(f"{env.name(emp)} ({emp})")
                break
            if m not in seen:
                seen.add(m)
                frontier += graph.get(m, [])
    return _rollup(env, "loop", "{n} person(s) caught in a reporting loop",
                   "Their reporting chain leads back to themselves, so escalation cannot end.", bad, "Hierarchy")


def no_manager(env: Env, cfg) -> List[Case]:
    have = env.repo.managers()
    return _rollup(env, "no-manager", "{n} active employee(s) have no reporting manager",
                   "Approvals and alerts about them go to administrators instead.",
                   [f"{env.name(e)} ({e})" for e in sorted(env.active)
                    if env.level.get(e) not in ("L3", "L5") and not have.get(e)], "Hierarchy")


def admin_access_review(env: Env, cfg) -> List[Case]:
    return _rollup(env, "admins", "Access review: {n} account(s) with L2 or L3 rights",
                   "Confirm each of these people still needs this level.",
                   [f"{env.name(e)}: {env.level[e]}" for e in sorted(env.active) if env.level.get(e) in ("L2", "L3", "L5")],
                   "Access")


def asset_conflicts(env: Env, cfg) -> List[Case]:
    items, holders = [], {}
    for a in env.repo.assets_all():
        if a["status"] in ("in use", "assigned") and not a["employee_id"]:
            items.append(f"{a['asset_id']} {a['name']}: in use with no owner")
        if a["serial"] and a["employee_id"]:
            holders.setdefault((a["serial"], a["category"]), set()).add(a["employee_id"])
    items += [f"{cat} serial {serial}: recorded against {len(who)} people"
              for (serial, cat), who in sorted(holders.items()) if len(who) > 1]
    return _rollup(env, "assets", "{n} asset record conflict(s)", "Please correct the asset register.", items, "Assets")


# =============================================================== approvals
def _pending_requests(env: Env) -> List[Dict[str, Any]]:
    rows = [{"kind": "Leave", "id": x["leave_id"], **x} for x in env.leaves() if x["status"] == "pending"]
    rows += [{"kind": "Permission", "id": p["code"], **p} for p in env.repo.all_permissions() if p["status"] == "pending"]
    rows += [{"kind": "Comp-off", "id": r["work_date"], **r} for r in env.repo.compoff_requests() if r["status"] == "pending"]
    return rows


def ageing_requests(env: Env, cfg) -> List[Case]:
    out = []
    for r in _pending_requests(env):
        if not r.get("created_at"):
            continue
        made = r["created_at"].astimezone(env.tz).date()
        waited = sum(1 for i in range(1, (env.day - made).days + 1)
                     if (made + timedelta(days=i)).weekday() != 6 and made + timedelta(days=i) not in env.holidays)
        if waited >= int(cfg["working_days"]):
            c = _personal(env, r["employee_id"], f"{r['kind']}:{r['employee_id']}:{r['id']}",
                          f"{r['kind']} request waiting {waited} working days",
                          f"{env.name(r['employee_id'])}'s {r['kind'].lower()} request has not been decided.",
                          [("Raised", _d(made))])
            c["escalate"] = waited >= int(cfg["escalate_days"])
            out.append(c)
    return out


def rejection_without_reason(env: Env, cfg) -> List[Case]:
    since = env.now - timedelta(days=int(cfg["days"]))
    rows = [("leave", x["leave_id"], x) for x in env.leaves()
            if x["status"] == "rejected" and x["updated_at"] and x["updated_at"] >= since]
    rows += [("permission", p["code"], p) for p in env.repo.all_permissions()
             if p["status"] == "rejected" and p["date"] >= env.day - timedelta(days=int(cfg["days"]))]
    out = []
    for kind, ref, r in rows:
        who, emp = r["approver_id"], r["employee_id"]
        if r["rejection_reason"] or who not in env.active or who == emp:
            continue
        c = _personal(env, emp, f"{kind}:{ref}", f"You rejected {env.name(emp)}'s {kind} - why?",
                      "No reason was recorded. A short one helps them plan.", [("Request", ref)])
        c["ask_who"] = [who]
        out.append(c)
    return out


def self_approval(env: Env, cfg) -> List[Case]:
    since = env.day - timedelta(days=30)
    items = [f"leave {x['leave_id']}: {env.name(x['employee_id'])}" for x in env.leaves()
             if x["status"] == "approved" and x["approver_id"] == x["employee_id"] and x["start_date"] >= since]
    items += [f"permission {p['code']}: {env.name(p['employee_id'])}" for p in env.repo.all_permissions()
              if p["status"] == "approved" and p["approver_id"] == p["employee_id"] and p["date"] >= since]
    items += [f"comp-off {_d(r['work_date'])}: {env.name(r['employee_id'])}" for r in env.repo.compoff_requests()
              if r["status"] == "approved" and r["approver_id"] == r["employee_id"]
              and r["work_date"] and r["work_date"] >= since]
    return _rollup(env, "self", "{n} request(s) approved by the person who made them",
                   "Recorded in the last 30 days. Check this is allowed.", items, "Approvals")


# ============================================================ org and system
def capacity_ahead(env: Env, cfg) -> List[Case]:
    items = []
    for i in range(1, 15):
        d = env.day + timedelta(days=i)
        if d.weekday() == 6 or d in env.holidays or not env.active:
            continue
        away = env.on_leave(d) & env.active
        if len(away) / len(env.active) >= float(cfg["share"]):
            items.append(f"{_d(d)}: {len(away)} of {len(env.active)} on leave")
    return _rollup(env, "capacity", "{n} thinly staffed day(s) in the next two weeks",
                   "Plan cover and avoid new deadlines on these days.", items, "Capacity")


def sessions_left_open(env: Env, cfg) -> List[Case]:
    day = env.day - timedelta(days=1)
    return _rollup(env, f"open:{day}", "{n} session(s) from yesterday were never closed",
                   "The midnight auto check-out may not have run.",
                   [env.name(e) for e, s in sorted(env.repo.attendance_on(day).items()) if s.get("active")], "System")


# ============================================================== across modules
def overdue_owner_away(env: Env, cfg) -> List[Case]:
    away = env.on_leave(env.day, full_day_only=True)
    out = []
    for p in env.live_projects():
        stuck = [t for t in env.open_tasks() if t["project_id"] == p["project_id"] and t["due_date"]
                 and t["due_date"] < env.day and t["assignee_ids"] and set(t["assignee_ids"]) <= away]
        if stuck:
            out.append(_case(f"{p['project_id']}:{env.day}", f"{p['name']}: overdue work whose owner is on leave",
                             "Nobody can move these today unless they are reassigned.",
                             [("Tasks", _list([f"{t['name']} ({env.name(t['assignee_id'])})" for t in stuck]))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def deadline_with_team_away(env: Env, cfg) -> List[Case]:
    out = []
    for p in env.live_projects():
        end, team = p["end_date"], env.contributors().get(p["project_id"], set()) & env.active
        if not end or not team or not env.day <= end <= env.day + timedelta(days=14):
            continue
        away = set()
        for i in range((end - env.day).days + 1):
            away |= env.on_leave(env.day + timedelta(days=i)) & team
        if len(away) / len(team) >= 0.5:
            out.append(_case(f"{p['project_id']}:{end}", f"{p['name']}: half the team is away before the deadline",
                             "Re-plan the remaining work or the date.",
                             [("On leave", _list([env.name(e) for e in sorted(away)])), ("End date", _d(end))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def combined_checkin(env: Env, cfg) -> List[Case]:
    late: Dict[str, int] = {}
    for r in env.attendance(14):
        emp, cin = r["employee_id"], r.get("checkin_at")
        if emp in env.active and cin and env.works_on(emp, r["date"]):
            shift = env.book.for_employee(emp)
            if shift.grace_minutes < (cin - shift.start_at(r["date"], env.tz)).total_seconds() / 60 <= 240:
                late[emp] = late.get(emp, 0) + 1
    short = _short_days(env, 14, 2.0)
    overdue = _by_assignee(env, [t for t in env.open_tasks() if t["due_date"] and t["due_date"] < env.day])
    return [_personal(env, emp, emp, f"A private check-in with {env.name(emp)} may help",
                      "Late arrivals, short time logging and overdue tasks are showing together. This often means "
                      "something is getting in the way. It is not a rating.",
                      [("Late days (2 weeks)", late[emp]), ("Short-logged days", len(short[emp])),
                       ("Overdue tasks", len(overdue[emp]))])
            for emp in sorted(set(short) & set(overdue)) if late.get(emp, 0) >= 2 and len(short[emp]) >= 2]


# =================================================================== registry
def _admin_copy(msg: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    """An administrator's copy of an alert that belongs to someone else: say so, and name the owner."""
    facts = ctx.get("facts") or []
    owner = next((str(f[1]) for f in facts if isinstance(f, (list, tuple)) and len(f) == 2
                  and f[0] in ("Manager", "Owner")), None)
    owner = owner or next((str(f.get("value")) for f in facts if isinstance(f, dict)
                           and f.get("label") in ("Manager", "Owner")), None) or ctx.get("manager_id")
    note = "Admin copy: you are receiving this because of your admin role, not because it is yours."
    if owner:
        note += f" Owner: {owner}."
    out = dict(msg)
    out["title"] = f"[Admin copy] {msg.get('title') or ''}".strip()
    out["body"] = f"{note} {msg.get('body') or ''}".strip()
    return out


def _ask(*choices: tuple) -> List[Dict[str, str]]:
    return [{"id": k, "label": v} for k, v in choices] + [{"id": "other", "label": "Something else"}]


def _check(sid, agent, name, fn, audience, *, repeat=1, ask=None, reply_to="first_line", also=(),
           unavailable=None, needs=None, **defaults):
    if "every_minutes" not in defaults:
        defaults.setdefault("run_at", "10:00")
    return {"id": sid, "agent": agent, "name": name, "fn": fn, "audience": audience, "repeat": repeat,
            "ask": ask, "reply_to": reply_to, "also": also, "defaults": defaults, "unavailable": unavailable,
            "needs": needs}


FEED_OFF = ("This data is kept in backend files. Set AGENTS_APP_FEED_URL and AGENTS_APP_FEED_TOKEN (and "
            "AGENTS_FEED_TOKEN on the backend) to let the agents read it through the read-only feed")
LOCATION_OFF = "Location checks are off. A privacy review comes first; then set AGENTS_LOCATION_CHECKS=true"


def _why_unavailable(rt, spec) -> Optional[str]:
    if spec.get("unavailable"):
        return spec["unavailable"]
    if spec.get("needs") == "feed" and not getattr(rt, "feed", None):
        return FEED_OFF
    if spec["id"] in ("A10", "F7") and not getattr(rt.settings, "location_checks", False):
        return LOCATION_OFF
    return None


CHECKS = [
    _check("A5", "attendance", "Late today - ask why", late_today, "employee", every_minutes=30,
           ask=_ask(("traffic", "Traffic or transport"), ("health", "Health"), ("family", "Family or personal"),
                    ("work", "Working elsewhere first"), ("system", "Check-in did not work"))),
    _check("A6", "attendance", "Left early - ask why", left_early, "employee", early_minutes=60,
           ask=_ask(("done", "Finished early"), ("permission", "Forgot to apply permission"), ("health", "Health"),
                    ("family", "Family or personal"), ("wrong", "Check-out time is wrong"))),
    _check("A8", "attendance", "Worked a day off without claiming comp-off", worked_day_off, "employee",
           repeat=30, min_hours=4.0),
    _check("A9", "attendance", "Checked in while on approved leave", present_on_leave, "employee", also=("l3",),
           every_minutes=30),
    _check("A11", "attendance", "Absent with no leave request", absent_no_request, "employee", repeat=7),
    _check("A12", "attendance", "Incomplete days before month end", month_end_gaps, "employee", repeat=30,
           from_day_of_month=25),
    _check("A16", "attendance", "Long weeks in a row", sustained_overtime, "first_line", repeat=14,
           weeks=3, weekly_hours=55),
    _check("S1", "attendance", "No shift assigned", no_shift, "l3", repeat=7),
    _check("S3", "attendance", "Shift settings changed", shift_changed, "employee", repeat=2, every_minutes=60),
    _check("F4", "employee", "Repeated failed sign-ins", failed_logins, "l3", every_minutes=60, min_attempts=3),
    _check("F5", "employee", "Inactive employee can still sign in", inactive_with_login, "l3", repeat=7),
    _check("F6", "employee", "Accounts not used recently", unused_accounts, "l3", repeat=30, idle_days=60),
    _check("K6", "project", "Overdue tasks - ask why", overdue_reason, "employee", repeat=7,
           ask=_ask(("blocked", "Blocked by someone"), ("unclear", "Requirements unclear"),
                    ("bigger", "Bigger than estimated"), ("priority", "Other work took priority"),
                    ("done", "Finished, status not updated"))),
    _check("K8", "project", "Finished task with no time logged", done_without_time, "employee", repeat=1, days=3),
    _check("K10", "project", "Task in progress with no activity", stale_tasks, "employee", repeat=7, idle_days=7),
    _check("K11", "project", "Open tasks without a due date", tasks_without_dates, "manager", repeat=7),
    _check("K12", "project", "Many tasks due the same day", deadline_pileup, "first_line", repeat=7, min_tasks=5),
    _check("H3", "timesheet", "Unlogged hours - ask what they were", unlogged_hours, "employee",
           min_gap_hours=2.0, min_attended=4.0, run_at="10:30",
           ask=_ask(("meeting", "Meetings"), ("support", "Support or helping others"), ("training", "Training"),
                    ("waiting", "Waiting or blocked"), ("forgot", "Forgot to log it"), ("break", "Breaks"))),
    _check("H4", "timesheet", "Short time logging, repeatedly", short_logging_pattern, "first_line", repeat=7,
           min_gap_hours=2.0, min_days=5),
    _check("H6", "timesheet", "Implausibly long logged day", implausible_hours, "first_line", repeat=8, max_hours=14),
    _check("H13", "timesheet", "Logged more than your own shift length", logged_over_shift, "employee", repeat=7,
           tolerance_hours=0.5, days=7, run_at="10:15"),
    _check("K15", "timesheet", "Timer still running after shift end", timer_past_shift_end, "employee",
           every_minutes=15, after_minutes=15, needs="feed"),
    _check("H7", "timesheet", "Identical hours day after day", copied_hours, "first_line", repeat=14, same_days=5),
    _check("H8", "timesheet", "Time logged on a leave day", hours_on_leave, "employee", repeat=8),
    _check("P2", "project", "Project past its end date - ask why", past_end_date, "manager", repeat=7,
           also=("l3",), reply_to="l3",
           ask=_ask(("client", "Client changes or delays"), ("people", "Not enough people"),
                    ("blocker", "Technical blocker"), ("scope", "Scope grew"), ("done", "Finished, not yet closed"))),
    _check("P4", "project", "Forecast: likely to miss the end date", finish_forecast, "manager", repeat=7),
    _check("P9", "project", "Project missing manager, date, people or tasks", project_setup_gaps, "l3", repeat=7),
    _check("P10", "project", "No time logged on an active project", project_no_time, "manager", repeat=14,
           idle_days=14),
    _check("P11", "project", "Contributor inactive or on long leave", contributor_unavailable, "manager", repeat=7,
           min_leave_days=5),
    _check("P12", "project", "Time logged by non-contributors", outsider_time, "manager", repeat=7),
    _check("P14", "project", "Weekly project status", weekly_status, "manager", repeat=7, weekday=0, run_at="09:00"),
    _check("O6", "project", "Holiday in a project's final week", holiday_near_deadline, "manager", repeat=21),
    _check("C2", "project", "Billable work with no hourly rate", missing_rates, "l3", repeat=30),
    _check("C3", "project", "Client with no active project", idle_clients, "l3", repeat=30),
    _check("C4", "project", "Client record problems", client_record_problems, "l3", repeat=30),
    _check("V5", "leave", "Overlapping leave requests", overlapping_leave, "first_line", repeat=30),
    _check("V6", "leave", "Tasks due during leave - ask who covers", leave_cover, "employee", repeat=14,
           ask=_ask(("handed", "I have handed them over"), ("before", "I will finish before I go"),
                    ("after", "They can wait until I am back"), ("help", "I need someone to take them"))),
    _check("V8", "leave", "Unused leave before the reset", unused_balance, "employee", repeat=21, min_days=3),
    _check("V13", "leave", "No leave allocation set up", no_balance_setup, "l3", repeat=30),
    _check("M3", "permission", "Permission time not made up", makeup_overdue, "employee", repeat=30,
           also=("first_line",)),
    _check("M4", "permission", "Permission pending close to its start", permission_pending, "first_line",
           every_minutes=15),
    _check("M5", "permission", "Permission raised on someone's behalf", permission_for_others, "employee",
           repeat=30, every_minutes=60),
    _check("O2", "permission", "Comp-off claim with no attendance", compoff_without_attendance, "first_line",
           repeat=30),
    _check("O4", "permission", "Approved comp-off not credited", compoff_not_credited, "l3", repeat=7),
    _check("O5", "permission", "Next year's holidays not entered", next_year_holidays, "l3", repeat=14,
           from_month=11),
    _check("R4", "employee", "Manager with a very large team", too_many_reports, "l3", repeat=30, max_reports=10),
    _check("R5", "employee", "Reporting loop", reporting_loops, "l3", repeat=7),
    _check("R7", "employee", "Review of admin access", admin_access_review, "l3", repeat=90),
    _check("R9", "employee", "No reporting manager", no_manager, "l3", repeat=30),
    _check("S5", "employee", "Asset record conflicts", asset_conflicts, "l3", repeat=7),
    _check("Q3", "leave", "Request waiting too long", ageing_requests, "first_line", repeat=3,
           working_days=2, escalate_days=5),
    _check("Q5", "leave", "Rejection with no reason - ask for one", rejection_without_reason, "employee", repeat=30,
           reply_to="employee", days=3,
           ask=_ask(("cover", "Not enough cover"), ("balance", "No balance left"), ("notice", "Too little notice"),
                    ("deadline", "Project deadline"))),
    _check("Q6", "policy", "Request approved by its own requester", self_approval, "l3", repeat=7),
    _check("D4", "analytics", "Thin staffing in the next two weeks", capacity_ahead, "l3", repeat=7, share=0.3),
    _check("G3", "analytics", "Sessions left open overnight", sessions_left_open, "l3"),
    _check("Z1", "project", "Overdue task whose owner is on leave", overdue_owner_away, "manager"),
    _check("Z2", "project", "Deadline with half the team away", deadline_with_team_away, "manager", repeat=14),
    _check("Z3", "supervisor", "Several signals for one person - one private prompt", combined_checkin,
           "first_line", repeat=14),
]
# K15 now runs through the application's feed (11 plan phase 4). Like every check that plan added, it starts
# switched off even once the feed is configured; an L3 switches it on in the Operations Room after a dry run.
next(c for c in CHECKS if c["id"] == "K15")["default_enabled"] = False


_DATE_IN_KEY = re.compile(r"\d{4}-\d{2}(?:-\d{2})?")


def _undated(key: str) -> str:
    """A case key without its day, month or week part: "g2:2026-12-08" -> "g2:"."""
    return _DATE_IN_KEY.sub("", str(key or ""))


# ================================================================== scenarios
class CheckScenario(PatternScenario):
    """One rule from CHECKS. Raised at most once per `repeat` days per case."""

    def __init__(self, spec: Dict[str, Any]):
        self.spec = spec
        self.default_enabled = spec.get("default_enabled", True)
        self.unavailable = spec.get("unavailable")  # why this check cannot run on the data source (shown in the API)
        self.id, self.agent, self.name = spec["id"], spec["agent"], spec["name"]
        self.audience = spec["audience"]
        self.template = f"x_{self.id.lower()}"
        self.defaults = dict(spec["defaults"])
        self.description = spec["name"] + (" The answer is recorded and passed on." if spec["ask"] else ".")

    def detect(self, sup, now, day, cfg):
        if not self.due(sup, now, day, cfg):
            return 0
        newer = getattr(self, "replaced_by", None)  # 16 plan, G3: a critical alert covers this now
        if newer and sup.rt.scenario_state(newer)["enabled"]:
            return 0
        loop = getattr(sup.rt, "loop", None)
        learning = bool(loop and adapter_for(self.id) and loop.capture_on(self.id))
        run_cfg = loop.effective_settings(self.id, cfg) if loop else cfg
        cases = sup.ask(self.agent, f"check_{self.id.lower()}", {"day": day, "now": now, "settings": run_cfg})
        sup.last_runs[self.id] = now
        since = day - timedelta(days=max(1, int(self.spec["repeat"])) - 1)
        raised = {(w.get("context") or {}).get("case_key")
                  for w in sup.rt.store.workflows_in_range(since, day, scenario_id=self.id, limit=5000)}
        # 13 plan, section 6.4 item 5: a case still open (for example WATCHING for longer than the check's repeat
        # window) is never raised a second time under the same key
        still_open = [(w.get("context") or {}).get("case_key") for w in sup.rt.store.open_workflows(self.id)]
        raised |= set(still_open)
        # ... and a check keyed by day or week ("g2:2026-12-08") is not raised again for the same thing while
        # yesterday's case is still being watched
        open_same = {_undated(k) for k in still_open if k}
        new, env = 0, None
        for c in cases:
            # an end date in the key is part of the problem itself: moving it is news, even while the old case is open
            if c["key"] in raised or (not self.spec.get("date_matters") and _undated(c["key"]) in open_same):
                continue
            if learning:
                env = env or Env(sup, day, now)
                if not loop.keep_case(self.id, c, env):
                    continue  # below this person's learned threshold (approved playbook entry)
            ctx = {**c["context"], "case_key": c["key"]}
            if self.spec["ask"]:
                ctx["asked_ids"] = c.get("ask_who", [c["employee_id"]] if c.get("employee_id") else [])
            if c.get("escalate"):
                ctx["escalate"] = True
            first = now
            if learning:
                learn = loop.prepare(self.id, c, env, now)
                if learn:
                    ctx["learn"] = learn
                    first = _iso(learn.get("deliver_at")) or now
            new += 1 if sup.start_workflow(self.id, day, c.get("employee_id"), c["key"], ctx, first) else 0
        if new:
            sup.rt.router.report(self.agent, "supervisor", f"{self.id}: {new} new case(s) - {self.name.lower()}", {}, None)
        return new

    def _message(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        msg = {k: ctx.get(k) for k in ("title", "body", "facts", "employee_name", "manager_id", "draft")}
        learn = ctx.get("learn") or {}
        if learn.get("cause_sentence") and msg.get("body"):
            msg["body"] = f"{msg['body']} {learn['cause_sentence']}"
        if learn.get("assist"):
            msg["assist"] = learn["assist"]  # buttons, link and hint: the Communication agent gives them only to the person
        return msg

    def _people_asked(self, sup, wf) -> List[Dict[str, Any]]:
        out = []
        for emp in (wf.get("context") or {}).get("asked_ids") or []:
            p = sup.ask("employee", "get_profile", {"employee_id": emp}, wf["workflow_id"])
            if p:
                out.append({"employee_id": p["employee_id"], "name": p["name"], "first_name": p.get("first_name"),
                            "email": p.get("email"), "audience": "employee"})
        return out

    def step(self, sup, wf, now, cfg):
        loop = getattr(sup.rt, "loop", None)
        if wf["state"] == "WATCHING" and loop:
            return loop.watch_step(self, sup, wf, now, cfg)
        if self.spec["ask"]:
            return self._ask_step(sup, wf, now, cfg)
        day, ctx = now.date(), wf["context"]
        learn = ctx.get("learn") or {}
        if learn and loop and loop.apply_on(self.id) and loop.playbook.is_retired(learn.get("issue_type", "")):
            return sup.transition(wf, "LOGGED_ONLY", f"{self.name}: logged only (retired by an approved playbook entry)",
                                  agent=self.agent, outcome="LOGGED_ONLY")
        told, results = [], []
        audiences = (self.audience,) + tuple(self.spec["also"]) + (("l3",) if ctx.get("escalate") else ())
        for aud in audiences:
            msg = self._message(ctx)
            if aud != self.audience:
                msg = _admin_copy(msg, ctx)
            people, res = self.inform(sup, wf, day, aud, self.template, msg)
            if res is not None:
                told += people
                results.append(res)
        if not results:
            return sup.transition(wf, "NO_RECIPIENT", f"{self.name}: nobody to inform", agent=self.agent,
                                  outcome="NO_RECIPIENT")
        total = {k: sum(r.get(k, 0) for r in results) for k in ("sent", "suppressed", "rate_limited", "held", "batching")}
        summary = f"{self.name} - {_names(told)} ({_delivery(total)})"
        if learn.get("watch") and loop:
            # the case stays open: each recheck re-runs this check until the problem is gone. A notice held for an
            # administrator's daily digest (or a short critical batch) does reach them, so it counts as delivered.
            reached = bool(total["sent"] or total["held"] or total["batching"])
            return loop.start_watching(sup, wf, now, reached, summary, self.agent)
        sup.transition(wf, "INFORMED", summary, agent=self.agent, outcome="INFORMED")

    def _ask_step(self, sup, wf, now, cfg):
        day, ctx, wid = now.date(), wf["context"], wf["workflow_id"]
        if wf["state"] == "DETECTED":
            asked = self._people_asked(sup, wf)
            res = None
            if asked:
                res = sup.ask("communication", "notify", {"recipients": asked, "template": self.template,
                                                          "context": self._message(ctx), "via": ["in_app"]},
                              wid, kind="directive")
            for aud in self.spec["also"]:
                self.inform(sup, wf, day, aud, self.template, _admin_copy(self._message(ctx), ctx))
            if not asked:
                return sup.transition(wf, "NO_RECIPIENT", f"{self.name}: nobody to ask", agent=self.agent,
                                      outcome="NO_RECIPIENT")
            return sup.transition(wf, "ASKED", f"Asked {_names(asked)} ({_delivery(res)})", agent=self.agent,
                                  next_at=now + timedelta(hours=float(cfg.get("answer_hours", 24))),
                                  ctx={"delivered": bool(res and res.get("sent"))})
        if not ctx.get("delivered"):  # shadow mode: the question never reached anyone, so silence means nothing
            return sup.transition(wf, "NOT_DELIVERED", "Question was only logged (shadow mode); nothing to chase",
                                  agent=self.agent, outcome="SHADOW_LOGGED")
        who = _names(self._people_asked(sup, wf))
        self.inform(sup, wf, day, self.spec["reply_to"], f"{self.template}_noreply", {
            "title": f"No reply yet: {ctx.get('title')}", "body": f"{who} has not answered the question.",
            "facts": ctx.get("facts"), "manager_id": ctx.get("manager_id")})
        sup.transition(wf, "NO_ANSWER", f"No reply from {who}", agent=self.agent, outcome="NO_ANSWER")


# ================================================================== answering
def open_questions(rt, employee_id: str) -> List[Dict[str, Any]]:
    """Questions this person has been asked and not yet answered (delivered ones only)."""
    out = []
    for wf in rt.store.open_workflows():
        sc = rt.supervisor.scenarios.get(wf["scenario_id"])
        ctx = wf.get("context") or {}
        if not isinstance(sc, CheckScenario) or not sc.spec["ask"] or wf["state"] != "ASKED":
            continue
        if employee_id in (ctx.get("asked_ids") or []) and ctx.get("delivered"):
            q = {"workflow_id": wf["workflow_id"], "title": ctx.get("title"), "body": ctx.get("body"),
                 "facts": ctx.get("facts") or [], "choices": sc.spec["ask"]}
            if any(c["id"] == "blocked" for c in sc.spec["ask"]):
                q["colleagues"] = _colleagues(rt, employee_id)  # K7: who is blocking, picked from a list
            out.append(q)
    return out


def _colleagues(rt, employee_id: str) -> List[Dict[str, str]]:
    """People on the same projects (names only), for the optional "who is blocking you?" pick."""
    repo = rt.repo
    mine = {pid for pid, ids in _contributors(repo).items() if employee_id in ids}
    ids = set().union(*[_contributors(repo)[p] for p in mine]) if mine else set()
    people = {p["employee_id"]: p for p in repo.employees() if p.get("active", True)}
    return [{"id": e, "name": people[e].get("name") or e} for e in sorted(ids - {employee_id}) if e in people][:40]


def _contributors(repo) -> Dict[str, set]:
    out: Dict[str, set] = {}
    reader = getattr(repo, "contributors", None)  # the demo data has no contributor table
    for r in (reader() if callable(reader) else []):
        out.setdefault(r["project_id"], set()).add(r["employee_id"])
    return out


def on_checkout(rt, employee_id: str) -> Dict[str, Any]:
    """A6 at the moment of check-out: called by the app right after a check-out succeeds.

    Same rule as the next-morning A6 run (left 60+ minutes before shift end, no leave or permission that day), but
    for today and for this one person. If it matches: L3 and L4 are told now, the employee is asked for a reason,
    and the answer goes back to L3 and L4 as well as the manager. Reads only; nothing is written to the app.
    """
    sup, sid = rt.supervisor, "A6"
    sc = sup.scenarios.get(sid)
    if not sc or not rt.scenario_state(sid)["enabled"]:
        return {"raised": False, "why": "A6 is switched off"}
    cfg = rt.scenario_settings(sid)
    now = rt.now()
    day = now.date()
    emp = str(employee_id or "").strip().upper()
    rt.fresh_reads()  # the check-out just happened: read it from Supabase, not from a cache
    env = Env(sup, day, now)
    if emp not in env.active or not env.works_on(emp, day):
        return {"raised": False, "why": "not a working day for this person"}
    if emp in env.on_leave(day) or emp in {p["employee_id"] for p in env.repo.permissions_on(day)
                                           if p["status"] != "rejected"}:
        return {"raised": False, "why": "leave or permission on record"}
    snap = env.repo.attendance_on(day).get(emp) or {}
    cout = snap.get("checkout_at")
    if not cout or snap.get("active") or snap.get("manual"):
        return {"raised": False, "why": "no finished check-out today"}
    shift = env.book.for_employee(emp)
    early = int((shift.end_at(day, env.tz) - cout).total_seconds() // 60)
    if early < int(cfg.get("early_minutes", 60)):
        return {"raised": False, "why": f"only {early} minutes before shift end"}
    who = env.name(emp)
    key = f"{emp}:{day}"
    c = _personal(env, emp, key, f"You checked out early today - what happened?",
                  f"Your check-out at {cout.strftime('%H:%M')} was {early} minutes before your {shift.shift_end} shift "
                  f"end, with no leave or permission on record.",
                  [("Checked out", cout.strftime("%H:%M")), ("Shift ends", shift.shift_end)])
    ctx = {**c["context"], "case_key": key, "asked_ids": [emp], "reply_also": ["l3", "l4"],
           "title_admin": f"{who} checked out early today", "source": "checkout"}
    wf_id = sup.start_workflow(sid, day, emp, key, ctx, now)
    if not wf_id:
        return {"raised": False, "why": "already raised today"}
    wf = rt.store.get_workflow(wf_id)
    admin_msg = {"title": f"{who} checked out at {cout.strftime('%H:%M')} - {early} min before shift end",
                 "body": "No leave or permission on record. The Attendance agent checked with the Leave agent and "
                         f"has asked {who} for a reason; the answer will appear here.",
                 "facts": c["context"].get("facts"), "employee_name": who, "manager_id": ctx.get("manager_id")}
    for aud in ("l3", "l4"):
        sc.inform(sup, wf, day, aud, f"{sc.template}_now", admin_msg)
    rt.router.report("attendance", "supervisor", f"A6: {who} checked out {early} min early, no leave or permission",
                      {}, wf_id)
    sc.step(sup, wf, now, cfg)  # asks the employee now instead of at the next cycle
    return {"raised": True, "workflow_id": wf_id, "early_minutes": early}


def answer_question(rt, workflow_id: str, user: Dict[str, Any], choice: str, note: str,
                    about: Optional[str] = None) -> Dict[str, Any]:
    wf = rt.store.get_workflow(workflow_id)
    question = next((q for q in open_questions(rt, user["employee_id"]) if q["workflow_id"] == workflow_id), None)
    if not wf or not question:
        return {"ok": False, "status": 404, "error": "no open question for you with that id"}
    picked = next((c for c in question["choices"] if c["id"] == choice), None)
    if not picked:
        return {"ok": False, "status": 400, "error": "choose one of the listed reasons"}
    sc = rt.supervisor.scenarios[wf["scenario_id"]]
    note = str(note or "").strip()[:300]
    # K7: "blocked by someone" may name that colleague (an active employee id only; never free text)
    about = str(about or "").strip().upper() or None
    if about and (choice != "blocked" or about == user["employee_id"]
                  or not (rt.supervisor.ask("employee", "get_profile", {"employee_id": about}) or {}).get("active", False)):
        about = None
    who = rt.supervisor.ask("employee", "get_profile", {"employee_id": user["employee_id"]}) or {}
    name = who.get("name") or user["employee_id"]
    # the free text stays on the case; messages and logs carry only the chosen category
    rt.supervisor.transition(wf, "ANSWERED", f"{name} answered: {picked['label']}", agent=sc.agent, outcome="ANSWERED",
                             ctx={"answer": {"choice": choice, "label": picked["label"], "note": note,
                                             "by": user["employee_id"], "at": rt.now(), "about": about}})
    ctx = wf["context"]
    sc.inform(rt.supervisor, wf, rt.now().date(), sc.spec["reply_to"], f"{sc.template}_answer", {
        "title": f"{name} replied: {picked['label']}", "body": f"About: {ctx.get('title')}",
        "facts": (ctx.get("facts") or []) + ([{"label": "Note", "value": "Open the case in the Operations Room"}] if note else []),
        "manager_id": ctx.get("manager_id")})
    for aud in ctx.get("reply_also") or []:  # A6 raised at check-out: the admins who were told also get the answer
        sc.inform(rt.supervisor, wf, rt.now().date(), aud, f"{sc.template}_answer", {
            "title": f"{name} replied: {picked['label']}", "body": f"About: {ctx.get('title_admin') or ctx.get('title')}",
            "facts": ctx.get("facts"), "manager_id": ctx.get("manager_id")})
    rt.store.audit(user["employee_id"], "question.answer", workflow_id, {"scenario_id": wf["scenario_id"], "choice": choice})
    return {"ok": True}


def hide_private_notes(rows: List[Dict[str, Any]], user: Dict[str, Any], managers: Dict[str, List[str]]) -> List[Dict[str, Any]]:
    """Typed notes can hold health or family details: HR, admins and the person's manager only."""
    for wf in rows:
        answer = (wf.get("context") or {}).get("answer")
        if not answer or not answer.get("note"):
            continue
        allowed = user.get("level") in ("L2", "L3", "L5") or user["employee_id"] == answer.get("by") \
            or user["employee_id"] in managers.get(answer.get("by"), [])
        if not allowed:
            wf["context"] = {**wf["context"], "answer": {**answer, "note": "(hidden)"}}
    return rows


def all_specs() -> List[Dict[str, Any]]:
    from .coverage import COVERAGE

    return CHECKS + COVERAGE


def install(rt) -> None:
    """Add the checks to a running engine as capabilities of the existing agents.
    The 11-plan checks (scenarios/coverage.py) start switched off."""
    specs = all_specs()
    for base in specs:
        spec = dict(base)  # per engine: whether a check is available depends on this engine's settings
        spec["unavailable"] = _why_unavailable(rt, spec)

        def scan(day, now, settings, workflow_id=None, _spec=spec):
            return _spec["fn"](Env(rt.supervisor, day, now), settings)

        rt.router.agents[spec["agent"]].caps[f"check_{spec['id'].lower()}"] = Capability(scan, spec["name"])
        rt.supervisor.add_scenario(CheckScenario(spec))
    # keep these out of the "also this week" line on the original escalation messages
    CORRELATION_SKIP.update(spec["id"] for spec in specs)
