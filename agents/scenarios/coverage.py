"""The scenarios 11_SCENARIOS_IMPLEMENTATION_PLAN.md builds, plus the gaps 09_AGENT_GAP_ANALYSIS.md ranks.

Same recipe as scenarios/extended.py: one detector per scenario that reads the day's facts (Env)
and returns cases; one registry line. Every scenario here STARTS SWITCHED OFF (plan section 3):
an L3 looks at what it would raise and switches it on in the Operations Room.

Groups (plan sections 5 and 6):
  phase 1  data the agents already read ........ S4 K9 C1 C6 V7 V9 V10 V11 A7 A15 O1 R3 Q4 D3 D6 S2 P13
  phase 2  the agents' own daily snapshots ..... P16 P7 R6 G5 G4 F3 V14
  phase 3  small new reads ..................... P8 A10 F7
  phase 4  the application's read-only feed .... H9 H10 A13 A13B H11 G2 K15 (TS-05 fix in specialists/work.py)
  phase 5  drafts (prepared text, nothing sent or saved for the person) .... K14 C5 H12 P15 K13
  interns  (decision 1) ........................ I1 I2 I3 I4 I5
  gaps     (09 ranks 3 and 6, and "Nothing" rows) .... E4 E5 T1 T2 C7 L1 L2 L3 M6 F8 O7 K7 S7 S9

Rules kept: reads only; the agents' notes and snapshots go to their own store; an employee is told
about their own case only; patterns about a person go to their manager or HR; no free text is
stored except a person's own answer; a language model is never used to decide.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from ..db.snapshots import diff
from .extended import (CLOSED_PROJECT, DEAD_LEAVE, Env, _ask, _case, _check, _d, _iso, _list, _personal,
                       _rollup)

DONE = ("completed", "done", "closed")
WORKING_PHASE = ("in progress", "pending", "done", "completed")
PHASE_ORDER = ("plan", "development", "testing", "deployment")


# ==================================================================== helpers
def _feed(env: Env, name: str) -> Optional[Any]:
    """The application's read-only feed, or None when it is not configured or not reachable."""
    feed = getattr(env.rt, "feed", None)
    if not feed:
        return None
    try:
        return feed.get(name)
    except Exception:
        return None


def _snap(env: Env):
    return env.rt.snapshots


def _draft(case: Dict[str, Any], text: str) -> Dict[str, Any]:
    """E4: a prepared text the person can copy. The agent sends or saves nothing on their behalf."""
    case["context"]["draft"] = text.strip()
    return case


def _working_days_between(env: Env, start: date, end: date) -> int:
    return sum(1 for i in range(1, (end - start).days + 1)
               if (start + timedelta(days=i)).weekday() != 6 and start + timedelta(days=i) not in env.holidays)


def _local(env: Env, v: Any) -> Optional[datetime]:
    dt = _iso(v)
    return dt.astimezone(env.tz) if dt else None


def _team_of(env: Env, emp: str) -> set:
    """Same reporting manager, plus people sharing a live project. Used for overlap counts only."""
    mgrs = env.repo.managers()
    mine = set(mgrs.get(emp, []))
    team = {e for e, ms in mgrs.items() if mine & set(ms)}
    for pid, people in env.contributors().items():
        if emp in people and any(p["project_id"] == pid for p in env.live_projects()):
            team |= people
    return (team & env.active) - {emp}


def _overlap(env: Env, emp: str, start: date, end: date) -> Dict[str, Any]:
    team = _team_of(env, emp)
    away, due = set(), []
    d = start
    while d <= end:
        away |= env.on_leave(d) & team
        d += timedelta(days=1)
    for t in env.open_tasks():
        if emp in t["assignee_ids"] and t["due_date"] and start <= t["due_date"] <= end:
            due.append(t)
    return {"team": team, "away": away, "due": due}


def _balance(env: Env, emp: str) -> Dict[str, Any]:
    return next((b for b in env.repo.balances() if b["employee_id"] == emp), {})


# ============================================================ phase 1: attendance
def shift_understaffed(env: Env, cfg) -> List[Dict[str, Any]]:
    """S4: too few people on a shift on a working day in the next week, once approved leave is counted."""
    items = []
    groups: Dict[str, set] = {}
    for emp in env.active:
        s = env.book.for_employee(emp)
        groups.setdefault(f"{s.shift_start}-{s.shift_end}", set()).add(emp)
    for i in range(1, int(cfg["days_ahead"]) + 1):
        d = env.day + timedelta(days=i)
        if d in env.holidays or d.weekday() == 6:
            continue
        away = env.on_leave(d, full_day_only=True)
        for shift, people in sorted(groups.items()):
            due = {e for e in people if env.book.for_employee(e).is_working_day(d)}
            if len(due) < int(cfg["min_group"]):
                continue
            left = due - away
            if len(left) < int(cfg["min_people"]) or len(left) / len(due) < float(cfg["min_share"]):
                items.append(f"{_d(d)} {shift}: {len(left)} of {len(due)} available")
    return _rollup(env, f"s4:{env.day}", "{n} shift(s) short of people in the next week",
                   "Approved leave leaves these shifts thinly covered. Plan cover or move work.", items, "Shifts")


def auto_checkout_ask(env: Env, cfg) -> List[Dict[str, Any]]:
    """A7: the midnight auto check-out closed yesterday. Ask the real check-out time."""
    day = env.previous_working_day()
    out = []
    for emp, snap in env.repo.attendance_on(day).items():
        cout = snap.get("checkout_at")
        if emp not in env.active or snap.get("manual") or not cout:
            continue
        if cout.astimezone(env.tz).strftime("%H:%M") >= str(cfg["auto_after"]):
            out.append(_personal(env, emp, f"{emp}:{day}", f"Your day on {_d(day)} was closed automatically",
                                 "The check-out at midnight was made by the system, so your hours may be wrong. "
                                 "When did you actually stop? Your manager can raise a correction.",
                                 [("Date", _d(day)), ("Closed at", cout.astimezone(env.tz).strftime("%H:%M"))]))
    return out


def frequent_manual_edits(env: Env, cfg) -> List[Dict[str, Any]]:
    """A15: the same person's attendance is often set by hand. Counts only: the app does not store who edited."""
    counts: Dict[str, int] = {}
    for r in env.attendance(int(cfg["days"])):
        if r.get("manual") and r["employee_id"] in env.active:
            counts[r["employee_id"]] = counts.get(r["employee_id"], 0) + 1
    return _rollup(env, f"a15:{env.day:%Y-%m}", "{n} person(s) with attendance often corrected by hand",
                   f"{cfg['min_count']} or more manual corrections in {cfg['days']} days. Check whether check-in "
                   "works for them. Who made each edit is not recorded by the application.",
                   [f"{env.name(e)}: {n}" for e, n in sorted(counts.items(), key=lambda x: -x[1])
                    if n >= int(cfg["min_count"])], "Attendance")


