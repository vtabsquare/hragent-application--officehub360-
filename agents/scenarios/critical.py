"""The 20 critical alerts (16 plan, D4 and G3): security, system, settings, data and approvals.

Two kinds:
  state  something is wrong until somebody puts it right. The alert closes by itself as soon as it is solved, also when
         it was solved outside the agents, and is raised again when it comes back.
  event  something happened once (a role was raised, a password was changed). It closes when somebody answers it, when
         it was turned back, or after `keep_days`.

They are delivered at once, never in a digest. Buttons come from `offer` and go through the action engine; an `answer`
("Keep locked", "It was me") only closes the alert.
"""
from __future__ import annotations

import zlib
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from ..core.alert_actions import Case, button, yes_no
from ..core.requests_desk import norm
from .catalog import Scenario
from .extended import Env, _d, _list, _pending_requests

ADMIN_LEVELS = ("L3", "L5")
ADMIN_PAGES = ("admin_dashboard", "employees", "login_settings", "role_settings", "shift_settings", "inbox")
NEEDS = {"L3": ADMIN_PAGES, "L5": ADMIN_PAGES, "L2": ("inbox", "attendance_team", "leave_team")}
PAGE = {"login": "#/login-settings", "shift": "#/shift-settings", "role": "#/role-settings", "att": "#/attendance-team",
        "inbox": "#/inbox", "admin": "#/admin-dashboard", "leave": "#/leave-settings", "projects": "#/time-projects"}


def case(key: str, title: str, body: str, facts=(), *, emp=None, to=None, info=(), **data) -> Dict[str, Any]:
    """to: employee IDs instead of the admins. info: [(ids, title, body)] for people who are only told."""
    return {"key": key, "emp": emp, "title": title, "body": body, "to": to, "info": [list(i) for i in info], "data": data,
            "facts": [{"label": k, "value": str(v)} for k, v in facts if v not in (None, "")]}


def answer(key: str, label: str, sub: str = "", icon: str = "fa-check") -> List[Dict[str, Any]]:
    return [{"answer": key, "label": label, "sub": sub, "icon": icon}]


def go(label: str, page: str) -> List[Dict[str, Any]]:
    return [{"page": page, "label": label, "sub": "", "icon": "fa-location-arrow"}]


def mem(env: Env, name: str) -> Any:
    return env.rt.store.get_policy(f"watch.{name}", None)


def keep(env: Env, name: str, value: Any) -> None:
    if mem(env, name) != value:
        env.rt.store.set_policy(f"watch.{name}", value, "agents:watch")


def feed(env: Env, name: str) -> List[Dict[str, Any]]:
    f = getattr(env.rt, "feed", None)
    return (env.once(f"feed.{name}", lambda: f.get(name)) or []) if f else []


def ids(rows) -> str:
    """Part of a key: the same group of people is the same case, a different group is a new one."""
    return f"{zlib.crc32('|'.join(sorted(map(str, rows))).encode()):08x}"


def at(v: Any) -> Optional[datetime]:
    try:
        d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def recent(env: Env, kind: str, minutes: int) -> List[Dict[str, Any]]:
    since = env.now - timedelta(minutes=minutes)
    return [r for r in feed(env, "portal_events") if r.get("kind") == kind and at(r.get("at")) and at(r["at"]) >= since]


def label(env: Env, emp: str) -> str:
    return env.rt.actions.label(emp)


def stamp(env: Env, d: Optional[datetime], fmt: str = "%d %b, %H:%M") -> str:
    return d.astimezone(env.tz).strftime(fmt) if d else ""


