"""Critical alert batching on top of the DIG-01 digest: a short window groups related critical alerts for an
administrator, security emergencies and urgent escalations are never delayed, and the pending batches survive
restarts and cannot be delivered twice."""
import copy
import os
import tempfile
import threading
import unittest
from datetime import timedelta

import jwt

from agents.api.app import create_app
from agents.core.digest import DIRECT, category, is_escalation
from agents.db.sqlite_store import SqliteStore
from agents.db.store import MemoryStore
from agents.tests.fixtures_corrections import BASE_TABLES, NOW, Session, make, notes_for
from agents.tests.test_digest import ASHA, MINA, digest_notes, inbox, live, raise_case, run_digest, tell_admin
from agents.tests.test_experience import h13
from agents.tests.test_production import SECRET, ReadOnlySession


def flush(rt):
    return rt.digest.flush_critical(rt.supervisor, rt.now())


def batch_notes(rt, emp):
    return [n for n in inbox(rt, emp) if n["workflow_id"] and "DIG01" in n["workflow_id"]]


def with_live(**kw):
    rt, clock, tables, _ = make(**kw)
    live(rt)
    return rt, clock, tables


def batch_flows(rt):
    return [w for w in rt.store.list_workflows(limit=500)
            if w["scenario_id"] == "DIG-01" and (w["context"] or {}).get("batches")]


class WindowTest(unittest.TestCase):
    def test_an_isolated_critical_alert_waits_the_window_then_arrives_as_itself(self):
        rt, clock, _ = with_live()
        wid = raise_case(rt, "F5", "EMP002", "a")
        res = tell_admin(rt, wid, title="Inactive employee can still sign in")
        self.assertEqual((res["sent"], res.get("batching")), (0, 1))
        self.assertEqual(inbox(rt, ASHA), [])
        clock.advance(0.5)
        flush(rt)
        self.assertEqual(inbox(rt, ASHA), [], "still inside the 60 second window")
        clock.advance(0.6)
        self.assertEqual(flush(rt), {"batches": 1, "cases": 1})
        [n] = inbox(rt, ASHA)
        self.assertEqual(n["title"], "Inactive employee can still sign in", "a single alert is sent as itself")
        self.assertEqual(n["email_status"], "disabled")
        self.assertEqual(rt.store.notifications_with_status("batching"), [])
        self.assertEqual(len(rt.store.notifications_with_status("batched")), 1)

    def test_simultaneous_critical_alerts_leave_as_one_message_per_administrator_and_category(self):
        rt, clock, _ = with_live()
        security = [raise_case(rt, "F5", f"EMP00{i}", f"s{i}") for i in (2, 4, 5)]
        approval = raise_case(rt, "Q6", "EMP006", "q")
        for wid in security + [approval]:
            tell_admin(rt, wid, title=f"Alert {wid[-2:]}")
        tell_admin(rt, security[0], to=MINA, title="Alert for Mina")
        clock.advance(1.1)
        self.assertEqual(flush(rt)["batches"], 3)
        mine = batch_notes(rt, ASHA)
        self.assertEqual(len(mine), 2, "security and approvals are unrelated categories")
        security_msg = next(n for n in mine if "Security and access" in n["title"])
        self.assertIn("3 critical alerts", security_msg["title"])
        self.assertEqual(len(security_msg["facts"]), 3)
        self.assertEqual(len(batch_notes(rt, MINA)), 1, "each administrator is grouped on their own")
        flows = {w["context"]["batches"][ASHA]["category"]: w["context"]["batches"][ASHA]
                 for w in batch_flows(rt) if ASHA in w["context"]["batches"]}
        b = flows["Security and access"]
        self.assertEqual(sorted(i["workflow_id"] for i in b["items"]), sorted(security), "every case id is kept")
        for i in b["items"]:
            self.assertEqual(i["scenario_id"], "F5")
            self.assertTrue(i["employee_id"] and i["severity"] and i["title"])
            self.assertEqual(i["link"], f"#/agent-ops?case={i['workflow_id']}")
        self.assertEqual(flows["Approvals and policy"]["cases"], 1)

    def test_the_wait_is_configurable_and_zero_means_no_wait(self):
        rt, clock, _ = with_live()
        rt.settings.critical_batch_seconds = 0
        self.assertEqual(tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))["sent"], 1)

    def test_a_security_emergency_is_never_delayed_and_the_list_is_configurable(self):
        rt, clock, _ = with_live()
        self.assertEqual(tell_admin(rt, raise_case(rt, "F4", "EMP002", "a"))["sent"], 1)
        self.assertEqual(tell_admin(rt, raise_case(rt, "F5", "EMP002", "b"))["sent"], 0)
        rt.settings.emergency_scenarios = "F4, F5"
        self.assertEqual(tell_admin(rt, raise_case(rt, "F5", "EMP004", "c"))["sent"], 1)

    def test_urgent_attendance_leave_and_permission_escalations_are_never_delayed(self):
        rt, clock, _ = with_live()
        for i, sid in enumerate(("ATT-01", "ATT-02", "PRM-01", "LEV-01")):
            self.assertIn(sid, DIRECT)
            self.assertEqual(tell_admin(rt, raise_case(rt, sid, "EMP002", f"k{i}"))["sent"], 1, sid)
        self.assertEqual(rt.store.notifications_with_status("batching"), [])

    def test_the_daily_digest_still_carries_everything_that_is_not_critical(self):
        rt, clock, _ = with_live()
        tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))
        tell_admin(rt, raise_case(rt, "R9", "EMP002", "b"))
        run_digest(rt)
        [d] = digest_notes(rt, ASHA)
        flow = next(w for w in rt.store.list_workflows(limit=500) if (w["context"] or {}).get("digests"))
        groups = [g["scenario_id"] for g in flow["context"]["digests"][ASHA]["groups"]]
        self.assertEqual(groups, ["R9"], "the critical alert is not in the digest as well")
        self.assertEqual(len(rt.store.notifications_with_status("batching")), 1)

    def test_first_start_window_still_holds_critical_alerts_for_the_summary(self):
        rt, clock, _, _ = make()
        rt.digest.ensure_baseline(rt.now())
        self.assertEqual(tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))["sent"], 0)
        self.assertEqual(len(rt.store.notifications_with_status("held")), 1)
        self.assertEqual(rt.store.notifications_with_status("batching"), [])


