"""Every action of the agents (16 plan, D3) against the real portal code and a made-up database in memory.

For each one: nothing is saved before Confirm, the right role saves it and the record really changes, the wrong role is
refused by the engine and by the portal, a double click saves once, and a record that changed meanwhile stops it."""
import threading
from datetime import datetime, timedelta

import pytest
import unified_server
from agents.core.action_list import ACTIONS
from agents.core.requests_desk import Refused
from agents_portal import IST, TestPortal, join
from conftest import token

TODAY = datetime.now(IST).date()
day = lambda n: (TODAY + timedelta(days=n)).isoformat()  # noqa: E731
MONDAY = TODAY + timedelta(days=7 - TODAY.weekday())
LAST = TODAY - timedelta(days=1)


def user(who):
    from conftest import PEOPLE

    p = next(x for x in PEOPLE if x[0] == who)
    return {"employee_id": who, "name": p[1], "email": None, "level": p[2], "is_admin": p[2] in ("L3", "L5"), "is_manager": p[2] in ("L2", "L3", "L5")}


def seed(db):
    db.table("crc6f_hr_login_detailses").update({"crc6f_user_status": "Locked", "crc6f_loginattempts": 3}).eq("crc6f_hr_login_detailsid", "login-EMP001").execute()
    db.add("shift_presets", id="p1", name="Shift 1", shift_start="09:00", shift_end="18:00", work_week="mon-sat", grace_minutes=15, tolerance_minutes=15)
    db.add("employee_shift_settings", employee_id="EMP001", preset_id="p1", shift_start="09:00", shift_end="18:00", work_week="mon-sat", grace_minutes=15, tolerance_minutes=15)
    db.add("crc6f_hr_holidayses", crc6f_hr_holidaysid="h1", crc6f_date=day(40), crc6f_holidayname="Harvest")
    db.add("role_permissions", role_key="L2", permission_type="applications", permission_key="onboarding", enabled=False)
    db.add("crc6f_hr_interndetailses", crc6f_hr_interndetailsid="i1", crc6f_internid="EMP001", crc6f_employeeid="EMP001", crc6f_paidtrainingstart=day(-30),
           crc6f_paidtrainingend=day(30), crc6f_paidtrainingsalary=10000)
    db.add("crc6f_hr_onboardings", crc6f_hr_onboardingid="o1", crc6f_firstname="Kavi", crc6f_lastname="New", crc6f_email="kavi@test.local", crc6f_doj=day(10))
    db.add("crc6f_hr_assetdetailses", crc6f_hr_assetdetailsid="a1", crc6f_assetid="LP-1", crc6f_assetname="Laptop", crc6f_assetstatus="Not Use")
    db.add("crc6f_hr_assetdetailses", crc6f_hr_assetdetailsid="a2", crc6f_assetid="LP-2", crc6f_assetname="Laptop", crc6f_assetstatus="In Use",
           crc6f_employeeid="EMP001", crc6f_assignedto="Asha Test", crc6f_assignedon=day(-100))
    db.add("crc6f_table13s", crc6f_table13id="d1", crc6f_attendanceid="ATD-1", crc6f_employeeid="EMP001", crc6f_date=LAST.isoformat(), crc6f_checkin="09:10:00", crc6f_duration=0)
    db.add("crc6f_table13s", crc6f_table13id="m1", crc6f_attendanceid="SUBMIT-EMP001-2026-11", crc6f_employeeid="EMP001", crc6f_date="2026-11-30",
           crc6f_duration_intext="sub:pending|EMP001|2026-11|20261201090000")
    for i, (a, st) in enumerate(((3, "Pending"), (20, "Approved"))):
        db.add("crc6f_table14s", crc6f_table14id=f"l{i}", crc6f_leaveid=f"LVE-{i}", crc6f_employeeid="EMP001", crc6f_leavetype="Casual Leave",
               crc6f_startdate=(MONDAY + timedelta(days=a)).isoformat(), crc6f_enddate=(MONDAY + timedelta(days=a)).isoformat(), crc6f_totaldays=1, crc6f_status=st)
    db.add("crc6f_hr_leavemangements", crc6f_hr_leavemangementid="b1", crc6f_employeeid="EMP001", crc6f_cl="6", crc6f_sl="6", crc6f_total="12", crc6f_compoff="0")
    db.add("crc6f_permissions", crc6f_permissionid="pm1", crc6f_permission_code="PRM-1", crc6f_employeeid="EMP001", crc6f_date=day(1), crc6f_starttime="10:00",
           crc6f_endtime="11:00", crc6f_status="Pending")
    db.add("crc6f_compensatoryrequests", crc6f_compensatoryrequestid="c1", crc6f_employeeid="EMP001", crc6f_workdate=day(-4), crc6f_totaldays=1, crc6f_status="Pending")
    db.add("crc6f_hr_projectheaders", crc6f_hr_projectheaderid="ph1", crc6f_projectid="P1", crc6f_projectname="Portal", crc6f_client="Acme", crc6f_manager="Ravi Test",
           crc6f_projectstatus="Active", crc6f_startdate=day(-60), crc6f_enddate=day(60))
    for who, name in (("EMP001", "Asha Test"), ("EMP004", "Tara Test")):  # 18 plan P6: tasks go to contributors only
        db.add("crc6f_hr_projectcontributorses", crc6f_recordid=f"REC-{who}", crc6f_employeeid=who, crc6f_employeename=name, crc6f_projectid="P1")
    db.add("crc6f_hr_projectdetailses", crc6f_hr_projectdetailsid="bd1", crc6f_boardid="B1", crc6f_boardname="Version 1", crc6f_projectid="P1")
    db.add("crc6f_hr_clients", crc6f_hr_clientsid="cl1", crc6f_clientid="C1", crc6f_clientname="Acme", crc6f_phone="1")
    db.add("crc6f_hr_taskdetailses", crc6f_hr_taskdetailsid="t1", crc6f_taskid="TASK001", crc6f_taskname="Export", crc6f_projectid="P1", crc6f_assignedto="EMP001:Asha Test",
           crc6f_taskstatus="In Progress", crc6f_taskpriority="Low", crc6f_duedate=day(-2))
    import time_tracking

    time_tracking._write_ts_entries([{"id": f"TS-{i}", "employee_id": "EMP001", "date": d, "status": "Pending", "hours_worked": 8, "seconds": 28800} for i, d in enumerate(("2026-11-30", "2026-12-01"))])
    unified_server._write_leave_types([{"type": "Type 1", "experience": 0, "casualLeave": 6, "sickLeave": 6, "totalQuota": 12}])