# ================================================================== security
def locked(env: Env, cfg):
    """SEC-01. The time is when the agents first saw it locked; the portal doesn't store it."""
    rows = [a for a in env.repo.accounts() if a["status"] == "locked" and a["employee_id"]]
    old = mem(env, "locked")
    seen = {a["employee_id"]: (old or {}).get(a["employee_id"]) or (env.now.isoformat() if old is not None else "") for a in rows}
    keep(env, "locked", seen)
    out, admins = [], env.rt.actions.admins()
    for a in rows:
        e = a["employee_id"]
        boss = [norm(m) for m in env.repo.managers().get(e, []) if norm(m) not in admins]
        facts = [("Wrong passwords", a["attempts"]), ("Locked since", stamp(env, at(seen[e])) or "not known"),
                 ("Last sign-in", stamp(env, a.get("last_login"), "%d %b %Y, %H:%M") or "never")]
        out.append(case(e, f"{label(env, e)} is locked out", f"The account was locked after {a['attempts'] or 'several'} wrong passwords. "
                        "If they forgot it, they can use “Forgot password”. The account still has to be unlocked.", facts, emp=e,
                        to=[x for x in admins if x != e],
                        info=[(boss, f"{label(env, e)} can’t sign in", "The account is locked after too many wrong passwords. The admins were told and can unlock it.")] if boss else ()))
    return out


def offer_locked(c):
    return button("Unlock", "account.unlock", [{"employee": c.emp}], icon="fa-unlock", sub="The password stays the same") + \
        answer("kept", "Keep locked", "I’ll tell the other admins", "fa-lock") + go("Open login settings", PAGE["login"])


def unlocked_text(env: Env, wf):
    e, since = wf["employee_id"], at((wf.get("context") or {}).get("raised_at"))
    done = [r for r in env.rt.store.actions(states=("done",), since=since)
            if r["action"] == "account.unlock" and r.get("about") == e] if env.rt.store.changes_ready else []
    who = f" by {env.rt.actions.name(done[0]['confirmed_by'])}" if done and done[0].get("confirmed_by") else ""
    status = next((a["status"] for a in env.repo.accounts() if a["employee_id"] == e), "")
    if status == "active":
        return f"{label(env, e)} can sign in again", f"The account was unlocked{who}."
    return f"{label(env, e)} is no longer locked", "The account was switched off." if status else "The account was removed."


def locked_together(env: Env, cfg):
    seen = {e: at(t) for e, t in (mem(env, "locked") or {}).items() if t}
    last = [e for e, t in seen.items() if t and t >= env.now - timedelta(minutes=int(cfg["minutes"]))]
    if len(last) < int(cfg["accounts"]) and not (env.open_keys and len(seen) > 1):
        return []
    return [case("together", f"{len(seen)} accounts were locked close together",
                 "One person with a wrong password is normal. Several at once can be somebody trying passwords, so ask the people before you unlock them.",
                 [("Accounts", _list([label(env, e) for e in sorted(seen)], 8))], people=sorted(seen))]


def offer_together(c):
    return button("Unlock the ones that are fine", "account.unlock", [{"employee": e} for e in c.ctx.get("people", [])], icon="fa-unlock",
                  sub="Take off everyone you aren’t sure about") + answer("seen", "It’s under control") + go("Open login settings", PAGE["login"])


def role_raised(env: Env, cfg):
    now = {a["employee_id"]: a["level"] for a in env.repo.accounts() if a["employee_id"]}
    old = mem(env, "levels")
    keep(env, "levels", now)
    out = []
    for e, lv in sorted(now.items()) if old else ():
        was = old.get(e)
        if lv in ADMIN_LEVELS and was != lv and was != "L5":
            out.append(case(f"{e}:{lv}:{env.now:%H%M}", f"{label(env, e)} is now {'a super admin' if lv == 'L5' else 'an admin'}",
                            "They can open and change everyone’s records and settings.", [("Before", was or "no account"), ("Now", lv)],
                            emp=e, to=[x for x in env.rt.actions.admins() if x != e], was=was))
    return out


def offer_role(c):
    was = c.ctx.get("was")
    return answer("kept", "That’s right, keep it") + (button("Change it back", "account.role", [{"employee": c.emp, "role": was}], icon="fa-rotate-left") if was else [])


def role_back(env: Env, wf) -> bool:
    return next((a["level"] for a in env.repo.accounts() if a["employee_id"] == wf["employee_id"]), "") not in ADMIN_LEVELS


def inactive_login(env: Env, cfg):
    on = {a["employee_id"] for a in env.repo.accounts() if a["status"] != "inactive"}
    who = sorted(e for e, p in env.people.items() if not p.get("active", True) and e in on)
    return [case(f"on:{ids(who)}", f"{len(who)} inactive employee(s) can still sign in", "They left, but the login still works.",
                 [("Who", _list([label(env, e) for e in who], 8))], people=who)] if who else []


