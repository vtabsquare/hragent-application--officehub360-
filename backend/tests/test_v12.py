"""22 plan (v1.2): locked time logs, bulk assign, daily meetings, checklists and the time summary (made-up data only)."""
import json
from datetime import timedelta, timezone

import pytest

import daily
import employee_scope
import meetings
import time_tracking as tt
from conftest import token

LOGS = "crc6f_hr_timesheetlogs"
SESSIONS = "crc6f_meeting_sessions"


class Clock:
    def __init__(self):
        self.at = daily.datetime.now(daily.IST).replace(hour=11, minute=2, second=0, microsecond=0)

    def forward(self, minutes):
        self.at += timedelta(minutes=minutes)


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(daily, "now_ist", lambda: c.at)
    monkeypatch.setattr(meetings, "_now", lambda: c.at.astimezone(timezone.utc))
    monkeypatch.setattr(tt, "ist_today", lambda: c.at.date())
    monkeypatch.setattr(meetings, "_tell", lambda *a: None)
    daily._holidays.clear()
    employee_scope.clear_cache()
    yield c
    daily._holidays.clear()
    employee_scope.clear_cache()


@pytest.fixture
def call(client):
    def run(method, url, who="EMP001", body=None):
        res = client.open(url, method=method, json=body, headers=token(who) if who else {})
        return res.status_code, res.get_json()
    return run


def project(db, pid, category="realtime", mode="standard", people=()):
    db.add("crc6f_hr_projectheaders", crc6f_projectid=pid, crc6f_projectname=pid, crc6f_projectcategory=category,
           crc6f_internalmode=mode, crc6f_projectstatus="Active", statecode=0)
    for e in people:
        db.add("crc6f_hr_projectcontributorses", crc6f_projectid=pid, crc6f_employeeid=e, crc6f_employeename=e,
               crc6f_recordid=f"REC-{pid}-{e}")


def task(db, pid, name, to=""):
    return db.add("crc6f_hr_taskdetailses", crc6f_projectid=pid, crc6f_taskid=f"T-{name}", crc6f_taskname=name,
                  crc6f_assignedto=to, crc6f_taskstatus="New")["crc6f_hr_taskdetailsid"]


def stored(db, guid):
    return next(t for t in db.rows("crc6f_hr_taskdetailses") if t["crc6f_hr_taskdetailsid"] == guid)["crc6f_assignedto"]


def log(db, emp, day, hours, code="T1", kind="task", pid="P1", **more):
    return db.add(LOGS, crc6f_employeeid=emp, crc6f_workdate=str(day), crc6f_hoursworked=hours, crc6f_taskid=code,
                  crc6f_projectid=pid, crc6f_taskname=code, crc6f_entrykind=kind, **more)


def check_in(db, day, *people):
    for e in people:
        db.add(daily.LOGIN_ACTIVITY, crc6f_employeeid=e, crc6f_date=str(day), crc6f_checkin_timestamp=1)


def meeting(db, code="MTG001", at="11:00", **more):
    if not any(p["crc6f_projectid"] == "INT-MEETINGS" for p in db.rows("crc6f_hr_projectheaders")):
        project(db, "INT-MEETINGS", "internal", "recurring")
    return db.add("crc6f_meetings", **{"code": code, "project_id": "INT-MEETINGS", "name": f"{at} meeting",
                  "start_time": f"{at}:00", "planned_minutes": 30, "auto_start": True, "weekdays": [1, 2, 3, 4, 5, 6, 7],
                  "skip_holidays": True, "attendees": None, "is_active": True, **more})


def running_task(db, emp, guid, start):
    tt._write_entries([{"id": "TE1", "task_guid": guid, "user_id": emp, "start": start.astimezone(timezone.utc).isoformat(),
                        "end": None}])


# ------------------------------------------------------------------ step 0
def test_logs_need_a_sign_in_and_stay_in_scope(db, call, clock):
    day = clock.at.date()
    for e in ("EMP001", "EMP002", "EMP006"):
        log(db, e, day, 1)
    url = "/api/time-tracker/logs?employee_id="
    assert call("GET", url + "ALL", who=None)[0] == 401
    assert call("GET", url + "ALL", "EMP001")[0] == 403
    assert call("GET", url + "ALL", "EMP004")[0] == 403
    assert call("GET", url + "EMP006", "EMP001")[0] == 403
    assert call("GET", url + "EMP006", "EMP002")[0] == 403
    assert {r["employee_id"] for r in call("GET", url + "ALL", "EMP002")[1]["logs"]} == {"EMP001", "EMP002"}
    assert len(call("GET", url + "ALL", "EMP003")[1]["logs"]) == 3
    assert len(call("GET", url + "EMP001", "EMP001")[1]["logs"]) == 1


