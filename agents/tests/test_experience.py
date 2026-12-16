"""Learning from corrections: Detect -> Help -> Observe -> Verify -> Record (06 plan, section 12).

The golden test is the EMP015 story from the plan, end to end, on the same
GET-only reader production uses.
"""
import os
import unittest
from datetime import timedelta

from agents.scenarios import extended
from agents.tests.fixtures_corrections import IST, NOW, cases, make, notes_for


def h13(rt, emp="EMP015"):
    rows = cases(rt, "H13", emp)
    return sorted(rows, key=lambda w: w["workflow_id"])


class GoldenEmp015Test(unittest.TestCase):
    """Detect -> assist -> fix -> verify -> experience -> personal hint, with exactly the expected fix type."""

    def test_the_whole_story(self):
        rt, clock, tables, _ = make()
        self.assertEqual(rt.tick_once()["errors"], 0, rt.supervisor.last_error)

        # 1. the agent notices: 10-hour shift, more logged
        wf = h13(rt)[0]
        self.assertEqual(wf["state"], "WATCHING")
        self.assertEqual(wf["status"], "open")
        self.assertIn("Your shift is 10 hours", wf["context"]["title"])
        note = notes_for(rt, "EMP015", wf["workflow_id"])[0]
        self.assertEqual(note["status"], "sent")  # live: no pilot list, the person the case is about is told
        self.assertEqual(note["email_status"], "disabled", "in-app only: email stays off")
        actions = [b["action"] for b in note["assist"]["buttons"]]
        self.assertEqual(actions, ["fixed_it", "approved_overtime", "not_applicable", "later"])
        self.assertEqual(note["assist"]["link"], "#/time-my-timesheet")
        self.assertIsNone(note["assist"]["hint"], "no history yet, so no hint")
        self.assertFalse([n for n in notes_for(rt, "EMP003") if n.get("assist")], "the manager never gets the buttons")

        # 2. EMP015 trims the long timer in the app and presses "Fixed it"
        next(r for r in tables["crc6f_hr_timesheetlogs"] if r["crc6f_hr_timesheetlogid"] == "TL-2")["crc6f_hoursworked"] = 1.5
        clock.advance(40)
        rt.loop.on_feedback(note, "EMP015", "fixed_it")
        rt.tick_once()

        # 3. the agents see the problem is gone and record what happened
        wf = rt.store.get_workflow(wf["workflow_id"])
        self.assertEqual((wf["status"], wf["outcome"]), ("closed", "FIXED"))
        e = rt.store.get_experience(wf["workflow_id"])
        self.assertEqual(e["issue_type"], "logged_over_shift")
        self.assertEqual(e["module"], "time_tracker")
        self.assertEqual(e["fix_type"], "timer_trimmed")
        self.assertEqual(e["resolution"], "fixed_by_user")
        self.assertEqual(e["response"], "fixed_it")
        self.assertEqual(e["minutes_to_fix"], 40)
        self.assertEqual(e["team_id"], "team:EMP003", "a team key, never a bare manager id")
        self.assertEqual(e["features"]["fix_evidence"], "snapshot_compare", "named from the rows before and after")
        self.assertTrue(e["features"]["verified_fresh"], "the verification read the data fresh")
        self.assertEqual(e["features"]["records_still_open"], 0)
        self.assertEqual(e["features"]["shift_hours"], 10.0)
        self.assertIsNotNone(e["recheck_after"], "a 14-day repeat check is scheduled")

        # 4. next time, the message starts from what fixed it last time
        tables["crc6f_hr_timesheetlogs"].append(
            {"crc6f_hr_timesheetlogid": "TL-9", "crc6f_employeeid": "EMP015", "crc6f_workdate": "2026-12-14",
             "crc6f_projectid": "P1", "crc6f_taskid": "T3", "crc6f_taskname": "Build", "crc6f_hoursworked": 12.0})
        clock.t = NOW + timedelta(days=7)
        rt.supervisor.last_runs.clear()
        rt.tick_once()
        second = h13(rt)[-1]
        self.assertNotEqual(second["workflow_id"], wf["workflow_id"])
        hint = second["context"]["learn"]["assist"]["hint"]
        self.assertEqual(hint, "Last time, trimming a long timer fixed this.")

        # and the repeat inside 14 days is noted on the first experience
        clock.t = NOW + timedelta(days=15)
        rt.loop.derive()
        self.assertEqual(rt.store.get_experience(wf["workflow_id"])["recurred_within_days"], 7)


