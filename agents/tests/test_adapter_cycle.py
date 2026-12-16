"""13 plan, section 6.5: one cycle per adapter, on the same GET-only reader production uses.

For each scenario in agents/learning/ready.py:
  1. facts that trigger the check (the shared fixture of test_coverage.py, plus a small setup where needed)
  2. a cycle: the case, its state (WATCHING, ASKED or INFORMED), buttons or draft where the adapter has them
  3. the facts change as a person would change them, the recheck runs, and the resolution and fix type are
     the ones the evidence supports ("unknown" when the rows do not show how)
  4. the experience row holds numbers, booleans and short codes only, with its source and adapter version
  5. nothing was written to the application (the reader has no write method at all)
A scenario cannot be shown as "learning ready" in the register unless it is cycled here.
"""
import copy
import unittest
from datetime import datetime, timedelta

from agents.config import Settings
from agents.core.runtime import Runtime
from agents.db.store import MemoryStore
from agents.db.supabase_repo import RestReader, SupabaseReadOnlyRepo
from agents.learning.adapters import adapter_for, clean_features
from agents.learning.ready import READY
from agents.scenarios.extended import answer_question
from agents.tests.test_coverage import DAY, FEED, IST, NOW, SECRET, FakeFeed, FakeSession, tables


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, minutes):
        self.t += timedelta(minutes=minutes)


def build(sid, prepare=None, now=NOW):
    t = tables()
    feed = FakeFeed(copy.deepcopy(FEED))
    if prepare:
        prepare(t, feed.data)
    s = Settings()
    s.data_source, s.global_shadow, s.email_enabled, s.llm_enabled = "supabase", False, False, False
    s.socket_server_url, s.run_now, s.location_checks, s.compoff_valid_days = "", True, True, 30
    s.jwt_secret, s.jwt_algorithm = SECRET, "HS256"
    session = FakeSession(t)
    repo = SupabaseReadOnlyRepo(RestReader("http://test.local", "k", session=session, ttl_seconds=0), IST)
    clock = Clock(now)
    rt = Runtime(settings=s, repo=repo, store=MemoryStore(), clock=clock, feed=feed)
    for k, row in rt.store.scenarios().items():  # only the scenario under test runs
        rt.store.upsert_scenario(k, row.get("name") or k, False, False, row.get("settings") or {}, "test", overwrite=True)
    cfg = {**rt.scenario_settings(sid), "run_at": "00:00"}
    if "weekday" in cfg:
        cfg["weekday"] = now.weekday()
    rt.store.upsert_scenario(sid, sid, True, False, cfg, "test", overwrite=True)
    return rt, t, feed.data, clock, session


def cases(rt, sid):
    return sorted(rt.store.workflows_in_range(DAY - timedelta(days=40), DAY + timedelta(days=40), scenario_id=sid,
                                              limit=5000), key=lambda w: w["workflow_id"])


def approve_submission(text, emp, status):
    return text.replace("sub:pending", f"sub:{status}") if emp in text else text


# ------------------------------------------------------------------------- watched cases
# sid -> (prepare(tables, feed), pick(workflow) -> bool, fix(tables, feed, rt), expected fix type, expected resolution)
def _leaves_cancelled(t, f, rt):
    for x in t["crc6f_table14s"]:
        if x["crc6f_status"] == "approved" and "2026-12-09" <= x["crc6f_startdate"] <= "2026-12-15":
            x["crc6f_status"] = "cancelled"


def _a15(t, f, rt):
    for r in t["crc6f_table13s"]:
        r["crc6f_duration_intext"] = str(r.get("crc6f_duration_intext") or "").replace(" [MANUAL:P]", "")


def _s2_prepare(t, f):
    t["employee_shift_settings"] = [{"employee_id": "EMP002", "shift_start": "09:00", "shift_end": "18:00",
                                     "grace_minutes": 15, "work_week": "mon-sat"}]


def _s2(t, f, rt):
    t["employee_shift_settings"][0].update(shift_start="09:45", shift_end="18:45")


