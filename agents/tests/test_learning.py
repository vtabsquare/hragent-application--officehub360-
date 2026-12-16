"""Learning mechanism tests (Document 2, section 7) plus the L3-only approval path."""
import random
import unittest
from datetime import date, datetime, timedelta, timezone

from agents.domain import learning_stats as st
from agents.specialists.learning import Target
from agents.tests.test_scenarios import IST, make_runtime

CFG = {"lookback_days": 42, "validation_days": 14, "min_training_samples": 20, "min_validation_samples": 10,
       "min_delta": 5, "validation_stage": "outcome", "min_outcome_rows": 8, "recur_window_days": 14}
END = date(2026, 12, 1)
START = END - timedelta(days=41)
SPLIT = END - timedelta(days=13)


def synthetic(fn, days=42, per_day=1, seed=7):
    rng = random.Random(seed)
    out = []
    for i in range(days):
        d = START + timedelta(days=i)
        for _ in range(per_day):
            out.append((d, fn(rng, i)))
    return out


def target(current=15.0, lower=0.0):
    return Target("ATT-01", "grace_minutes", "employee", "90th percentile", st.p90, "min",
                  lower=lambda a, s: lower, upper=60, observe=lambda a, s, e: {}, current=lambda a, s: current,
                  what="check-ins")


class StatsTest(unittest.TestCase):
    def test_percentile_and_ci(self):
        self.assertEqual(st.percentile([1, 2, 3, 4, 5], 50), 3)
        lo, hi = st.bootstrap_ci(list(range(100)), st.median, rng=random.Random(1))
        self.assertLess(lo, 49.5)
        self.assertGreater(hi, 49.5)

    def test_split_half_detects_mid_window_shift(self):
        stable = st.split_half([20 + (i % 5) for i in range(30)], st.p90, rng=random.Random(2))
        drift = st.split_half([5 + (i % 3) for i in range(15)] + [25 + (i % 3) for i in range(15)], st.p90,
                              rng=random.Random(2))
        self.assertTrue(stable["stable"])
        self.assertFalse(drift["stable"])


class GateTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock = make_runtime()
        self.la = self.rt.router.agents["learning"]

    def learn(self, obs, current=15.0, scope="EMP099", lower=0.0, cfg=None):
        return self.la._learn_one(target(current, lower), {**CFG, **(cfg or {})}, scope, obs, START, SPLIT, END)

    def sugg_for(self, scope):
        return [s for s in self.rt.store.suggestions(limit=500) if s.get("scope_id") == scope]

    def test_clear_stable_shift_creates_suggestion(self):
        obs = synthetic(lambda r, i: r.uniform(18, 26))
        res = self.learn(obs)
        self.assertEqual(res["result"], "suggested")
        s = self.sugg_for("EMP099")[0]
        self.assertEqual(s["status"], "pending")
        self.assertEqual(s["validation_stage"], "structural")  # no outcome rows for this scope
        self.assertGreaterEqual(s["suggested_value"], 23)
        self.assertLessEqual(s["suggested_value"], 26)
        self.assertGreater(s["evidence"]["ci_low"], 15)
        self.assertTrue(s["reason"].startswith("Based on 28 check-ins"))
        self.assertTrue([p for p in self.rt.store.learned_parameters() if p["scope_id"] == "EMP099"])

    def test_too_few_training_samples_writes_nothing(self):
        obs = [(d, v) for d, v in synthetic(lambda r, i: r.uniform(18, 26)) if d >= SPLIT or d.day % 3 == 0]
        self.assertEqual(self.learn(obs)["result"], "insufficient_data")
        self.assertEqual(self.sugg_for("EMP099"), [])
        self.assertFalse([p for p in self.rt.store.learned_parameters() if p["scope_id"] == "EMP099"])

    def test_ci_containing_current_value_blocks(self):
        obs = synthetic(lambda r, i: r.uniform(5, 16.5))
        self.assertEqual(self.learn(obs, current=15.0)["result"], "not_distinguishable")
        self.assertEqual(self.sugg_for("EMP099"), [])

    def test_split_half_instability_blocks(self):
        # shift time changed mid-window: first half ~5 min late, second half ~28 min late
        obs = synthetic(lambda r, i: r.uniform(3, 7) if i < 14 else r.uniform(26, 30))
        self.assertEqual(self.learn(obs, current=60.0)["result"], "failed_validation")
        self.assertEqual(self.sugg_for("EMP099"), [])

    def test_below_min_delta_blocks(self):
        obs = synthetic(lambda r, i: r.uniform(17.5, 18.6), per_day=3)
        self.assertEqual(self.learn(obs, current=15.0)["result"], "below_min_delta")

    def test_never_stricter_than_the_app(self):
        # a punctual person: raw p90 ~6 min, but the app's grace (15) is a floor
        obs = synthetic(lambda r, i: r.uniform(0, 7))
        self.assertEqual(self.learn(obs, current=15.0, lower=15.0)["result"], "below_min_delta")

    def test_stage_b_blocks_a_change_that_would_open_more_cases(self):
        for i in range(10):  # outcome history for this scope -> Stage B applies
            self.rt.store.write_outcome({"workflow_id": f"WF-X-{i}", "scenario_id": "ATT-01", "employee_id": "EMP098",
                                         "business_date": END - timedelta(days=i), "required_manager": i % 2 == 0,
                                         "minutes_to_resolution": 20, "recheck_after": None})
        obs = synthetic(lambda r, i: r.uniform(0, 7), per_day=3)  # tightening from 30 -> ~6 opens more cases
        res = self.la._learn_one(target(current=30.0), CFG, "EMP098", obs, START, SPLIT, END)
        self.assertEqual(res["result"], "failed_validation")
        self.assertEqual(self.sugg_for("EMP098"), [])

    def test_no_duplicate_pending_suggestion(self):
        obs = synthetic(lambda r, i: r.uniform(18, 26))
        self.learn(obs)
        self.assertEqual(self.learn(obs)["result"], "unchanged")
        self.assertEqual(len(self.sugg_for("EMP099")), 1)


class OutcomeTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock = make_runtime()
        self.la = self.rt.router.agents["learning"]
        self.store = self.rt.store

    def wf(self, wf_id, states, outcome, day, emp="EMP050", sid="ATT-01", minutes=30):
        start = datetime.combine(day, datetime.min.time(), IST) + timedelta(hours=10)
        self.store.create_workflow({"workflow_id": wf_id, "scenario_id": sid, "employee_id": emp, "business_date": day,
                                    "state": states[-1], "status": "closed", "outcome": outcome, "context": {},
                                    "idempotency_key": wf_id, "created_at": start, "updated_at": start,
                                    "closed_at": start + timedelta(minutes=minutes)})
        prev = None
        for s in states:
            self.store.add_step(wf_id, "supervisor", prev, s, s)
            prev = s
        return self.store.get_workflow(wf_id)

    def test_clean_resolution(self):
        o = self.la.outcome_for(self.wf("WF-A", ["DETECTED", "REMINDED", "RESOLVED_LATE"], "RESOLVED_LATE", date(2026, 11, 1)))
        self.assertTrue(o["resolved_without_escalation"])
        self.assertFalse(o["required_manager"])
        self.assertFalse(o["required_admin"])
        self.assertEqual(o["minutes_to_resolution"], 30)
        self.assertTrue(o["responded"])

    def test_admin_escalation(self):
        o = self.la.outcome_for(self.wf("WF-B", ["DETECTED", "REMINDED", "ESCALATED_L1", "ESCALATED_ADMIN",
                                                 "CLOSED_AT_SHIFT_END"], "UNRESOLVED_AT_SHIFT_END", date(2026, 11, 1)))
        self.assertTrue(o["required_manager"])
        self.assertTrue(o["required_admin"])
        self.assertFalse(o["resolved_without_escalation"])

    def test_recurrence_inside_and_outside_window(self):
        d0 = date(2026, 10, 1)
        self.wf("WF-R1", ["DETECTED", "RESOLVED"], "RESOLVED", d0, emp="EMP060")
        self.wf("WF-R2", ["DETECTED", "RESOLVED"], "RESOLVED", d0 + timedelta(days=9), emp="EMP060")
        self.wf("WF-N1", ["DETECTED", "RESOLVED"], "RESOLVED", d0, emp="EMP061")
        self.wf("WF-N2", ["DETECTED", "RESOLVED"], "RESOLVED", d0 + timedelta(days=20), emp="EMP061")
        self.la.derive_outcomes()  # clock is 2026-12-02, so the Oct windows are due for recheck
        by = {o["workflow_id"]: o for o in self.store.outcomes()}
        self.assertEqual(by["WF-R1"]["recurred_within_days"], 9)
        self.assertIsNone(by["WF-N1"]["recurred_within_days"])
        self.assertIsNone(by["WF-R1"]["recheck_after"])

    def test_closed_without_outcome_is_returned_once(self):
        self.wf("WF-C", ["DETECTED", "RESOLVED"], "RESOLVED", date(2026, 11, 30))
        self.assertIn("WF-C", [w["workflow_id"] for w in self.store.closed_workflows_without_outcome()])
        self.la.derive_outcomes()
        self.assertNotIn("WF-C", [w["workflow_id"] for w in self.store.closed_workflows_without_outcome()])

    def test_recheck_only_after_window(self):
        now = self.rt.now()
        self.store.write_outcome({"workflow_id": "WF-D", "scenario_id": "ATT-01", "recheck_after": now + timedelta(days=3)})
        self.store.write_outcome({"workflow_id": "WF-E", "scenario_id": "ATT-01", "recheck_after": now - timedelta(days=1)})
        due = [o["workflow_id"] for o in self.store.outcomes_due_for_recheck(now)]
        self.assertEqual(due, ["WF-E"])
        self.store.update_outcome("WF-E", recheck_after=None)
        self.assertEqual(self.store.outcomes_due_for_recheck(now), [])