class DeduplicationTest(unittest.TestCase):
    def test_the_same_case_is_not_sent_again_on_later_ticks(self):
        rt, clock, _ = with_live()
        wid = raise_case(rt, "F5", "EMP002", "a")
        tell_admin(rt, wid)
        for _ in range(3):  # the same unresolved case seen on every tick
            tell_admin(rt, wid)
        clock.advance(1.1)
        flush(rt)
        for _ in range(3):
            clock.advance(1)
            tell_admin(rt, wid)
            flush(rt)
        self.assertEqual(len(inbox(rt, ASHA)), 1)
        self.assertEqual([n for n in rt.store.recent_notifications(500) if n["status"] == "sent"], inbox(rt, ASHA))

    def test_one_entry_per_workflow_even_if_two_messages_name_it(self):
        rt, clock, _ = with_live()
        wid = raise_case(rt, "F5", "EMP002", "a")
        tell_admin(rt, wid, template="x_f5")
        tell_admin(rt, wid, template="x_f5_second_view", title="Another wording")
        clock.advance(1.1)
        flush(rt)
        [flow] = batch_flows(rt)
        self.assertEqual([i["workflow_id"] for i in flow["context"]["batches"][ASHA]["items"]], [wid])

    def test_a_materially_changed_case_is_sent_again_once(self):
        rt, clock, _ = with_live()
        wid = raise_case(rt, "F5", "EMP002", "a")
        tell_admin(rt, wid, title="2 inactive sign-ins")
        clock.advance(1.1)
        flush(rt)
        tell_admin(rt, wid, title="2 inactive sign-ins")  # nothing changed
        tell_admin(rt, wid, title="5 inactive sign-ins")  # it got worse
        tell_admin(rt, wid, title="5 inactive sign-ins")  # and then stayed the same
        clock.advance(1.1)
        flush(rt)
        self.assertEqual([n["title"] for n in inbox(rt, ASHA)][::-1], ["2 inactive sign-ins", "5 inactive sign-ins"])

    def test_a_genuine_escalation_is_sent_as_its_own_notice_and_flagged(self):
        rt, clock, _ = with_live()
        wid = raise_case(rt, "F5", "EMP002", "a")
        tell_admin(rt, wid, template="x_f5")
        clock.advance(1.1)
        flush(rt)
        self.assertTrue(is_escalation("x_f5_unfixed"))
        tell_admin(rt, wid, template="x_f5_unfixed", title="Still not fixed: inactive sign-in")
        clock.advance(1.1)
        flush(rt)
        self.assertEqual(len(inbox(rt, ASHA)), 2)
        [esc] = [w for w in batch_flows(rt) if w["context"]["batches"][ASHA]["escalations"] == 1]
        self.assertTrue(esc["context"]["batches"][ASHA]["items"][0]["escalation"])

    def test_an_escalation_from_any_scenario_is_not_left_for_the_daily_digest(self):
        rt, clock, _ = with_live()
        wid = raise_case(rt, "R9", "EMP002", "a")
        self.assertEqual(tell_admin(rt, wid, template="x_r9")["held"], 1, "the first notice is routine")
        res = tell_admin(rt, wid, template="x_r9_unfixed", title="Still not fixed")
        self.assertEqual(res.get("batching"), 1, "the escalation waits only the short window")
        self.assertEqual(category("R9"), "Escalations")