class VerifyTest(unittest.TestCase):
    def test_resolved_without_being_told_is_resolved_itself(self):
        rt, clock, tables, _ = make(shadow=True)  # shadow: nobody is told
        rt.tick_once()
        wf = h13(rt)[0]
        self.assertEqual(wf["state"], "WATCHING")
        self.assertFalse(wf["context"]["learn"]["delivered"])
        # the shift is widened by HR: nothing in the person's rows changed
        tables["employee_shift_settings"][0]["shift_end"] = "22:00"
        clock.advance(61)
        rt.tick_once()
        e = rt.store.get_experience(wf["workflow_id"])
        self.assertEqual((e["resolution"], e["fix_type"], e["delivered_at"]), ("resolved_itself", "unknown", None))
        self.assertEqual(e["features"]["fix_evidence"], "none", "nothing in the rows shows how: recorded as unknown")

    def test_removed_and_moved_entries(self):
        for change, expected in (("remove", "duplicate_removed"), ("move", "moved_to_right_day")):
            rt, clock, tables, _ = make()
            rt.tick_once()
            wf = h13(rt)[0]
            logs = tables["crc6f_hr_timesheetlogs"]
            row = next(r for r in logs if r["crc6f_hr_timesheetlogid"] == "TL-2")
            if change == "remove":
                logs.remove(row)
            else:
                row["crc6f_workdate"] = "2026-12-04"
            clock.advance(61)
            rt.tick_once()
            self.assertEqual(rt.store.get_experience(wf["workflow_id"])["fix_type"], expected, change)

    def test_not_fixed_in_window_escalates_to_the_lead(self):
        rt, clock, tables, _ = make()
        rt.tick_once()
        wf = h13(rt)[0]
        for _ in range(4 * 24):
            clock.advance(60)
            rt.tick_once()
            if rt.store.get_workflow(wf["workflow_id"])["status"] == "closed":
                break
        wf = rt.store.get_workflow(wf["workflow_id"])
        self.assertEqual(wf["outcome"], "ESCALATED_UNFIXED")
        self.assertEqual(rt.store.get_experience(wf["workflow_id"])["resolution"], "escalated")
        self.assertTrue(any("Still not fixed" in n["title"] for n in notes_for(rt, "EMP003", wf["workflow_id"])))

    def test_quiet_rechecks_do_not_flood_the_decision_log(self):
        rt, clock, _, _ = make()
        rt.tick_once()
        wf = h13(rt)[0]
        before = len(rt.store.steps(wf["workflow_id"]))
        for _ in range(5):
            clock.advance(61)
            rt.tick_once()
        self.assertEqual(len(rt.store.steps(wf["workflow_id"])), before)

    def test_fixed_it_that_the_check_disagrees_with_is_flagged(self):
        rt, clock, _, _ = make()
        rt.tick_once()
        wf = h13(rt)[0]
        note = notes_for(rt, "EMP015", wf["workflow_id"])[0]
        rt.loop.on_feedback(note, "EMP015", "fixed_it")
        clock.advance(1)
        rt.tick_once()
        wf = rt.store.get_workflow(wf["workflow_id"])
        self.assertEqual(wf["state"], "WATCHING", "pressing the button alone does not close it")
        self.assertTrue(wf["context"]["learn"]["claim_disputed"])


