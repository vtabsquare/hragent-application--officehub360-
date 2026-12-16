"""One test per Phase 1-3 scenario (Document 1 section 9): facts in, decision + state out.

The demo org's history is shaped so most of them fire on the first cycle; the
rest get the one fact they need patched into the demo repo before that cycle.
"""
import unittest
from datetime import datetime, timedelta, timezone

from agents.tests.test_scenarios import make_runtime, notes, wf


def cases(rt, sid):
    return [w for w in rt.store.list_workflows(limit=2000) if w["scenario_id"] == sid and not (w.get("context") or {}).get("seeded")]


class DemoFirstCycleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rt, cls.clock = make_runtime()
        cls.summary = cls.rt.tick_once()

    def one(self, sid):
        rows = cases(self.rt, sid)
        self.assertEqual(len(rows), 1, f"{sid}: {[(w['workflow_id'], w['state']) for w in rows]}")
        return rows[0]

    def test_no_errors(self):
        self.assertEqual(self.summary["errors"], 0, self.rt.supervisor.last_error)

    def test_att03_weekly_pattern_to_manager(self):
        w = wf(self.rt, "EMP010", "ATT-03")
        self.assertEqual(w["outcome"], "PATTERN_SHARED")
        self.assertGreaterEqual(w["context"]["count"], 3)
        self.assertTrue(any("late" in n["title"] for n in notes(self.rt, "EMP003")))
        self.assertFalse(any("late" in n["title"] for n in notes(self.rt, "EMP010")), "the employee is not nagged")

    def test_prm02_coaching_not_l3(self):
        w = wf(self.rt, "EMP012", "PRM-02")
        self.assertEqual(w["outcome"], "COACHING_REQUESTED")
        self.assertEqual(w["context"]["count"], 5, "4 overruns in history + today's PRM-01 case")
        self.assertFalse([n for n in notes(self.rt, "EMP001") if n["workflow_id"] == w["workflow_id"]])

    def test_lev02_capacity_note(self):
        mgrs = {w["context"]["manager_id"] for w in cases(self.rt, "LEV-02")}
        self.assertIn("EMP003", mgrs)  # EMP010 + EMP014 next week

    def test_lev03_balance_shortfall_to_approver(self):
        w = wf(self.rt, "EMP011", "LEV-03")
        self.assertEqual((w["context"]["balance"], w["context"]["after"]), (1.0, -1.0))
        self.assertTrue(any("exceeds their balance" in n["title"] for n in notes(self.rt, "EMP003")))

    def test_lev04_policy_review_to_l3(self):
        w = wf(self.rt, "EMP018", "LEV-04")
        self.assertEqual(w["outcome"], "POLICY_REVIEW_REQUESTED")
        self.assertTrue(any(n["workflow_id"] == w["workflow_id"] for n in notes(self.rt, "EMP001")))

    def test_ts05_one_rollup_per_manager(self):
        w = [x for x in cases(self.rt, "TS-05") if x["context"]["manager_id"] == "EMP003"][0]
        self.assertEqual(w["state"], "ROLLUP_SENT")
        missing = {m["employee_id"] for m in w["context"]["members"]}
        self.assertTrue({"EMP015"} <= missing)
        self.assertEqual(len([n for n in notes(self.rt, "EMP003") if n["workflow_id"] == w["workflow_id"]]), 1)

    def test_ts05_escalates_at_cutoff(self):
        rt, clock = make_runtime()
        rt.tick_once()
        clock.advance(7)  # demo cutoff is 0.1h
        rt.tick_once()
        w = [x for x in cases(rt, "TS-05") if x["context"]["manager_id"] == "EMP003"][0]
        self.assertEqual(w["outcome"], "ESCALATED")

    def test_ts06_hours_mismatch(self):
        w = [x for x in cases(self.rt, "TS-06") if x["context"]["manager_id"] == "EMP003"][0]
        self.assertIn("EMP014", [m["employee_id"] for m in w["context"]["members"]])

    def test_prj01_at_risk_goes_to_l3(self):
        w = self.one("PRJ-01")
        self.assertTrue(w["context"]["at_risk"])
        self.assertEqual(w["outcome"], "ESCALATED")

    def test_prj02_concentration(self):
        w = wf(self.rt, "EMP011", "PRJ-02")
        self.assertGreaterEqual(w["context"]["share_pct"], 70)

    def test_pol01_conflict_needs_l3(self):
        w = wf(self.rt, "EMP011", "POL-01")
        self.assertEqual((w["context"]["rule_id"], w["outcome"]), ("POL-01.D", "NEEDS_DECISION"))

    def test_l4_digests(self):
        for sid in ("ANL-02", "ANL-03"):
            w = self.one(sid)
            self.assertEqual(w["outcome"], "DIGEST_SENT")
            recips = {n["recipient_id"] for n in self.rt.store.recent_notifications(1000) if n["workflow_id"] == w["workflow_id"]}
            self.assertEqual(recips, {"EMP003", "EMP004"}, "L4 viewers only")

    def test_anl03_carries_outcome_metrics(self):
        """Document 2 section 6: digests gain resolved-without-escalation, median time, recurrence."""
        la = self.rt.router.agents["learning"]
        la.derive_outcomes()
        h = self.rt.router.agents["analytics"].org_health(self.clock().date())
        self.assertGreater(h["outcomes"]["cases"], 0)
        self.assertIsNotNone(h["outcomes"]["resolved_without_escalation_pct"])

    def test_compoff_employee_and_manager(self):
        w = wf(self.rt, "EMP017", "COMPOFF-01")
        self.assertEqual(w["outcome"], "NOTIFIED")
        self.assertTrue(any("comp-off" in n["title"] for n in notes(self.rt, "EMP017")))
        self.assertTrue(any("comp-off" in n["title"] for n in notes(self.rt, "EMP003")))

    def test_asset_of_leaver(self):
        self.assertEqual(self.one("ASSET-01")["context"]["asset_id"], "AST-101")

    def test_onboarding_overdue(self):
        self.assertIn("documents pending", self.one("ONB-01")["context"]["open_items"])

    def test_learning_cycle(self):
        w = self.one("LRN-01")
        self.assertEqual(w["outcome"], "LEARNING_DONE")
        self.assertGreaterEqual(len(w["context"]["suggestion_ids"]), 1)

    def test_correlation_attached_before_escalating(self):
        """Tier 3: ATT-01 escalation carries what else is true this week."""
        rt, clock = make_runtime()
        rt.tick_once()
        clock.advance(2)
        rt.tick_once()
        w = wf(rt, "EMP015")
        self.assertEqual(w["state"], "ESCALATED_L1")
        corr = rt.supervisor.correlate("EMP012", clock().date())
        self.assertIn("permission overrun", corr["summary"])