class PersistenceTest(unittest.TestCase):
    def test_pending_batches_are_recovered_after_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "mem.sqlite3")
            rt, clock, _ = with_live(store=SqliteStore(path))
            wid = raise_case(rt, "F5", "EMP002", "a")
            tell_admin(rt, wid)
            tell_admin(rt, raise_case(rt, "F5", "EMP004", "b"))
            rt.store.close()
            rt2, clock2, _, _ = make(store=SqliteStore(path))
            self.assertEqual(len(rt2.store.notifications_with_status("batching")), 2, "pending batch is still there")
            clock2.advance(0.5)
            self.assertEqual(flush(rt2)["batches"], 0, "the window started before the restart still counts")
            clock2.advance(0.6)
            self.assertEqual(flush(rt2), {"batches": 1, "cases": 2})
            self.assertEqual(len(batch_notes(rt2, ASHA)), 1)
            rt2.store.close()
            rt3, _, _, _ = make(store=SqliteStore(path))
            self.assertEqual(rt3.store.notifications_with_status("batching"), [])
            self.assertEqual(len(rt3.store.notifications_with_status("batched")), 2)
            rt3.store.close()

    def test_a_batch_sent_just_before_a_crash_is_not_sent_again(self):
        rt, clock, _ = with_live()
        tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))
        tell_admin(rt, raise_case(rt, "F5", "EMP004", "b"))
        clock.advance(1.1)
        flush(rt)
        sent = len(rt.store.recent_notifications(500))
        # the crash: the message left, but the notices were never marked
        ids = [n["id"] for n in rt.store.notifications_with_status("batched")]
        rt.store.claim_notifications(ids, "batched", "batching")
        for i in ids:
            rt.digest.mark_pending(i, rt.now() - timedelta(minutes=5))
        flush(rt)
        self.assertEqual(len(rt.store.recent_notifications(500)), sent, "same idempotency key: nothing new is sent")
        self.assertEqual(rt.store.notifications_with_status("batching"), [])
        self.assertEqual(len(rt.store.notifications_with_status("batched")), 2)

    def test_a_batch_taken_by_a_worker_that_died_is_given_back_and_sent(self):
        rt, clock, _ = with_live()
        tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))
        clock.advance(1.1)
        ids = [n["id"] for n in rt.store.notifications_with_status("batching")]
        rt.store.claim_notifications(ids, "batching", "sending")  # taken, then the worker died
        state = rt.digest._crit()
        state["claims"].update({str(i): rt.now().isoformat() for i in ids})
        rt.store.set_policy("digest.critical", state, "system")
        flush(rt)
        self.assertEqual(inbox(rt, ASHA), [], "not given back until the claim has timed out")
        clock.advance(6)
        flush(rt)
        self.assertEqual(len(inbox(rt, ASHA)), 1)


class WorkersTest(unittest.TestCase):
    def test_two_workers_sharing_one_store_send_each_batch_once(self):
        store = MemoryStore()
        rt1, c1, _ = with_live(store=store)
        rt2, c2, _, _ = make(store=store)
        for i, emp in enumerate(("EMP002", "EMP004", "EMP005")):
            tell_admin(rt1, raise_case(rt1, "F5", emp, f"k{i}"))
        tell_admin(rt1, raise_case(rt1, "Q6", "EMP006", "q"))
        c1.advance(1.2)
        c2.advance(1.2)
        start, results = threading.Barrier(2), []

        def work(rt):
            start.wait()
            results.append(flush(rt))

        threads = [threading.Thread(target=work, args=(rt,)) for rt in (rt1, rt2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sum(r["batches"] for r in results), 2, "one batch per category, sent by exactly one worker")
        self.assertEqual(len(batch_notes(rt1, ASHA)), 2)
        self.assertEqual(len([n for n in store.recent_notifications(500) if n["status"] == "sent"]), 2)

    def test_the_claim_is_all_or_nothing(self):
        store = MemoryStore()
        rt, clock, _ = with_live(store=store)
        tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))
        ids = [n["id"] for n in store.notifications_with_status("batching")]
        self.assertEqual(store.claim_notifications(ids, "batching", "sending"), ids)
        self.assertEqual(store.claim_notifications(ids, "batching", "sending"), [], "a second worker gets nothing")