def test_employee_can_update_status_but_not_reassign_or_rename(db, call, clock):
    project(db, "P1", people=("EMP001", "EMP004"))
    guid = task(db, "P1", "A", "EMP001:Asha")
    url = f"/api/tasks/{guid}"
    assert call("PATCH", url, "EMP001", {"assigned_to": "EMP004:Tara"})[0] == 403
    assert call("PATCH", url, "EMP001", {"task_name": "B"})[0] == 403
    assert call("PATCH", url, "EMP001", {"task_status": "In Progress", "task_name": "A", "assigned_to": "EMP001:Asha"})[0] == 200
    assert call("PATCH", url, "EMP004", {"assigned_to": "EMP004:Tara"})[0] == 200
    assert stored(db, guid) == "EMP004:Tara"


# ------------------------------------------------------------------ bulk add and assign
def test_bulk_contributors_are_added_once(db, call, clock):
    project(db, "P1")
    next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == "EMP006")["crc6f_activeflag"] = False
    employee_scope.clear_cache()
    url, body = "/api/projects/P1/contributors/bulk", {"employees": ["EMP001", "EMP004", "EMP006", "EMP999"]}
    for who in ("EMP001", "EMP004"):
        assert call("POST", url, who, body)[0] == 403
    status, out = call("POST", url, "EMP002", body)
    assert status == 200 and [a["employee_id"] for a in out["added"]] == ["EMP001", "EMP004"]
    assert {e["employee_id"] for e in out["errors"]} == {"EMP006", "EMP999"}
    again = call("POST", url, "EMP002", {"employees": ["EMP001", "EMP004"]})[1]
    assert not again["added"] and len(again["skipped"]) == 2
    rows = db.rows("crc6f_hr_projectcontributorses")
    assert len(rows) == 2 and len({r["crc6f_recordid"] for r in rows}) == 2


def test_bulk_assign_keeps_people_and_reports_each_task(db, call, clock):
    project(db, "P1", people=("EMP001", "EMP004"))
    project(db, "P2")
    a, b, other = task(db, "P1", "A"), task(db, "P1", "B"), task(db, "P2", "C")
    url = "/api/projects/P1/tasks/assign"
    assert call("POST", url, "EMP001", {"task_guids": [a], "employee_ids": ["EMP001"]})[0] == 403
    out = call("POST", url, "EMP004", {"task_guids": [a, b, other], "employee_ids": ["EMP001"], "mode": "add"})[1]
    assert len(out["updated"]) == 2 and out["errors"][0]["guid"] == other
    call("POST", url, "EMP004", {"task_guids": [a], "employee_ids": ["EMP004"], "mode": "add"})
    assert stored(db, a).startswith("EMP001:Asha") and "EMP004" in stored(db, a)
    assert "EMP004" not in stored(db, b)
    assert len(call("POST", url, "EMP004", {"task_guids": [a], "employee_ids": ["EMP004"]})[1]["skipped"]) == 1
    # not a contributor: refused in a project, fine in Internal Works
    assert call("POST", url, "EMP002", {"task_guids": [b], "employee_ids": ["EMP006"]})[1]["errors"]
    project(db, "I1", "internal")
    i = task(db, "I1", "D")
    assert call("POST", "/api/projects/I1/tasks/assign", "EMP002", {"task_guids": [i], "employee_ids": ["EMP006"]})[1]["updated"]
    call("POST", url, "EMP002", {"task_guids": [a], "employee_ids": ["EMP004"], "mode": "replace"})
    assert "EMP001" not in stored(db, a)
    assert call("POST", url, "EMP002", {"task_guids": ["x"] * 201, "employee_ids": ["EMP004"]})[0] == 400