def _project(t, pid):
    return next(p for p in t["crc6f_hr_projectheaders"] if p["crc6f_projectid"] == pid)


def _task(t, tid):
    return next(x for x in t["crc6f_hr_taskdetailses"] if x["crc6f_taskid"] == tid)


def _a13_fix(t, f, rt):
    t["crc6f_table13s"].append({"crc6f_employeeid": "EMP006", "crc6f_attendanceid": "SUBMIT-EMP006-2026-11",
                                "crc6f_date": "1826-11-01", "crc6f_duration_intext": "sub:pending|EMP006|2026-11|20261208120000"})


def _a13b(t, f, rt):
    for r in t["crc6f_table13s"]:
        if str(r.get("crc6f_attendanceid") or "").startswith("SUBMIT-"):
            r["crc6f_duration_intext"] = r["crc6f_duration_intext"].replace("sub:pending", "sub:approved")


def _h10(t, f, rt):
    f["timesheet_submissions"].append({"employee_id": "EMP002", "date": "2026-11-24", "status": "pending",
                                       "submitted_at": NOW.isoformat(), "hours": 40})


def _h11(t, f, rt):
    t["crc6f_hr_timesheetlogs"].append({"crc6f_hr_timesheetlogid": "TL-H11", "crc6f_employeeid": "EMP008",
                                        "crc6f_workdate": "2026-12-07", "crc6f_projectid": "P1", "crc6f_taskid": "TK0",
                                        "crc6f_taskname": "TK0", "crc6f_hoursworked": 4.0})


def _g2(t, f, rt):
    f["backup_status"].update(last_backup_date=DAY.isoformat(), last_backup_status="success")


def _p7_prepare(rt):
    for i in range(12, 0, -1):
        rt.snapshots.record("task_phases", DAY - timedelta(days=i), {"T1": {"plan": "open", "development": "in progress"}})


def _p7(t, f, rt):
    _task(t, "T1")["crc6f_development"] = "Completed"


def _i5(t, f, rt):
    t["crc6f_hr_interndetailses"] = [r for r in t["crc6f_hr_interndetailses"] if r["crc6f_employeeid"] != "EMP099"]
    next(p for p in t["crc6f_table12s"] if p["crc6f_employeeid"] == "EMP007")["crc6f_employeeflag"] = "Intern"


def _e4(t, f, rt):
    _task(t, "T6")["crc6f_assignedto"] = "EMP002:Ravi Test"
    for a in t["crc6f_hr_assetdetailses"]:
        if a["crc6f_employeeid"] == "EMP050":
            a["crc6f_employeeid"] = "EMP002"
    t["crc6f_hr_login_detailses"] = [x for x in t["crc6f_hr_login_detailses"] if "EMP050" not in str(x.values())
                                     and "old@t.local" not in str(x.values())]
    for h in t["crc6f_hierarchies"]:
        if h["crc6f_managerid"] == "EMP060":
            h["crc6f_managerid"] = "EMP003"


def _intern(t, **kw):
    next(r for r in t["crc6f_hr_interndetailses"] if r["crc6f_employeeid"] == "EMP005").update(kw)