def offer_inactive(c):
    return button("Switch off these accounts", "account.status", [{"employee": e, "status": "Inactive"} for e in c.ctx.get("people", [])],
                  icon="fa-user-slash") + go("Open login settings", PAGE["login"])


def admin_password(env: Env, cfg):
    last = mem(env, "passwords") or env.now.isoformat()
    levels = {norm(k): v["level"] for k, v in env.repo.access_levels().items()}
    rows = [r for r in feed(env, "portal_events") if r.get("kind") == "password_changed" and at(r.get("at")) and at(r["at"]) > at(last)]
    keep(env, "passwords", max([last, *(r["at"] for r in rows)], key=at))
    out = []
    for r in rows:
        e = norm(r.get("employee_id"))
        if levels.get(e) in ADMIN_LEVELS:
            out.append(case(f"{e}:{stamp(env, at(r['at']), '%H%M%S')}", f"The password of {label(env, e)} was changed",
                            "If nobody knows about it, sign the account out everywhere and use “Forgot password” to set a new one.",
                            [("When", stamp(env, at(r["at"])))], emp=e, to=sorted({e, *(x for x, lv in levels.items() if lv == "L5" and x in env.people)})))
    return out


def offer_password(c):
    return answer("mine", "It was me, or I know about it") + \
        button("Sign out everywhere", "account.signout", [{"employee": c.emp, "reason": "Password changed"}], icon="fa-right-from-bracket")


def refused(env: Env, cfg):
    since, what = env.now - timedelta(minutes=60), {}
    for r in feed(env, "security_refusals"):
        t = at(r.get("at"))
        if r.get("who") and r.get("status") != "allowed" and t and t >= since:
            routes = what.setdefault(norm(r["who"]), {})
            routes[r.get("route")] = routes.get(r.get("route"), 0) + 1
    return [case(f"{e}:{env.day}", f"{label(env, e)} was refused {sum(w.values())} times in an hour",
                 "They tried things their role doesn’t allow. It can also be a screen that shows a button it shouldn’t.",
                 [("Where", _list([f"{p} ({n}×)" for p, n in sorted(w.items(), key=lambda x: -x[1])], 4))], emp=e,
                 to=[x for x in env.rt.actions.admins() if x != e]) for e, w in sorted(what.items()) if sum(w.values()) >= int(cfg["refusals"])]


# ==================================================================== system
def portal_down(env: Env, cfg):
    since = env.rt.watch.portal_since
    return [case("portal", "The portal server doesn’t answer", "People can’t sign in or save anything. The agents keep checking every round.",
                 [("Since", stamp(env, since))])] if since else []


def same_error(env: Env, cfg):
    n: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in recent(env, "error", 24 * 60):
        n.setdefault((r.get("page"), r.get("type")), []).append(r)
    out, m = [], int(cfg["minutes"])
    for (page, kind), rows in sorted(n.items(), key=str):
        key = f"err:{ids([page, kind])}"
        fresh = [r for r in rows if at(r["at"]) >= env.now - timedelta(minutes=m)]
        still = key in env.open_keys and at(rows[-1]["at"]) >= env.now - timedelta(minutes=2 * m)
        if len(fresh) >= int(cfg["times"]) or still:
            out.append(case(key, "The same error keeps coming back", "People see an error on this page. The server log has the details.",
                            [("Page", page), ("Error", kind), ("Since", stamp(env, at(rows[0]["at"])))]))
    return out