def row(db, table, **by):
    return next((r for r in db.rows(table) if all(str(r.get(k)) == str(v) for k, v in by.items())), {})


LOGIN, EMPS = "crc6f_hr_login_detailses", "crc6f_table12s"
E1 = {"employee": "EMP001"}
LEAVE = "crc6f_table14s"
MON = MONDAY.isoformat()


def ts(_):
    import time_tracking

    return {e["status"] for e in time_tracking._read_ts_entries()}


# action: (fields, what must be true afterwards, what a manager gets: yes | ask | no)
CASES = {
    "account.unlock": (E1, lambda d: (lambda r: (r["crc6f_user_status"], r["crc6f_loginattempts"]) == ("Active", 0))(row(d, LOGIN, crc6f_hr_login_detailsid="login-EMP001")), "ask"),
    "account.role": ({**E1, "role": "L4"}, lambda d: row(d, LOGIN, crc6f_hr_login_detailsid="login-EMP001")["crc6f_accesslevel"] == "L4", "ask"),
    "account.status": ({**E1, "status": "Inactive"}, lambda d: row(d, LOGIN, crc6f_hr_login_detailsid="login-EMP001")["crc6f_user_status"] == "Inactive", "ask"),
    "account.signout": (E1, lambda d: "EMP001" in unified_server._get_auth_session_policy()["target_force_logout_at"], "ask"),
    "shift.change": ({**E1, "start": "10:00", "end": "19:00"}, lambda d: row(d, "employee_shift_settings", employee_id="EMP001")["shift_start"] == "10:00", "yes"),
    "shift.preset_add": ({"name": "Late", "start": "12:00", "end": "21:00"}, lambda d: row(d, "shift_presets", name="Late")["shift_end"] == "21:00", "no"),
    "shift.preset_change": ({"name": "Shift 1", "end": "18:30"}, lambda d: row(d, "shift_presets", id="p1")["shift_end"] == "18:30", "no"),
    "face.switch": ({**E1, "on": True}, lambda d: row(d, EMPS, crc6f_employeeid="EMP001")["crc6f_faceauthrequired"] in ("Yes", True), "no"),
    "holiday.add": ({"date": day(50), "name": "Founders"}, lambda d: row(d, "crc6f_hr_holidayses", crc6f_holidayname="Founders")["crc6f_date"] == day(50), "no"),
    "holiday.change": ({"date": day(40), "new_date": day(41)}, lambda d: row(d, "crc6f_hr_holidayses", crc6f_hr_holidaysid="h1")["crc6f_date"] == day(41), "no"),
    "leave_type.add": ({"name": "Type 2", "casual": 8, "sick": 7, "experience": 2}, lambda d: any(t["totalQuota"] == 15 for t in unified_server._read_leave_types()), "no"),
    "leave_type.change": ({"name": "Type 1", "casual": 9}, lambda d: unified_server._read_leave_types()[0]["totalQuota"] == 15, "no"),
    "role.permission": ({"role": "Manager", "key": "onboarding", "on": True}, lambda d: row(d, "role_permissions", role_key="L2", permission_key="onboarding")["enabled"] is True, "no"),
    "employee.change": ({**E1, "department": "Design", "doj": "2024-01-08"}, lambda d: row(d, EMPS, crc6f_employeeid="EMP001")["crc6f_department"] == "Design", "ask"),
    "manager.set": ({**E1, "manager": "EMP003"}, lambda d: row(d, "crc6f_hierarchies", crc6f_employeeid="EMP001")["crc6f_managerid"] == "EMP003", "ask"),
    "intern.change": ({**E1, "phase": "paid", "salary": 12000, "end": day(45)}, lambda d: row(d, "crc6f_hr_interndetailses", crc6f_internid="EMP001")["crc6f_paidtrainingend"] == day(45), "ask"),
    "onboarding.change": ({"person": "Kavi New", "doj": day(12)}, lambda d: row(d, "crc6f_hr_onboardings", crc6f_hr_onboardingid="o1")["crc6f_doj"] == day(12), "no"),
    "asset.assign": ({**E1, "asset": "LP-1"}, lambda d: row(d, "crc6f_hr_assetdetailses", crc6f_assetid="LP-1")["crc6f_assetstatus"] == "In Use", "no"),
    "asset.return": ({**E1, "asset": "LP-2"}, lambda d: not row(d, "crc6f_hr_assetdetailses", crc6f_assetid="LP-2")["crc6f_employeeid"], "ask"),
    "attendance.correct": ({**E1, "date": LAST.isoformat(), "check_out": "18:45"}, lambda d: row(d, "crc6f_table13s", crc6f_table13id="d1")["crc6f_checkout"] == "18:45:00"
                           and row(d, "crc6f_table13s", crc6f_table13id="d1")["crc6f_checkin"] == "09:10:00", "yes"),
    "attendance.month": ({**E1, "month": "2026-11", "decision": "approve"}, lambda d: row(d, "crc6f_table13s", crc6f_table13id="m1")["crc6f_duration_intext"].startswith("sub:approved"), "yes"),
    "leave.apply": ({**E1, "leave_type": "casual", "start": MON, "reason": "Family"}, lambda d: row(d, LEAVE, crc6f_startdate=MON)["crc6f_status"] == "Pending", "yes"),
    "leave.decide": ({**E1, "decision": "approve"}, lambda d: row(d, LEAVE, crc6f_leaveid="LVE-0")["crc6f_status"] == "Approved", "yes"),
    "leave.change": ({**E1, "leave": "LVE-0", "end": (MONDAY + timedelta(days=4)).isoformat()}, lambda d: float(row(d, LEAVE, crc6f_leaveid="LVE-0")["crc6f_totaldays"]) == 2, "yes"),
    "leave.cancel": ({**E1, "leave": "LVE-0"}, lambda d: row(d, LEAVE, crc6f_leaveid="LVE-0")["crc6f_status"] == "Canceled", "yes"),
    "leave.balance": ({**E1, "add_casual": 2}, lambda d: float(row(d, "crc6f_hr_leavemangements", crc6f_employeeid="EMP001")["crc6f_cl"]) == 8, "yes"),
    "permission.decide": ({**E1, "decision": "approve"}, lambda d: row(d, "crc6f_permissions", crc6f_permissionid="pm1")["crc6f_status"] == "Approved", "yes"),
    "compoff.decide": ({**E1, "decision": "reject", "reason": "Not a working day"}, lambda d: row(d, "crc6f_compensatoryrequests", crc6f_compensatoryrequestid="c1")["crc6f_status"] == "Rejected", "yes"),
    "time.set": ({**E1, "task": "TASK001", "date": LAST.isoformat(), "hours": 3.5}, lambda d: float(row(d, "crc6f_hr_timesheetlogs", crc6f_taskid="TASK001")["crc6f_hoursworked"]) == 3.5, "yes"),
    "timesheet.decide": ({**E1, "decision": "approve", "week": "2026-12-01"}, lambda d: ts(d) == {"Accepted"}, "yes"),
    "task.new": ({"project": "Portal", "name": "Import", "employee": "EMP001", "due_date": day(5)}, lambda d: row(d, "crc6f_hr_taskdetailses", crc6f_taskname="Import")["crc6f_boardid"] == "B1", "yes"),
    "task.change": ({"task": "TASK001", "due_date": day(6), "employee": "EMP004"}, lambda d: row(d, "crc6f_hr_taskdetailses", crc6f_taskid="TASK001")["crc6f_assignedto"].startswith("EMP004"), "yes"),
    "project.change": ({"project": "P1", "end_date": day(90)}, lambda d: row(d, "crc6f_hr_projectheaders", crc6f_projectid="P1")["crc6f_enddate"] == day(90), "yes"),
    "client.change": ({"client": "Acme", "phone": "98400"}, lambda d: row(d, "crc6f_hr_clients", crc6f_clientid="C1")["crc6f_phone"] == "98400", "yes"),
    "contributor.add": ({"employee": "EMP002", "project": "P1"}, lambda d: row(d, "crc6f_hr_projectcontributorses", crc6f_employeeid="EMP002")["crc6f_projectid"] == "P1", "yes"),
    "message.send": ({**E1, "text": "Please fill in your timesheet."}, None, "yes"),
}


