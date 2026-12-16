"""The 20 critical alerts and the buttons on the 145 older ones (16 plan, D4, D5 and G3), on made-up data in memory.

Every critical alert is triggered once, reaches the right people and goes away by itself when the problem is solved."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import portal_log
import pytest
import unified_server
from agents.core.alert_actions import ALERTS, Case, offers
from agents_portal import IST, join
from conftest import token
from test_agent_actions import LOGIN, day, row, seed, user

ROOT = Path(__file__).resolve().parents[2]
CRITICAL = ["SEC-01", "SEC-02", "SEC-03", "SEC-04", "SEC-05", "SEC-06", "SYS-01", "SYS-02", "SYS-03", "SYS-04", "SYS-05", "SYS-06",
            "SET-01", "SET-02", "SET-03", "DATA-01", "DATA-02", "DATA-03", "DATA-04", "APR-01"]


class Feed:
    def __init__(self, **data):
        self.data = data

    def get(self, name):
        return self.data.get(name)

    def invalidate(self):
        pass


@pytest.fixture
def world(db, client):
    """A portal where nothing is wrong."""
    seed(db)
    db.table(LOGIN).update({"crc6f_user_status": "Active", "crc6f_loginattempts": 0}).eq("crc6f_hr_login_detailsid", "login-EMP001").execute()
    for i in range(1, 8):
        if i != 1:
            db.add("employee_shift_settings", employee_id=f"EMP00{i}", preset_id="p1", shift_start="09:00", shift_end="18:00", work_week="mon-sat", grace_minutes=15, tolerance_minutes=15)
    for e in ("EMP003", "EMP006", "EMP007"):
        db.add("crc6f_hierarchies", crc6f_employeeid=e, crc6f_managerid="EMP005")
    feed = Feed(portal_events=[], security_refusals=[], backup_status={"enabled": False})
    rt = join(db, client)
    rt.feed = feed
    for sc in rt.supervisor.scenarios.values():  # only the critical ones, also those that need the feed
        rt.store.upsert_scenario(sc.id, sc.name, bool(getattr(sc, "critical", False)), False, dict(sc.defaults), "test", overwrite=True)
    rt.watch.reach_portal = lambda: True
    rt.db, rt.data = db, feed.data
    rt.tick_once()
    assert not rt.supervisor.last_error, rt.supervisor.last_error
    return rt


def again(rt, minutes=61):
    rt.test_clock.advance(minutes=minutes)
    rt.tick_once()
    assert not rt.supervisor.last_error, rt.supervisor.last_error


def told(rt, sid, who=None):
    code = f"WF-{sid.replace('-', '')}-"
    return [n for n in rt.store.recent_notifications(500) if str(n["workflow_id"]).startswith(code) and (not who or n["recipient_id"] == who)]


def is_open(rt, sid):
    return len(rt.store.open_workflows(sid))


def login(rt, who, **values):
    rt.db.table(LOGIN).update({f"crc6f_{k}": v for k, v in values.items()}).eq("crc6f_hr_login_detailsid", f"login-{who}").execute()


def event(rt, kind, **more):
    rt.data["portal_events"].append({"at": rt.now().astimezone(timezone.utc).isoformat(), "kind": kind, **more})


def buttons(rt, sid, who):
    n = told(rt, sid, who)[0]
    return {o["label"]: o for o in offers(rt, user(who), n)}


def press(rt, who, offer, **fill):
    card = rt.actions.prepare(user(who), {"action": offer["action"], "items": [{**i, **fill} for i in offer["items"]], "source": "popup", "workflow_id": offer["workflow_id"]},
                              token(who)["Authorization"])
    assert not card["problems"], card["problems"]
    done = rt.actions.confirm(user(who), card["id"], {}, token(who)["Authorization"])
    assert set(done["states"]) == {"done"}, [x["error"] for x in done["lines"]]
    return done


def answer(rt, sid, who, key):
    wf = rt.store.open_workflows(sid)[0]
    return rt.supervisor.scenarios[sid].answer(rt.supervisor, wf, user(who), key)


# ---------------------------------------------------------------------------------------- the table
def test_every_alert_has_an_entry():
    catalogue = (ROOT / "15_AGENT_ACTION_PLAN.md").read_text(encoding="utf-8")
    part = catalogue[catalogue.index("| Code |") if "| Code |" in catalogue else 0:]
    codes = {c.replace("-", "") for c in re.findall(r"^\| ?\**([A-Z]+-?\d+B?)\** ?\|", part, re.M)}
    known = {c.replace("-", "") for c in ALERTS}
    assert len(ALERTS) == 145
    assert codes and codes <= known, f"no buttons decided for {sorted(codes - known)}"
    for code, entry in ALERTS.items():
        assert entry["kind"] in ("does", "approval", "decide", "form", "tell")
        if entry["kind"] in ("decide", "form"):
            assert entry["make"] or (entry["page"] and entry["why"]), f"{code} offers nothing and doesn't say why"


def test_every_scenario_of_the_engine_is_in_the_table(world):
    missing = {s for s in world.supervisor.scenarios if s not in ALERTS and s not in CRITICAL}
    assert missing <= {"REQ-01"}, missing
    assert [s for s in world.supervisor.scenarios if getattr(world.supervisor.scenarios[s], "critical", False)] == CRITICAL


def alert(rt, sid, emp, key, boss="EMP002", **ctx):
    """An older alert as its scenario stores it, sent to the manager."""
    wf = rt.supervisor.start_workflow(sid, rt.now().date(), emp, key, {"case_key": key, "manager_id": boss, **ctx}, rt.now() + timedelta(days=1))
    return {"workflow_id": wf, "audience": "manager"}


OLD = [  # alert, employee, key, context, button, filled in, what must be true afterwards
    ("LEV-01", "EMP001", "EMP001:LVE-0", {}, "Approve", {}, lambda d: row(d, "crc6f_table14s", crc6f_leaveid="LVE-0")["crc6f_status"] == "Approved"),
    ("LEV-01", "EMP001", "EMP001:LVE-0", {}, "Reject", {"reason": "Release week"}, lambda d: row(d, "crc6f_table14s", crc6f_leaveid="LVE-0")["crc6f_status"] == "Rejected"),
    ("M4", "EMP001", "EMP001:PRM-1", {}, "Approve", {}, lambda d: row(d, "crc6f_permissions", crc6f_permissionid="pm1")["crc6f_status"] == "Approved"),
    ("O2", "EMP001", f"EMP001:{day(-4)}", {}, "Approve", {}, lambda d: row(d, "crc6f_compensatoryrequests", crc6f_compensatoryrequestid="c1")["crc6f_status"] == "Approved"),
    ("Q3", "EMP001", "Permission:EMP001:PRM-1", {}, "Approve", {}, lambda d: row(d, "crc6f_permissions", crc6f_permissionid="pm1")["crc6f_status"] == "Approved"),
    ("A13B", None, "a13b:x", {"items": ["Asha Test: 2026-11, 4 working days"]}, "Approve", {}, lambda d: "approved" in row(d, "crc6f_table13s", crc6f_table13id="m1")["crc6f_duration_intext"]),
    ("H9", "EMP001", "EMP001:2026-11-30", {}, "Approve", {}, lambda d: True),
    ("PRJ-01", None, "P1:w", {"project_id": "P1"}, "New dates", {}, lambda d: row(d, "crc6f_hr_taskdetailses", crc6f_taskid="TASK001")["crc6f_duedate"] == day(7)),
    ("PRJ-03", None, "TASK001", {"task_id": "TASK001"}, "Give to someone else", {"employee": "EMP004"}, lambda d: "EMP004" in row(d, "crc6f_hr_taskdetailses", crc6f_taskid="TASK001")["crc6f_assignedto"]),
    ("P8", None, "P1:w", {"facts": [{"label": "Tasks", "value": "TASK001 Export: testing before development"}]}, "Change the phases", {"testing": "Pending"},
     lambda d: row(d, "crc6f_hr_taskdetailses", crc6f_taskid="TASK001")["crc6f_testing"] == "Pending"),
    ("P15", None, "P1", {"draft": "1. Build the export\n2. Test it"}, "Create these tasks", {"employee": "EMP001"}, lambda d: row(d, "crc6f_hr_taskdetailses", crc6f_taskname="Build the export")),
    ("P2", None, "P1", {}, "New end date", {"end_date": day(90)}, lambda d: row(d, "crc6f_hr_projectheaders", crc6f_projectid="P1")["crc6f_enddate"] == day(90)),
]


@pytest.mark.parametrize("sid,emp,key,ctx,label,fill,holds", OLD, ids=[f"{o[0]}-{o[4]}" for o in OLD])
def test_a_button_of_an_older_alert_saves(world, sid, emp, key, ctx, label, fill, holds):
    n = alert(world, sid, emp, key, **ctx)
    mine = {o["label"]: o for o in offers(world, user("EMP002"), n)}
    assert label in mine, mine
    assert offers(world, user("EMP001"), n) == [] and offers(world, user("EMP004"), n) == []
    press(world, "EMP002", mine[label], **fill)
    assert holds(world.db)


def test_a_button_is_gone_when_it_was_decided_already(world):
    n = alert(world, "LEV-01", "EMP001", "EMP001:LVE-0")
    world.db.table("crc6f_table14s").update({"crc6f_status": "Approved"}).eq("crc6f_leaveid", "LVE-0").execute()
    world.fresh_reads()
    assert offers(world, user("EMP002"), n) == []


def test_no_table_entry_breaks_on_an_empty_alert(world):
    for code, entry in ALERTS.items():
        if entry["make"]:
            entry["make"](Case(world, {"workflow_id": "x", "scenario_id": code, "employee_id": None, "context": {}, "idempotency_key": f"{code}:2026-12-01:x"}))


# ------------------------------------------------------------------------------------- locked account
def test_locked_account_is_unlocked_from_the_popup(world):
    rt = world
    login(rt, "EMP001", user_status="Locked", loginattempts=3)
    again(rt, 1)
    assert {n["recipient_id"] for n in told(rt, "SEC-01")} == {"EMP002", "EMP003", "EMP005", "EMP007"}
    assert offers(rt, user("EMP002"), told(rt, "SEC-01", "EMP002")[0]) == []  # the manager is only told
    b = buttons(rt, "SEC-01", "EMP003")
    assert list(b) == ["Unlock", "Keep locked", "Open login settings"]
    press(rt, "EMP003", b["Unlock"])
    assert row(rt.db, LOGIN, crc6f_hr_login_detailsid="login-EMP001")["crc6f_user_status"] == "Active"
    again(rt, 1)
    assert not is_open(rt, "SEC-01")
    last = told(rt, "SEC-01", "EMP002")[0]
    assert "can sign in again" in last["title"] and "Meena" in last["body"]
    unread = [n for n in rt.store.notifications_for("EMP007", unread_only=True) if n["severity"] == "critical"]
    assert not unread
    login(rt, "EMP001", user_status="Locked", loginattempts=3)  # locked again the same day: a new alert
    again(rt, 1)
    assert is_open(rt, "SEC-01") == 1 and sum(1 for n in told(rt, "SEC-01", "EMP003") if n["severity"] == "critical") == 2


def test_an_admin_is_not_told_about_their_own_locked_account(world):
    login(world, "EMP003", user_status="Locked")
    again(world, 1)
    assert {n["recipient_id"] for n in told(world, "SEC-01")} == {"EMP005", "EMP007"}


def test_keep_locked_is_quiet_until_it_changes(world):
    rt = world
    login(rt, "EMP001", user_status="Locked")
    again(rt, 1)
    assert not answer(rt, "SEC-01", "EMP002", "kept")  # only told, not asked
    assert answer(rt, "SEC-01", "EMP003", "kept")
    assert not answer(rt, "SEC-01", "EMP007", "kept")
    count = len(told(rt, "SEC-01"))
    again(rt)
    assert len(told(rt, "SEC-01")) == count and is_open(rt, "SEC-01") == 1
    login(rt, "EMP001", user_status="Active")
    again(rt)
    assert not is_open(rt, "SEC-01")


# ---------------------------------------------------------------------------------- the other nineteen
def lock_three(rt):
    for e in ("EMP001", "EMP004", "EMP006"):
        login(rt, e, user_status="Locked")


def unlock_three(rt):
    for e in ("EMP001", "EMP004", "EMP006"):
        login(rt, e, user_status="Active")


def table(name, values, **by):
    def change(rt):
        q = rt.db.table(name).update(values)
        for k, v in by.items():
            q = q.eq(k, v)
        q.execute()
    return change


def errors(rt):
    for _ in range(5):
        event(rt, "error", page="GET /api/tasks", type="KeyError")


def add(name, **values):
    return lambda rt: rt.db.add(name, **values)


def drop(name, **by):
    def change(rt):
        q = rt.db.table(name).delete()
        for k, v in by.items():
            q = q.eq(k, v)
        q.execute()
    return change


def jobs(when):
    def change(rt):
        rt.data["portal_events"].append({"at": (rt.now() + when).isoformat(), "kind": "job", "name": "auto_checkout", "ok": True})
    return change


def portal(up):
    def change(rt):
        rt.watch.reach_portal = lambda: up
        rt.test_clock.advance(minutes=1)
        rt.tick_once()
    return change


def wait(rt):
    rt.test_clock.advance(hours=2)


STATES = [  # alert, what goes wrong, who is told, a button, what puts it right
    ("SEC-02", lock_three, {"EMP003", "EMP005", "EMP007"}, "Unlock the ones that are fine", unlock_three),
    ("SEC-04", table("crc6f_table12s", {"crc6f_activeflag": False}, crc6f_employeeid="EMP006"), {"EMP003", "EMP005", "EMP007"}, "Switch off these accounts",
     table(LOGIN, {"crc6f_user_status": "Inactive"}, crc6f_hr_login_detailsid="login-EMP006")),
    ("SYS-02", portal(False), {"EMP003", "EMP005", "EMP007"}, None, portal(True)),
    ("SYS-03", errors, {"EMP003", "EMP005", "EMP007"}, "I’m on it", wait),
    ("SYS-04", jobs(timedelta(days=-3)), {"EMP003", "EMP005", "EMP007"}, "Show me", jobs(timedelta(minutes=60))),
    ("SYS-05", lambda rt: [event(rt, "email_failed", type="SMTPError", people=2) for _ in range(3)], {"EMP003", "EMP005", "EMP007"}, "I’m on it", wait),
    ("SET-01", drop("employee_shift_settings", employee_id="EMP006"), {"EMP003", "EMP005", "EMP007"}, "Give them a shift",
     add("employee_shift_settings", employee_id="EMP006", preset_id="p1", shift_start="09:00", shift_end="18:00", work_week="mon-sat", grace_minutes=15, tolerance_minutes=15)),
    ("SET-03", add("role_permissions", role_key="L3", permission_type="applications", permission_key="login_settings", enabled=False), {"EMP003", "EMP005", "EMP007"}, "Give it back",
     table("role_permissions", {"enabled": True}, role_key="L3")),
    ("DATA-01", drop(LOGIN, crc6f_hr_login_detailsid="login-EMP006"), {"EMP003", "EMP005", "EMP007"}, "Show me",
     add(LOGIN, crc6f_hr_login_detailsid="login-EMP006", crc6f_username="outsider@test.local", crc6f_accesslevel="L1", crc6f_userid="USER-006", crc6f_user_status="Active")),
    ("DATA-02", table("crc6f_table13s", {"crc6f_checkout": "08:00:00"}, crc6f_table13id="d1"), {"EMP002", "EMP003", "EMP005", "EMP007"}, "Correct the day",
     table("crc6f_table13s", {"crc6f_checkout": "18:00:00"}, crc6f_table13id="d1")),
    ("DATA-03", table("crc6f_hr_leavemangements", {"crc6f_cl": "-2"}, crc6f_employeeid="EMP001"), {"EMP003", "EMP005", "EMP007"}, "Correct the balance",
     table("crc6f_hr_leavemangements", {"crc6f_cl": "1"}, crc6f_employeeid="EMP001")),
    ("DATA-04", table("crc6f_table12s", {"crc6f_activeflag": False}, crc6f_employeeid="EMP001"), {"EMP002"}, "Give to someone else",
     table("crc6f_hr_taskdetailses", {"crc6f_assignedto": "EMP004:Tara Test"}, crc6f_taskid="TASK001")),
    ("APR-01", table("crc6f_table12s", {"crc6f_activeflag": False}, crc6f_employeeid="EMP002"), {"EMP003", "EMP005", "EMP007"}, "Approve",
     table("crc6f_table12s", {"crc6f_activeflag": True}, crc6f_employeeid="EMP002")),
]


@pytest.mark.parametrize("sid,wrong,who,label,right", STATES, ids=[s[0] for s in STATES])
def test_raised_once_and_closed_by_itself(world, sid, wrong, who, label, right):
    rt = world
    assert not is_open(rt, sid)
    wrong(rt)
    again(rt, 6 if sid in ("SYS-03", "SYS-05", "SYS-02") else 61)
    assert is_open(rt, sid), f"{sid} was not raised"
    assert {n["recipient_id"] for n in told(rt, sid)} == who
    count = len(told(rt, sid))
    if label:
        assert label in buttons(rt, sid, sorted(who)[0])
    if sid not in ("SYS-03", "SYS-05"):
        again(rt)
        assert len(told(rt, sid)) == count, "told twice"
    right(rt)
    again(rt)
    assert not is_open(rt, sid), f"{sid} stays open after it was solved"


def test_a_new_admin_is_reported_and_can_be_changed_back(world):
    rt = world
    login(rt, "EMP001", accesslevel="L3")
    again(rt, 1)
    assert {n["recipient_id"] for n in told(rt, "SEC-03")} == {"EMP003", "EMP005", "EMP007"}
    again(rt, 1)
    assert is_open(rt, "SEC-03") == 1
    press(rt, "EMP005", buttons(rt, "SEC-03", "EMP005")["Change it back"])
    again(rt, 1)
    assert not is_open(rt, "SEC-03") and row(rt.db, LOGIN, crc6f_hr_login_detailsid="login-EMP001")["crc6f_accesslevel"] == "L1"


def test_keeping_a_new_admin_tells_the_others(world):
    login(world, "EMP001", accesslevel="L3")
    again(world, 1)
    assert answer(world, "SEC-03", "EMP003", "kept")
    assert not is_open(world, "SEC-03")
    assert "Meena" in told(world, "SEC-03", "EMP005")[0]["body"]


def test_password_of_an_admin(world):
    event(world, "password_changed", employee_id="EMP001")  # an employee's own password is nobody's business
    world.test_clock.advance(minutes=1)
    event(world, "password_changed", employee_id="EMP003")
    again(world, 1)
    assert {n["recipient_id"] for n in told(world, "SEC-05")} == {"EMP003", "EMP005"}
    assert "Sign out everywhere" in buttons(world, "SEC-05", "EMP003")
    world.test_clock.t = datetime.now(IST)  # the portal stamps the sign-out with the real time
    press(world, "EMP003", buttons(world, "SEC-05", "EMP003")["Sign out everywhere"])
    assert answer(world, "SEC-05", "EMP003", "mine") and not is_open(world, "SEC-05")


def test_many_refusals(world):
    at = world.now().isoformat()
    world.data["security_refusals"] = [{"at": at, "who": "EMP006", "route": "/api/holidays", "status": 403}] * 15 + [{"at": at, "who": "EMP001", "route": "/x", "status": 403}] * 3
    again(world, 5)
    assert is_open(world, "SEC-06") == 1 and "Outsider" in told(world, "SEC-06")[0]["title"]
    assert answer(world, "SEC-06", "EMP003", "seen")
    again(world, 6)
    assert not is_open(world, "SEC-06")


def test_changed_shift_tells_the_people(world):
    table("shift_presets", {"shift_end": "19:00"}, id="p1")(world)
    again(world, 16)
    press(world, "EMP003", {**buttons(world, "SET-02", "EMP003")["Tell them"], "items": buttons(world, "SET-02", "EMP003")["Tell them"]["items"][:1]})
    assert answer(world, "SET-02", "EMP003", "seen")


def test_a_failed_save_can_be_tried_again(world):
    from agents_portal import TestPortal

    TestPortal.fail = "before"
    card = world.actions.prepare(user("EMP002"), {"action": "leave.decide", "items": [{"employee": "EMP001", "decision": "approve"}]}, token("EMP002")["Authorization"])
    assert world.actions.confirm(user("EMP002"), card["id"], {}, token("EMP002")["Authorization"])["states"] == {"failed": 1}
    TestPortal.fail = ""
    again(world, 1)
    assert "EMP002" in {n["recipient_id"] for n in told(world, "SYS-06")}
    b = buttons(world, "SYS-06", "EMP003")["Try again"]
    assert world.actions.confirm(user("EMP003"), b["card"], {}, token("EMP003")["Authorization"])["states"] == {"done": 1}
    again(world, 1)
    assert not is_open(world, "SYS-06")


def test_database_away_is_told_without_the_database(world):
    from agents.api.app import create_app

    rt, pushed = world, []
    rt.background = lambda fn, *a: pushed.append(a)
    rt.settings.jwt_secret, rt.settings.jwt_algorithm = __import__("os").environ["JWT_SECRET"], "HS512"
    api = create_app(rt).test_client()
    real, get = rt.repo.employees, lambda who: api.get("/agents-api/me/notifications?unread=1", headers=token(who)).get_json()["data"]

    def gone():
        raise ConnectionError("away")

    rt.repo.employees = gone
    rt.tick_once()
    assert not rt.watch.db_since  # one slow answer is no outage
    assert rt.tick_once()["skipped"]
    assert {a[1] for a in pushed} == {"EMP003", "EMP005", "EMP007"}
    assert get("EMP003")[0]["title"] == "The database can’t be reached" and not any(n.get("live") for n in get("EMP001"))
    rt.repo.employees = real
    rt.tick_once()
    assert not any(n.get("live") for n in get("EMP003"))


def test_the_older_check_is_quiet_while_the_new_one_is_on(world):
    old = world.supervisor.scenarios["F4"]
    assert old.replaced_by == "SEC-01" and world.supervisor.scenarios["S1"].replaced_by == "SET-01"
    for sid in ("F5", "G2", "V14"):
        assert world.supervisor.scenarios[sid].replaced_by


# ------------------------------------------------------------------------------------ the portal's log
def test_the_portal_notes_errors_without_personal_data(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PORTAL_EVENTS_FILE", str(tmp_path / "events.log"))
    monkeypatch.setattr(unified_server, "_read_leave_types", lambda: 1 / 0)
    r = client.get("/api/leave-allocation-types", headers=token("EMP003"))
    if r.status_code >= 500:
        line = portal_log.read()[-1]
        assert line["kind"] == "error" and line["page"].startswith("GET /api/leave-allocation-types") and set(line) == {"at", "kind", "page", "type"}
    portal_log.note("password_changed", employee_id="EMP003")
    assert portal_log.read()[-1]["employee_id"] == "EMP003"


def test_the_feed_gives_the_agents_the_log(client, tmp_path, monkeypatch):
    monkeypatch.setenv("PORTAL_EVENTS_FILE", str(tmp_path / "events.log"))
    monkeypatch.setenv("AGENTS_FEED_TOKEN", "t")
    portal_log.note("job", name="auto_checkout", ok=True)
    head = {"X-Agents-Feed-Token": "t"}
    assert client.get("/api/agents-feed/portal_events", headers=head).get_json()["data"][0]["ok"] is True
    client.post("/api/holidays", json={}, headers=token("EMP001"))
    rows = client.get("/api/agents-feed/security_refusals", headers=head).get_json()["data"]
    assert rows[-1]["who"] == "EMP001" and set(rows[-1]) == {"at", "who", "route", "status"}
    assert client.get("/api/agents-feed/portal_events").status_code == 404


def test_now_is_in_the_office_time_zone():
    assert datetime.now(IST).utcoffset() == timedelta(minutes=330)