def nightly(env: Env, cfg):
    from .coverage import backup_problem, leave_reset_check

    out = []
    runs = [at(r["at"]) for r in feed(env, "portal_events") if r.get("kind") == "job" and r.get("name") == "auto_checkout" and r.get("ok")]
    midnight = datetime.combine(env.day, datetime.min.time(), env.tz)
    if runs and max(runs) < midnight and env.now > midnight + timedelta(minutes=int(cfg["grace_minutes"])):
        out.append(case("auto", "The nightly auto check-out didn’t run", "Open sessions were not closed, so times may be wrong. Restart the portal server if it was stopped at midnight.",
                        [("Last run", stamp(env, max(runs)))], page=PAGE["att"]))
    older = []
    if getattr(env.rt, "feed", None):
        older += [("backup", PAGE["admin"], c) for c in backup_problem(env, {"grace_days": cfg["backup_grace_days"]})]
    older += [("reset", PAGE["leave"], c) for c in leave_reset_check(env, {"share": cfg["share"]})]
    for key, page, c in older:
        x = c["context"]
        out.append(case(key, x["title"], x["body"], [(f["label"], f["value"]) for f in x["facts"]], page=page))
    return out


def offer_page(c):
    return go("Show me", c.ctx["page"]) if c.ctx.get("page") else []


def mail_failing(env: Env, cfg):
    rows = recent(env, "email_failed", int(cfg["minutes"]))
    if len(rows) < int(cfg["failures"]) and not (env.open_keys and rows):
        return []
    return [case("mail", "Emails aren’t being sent", "Offer letters, password links and other mails may not arrive. Check the mail provider’s key and limit.",
                 [("Failed in the last hour", len(rows)), ("Last one", stamp(env, at(rows[-1]["at"]), "%H:%M")), ("People affected", sum(int(r.get("people") or 1) for r in rows))])]


def save_failed(env: Env, cfg):
    out = []
    for r in env.rt.actions.failed_since(env.now - timedelta(days=2)):
        who = r.get("confirmed_by") or r["requested_by"]
        out.append(case(r["id"], f"A change was not saved: {r['target']}", r.get("error") or "The portal didn’t answer.",
                        [("Confirmed by", env.rt.actions.name(who))], to=sorted({who, *env.rt.actions.admins()}), card=r["id"]))
    return out


def offer_retry(c):
    return [{"card": c.ctx["card"], "label": "Try again", "sub": "Checks first whether it was saved after all", "icon": "fa-rotate-right"}] + \
        answer("seen", "I’ll do it on the page")


# ================================================================== settings
def shifts(env: Env, cfg):
    have = {r["employee_id"] for r in env.repo.shift_assignments()}
    none, bad = sorted(env.active - have), []
    for e in sorted(env.active & have):
        s = env.book.for_employee(e)
        try:
            a, b = (int(x[:2]) * 60 + int(x[3:5]) for x in (str(s.shift_start), str(s.shift_end)))
        except (TypeError, ValueError):
            a = b = 0
        bad += [e] if b - a < 120 else []
    who = none + bad
    return [case(f"shift:{ids(who)}", f"{len(who)} active employee(s) have no usable shift",
                 "Until a shift is set, 09:00 to 18:00, Monday to Saturday counts for them, also for lateness.",
                 [("No shift", _list([label(env, e) for e in none], 8)), ("Start or end doesn’t fit", _list([label(env, e) for e in bad], 8))], people=who)] if who else []


def offer_shift(c):
    first = next((p["name"] for p in getattr(c.repo, "shift_presets", list)()), None)
    return button("Give them a shift", "shift.change", [{"employee": e, "preset": first} for e in c.ctx.get("people", [])], ("preset", "start", "end"),
                  icon="fa-business-time", sub="Choose a preset or type the times") + go("Open shift settings", PAGE["shift"])


def preset_changed(env: Env, cfg):
    now = {p["id"]: [p["name"], f"{str(p['start'])[:5]} to {str(p['end'])[:5]}, {p['work_week']}, tolerance {p['tolerance']} min"] for p in env.repo.shift_presets()}
    old = mem(env, "presets")
    keep(env, "presets", now)
    out = []
    for i, (name, t) in now.items():
        if old and i in old and old[i][1] != t:
            who = [e for e in sorted(env.active) if env.book.for_employee(e).preset_name == name]
            if who:
                out.append(case(f"{i}:{ids([t])}", f"The shift “{name}” was changed while {len(who)} people use it",
                                "The new times count for them from now on. Let them know if they weren’t told.",
                                [("Before", old[i][1]), ("Now", t), ("Who", _list([label(env, e) for e in who], 8))], people=who, name=name, new=t))
    return out