@pytest.fixture
def rt(db, client):
    seed(db)
    return join(db, client)


def ready(rt, who, action, fields):
    return rt.actions.prepare(user(who), {"action": action, "fields": fields, "source": "prompt"}, token(who)["Authorization"])


def confirm(rt, who, ref, **body):
    return rt.actions.confirm(user(who), ref, body, token(who)["Authorization"])


def test_every_action_has_a_case():
    assert set(CASES) == set(ACTIONS)


@pytest.mark.parametrize("action", CASES)
def test_admin_saves_it_once_and_it_is_checked(db, rt, action):
    fields, proof, _ = CASES[action]
    writes = len(db.writes)
    card = ready(rt, "EMP003", action, fields)
    assert TestPortal.calls == [] and len(db.writes) == writes, "preparing saves nothing"
    assert card["states"] == {"prepared": 1} and card["lines"][0]["changes"], card
    done = confirm(rt, "EMP003", card["id"])
    assert done["states"] == {"done": 1}, done["lines"][0]["error"]
    if proof:
        assert proof(db)
    else:
        assert any("timesheet" in n["body"] for n in rt.store.notifications_for("EMP001"))
    calls = len(TestPortal.calls)
    assert confirm(rt, "EMP003", card["id"])["states"] == {"done": 1}
    assert len(TestPortal.calls) == calls, "a second click saves nothing"
    h = rt.actions.history(user("EMP003"))[0]
    assert (h["requested_by"], h["confirmed_by"], h["state"]) == ("EMP003", "EMP003", "done")