WATCHED = {
    "S4": (None, None, _leaves_cancelled, "leave_moved", "fixed_by_other"),
    "A15": (None, None, _a15, "unknown", "fixed_by_other"),
    "S2": (_s2_prepare, None, _s2, "shift_adjusted", "fixed_by_other"),
    "C1": (None, None, lambda t, f, rt: _project(t, "P2").update(crc6f_estimationcost=1_000_000), "estimate_updated",
           "fixed_by_other"),
    "C6": (None, None, lambda t, f, rt: _project(t, "P2").update(crc6f_estimationcost=1_000_000), "unknown",
           "fixed_by_other"),
    "O1": (None, None, lambda t, f, rt: next(b for b in t["crc6f_hr_leavemangements"]
                                             if b["crc6f_employeeid"] == "EMP008").update(crc6f_compoff=0),
           "compoff_used", "fixed_by_user"),
    "P8": (None, None, lambda t, f, rt: _task(t, "T1").update(crc6f_phaseplan="Completed"), "phase_corrected",
           "fixed_by_other"),
    "H9": (None, None, lambda t, f, rt: f["timesheet_submissions"][0].update(status="approved"), "timesheet_decided",
           "fixed_by_other"),
    "H10": (None, None, _h10, "resubmitted", "fixed_by_user"),
    "A13": (None, lambda w: w["employee_id"] == "EMP006", _a13_fix, "month_submitted", "fixed_by_user"),
    "A13B": (None, None, _a13b, "report_decided", "fixed_by_other"),
    "H11": (None, None, _h11, "entries_added", "fixed_by_user"),
    "G2": (None, None, _g2, "backup_ok", "fixed_by_other"),
    "I1": (None, None, lambda t, f, rt: _intern(t, crc6f_probationend="2027-03-31"), "intern_record_updated",
           "fixed_by_other"),
    "I3": (None, None, lambda t, f, rt: _intern(t, crc6f_paidtrainingsalary=12000, crc6f_probationsalary=15000,
                                                crc6f_postprobsalary=18000), "intern_record_updated", "fixed_by_other"),
    "I5": (None, None, _i5, "intern_record_updated", "fixed_by_other"),
    "E4": (None, None, _e4, "leftovers_cleared", "fixed_by_other"),
    "T1": (None, None, lambda t, f, rt: _task(t, "T5").update(crc6f_taskstatus="Completed"), "tasks_closed",
           "fixed_by_other"),
    "T2": (None, None, lambda t, f, rt: [_task(t, x).update(crc6f_assignedto="EMP002:Ravi Test") for x in ("T3", "T6")],
           "assignee_changed", "fixed_by_other"),
    "C7": (None, None, lambda t, f, rt: t["crc6f_hr_clients"].append(
        {"crc6f_clientid": "C2", "crc6f_clientname": "Acme", "crc6f_companyname": "Acme Ltd", "crc6f_email": "a@acme.test",
         "crc6f_phone": "2"}), "client_linked", "fixed_by_other"),
    "L1": (None, None, lambda t, f, rt: next(x for x in t["crc6f_table14s"] if x["crc6f_leaveid"] == "L10").update(
        crc6f_approvedby="EMP003"), "unknown", "fixed_by_other"),
    "L2": (None, None, lambda t, f, rt: [x.update(crc6f_status="cancelled") for x in t["crc6f_table14s"]
                                         if x["crc6f_leaveid"] in ("L11", "L12")], "unknown", "fixed_by_other"),
    "L3": (None, None, lambda t, f, rt: t.__setitem__("crc6f_table13s", [r for r in t["crc6f_table13s"]
                                                                          if r.get("crc6f_status") != "A"]),
           "unknown", "fixed_by_other"),
    "M6": (None, None, lambda t, f, rt: next(p for p in t["crc6f_permissions"] if p["crc6f_permission_code"] == "PR2")
           .update(crc6f_status="rejected"), "permission_cancelled", "fixed_by_other"),
    "O7": (None, None, lambda t, f, rt: t.__setitem__("crc6f_hr_holidayses", [h for h in t["crc6f_hr_holidayses"]
                                                                               if h["crc6f_holidayname"] != "Christmas again"]),
           "holiday_list_fixed", "fixed_by_other"),
    "P7": ("snap", None, _p7, "phase_advanced", "fixed_by_other"),
}
ASKED = ("A7", "K9", "I2", "S7")
NOTICES = ("Z3", "P13", "V7", "V9", "V10", "V11", "R3", "Q4", "G4", "K13", "K14", "H12", "P15", "I4", "E5", "F8")


