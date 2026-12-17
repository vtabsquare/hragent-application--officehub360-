"""18 plan P9 (task marks on My Attendance) and P7 (version sections), made-up data only."""
from datetime import date

import projects_extra
from conftest import token

TODAY = date(2026, 12, 17)


def t(tid, status="New", due=None, start=None, completed=None, created="2026-12-01"):
    return {"crc6f_taskid": tid, "crc6f_taskstatus": status, "crc6f_duedate": due, "crc6f_startdate": start,
            "crc6f_completedon": completed, "created_at": created, "crc6f_assignedto": "EMP001:Asha"}


def calendar(tasks):
    days, _ = projects_extra.build_task_calendar(tasks, date(2026, 12, 1), date(2026, 12, 31), today=TODAY)
    return days


def test_done_the_day_it_was_created_is_green_that_day():
    days = calendar([t("A", "Completed", due="2026-12-10", created="2026-12-10", completed="2026-12-10T15:00:00Z")])
    assert days["2026-12-10"]["completed"] == ["A"] and not days["2026-12-10"]["overdue"]


def test_overdue_only_after_the_due_date():
    days = calendar([t("B", "In Progress", due="2026-12-15"), t("C", "In Progress", due="2026-12-18")])
    assert days["2026-12-15"]["overdue"] == ["B"] and days["2026-12-17"]["overdue"] == ["B"]
    assert days["2026-12-18"]["due"] == ["C"]
    assert "C" not in sum((d["overdue"] for d in days.values()), [])  # due tomorrow, unfinished today: not red


def test_multi_day_task_shows_a_bar():
    days = calendar([t("D", "In Progress", start="2026-12-14", due="2026-12-19")])
    assert all("D" in days[f"2026-12-{n}"]["active"] for n in range(14, 20))


def test_cancelled_tasks_are_left_out():
    assert calendar([t("E", "Cancelled", due="2026-12-02")]) == {}


def test_calendar_route_is_own_or_team_only(db, client):
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Portal")
    db.add("crc6f_hr_taskdetailses", crc6f_taskid="TASK1", crc6f_taskname="Mine", crc6f_projectid="P1",
           crc6f_assignedto="EMP001:Asha", crc6f_taskstatus="New", crc6f_duedate="2026-12-20")
    ok = client.get("/api/my-tasks/calendar?from=2026-12-01&to=2026-12-31", headers=token("EMP001")).get_json()
    assert ok["days"]["2026-12-20"]["due"] == ["TASK1"]
    assert client.get("/api/my-tasks/calendar?from=2026-12-01&to=2026-12-31&employee_id=EMP001",
                      headers=token("EMP002")).status_code == 200  # their manager
    assert client.get("/api/my-tasks/calendar?from=2026-12-01&to=2026-12-31&employee_id=EMP001",
                      headers=token("EMP006")).status_code == 403
    assert client.get("/api/my-tasks/calendar?from=2026-12-01", headers=token("EMP001")).status_code == 400


def test_version_sections(db, client):
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Portal")
    db.add("crc6f_hr_projectdetailses", crc6f_boardid="B1", crc6f_boardname="v1", crc6f_projectid="P1", created_at="2026-11-01")
    db.add("crc6f_hr_projectdetailses", crc6f_boardid="B2", crc6f_boardname="v2", crc6f_projectid="P1", created_at="2026-12-01")
    first = client.get("/api/projects/P1/versions", headers=token("EMP001")).get_json()["versions"]
    assert {v["version_id"]: v["section_type"] for v in first} == {"B2": "current", "B1": "next"}
    mgr = token("EMP005")
    assert client.put("/api/projects/P1/versions/B1/section", json={"section_type": "current"}, headers=mgr).status_code == 200
    assert client.put("/api/projects/P1/versions/B2/section", json={"section_type": "current"}, headers=mgr).status_code == 200
    now = {v["version_id"]: v["section_type"] for v in client.get("/api/projects/P1/versions", headers=mgr).get_json()["versions"]}
    assert now == {"B2": "current", "B1": "closed"}
    assert client.put("/api/projects/P1/versions/B1/section", json={"section_type": "current"},
                      headers=token("EMP001")).status_code == 403


def test_default_internal_categories_twice(db, client):
    mgr = token("EMP005")
    first = client.post("/api/projects/internal/default-categories", headers=mgr).get_json()
    second = client.post("/api/projects/internal/default-categories", headers=mgr).get_json()
    assert len(first["created"]) == 7 and second["created"] == [] and len(second["skipped"]) == 7
    assert all(p["crc6f_projectcategory"] == "internal" for p in db.rows("crc6f_hr_projectheaders"))