@pytest.mark.parametrize("action", CASES)
def test_manager(db, rt, action):
    fields, proof, gets = CASES[action]
    if gets == "no":
        with pytest.raises(Refused) as no:
            ready(rt, "EMP002", action, fields)
        assert no.value.status in (403, 404)
        return
    card = ready(rt, "EMP002", action, fields)
    assert card["needs_admin"] == (gets == "ask")
    got = confirm(rt, "EMP002", card["id"])
    if gets == "yes":
        assert got["states"] == {"done": 1}, got["lines"][0]["error"]
        return
    assert got["states"] == {"requested": 1} and TestPortal.calls == []
    assert any("asking you to confirm" in n["title"] for n in rt.store.notifications_for("EMP003"))
    assert len(rt.actions.for_user(user("EMP003"))["to_decide"]) == 1
    with pytest.raises(Refused):
        confirm(rt, "EMP002", card["id"])
    assert confirm(rt, "EMP003", card["id"])["states"] == {"done": 1}
    assert proof(db)
    assert any("confirmed your request" in n["title"] for n in rt.store.notifications_for("EMP002"))


@pytest.mark.parametrize("who", ["EMP001", "EMP004"])
@pytest.mark.parametrize("action", CASES)
def test_employee_and_team_lead_are_refused(rt, action, who):
    with pytest.raises(Refused) as no:
        ready(rt, who, action, CASES[action][0])
    assert no.value.status == 403
    assert TestPortal.calls == []


