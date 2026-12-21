"""18 plan P9 (task marks on My Attendance) and P7 (version sections), plus the plan 20 fixes. Made-up data only."""
from datetime import date, datetime, timedelta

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
    assert days["2026-12-15"]["overdue"] == ["B"]
    assert "B" not in days.get("2026-12-17", {}).get("overdue", [])  # Option A: overdue stays on its due date
    assert days["2026-12-18"]["due"] == ["C"]
    assert "C" not in sum((d["overdue"] for d in days.values()), [])  # due tomorrow, unfinished today: not red


def test_multi_day_task_shows_a_bar():
    days = calendar([t("D", "In Progress", start="2026-12-14", due="2026-12-19")])
    assert all("D" in days[f"2026-12-{n}"]["active"] for n in range(14, 20))


def test_cancelled_tasks_are_left_out():
    assert calendar([t("E", "Cancelled", due="2026-12-02")]) == {}


def test_calendar_route_is_own_or_team_only(db, client):
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Portal")
    # due a few days from today, so the test doesn't turn "overdue" as the calendar moves on
    due = datetime.now().date() + timedelta(days=3)
    db.add("crc6f_hr_taskdetailses", crc6f_taskid="TASK1", crc6f_taskname="Mine", crc6f_projectid="P1",
           crc6f_assignedto="EMP001:Asha", crc6f_taskstatus="New", crc6f_duedate=due.isoformat())
    span = f"from={due.replace(day=1).isoformat()}&to={due.isoformat()}"
    ok = client.get(f"/api/my-tasks/calendar?{span}", headers=token("EMP001")).get_json()
    assert ok["days"][due.isoformat()]["due"] == ["TASK1"]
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


# ------------------------------------------------------------------ plan 20
def _due_soon():
    due = datetime.now().date() + timedelta(days=3)
    return due, f"from={due.replace(day=1).isoformat()}&to={due.isoformat()}"


def test_calendar_matches_exact_id_name_or_email_but_not_a_namesake(db, client):
    due, span = _due_soon()
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Portal")
    for tid, who in (("BYID", "EMP001:Asha"), ("BYNAME", "Asha Test"), ("BYMAIL", "ASHA@example.test"),
                     ("OTHER", "EMP010:Asha"), ("NAMESAKE", "EMP006:Asha Test")):
        db.add("crc6f_hr_taskdetailses", crc6f_taskid=tid, crc6f_taskname=tid, crc6f_projectid="P1",
               crc6f_assignedto=who, crc6f_taskstatus="New", crc6f_duedate=due.isoformat())
    email = db.rows("crc6f_table12s")[0].get("crc6f_email")
    for r in db.rows("crc6f_hr_taskdetailses"):
        if r["crc6f_taskid"] == "BYMAIL":
            r["crc6f_assignedto"] = str(email).upper()
    out = client.get(f"/api/my-tasks/calendar?{span}", headers=token("EMP001")).get_json()
    assert sorted(out["days"][due.isoformat()]["due"]) == ["BYID", "BYMAIL", "BYNAME"]


def test_calendar_skips_tasks_of_inactive_projects(db, client):
    due, span = _due_soon()
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Live")
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P2", crc6f_projectname="Gone", statecode=1)
    for tid, pid in (("LIVE", "P1"), ("GONE", "P2")):
        db.add("crc6f_hr_taskdetailses", crc6f_taskid=tid, crc6f_projectid=pid, crc6f_assignedto="EMP001:Asha",
               crc6f_taskstatus="New", crc6f_duedate=due.isoformat())
    out = client.get(f"/api/my-tasks/calendar?{span}", headers=token("EMP001")).get_json()
    assert out["days"][due.isoformat()]["due"] == ["LIVE"]


def test_team_lead_can_choose_a_version_section(db, client):
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Portal")
    db.add("crc6f_hr_projectdetailses", crc6f_boardid="B1", crc6f_boardname="v1", crc6f_projectid="P1")
    lead = token("EMP004")  # L4: sees the Version button, so may pick Current too
    assert client.put("/api/projects/P1/versions/B1/section", json={"section_type": "current"}, headers=lead).status_code == 200
    assert client.put("/api/projects/P1/versions/B1/section", json={"section_type": "current"},
                      headers=token("EMP006")).status_code == 403


def test_versions_count_tasks_per_board(db, client):
    db.add("crc6f_hr_projectheaders", crc6f_projectid="P1", crc6f_projectname="Portal")
    db.add("crc6f_hr_projectdetailses", crc6f_boardid="B1", crc6f_boardname="v1", crc6f_projectid="P1")
    db.add("crc6f_hr_projectdetailses", crc6f_boardid="B2", crc6f_boardname="v2", crc6f_projectid="P1")
    for tid, board, status in (("T1", "B1", "Completed"), ("T2", "B1", "New"), ("T3", "B2", "New")):
        db.add("crc6f_hr_taskdetailses", crc6f_taskid=tid, crc6f_boardid=board, crc6f_projectid="P1", crc6f_taskstatus=status)
    rows = {v["version_id"]: v for v in client.get("/api/projects/P1/versions", headers=token("EMP001")).get_json()["versions"]}
    assert (rows["B1"]["task_count"], rows["B1"]["done_count"], rows["B2"]["task_count"]) == (2, 1, 1)


def test_assigned_to_matches_rules():
    import project_rules
    assert project_rules.assigned_to_matches("EMP001:Asha", "EMP001")
    assert not project_rules.assigned_to_matches("EMP0012:Asha", "EMP001")
    assert project_rules.assigned_to_matches("Asha Test, EMP009", "EMP001", {"asha test"})
    assert not project_rules.assigned_to_matches("EMP002:Asha Test", "EMP001", {"asha test"})
    assert not project_rules.assigned_to_matches("Asha", "EMP001")  # no aliases given: ID only, as before


def test_guard_lets_team_leads_create_versions_but_not_delete_them():
    import os
    import security_guard as sg
    secret, alg = os.environ["JWT_SECRET"], os.environ["JWT_ALGORITHM"]
    lead, staff = token("EMP004")["Authorization"], token("EMP001")["Authorization"]
    create = sg.group_for("POST", "/api/projects/<project_code>/boards")
    edit = sg.group_for("PATCH", "/api/boards/<guid>")
    section = sg.group_for("PUT", "/api/projects/<project_code>/versions/<version_id>/section")
    assert create == edit == section == "lead"
    assert sg.group_for("DELETE", "/api/boards/<guid>") == "manage"
    for group in (create, edit, section):
        assert sg.would_refuse(group, lead, [], secret, alg)[0] == []
        assert sg.would_refuse(group, staff, [], secret, alg)[0] == ["needs_lead"]