def arrival_vs_shift(env: Env, cfg) -> List[Dict[str, Any]]:
    """S2: arrivals consistently earlier or later than the assigned shift. Points HR at the learned-grace
    suggestions (Operations Room, Suggestions) where an L3 approves a per-person value."""
    diffs: Dict[str, List[float]] = {}
    for r in env.attendance(int(cfg["days"])):
        emp, cin = r["employee_id"], r.get("checkin_at")
        if emp in env.active and cin and env.works_on(emp, r["date"]):
            m = (cin - env.book.for_employee(emp).start_at(r["date"], env.tz)).total_seconds() / 60
            if abs(m) <= 240:
                diffs.setdefault(emp, []).append(m)
    out = []
    for emp, ms in sorted(diffs.items()):
        if len(ms) < int(cfg["min_days"]):
            continue
        ms.sort()
        med = ms[len(ms) // 2]
        if abs(med) >= float(cfg["min_minutes"]):
            s = env.book.for_employee(emp)
            word = "after" if med > 0 else "before"
            c = _personal(env, emp, f"{emp}:{env.day:%Y-%m}", f"{env.name(emp)} usually arrives "
                          f"{abs(med):.0f} min {word} the shift start",
                          f"Over {len(ms)} days the typical check-in is {abs(med):.0f} minutes {word} "
                          f"{s.shift_start}. Either the shift setting is out of date or a learned grace value "
                          "should be reviewed (Operations Room, Suggestions).",
                          [("Shift", f"{s.shift_start}-{s.shift_end}"), ("Days seen", len(ms))])
            c["context"]["metrics"] = {"median_minutes": round(abs(med), 1), "days_seen": len(ms)}
            out.append(c)
    return out


# ============================================================ phase 1: tasks, projects
def time_after_done(env: Env, cfg) -> List[Dict[str, Any]]:
    """K9: much time logged on a task after it was marked completed."""
    since = env.day - timedelta(days=int(cfg["days"]))
    done = {t["task_id"]: t for t in env.tasks() if t["status"] in DONE and t["updated_at"]}
    per: Dict[tuple, float] = {}
    for r in env.repo.timesheets(since, env.day):
        t = done.get(r["task_id"])
        if t and r["date"] > t["updated_at"].astimezone(env.tz).date():
            per[(r["employee_id"], r["task_id"])] = per.get((r["employee_id"], r["task_id"]), 0.0) + r["hours"]
    out = []
    for (emp, tid), h in sorted(per.items()):
        if h >= float(cfg["min_hours"]) and emp in env.active:
            t = done[tid]
            out.append(_personal(env, emp, f"{emp}:{tid}", f"{h:g} hours logged on '{t['name']}' after it was done",
                                 "The task is marked completed, but time is still being logged to it. Was it reopened, "
                                 "or does the time belong to another task?",
                                 [("Task", t["name"]), ("Completed", _d(t["updated_at"].astimezone(env.tz).date())),
                                  ("Hours since", f"{h:g}h")]))
    return out


def _cost(env: Env, pid: str, rates: Dict[tuple, float]) -> float:
    return sum(r["hours"] * rates.get((pid, r["employee_id"]), 0.0)
               for r in env.once("ts365", lambda: env.repo.timesheets(env.day - timedelta(days=365), env.day))
               if r["project_id"] == pid)


def cost_near_estimate(env: Env, cfg) -> List[Dict[str, Any]]:
    """C1: hours times each contributor's rate is nearing the project's estimate."""
    rates = {(c["project_id"], c["employee_id"]): c["rate"] for c in env.repo.contributors() if c["rate"] > 0}
    out = []
    for p in env.live_projects():
        est = float(p.get("estimate") or 0)
        if est <= 0:
            continue
        cost = _cost(env, p["project_id"], rates)
        share = cost / est
        if share >= float(cfg["share"]):
            band = "over" if share >= 1 else f"{int(float(cfg['share']) * 100)}"
            c = _case(f"{p['project_id']}:{band}", f"{p['name']}: labour cost at {share:.0%} of the estimate",
                      "Hours logged times each contributor's hourly rate. Contributors with no rate are not "
                      "counted (see C2), so the real figure may be higher.",
                      [("Estimate", f"{est:,.0f}"), ("Cost so far", f"{cost:,.0f}"),
                       ("Open tasks", sum(1 for t in env.open_tasks() if t["project_id"] == p["project_id"]))],
                      label=p["name"], manager=p["manager_id"])
            c["context"]["metrics"] = {"share": round(share, 2)}  # 13 plan: the number a learned threshold compares
            out.append(c)
    return out


def client_over_plan(env: Env, cfg) -> List[Dict[str, Any]]:
    """C6: one client takes a far larger share of the hours than its share of the estimates."""
    days = int(cfg["days"])
    hours: Dict[str, float] = {}
    client_of = {p["project_id"]: (p["client"] or "").strip() for p in env.projects()}
    for r in env.repo.timesheets(env.day - timedelta(days=days), env.day):
        c = client_of.get(r["project_id"])
        if c:
            hours[c] = hours.get(c, 0.0) + r["hours"]
    est: Dict[str, float] = {}
    for p in env.live_projects():
        if p["client"]:
            est[p["client"]] = est.get(p["client"], 0.0) + float(p.get("estimate") or 0)
    th, te = sum(hours.values()), sum(est.values())
    items = []
    for c, h in sorted(hours.items(), key=lambda x: -x[1]):
        hs, es = h / th if th else 0, est.get(c, 0) / te if te else 0
        if th >= float(cfg["min_total_hours"]) and hs >= float(cfg["min_share"]) and hs >= float(cfg["ratio"]) * es:
            items.append(f"{c}: {hs:.0%} of hours, {es:.0%} of estimates")
    return _rollup(env, f"c6:{env.day:%Y-%m}", "{n} client(s) taking far more time than planned",
                   f"Share of all hours logged in the last {days} days compared with the share of project estimates.",
                   items, "Clients")


def who_can_take(env: Env, cfg) -> List[Dict[str, Any]]:
    """P13: suggest contributors who could take a task that is overdue or whose owner is away."""
    away_days: Dict[str, int] = {}
    for i in range(7):
        for e in env.on_leave(env.day + timedelta(days=i), full_day_only=True):
            away_days[e] = away_days.get(e, 0) + 1
    load: Dict[str, int] = {}
    for t in env.open_tasks():
        for e in t["assignee_ids"]:
            load[e] = load.get(e, 0) + 1
    out = []
    for p in env.live_projects():
        team = env.contributors().get(p["project_id"], set()) & env.active
        lines = []
        for t in env.open_tasks():
            if t["project_id"] != p["project_id"] or not t["assignee_ids"]:
                continue
            owner_away = all(away_days.get(e, 0) >= int(cfg["away_days"]) for e in t["assignee_ids"])
            late = t["due_date"] and t["due_date"] < env.day - timedelta(days=int(cfg["overdue_days"]))
            if not (owner_away or late):
                continue
            free = sorted((e for e in team if e not in t["assignee_ids"] and away_days.get(e, 0) == 0),
                          key=lambda e: (load.get(e, 0), e))[:3]
            if free:
                why = "owner away" if owner_away else f"overdue since {_d(t['due_date'])}"
                lines.append(f"{t['name']} ({why}): " + ", ".join(f"{env.name(e)} ({load.get(e, 0)} open)" for e in free))
        if lines:
            c = _case(f"{p['project_id']}:{env.day}", f"{p['name']}: who could take {len(lines)} stuck task(s)",
                      "Suggested from current workload and leave. Only a suggestion: nothing is reassigned.",
                      [("Suggestions", _list(lines, 5))], label=p["name"], manager=p["manager_id"])
            out.append(_draft(c, "\n".join(lines)))
    return out


# ================================================================ phase 1: leave
def _short_leaves(env: Env, emp: str, days: int) -> List[Dict[str, Any]]:
    since = env.day - timedelta(days=days)
    # approved leave only: a request nobody has decided yet is not counted against a person
    return [x for x in env.leaves() if x["employee_id"] == emp and x["status"] == "approved"
            and x["start_date"] >= since and (x["end_date"] - x["start_date"]).days <= 1]


def _next_to_off(env: Env, x: Dict[str, Any]) -> bool:
    before, after = x["start_date"] - timedelta(days=1), x["end_date"] + timedelta(days=1)
    off = lambda d: d.weekday() == 6 or d in env.holidays or not env.book.for_employee(x["employee_id"]).is_working_day(d)
    return off(before) or off(after)


def leave_next_to_off_days(env: Env, cfg) -> List[Dict[str, Any]]:
    """V10: frequent short leave right next to a Sunday or a holiday. To HR, worded neutrally."""
    out = []
    for emp in sorted(env.active):
        hits = [x for x in _short_leaves(env, emp, int(cfg["days"])) if _next_to_off(env, x)]
        if len(hits) >= int(cfg["min_count"]):
            c = _personal(env, emp, f"{emp}:{env.day:%Y-%m}", f"{env.name(emp)}: {len(hits)} short leaves next to "
                          "Sundays or holidays", f"In the last {cfg['days']} days. Often there is a good reason; "
                          "this is for a fair, private conversation if one is needed.",
                          [("Dates", _list([_d(x["start_date"]) for x in hits], 8))])
            c["context"]["metrics"] = {"count": len(hits)}
            out.append(c)
    return out


def better_leave_dates(env: Env, cfg) -> List[Dict[str, Any]]:
    """V9: a pending leave clashes with teammates or deadlines: suggest nearby dates with less impact."""
    out = []
    for x in env.leaves():
        emp = x["employee_id"]
        if x["status"] != "pending" or emp not in env.active or x["start_date"] <= env.day:
            continue
        length = (x["end_date"] - x["start_date"]).days
        now = _overlap(env, emp, x["start_date"], x["end_date"])
        score = len(now["away"]) + len(now["due"])
        if score < int(cfg["min_clash"]):
            continue
        best = None
        for shift in range(-int(cfg["search_days"]), int(cfg["search_days"]) + 1):
            s = x["start_date"] + timedelta(days=shift)
            if shift == 0 or s <= env.day or s.weekday() == 6 or s in env.holidays:
                continue
            o = _overlap(env, emp, s, s + timedelta(days=length))
            sc = len(o["away"]) + len(o["due"])
            if sc < score and (best is None or (sc, abs(shift)) < best[0]):
                best = ((sc, abs(shift)), s)
        if best:
            s = best[1]
            out.append(_personal(env, emp, f"{emp}:{x['leave_id']}", "Dates with less impact for your leave",
                                 f"{len(now['away'])} teammate(s) are away and {len(now['due'])} of your task(s) fall "
                                 f"due during your requested dates. {_d(s)} to {_d(s + timedelta(days=length))} "
                                 f"clashes less ({best[0][0]}). Only a suggestion: your request is unchanged.",
                                 [("Requested", f"{_d(x['start_date'])} - {_d(x['end_date'])}"),
                                  ("Suggested", f"{_d(s)} - {_d(s + timedelta(days=length))}")]))
    return out


def welcome_back(env: Env, cfg) -> List[Dict[str, Any]]:
    """V11: first working day after a long leave: what changed while you were away."""
    out = []
    for x in env.leaves():
        emp = x["employee_id"]
        if x["status"] != "approved" or emp not in env.active:
            continue
        if (x["end_date"] - x["start_date"]).days + 1 < int(cfg["min_days"]):
            continue
        back = x["end_date"] + timedelta(days=1)
        while not env.works_on(emp, back):
            back += timedelta(days=1)
        if back != env.day:
            continue
        start = datetime.combine(x["start_date"], datetime.min.time(), env.tz)
        mine = [t for t in env.open_tasks() if emp in t["assignee_ids"]]
        new = [t for t in mine if t["created_at"] and t["created_at"] >= start]
        late = [t for t in mine if t["due_date"] and t["due_date"] < env.day]
        soon = [t for t in mine if t["due_date"] and env.day <= t["due_date"] <= env.day + timedelta(days=7)]
        decided = [y for y in env.leaves() if y["employee_id"] == emp and y["updated_at"] and y["updated_at"] >= start
                   and y["leave_id"] != x["leave_id"] and y["status"] in ("approved", "rejected")]
        lines = [f"New tasks: {len(new)}"] + [f"  - {t['name']}" for t in new[:5]]
        lines += [f"Overdue now: {len(late)}"] + [f"  - {t['name']} (due {_d(t['due_date'])})" for t in late[:5]]
        lines += [f"Due this week: {len(soon)}"] + [f"  - {t['name']} ({_d(t['due_date'])})" for t in soon[:5]]
        if decided:
            lines.append(f"Requests decided while away: {len(decided)}")
        c = _personal(env, emp, f"{emp}:{x['leave_id']}", "Welcome back - here is what changed",
                      f"While you were away ({_d(x['start_date'])} to {_d(x['end_date'])}).",
                      [("New tasks", len(new)), ("Overdue", len(late)), ("Due this week", len(soon))])
        out.append(_draft(c, "\n".join(lines)))
    return out


def compoff_expiring(env: Env, cfg) -> List[Dict[str, Any]]:
    """O1: comp-off about to expire. Off until the company's validity (days) is entered: the app has no rule."""
    valid = int(cfg.get("valid_days") or 0) or int(getattr(env.rt.settings, "compoff_valid_days", 0) or 0)
    if valid <= 0:
        return []
    bal = {b["employee_id"]: float(b.get("compoff") or 0) for b in env.repo.balances()}
    out = []
    for r in env.repo.compoff_requests():
        emp, earned = r["employee_id"], r.get("approved_on") or r.get("work_date")
        if r["status"] not in ("approved", "accepted") or emp not in env.active or bal.get(emp, 0) <= 0 or not earned:
            continue
        earned = earned.astimezone(env.tz).date() if isinstance(earned, datetime) else earned
        expires = earned + timedelta(days=valid)
        if env.day <= expires <= env.day + timedelta(days=int(cfg["warn_days"])):
            out.append(_personal(env, emp, f"{emp}:{r['work_date']}", f"Comp-off earned on {_d(r['work_date'])} "
                                 f"expires {_d(expires)}", "Apply for it before then if you want to use it.",
                                 [("Balance", f"{bal[emp]:g} day(s)"), ("Expires", _d(expires))]))
    return out


def manager_away_approvals(env: Env, cfg) -> List[Dict[str, Any]]:
    """R3 (lite): a manager is on leave today while their team's requests wait. Naming a stand-in needs a
    field the application does not have, so L3 is told instead."""
    away = env.on_leave(env.day, full_day_only=True)
    reports: Dict[str, List[str]] = {}
    for emp, mgrs in env.repo.managers().items():
        for m in mgrs:
            reports.setdefault(m, []).append(emp)
    pend = [r for r in env.leaves() if r["status"] == "pending"]
    pend += [p for p in env.repo.all_permissions() if p["status"] == "pending"]
    pend += [c for c in env.repo.compoff_requests() if c["status"] == "pending"]
    items = []
    for m in sorted(away):
        waiting = [r for r in pend if r["employee_id"] in reports.get(m, [])]
        if waiting:
            items.append(f"{env.name(m)} is on leave; {len(waiting)} request(s) from their team waiting")
    return _rollup(env, f"r3:{env.day}", "{n} manager(s) away with requests waiting",
                   "Someone else needs to decide these today.", items, "Approvals")


# ============================================================ phase 1: approvals
def _context_card(env: Env, r: Dict[str, Any], kind: str) -> Dict[str, Any]:
    emp = r["employee_id"]
    if kind == "Leave":
        start, end = r["start_date"], r["end_date"]
    elif kind == "Permission":
        start = end = r["date"]
    else:
        start = end = r["work_date"]
    o = _overlap(env, emp, start, end) if start and end else {"away": set(), "due": []}
    b = _balance(env, emp)
    since = env.day - timedelta(days=90)
    taken = [x for x in env.leaves() if x["employee_id"] == emp and x["status"] == "approved" and x["start_date"] >= since]
    perms = [p for p in env.repo.all_permissions() if p["employee_id"] == emp and p["date"] >= since
             and p["status"] != "rejected"]
    facts = [("Request", f"{kind} {_d(start)}" + (f" - {_d(end)}" if end != start else "")),
             ("Balance", f"CL {b.get('cl', '-')}, SL {b.get('sl', '-')}, comp-off {b.get('compoff', '-')}"),
             ("Last 90 days", f"{len(taken)} leave(s), {len(perms)} permission(s)"),
             ("Team away then", _list([env.name(e) for e in sorted(o["away"])], 4) or "nobody"),
             ("Their tasks due then", _list([t["name"] for t in o["due"]], 3) or "none")]
    if kind == "Comp-off":
        att = env.repo.attendance_on(start).get(emp) if start else None
        facts.append(("Attendance that day", "checked in" if att and att.get("checkin_at") else "no check-in"))
    return facts


def leave_context(env: Env, cfg) -> List[Dict[str, Any]]:
    """V7: before approving a leave, the approver sees balance, team overlap and deadlines together."""
    out = []
    for x in env.leaves():
        if x["status"] != "pending" or x["employee_id"] not in env.active:
            continue
        out.append(_personal(env, x["employee_id"], f"{x['employee_id']}:{x['leave_id']}",
                             f"Before you decide: {env.name(x['employee_id'])}'s leave",
                             "Balance, overlap with the team and deadlines in one place. The decision stays in the Inbox.",
                             _context_card(env, x, "Leave")))
    return out


def request_context(env: Env, cfg) -> List[Dict[str, Any]]:
    """Q4: a context card for each pending permission and comp-off request."""
    out = []
    for p in env.repo.all_permissions():
        if p["status"] == "pending" and p["employee_id"] in env.active and p["date"] >= env.day:
            out.append(_personal(env, p["employee_id"], f"P:{p['employee_id']}:{p['code']}",
                                 f"Before you decide: {env.name(p['employee_id'])}'s permission",
                                 "History, balance and clashes in one place. The decision stays in the Inbox.",
                                 _context_card(env, p, "Permission")))
    for c in env.repo.compoff_requests():
        if c["status"] == "pending" and c["employee_id"] in env.active and c["work_date"]:
            out.append(_personal(env, c["employee_id"], f"C:{c['employee_id']}:{c['work_date']}",
                                 f"Before you decide: {env.name(c['employee_id'])}'s comp-off claim",
                                 "History, balance and attendance on the day claimed. The decision stays in the Inbox.",
                                 _context_card(env, c, "Comp-off")))
    return out


# ========================================================== phase 1: analytics
def _week_counts(env: Env, end: date) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for w in env.rt.store.workflows_in_range(end - timedelta(days=6), end, limit=20000):
        if w.get("drill"):
            continue
        row = out.setdefault(w["scenario_id"], {"n": 0, "people": set()})
        row["n"] += 1
        if w.get("employee_id"):
            row["people"].add(w["employee_id"])
    return out


def why_changed(env: Env, cfg) -> List[Dict[str, Any]]:
    """D3: a plain answer to "why did this change?" from this week's and last week's cases."""
    this, last = _week_counts(env, env.day - timedelta(days=1)), _week_counts(env, env.day - timedelta(days=8))
    names = {sid: getattr(sc, "name", sid) for sid, sc in env.sup.scenarios.items()}
    moves = []
    for sid in set(this) | set(last):
        a, b = last.get(sid, {"n": 0, "people": set()}), this.get(sid, {"n": 0, "people": set()})
        if abs(b["n"] - a["n"]) >= int(cfg["min_change"]):
            new_people = len(b["people"] - a["people"])
            moves.append((abs(b["n"] - a["n"]), f"{names.get(sid, sid)} ({sid}) went from {a['n']} to {b['n']}"
                          + (f", {new_people} of the people are new this week" if new_people else "")))
    moves.sort(key=lambda x: -x[0])
    if not moves:
        return []
    lines = [m for _, m in moves[:8]]
    c = _case(f"d3:{env.day}", f"What changed this week: {len(moves)} scenario(s) moved",
              "Compared with the week before. Counts of cases raised, from the agents' own records.",
              [("Biggest changes", _list(lines, 4))], label="Analytics")
    return [_draft(c, "\n".join(lines))]


def ignored_alerts(env: Env, cfg) -> List[Dict[str, Any]]:
    """D6: which alerts people ignore, so an L3 can retire or retune them."""
    since = env.now - timedelta(days=int(cfg["days"]))
    per: Dict[str, Dict[str, int]] = {}
    for n in env.rt.store.recent_notifications(20000):
        if n.get("status") != "sent" or not n.get("workflow_id") or not n.get("created_at") or n["created_at"] < since:
            continue
        m = re.match(r"WF-([A-Z0-9]+)-", str(n["workflow_id"]))
        if not m:
            continue
        row = per.setdefault(m.group(1), {"sent": 0, "read": 0, "acked": 0})
        row["sent"] += 1
        row["read"] += 1 if n.get("read_at") else 0
        row["acked"] += 1 if n.get("acked_at") else 0
    items = [f"{sid}: {r['sent']} sent, {r['read'] * 100 // r['sent']}% opened, {r['acked'] * 100 // r['sent']}% acted on"
             for sid, r in sorted(per.items(), key=lambda x: x[1]["read"] / x[1]["sent"])
             if r["sent"] >= int(cfg["min_sent"]) and r["read"] / r["sent"] < float(cfg["max_open_share"])]
    return _rollup(env, f"d6:{env.day:%Y-%m}", "{n} alert type(s) mostly ignored",
                   f"Over the last {cfg['days']} days. Consider retiring them or raising their threshold "
                   "(Playbook tab, or switch the scenario off).", items, "Alert quality")


# ===================================================== phase 2: snapshot checks
def end_date_moved(env: Env, cfg) -> List[Dict[str, Any]]:
    """P16: a project's end date moved repeatedly (from the agents' daily snapshots)."""
    snap = _snap(env)
    today = {p["project_id"]: p["end_date"].isoformat() if p["end_date"] else None for p in env.projects()}
    snap.record("project_end_dates", env.day, today)
    hist = snap.history("project_end_dates")
    out = []
    for p in env.live_projects():
        seq = [h.get(p["project_id"]) for _, h in hist if h.get(p["project_id"])]
        moves = [b for a, b in zip(seq, seq[1:]) if a != b]
        if len(moves) >= int(cfg["min_moves"]):
            out.append(_case(f"{p['project_id']}:{len(moves)}", f"{p['name']}: end date moved {len(moves)} times",
                             "Seen in the agents' daily snapshots. Who moved it is not recorded by the application.",
                             [("Dates", _list([_d(date.fromisoformat(x)) for x in [seq[0]] + moves], 6))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def phase_stuck(env: Env, cfg) -> List[Dict[str, Any]]:
    """P7: a task phase (plan, development, testing, deployment) unchanged for too long."""
    snap = _snap(env)
    snap.record("task_phases", env.day, {t["task_id"]: t.get("phases") or {} for t in env.open_tasks() if t["task_id"]})
    hist = snap.history("task_phases")
    out = []
    for p in env.live_projects():
        lines = []
        for t in env.open_tasks():
            if t["project_id"] != p["project_id"]:
                continue
            for ph, state in (t.get("phases") or {}).items():
                if state not in ("in progress", "pending"):
                    continue
                since = env.day
                for d, rows in reversed(hist):
                    if (rows.get(t["task_id"]) or {}).get(ph) == state:
                        since = d
                    else:
                        break
                days = (env.day - since).days
                if days >= int(cfg["stuck_days"]):
                    lines.append(f"{t['name']}: {ph} {state} for {days}+ days")
        if lines:
            out.append(_case(f"{p['project_id']}:{env.day:%Y-%W}", f"{p['name']}: {len(lines)} phase(s) not moving",
                             "Measured from the agents' daily snapshots.", [("Phases", _list(lines, 6))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def role_permission_changed(env: Env, cfg) -> List[Dict[str, Any]]:
    """R6: a role's permissions changed since the last snapshot. What changed, not who."""
    snap = _snap(env)
    now = {f"{r['role']}|{r['type']}|{r['key']}": r["enabled"] for r in env.repo.role_permissions()}
    prev = snap.previous("role_permissions", env.day)
    snap.record("role_permissions", env.day, now)
    if not prev:
        return []
    ch = diff(prev[1], now)
    lines = [f"{k.replace('|', ' ')}: {'on' if now[k] else 'off'}" for k in ch["changed"] + ch["added"]]
    lines += [f"{k.replace('|', ' ')}: removed" for k in ch["removed"]]
    return _rollup(env, f"r6:{env.day}", "{n} role permission change(s) since " + _d(prev[0]),
                   "Seen by comparing the agents' daily snapshots. The application does not record who changed them.",
                   lines, "Access")


def sensitive_settings_changed(env: Env, cfg) -> List[Dict[str, Any]]:
    """G5 (with 13.6, 17.3, 18 and 20.1 of the gap analysis): shift presets, allocation types, per-person
    allocation, comp-off balances and the FaceAuth switch, compared with the last snapshot."""
    snap = _snap(env)
    presets = {p["id"]: f"{p['name']} {p['start']}-{p['end']} {p['work_week']} grace {p['grace']} tol {p['tolerance']}"
               for p in env.repo.shift_presets()}
    bal = env.repo.balances()
    now = {"presets": presets,
           "allocation": {b["employee_id"]: b.get("allocation_type") for b in bal},
           "compoff": {b["employee_id"]: float(b.get("compoff") or 0) for b in bal},
           "faceauth": {e: env.people[e].get("faceauth_required", False) for e in env.active}}
    types = _feed(env, "allocation_types")
    if types is not None:
        now["types"] = {t["type"]: f"CL {t['cl']} SL {t['sl']} from {t['experience']}y" for t in types}
    prev = snap.previous("settings", env.day)
    snap.record("settings", env.day, now)
    if not prev:
        return []
    old, lines = prev[1], []
    for part, label in (("presets", "Shift preset"), ("types", "Allocation type"), ("allocation", "Allocation of"),
                        ("faceauth", "FaceAuth for")):
        ch = diff(old.get(part, {}), now.get(part, {}))
        for k in ch["changed"] + ch["added"]:
            who = env.name(k) if part in ("allocation", "faceauth") else k
            val = now[part][k]
            val = ("on" if val else "OFF") if part == "faceauth" else val
            lines.append(f"{label} {who}: {val}")
        lines += [f"{label} {k}: removed" for k in ch["removed"] if part in ("presets", "types")]
    # comp-off balance edits not explained by an approval (credit) or a comp-off leave (use)
    explained = {r["employee_id"] for r in env.repo.compoff_requests()
                 if r.get("approved_on") and r["approved_on"].astimezone(env.tz).date() >= prev[0]}
    explained |= {x["employee_id"] for x in env.leaves() if "comp" in str(x["leave_type"]).lower()
                  and x["created_at"] and x["created_at"].astimezone(env.tz).date() >= prev[0]}
    for emp, v in sorted(now["compoff"].items()):
        was = old.get("compoff", {}).get(emp)
        if was is not None and was != v and emp not in explained:
            lines.append(f"Comp-off balance of {env.name(emp)}: {was:g} -> {v:g} (no approval or comp-off leave)")
    return _rollup(env, f"g5:{env.day}", "{n} sensitive setting change(s) since " + _d(prev[0]),
                   "What changed, from the agents' daily snapshots. The application does not record who made the change.",
                   lines, "Settings")


def bulk_drop(env: Env, cfg) -> List[Dict[str, Any]]:
    """G4 (with 9.7-9.8 and 1.13-1.15): record counts dropped sharply in a day: bulk delete, purge, archive cleared."""
    snap = _snap(env)
    counts = {"employees": len(env.people), "projects": len(env.projects()), "clients": len(env.repo.clients()),
              "tasks": len(env.tasks())}
    arch = _feed(env, "deleted_employees")
    if arch is not None:
        counts["deleted-employee archive"] = len(arch)
    prev = snap.previous("counts", env.day)
    snap.record("counts", env.day, counts)
    lines = []
    if prev:
        for k, v in counts.items():
            was = prev[1].get(k)
            if was and was - v >= int(cfg["min_drop"]) and (was - v) / was >= float(cfg["share"]):
                lines.append(f"{k}: {was} -> {v}")
    status = _feed(env, "backup_status") or {}
    for h in (status.get("history") or [])[:3]:
        at = _local(env, h.get("at"))
        if at and at.date() >= env.day - timedelta(days=1) and (h.get("purged") or 0) > 0:
            lines.append(f"backup purge on {_d(at.date())}: {h['purged']} old row(s) removed")
    return _rollup(env, f"g4:{env.day}", "{n} sharp drop(s) in records", "Compared with the last daily snapshot. "
                   "Check this was an intended bulk delete or purge.", lines, "Data")


def face_skipped(env: Env, cfg) -> List[Dict[str, Any]]:
    """F3: one person's face verification is repeatedly overdue or missed."""
    snap = _snap(env)
    today = {e: p.get("face_alert") for e, p in env.people.items() if p.get("faceauth_required")}
    snap.record("face_alerts", env.day, today)
    days = int(cfg["days"])
    hits: Dict[str, int] = {}
    for d, rows in snap.history("face_alerts"):
        if d > env.day - timedelta(days=days):
            for e, lvl in rows.items():
                if lvl in ("missed", "overdue"):
                    hits[e] = hits.get(e, 0) + 1
    return [_personal(env, e, f"{e}:{env.day:%Y-%W}", f"{env.name(e)}: face verification missed on {n} day(s)",
                      f"In the last {days} days. Check the camera or device before treating it as a conduct issue.",
                      [("Days", n)])
            for e, n in sorted(hits.items()) if n >= int(cfg["min_days"]) and e in env.active]


def leave_reset_check(env: Env, cfg) -> List[Dict[str, Any]]:
    """V14 (gap 12.31): early July, check the 1 July leave reset actually ran."""
    snap = _snap(env)
    snap.record("balances", env.day, {b["employee_id"]: [b.get("cl"), b.get("sl")] for b in env.repo.balances()})
    if env.day.month != 7 or not 2 <= env.day.day <= 7:
        return []
    june = [h for d, h in snap.history("balances") if d.month == 6 and d.year == env.day.year]
    if not june:
        return []
    before = june[-1]
    now = {b["employee_id"]: [b.get("cl"), b.get("sl")] for b in env.repo.balances() if b["employee_id"] in env.active}
    same = [e for e, v in now.items() if before.get(e) == v]
    if now and len(same) / len(now) >= float(cfg["share"]):
        return [_case(f"v14:{env.day.year}", "The 1 July leave reset may not have run",
                      f"{len(same)} of {len(now)} balances are unchanged since June. Check Admin, Leave reset status.",
                      [("Unchanged", len(same))], label="Leave")]
    return []


# ======================================================== phase 3: new reads
def phase_out_of_order(env: Env, cfg) -> List[Dict[str, Any]]:
    """P8: a later phase started while an earlier one is still open."""
    out = []
    for p in env.live_projects():
        lines = []
        for t in env.open_tasks():
            ph = t.get("phases") or {}
            if t["project_id"] != p["project_id"] or not ph:
                continue
            for i, later in enumerate(PHASE_ORDER):
                if ph.get(later) in WORKING_PHASE:
                    open_before = [e for e in PHASE_ORDER[:i] if ph.get(e, "open") == "open"]
                    if open_before:
                        lines.append(f"{t['name']}: {later} started, {', '.join(open_before)} still open")
                        break
        if lines:
            out.append(_case(f"{p['project_id']}:{env.day:%Y-%W}", f"{p['name']}: {len(lines)} task(s) with phases out of order",
                             "Update the earlier phase, or check the work really skipped it.", [("Tasks", _list(lines, 6))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def _latlng(text: str) -> Optional[tuple]:
    m = re.search(r"(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)", text or "")
    return (float(m.group(1)), float(m.group(2))) if m else None


def _km(a: tuple, b: tuple) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _place(text: str) -> str:
    """Coarse place only: coordinates rounded to about 10 km, or the last part of an address."""
    ll = _latlng(text)
    if ll:
        return f"{round(ll[0], 1)},{round(ll[1], 1)}"
    return (text or "").split(",")[-1].strip().lower()


def _locations_on(env: Env) -> bool:
    return bool(getattr(env.rt.settings, "location_checks", False))


def location_far(env: Env, cfg) -> List[Dict[str, Any]]:
    """A10: check-in far from the person's usual place. Off unless AGENTS_LOCATION_CHECKS=true (privacy review)."""
    if not _locations_on(env):
        return []
    rows = env.repo.login_locations(int(cfg["days"]), env.day)
    out = []
    by: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if r["location"] and r["employee_id"] in env.active:
            by.setdefault(r["employee_id"], []).append(r)
    for emp, rs in sorted(by.items()):
        past = [r for r in rs if r["date"] < env.day]
        today = [r for r in rs if r["date"] == env.day]
        if len(past) < int(cfg["min_history"]) or not today:
            continue
        pts = [_latlng(r["location"]) for r in past if _latlng(r["location"])]
        cur = _latlng(today[-1]["location"])
        far = False
        if cur and pts:
            lat = sorted(p[0] for p in pts)[len(pts) // 2]
            lng = sorted(p[1] for p in pts)[len(pts) // 2]
            far = _km(cur, (lat, lng)) >= float(cfg["km"])
        elif not cur:
            far = _place(today[-1]["location"]) not in {_place(r["location"]) for r in past}
        if far:
            out.append(_personal(env, emp, f"{emp}:{env.day}", f"{env.name(emp)} checked in from an unusual place",
                                 "Far from where this person usually checks in. It may be travel or remote work; "
                                 "only the coarse place is compared.",
                                 [("Usual place", _place(past[-1]["location"])), ("Today", _place(today[-1]["location"]))]))
    return out


def unusual_login(env: Env, cfg) -> List[Dict[str, Any]]:
    """F7: a session started at an unusual hour for this person. Off unless AGENTS_LOCATION_CHECKS=true."""
    if not _locations_on(env):
        return []
    rows = [r for r in env.repo.login_locations(int(cfg["days"]), env.day) if r.get("at") and r["employee_id"] in env.active]
    hours: Dict[str, List[int]] = {}
    for r in rows:
        if r["date"] < env.day:
            hours.setdefault(r["employee_id"], []).append(r["at"].hour)
    out = []
    for r in rows:
        emp, past = r["employee_id"], hours.get(r["employee_id"], [])
        if r["date"] != env.day or len(past) < int(cfg["min_history"]):
            continue
        h = r["at"].hour
        if (h < int(cfg["night_end"]) or h >= int(cfg["night_start"])) and not (min(past) - 1 <= h <= max(past) + 1):
            out.append(_personal(env, emp, f"{emp}:{env.day}", f"{env.name(emp)} started a session at {r['at']:%H:%M}",
                                 "Outside the hours this person normally works. Confirm it was them.",
                                 [("Usual hours", f"{min(past):02d}:00-{max(past) + 1:02d}:00")]))
    return out


# ============================================== phase 4: the application's feed
def timesheet_waiting(env: Env, cfg) -> List[Dict[str, Any]]:
    """H9: a submitted timesheet week has not been decided."""
    rows = _feed(env, "timesheet_submissions") or []
    weeks: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        if r["status"] != "pending" or not r.get("date"):
            continue
        d = date.fromisoformat(r["date"][:10])
        weeks.setdefault((r["employee_id"], d - timedelta(days=d.weekday())), []).append(r)
    out = []
    for (emp, wk), rs in sorted(weeks.items()):
        sub = min((_local(env, r.get("submitted_at")) for r in rs if r.get("submitted_at")), default=None)
        if not sub or emp not in env.active:
            continue
        waited = _working_days_between(env, sub.date(), env.day)
        if waited >= int(cfg["working_days"]):
            c = _personal(env, emp, f"{emp}:{wk}", f"{env.name(emp)}'s timesheet for the week of {_d(wk)} "
                          f"waiting {waited} working days", "Submitted and not yet approved or rejected (Inbox, Timesheet).",
                          [("Submitted", _d(sub.date())), ("Hours", f"{sum(float(r.get('hours') or 0) for r in rs):g}")])
            c["escalate"] = waited >= int(cfg["escalate_days"])
            out.append(c)
    return out


def timesheet_rejected(env: Env, cfg) -> List[Dict[str, Any]]:
    """H10: a rejected timesheet week has not been resubmitted."""
    rows = _feed(env, "timesheet_submissions") or []
    by: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rows:
        if r.get("date"):
            d = date.fromisoformat(r["date"][:10])
            by.setdefault((r["employee_id"], d - timedelta(days=d.weekday())), []).append(r)
    out = []
    for (emp, wk), rs in sorted(by.items()):
        rej = [r for r in rs if r["status"] == "rejected" and r.get("decided_at")]
        if not rej or any(r["status"] in ("pending", "accepted", "approved") for r in rs) or emp not in env.active:
            continue
        when = max(_local(env, r["decided_at"]) for r in rej)
        if when and (env.day - when.date()).days >= int(cfg["days"]):
            out.append(_personal(env, emp, f"{emp}:{wk}", f"Your timesheet for the week of {_d(wk)} was rejected",
                                 f"It was sent back on {_d(when.date())} and has not been resubmitted. Open My Timesheet, "
                                 "correct it and submit again.", [("Week", _d(wk))]))
    return out


def attendance_not_submitted(env: Env, cfg) -> List[Dict[str, Any]]:
    """A13: last month's attendance report not submitted after the cutoff day."""
    if env.day.day < int(cfg["cutoff_day"]):
        return []
    last = (env.day.replace(day=1) - timedelta(days=1))
    done = {r["employee_id"] for r in env.repo.attendance_submissions()
            if (r["year"], r["month"]) == (last.year, last.month) and r["status"] in ("pending", "approved", "accepted")}
    out = []
    for emp in sorted(env.active - done):
        doj = env.people[emp].get("doj")
        if doj and doj > last:
            continue
        out.append(_personal(env, emp, f"{emp}:{last:%Y-%m}", f"Your {last:%B} attendance has not been submitted",
                             "Submit it from My Attendance so it can be approved for payroll.", [("Month", f"{last:%B %Y}")]))
    return out


def attendance_report_waiting(env: Env, cfg) -> List[Dict[str, Any]]:
    """A13B (gap 23.5): a submitted attendance report has not been decided."""
    items = []
    for r in env.repo.attendance_submissions():
        if r["status"] != "pending" or not r.get("changed_at"):
            continue
        waited = _working_days_between(env, r["changed_at"].date(), env.day)
        if waited >= int(cfg["working_days"]):
            items.append(f"{env.name(r['employee_id'])}: {r['year']}-{r['month']:02d}, {waited} working days")
    return _rollup(env, f"a13b:{env.day}", "{n} attendance report(s) waiting for a decision",
                   "Submitted from My Attendance and not yet approved or rejected (Inbox, Attendance Report).",
                   items, "Approvals")


def timer_prefill(env: Env, cfg) -> List[Dict[str, Any]]:
    """H11: timer history shows more time than the timesheet: prepare the missing lines to confirm.
    Nothing is saved; the person enters what is right."""
    rows = _feed(env, "timer_history")
    if rows is None:
        return []
    start = env.day - timedelta(days=int(cfg["days"]))
    timed: Dict[tuple, float] = {}
    for r in rows:
        a, b = _local(env, r.get("start")), _local(env, r.get("end"))
        if a and b and b > a and start <= a.date() < env.day:
            k = (r["employee_id"], a.date())
            timed[k] = timed.get(k, 0.0) + min((b - a).total_seconds() / 3600, 16)
    logged = env.logged(start, env.day)
    per: Dict[str, List[str]] = {}
    for (emp, d), h in sorted(timed.items()):
        gap = h - logged.get((emp, d), 0.0)
        if emp in env.active and gap >= float(cfg["min_gap_hours"]):
            per.setdefault(emp, []).append(f"{d:%a %d %b}: timer {h:.1f}h, logged {logged.get((emp, d), 0.0):g}h")
    out = []
    for emp, lines in per.items():
        c = _personal(env, emp, f"{emp}:{env.day:%Y-%W}", f"{len(lines)} day(s) where your timer ran longer than you logged",
                      "These lines are prepared from your timer history. Check them and enter what is right in My "
                      "Timesheet; nothing has been changed.", [("Days", _list(lines, 4))])
        out.append(_draft(c, "\n".join(lines)))
    return out


FREQ_DAYS = {"daily": 1, "weekly": 7, "fortnightly": 14, "monthly": 31, "quarterly": 92}


def backup_problem(env: Env, cfg) -> List[Dict[str, Any]]:
    """G2: the last backup failed, or is older than the schedule allows."""
    st = _feed(env, "backup_status")
    if not st or st.get("enabled") is False:
        return []
    last = st.get("last_backup_date")
    lastd = date.fromisoformat(str(last)[:10]) if last else None
    allowed = int(st.get("interval_days") or FREQ_DAYS.get(str(st.get("frequency") or "monthly"), 31)) + int(cfg["grace_days"])
    problems = []
    if str(st.get("last_backup_status") or "").lower() == "failed":
        problems.append("The last backup run failed")
    if not lastd:
        problems.append("No backup has ever been recorded")
    elif (env.day - lastd).days > allowed:
        problems.append(f"The last backup is {(env.day - lastd).days} days old (schedule: {st.get('frequency')})")
    if not problems:
        return []
    return [_case(f"g2:{env.day}", problems[0], "Admin Dashboard, Backup: run it now or check the log.",
                  [("Problems", _list(problems)), ("Last backup", _d(lastd))], label="Backup")]


def running_timer_past_shift(env: Env, cfg) -> List[Dict[str, Any]]:
    """K15 through the feed: a task timer still running well after the person's shift ended."""
    rows = _feed(env, "running_timers")
    if rows is None:
        return []
    out = []
    for r in rows:
        emp, start = r["employee_id"], _local(env, r.get("start"))
        if emp not in env.active or not start:
            continue
        end = env.book.for_employee(emp).end_at(env.day, env.tz)
        if start < end and env.now >= end + timedelta(minutes=int(cfg["after_minutes"])):
            out.append(_personal(env, emp, f"{emp}:{env.day}", "Your task timer is still running",
                                 f"Your shift ended at {end:%H:%M} and a timer started at {start:%H:%M} is still on. "
                                 "Stop it if you have finished, so the hours stay right.",
                                 [("Started", start.strftime("%d %b %H:%M"))]))
    return out


# ================================================================ phase 5: drafts
def daily_status_draft(env: Env, cfg) -> List[Dict[str, Any]]:
    """K14: draft today's status update from the timesheet logs. The person copies and edits it."""
    by: Dict[str, Dict[str, float]] = {}
    for r in env.repo.timesheets(env.day, env.day):
        if r["employee_id"] in env.active and r["hours"]:
            t = by.setdefault(r["employee_id"], {})
            t[r["task_name"] or r["task_id"] or "Other"] = t.get(r["task_name"] or r["task_id"] or "Other", 0.0) + r["hours"]
    done_today = {}
    for t in env.tasks():
        if t["status"] in DONE and t["updated_at"] and t["updated_at"].astimezone(env.tz).date() == env.day:
            for e in t["assignee_ids"]:
                done_today.setdefault(e, []).append(t["name"])
    out = []
    for emp, tasks in sorted(by.items()):
        lines = [f"Status for {_d(env.day)}:"] + [f"- {n}: {h:g}h" for n, h in sorted(tasks.items(), key=lambda x: -x[1])]
        if done_today.get(emp):
            lines.append("Completed: " + ", ".join(done_today[emp]))
        nxt = sorted((t for t in env.open_tasks() if emp in t["assignee_ids"] and t["due_date"]), key=lambda t: t["due_date"])[:3]
        if nxt:
            lines.append("Next: " + ", ".join(t["name"] for t in nxt))
        c = _personal(env, emp, f"{emp}:{env.day}", "Your status update is drafted",
                      "Prepared from today's logged time. Copy it, edit it and send it yourself.",
                      [("Hours today", f"{sum(tasks.values()):g}h")])
        out.append(_draft(c, "\n".join(lines)))
    return out


def morning_plan(env: Env, cfg) -> List[Dict[str, Any]]:
    """K13: a suggested order for today's tasks: overdue first, then due today, then priority and due date."""
    checked = {e for e, s in env.repo.attendance_on(env.day).items() if s.get("checkin_at")}
    rank = {"high": 0, "medium": 1, "low": 2}
    out = []
    for emp in sorted(checked & env.active):
        mine = [t for t in env.open_tasks() if emp in t["assignee_ids"]]
        if len(mine) < int(cfg["min_tasks"]):
            continue
        mine.sort(key=lambda t: (0 if t["due_date"] and t["due_date"] < env.day else 1 if t["due_date"] == env.day else 2,
                                 rank.get(str(t.get("priority") or "").lower(), 1), t["due_date"] or date.max))
        lines = [f"{i + 1}. {t['name']}" + (f" (due {_d(t['due_date'])})" if t["due_date"] else "") for i, t in enumerate(mine[:8])]
        c = _personal(env, emp, f"{emp}:{env.day}", "A suggested order for today",
                      "Overdue first, then due today, then by priority. Only a suggestion.", [("Tasks", len(mine))])
        out.append(_draft(c, "\n".join(lines)))
    return out


def client_month_summary(env: Env, cfg) -> List[Dict[str, Any]]:
    """C5: last month's hours and progress per client, drafted for the project manager."""
    if env.day.day > int(cfg["by_day"]):
        return []
    end = env.day.replace(day=1) - timedelta(days=1)
    start = end.replace(day=1)
    sheets = env.repo.timesheets(start, end)
    out = []
    by_client: Dict[str, List[Dict[str, Any]]] = {}
    for p in env.projects():
        if p["client"]:
            by_client.setdefault(p["client"], []).append(p)
    for client, ps in sorted(by_client.items()):
        lines, total = [f"{client}: {start:%B %Y}"], 0.0
        for p in ps:
            h = sum(r["hours"] for r in sheets if r["project_id"] == p["project_id"])
            closed = sum(1 for t in env.tasks() if t["project_id"] == p["project_id"] and t["status"] in DONE
                         and t["updated_at"] and start <= t["updated_at"].astimezone(env.tz).date() <= end)
            opened = sum(1 for t in env.open_tasks() if t["project_id"] == p["project_id"])
            if h or closed:
                total += h
                lines.append(f"- {p['name']}: {h:.1f}h, {closed} task(s) closed, {opened} open")
        if total:
            mgr = next((p["manager_id"] for p in ps if p["manager_id"]), None)
            c = _case(f"{client}:{start:%Y-%m}", f"{client}: {start:%B} summary drafted",
                      "Hours and progress, prepared for you to check and send yourself.",
                      [("Hours", f"{total:.1f}")], label=client, manager=mgr)
            out.append(_draft(c, "\n".join(lines)))
    return out


def team_week_summary(env: Env, cfg) -> List[Dict[str, Any]]:
    """H12: last week per team, unusual rows first, drafted for the manager who approves timesheets."""
    end = env.day - timedelta(days=env.day.weekday() + 1)
    start = end - timedelta(days=6)
    logged = env.logged(start, end)
    teams: Dict[str, List[str]] = {}
    for emp, mgrs in env.repo.managers().items():
        if emp in env.active and mgrs:
            teams.setdefault(mgrs[0], []).append(emp)
    out = []
    for mgr, members in sorted(teams.items()):
        rows = []
        for emp in sorted(members):
            days = {d: h for (e, d), h in logged.items() if e == emp}
            total = sum(days.values())
            flags = []
            sh = env.shift_hours(emp) or 9
            if any(h > sh + 0.5 for h in days.values()):
                flags.append("a day over shift")
            if any(emp in env.on_leave(d, full_day_only=True) for d in days):
                flags.append("hours on a leave day")
            work = [start + timedelta(days=i) for i in range(7) if env.works_on(emp, start + timedelta(days=i))
                    and emp not in env.on_leave(start + timedelta(days=i), full_day_only=True)]
            if work and total < 0.5 * sh * len(work):
                flags.append("under half the expected hours")
            rows.append((bool(flags), f"{env.name(emp)}: {total:.1f}h" + (f" - {', '.join(flags)}" if flags else "")))
        rows.sort(key=lambda x: not x[0])
        lines = [f"Week of {_d(start)}"] + [r for _, r in rows]
        c = _case(f"{mgr}:{start}", f"Your team's week of {_d(start)} summarised",
                  f"{sum(1 for f, _ in rows if f)} of {len(rows)} people have something unusual, listed first.",
                  [("People", len(rows))], label=f"{env.name(mgr)}'s team", manager=mgr)
        out.append(_draft(c, "\n".join(lines)))
    return out


def task_list_draft(env: Env, cfg) -> List[Dict[str, Any]]:
    """P15: a new project with a description and no tasks: a task list drafted from the description.
    Templated: one task per sentence or bullet. A language model is not used (decision 6)."""
    has_tasks = {t["project_id"] for t in env.tasks()}
    out = []
    for p in env.live_projects():
        desc = p.get("description") or ""
        if p["project_id"] in has_tasks or len(desc) < 20:
            continue
        if p["start_date"] and (env.day - p["start_date"]).days > int(cfg["max_age_days"]):
            continue
        parts = [s.strip(" -*•\t") for s in re.split(r"[\n\r]+|(?<=[.;])\s+", desc) if len(s.strip(" -*•\t")) > 3]
        if not parts:
            continue
        lines = [f"{i + 1}. {s[:120]}" for i, s in enumerate(parts[:15])]
        c = _case(p["project_id"], f"{p['name']}: a starting task list is drafted",
                  "One task per point in the project description. Edit and create the ones you want.",
                  [("Draft tasks", len(lines))], label=p["name"], manager=p["manager_id"])
        out.append(_draft(c, "\n".join(lines)))
    return out


# ===================================================================== interns
def _interns(env: Env) -> List[Dict[str, Any]]:
    flagged = {e for e, p in env.people.items() if "intern" in str(p.get("flag") or "").lower()}
    rows = env.once("interns", env.repo.intern_records)
    for r in rows:
        r["flagged"] = r["employee_id"] in flagged
    return rows


def intern_phase_ending(env: Env, cfg) -> List[Dict[str, Any]]:
    """I1: an internship, training or probation phase ends within N days."""
    out = []
    for r in _interns(env):
        emp = r["employee_id"]
        for ph in r["phases"]:
            if ph["end"] and env.day <= ph["end"] <= env.day + timedelta(days=int(cfg["days"])) and emp in env.active:
                out.append(_personal(env, emp, f"{emp}:{ph['name']}:{ph['end']}",
                                     f"{env.name(emp)}: {ph['name'].lower()} ends {_d(ph['end'])}",
                                     "Decide the next step (continue, extend, convert or end) before then.",
                                     [("Phase", ph["name"]), ("Ends", _d(ph["end"]))]))
    return out


def intern_no_decision(env: Env, cfg) -> List[Dict[str, Any]]:
    """I2: a phase ended and nothing follows it: no next phase started, and still flagged intern."""
    out = []
    for r in _interns(env):
        emp, ph = r["employee_id"], [p for p in r["phases"] if p["end"]]
        ended = [p for p in ph if p["end"] < env.day]
        if not ended or emp not in env.active or not r["flagged"]:
            continue
        last = max(ended, key=lambda p: p["end"])
        later = [p for p in r["phases"] if p["start"] and p["start"] > last["end"] - timedelta(days=1) and p is not last]
        if not later and (env.day - last["end"]).days >= int(cfg["grace_days"]):
            c = _personal(env, emp, f"{emp}:{last['name']}", f"{env.name(emp)}: {last['name'].lower()} ended, "
                          "no next step recorded", f"It ended on {_d(last['end'])}. What was decided?",
                          [("Phase", last["name"]), ("Ended", _d(last["end"]))])
            c["ask_who"] = [p["employee_id"] for p in env.sup.ask("employee", "hr_admins", {})[:3]]
            out.append(c)
    return out


def intern_salary_missing(env: Env, cfg) -> List[Dict[str, Any]]:
    """I3: a paid phase starts soon (or has started) with no salary filled in."""
    out = []
    for r in _interns(env):
        for ph in r["phases"]:
            if ph["paid"] and ph["start"] and ph["start"] <= env.day + timedelta(days=int(cfg["days"])) \
                    and (not ph["end"] or ph["end"] >= env.day) and not ph["salary"] and r["employee_id"] in env.active:
                out.append(_personal(env, r["employee_id"], f"{r['employee_id']}:{ph['name']}",
                                     f"{env.name(r['employee_id'])}: {ph['name'].lower()} has no salary entered",
                                     "The phase is paid. Fill the salary in the intern record (Interns, Edit Phases).",
                                     [("Phase", ph["name"]), ("Starts", _d(ph["start"]))]))
    return out


def probation_review_pack(env: Env, cfg) -> List[Dict[str, Any]]:
    """I4: probation ends soon: attendance and task history gathered for the review, for the manager."""
    out = []
    for r in _interns(env):
        emp = r["employee_id"]
        prob = next((p for p in r["phases"] if p["name"] == "Probation" and p["end"]), None)
        if not prob or emp not in env.active or not env.day <= prob["end"] <= env.day + timedelta(days=int(cfg["days"])):
            continue
        start = prob["start"] or prob["end"] - timedelta(days=90)
        att = [a for a in env.attendance(max(1, (env.day - start).days)) if a["employee_id"] == emp and a["date"] >= start]
        late = sum(1 for a in att if a.get("checkin_at") and (a["checkin_at"] - env.book.for_employee(emp).start_at(
            a["date"], env.tz)).total_seconds() / 60 > env.book.for_employee(emp).grace_minutes)
        tasks = [t for t in env.tasks() if emp in t["assignee_ids"]]
        done = sum(1 for t in tasks if t["status"] in DONE)
        overdue = sum(1 for t in tasks if t["status"] not in DONE and t["due_date"] and t["due_date"] < env.day)
        hours = sum(h for (e, d), h in env.logged(start, env.day).items() if e == emp)
        lines = [f"Probation review: {env.name(emp)} ({_d(start)} to {_d(prob['end'])})",
                 f"Days with attendance: {len(att)}", f"Late arrivals: {late}", f"Hours logged: {hours:.1f}",
                 f"Tasks completed: {done}", f"Tasks overdue: {overdue}"]
        c = _personal(env, emp, f"{emp}:{prob['end']}", f"Probation review pack for {env.name(emp)}",
                      "Facts gathered for the review meeting. The decision is yours.",
                      [("Probation ends", _d(prob["end"])), ("Tasks done", done), ("Late days", late)])
        out.append(_draft(c, "\n".join(lines)))
    return out


def intern_record_problems(env: Env, cfg) -> List[Dict[str, Any]]:
    """I5 (with 1.29): intern records that do not match the employee records."""
    items = []
    for r in _interns(env):
        emp = r["employee_id"]
        if emp not in env.people:
            items.append(f"Intern record {r['intern_id'] or '-'} points to {emp or 'no employee'}, which does not exist")
            continue
        post = next((p for p in r["phases"] if p["name"] == "Post probation" and p["end"]), None)
        if post and post["end"] < env.day and r["flagged"]:
            items.append(f"{env.name(emp)}: post probation ended {_d(post['end'])}, still flagged Intern "
                         "(conversion happens only when the intern page is opened)")
    for e, p in env.people.items():
        des = str(p.get("designation") or "").lower()
        flag = str(p.get("flag") or "").lower()
        if e in env.active and ("intern" in des) != ("intern" in flag):
            items.append(f"{env.name(e)}: designation '{p.get('designation')}' but flag '{p.get('flag')}'")
    return _rollup(env, f"i5:{env.day:%Y-%W}", "{n} intern record problem(s)",
                   "Records that disagree. Conversion to Employee is silent in the application.", items, "Interns")


# ======================================================== gaps: removals and rules
def deleted_leftovers(env: Env, cfg) -> List[Dict[str, Any]]:
    """E4 (with 1.10 and 1.30): records left behind by people no longer in the employee list."""
    gone = set()
    items = []
    for a in env.repo.accounts():
        if a["employee_id"] not in env.people and a["status"] == "active":
            gone.add(a["employee_id"])
            items.append(f"{a['employee_id']}: login still active")
    for t in env.open_tasks():
        for e in t["assignee_ids"]:
            if e not in env.people:
                items.append(f"{e}: open task '{t['name']}'")
    for a in env.repo.assets_all():
        if a["employee_id"] and a["employee_id"] not in env.people:
            items.append(f"{a['employee_id']}: holds {a['asset_id']} {a['name']}")
    for emp, mgrs in env.repo.managers().items():
        for m in mgrs:
            if m not in env.people and emp in env.active:
                items.append(f"{m}: still manager of {env.name(emp)}")
    for pid, people in env.contributors().items():
        for e in people:
            if e not in env.people and any(p["project_id"] == pid for p in env.live_projects()):
                items.append(f"{e}: still a contributor on {env.project_name(pid)}")
    return _rollup(env, f"e4:{env.day:%Y-%W}", "{n} record(s) left behind by deleted employees",
                   "Deleting an employee removes only the employee record. Close or reassign these.", items, "Employees")


def work_anniversary(env: Env, cfg) -> List[Dict[str, Any]]:
    """E5 (anniversaries only: the application stores no birth date)."""
    out = []
    for emp in sorted(env.active):
        doj = env.people[emp].get("doj")
        if not doj or doj.year >= env.day.year:
            continue
        try:
            this = doj.replace(year=env.day.year)
        except ValueError:
            this = date(env.day.year, 3, 1)
        if env.day <= this <= env.day + timedelta(days=int(cfg["days"])):
            years = env.day.year - doj.year
            out.append(_personal(env, emp, f"{emp}:{env.day.year}", f"{env.name(emp)}: {years} year(s) on {_d(this)}",
                                 "A work anniversary is coming up.", [("Joined", _d(doj))]))
    return out


def tasks_under_closed_project(env: Env, cfg) -> List[Dict[str, Any]]:
    """T1 (gap 9.9 / 5.3): open tasks under a completed or cancelled project are hidden from everyone."""
    closed = {p["project_id"]: p for p in env.projects() if p["status"] in CLOSED_PROJECT}
    out = []
    for pid, p in sorted(closed.items()):
        stuck = [t for t in env.open_tasks() if t["project_id"] == pid]
        if stuck:
            out.append(_case(pid, f"{p['name']} is {p['status']} with {len(stuck)} open task(s)",
                             "These tasks no longer show in anyone's My Tasks. Close them or reopen the project.",
                             [("Tasks", _list([t["name"] for t in stuck]))], label=p["name"], manager=p["manager_id"]))
    return out


def assignee_not_contributor(env: Env, cfg) -> List[Dict[str, Any]]:
    """T2 (gap 9.14 / 9.17): an open task assigned to someone who is not (or no longer) a contributor."""
    out = []
    for p in env.live_projects():
        team = env.contributors().get(p["project_id"], set())
        if not team:
            continue
        bad = [f"{t['name']}: {env.name(e)}" for t in env.open_tasks() if t["project_id"] == p["project_id"]
               for e in t["assignee_ids"] if e not in team]
        if bad:
            out.append(_case(f"{p['project_id']}:{env.day:%Y-%W}", f"{p['name']}: tasks assigned outside the team",
                             "The assignee is not a contributor, so the task may be invisible to them or a contributor "
                             "was removed without handing over.", [("Tasks", _list(bad))],
                             label=p["name"], manager=p["manager_id"]))
    return out


def client_missing(env: Env, cfg) -> List[Dict[str, Any]]:
    """C7 (gap 8.4): projects that name a client with no client record (deleted or misspelt)."""
    known = {c["name"].lower() for c in env.repo.clients()} | {c["company"].lower() for c in env.repo.clients()}
    items = [f"{p['name']}: client '{p['client']}'" for p in env.live_projects()
             if p["client"] and p["client"].lower() not in known]
    return _rollup(env, f"c7:{env.day:%Y-%W}", "{n} project(s) whose client no longer exists",
                   "Deleting a client does not check the projects that use it.", items, "Clients")


def approver_not_manager(env: Env, cfg) -> List[Dict[str, Any]]:
    """L1 (gap 2.11 / 23.1): requests decided by someone other than the person's reporting manager or an admin."""
    since = env.now - timedelta(days=int(cfg["days"]))
    mgrs = env.repo.managers()
    items = []
    for x in env.leaves():
        who, emp = x.get("approver_id"), x["employee_id"]
        if x["status"] in ("approved", "rejected") and who and x["updated_at"] and x["updated_at"] >= since \
                and who != emp and who not in mgrs.get(emp, []) and env.level.get(who) not in ("L3", "L5") and mgrs.get(emp):
            items.append(f"leave {x['leave_id']} of {env.name(emp)}: decided by {env.name(who)}, "
                         f"manager is {env.name(mgrs[emp][0])}")
    return _rollup(env, f"l1:{env.day:%Y-%W}", "{n} request(s) decided by someone other than the reporting manager",
                   "The application lets any manager decide. The agents tell the reporting manager. "
                   "Decide which rule is right.", items, "Approvals")


def leave_over_holiday(env: Env, cfg) -> List[Dict[str, Any]]:
    """L2 (gap 23.3 / 11.4): a leave range includes a public holiday, which the application charges."""
    items = []
    for x in env.leaves():
        if x["status"] in DEAD_LEAVE or x["end_date"] < env.day - timedelta(days=int(cfg["days"])):
            continue
        hol = [f"{n} {_d(d)}" for d, n in env.holidays.items() if x["start_date"] <= d <= x["end_date"] and d.weekday() != 6]
        if hol:
            items.append(f"{env.name(x['employee_id'])} {x['leave_id']}: includes {', '.join(hol)}")
    return _rollup(env, f"l2:{env.day:%Y-%W}", "{n} leave(s) charged across a public holiday",
                   "The application counts public holidays as leave days. Decide whether that is the rule.",
                   items, "Leave")


def absent_marked_wrongly(env: Env, cfg) -> List[Dict[str, Any]]:
    """L3 (gap 10.10): days marked Absent on a holiday or on approved leave."""
    items = []
    for r in env.attendance(int(cfg["days"])):
        if str(r.get("status") or "").upper() not in ("A", "ABSENT"):
            continue
        why = env.holidays.get(r["date"]) or ("approved leave" if r["employee_id"] in env.on_leave(r["date"]) else None)
        if why:
            items.append(f"{env.name(r['employee_id'])} {_d(r['date'])}: absent, but {why}")
    return _rollup(env, f"l3:{env.day:%Y-%W}", "{n} day(s) marked Absent on a holiday or approved leave",
                   "The absent-marking job ignores holidays and leave. Correct these before payroll.", items, "Attendance")


def permission_on_leave(env: Env, cfg) -> List[Dict[str, Any]]:
    """M6 (gap 14): a permission on a day with an approved full-day leave."""
    out = []
    for p in env.repo.all_permissions():
        if p["status"] != "rejected" and p["date"] >= env.day - timedelta(days=7) \
                and p["employee_id"] in env.on_leave(p["date"], full_day_only=True):
            out.append(_personal(env, p["employee_id"], f"{p['employee_id']}:{p['code']}",
                                 f"{env.name(p['employee_id'])}: permission on a full leave day",
                                 "Both a permission and an approved full-day leave exist for the same day. One is not needed.",
                                 [("Date", _d(p["date"]))]))
    return out


def mass_force_logout(env: Env, cfg) -> List[Dict[str, Any]]:
    """F8 (gap 19.6-19.8): many forced sign-outs in a day, or a force-logout of everyone."""
    rows = _feed(env, "auth_events")
    if rows is None:
        return []
    since = env.now - timedelta(hours=24)
    forced = [r for r in rows if "force" in r["event"] and _local(env, r.get("at")) and _local(env, r["at"]) >= since]
    everyone = [r for r in forced if not r.get("employee_id") or "all" in r["event"]]
    if len(forced) < int(cfg["min_events"]) and not everyone:
        return []
    return [_case(f"f8:{env.day}", f"{len(forced)} forced sign-out(s) in the last 24 hours",
                  "Check that this was intended. Forced sign-outs also check people out of attendance.",
                  [("Everyone at once", "yes" if everyone else "no"), ("People", len({r['employee_id'] for r in forced}))],
                  label="Sign-in security")]


def holiday_list_problems(env: Env, cfg) -> List[Dict[str, Any]]:
    """O7 (gap 11): the same date entered twice, or a holiday on a Sunday."""
    seen: Dict[date, int] = {}
    for h in env.repo.holidays():
        seen[h["date"]] = seen.get(h["date"], 0) + 1
    items = [f"{_d(d)} entered {n} times" for d, n in sorted(seen.items()) if n > 1 and d >= env.day]
    items += [f"{_d(d)} ({env.holidays[d]}) is a Sunday" for d in sorted(env.holidays) if d >= env.day and d.weekday() == 6]
    return _rollup(env, f"o7:{env.day:%Y-%m}", "{n} holiday list problem(s)", "Correct the holiday list.", items, "Holidays")


def blocker_named(env: Env, cfg) -> List[Dict[str, Any]]:
    """K7: in a K6 answer the person named the colleague they are waiting on. Tell that colleague, without the note."""
    out = []
    for wf in env.rt.store.workflows_in_range(env.day - timedelta(days=int(cfg["days"])), env.day, scenario_id="K6", limit=5000):
        ans = (wf.get("context") or {}).get("answer") or {}
        who, by = ans.get("about"), ans.get("by")
        if ans.get("choice") != "blocked" or not who or who == by or who not in env.active:
            continue
        c = _personal(env, who, f"{who}:{by}:{wf['workflow_id']}", f"{env.name(by)} is waiting on you",
                      f"{env.name(by)} says overdue work is blocked until you help. A short reply to them may unblock it.",
                      [("Waiting", env.name(by))])
        out.append(c)
    return out


def asset_confirmation(env: Env, cfg) -> List[Dict[str, Any]]:
    """S7: each quarter, holders confirm the assets on record. The answer is kept in the agents' store."""
    q = f"{env.day.year}Q{(env.day.month - 1) // 3 + 1}"
    held: Dict[str, List[str]] = {}
    for a in env.repo.assets_all():
        if a["employee_id"] in env.active and a["status"] in ("in use", "assigned"):
            held.setdefault(a["employee_id"], []).append(f"{a['asset_id']} {a['name']}")
    return [_personal(env, emp, f"{emp}:{q}", "Please confirm the assets you hold",
                      "This is the quarterly check of the asset register.", [("On record", _list(items, 6))])
            for emp, items in sorted(held.items())]


def asset_fault_reports(env: Env, cfg) -> List[Dict[str, Any]]:
    """S9: fault reports are raised by the person from the assistant (POST /me/asset-fault), not detected."""
    return []


# =================================================================== registry
OFF = {"default_enabled": False}


def _c(*a, **k):
    spec = _check(*a, **k)
    spec.update(OFF)
    return spec


def _feed_c(*a, **k):
    spec = _c(*a, **k)
    spec["needs"] = "feed"
    return spec


COVERAGE = [
    # phase 1
    _c("S4", "attendance", "Too few people on a shift after leave", shift_understaffed, "l3", repeat=7,
       days_ahead=7, min_group=3, min_people=2, min_share=0.5),
    _c("A7", "attendance", "Auto check-out closed the day - ask the real time", auto_checkout_ask, "employee", repeat=1,
       auto_after="23:58", ask=_ask(("normal", "I left at my normal time and forgot"), ("late", "I worked late"),
                                     ("still", "I was still working past midnight"))),
    _c("A15", "attendance", "Attendance often corrected by hand", frequent_manual_edits, "hr", repeat=30,
       days=60, min_count=4),
    _c("S2", "attendance", "Arrivals consistently differ from the shift", arrival_vs_shift, "hr", repeat=30,
       days=30, min_days=10, min_minutes=20),
    _c("K9", "project", "Time logged on a task already done - ask why", time_after_done, "employee", repeat=14,
       days=14, min_hours=2.0, also=("first_line",),
       ask=_ask(("reopened", "The work was reopened"), ("wrong_task", "Logged to the wrong task"),
                ("status", "The status is wrong - not finished"))),
    _c("C1", "project", "Labour cost nearing the estimate", cost_near_estimate, "manager", repeat=30, also=("l3",),
       share=0.8),
    _c("C6", "project", "One client taking far more time than planned", client_over_plan, "l3", repeat=30,
       days=30, min_share=0.3, ratio=2.0, min_total_hours=40),
    _c("P13", "project", "Who could take a stuck task", who_can_take, "manager", repeat=7, away_days=3, overdue_days=3),
    _c("V7", "leave", "Context before approving a leave", leave_context, "first_line", repeat=30, every_minutes=60),
    _c("V9", "leave", "Leave dates with less team impact", better_leave_dates, "employee", repeat=30,
       min_clash=2, search_days=14),
    _c("V10", "leave", "Frequent short leave next to Sundays or holidays", leave_next_to_off_days, "hr", repeat=60,
       days=180, min_count=3),
    _c("V11", "leave", "Welcome back after a long leave", welcome_back, "employee", repeat=30, min_days=5, run_at="09:30"),
    _c("O1", "permission", "Comp-off about to expire", compoff_expiring, "employee", repeat=14, valid_days=0, warn_days=14),
    _c("R3", "employee", "Manager away with approvals waiting", manager_away_approvals, "l3", repeat=1),
    _c("Q4", "leave", "Context card for a permission or comp-off request", request_context, "first_line", repeat=30,
       every_minutes=60),
    _c("D3", "analytics", "Why did this change? (weekly)", why_changed, "l3", repeat=7, weekday=0, run_at="09:15",
       min_change=3),
    _c("D6", "analytics", "Alerts people ignore", ignored_alerts, "l3", repeat=30, days=30, min_sent=10,
       max_open_share=0.3),
    # phase 2 (snapshots in the agents' own store)
    _c("P16", "project", "Project end date moved repeatedly", end_date_moved, "l3", repeat=30, min_moves=2, run_at="23:30"),
    _c("P7", "project", "A task phase stuck too long", phase_stuck, "manager", repeat=7, stuck_days=10, run_at="23:30"),
    _c("R6", "employee", "Role permissions changed", role_permission_changed, "l3", repeat=1, run_at="23:30"),
    _c("G5", "analytics", "Sensitive settings changed", sensitive_settings_changed, "l3", repeat=1, run_at="23:30"),
    _c("G4", "analytics", "Sharp drop in records (bulk delete or purge)", bulk_drop, "l3", repeat=1, run_at="23:30",
       min_drop=3, share=0.1),
    _c("F3", "employee", "Face verification repeatedly missed", face_skipped, "hr", repeat=14, days=14, min_days=3,
       run_at="23:30"),
    _c("V14", "leave", "1 July leave reset did not run", leave_reset_check, "l3", repeat=30, share=0.8, run_at="23:30"),
    # phase 3 (new reads)
    _c("P8", "project", "Later phase started before an earlier one", phase_out_of_order, "manager", repeat=7),
    _c("A10", "attendance", "Check-in far from the usual place", location_far, "hr", repeat=7, days=30, min_history=10,
       km=50, every_minutes=60),
    _c("F7", "employee", "Session started at an unusual hour", unusual_login, "hr", repeat=7, days=30, min_history=10,
       night_start=22, night_end=6, every_minutes=60),
    # phase 4 (the application's read-only feed, or the attendance markers it already stores)
    _feed_c("H9", "timesheet", "Submitted timesheet not decided", timesheet_waiting, "first_line", repeat=3,
            also=("l3",), working_days=2, escalate_days=5),
    _feed_c("H10", "timesheet", "Rejected timesheet not resubmitted", timesheet_rejected, "employee", repeat=7,
            also=("first_line",), days=2),
    _c("A13", "attendance", "Attendance month not submitted", attendance_not_submitted, "employee", repeat=30,
       also=("first_line",), cutoff_day=3),
    _c("A13B", "attendance", "Attendance report waiting for a decision", attendance_report_waiting, "l3", repeat=3,
       working_days=3),
    _feed_c("H11", "timesheet", "Prefill missing entries from timer history", timer_prefill, "employee", repeat=7,
            days=7, min_gap_hours=0.5, run_at="10:45"),
    _feed_c("G2", "analytics", "Backup failed or is old", backup_problem, "l3", repeat=1, grace_days=2),
    # phase 5 (drafts: prepared text; nothing is sent or saved on the person's behalf)
    _c("K14", "timesheet", "Daily status update drafted", daily_status_draft, "employee", repeat=1, run_at="17:30"),
    _c("K13", "project", "Morning plan: suggested task order", morning_plan, "employee", repeat=1, run_at="09:45", min_tasks=3),
    _c("C5", "project", "Monthly client summary drafted", client_month_summary, "manager", repeat=31, by_day=3),
    _c("H12", "timesheet", "Team week summarised for the approver", team_week_summary, "manager", repeat=7,
       weekday=0, run_at="09:30"),
    _c("P15", "project", "Task list drafted for a new project", task_list_draft, "manager", repeat=60, max_age_days=14),
    # interns (decision 1)
    _c("I1", "employee", "Intern phase ending soon", intern_phase_ending, "hr", repeat=30, also=("first_line",), days=15),
    _c("I2", "employee", "Intern phase ended with no decision", intern_no_decision, "hr", repeat=7, grace_days=1,
       ask=_ask(("continue", "Continues to the next phase"), ("extend", "Phase extended"),
                ("convert", "Converting to employee"), ("end", "Internship ending"))),
    _c("I3", "employee", "Paid intern phase with no salary", intern_salary_missing, "hr", repeat=7, days=15),
    _c("I4", "employee", "Probation review pack", probation_review_pack, "first_line", repeat=30, days=21),
    _c("I5", "employee", "Intern records that disagree", intern_record_problems, "hr", repeat=7),
    # gaps (09 analysis)
    _c("E4", "employee", "Records left behind by deleted employees", deleted_leftovers, "hr", repeat=7),
    _c("E5", "employee", "Work anniversary", work_anniversary, "first_line", repeat=300, days=7),
    _c("T1", "project", "Open tasks under a closed project", tasks_under_closed_project, "manager", repeat=14),
    _c("T2", "project", "Task assigned outside the project team", assignee_not_contributor, "manager", repeat=7),
    _c("C7", "project", "Project whose client no longer exists", client_missing, "l3", repeat=14),
    _c("L1", "policy", "Decided by someone other than the reporting manager", approver_not_manager, "l3", repeat=7, days=30),
    _c("L2", "policy", "Leave charged across a public holiday", leave_over_holiday, "l3", repeat=7, days=7),
    _c("L3", "policy", "Absent marked on a holiday or leave day", absent_marked_wrongly, "l3", repeat=7, days=14),
    _c("M6", "permission", "Permission on a full leave day", permission_on_leave, "first_line", repeat=30),
    _feed_c("F8", "employee", "Many forced sign-outs", mass_force_logout, "l3", repeat=1, min_events=5, every_minutes=60),
    _c("O7", "permission", "Holiday list problems", holiday_list_problems, "l3", repeat=30),
    _c("K7", "project", "Tell the colleague named as a blocker", blocker_named, "employee", repeat=14, days=2,
       every_minutes=60),
    _c("S7", "employee", "Quarterly asset confirmation", asset_confirmation, "employee", repeat=90,
       ask=_ask(("all", "I have all of these"), ("missing", "Something is missing"), ("wrong", "Something here is not mine"))),
    _c("S9", "employee", "Asset fault reported", asset_fault_reports, "l3", repeat=1),
]
# S9 detects nothing on its own: it only carries the reports people make, so it is on from the start.
next(c for c in COVERAGE if c["id"] == "S9")["default_enabled"] = True
# I1 names the day a phase ends, so a changed end date is told again.
next(c for c in COVERAGE if c["id"] == "I1")["date_matters"] = True

# Still blocked: the application must store something first (11 plan, "Stays blocked").
BLOCKED = {
    "A14": "The application does not store who edited an attendance day or why (A15 counts the edits).",
    "S8": "The application stores no warranty or licence expiry date for assets.",
    "E6": "The application stores no salary revision date.",
    "E3": "Bulk upload is checked in the browser before the agents can see it; the application already lists refused rows.",
}