class FaceAuthTest(unittest.TestCase):
    def test_reassure_then_manager_if_it_persists(self):
        rt, clock = make_runtime()
        rt.tick_once()
        self.assertEqual(wf(rt, "EMP010", "FACEAUTH-01")["state"], "REASSURED")
        self.assertTrue(any("Face verification" in n["title"] for n in notes(rt, "EMP010")))
        clock.advance(4); rt.tick_once()
        self.assertEqual(wf(rt, "EMP010", "FACEAUTH-01")["outcome"], "MANAGER_INFORMED")

    def test_resolves_when_verified(self):
        rt, clock = make_runtime()
        rt.tick_once()
        rt.raw_repo.faceauth.clear()
        clock.advance(4); rt.tick_once()
        self.assertEqual(wf(rt, "EMP010", "FACEAUTH-01")["outcome"], "RESOLVED")


class PatchedDataTest(unittest.TestCase):
    def test_att04_team_anomaly(self):
        rt, clock = make_runtime()
        for emp in ("EMP010", "EMP011", "EMP012", "EMP017"):
            rt.raw_repo.attendance.pop(emp, None)
        rt.tick_once()
        w = [x for x in cases(rt, "ATT-04") if x["context"]["manager_id"] == "EMP003"][0]
        self.assertEqual(w["outcome"], "DATA_CHECK_REQUESTED")
        self.assertGreaterEqual(w["context"]["missing"], 5)

    def test_emp01_orphaned_reports(self):
        rt, clock = make_runtime()
        emps = rt.raw_repo.employees
        rt.raw_repo.employees = lambda: [{**e, "active": e["employee_id"] != "EMP004"} for e in emps()]
        rt.tick_once()
        w = cases(rt, "EMP-01")[0]
        self.assertEqual({p["employee_id"] for p in w["context"]["people"]}, {"EMP013", "EMP016", "EMP020"})

    def test_emp02_new_hire_without_manager(self):
        rt, clock = make_runtime()
        mgrs = rt.raw_repo.managers
        rt.raw_repo.managers = lambda: {k: v for k, v in mgrs().items() if k != "EMP020"}
        rt.tick_once()
        self.assertEqual(wf(rt, "EMP020", "EMP-02")["outcome"], "ADMIN_ALERTED")

    def test_emp03_level_mismatch(self):
        rt, clock = make_runtime()
        acl = rt.raw_repo.access_levels
        rt.raw_repo.access_levels = lambda: {**acl(), "EMP002": {"level": "L1", "status": "active"}}
        rt.tick_once()
        self.assertEqual(wf(rt, "EMP002", "EMP-03")["outcome"], "REVIEW_REQUESTED")

    def test_prj03_reassignment_churn(self):
        rt, clock = make_runtime()
        task = rt.raw_repo.tasks["EMP013"][0]
        holders = ["EMP013", "EMP016", "EMP013", "EMP016"]
        for i, holder in enumerate(holders):
            for emp in ("EMP013", "EMP016"):
                rt.raw_repo.tasks[emp] = [task] if emp == holder else []
            rt.tick_once()
            if i < len(holders) - 1:
                clock.advance(61)
        w = cases(rt, "PRJ-03")[0]
        self.assertEqual((w["context"]["task_id"], w["context"]["reassignments"]), ("TSK-301", 3))

    def _exceptions(self, rt, excused_escalated: bool, others: int = 4):
        """3 uses of one exception, plus outcome rows for excused and non-excused ATT-01 cases."""
        for i in range(3):
            rt.store.audit("EMP001", "exception.grant", f"WF-EXC-{i}", {"scenario_id": "ATT-01", "reason_code": "client_visit"})
            rt.store.write_outcome({"workflow_id": f"WF-EXC-{i}", "scenario_id": "ATT-01", "employee_id": "EMP050",
                                    "required_manager": excused_escalated, "recheck_after": None})
        for i in range(others):
            rt.store.write_outcome({"workflow_id": f"WF-OTH-{i}", "scenario_id": "ATT-01", "employee_id": "EMP051",
                                    "required_manager": i % 2 == 0, "recheck_after": None})

    def test_pol02_exception_reused(self):
        rt, clock = make_runtime()
        self._exceptions(rt, excused_escalated=False)
        rt.tick_once()
        w = cases(rt, "POL-02")[0]
        self.assertEqual((w["context"]["uses"], w["outcome"]), (3, "PROMOTION_PROPOSED"))
        e = w["context"]["effect"]
        self.assertEqual(e["verdict"], "better")
        self.assertEqual(e["with_exception"]["escalation_pct"], 0)

    def test_pol02_not_promoted_when_excused_cases_did_worse(self):
        """Document 2 section 6: promote only if the excused cases had better outcomes."""
        rt, clock = make_runtime()
        self._exceptions(rt, excused_escalated=True)
        rt.tick_once()
        self.assertEqual(cases(rt, "POL-02"), [])

    def test_pol02_waits_for_outcome_evidence(self):
        rt, clock = make_runtime()
        for i in range(3):  # reused 3 times, but none of those cases has an outcome row yet
            rt.store.audit("EMP001", "exception.grant", f"WF-NEW-{i}", {"scenario_id": "ATT-01", "reason_code": "client_visit"})
        la = rt.router.agents["learning"]
        self.assertEqual(la.exception_effect("ATT-01", [f"WF-NEW-{i}" for i in range(3)])["verdict"], "insufficient")
        rt.tick_once()
        self.assertEqual(cases(rt, "POL-02"), [])

    def test_prm02_recurring_goes_to_l3(self):
        rt, clock = make_runtime()
        old = clock().date() - timedelta(days=40)
        rt.store.create_workflow({"workflow_id": "WF-PRM02-OLD", "scenario_id": "PRM-02", "employee_id": "EMP012",
                                  "business_date": old, "state": "MANAGER_INFORMED", "status": "closed",
                                  "outcome": "COACHING_REQUESTED", "context": {}, "idempotency_key": "old-prm02",
                                  "updated_at": datetime(2026, 10, 1, tzinfo=timezone.utc)})
        rt.tick_once()
        self.assertEqual(wf(rt, "EMP012", "PRM-02")["outcome"], "ESCALATED_RECURRING")