# ------------------------------------------------------------------ meetings
def test_meeting_auto_starts_once_and_only_for_checked_in_people(db, call, clock):
    meeting(db)
    check_in(db, clock.at.date(), "EMP001", "EMP005")
    assert meetings.auto_start_due() == 1  # not EMP005, a super admin
    assert meetings.auto_start_due() == 0
    out = call("GET", "/api/meetings")[1]
    assert out["running"]["auto_started"] and out["meetings"][0]["running"]
    assert call("POST", f"/api/meetings/{out['running']['session_id']}/stop")[0] == 200
    assert call("GET", "/api/meetings")[1]["running"] is None  # a stopped meeting doesn't come back
    check_in(db, clock.at.date(), "EMP004")
    clock.forward(4)  # past 11:05
    assert meetings.auto_start_due() == 0


def test_starting_a_meeting_saves_the_running_task_and_the_browser_copy_is_not_added(db, call, clock):
    meeting(db, auto_start=False)
    project(db, "P1", people=("EMP001",))
    guid = task(db, "P1", "A", "EMP001:Asha")
    began = clock.at - timedelta(minutes=30)
    running_task(db, "EMP001", guid, began)
    day = call("GET", "/api/meetings")[1]["meetings"][0]
    status, out = call("POST", f"/api/meetings/{day['day_id']}/start")
    assert status == 409  # not checked in
    check_in(db, clock.at.date(), "EMP001")
    out = call("POST", f"/api/meetings/{day['day_id']}/start")[1]
    assert out["paused_task"]["task_guid"] == guid and out["paused_task"]["task_name"] == "A"
    assert db.rows(LOGS)[0]["crc6f_hoursworked"] == 0.5
    ms = lambda t: int(t.timestamp() * 1000)  # noqa: E731
    call("POST", "/api/time-tracker/task-log", "EMP001", {
        "employee_id": "EMP001", "project_id": "P1", "task_guid": guid, "task_id": "T-A", "task_name": "A", "seconds": 1800,
        "work_date": str(clock.at.date()), "session_start_ms": ms(began), "session_end_ms": ms(clock.at),
        "tz_offset_minutes": -330})
    assert [r["crc6f_hoursworked"] for r in db.rows(LOGS)] == [0.5]


def test_meeting_time_is_saved_as_non_billable_and_adds_up(db, call, clock):
    m = meeting(db, auto_start=False)
    check_in(db, clock.at.date(), "EMP001")
    day = call("GET", "/api/meetings")[1]["meetings"][0]["day_id"]
    for minutes in (7, 41):  # the second one runs past its planned end and is not cut
        sid = call("POST", f"/api/meetings/{day}/start")[1]["running"]["session_id"]
        assert call("POST", f"/api/meetings/{sid}/stop", "EMP006")[0] == 404
        clock.forward(minutes)
        assert call("POST", f"/api/meetings/{sid}/stop")[1]["timesheet_saved"]
    rows = db.rows(LOGS)
    assert len(rows) == 1 and round(rows[0]["crc6f_hoursworked"], 3) == 0.8
    assert (rows[0]["crc6f_entrykind"], rows[0]["crc6f_meetingid"], rows[0]["crc6f_projectid"], rows[0]["crc6f_billingtype"],
            rows[0]["crc6f_taskid"]) == ("meeting", m["id"], "INT-MEETINGS", "Non-billable", "MTG001")
    assert call("GET", "/api/meetings")[1]["meetings"][0]["total_seconds"] == 48 * 60


def test_extend_and_dismiss(db, call, clock):
    meeting(db)
    check_in(db, clock.at.date(), "EMP001")
    run = call("GET", "/api/meetings")[1]["running"]
    url = f"/api/meetings/{run['session_id']}/extend"
    assert call("POST", url, body={"dismiss": True})[1]["running"]["prompt_answered"]
    out = call("POST", url, body={"minutes": 10})[1]["running"]
    assert not out["prompt_answered"]
    assert meetings._dt(out["planned_end_at"]) - meetings._dt(run["planned_end_at"]) == timedelta(minutes=10)
    assert call("POST", url, body={"minutes": 7})[0] == 400