def offer_preset(c):
    text = f"Hi, the times of your shift “{c.ctx.get('name')}” were changed. They are now: {c.ctx.get('new')}."
    return button("Tell them", "message.send", [{"employee": e, "text": text} for e in c.ctx.get("people", [])], ("text",), icon="fa-paper-plane",
                  sub="You can change the words first") + answer("seen", "They know")


def role_gaps(env: Env, cfg):
    off = {(r["role"], r["key"]) for r in env.repo.role_permissions() if not r["enabled"] and str(r["type"]).lower().startswith("app")}
    miss = sorted((role, k) for role, keys in NEEDS.items() for k in keys if (role, k) in off)
    names = {"L2": "Manager", "L3": "Admin", "L5": "Super Admin"}
    return [case(f"gap:{ids(miss)}", "A role can’t open a page it needs", "Without it, this role can’t do its work, or nobody can give it back later.",
                 [("Missing", _list([f"{names[r]}: {k.replace('_', ' ')}" for r, k in miss], 8))], miss=[list(m) for m in miss])] if miss else []


def offer_restore(c):
    return button("Give it back", "role.permission", [{"role": r, "type": "applications", "key": k, "on": True} for r, k in c.ctx.get("miss", [])],
                  icon="fa-rotate-left") + go("Open role settings", PAGE["role"])


# ====================================================================== data
def logins(env: Env, cfg):
    n: Dict[str, int] = {}
    for a in env.repo.accounts():
        n[a["employee_id"]] = n.get(a["employee_id"], 0) + 1
    none = sorted(e for e, p in env.people.items() if p.get("active", True) and e not in n)
    two = sorted(e for e, k in n.items() if k > 1 and e in env.people)
    return [case(f"login:{ids(none + ['2'] + two)}", f"{len(none) + len(two)} login account(s) don’t fit the employee list",
                 "Please add the missing ones or sort out the double ones in Login Settings.",
                 [("No login", _list([label(env, e) for e in none], 8)), ("Two logins", _list([label(env, e) for e in two], 8))], page=PAGE["login"])] if none or two else []


def impossible_days(env: Env, cfg):
    bad, n = {}, {}
    for r in env.attendance(int(cfg["days"])):
        k = (r["employee_id"], str(r["date"]))
        n[k] = n.get(k, 0) + 1
        if r.get("checkin_at") and r.get("checkout_at") and r["checkout_at"] < r["checkin_at"]:
            bad[k] = f"check-out {r['checkout_at']:%H:%M} before check-in {r['checkin_at']:%H:%M}"
    bad.update({k: f"{v} records for one day" for k, v in n.items() if v > 1})
    teams: Dict[str, List[tuple]] = {}
    for k in sorted(k for k in bad if k[0] in env.active):
        for m in [norm(x) for x in env.repo.managers().get(k[0], [])] or [""]:
            teams.setdefault(m, []).append(k)
    return [case(f"days:{boss or 'none'}:{ids(keys)}", f"{len(keys)} day(s) of attendance can’t be right", "Hours and lateness are wrong until the day is corrected.",
                 [("Days", _list([f"{env.name(e)}, {_d(date.fromisoformat(d))}: {bad[(e, d)]}" for e, d in keys], 6))],
                 to=sorted({*([boss] if boss else []), *env.rt.actions.admins()}), days=[list(k) for k in keys]) for boss, keys in sorted(teams.items())]


def offer_day(c):
    return button("Correct the day", "attendance.correct", [{"employee": e, "date": d} for e, d in c.ctx.get("days", [])[:6]], ("check_in", "check_out"),
                  icon="fa-clock") + go("Open team attendance", PAGE["att"])


def below_zero(env: Env, cfg):
    data = [[b["employee_id"], float(b.get("cl") or 0), float(b.get("sl") or 0)] for b in env.repo.balances() if b["employee_id"] in env.active]
    data = [r for r in data if min(r[1], r[2]) < 0]
    return [case(f"neg:{ids(data)}", f"{len(data)} leave balance(s) are below zero", "Either days were taken twice, or the allocation is wrong.",
                 [("Who", _list([f"{env.name(e)}: casual {c:g}, sick {s:g}" for e, c, s in data], 8))], rows=data)] if data else []


