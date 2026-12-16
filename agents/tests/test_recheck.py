"""'I'm done, check it' works for every alert: the agent re-runs the detection for that one case."""
import unittest

import jwt

from agents.api.app import create_app
from agents.core.recheck import recheck
from agents.tests.fixtures_corrections import cases, make, notes_for

SECRET = "test-secret-for-agents-api-0123456789"


class RecheckTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock, self.tables, _ = make()
        self.rt.settings.jwt_secret, self.rt.settings.jwt_algorithm = SECRET, "HS256"
        self.client = create_app(self.rt).test_client()
        self.rt.tick_once()

    def h(self, emp):
        return {"Authorization": f"Bearer {jwt.encode({'employee_id': emp, 'access_level': 'L1'}, SECRET, algorithm='HS256')}"}

    def test_the_problem_is_still_there_until_the_data_changes(self):
        wf = cases(self.rt, "H13", "EMP015")[0]
        self.assertEqual(recheck(self.rt, wf), "still")
        next(r for r in self.tables["crc6f_hr_timesheetlogs"] if r["crc6f_hr_timesheetlogid"] == "TL-2")["crc6f_hoursworked"] = 1
        self.assertEqual(recheck(self.rt, wf), "gone")

    def test_only_your_own_notification_and_a_watched_case_goes_to_the_learning_loop(self):
        wf = cases(self.rt, "H13", "EMP015")[0]
        note = notes_for(self.rt, "EMP015", wf["workflow_id"])[0]
        url = f"/agents-api/me/notifications/{note['id']}/recheck"
        self.assertEqual(self.client.post(url, headers=self.h("EMP016")).status_code, 404)
        r = self.client.post(url, headers=self.h("EMP015"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["result"], "watching")

    def test_a_case_that_is_not_watched_is_checked_and_closed_when_gone(self):
        wf = cases(self.rt, "H13", "EMP015")[0]
        note = notes_for(self.rt, "EMP015", wf["workflow_id"])[0]
        self.rt.store.update_workflow(wf["workflow_id"], state="INFORMED")  # as for an alert with no learning
        url = f"/agents-api/me/notifications/{note['id']}/recheck"
        self.assertEqual(self.client.post(url, headers=self.h("EMP015")).get_json()["data"]["result"], "still")
        self.assertEqual(self.rt.store.get_workflow(wf["workflow_id"])["status"], "open")
        next(r for r in self.tables["crc6f_hr_timesheetlogs"] if r["crc6f_hr_timesheetlogid"] == "TL-2")["crc6f_hoursworked"] = 1
        self.assertEqual(self.client.post(url, headers=self.h("EMP015")).get_json()["data"]["result"], "gone")
        w = self.rt.store.get_workflow(wf["workflow_id"])
        self.assertEqual((w["status"], w["outcome"]), ("closed", "RESOLVED"))


class LoggedOverShiftMakeupTest(unittest.TestCase):
    """H13: permission time made up on a day is extra time that day, not over-logging."""

    def test_made_up_permission_hours_are_not_flagged(self):
        rt, _, tables, _ = make()
        tables.setdefault("crc6f_permissions", []).append({
            "crc6f_permission_code": "PRM-T", "crc6f_employeeid": "EMP015", "crc6f_date": "2026-12-04",
            "crc6f_starttime": "10:00", "crc6f_endtime": "12:30", "crc6f_status": "approved",
            "crc6f_compensationmode": "today", "crc6f_makeupdate": "2026-12-07", "crc6f_compensationhours": 2.5,
            "crc6f_compensated": False})
        rt.tick_once()
        self.assertEqual(cases(rt, "H13", "EMP015"), [], "12.5h logged on a 10h shift with 2.5h to make up is fine")

    def test_without_make_up_the_day_is_flagged(self):
        rt, _, _, _ = make()
        rt.tick_once()
        self.assertEqual(len(cases(rt, "H13", "EMP015")), 1)


if __name__ == "__main__":
    unittest.main()
