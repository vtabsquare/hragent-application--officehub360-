"""18 plan, P6 (spec 3.4): project -> contributors -> tasks -> My Tasks, both categories (made-up data only)."""
import pytest

import employee_scope
import project_rules
from conftest import token



@pytest.fixture
def api(db, client):
    employee_scope.clear_cache()
    admin = token("EMP005")

    class Api:
        def post(self, url, body):
            return client.post(url, json=body, headers=admin)

        def patch(self, url, body):
            return client.patch(url, json=body, headers=admin)

        def get(self, url, who="EMP005"):
            return client.get(url, headers=token(who))

        def delete(self, url):
            return client.delete(url, headers=admin)

    yield Api()
    employee_scope.clear_cache()


def make_project(api, db, pid, category=None, people=("EMP001", "EMP004")):
    body = {"crc6f_projectid": pid, "crc6f_projectname": f"Project {pid}"}
    if category:
        body["category"] = category
    assert api.post("/api/projects", body).status_code == 201
    for emp in people:
        res = api.post(f"/api/projects/{pid}/contributors", {"employeeId": emp, "employeeName": emp})
        assert res.status_code == 201, res.get_json()
    return [r for r in db.rows("crc6f_hr_projectcontributorses") if r["crc6f_projectid"] == pid]


def task(db, name):
    return next(r for r in db.rows("crc6f_hr_taskdetailses") if r["crc6f_taskname"] == name)


def my_tasks(api, emp):
    return api.get(f"/api/my-tasks?user_id={emp}", who=emp).get_json()["tasks"]


def test_contributors_are_saved_once(api, db):
    rows = make_project(api, db, "VTAB901")
    assert {r["crc6f_employeeid"] for r in rows} == {"EMP001", "EMP004"}
    again = api.post("/api/projects/VTAB901/contributors", {"employeeId": "EMP001"})
    assert again.status_code == 400  # duplicate refused


def test_task_goes_to_the_assignee_only_and_rules_hold(api, db):
    make_project(api, db, "VTAB902")
    assert api.post("/api/projects/VTAB902/tasks", {"task_name": "Build A", "assigned_to": "EMP001:Asha",
                                                     "due_date": "2099-01-01"}).status_code == 201
    assert [t["task_name"] for t in my_tasks(api, "EMP001")] == ["Build A"]
    assert my_tasks(api, "EMP004") == []
    outsider = api.post("/api/projects/VTAB902/tasks", {"task_name": "X", "assigned_to": "EMP003:Meena"})
    assert outsider.status_code == 400 and outsider.get_json()["code"] == "NOT_A_CONTRIBUTOR"


def test_inactive_people_cannot_be_added_or_assigned(api, db):
    make_project(api, db, "VTAB903")
    next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == "EMP004")["crc6f_activeflag"] = False
    employee_scope.clear_cache()
    res = api.post("/api/projects/VTAB903/tasks", {"task_name": "Y", "assigned_to": "EMP004:Tara"})
    assert res.status_code == 400 and res.get_json()["code"] == "EMPLOYEE_INACTIVE"
    next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == "EMP006")["crc6f_activeflag"] = False
    employee_scope.clear_cache()
    res = api.post("/api/projects/VTAB903/contributors", {"employeeId": "EMP006"})
    assert res.status_code == 400 and res.get_json()["code"] == "EMPLOYEE_INACTIVE"


def test_status_sync_and_completed_on(api, db):
    make_project(api, db, "VTAB904")
    api.post("/api/projects/VTAB904/tasks", {"task_name": "Ship", "assigned_to": "EMP001:Asha"})
    guid = task(db, "Ship")["crc6f_hr_taskdetailsid"]
    assert api.patch(f"/api/tasks/{guid}", {"task_status": "In Progress"}).status_code == 200
    assert my_tasks(api, "EMP001")[0]["task_status"] == "In Progress"
    assert api.patch(f"/api/tasks/{guid}", {"task_status": "Completed"}).status_code == 200
    assert task(db, "Ship")["crc6f_completedon"] and my_tasks(api, "EMP001") == []
    api.patch(f"/api/tasks/{guid}", {"task_status": "In Progress"})
    assert task(db, "Ship")["crc6f_completedon"] is None


def test_removing_contributors(api, db):
    rows = make_project(api, db, "VTAB905")
    api.post("/api/projects/VTAB905/tasks", {"task_name": "Open one", "assigned_to": "EMP001:Asha"})
    by = {r["crc6f_employeeid"]: r["crc6f_hr_projectcontributorsid"] for r in rows}
    assert api.delete(f"/api/contributors/{by['EMP004']}").status_code == 200
    blocked = api.delete(f"/api/contributors/{by['EMP001']}")
    assert blocked.status_code == 409 and blocked.get_json()["tasks"][0]["task_name"] == "Open one"


def test_internal_projects(api, db):
    make_project(api, db, "VTAB906", category="internal")
    api.post("/api/projects/VTAB906/tasks", {"task_name": "Client meeting notes", "assigned_to": "EMP001:Asha",
                                             "phase_plan": "Done"})
    row = task(db, "Client meeting notes")
    assert row["crc6f_projectcategory"] == "internal" and "crc6f_phaseplan" not in row
    mine = my_tasks(api, "EMP001")
    assert mine[0]["category"] == "internal" and mine[0]["project_name"] == "Project VTAB906"
    listed = api.get("/api/projects?category=internal").get_json()["projects"]
    assert [p["crc6f_projectid"] for p in listed] == ["VTAB906"]
    assert api.post("/api/projects", {"crc6f_projectname": "Bad", "category": "weird"}).status_code == 400


def test_category_is_locked_once_there_are_tasks(api, db):
    make_project(api, db, "VTAB907")
    api.post("/api/projects/VTAB907/tasks", {"task_name": "T", "assigned_to": "EMP001:Asha"})
    rec = next(r for r in db.rows("crc6f_hr_projectheaders") if r["crc6f_projectid"] == "VTAB907")
    res = api.patch(f"/api/projects/{rec['crc6f_hr_projectheaderid']}", {"category": "internal"})
    assert res.status_code == 409


def test_soft_delete_hides_project_and_its_tasks(api, db):
    make_project(api, db, "VTAB908")
    api.post("/api/projects/VTAB908/tasks", {"task_name": "Gone", "assigned_to": "EMP001:Asha"})
    rec = next(r for r in db.rows("crc6f_hr_projectheaders") if r["crc6f_projectid"] == "VTAB908")
    assert api.delete(f"/api/projects/{rec['crc6f_hr_projectheaderid']}").status_code == 200
    assert rec["statecode"] == 1 and task(db, "Gone")  # nothing removed
    assert "VTAB908" not in [p["crc6f_projectid"] for p in api.get("/api/projects").get_json()["projects"]]


def test_ids_match_exactly():
    assert project_rules.parse_assignees("EMP001:Asha, emp-12:Ravi, Someone") == ["EMP001", "EMP012"]
    assert not project_rules.assigned_to_matches("EMP0012:X", "EMP001")