class ProductionDefaultsTest(unittest.TestCase):
    def test_new_scenarios_start_live_with_real_data(self):
        """Production: a new scenario is seeded live (not in shadow mode); the global shadow switch is the
        only way to watch without delivering."""
        from agents.config import Settings
        from agents.core.runtime import Runtime
        from agents.db.demo_repo import DemoReadOnlyRepo
        from agents.db.store import MemoryStore

        s = Settings()
        s.data_source = "postgres"  # seeding logic only; repo/store are injected
        clock = lambda: datetime(2026, 12, 2, 11, 0, tzinfo=s.tz)
        rt = Runtime(settings=s, repo=DemoReadOnlyRepo(s.tz, clock()), store=MemoryStore(), clock=clock)
        rows = rt.store.scenarios()
        self.assertFalse(any(r["shadow_mode"] for r in rows.values()))
        self.assertEqual(len(rows), 30)  # 28 + LRN-02 (weekly learning note) + DIG-01 (administrators' daily digest)
        self.assertEqual(rt.store.list_workflows(), [], "no demo history outside the demo")
        self.assertIsNone(rows["COMPOFF-01"]["settings"].get("validity_days"),
                          "the app has no comp-off expiry: none is assumed until HR sets the policy")


if __name__ == "__main__":
    unittest.main()