def test_a_task_or_a_checkout_stops_the_meeting(db, call, clock):
    meeting(db)
    project(db, "P1", people=("EMP001",))
    guid = task(db, "P1", "A", "EMP001:Asha")
    check_in(db, clock.at.date(), "EMP001")
    meetings.auto_start_due()
    clock.forward(12)
    status, out = call("POST", "/api/time-entries/start", body={"task_guid": guid, "user_id": "EMP001"})
    assert status == 200 and out["stopped_meeting"]["seconds"] == 720
    assert meetings._running("EMP001") is None
    day = db.rows("crc6f_meeting_days")[0]["id"]
    call("POST", f"/api/meetings/{day}/start")
    assert all(e["end"] for e in tt._read_entries())
    clock.forward(6)
    tt.stop_active_task_entries_for_user("EMP001", clock.at.isoformat())
    assert meetings._running("EMP001") is None
    row = next(r for r in db.rows(LOGS) if r["crc6f_entrykind"] == "meeting")
    assert round(row["crc6f_hoursworked"] * 60) == 18


def test_time_that_could_not_be_saved_is_saved_later_once(db, call, clock, monkeypatch):
    meeting(db)
    check_in(db, clock.at.date(), "EMP001")
    sid = call("GET", "/api/meetings")[1]["running"]["session_id"]
    clock.forward(20)
    real = tt.save_timesheet_segment
    monkeypatch.setattr(tt, "save_timesheet_segment", lambda *a, **k: (None, False, "down"))
    assert call("POST", f"/api/meetings/{sid}/stop")[1]["timesheet_saved"] is False
    assert not db.rows(LOGS)
    monkeypatch.setattr(tt, "save_timesheet_segment", real)
    meetings.retry_unsaved()
    meetings.retry_unsaved()
    assert len(db.rows(LOGS)) == 1 and round(db.rows(LOGS)[0]["crc6f_hoursworked"] * 60) == 20


def test_editing_a_meeting_never_changes_past_days(db, call, clock):
    m = meeting(db, auto_start=False)
    old = clock.at.date() - timedelta(days=1)
    db.add("crc6f_meeting_days", meeting_id=m["id"], meeting_date=str(old), name="11:00 meeting", start_time="11:00:00",
           planned_minutes=30)
    call("GET", "/api/meetings")
    url = f"/api/meetings/{m['id']}"
    assert call("PATCH", url, "EMP001", {"name": "X"})[0] == 403
    assert call("PATCH", url, "EMP004", {"name": "X"})[0] == 403
    assert call("PATCH", url, "EMP002", {"name": "Standup", "start_time": "11:30"})[0] == 200
    assert call("GET", "/api/meetings")[1]["meetings"][0]["start_time"] == "11:30"
    past = call("GET", f"/api/meetings?date={old}")[1]["meetings"][0]
    assert (past["name"], past["start_time"]) == ("11:00 meeting", "11:00")
    call("PATCH", url, "EMP002", {"is_active": False})
    assert call("GET", "/api/meetings")[1]["meetings"] == []
    assert call("DELETE", url, "EMP003")[0] == 405


def test_meetings_follow_people_days_and_holidays(db, call, clock):
    meeting(db, "MTG001", attendees=["EMP006"])
    meeting(db, "MTG002", "15:00", weekdays=[clock.at.isoweekday() % 7 + 1])
    assert call("GET", "/api/meetings")[1]["meetings"] == []
    assert len(call("GET", "/api/meetings", "EMP006")[1]["meetings"]) == 1
    status, out = call("POST", "/api/meetings", "EMP002", {"name": "Review", "start_time": "16:00", "planned_minutes": 15,
                                                           "weekdays": [1, 2, 3, 4, 5, 6, 7]})
    assert status == 201 and out["meeting"]["code"] == "MTG003"
    assert len(call("GET", "/api/meetings")[1]["meetings"]) == 1
    db.rows("crc6f_meeting_days").clear()
    db.add(daily.HOLIDAYS, crc6f_date=str(clock.at.date()))
    daily._holidays.clear()
    assert call("GET", "/api/meetings")[1]["meetings"] == []


def test_super_admin_has_no_meeting_timer(db, call, clock):
    meeting(db, auto_start=False)
    day = call("GET", "/api/meetings", "EMP005")[1]
    assert day["tracked"] is False
    assert call("POST", f"/api/meetings/{day['meetings'][0]['day_id']}/start", "EMP005")[0] == 403