class CycleTest(unittest.TestCase):
    maxDiff = None

    def assert_experience(self, rt, wf, session, resolution, fix_type=None):
        e = rt.store.get_experience(wf["workflow_id"])
        a = adapter_for(wf["scenario_id"])
        self.assertIsNotNone(e, f"{wf['scenario_id']}: no experience row")
        self.assertEqual((e["module"], e["issue_type"]), (a.module, a.issue_type))
        self.assertEqual(e["resolution"], resolution, wf["scenario_id"])
        if fix_type is not None:
            self.assertEqual(e["fix_type"], fix_type, wf["scenario_id"])
        self.assertEqual(e["features"], clean_features(e["features"]), "numbers, booleans and short codes only")
        for v in e["features"].values():
            self.assertFalse(isinstance(v, str) and (" " in v or len(v) > 24), wf["scenario_id"])
        self.assertEqual(e["experience_source"], "live")
        self.assertEqual(e["adapter_version"], a.version_tag)
        self.assertFalse(any(hasattr(session, m) for m in ("post", "patch", "put", "delete")), "GET-only reader")
        return e

    def test_watched_checks_close_on_changed_data_with_the_evidenced_fix(self):
        for sid, (prepare, pick, fix, fix_type, resolution) in sorted(WATCHED.items()):
            with self.subTest(sid=sid):
                a = adapter_for(sid)
                rt, t, feed, clock, session = build(sid, prepare if callable(prepare) else None)
                if prepare == "snap":
                    _p7_prepare(rt)
                self.assertEqual(rt.tick_once()["errors"], 0, rt.supervisor.last_error)
                mine = [w for w in cases(rt, sid) if not pick or pick(w)]
                self.assertTrue(mine, f"{sid}: the fixture raised no case")
                wf = mine[0]
                self.assertEqual(wf["state"], "WATCHING", sid)
                learn = wf["context"]["learn"]
                self.assertTrue(learn["delivered"], f"{sid}: delivered (live)")
                if a.snapshot:
                    self.assertIn("snapshot", learn, f"{sid}: rows kept at detection")
                if a.personal:
                    self.assertTrue(learn.get("assist"), f"{sid}: the person gets the buttons")
                fix(t, feed, rt)
                clock.advance(a.recheck_minutes + 1)
                self.assertEqual(rt.tick_once()["errors"], 0, rt.supervisor.last_error)
                wf = rt.store.get_workflow(wf["workflow_id"])
                self.assertEqual((wf["status"], wf["outcome"]), ("closed", "FIXED"), sid)
                e = self.assert_experience(rt, wf, session, resolution, fix_type)
                self.assertTrue(e["features"]["verified_fresh"])

    def test_watched_checks_that_stay_open_are_not_fixed(self):
        """The same check with nothing changed: still WATCHING after a recheck, then not fixed at the window end."""
        for sid in ("T1", "C7", "H9"):
            with self.subTest(sid=sid):
                a = adapter_for(sid)
                rt, t, feed, clock, session = build(sid)
                rt.tick_once()
                wf = cases(rt, sid)[0]
                clock.advance(a.recheck_minutes + 1)
                rt.tick_once()
                self.assertEqual(rt.store.get_workflow(wf["workflow_id"])["state"], "WATCHING", sid)
                for _ in range(400):
                    clock.advance(a.recheck_minutes + 1)
                    rt.tick_once()
                    if rt.store.get_workflow(wf["workflow_id"])["status"] == "closed":
                        break
                e = rt.store.get_experience(wf["workflow_id"])
                self.assertIn(e["resolution"], ("not_fixed", "escalated"), sid)
                self.assertIsNone(e["fix_type"])

    def test_a_watched_case_is_not_raised_twice_while_open(self):
        """13 plan, section 6.4 item 5: G2 repeats daily but stays WATCHING longer than a day."""
        rt, t, feed, clock, session = build("G2")
        rt.tick_once()
        first = cases(rt, "G2")
        clock.advance(60 * 24)
        rt.supervisor.last_runs.clear()
        rt.tick_once()
        self.assertEqual(len(cases(rt, "G2")), len(first))

    def test_asked_checks_record_the_chosen_reason(self):
        for sid in ASKED:
            with self.subTest(sid=sid):
                rt, t, feed, clock, session = build(sid)
                self.assertEqual(rt.tick_once()["errors"], 0, rt.supervisor.last_error)
                wf = cases(rt, sid)[0]
                self.assertEqual(wf["state"], "ASKED", sid)
                who = wf["context"]["asked_ids"][0]
                choice = rt.supervisor.scenarios[sid].spec["ask"][0]["id"]
                res = answer_question(rt, wf["workflow_id"], {"employee_id": who, "level": "L1"}, choice,
                                      "a private note that must never reach the experience")
                self.assertTrue(res["ok"], res)
                rt.loop.derive()
                e = self.assert_experience(rt, rt.store.get_workflow(wf["workflow_id"]), session,
                                           "fixed_by_other" if not adapter_for(sid).personal else "fixed_by_user",
                                           "reason_given")
                self.assertEqual(e["features"]["reason"], choice)
                self.assertNotIn("private", str(e))

    def test_notices_record_only_whether_they_were_useful(self):
        for sid in NOTICES:
            with self.subTest(sid=sid):
                rt, t, feed, clock, session = build(sid)
                self.assertEqual(rt.tick_once()["errors"], 0, rt.supervisor.last_error)
                wf = cases(rt, sid)[0]
                self.assertEqual(wf["outcome"], "INFORMED", sid)
                self.assertTrue(adapter_for(sid).no_learning, f"{sid}: says why it learns only usefulness")
                rt.loop.derive()
                self.assert_experience(rt, wf, session, "unverified", None)

    def test_drafts_reach_the_person_with_copy_text(self):
        for sid in ("K14", "K13", "P15", "H11"):
            with self.subTest(sid=sid):
                rt, t, feed, clock, session = build(sid)
                rt.tick_once()
                wf = cases(rt, sid)[0]
                notes = [n for n in rt.store.recent_notifications(500) if n.get("workflow_id") == wf["workflow_id"]]
                self.assertTrue(any(n.get("draft") for n in notes), f"{sid}: the draft travels with the notice")

    def test_snapshot_notices_r6_g5(self):
        for sid in ("R6", "G5"):
            with self.subTest(sid=sid):
                rt, t, feed, clock, session = build(sid)
                rt.tick_once()  # first day: the snapshot to compare with
                t["role_permissions"][0]["enabled"] = False
                t["shift_presets"][0]["grace_minutes"] = 30
                clock.advance(60 * 24)
                rt.supervisor.last_runs.clear()
                rt.tick_once()
                wf = cases(rt, sid)[0]
                rt.loop.derive()
                self.assert_experience(rt, wf, session, "unverified", None)

    def test_s9_fault_report_is_a_notice(self):
        rt, t, feed, clock, session = build("S9")
        ctx = {"title": "Fault reported: Laptop", "body": "Ravi Test reports: Physically broken.", "facts": [],
               "employee_name": "Ravi Test", "case_key": "EMP002:A1:x"}
        rt.supervisor.start_workflow("S9", DAY, "EMP002", "EMP002:A1:x", ctx, NOW)
        rt.tick_once()
        wf = cases(rt, "S9")[0]
        rt.loop.derive()
        self.assert_experience(rt, wf, session, "unverified", None)

    def test_ready_list_matches_what_this_suite_cycles(self):
        cycled = set(WATCHED) | set(ASKED) | set(NOTICES) | {"R6", "G5", "S9"}
        self.assertEqual(set(READY), cycled)
        for sid in READY:
            self.assertIsNotNone(adapter_for(sid), sid)


class ShadowSourceTest(unittest.TestCase):
    def test_a_case_raised_in_shadow_is_a_baseline_row(self):
        rt, t, feed, clock, session = build("C7")
        row = rt.store.scenarios()["C7"]
        rt.store.upsert_scenario("C7", "C7", True, True, row["settings"], "test", overwrite=True)  # shadow
        rt.tick_once()
        wf = cases(rt, "C7")[0]
        self.assertFalse(wf["context"]["learn"]["delivered"])
        WATCHED["C7"][2](t, feed, rt)
        clock.advance(adapter_for("C7").recheck_minutes + 1)
        rt.tick_once()
        e = rt.store.get_experience(wf["workflow_id"])
        self.assertEqual((e["experience_source"], e["resolution"]), ("shadow", "resolved_itself"))


if __name__ == "__main__":
    unittest.main()
