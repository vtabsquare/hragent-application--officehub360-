"""Requests and approvals (15 plan, phase 2) on the demo organisation, with an in-memory stand-in for the portal."""
import threading
import time
import unittest
from datetime import date, timedelta

import jwt

from agents.api.app import create_app
from agents.core.requests_desk import RequestDesk
from agents.tests.test_scenarios import make_runtime, notes

SECRET = "test-secret-for-the-request-desk-only"


class FakePortal:
    def __init__(self):
        self.rows, self.creates, self.fail, self.slow, self.tokens = {}, 0, "", 0, []
        self.rows["g1"] = {"task_id": "TSK-190", "task_name": "Attendance export", "assigned_to": "EMP010:Naveen K",
                           "due_date": "2026-11-29", "task_status": "In Progress", "project": "PRJ-HRMS"}

    def boards(self, project):
        return [{"board_id": "B1", "board_name": "Version 1"}, {"board_id": "B2", "board_name": "Version 2"}] if project == "PRJ-HRMS" else []

    def tasks(self, project):
        return [{"guid": g, "task_name": t["task_name"]} for g, t in self.rows.items() if t["project"] == project]

    def task(self, guid):
        return dict(self.rows.get(guid) or {})

    def create(self, project, body):
        time.sleep(self.slow)
        if self.fail == "before":
            raise RuntimeError("the database is busy")
        self.creates += 1
        self.rows[f"new{self.creates}"] = {**body, "task_id": f"TASK{self.creates:03d}", "project": project}
        if self.fail == "after":
            raise ConnectionError("reply lost")

    def update(self, guid, body):
        self.rows[guid].update(body)


class DeskTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock = make_runtime()
        self.rt.settings.jwt_secret, self.rt.settings.jwt_algorithm = SECRET, "HS256"
        self.portal = FakePortal()

        def portal_for(auth):
            self.portal.tokens.append(auth)
            return self.portal

        self.rt.desk = RequestDesk(self.rt, portal_for)
        self.client = create_app(self.rt).test_client()

    def call(self, emp, path="", body=None, level="L1", method=None):
        tok = jwt.encode({"employee_id": emp, "access_level": level, "is_admin": level == "L3"}, SECRET, algorithm="HS256")
        res = self.client.open(f"/agents-api/me/requests{path}", method=method or ("GET" if body is None else "POST"), json=body,
                               headers={"Authorization": f"Bearer {tok}"})
        return res.status_code, res.get_json()

    def draft(self, **over):
        return {"kind": "new", "project_id": "PRJ-HRMS", "board_id": "B1", "name": "Export to Excel", "description": "Monthly sheet",
                "priority": "High", "type": "Task", "start_date": "2026-12-02", "start_time": "11:30", "due_date": "2026-12-07",
                "due_time": "18:00", "about": "Attendance export", **over}

    def ask(self, emp="EMP010", **over):
        code, res = self.call(emp, "", self.draft(**over))
        self.assertEqual(code, 200, res)
        return res["data"]["id"]

    def decide(self, wf_id, emp="EMP003", level="L4", **body):
        return self.call(emp, f"/{wf_id}/decide", {"decision": "approve", **body}, level)

    # ------------------------------------------------------------ new task
    def test_approval_creates_one_task_with_every_detail(self):
        wf_id = self.ask()
        self.assertEqual(self.portal.creates, 0, "asking creates nothing")
        self.assertTrue(any("asking for a new task" in n["title"] for n in notes(self.rt, "EMP003")))
        code, res = self.decide(wf_id)
        self.assertEqual((code, res["data"]["state"]), (200, "DONE"))
        t = self.portal.rows["new1"]
        self.assertEqual((t["task_name"], t["assigned_to"], t["assigned_date"], t["due_date"], t["due_time"], t["board_id"], t["task_priority"]),
                         ("Export to Excel", "EMP010:Naveen K", "2026-12-02", "2026-12-07", "18:00", "B1", "High"))
        for words in ("Monthly sheet", "Attendance export", "11:30", "Naveen K (EMP010)", "Karthik S (EMP003)", res["data"]["ref"]):
            self.assertIn(words, t["task_description"])
        self.assertEqual(res["data"]["result"], {"verified": True, "task_guid": "new1", "task_id": "TASK001"})
        self.assertTrue(self.portal.tokens[-1].startswith("Bearer "), "saved with the approver's own sign-in")
        self.assertTrue(any("approved your request" in n["title"] for n in notes(self.rt, "EMP010")))
        mine = self.call("EMP010")[1]["data"]["mine"][0]
        self.assertEqual((mine["state"], mine["seen"]), ("DONE", False))
        self.call("EMP010", f"/{wf_id}/seen", {})
        self.assertTrue(self.call("EMP010")[1]["data"]["mine"][0]["seen"])

    # ------------------------------------------- 16 plan, phase E: overdue tasks
    def more_time(self, emp="EMP010", guid="g1", due="2026-12-08", **over):
        return self.call(emp, "", {"kind": "time", "task_guid": guid, "due_date": due, "reason": "Client sent files late", **over})

    def test_several_tasks_one_reason_decided_separately(self):
        self.portal.rows["g2"] = {**self.portal.rows["g1"], "task_id": "TSK-191", "task_name": "Export page"}
        self.portal.rows["g3"] = {**self.portal.rows["g1"], "task_id": "TSK-192", "assigned_to": "EMP011:Other P"}
        code, res = self.call("EMP010", "", {"kind": "time", "reason": "Client sent files late", "items": [
            {"task_guid": "g1", "due_date": "2026-12-08"}, {"task_guid": "g2", "due_date": "2026-12-09"}, {"task_guid": "g3", "due_date": "2026-12-09"}]})
        self.assertEqual((code, len(res["data"]["sent"]), len(res["data"]["failed"])), (200, 2, 1), "someone else's task is refused, the others go")
        one, two = res["data"]["sent"]
        self.assertEqual(self.decide(one["id"])[0], 200)
        self.assertEqual(self.decide(two["id"], decision="reject", reason="Finish this first")[0], 200)
        self.assertEqual((self.portal.rows["g1"]["due_date"], self.portal.rows["g2"]["due_date"]), ("2026-12-08", "2026-11-29"))

    def test_the_approver_sees_the_number_and_how_often_it_was_extended(self):
        self.decide(self.more_time()[1]["data"]["id"])
        self.more_time(due="2026-12-15")
        r = self.call("EMP003", level="L4")[1]["data"]["to_decide"][0]
        facts = {f["label"]: f["value"] for f in r["facts"]}
        self.assertEqual((r["task"], r["times_extended"], facts["Already extended"]), ("TSK-190 Attendance export", 1, "Once"))
        self.assertTrue(any("TSK-190" in n["body"] for n in notes(self.rt, "EMP003")))

    def test_a_reason_is_required_and_a_save_that_cannot_be_read_back_is_not_called_done(self):
        self.assertEqual(self.more_time(reason=" ")[0], 400)
        wf_id = self.more_time()[1]["data"]["id"]
        self.portal.update = lambda guid, body: None  # the portal says yes but nothing changed
        self.assertFalse(self.decide(wf_id)[1]["data"]["result"]["verified"])

    def test_no_answer_one_reminder_then_the_admins(self):
        self.more_time()
        asked = lambda who, level: self.call(who, level=level)[1]["data"]["to_decide"][0]["asked_me"]
        self.assertEqual(self.rt.desk.chase(), 0)
        self.assertFalse(asked("EMP001", "L3"), "admins can decide, but get no popup yet")
        self.clock.advance(26 * 60)
        self.assertEqual((self.rt.desk.chase(), self.rt.desk.chase()), (1, 0), "one reminder only")
        self.assertTrue(any("still waiting" in n["title"] for n in notes(self.rt, "EMP003")))
        self.clock.advance(26 * 60)
        self.assertEqual((self.rt.desk.chase(), self.rt.desk.chase()), (1, 0))
        self.assertTrue(asked("EMP001", "L3"))
        self.assertTrue(any("still waiting" in n["title"] for n in notes(self.rt, "EMP001")))

    def test_blocked_tells_the_manager_and_asks_nobody_to_decide(self):
        self.assertEqual(self.call("EMP010", "", {"kind": "blocked", "task_guid": "g1"})[0], 400)
        code, res = self.call("EMP010", "", {"kind": "blocked", "task_guid": "g1", "colleague": "EMP011", "reason": "API password"})
        self.assertEqual((code, res["data"]["state"]), (200, "TOLD"), res)
        self.assertTrue(any("blocked on TSK-190" in n["title"] for n in notes(self.rt, "EMP003")))
        self.assertEqual(self.call("EMP003", level="L4")[1]["data"]["to_decide"], [])

    def test_a_super_admin_decides_but_never_asks(self):
        wf_id = self.more_time()[1]["data"]["id"]
        self.assertEqual(self.more_time("EMP002")[0] in (403, 409), True)
        tok = lambda: self.call("EMP001", "", {"kind": "time", "task_guid": "g1", "due_date": "2026-12-08", "reason": "x"}, "L5")
        self.assertEqual(tok()[0], 403)
        self.assertEqual(self.decide(wf_id, "EMP001", "L5")[0], 200)
        self.assertEqual(self.call("EMP001", level="L5")[1]["data"]["decided"][0]["id"], wf_id)

    def test_pressed_twice_at_once_creates_one(self):
        wf_id, codes = self.ask(), []
        self.portal.slow = 0.2
        runs = [threading.Thread(target=lambda: codes.append(self.decide(wf_id)[0])) for _ in range(4)]
        [r.start() for r in runs]
        [r.join() for r in runs]
        self.assertEqual((sorted(codes), self.portal.creates), ([200, 409, 409, 409], 1))

    def test_lost_reply_is_found_not_repeated(self):
        wf_id = self.ask()
        self.portal.fail = "after"
        code, res = self.decide(wf_id)
        self.assertEqual((code, res["data"]["result"]["verified"], self.portal.creates), (200, True, 1))

    def test_failed_save_stays_waiting_and_can_be_retried(self):
        wf_id = self.ask()
        self.portal.fail = "before"
        code, res = self.decide(wf_id)
        self.assertEqual((code, self.portal.creates), (502, 0))
        self.assertIn("database is busy", res["error"])
        self.assertEqual(self.call("EMP003", level="L4")[1]["data"]["to_decide"][0]["state"], "PENDING")
        self.portal.fail = ""
        self.assertEqual((self.decide(wf_id)[0], self.portal.creates), (200, 1))

    def test_restart_while_saving_never_makes_a_second_task(self):
        wf_id = self.ask()
        self.decide(wf_id)
        wf = self.rt.store.get_workflow(wf_id)  # as if the service stopped just after the portal saved it
        self.rt.store.update_workflow(wf_id, state="SAVING", status="open", closed_at=None,
                                      context={**wf["context"], "saving_at": self.clock().isoformat(), "result": None})
        self.assertEqual(self.decide(wf_id)[0], 409, "still being saved")
        self.clock.advance(5)
        self.assertEqual((self.decide(wf_id)[0], self.portal.creates), (200, 1))

    def test_reject_creates_nothing_and_needs_a_reason(self):
        wf_id = self.ask()
        self.assertEqual(self.decide(wf_id, decision="reject")[0], 400)
        code, res = self.decide(wf_id, decision="reject", reason="Finish the export first")
        self.assertEqual((code, res["data"]["state"], res["data"]["note"], self.portal.creates), (200, "REJECTED", "Finish the export first", 0))
        self.assertEqual(self.decide(wf_id)[0], 409)

    def test_manager_changes_details_before_approving(self):
        wf_id = self.ask()
        self.assertEqual(self.decide(wf_id, changes={"due_date": "2020-01-01"})[0], 400)
        code, res = self.decide(wf_id, changes={"due_date": "2026-12-09", "priority": "Low", "project_id": "PRJ-SITE"})
        t = self.portal.rows["new1"]
        self.assertEqual((code, t["due_date"], t["task_priority"], t["project"]), (200, "2026-12-09", "Low", "PRJ-HRMS"))
        self.assertEqual(res["data"]["changed"], ["due_date", "priority"])

    def test_late_approval_moves_the_start(self):
        wf_id = self.ask()
        self.clock.advance(2 * 24 * 60)
        self.decide(wf_id)
        self.assertEqual(self.portal.rows["new1"]["assigned_date"], "2026-12-04")

    # ----------------------------------------------------------- more time
    def test_more_time_changes_only_the_due_date(self):
        before = dict(self.portal.rows["g1"])
        body = {"kind": "time", "task_guid": "g1", "due_date": "2026-12-08", "reason": "Waiting for test data"}
        self.assertEqual(self.call("EMP010", "", {**body, "reason": ""})[0], 400)
        self.assertEqual(self.call("EMP010", "", {**body, "due_date": "2026-11-28"})[0], 400)
        self.assertEqual(self.call("EMP011", "", body)[0], 409, "not their task")
        wf_id = self.call("EMP010", "", body)[1]["data"]["id"]
        self.assertEqual(self.portal.rows["g1"], before)
        self.assertEqual(self.decide(wf_id)[0], 200)
        self.assertEqual(self.portal.rows["g1"], {**before, "due_date": "2026-12-08"})

    def test_date_changed_meanwhile_asks_again(self):
        wf_id = self.call("EMP010", "", {"kind": "time", "task_guid": "g1", "due_date": "2026-12-08", "reason": "x y"})[1]["data"]["id"]
        self.portal.rows["g1"]["due_date"] = "2026-12-05"
        self.assertEqual(self.decide(wf_id)[0], 409)
        self.assertEqual(self.portal.rows["g1"]["due_date"], "2026-12-05")
        self.assertEqual(self.decide(wf_id)[0], 200)

    def test_closed_task_is_left_alone(self):
        wf_id = self.call("EMP010", "", {"kind": "time", "task_guid": "g1", "due_date": "2026-12-08", "reason": "x y"})[1]["data"]["id"]
        self.portal.rows["g1"]["task_status"] = "Completed"
        self.assertEqual((self.decide(wf_id)[0], self.portal.rows["g1"]["due_date"]), (409, "2026-11-29"))

    # ------------------------------------------------------- who may decide
    def test_who_may_decide(self):
        wf_id = self.ask()
        self.assertEqual(self.decide(wf_id, "EMP010", "L1")[0], 403, "never your own")
        self.assertEqual(self.decide(wf_id, "EMP010", "L3")[0], 403, "not even as an admin")
        self.assertEqual(self.decide(wf_id, "EMP004", "L4")[0], 403, "another team's lead")
        self.assertEqual(self.decide(wf_id, "EMP011", "L2")[0], 403, "a manager role alone is not enough")
        self.assertEqual(self.portal.creates, 0)
        self.assertEqual(self.call("EMP004", level="L4")[1]["data"]["to_decide"], [])
        self.assertEqual(self.client.get("/agents-api/me/requests").status_code, 401)
        self.assertEqual(self.decide(wf_id, "EMP002", "L2")[0], 200, "the manager above may")

    def test_stand_in_when_the_manager_is_away(self):
        self.rt.raw_repo.leaves.append({"leave_id": "X", "employee_id": "EMP003", "leave_type": "Casual Leave", "start_date": date(2026, 12, 2),
                                        "end_date": date(2026, 12, 3), "total_days": 2, "day_duration": "Full Day", "status": "approved", "reason": ""})
        self.rt.repo.invalidate()
        self.ask()
        asked = self.call("EMP002", level="L2")[1]["data"]["to_decide"]
        self.assertEqual((asked[0]["asked_me"], asked[0]["approvers"]), (True, ["Priya Raman"]))
        self.clock.advance(3 * 24 * 60)
        self.rt.repo.invalidate()
        self.assertTrue(self.call("EMP003", level="L4")[1]["data"]["to_decide"][0]["asked_me"], "back from leave")

    def test_no_manager_goes_to_an_admin(self):
        self.assertEqual(self.rt.desk.approvers("EMP999"), ["EMP001"])
        self.assertEqual(self.rt.desk.approvers("EMP001"), [])

    # -------------------------------------------------------------- asking
    def test_bad_requests(self):
        for over in ({"name": "ab"}, {"project_id": "PRJ-SITE"}, {"project_id": "NOPE"}, {"board_id": "B9"}, {"due_date": "2026-12-01"},
                     {"start_date": "2026-12-01"}, {"start_date": "2026-12-08"}, {"due_date": ""}, {"priority": "Urgent"}, {"start_time": "25:00"},
                     {"due_date": "2026-12-02", "start_time": "18:00", "due_time": "10:00"}, {"kind": "other"}):
            self.assertEqual(self.call("EMP010", "", self.draft(**over))[0], 400, over)
        self.assertEqual(self.call("EMP003", level="L4")[1]["data"]["to_decide"], [])

    def test_same_request_twice_and_withdrawing(self):
        wf_id = self.ask()
        self.assertEqual(self.call("EMP010", "", self.draft())[0], 409)
        self.assertEqual(self.call("EMP011", f"/{wf_id}/cancel", {})[0], 404)
        self.assertEqual(self.call("EMP010", f"/{wf_id}/cancel", {})[0], 200)
        self.assertEqual(self.decide(wf_id)[0], 409)
        self.ask()

    def test_options_and_boards(self):
        o = self.call("EMP010", "/options")[1]["data"]
        self.assertEqual(([p["id"] for p in o["projects"]], o["approvers"], o["start_date"]), (["PRJ-HRMS"], ["Karthik S"], "2026-12-02"))
        self.assertEqual(o["due_dates"][0], "2026-12-04")
        self.assertNotIn("2026-12-06", o["due_dates"] + o["more_dates"], "a Sunday")
        self.assertEqual(len(self.call("EMP010", "/boards?project=PRJ-HRMS")[1]["data"]), 2)
        self.assertEqual(self.call("EMP010", "/boards?project=PRJ-SITE")[0], 403)

    def test_manager_sees_the_workload(self):
        self.ask()
        facts = {f["label"]: f["value"] for f in self.call("EMP003", level="L4")[1]["data"]["to_decide"][0]["facts"]}
        self.assertEqual(facts["Their open tasks"], "1, 1 overdue")

    def test_engine_leaves_requests_alone(self):
        wf_id = self.ask()
        res = self.rt.tick_once()
        self.assertEqual((res["errors"], self.rt.store.get_workflow(wf_id)["state"]), (0, "PENDING"))
        self.decide(wf_id)
        self.clock.advance(24 * 60)
        self.assertEqual(self.rt.tick_once()["errors"], 0)


if __name__ == "__main__":
    unittest.main()