class CaseStateTest(unittest.TestCase):
    def test_delivery_and_review_never_resolve_a_case_or_touch_experience(self):
        rt, clock, _ = with_live()
        wids = [raise_case(rt, "F5", e, f"k{e}") for e in ("EMP002", "EMP004")]
        for w in wids:
            tell_admin(rt, w)
        before = {w["workflow_id"]: (w["state"], w["status"], w.get("outcome")) for w in rt.store.list_workflows(limit=500)}
        exp = len(rt.store.experiences(since=NOW - timedelta(days=400)))
        clock.advance(1.1)
        flush(rt)
        rt.digest.review(wids, ASHA)
        after = {w["workflow_id"]: (w["state"], w["status"], w.get("outcome")) for w in rt.store.list_workflows(limit=500)
                 if w["workflow_id"] in before}
        self.assertEqual({k: v for k, v in before.items() if k in wids}, {k: v for k, v in after.items() if k in wids})
        self.assertEqual(len(rt.store.experiences(since=NOW - timedelta(days=400))), exp)
        self.assertEqual({rt.store.get_workflow(w)["status"] for w in wids}, {"open"})

    def test_an_unresolved_case_still_escalates_by_its_own_rules_after_being_batched_and_reviewed(self):
        rt, clock, tables, _ = make()
        live(rt)
        rt.tick_once()
        wf = h13(rt)[0]
        wid = wf["workflow_id"]
        tell_admin(rt, wid)  # a critical-looking notice about this case is in a batch, and an L3 reviews it
        clock.advance(1.1)
        flush(rt)
        rt.digest.review([wid], ASHA)
        for _ in range(4 * 24):
            clock.advance(60)
            rt.tick_once()
            if rt.store.get_workflow(wid)["status"] == "closed":
                break
        done = rt.store.get_workflow(wid)
        self.assertEqual(done["outcome"], "ESCALATED_UNFIXED", "neither delivery nor review closed it early")
        self.assertTrue(any("Still not fixed" in n["title"] for n in notes_for(rt, MINA, wid)),
                        "the manager's escalation is its own, immediate message")


class SafetyTest(unittest.TestCase):
    def test_flushing_reads_only_and_changes_no_app_table(self):
        tables = copy.deepcopy(BASE_TABLES)
        session = ReadOnlySession(tables)
        rt, clock, _, _ = make(session=session)
        live(rt)
        tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))
        tell_admin(rt, raise_case(rt, "F5", "EMP004", "b"))
        snapshot = copy.deepcopy(tables)
        clock.advance(1.1)
        flush(rt)
        self.assertEqual(len(batch_notes(rt, ASHA)), 1)
        self.assertTrue(all(m == "GET" for m, _ in session.calls))
        self.assertEqual(tables, snapshot)

    def test_a_whole_tick_sends_a_batch_after_its_window(self):
        rt, clock, _ = with_live()
        tell_admin(rt, raise_case(rt, "F5", "EMP002", "a"))
        rt.tick_once()
        self.assertEqual(batch_notes(rt, ASHA), [])
        clock.advance(1.1)
        rt.tick_once()
        self.assertEqual(len(batch_notes(rt, ASHA)), 1)


class ApiTest(unittest.TestCase):
    def test_the_digest_tab_lists_critical_batches_with_live_state_and_review(self):
        rt, clock, _ = with_live()
        rt.settings.jwt_secret, rt.settings.jwt_algorithm = SECRET, "HS256"
        wids = [raise_case(rt, "F5", e, f"k{e}") for e in ("EMP002", "EMP004")]
        for w in wids:
            tell_admin(rt, w)
        clock.advance(1.1)
        flush(rt)
        c = create_app(rt).test_client()
        h = {"Authorization": "Bearer " + jwt.encode({"employee_id": ASHA, "access_level": "L3", "is_admin": True},
                                                      SECRET, algorithm="HS256")}
        r = c.get("/agents-api/digest", headers=h).get_json()["data"]
        [b] = r["critical_batches"]
        self.assertEqual(b["cases"], 2)
        self.assertEqual({i["workflow_id"] for i in b["items"]}, set(wids))
        self.assertTrue(all(r["cases"][w]["status"] == "open" for w in wids))
        self.assertEqual(r["unreviewed"], 2)
        c.post("/agents-api/digest/review", json={"workflow_ids": wids[:1]}, headers=h)
        r = c.get("/agents-api/digest", headers=h).get_json()["data"]
        self.assertEqual(r["unreviewed"], 1)
        self.assertEqual(r["cases"][wids[0]]["status"], "open")
        health = c.get("/agents-api/health").get_json()["data"]["digest"] if "data" in c.get("/agents-api/health").get_json() \
            else c.get("/agents-api/health").get_json()["digest"]
        self.assertEqual(health["critical_batch_seconds"], 60)
        self.assertEqual(health["emergency"], ["F4", "SEC-01"])


if __name__ == "__main__":
    unittest.main()