def offer_balance(c):
    return button("Correct the balance", "leave.balance", [{"employee": e, "casual": max(cl, 0), "sick": max(sl, 0)} for e, cl, sl in c.ctx.get("rows", [])],
                  ("casual", "sick"), icon="fa-scale-balanced")


def task_of_leaver(env: Env, cfg):
    by: Dict[str, List[Dict[str, Any]]] = {}
    gone = {e for e, p in env.people.items() if not p.get("active", True)}
    for t in env.open_tasks():
        who = [norm(e) for e in t.get("assignee_ids") or []]
        if who and all(e in gone for e in who):
            by.setdefault(str(t["project_id"]), []).append({**t, "_who": who[0]})
    boss, out = {str(p["project_id"]): norm(p.get("manager_id")) for p in env.projects()}, []
    for pid, ts in sorted(by.items()):
        m = boss.get(pid)
        here = m and env.people.get(m, {}).get("active", m in env.active)
        out.append(case(f"{pid}:{ids(t['task_id'] for t in ts)}", f"{len(ts)} open task(s) belong to someone who left", f"Project {env.project_name(pid)}. Nobody is working on them.",
                        [("Tasks", _list([f"{t['name']} ({env.name(t['_who'])})" for t in ts], 6))], to=[m] if here else None, tasks=[t["task_id"] for t in ts]))
    return out


def offer_tasks(c):
    return button("Give to someone else", "task.change", [{"task": t} for t in c.ctx.get("tasks", [])], ("employee",), icon="fa-user-pen") + go("Open projects", PAGE["projects"])


# ================================================================= approvals
def nobody_to_approve(env: Env, cfg):
    away = env.on_leave(env.day, full_day_only=True)
    here = lambda e: norm(e) in env.people and env.people[norm(e)].get("active", True) and norm(e) not in away  # noqa: E731
    rows = [[r["kind"], r["employee_id"], str(r["id"])] for r in _pending_requests(env)
            if r["employee_id"] in env.active and not any(here(m) for m in env.repo.managers().get(r["employee_id"], []))]
    if len(rows) > 5:
        return [case(f"many:{ids(rows)}", f"{len(rows)} requests have nobody to approve them", "Their managers are missing, inactive or away today.",
                     [("Who", _list([f"{k}: {env.name(e)}" for k, e, _ in rows], 8))], page=PAGE["inbox"])]
    return [case(f"{k}:{e}:{i}", f"{label(env, e)}’s {k.lower()} request has nobody to approve it", "The manager is missing, inactive or away today. An admin can decide it.",
                 [("Request", i)], emp=e, to=[x for x in env.rt.actions.admins() if x != e], kind=k, ref=i) for k, e, i in rows]


def offer_decide(c):
    k, ref = c.ctx.get("kind"), c.ctx.get("ref")
    if not k:
        return offer_page(c)
    action, field = {"Leave": ("leave.decide", "leave"), "Permission": ("permission.decide", "request"), "Comp-off": ("compoff.decide", "date")}[k]
    return yes_no(action, [{"employee": c.emp, field: ref}])