class EndToEndTest(unittest.TestCase):
    def test_demo_reproduces_the_worked_example(self):
        """Document 2 section 5: EMP010's grace, validated against real outcomes."""
        rt, clock = make_runtime()
        rt.tick_once()
        s = [x for x in rt.store.pending_suggestions() if x.get("scope_id") == "EMP010"][0]
        self.assertEqual((s["scenario_id"], s["param"], s["current_value"]), ("ATT-01", "grace_minutes", 15))
        self.assertEqual(s["validation_stage"], "outcome")
        b = s["validation_result"]["stage_b"]
        self.assertLess(b["cases_candidate"], b["cases_current"])
        self.assertEqual(b["checks"], {"cases": True, "escalations": True}, "neither metric regresses")
        self.assertEqual(rt.scenario_settings("ATT-01").get("learned_overrides"), None, "nothing applied before approval")

    def test_approve_applies_reject_does_not_and_revert_restores(self):
        rt, clock = make_runtime()
        rt.tick_once()
        la = rt.router.agents["learning"]
        pend = {x.get("scope_id"): x for x in rt.store.pending_suggestions()}
        with self.assertRaises(ValueError):
            la.decide(pend["EMP010"]["id"], True, "")  # a named reviewer is mandatory
        before = rt.scenario_settings("ATT-02")["after_shift_end_minutes"]
        self.assertTrue(la.decide(pend[None]["id"], False, "EMP001")["ok"])
        self.assertEqual(rt.scenario_settings("ATT-02")["after_shift_end_minutes"], before)
        self.assertTrue(la.decide(pend["EMP010"]["id"], True, "EMP001")["ok"])
        learned = pend["EMP010"]["suggested_value"]
        self.assertEqual(rt.scenario_settings("ATT-01")["learned_overrides"]["grace_minutes"]["EMP010"], learned)
        self.assertEqual(rt.store.scenarios()["ATT-01"]["updated_by"], "EMP001")
        self.assertFalse(la.decide(pend["EMP010"]["id"], False, "EMP001")["ok"], "decided once only")
        self.assertIn("learning.approve", [a["action"] for a in rt.store.audit_recent()])

        # the detector now waits for the learned grace (never stricter than the app)
        found = la.ask("attendance", "scan_missing_checkins", {
            "day": clock().date(), "now": clock(), "window_minutes": 600,
            "grace_overrides": {"EMP010": learned}})
        self.assertFalse([f for f in found if f["employee_id"] == "EMP010"])  # EMP010 is checked in anyway

        self.assertTrue(la.revert_override("ATT-01", "grace_minutes", "EMP010", "EMP001")["ok"])
        self.assertNotIn("EMP010", rt.scenario_settings("ATT-01")["learned_overrides"]["grace_minutes"])

    def test_learned_grace_delays_the_reminder(self):
        rt, clock = make_runtime()
        cfg = rt.scenario_settings("ATT-01")
        cfg["learned_overrides"] = {"grace_minutes": {"EMP015": 30}}  # as if an L3 approved it
        rt.store.upsert_scenario("ATT-01", "x", True, False, cfg, "EMP001")
        rt.tick_once()  # EMP015's app grace ended 1 min ago; learned grace has 15 more minutes
        self.assertFalse([w for w in rt.store.list_workflows() if w["employee_id"] == "EMP015" and w["scenario_id"] == "ATT-01"])
        clock.advance(16)
        rt.raw_repo.scheduled_checkins.pop("EMP015", None)  # keep them absent for this test
        rt.tick_once()
        self.assertTrue([w for w in rt.store.list_workflows() if w["employee_id"] == "EMP015" and w["scenario_id"] == "ATT-01"])


