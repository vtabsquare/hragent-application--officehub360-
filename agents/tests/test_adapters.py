"""Adapters, the local memory file and the HTTP endpoints for learning from corrections (06 plan)."""
import os
import shutil
import tempfile
import unittest
from datetime import timedelta

import jwt

from agents.api.app import create_app
from agents.db.sqlite_store import SqliteStore
from agents.learning.adapters import MODULES, all_adapters, clean_features
from agents.tests.fixtures_corrections import NOW, cases, make, notes_for

SECRET = "test-secret-for-agents-api-0123456789"


class AdapterTest(unittest.TestCase):
    def test_every_adapter_points_at_a_real_scenario(self):
        rt, _, _, _ = make()
        missing = [a.scenario_id for a in all_adapters() if a.scenario_id not in rt.supervisor.scenarios]
        self.assertEqual(missing, [])

    def test_every_module_group_is_covered(self):
        self.assertEqual({a.module for a in all_adapters()}, set(MODULES))

    def test_fix_types_and_verify_modes_are_declared(self):
        for a in all_adapters():
            self.assertIn(a.verify, ("rerun", "rollup", "answer", "outcome", "none"), a.scenario_id)
            self.assertTrue(a.issue_type and a.module, a.scenario_id)
            if a.threshold:
                self.assertLess(a.threshold["lower"], a.threshold["upper"], a.scenario_id)

    def test_features_never_carry_text(self):
        got = clean_features({"hours": 12.5, "n": 3, "ok": True, "weekday": "Mon",
                              "note": "my private note about health", "who": "Kiran Test"})
        self.assertEqual(got, {"hours": 12.5, "n": 3, "ok": True, "weekday": "Mon"})


class SqliteRestartTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="agents-sqlite-")
        self.path = os.path.join(self.dir, "memory.sqlite3")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_experiences_feedback_playbook_and_cases_survive_a_restart(self):
        store = SqliteStore(self.path)
        rt, clock, tables, _ = make(store=store)
        rt.tick_once()
        wf = cases(rt, "H13", "EMP015")[0]
        note = notes_for(rt, "EMP015", wf["workflow_id"])[0]
        rt.loop.on_feedback(note, "EMP015", "opened")
        next(r for r in tables["crc6f_hr_timesheetlogs"] if r["crc6f_hr_timesheetlogid"] == "TL-2")["crc6f_hoursworked"] = 1
        clock.advance(61)
        rt.tick_once()
        eid = rt.store.create_playbook_entry({"kind": "assist", "issue_type": "logged_over_shift", "scope_type": "global",
                                              "scope_id": "", "recommendation": {"likely_cause": "timer_trimmed"},
                                              "evidence": {"n": 9}, "reason": "test"})
        rt.loop.playbook.decide(eid, True, "EMP001")
        before = store.counts()
        exp_before = store.get_experience(wf["workflow_id"])
        store.close()

        again = SqliteStore(self.path)
        self.assertEqual(again.counts(), before)
        e = again.get_experience(wf["workflow_id"])
        self.assertEqual((e["fix_type"], e["resolution"], e["minutes_to_fix"]),
                         (exp_before["fix_type"], exp_before["resolution"], exp_before["minutes_to_fix"]))
        self.assertEqual(e["raised_at"], exp_before["raised_at"])
        self.assertEqual(e["features"], exp_before["features"])
        self.assertEqual([f["action"] for f in again.feedback_for(workflow_id=wf["workflow_id"])], ["opened"])
        self.assertEqual(again.get_playbook_entry(eid)["status"], "approved")
        self.assertEqual(again.active_playbook_version(), 1)
        w = again.get_workflow(wf["workflow_id"])
        self.assertEqual((w["status"], w["outcome"]), ("closed", "FIXED"))
        self.assertEqual(w["business_date"], NOW.date(), "dates come back as dates")
        # new ids continue after the old ones, and idempotency keys still block a duplicate case
        self.assertFalse(again.create_workflow({**w, "workflow_id": "WF-DUP"}))
        nid = again.add_notification({"recipient_id": "EMP015", "status": "sent", "dedupe_key": "new-one",
                                      "title": "t", "body": "b"})
        self.assertGreater(nid, max(n["id"] for n in again.recent_notifications(1000) if n["id"] != nid))
        again.close()

    def test_a_restarted_engine_does_not_message_again(self):
        store = SqliteStore(self.path)
        rt, _, _, _ = make(store=store)
        rt.tick_once()
        sent = len([n for n in store.recent_notifications(1000) if n["status"] == "sent"])
        store.close()
        rt2, _, _, _ = make(store=SqliteStore(self.path))
        rt2.tick_once()
        self.assertEqual(len([n for n in rt2.store.recent_notifications(1000) if n["status"] == "sent"]), sent)
        rt2.store.close()


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock, self.tables, _ = make()
        self.rt.settings.jwt_secret, self.rt.settings.jwt_algorithm = SECRET, "HS256"
        self.client = create_app(self.rt).test_client()
        self.rt.tick_once()
        self.wf = cases(self.rt, "H13", "EMP015")[0]
        self.note = notes_for(self.rt, "EMP015", self.wf["workflow_id"])[0]

    def h(self, emp, level="L1", admin=False):
        tok = jwt.encode({"employee_id": emp, "access_level": level, "is_admin": admin}, SECRET, algorithm="HS256")
        return {"Authorization": f"Bearer {tok}"}

    def test_my_notifications_carry_the_buttons(self):
        rows = self.client.get("/agents-api/me/notifications", headers=self.h("EMP015")).get_json()["data"]
        mine = next(r for r in rows if r["workflow_id"] == self.wf["workflow_id"])
        self.assertTrue(mine["assist"]["open"])
        self.assertEqual(mine["assist"]["buttons"][0]["action"], "fixed_it")

    def test_feedback_only_on_your_own_notification(self):
        url = f"/agents-api/me/notifications/{self.note['id']}/feedback"
        self.assertEqual(self.client.post(url, json={"action": "fixed_it"}, headers=self.h("EMP016")).status_code, 404)
        self.assertEqual(self.client.post(url, json={"action": "delete_everything"}, headers=self.h("EMP015")).status_code, 400)
        r = self.client.post(url, json={"action": "not_applicable"}, headers=self.h("EMP015"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.rt.store.get_experience(self.wf["workflow_id"])["response"], "not_applicable")

    def test_funnel_and_quality_are_aggregates(self):
        self.client.post(f"/agents-api/me/notifications/{self.note['id']}/feedback", json={"action": "not_applicable"},
                         headers=self.h("EMP015"))
        self.assertEqual(self.client.get("/agents-api/learning/experience", headers=self.h("EMP015")).status_code, 403)
        d = self.client.get("/agents-api/learning/experience?days=30", headers=self.h("EMP003", "L2")).get_json()["data"]
        self.assertEqual(d["funnel"]["total"]["raised"], 1)
        self.assertNotIn("EMP015", str(d), "no names or ids in the funnel")
        q = self.client.get("/agents-api/learning/quality", headers=self.h("EMP003", "L2")).get_json()["data"]
        self.assertEqual(q["alerts"][0]["not_applicable_pct"], 100)

    def test_playbook_is_l3_only_and_decisions_need_a_reviewer(self):
        eid = self.rt.store.create_playbook_entry({"kind": "assist", "issue_type": "logged_over_shift",
                                                   "scope_type": "global", "scope_id": "",
                                                   "recommendation": {"likely_cause": "timer_trimmed"},
                                                   "evidence": {}, "reason": "test"})
        self.assertEqual(self.client.get("/agents-api/learning/playbook", headers=self.h("EMP003", "L2")).status_code, 403)
        self.assertEqual(self.client.get("/agents-api/learning/playbook", headers=self.h("EMP009", "L4", True)).status_code, 403)
        l3 = self.h("EMP001", "L3", True)
        rows = self.client.get("/agents-api/learning/playbook?status=proposed", headers=l3).get_json()["data"]
        self.assertEqual(rows[0]["scope_name"], "Whole organisation")
        self.assertEqual(self.client.post(f"/agents-api/learning/playbook/{eid}/decide", json={}, headers=l3).status_code, 400)
        r = self.client.post(f"/agents-api/learning/playbook/{eid}/decide", json={"approve": True}, headers=l3).get_json()
        self.assertEqual(r["data"]["version"], 1)
        r = self.client.post(f"/agents-api/learning/playbook/{eid}/retire", headers=l3).get_json()
        self.assertEqual(r["data"]["entry"]["status"], "retired")
        self.assertEqual(self.client.post(f"/agents-api/learning/playbook/{eid}/retire", headers=l3).status_code, 409)

    def test_settings(self):
        l3 = self.h("EMP001", "L3", True)
        d = self.client.put("/agents-api/learning/settings", headers=l3, json={
            "modules": {"attendance": {"apply": True}}, "variant_tests": {"logged_over_shift": 0.2, "made_up": 0.5}}
        ).get_json()["data"]
        self.assertTrue(d["modules"]["attendance"]["apply"])
        self.assertEqual(d["variant_tests"], {"logged_over_shift": 0.2}, "only issue types with two variants")
        self.assertEqual(self.rt.loop.variant_share("logged_over_shift"), 0.2)


if __name__ == "__main__":
    unittest.main()