# ================================================================ the engine
class Critical(Scenario):
    default_enabled = True
    critical = True

    def __init__(self, sid: str, agent: str, name: str, fn: Callable, offer: Optional[Callable] = None, *, event: bool = False,
                 solved: Optional[Callable] = None, closing: Optional[Callable] = None, replaces=(), needs: str = "",
                 severity: str = "critical", about: str = "", **defaults):
        self.id, self.agent, self.name, self.fn, self.offer = sid, agent, name, fn, offer or offer_page
        self.event, self.solved, self.closing, self.replaces, self.needs, self.severity = event, solved, closing, replaces, needs, severity
        self.description, self.audience = about or name + ".", "l3"
        self.defaults = {"every_minutes": 0, **({"keep_days": 7} if event else {}), **defaults}

    def detect(self, sup, now, day, cfg):
        last = sup.last_runs.get(self.id)
        if last and now - last < timedelta(minutes=float(cfg["every_minutes"])):
            return 0
        rt, env = sup.rt, Env(sup, day, now)
        env.rt = rt
        open_now = {(w["context"] or {}).get("case_key"): w for w in rt.store.open_workflows(self.id) if not w.get("drill")}
        env.open_keys = set(open_now)
        found = {c["key"]: c for c in self.fn(env, cfg)}
        sup.last_runs[self.id] = now
        new = 0
        for key, c in found.items():
            if key in open_now:
                continue
            told = c["to"] if c["to"] is not None else rt.actions.admins()
            ctx = {"title": c["title"], "body": c["body"], "facts": c["facts"], "case_key": key, "told": told, "info": c["info"],
                   "raised_at": now.isoformat(), "employee_name": rt.actions.name(c["emp"]) if c["emp"] else None, **c["data"]}
            for n in range(1, 2 if self.event else 20):  # solved and back again on the same day is a new alert
                if sup.start_workflow(self.id, day, c["emp"], key if n == 1 else f"{key}:again{n}", ctx, now):
                    new += 1
                    break
        for key, w in open_now.items():
            if w["state"] == "DETECTED":
                continue
            age = now - (at((w["context"] or {}).get("raised_at")) or now)
            if (bool(self.solved) and self.solved(env, w)) if self.event else key not in found:
                self.close(sup, w, "SOLVED", "Solved", self.closing(env, w) if self.closing else None)
            elif self.event and age > timedelta(days=float(cfg["keep_days"])):
                self.close(sup, w, "EXPIRED", f"Nobody answered for {cfg['keep_days']} days")
        if new:
            rt.router.report(self.agent, "supervisor", f"{self.id}: {new} new critical alert(s) - {self.name.lower()}", {}, None)
        return new

    def step(self, sup, wf, now, cfg):
        ctx = wf["context"]
        self.send(sup.rt, wf, ctx.get("told"), self.severity, ctx["title"], ctx["body"], ctx.get("facts"))
        for who, title, body in ctx.get("info") or []:
            self.send(sup.rt, wf, who, "info", title, body, None, "info")
        names = ", ".join(sup.rt.actions.name(e) for e in (ctx.get("told") or [])[:4]) or "nobody"
        sup.transition(wf, "OPEN", f"Told {names}", agent=self.agent)

    def send(self, rt, wf, people, severity, title, body, facts=None, tag="crit"):
        if people:
            everyone = rt.actions.people()
            rt.router.call(self.agent, "communication", "notify", {
                "recipients": [{"employee_id": e, "name": rt.actions.name(e), "email": (everyone.get(norm(e)) or {}).get("email"), "audience": "request"} for e in people],
                "template": "request", "context": {"severity": severity, "title": title, "body": body, "facts": facts}, "via": ["in_app"], "tag": tag}, wf["workflow_id"])

    def _take_down(self, rt, wf) -> List[str]:
        """Everyone's popup goes away. Returns who was told."""
        ctx = wf["context"]
        told = list(dict.fromkeys([*(ctx.get("told") or []), *(e for who, *_ in ctx.get("info") or [] for e in who)]))
        for e in told:
            for n in rt.store.notifications_for(e, limit=200, unread_only=True):
                if n.get("workflow_id") == wf["workflow_id"]:
                    rt.store.update_notification(n["id"], read_at=datetime.now(timezone.utc))
        return told

    def close(self, sup, wf, state, summary, say=None, by=None):
        """say: (title, body), one last line to everyone who was told."""
        told = self._take_down(sup.rt, wf)
        sup.transition(wf, state, summary, agent=self.agent, outcome=state)
        if say:
            self.send(sup.rt, wf, [e for e in told if e != by], "success", say[0], say[1], None, "end")

    def answer(self, sup, wf, user, key: str) -> bool:
        """"Keep locked", "It was me": closes or quiets the alert for everyone; nothing in the portal changes."""
        rt, me, ctx = sup.rt, norm(user["employee_id"]), wf["context"]
        hit = next((o for o in self.offer(Case(rt, wf)) if o.get("answer") == key), None)
        if not hit or me not in (ctx.get("told") or []) or wf["status"] != "open" or wf["state"] == "KEPT":
            return False
        text = f"{rt.actions.name(me)}: {hit['label']}"
        rt.store.audit(me, "alert.answer", wf["workflow_id"], {"answer": key})
        if self.event:
            self.close(sup, wf, "ANSWERED", text, (ctx["title"], text), by=me)
        else:  # it is still as it was: stays on record, and no new alert until it was solved and comes back
            self._take_down(rt, wf)
            sup.transition(wf, "KEPT", text, agent=self.agent)
            self.send(rt, wf, [e for e in ctx.get("told") or [] if e != me], "info", ctx["title"], text, None, "kept")
        return True