class FeedbackTest(unittest.TestCase):
    def _case(self, **kw):
        rt, clock, tables, tf = make(**kw)
        rt.tick_once()
        wf = h13(rt)[0]
        return rt, clock, wf, notes_for(rt, "EMP015", wf["workflow_id"])[0]

    def test_not_applicable_closes_as_a_false_alarm(self):
        rt, _, wf, note = self._case()
        rt.loop.on_feedback(note, "EMP015", "not_applicable")
        e = rt.store.get_experience(wf["workflow_id"])
        self.assertEqual((e["response"], e["resolution"]), ("not_applicable", "dismissed"))
        self.assertEqual(rt.store.get_workflow(wf["workflow_id"])["outcome"], "NOT_APPLICABLE")

    def test_approved_overtime_is_explained_not_fixed(self):
        rt, _, wf, note = self._case()
        rt.loop.on_feedback(note, "EMP015", "approved_overtime")
        e = rt.store.get_experience(wf["workflow_id"])
        self.assertEqual((e["resolution"], e["fix_type"]), ("explained", "approved_overtime"))

    def test_remind_me_later_sends_one_reminder(self):
        rt, clock, wf, note = self._case()
        rt.loop.on_feedback(note, "EMP015", "later")
        remind_at = rt.store.get_workflow(wf["workflow_id"])["context"]["learn"]["remind_at"]
        self.assertTrue(remind_at)
        clock.advance(4 * 60 + 1)
        rt.tick_once()
        sent = [n for n in notes_for(rt, "EMP015", wf["workflow_id"]) if n["status"] == "sent"]
        self.assertEqual(len(sent), 2)
        self.assertTrue(sent[0]["dedupe_key"].endswith("reminder1"))

    def test_feedback_is_recorded(self):
        rt, _, wf, note = self._case()
        rt.loop.on_feedback(note, "EMP015", "opened")
        self.assertEqual([f["action"] for f in rt.store.feedback_for(workflow_id=wf["workflow_id"])], ["opened"])


class SwitchesTest(unittest.TestCase):
    def test_capture_off_records_nothing_and_behaves_as_before(self):
        rt, _, _, _ = make(capture=False)
        rt.tick_once()
        wf = h13(rt)[0]
        self.assertEqual((wf["state"], wf["outcome"]), ("INFORMED", "INFORMED"))
        self.assertNotIn("learn", wf["context"])
        rt.loop.derive()
        self.assertEqual(rt.store.experiences(), [])

    def test_apply_off_ignores_the_playbook(self):
        rt, _, _, _ = make(apply=False)
        eid = rt.store.create_playbook_entry({"kind": "assist", "issue_type": "logged_over_shift", "scope_type": "global",
                                              "scope_id": "", "recommendation": {"likely_cause": "timer_trimmed"},
                                              "evidence": {}, "reason": "test"})
        rt.loop.playbook.decide(eid, True, "EMP001")
        rt.tick_once()
        learn = h13(rt)[0]["context"]["learn"]
        self.assertIsNone(learn["playbook_version"])
        self.assertNotIn("cause_sentence", learn)
        self.assertIsNone(learn["assist"]["hint"])

    def test_module_switch(self):
        rt, _, _, _ = make()
        rt.store.set_policy("learning.modules", {"time_tracker": {"capture": False, "apply": False}}, "EMP001")
        self.assertFalse(rt.loop.capture_on("H13"))
        self.assertTrue(rt.loop.capture_on("A11"), "other modules keep their own switch")

    def test_scenario_level_switch_wins(self):
        rt, _, _, _ = make()
        sc = rt.supervisor.scenarios["H13"]
        rt.store.upsert_scenario("H13", sc.name, True, True, {**rt.scenario_settings("H13"), "learning": {"capture": False}},
                                 "EMP001")
        self.assertFalse(rt.loop.capture_on("H13"))