@pytest.mark.parametrize("action", [a for a, c in CASES.items() if a not in ("message.send", "leave.apply", "permission.decide", "compoff.decide", "client.change")])
def test_the_portal_refuses_on_its_own_too(rt, action, db):
    """Someone who gets around the agents: the portal still checks the sign-in behind the save."""
    card = ready(rt, "EMP003", action, CASES[action][0])
    before = len(db.writes)
    got = rt.actions.confirm(user("EMP003"), card["id"], {}, token("EMP006")["Authorization"])
    assert got["states"].get("done") is None
    assert not [w for w in db.writes[before:] if not w[1].startswith("auth")]


@pytest.mark.parametrize("action", ["attendance.correct", "attendance.month", "leave.decide", "leave.balance", "permission.decide", "compoff.decide", "timesheet.decide", "time.set", "account.role", "account.unlock", "shift.change"])
def test_nobody_decides_about_themselves(rt, action):
    for who in ("EMP002", "EMP003"):
        with pytest.raises(Refused) as no:
            ready(rt, who, action, {**CASES[action][0], "employee": who})
        assert no.value.status == 403


def test_manager_of_another_team_is_refused(db, rt):
    for action in ("attendance.correct", "leave.balance", "shift.change", "employee.change"):
        with pytest.raises(Refused) as no:
            ready(rt, "EMP002", action, {**CASES[action][0], "employee": "EMP006"})
        assert "isn’t in your team" in str(no.value)


def test_super_admin_confirms_and_is_never_tracked(rt):
    card = ready(rt, "EMP005", "account.unlock", E1)
    assert confirm(rt, "EMP005", card["id"])["states"] == {"done": 1}
    with pytest.raises(Refused) as no:
        ready(rt, "EMP003", "attendance.correct", {**CASES["attendance.correct"][0], "employee": "EMP005"})
    assert "aren’t tracked" in str(no.value)


def test_record_that_changed_in_between_stops_the_save(db, rt):
    card = ready(rt, "EMP003", "employee.change", {**E1, "department": "Design"})
    row(db, EMPS, crc6f_employeeid="EMP001")["crc6f_department"] = "Sales"
    got = confirm(rt, "EMP003", card["id"])
    assert got["states"] == {"prepared": 1} and "changed in the meantime" in got["lines"][0]["error"]
    assert got["lines"][0]["changes"][0]["old"] == "Sales" and TestPortal.calls == []
    assert confirm(rt, "EMP003", card["id"])["states"] == {"done": 1}