def all_critical() -> List[Critical]:
    return [
        Critical("SEC-01", "settings", "Account locked", locked, offer_locked, closing=unlocked_text, replaces=("F4",),
                 about="An account is locked after wrong passwords. Admins can unlock it in the popup; the reporting manager is told."),
        Critical("SEC-02", "settings", "Several accounts locked together", locked_together, offer_together, accounts=3, minutes=30),
        Critical("SEC-03", "settings", "Someone became an admin", role_raised, offer_role, event=True, solved=role_back),
        Critical("SEC-04", "settings", "Inactive employee can still sign in", inactive_login, offer_inactive, replaces=("F5",), severity="warning", every_minutes=15),
        Critical("SEC-05", "settings", "Password of an admin changed", admin_password, offer_password, event=True, needs="feed"),
        Critical("SEC-06", "settings", "Many refused requests from one person", refused, lambda c: answer("seen", "I’ve looked into it"), event=True, needs="feed",
                 severity="warning", every_minutes=5, refusals=15),
        Critical("SYS-01", "supervisor", "Database can’t be reached", lambda env, cfg: [],
                 about="Sent by the agents service itself, because nothing can be stored while the database is away (core/watch.py)."),
        Critical("SYS-02", "supervisor", "Portal server doesn’t answer", portal_down),
        Critical("SYS-03", "supervisor", "The same server error again and again", same_error, lambda c: answer("seen", "I’m on it"), needs="feed",
                 severity="warning", times=5, minutes=15),
        Critical("SYS-04", "supervisor", "A nightly job didn’t run", nightly, replaces=("G2", "V14"), severity="warning", every_minutes=30,
                 grace_minutes=60, backup_grace_days=2, share=0.9),
        Critical("SYS-05", "communication", "Emails are failing", mail_failing, lambda c: answer("seen", "I’m on it"), needs="feed", severity="warning",
                 every_minutes=5, failures=3, minutes=60),
        Critical("SYS-06", "supervisor", "A change by an agent was not saved", save_failed, offer_retry, severity="warning"),
        Critical("SET-01", "settings", "Active employee without a usable shift", shifts, offer_shift, replaces=("S1",), severity="warning", every_minutes=60),
        Critical("SET-02", "settings", "Shift preset changed while in use", preset_changed, offer_preset, event=True, severity="warning", every_minutes=15, keep_days=3),
        Critical("SET-03", "settings", "A role lost a page it needs", role_gaps, offer_restore, every_minutes=5),
        Critical("DATA-01", "settings", "Login missing or double", logins, severity="warning", every_minutes=60),
        Critical("DATA-02", "attendance", "Attendance that can’t be right", impossible_days, offer_day, severity="warning", every_minutes=60, days=7),
        Critical("DATA-03", "leave", "Leave balance below zero", below_zero, offer_balance, severity="warning", every_minutes=60),
        Critical("DATA-04", "project", "Open task of someone who left", task_of_leaver, offer_tasks, severity="warning", every_minutes=60),
        Critical("APR-01", "leave", "Request with nobody to approve it", nobody_to_approve, offer_decide, severity="warning", every_minutes=10),
    ]


def install(rt) -> None:
    """Only with the portal's real data. An older check that one of these extends stays quiet while the new one is on."""
    from .extended import FEED_OFF

    for sc in all_critical():
        if sc.needs == "feed" and not getattr(rt, "feed", None):
            sc.unavailable = FEED_OFF
        rt.supervisor.add_scenario(sc)
        for old in sc.replaces:
            if old in rt.supervisor.scenarios:
                rt.supervisor.scenarios[old].replaced_by = sc.id