def test_a_missing_table_gives_a_readable_answer(db, call, clock, monkeypatch):
    def gone(name):
        raise RuntimeError("{'code': 'PGRST205', 'message': \"Could not find the table 'public.x' in the schema cache\"}")
    monkeypatch.setattr(meetings, "table", gone)
    import checklists
    monkeypatch.setattr(checklists, "table", gone)
    for url in ("/api/meetings", "/api/checklists", "/api/checklists/pending"):
        status, out = call("GET", url)
        assert (status, out["code"]) == (409, "NEEDS_019") and "019" in out["error"]
    assert meetings.stop_running_for("EMP001") is None


# ------------------------------------------------------------------ checklists
def test_checklist_refreshes_each_day_and_is_never_a_task(db, call, clock):
    project(db, "CHK", "internal", "checklist")
    body = {"project_id": "CHK", "title": "Check mail", "weekdays": [1, 2, 3, 4, 5, 6, 7]}
    assert call("POST", "/api/checklists", "EMP001", body)[0] == 403
    item = call("POST", "/api/checklists", "EMP002", body)[1]["item"]
    url = f"/api/checklists/{item['id']}/toggle"
    for _ in range(2):
        assert call("POST", url, body={"done": True})[1]["item"]["done"]
    assert len(db.rows("crc6f_checklist_completions")) == 1
    assert not call("GET", "/api/checklists?project_id=CHK", "EMP004")[1]["items"][0]["done"]
    team = call("GET", "/api/checklists?project_id=CHK&team=1", "EMP002")[1]["items"][0]
    assert team["done"] == ["Asha Test"] and "Tara Test" in team["open"] and "Outsider Test" not in team["open"]
    assert call("GET", "/api/checklists?team=1", "EMP004")[0] == 403
    assert call("GET", "/api/my-tasks?user_id=EMP001")[1]["tasks"] == []
    today = clock.at.date()
    clock.forward(24 * 60)
    assert not call("GET", "/api/checklists?project_id=CHK")[1]["items"][0]["done"]
    assert call("GET", f"/api/checklists?project_id=CHK&date={today}")[1]["items"][0]["done"]
    # a paused item keeps its history
    call("PATCH", f"/api/checklists/{item['id']}", "EMP002", {"is_active": False})
    assert call("GET", "/api/checklists?project_id=CHK")[1]["items"] == []
    assert call("GET", f"/api/checklists?project_id=CHK&date={today}")[1]["items"][0]["done"]
    assert call("POST", url, body={"done": True})[0] == 409


def test_checklist_reminder_goes_to_the_right_people(db, call, clock):
    project(db, "CHK", "internal", "checklist")
    item = call("POST", "/api/checklists", "EMP002", {"project_id": "CHK", "title": "Backup", "weekdays": [1, 2, 3, 4, 5, 6, 7]})[1]["item"]
    day = clock.at.date()
    check_in(db, day, "EMP001", "EMP004", "EMP005")
    pending = lambda e="EMP001": len(call("GET", "/api/checklists/pending", e)[1]["items"])  # noqa: E731
    assert pending() == 0  # before 17:30
    clock.forward(400)
    assert (pending(), pending("EMP005"), pending("EMP006")) == (1, 0, 0)  # super admin, not checked in
    db.add(daily.LEAVES, crc6f_employeeid="EMP004", crc6f_startdate=str(day), crc6f_enddate=str(day), crc6f_status="Approved",
           crc6f_dayduration="Full Day")
    assert pending("EMP004") == 0
    call("POST", f"/api/checklists/{item['id']}/toggle", body={"done": True})
    assert pending() == 0


def test_checklist_items_only_go_in_a_checklist_category(db, call, clock):
    project(db, "STD", "internal")
    assert call("POST", "/api/checklists", "EMP002", {"project_id": "STD", "title": "x"})[0] == 400


