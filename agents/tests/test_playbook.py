"""Apply: the approved playbook changes the next case; retiring restores the old rule (06 plan, phase 3)."""
import unittest
from datetime import timedelta

from agents.tests.fixtures_corrections import NOW, cases, make, notes_for


def entry(rt, kind, rec, issue="logged_over_shift", scope_type="global", scope_id=""):
    return rt.store.create_playbook_entry({"kind": kind, "issue_type": issue, "scope_type": scope_type,
                                           "scope_id": scope_id, "recommendation": rec, "evidence": {}, "reason": "test"})


class PlaybookTest(unittest.TestCase):
    def test_approved_entry_changes_the_next_message_and_retiring_restores_it(self):
        rt, clock, _, _ = make()
        eid = entry(rt, "assist", {"likely_cause": "timer_trimmed"})
        res = rt.loop.playbook.decide(eid, True, "EMP001")
        self.assertEqual(res["version"], 1)
        rt.tick_once()
        wf = cases(rt, "H13", "EMP015")[0]
        self.assertEqual(wf["context"]["learn"]["playbook_version"], 1, "the version is stamped on the case")
        note = notes_for(rt, "EMP015", wf["workflow_id"])[0]
        self.assertIn("Most often a timer was left running.", note["body"])
        self.assertEqual(note["assist"]["likely_cause"], "timer_trimmed")

        rt.loop.playbook.retire(eid, "EMP001")
        self.assertEqual(rt.store.active_playbook_version(), 2)
        clock.t = NOW + timedelta(days=7)
        rt.raw_repo.api._session.tables["crc6f_hr_timesheetlogs"].append(
            {"crc6f_hr_timesheetlogid": "TL-9", "crc6f_employeeid": "EMP015", "crc6f_workdate": "2026-12-14",
             "crc6f_projectid": "P1", "crc6f_taskid": "T3", "crc6f_hoursworked": 12.0})
        rt.supervisor.last_runs.clear()
        rt.tick_once()
        newest = sorted(cases(rt, "H13", "EMP015"), key=lambda w: w["workflow_id"])[-1]
        self.assertNotIn("cause_sentence", newest["context"]["learn"])
        self.assertNotIn("Most often", notes_for(rt, "EMP015", newest["workflow_id"])[0]["body"])

    def test_a_named_reviewer_is_required_and_decisions_are_audited(self):
        rt, _, _, _ = make()
        eid = entry(rt, "assist", {"likely_cause": "timer_trimmed"})
        with self.assertRaises(ValueError):
            rt.loop.playbook.decide(eid, True, "")
        rt.loop.playbook.decide(eid, False, "EMP001")
        self.assertEqual(rt.store.get_playbook_entry(eid)["status"], "rejected")
        self.assertFalse(rt.loop.playbook.decide(eid, True, "EMP001")["ok"], "already decided")
        self.assertTrue(any(a["action"] == "playbook.reject" for a in rt.store.audit_recent(50)))

    def test_scope_order_employee_then_team_then_global(self):
        rt, _, _, _ = make()
        pb = rt.loop.playbook
        g = entry(rt, "timing", {"remind_hour": 10})
        t = entry(rt, "timing", {"remind_hour": 11}, scope_type="team", scope_id="EMP003")
        for eid in (g, t):
            pb.decide(eid, True, "EMP001")
        self.assertEqual(pb.resolve("logged_over_shift", "timing", "EMP015", "EMP003")["id"], t)
        self.assertEqual(pb.resolve("logged_over_shift", "timing", "EMP099", "EMP777")["id"], g)
        e = entry(rt, "timing", {"remind_hour": 12}, scope_type="employee", scope_id="EMP015")
        pb.decide(e, True, "EMP001")
        self.assertEqual(pb.resolve("logged_over_shift", "timing", "EMP015", "EMP003")["id"], e)

    def test_family_entry_applies_to_members(self):
        rt, _, _, _ = make()
        eid = entry(rt, "timing", {"remind_hour": 10}, issue="time_logged_wrong")
        rt.loop.playbook.decide(eid, True, "EMP001")
        self.assertEqual(rt.loop.playbook.resolve("timer_past_shift_end", "timing")["id"], eid)

    def test_approving_a_newer_entry_supersedes_the_old_one(self):
        rt, _, _, _ = make()
        pb = rt.loop.playbook
        a = entry(rt, "escalation_wait", {"fix_window_days": 2})
        pb.decide(a, True, "EMP001")
        b = entry(rt, "escalation_wait", {"fix_window_days": 4})
        pb.decide(b, True, "EMP001")
        self.assertEqual(rt.store.get_playbook_entry(a)["status"], "superseded")
        self.assertEqual(pb.resolve("logged_over_shift", "escalation_wait")["id"], b)

    def test_learned_threshold_drops_cases_below_it(self):
        rt, _, _, _ = make()
        eid = entry(rt, "threshold", {"param": "tolerance_hours", "value": 3.0})
        rt.loop.playbook.decide(eid, True, "EMP001")
        rt.tick_once()
        self.assertEqual(cases(rt, "H13"), [], "2.5 hours over is below the learned 3.0 tolerance")

    def test_learned_escalation_wait_and_timing_are_used(self):
        rt, _, _, _ = make()
        for kind, rec in (("escalation_wait", {"fix_window_days": 1}), ("timing", {"remind_hour": 14})):
            rt.loop.playbook.decide(entry(rt, kind, rec), True, "EMP001")
        rt.tick_once()
        wf = cases(rt, "H13", "EMP015")[0]
        self.assertEqual(wf["context"]["learn"]["fix_window"], 1.0)
        self.assertEqual(wf["state"], "DETECTED", "waits for the learned hour")
        self.assertEqual(str(wf["next_action_at"])[11:16], "14:00")

    def test_retire_entry_makes_the_alert_logged_only(self):
        rt, _, _, _ = make()
        rt.loop.playbook.decide(entry(rt, "retire", {"mode": "logged_only"}), True, "EMP001")
        rt.tick_once()
        wf = cases(rt, "H13", "EMP015")[0]
        self.assertEqual(wf["outcome"], "LOGGED_ONLY")
        self.assertEqual(notes_for(rt, "EMP015", wf["workflow_id"]), [])

    def test_variant_test_is_off_by_default_and_stable_when_on(self):
        rt, _, _, _ = make()
        from agents.learning import assists
        from agents.learning.adapters import adapter_for

        a = adapter_for("H13")
        self.assertEqual({assists.choose(a, f"k{i}").variant for i in range(200)}, {"A"})
        picks = [assists.choose(a, f"k{i}", test_share=0.2).variant for i in range(1000)]
        self.assertTrue(120 <= picks.count("B") <= 280, picks.count("B"))
        self.assertEqual(picks, [assists.choose(a, f"k{i}", test_share=0.2).variant for i in range(1000)])


if __name__ == "__main__":
    unittest.main()