class TimerCheckTest(unittest.TestCase):
    """K15 needs running-timer data. The backend keeps it in a local file, not in Supabase, so the agents
    (which read Supabase only) mark K15 unavailable instead of reading a file from somewhere else."""

    def test_k15_is_unavailable_and_reports_nothing(self):
        late = NOW.replace(hour=19, minute=30)
        rt, _, _, _ = make(now=late)
        self.assertTrue(rt.supervisor.scenarios["K15"].unavailable)
        self.assertFalse(rt.store.scenarios()["K15"]["enabled"], "seeded switched off")
        self.assertEqual(rt.tick_once()["errors"], 0)
        self.assertEqual(cases(rt, "K15"), [])

    def test_no_check_reads_a_local_file(self):
        import inspect

        from agents.scenarios import extended

        src = inspect.getsource(extended)
        import re

        self.assertIsNone(re.search(r"(?<![\w.])open\(", src), "the checks read through the repository only")
        self.assertNotIn("json.load", src)
        self.assertFalse(hasattr(extended.Env, "time_entries"))

    def test_h13_no_longer_depends_on_timers(self):
        rt, _, _, _ = make()
        rt.tick_once()
        m = h13(rt)[0]["context"]["metrics"]
        self.assertNotIn("timer_past_shift_end", m)
        self.assertIn("long_single_entry", m)


class ClosurePathTest(unittest.TestCase):
    def test_answered_question_becomes_reason_given_without_the_note(self):
        rt, _, _, _ = make()
        # an overdue task for EMP016 -> K6 asks why
        rt.raw_repo.api._session.tables["crc6f_hr_taskdetailses"] = [
            {"crc6f_taskid": "T1", "crc6f_taskname": "Late thing", "crc6f_taskstatus": "In Progress",
             "crc6f_assignedto": "EMP016:Devi Test", "crc6f_duedate": "2026-12-01", "crc6f_projectid": "P1",
             "updated_at": "2026-11-01T10:00:00+00:00"}]
        rt.tick_once()
        q = next(q for q in extended.open_questions(rt, "EMP016") if q["workflow_id"].startswith("WF-K6-"))
        extended.answer_question(rt, q["workflow_id"], {"employee_id": "EMP016"}, "blocked", "my private health note")
        rt.loop.derive()
        e = rt.store.get_experience(q["workflow_id"])
        self.assertEqual((e["resolution"], e["fix_type"], e["features"]["reason"]), ("fixed_by_user", "reason_given", "blocked"))
        self.assertNotIn("private health note", str(rt.store.experiences()))
        self.assertNotIn("private health note", str(rt.store.playbook_entries()))

    def test_original_scenarios_keep_their_behaviour(self):
        from agents.tests.test_scenarios import make_runtime

        rt, clock = make_runtime()
        rt.tick_once()
        att = [w for w in rt.store.list_workflows(limit=2000) if w["scenario_id"] == "ATT-01"]
        self.assertTrue(att)
        self.assertFalse(any("learn" in (w.get("context") or {}) for w in att), "no learning block on the originals")
        clock.advance(120)
        rt.tick_once()
        rt.loop.derive()
        closed = [w for w in rt.store.list_workflows(limit=2000) if w["scenario_id"] == "ATT-01" and w["status"] == "closed"
                  and not w.get("drill") and not (w.get("context") or {}).get("seeded")]
        for w in closed:
            e = rt.store.get_experience(w["workflow_id"])
            self.assertIsNotNone(e, w["workflow_id"])
            self.assertEqual(e["issue_type"], "not_checked_in")


class PrivacyTest(unittest.TestCase):
    def test_experiences_hold_numbers_and_categories_only(self):
        rt, clock, tables, _ = make()
        rt.tick_once()
        for w in rt.store.open_workflows():
            if (w.get("context") or {}).get("learn", {}).get("watch"):
                rt.loop.finish(rt.supervisor, w, rt.now(), "not_fixed", None, "none")
        for e in rt.store.experiences():
            for k, v in e["features"].items():
                self.assertTrue(v is None or isinstance(v, (bool, int, float)) or (isinstance(v, str) and " " not in v),
                                (k, v))
            self.assertNotIn("Build", str(e), "task names never reach an experience")


if __name__ == "__main__":
    unittest.main()