# ------------------------------------------------------------------ time summary
def test_summary_matches_the_timesheet_and_splits_by_kind(db, call, clock):
    day = clock.at.date()
    monday = day - timedelta(days=day.weekday())
    log(db, "EMP001", monday, 2.5)
    log(db, "EMP001", monday, 0.5, "MTG001", "meeting", "INT-MEETINGS")
    log(db, "EMP001", monday, 1, "Python Meetings", pid="I1")  # a normal task, whatever it is called
    log(db, "EMP004", monday, 1, "MTG001", "meeting", "INT-MEETINGS")
    meeting(db)
    out = call("GET", "/api/time-summary?range=week")[1]
    logs = call("GET", f"/api/time-tracker/logs?employee_id=EMP001&start_date={monday}&end_date={monday + timedelta(days=6)}")[1]["logs"]
    assert out["totals"]["total_seconds"] == sum(r["seconds"] for r in logs) == 4 * 3600
    assert (out["totals"]["task_hours"], out["totals"]["meeting_hours"]) == (3.5, 0.5)
    assert out["totals"]["task_pct"] + out["totals"]["meeting_pct"] == 100
    assert len(out["by_day"]) == 7 and out["range"]["from"] == str(monday)
    team = call("GET", "/api/time-summary?range=week&employee_id=ALL", "EMP002")[1]
    slot = next(s for s in team["meeting_slots"] if s["code"] == "MTG001")
    assert (slot["avg_minutes"], slot["entries_count"]) == (45, 2)
    assert {p["employee_id"] for p in team["people"]} == {"EMP001", "EMP002", "EMP004"}


def test_summary_is_private(db, call, clock):
    url = "/api/time-summary?range=today&employee_id="
    assert call("GET", "/api/time-summary", who=None)[0] == 401
    for who in ("EMP001", "EMP004"):
        assert call("GET", url + "EMP006", who)[0] == 403
        assert call("GET", url + "ALL", who)[0] == 403
    assert call("GET", url + "EMP006", "EMP002")[0] == 403
    assert call("GET", url + "EMP006", "EMP003")[0] == 200


def test_summary_leaves_out_rejected_time_until_it_is_sent_again(db, call, clock):
    day = clock.at.date()
    log(db, "EMP001", day, 1, "T1")
    log(db, "EMP001", day, 2, "T2")
    entry = {"employee_id": "EMP001", "date": str(day), "project_id": "P1", "task_id": "T1", "status": "Rejected"}
    tt._write_ts_entries([entry])
    out = call("GET", "/api/time-summary?range=today")[1]
    assert (out["totals"]["total_hours"], out["rejected_seconds"]) == (2, 3600)
    tt._write_ts_entries([entry, {**entry, "status": "Pending"}])
    assert call("GET", "/api/time-summary?range=today")[1]["totals"]["total_hours"] == 3


def test_summary_reads_more_than_one_page(db, call, clock):
    first = clock.at.date().replace(day=1)
    for i in range(2300):
        log(db, "EMP001", first, 0.01, f"T{i}")
    assert call("GET", "/api/time-summary?range=month")[1]["totals"]["total_seconds"] == 2300 * 36


# ------------------------------------------------------------------ categories
def test_category_type_is_saved_and_the_meeting_project_stays_hidden(db, call, clock):
    body = {"crc6f_projectid": "I9", "crc6f_projectname": "Daily", "category": "internal", "crc6f_internalmode": "checklist"}
    assert call("POST", "/api/projects", "EMP002", body)[0] == 201
    assert call("POST", "/api/projects", "EMP002", {**body, "crc6f_projectid": "R9", "category": "realtime"})[0] == 400
    row = next(p for p in call("GET", "/api/projects")[1]["projects"] if p["crc6f_projectid"] == "I9")
    assert row["crc6f_internalmode"] == "checklist"
    project(db, "INT-MEETINGS", "internal", "recurring", people=("EMP001",))
    day = clock.at.date()
    text = json.dumps(call("GET", f"/api/my-projects/calendar?start={day}&end={day}")[1])
    assert "INT-MEETINGS" not in text


def test_exact_edit_keeps_short_times_and_the_meeting_kind(db, call, clock):
    meeting(db)
    day = str(clock.at.date())
    status, _ = call("PUT", "/api/time-tracker/logs/exact", "EMP002", {
        "employee_id": "EMP001", "project_id": "INT-MEETINGS", "task_id": "MTG001", "task_name": "x", "work_date": day,
        "seconds": 100, "role": "l2", "editor_id": "EMP002"})
    row = db.rows(LOGS)[0]
    assert status == 200 and row["crc6f_entrykind"] == "meeting" and round(row["crc6f_hoursworked"] * 3600) == 100
