"""End-to-end scenario tests on the demo org with a simulated clock."""
import os
import re
import unittest
from datetime import datetime, timedelta, timezone

from agents.config import Settings
from agents.core.runtime import Runtime

IST = timezone(timedelta(hours=5, minutes=30))


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t

    def advance(self, minutes):
        self.t += timedelta(minutes=minutes)


def make_runtime(shadow=False):
    s = Settings()
    s.data_source = "demo"
    s.global_shadow = shadow
    s.email_enabled = False
    s.llm_enabled = False
    s.socket_server_url = ""  # no real-time push in tests
    clock = Clock(datetime(2026, 12, 2, 11, 0, tzinfo=IST))
    rt = Runtime(settings=s, clock=clock)
    return rt, clock


def wf(rt, emp, sid="ATT-01"):
    rows = [w for w in rt.store.list_workflows() if w.get("employee_id") == emp and w["scenario_id"] == sid]
    return rows[0] if rows else None


def notes(rt, recipient):
    return [n for n in rt.store.recent_notifications(500) if n["recipient_id"] == recipient]


class MissingCheckInTest(unittest.TestCase):
    def test_full_ladder_then_resolution(self):
        rt, clock = make_runtime()
        rt.tick_once()
        w = wf(rt, "EMP015")
        self.assertEqual(w["state"], "REMINDED")
        self.assertEqual(notes(rt, "EMP015")[0]["title"], "You haven't checked in yet")

        clock.advance(2); rt.tick_once()
        self.assertEqual(wf(rt, "EMP015")["state"], "ESCALATED_L1")
        self.assertTrue(any("Arjun" in n["title"] for n in notes(rt, "EMP003")), "team lead should be alerted")

        clock.advance(2); rt.tick_once()
        self.assertEqual(wf(rt, "EMP015")["state"], "ESCALATED_ADMIN")

        clock.advance(3); rt.tick_once()  # demo: EMP015 checks in at t0+7
        w = wf(rt, "EMP015")
        self.assertEqual(w["status"], "closed")
        self.assertEqual(w["outcome"], "RESOLVED_LATE")
        self.assertTrue(any(n["title"] == "Arjun D has checked in" for n in notes(rt, "EMP003")))

    def test_explanations(self):
        rt, clock = make_runtime()
        rt.tick_once()
        self.assertEqual(wf(rt, "EMP016")["outcome"], "EXPLAINED")             # approved leave
        self.assertEqual(wf(rt, "EMP019")["outcome"], "PENDING_LEAVE_NUDGED")  # pending leave -> approver
        self.assertEqual(notes(rt, "EMP019"), [], "employee with pending leave must not be chased")
        self.assertEqual(wf(rt, "EMP014")["state"], "DEFERRED")                # permission covers start
        self.assertEqual(wf(rt, "EMP020")["state"], "DEFERRED")                # half-day leave

    def test_deferred_permission_then_reminder(self):
        rt, clock = make_runtime()
        rt.tick_once()
        clock.advance(20); rt.tick_once()  # permission ended at t0+4, +15 grace
        self.assertEqual(wf(rt, "EMP014")["state"], "REMINDED")

    def test_late_checkin_closes_without_escalation(self):
        rt, clock = make_runtime()
        clock.advance(1); rt.tick_once()   # EMP013 grace ends at t0+1
        self.assertEqual(wf(rt, "EMP013")["state"], "REMINDED")
        clock.advance(2); rt.tick_once()   # checks in at t0+3 -> sweep resolves
        self.assertEqual(wf(rt, "EMP013")["outcome"], "RESOLVED_LATE")

    def test_idempotent_ticks(self):
        rt, clock = make_runtime()
        rt.tick_once(); rt.tick_once(); rt.tick_once()
        self.assertEqual(len(notes(rt, "EMP015")), 1)
        self.assertEqual(len([w for w in rt.store.list_workflows() if w["employee_id"] == "EMP015"]), 1)

    def test_shadow_mode_delivers_nothing(self):
        rt, clock = make_runtime(shadow=True)
        rt.tick_once()
        sent = [n for n in rt.store.recent_notifications(500) if n["status"] == "sent"]
        self.assertEqual(sent, [])
        self.assertTrue(rt.store.recent_notifications(500), "decisions are still recorded")


class OtherScenariosTest(unittest.TestCase):
    def test_checkout_permission_leave_digest(self):
        rt, clock = make_runtime()
        rt.tick_once()
        self.assertEqual(wf(rt, "EMP017", "ATT-02")["state"], "REMINDED")
        self.assertEqual(wf(rt, "EMP012", "PRM-01")["state"], "REMINDED")
        lev = wf(rt, "EMP011", "LEV-01")
        self.assertEqual(lev["state"], "APPROVER_NUDGED")
        self.assertEqual(len(lev["context"]["tasks"]), 2, "project agent should attach tasks due during leave")
        for _ in range(12):
            clock.advance(1); rt.tick_once()
        self.assertEqual(wf(rt, "EMP017", "ATT-02")["outcome"], "MANAGER_INFORMED")
        self.assertEqual(wf(rt, "EMP012", "PRM-01")["outcome"], "MANAGER_INFORMED")
        self.assertEqual(wf(rt, "EMP011", "LEV-01")["outcome"], "ESCALATED")
        digest = [w for w in rt.store.list_workflows() if w["scenario_id"] == "EOD-01"]
        self.assertEqual(digest[0]["outcome"], "DIGEST_SENT")

    def test_every_decision_is_traceable(self):
        rt, clock = make_runtime()
        rt.tick_once()
        msgs = rt.store.messages_for(wf(rt, "EMP015")["workflow_id"])
        pairs = {(m["from_agent"], m["to_agent"], m["capability"]) for m in msgs}
        for expected in [("supervisor", "leave", "get_leave_on"), ("supervisor", "permission", "get_permission_window"),
                         ("supervisor", "policy", "evaluate"), ("supervisor", "communication", "notify"),
                         ("employee", "leave", "get_leave_on")]:
            self.assertIn(expected, pairs)


class DrillTest(unittest.TestCase):
    def test_drill_only_reaches_requester(self):
        rt, clock = make_runtime()
        sc = rt.supervisor.scenarios["ATT-01"]
        me = {"employee_id": "EMP001", "name": "Bala T", "email": "x@example.com"}
        sc.start_drill(rt.supervisor, clock().date(), clock(), {"employee_id": "EMP010", "name": "Naveen K"}, me)
        for _ in range(5):
            rt.tick_once(); clock.advance(1)
        drill = [w for w in rt.store.list_workflows() if w.get("drill")][0]
        self.assertIn(drill["state"], ("ESCALATED_ADMIN", "CLOSED_AT_SHIFT_END"))
        recips = {n["recipient_id"] for n in rt.store.recent_notifications(500) if n["workflow_id"] == drill["workflow_id"]}
        self.assertEqual(recips, {"EMP001"})


class ReadOnlyGuardTest(unittest.TestCase):
    def test_repo_sql_is_select_only(self):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "db", "readonly_repo.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        src = src.split("def assert_read_only")[0]  # the deliberate failing probe lives below
        self.assertIsNone(re.search(r"\b(INSERT|UPDATE|DELETE|TRUNCATE|ALTER|DROP|CREATE)\b", src))

    def test_store_writes_only_agents_schema(self):
        path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "db", "store.py")
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        for m in re.finditer(r"(INSERT INTO|UPDATE|DELETE FROM)\s+([a-z_\.]+)", src):
            self.assertTrue(m.group(2).startswith("agents."), f"write outside schema agents: {m.group(0)}")


if __name__ == "__main__":
    unittest.main()