def test_decided_by_someone_else_meanwhile(db, rt):
    card = ready(rt, "EMP003", "leave.decide", {**E1, "decision": "approve"})
    row(db, LEAVE, crc6f_leaveid="LVE-0")["crc6f_status"] = "Rejected"
    got = confirm(rt, "EMP003", card["id"])
    assert got["states"] == {"refused": 1} and "already rejected" in got["lines"][0]["error"]


def test_failed_save_can_be_tried_again_without_saving_twice(db, rt):
    card = ready(rt, "EMP003", "task.new", CASES["task.new"][0])
    TestPortal.fail = "before"
    assert confirm(rt, "EMP003", card["id"])["states"] == {"failed": 1}
    TestPortal.fail = ""
    assert confirm(rt, "EMP003", card["id"])["states"] == {"done": 1}
    again = ready(rt, "EMP003", "task.new", {**CASES["task.new"][0], "name": "Second"})
    TestPortal.fail = "after"  # it arrived, only the answer was lost
    assert confirm(rt, "EMP003", again["id"])["states"] == {"done": 1}
    assert sum(1 for t in db.rows("crc6f_hr_taskdetailses") if t["crc6f_taskname"] == "Second") == 1


def test_two_people_click_at_the_same_moment(db, rt):
    card = ready(rt, "EMP002", "account.role", {**E1, "role": "L4"})
    confirm(rt, "EMP002", card["id"])
    rows = rt.actions._rows(card["id"])
    threads = [threading.Thread(target=lambda: rt.actions._save_one(user("EMP003"), rows[0], ACTIONS["account.role"], rt.actions.portal_for(token("EMP003")["Authorization"]))) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len([c for c in TestPortal.calls if c[0] == "PUT"]) == 1


def test_preview_runs_out_after_ten_minutes(rt):
    card = ready(rt, "EMP003", "account.unlock", E1)
    rt.test_clock.advance(minutes=11)
    got = confirm(rt, "EMP003", card["id"])
    assert got["states"] == {"expired": 1} and TestPortal.calls == []


def test_several_people_on_one_card_and_one_taken_off(db, rt):
    items = [{"employee": e, "casual": 10} for e in ("EMP001", "EMP002", "EMP004", "EMP003")]
    card = rt.actions.prepare(user("EMP003"), {"action": "leave.balance", "items": items}, token("EMP003")["Authorization"])
    assert len(card["lines"]) == 3 and "your own leave balance" in card["problems"][0]["error"]
    off = next(x["id"] for x in card["lines"] if x["about"] == "EMP004")
    got = confirm(rt, "EMP003", card["id"], remove=[off])
    assert got["states"] == {"done": 2, "cancelled": 1}
    assert not row(db, "crc6f_hr_leavemangements", crc6f_employeeid="EMP004")
    with pytest.raises(Refused) as no:
        rt.actions.prepare(user("EMP003"), {"action": "leave.balance", "items": [items[0]] * 26}, "")
    assert "At most 25" in str(no.value)


def test_admin_declines_a_managers_request_with_a_reason(rt):
    card = ready(rt, "EMP002", "manager.set", {**E1, "manager": "EMP003"})
    confirm(rt, "EMP002", card["id"])
    with pytest.raises(Refused):
        rt.actions.cancel(user("EMP003"), card["id"])
    assert rt.actions.cancel(user("EMP003"), card["id"], "Not this quarter")["states"] == {"cancelled": 1}
    assert any("Not this quarter" in n["body"] for n in rt.store.notifications_for("EMP002"))


def test_a_card_belongs_to_the_person_who_prepared_it(rt):
    card = ready(rt, "EMP003", "account.unlock", E1)
    for who in ("EMP002", "EMP007"):
        with pytest.raises(Refused) as no:
            confirm(rt, who, card["id"])
        assert no.value.status == 404
    assert TestPortal.calls == []


@pytest.mark.parametrize("action,fields,says", [
    ("shift.change", {**E1, "start": "09:00", "end": "10:00"}, "at least 2 hours"),
    ("shift.change", {**E1, "start": "20:00", "end": "05:00"}, "same day"),
    ("shift.change", {**E1, "start": "09:00", "end": "17:00", "from_date": day(7)}, "no shifts that start later"),
    ("shift.change", {**E1, "preset": "Night"}, "There are: Shift 1"),
    ("leave.decide", {**E1, "decision": "reject"}, "reason for rejecting"),
    ("leave.apply", {**E1, "leave_type": "casual", "start": (MONDAY + timedelta(days=3)).isoformat(), "reason": "x"}, "already has Casual Leave"),
    ("account.role", {"employee": "EMP005", "role": "L1"}, "Only a full-access admin"),
    ("account.role", {**E1, "role": "L5"}, "already a full-access admin"),
    ("manager.set", {"employee": "EMP002", "manager": "EMP001"}, "circle"),
    ("asset.assign", {"employee": "EMP004", "asset": "LP-2"}, "has to be returned first"),
    ("attendance.correct", {**E1, "date": day(2), "check_in": "09:00"}, "hasn’t come yet"),
    ("task.change", {"task": "TASK001", "status": "Flying"}, "has to be one of"),
    ("account.delete", E1, "don’t have an action"),
    ("account.password", E1, "don’t have an action"),
])
def test_limits_are_explained(rt, action, fields, says):
    with pytest.raises(Refused) as no:
        ready(rt, "EMP003", action, fields)
    assert says in str(no.value)


def test_no_action_can_delete_or_set_a_password():
    import inspect

    from agents.core import action_list

    text = inspect.getsource(action_list)
    assert '"DELETE"' not in text and "crc6f_password" not in text and "password" not in "".join(n for a in ACTIONS.values() for n, *_ in a.fields)


def test_off_switch(rt):
    rt.settings.actions_enabled = False
    with pytest.raises(Refused) as no:
        ready(rt, "EMP003", "account.unlock", E1)
    assert "switched off" in str(no.value)


def test_records_route_keeps_secrets_and_other_teams_out(db, client):
    seed(db)
    got = client.get("/api/agent-records/login", headers=token("EMP003")).get_json()["records"]
    assert len(got) == 7 and not any("password" in k.lower() for r in got for k in r)
    mine = client.get("/api/agent-records/login", headers=token("EMP002")).get_json()["records"]
    assert {r["employee_id"] for r in mine} == {"EMP001", "EMP004"}
    assert client.get("/api/agent-records/login", headers=token("EMP001")).status_code == 403
    assert client.get("/api/agent-records/login").status_code == 401
    assert client.get("/api/agent-records/onboarding", headers=token("EMP002")).status_code == 403


def test_the_request_leaves_every_admins_list_once_it_is_decided(db, rt):
    waiting = lambda who: [n for n in rt.store.notifications_for(who, unread_only=True) if "asking you to confirm" in n["title"]]  # noqa: E731
    for decide in (lambda c: confirm(rt, "EMP003", c), lambda c: rt.actions.cancel(user("EMP005"), c, "not now")):
        card = ready(rt, "EMP002", "account.unlock", E1)
        confirm(rt, "EMP002", card["id"])
        assert waiting("EMP003") and waiting("EMP005")
        decide(card["id"])
        assert not waiting("EMP003") and not waiting("EMP005")
        db.table(LOGIN).update({"crc6f_user_status": "Locked", "crc6f_loginattempts": 3}).eq("crc6f_hr_login_detailsid", "login-EMP001").execute()


def test_request_desk_says_so_when_the_portal_is_away():
    """The tests have no network, so this is what a stopped portal looks like."""
    from agents.core.requests_desk import Portal as DeskPortal

    with pytest.raises(RuntimeError, match="didn’t answer"):
        DeskPortal("http://127.0.0.1:9").task("t1")