class ApiAccessTest(unittest.TestCase):
    """Document 1 section 8: L4 never approves anything, checked server-side."""

    def setUp(self):
        import jwt
        from agents.api.app import create_app

        self.rt, self.clock = make_runtime()
        self.rt.settings.jwt_secret = "test-secret-for-agents-api-0123456789"
        self.rt.settings.jwt_algorithm = "HS256"
        self.rt.tick_once()
        self.client = create_app(self.rt).test_client()
        tok = lambda **c: jwt.encode(c, "test-secret-for-agents-api-0123456789", algorithm="HS256")
        self.h = {lvl: {"Authorization": f"Bearer {tok(**claims)}"} for lvl, claims in {
            "L3": {"employee_id": "EMP001", "access_level": "L3"},
            "L4": {"employee_id": "EMP003", "access_level": "L4", "is_admin": True},
            "L2": {"employee_id": "EMP002", "access_level": "L2"},
            "L1": {"employee_id": "EMP010", "access_level": "L1"},
        }.items()}

    def test_only_l3_sees_and_decides(self):
        sid = self.rt.store.pending_suggestions()[0]["id"]
        for lvl in ("L4", "L2", "L1"):
            self.assertEqual(self.client.get("/agents-api/learning/suggestions", headers=self.h[lvl]).status_code, 403, lvl)
            r = self.client.post(f"/agents-api/learning/suggestions/{sid}/decide", json={"approve": True}, headers=self.h[lvl])
            self.assertEqual(r.status_code, 403, lvl)
        self.assertEqual(self.rt.store.get_suggestion(sid)["status"], "pending")
        r = self.client.get("/agents-api/learning/suggestions", headers=self.h["L3"])
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["data"][0]["reason"])
        r = self.client.post(f"/agents-api/learning/suggestions/{sid}/decide", json={"approve": True}, headers=self.h["L3"])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["data"]["decided_by"], "EMP001")

    def test_l4_gets_trends_without_names(self):
        r = self.client.get("/agents-api/ops/trends", headers=self.h["L4"])
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        for name in ("Naveen", "Sneha", "EMP010"):
            self.assertNotIn(name, body)

    def test_excuse_records_an_exception(self):
        wf = [w for w in self.rt.store.list_workflows(status="open") if w["scenario_id"] == "ATT-01"][0]
        r = self.client.post(f"/agents-api/ops/workflows/{wf['workflow_id']}/excuse", json={"reason_code": "client visit"},
                             headers=self.h["L4"])
        self.assertEqual(r.status_code, 403)
        r = self.client.post(f"/agents-api/ops/workflows/{wf['workflow_id']}/excuse", json={"reason_code": "client visit"},
                             headers=self.h["L3"])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.rt.store.get_workflow(wf["workflow_id"])["outcome"], "EXCUSED")
        self.assertEqual(self.rt.store.audit_since("exception.grant", datetime(2000, 1, 1, tzinfo=timezone.utc))[0]["details"]["reason_code"],
                         "client_visit")


if __name__ == "__main__":
    unittest.main()
