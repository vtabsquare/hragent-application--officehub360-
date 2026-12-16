"""The administrators' daily digest (07 report, follow-up): urgent cases at once, the rest in one note a day,
and one summary of what was already open on first start. Same code paths as production, over fixture rows."""
import copy
import os
import tempfile
import unittest
from datetime import timedelta

import jwt

from agents.api.app import create_app
from agents.config import Settings
from agents.core.digest import CRITICAL, DIRECT, HIGH, tier
from agents.db.sqlite_store import SqliteStore
from agents.tests.fixtures_corrections import BASE_TABLES, NOW, make
from agents.tests.test_production import ReadOnlySession

SECRET = "test-secret-for-agents-api-0123456789"
ASHA, MINA = "EMP001", "EMP003"  # fixture people: Asha is L3, Mina is L2


def raise_case(rt, sid, emp, key, day=None):
    return rt.supervisor.start_workflow(sid, day or NOW.date(), emp, key,
                                        {"employee_name": emp, "case_key": key}, NOW)


def tell_admin(rt, wid, to=ASHA, template="x_digest_test", title="A case"):
    p = {"employee_id": to, "name": to, "audience": "admin"}
    return rt.router.call("supervisor", "communication", "notify",
                          {"recipients": [p], "template": template,
                           "context": {"title": title, "body": "b", "facts": []}}, wid, "directive")


def inbox(rt, emp):
    return rt.store.notifications_for(emp, limit=500)


def digest_notes(rt, emp):
    return [n for n in inbox(rt, emp) if "Daily HR Operations Digest" in (n.get("title") or "")]


def live(rt, clock=None):
    """Past the first-start window, as on any ordinary day."""
    rt.digest.ensure_baseline(rt.now())
    rt.digest.close_baseline(rt.now(), 0)
    return rt


def run_digest(rt):
    """Run only the digest scenario (not the whole detection cycle), the way the tick would at its time."""
    sup, now = rt.supervisor, rt.now()
    sc = sup.scenarios["DIG-01"]
    sup.last_runs.pop("DIG-01", None)
    cfg = rt.scenario_settings("DIG-01")
    sc.detect(sup, now, now.date(), cfg)
    for wf in rt.store.due_workflows(now):
        if wf["scenario_id"] == "DIG-01":
            sc.step(sup, wf, now, cfg)


class PriorityTest(unittest.TestCase):
    def test_tiers_follow_the_agreed_categories(self):
        for sid in ("F4", "F5", "Q6"):
            self.assertEqual(tier(sid), "critical", sid)
        for sid in ("R5", "S5", "O4"):
            self.assertEqual(tier(sid), "high", sid)
        for sid in ("R9", "P9", "K11", "R4", "ATT-03", "D4", "C2", "O5", "V13"):
            self.assertEqual(tier(sid), "routine", sid)
        self.assertFalse(set(CRITICAL) & set(HIGH))
        self.assertTrue({"ATT-01", "PRM-01", "LEV-01", "ATT-02", "DIG-01"} <= DIRECT)

    def test_every_listed_id_is_a_real_scenario(self):
        from agents.scenarios.catalog import ALL_SCENARIOS
        from agents.scenarios.extended import all_specs

        known = {s.id for s in ALL_SCENARIOS} | {c["id"] for c in all_specs()}
        for sid in list(CRITICAL) + list(HIGH) + list(DIRECT):
            self.assertIn(sid, known, sid)

    def test_demo_keeps_direct_delivery_and_production_switches_on(self):
        self.assertFalse(Settings().digest_on)  # demo data
        s = Settings()
        s.data_source = "supabase"
        self.assertTrue(s.digest_on)
        s.l3_digest = False
        self.assertFalse(s.digest_on)


class HoldingTest(unittest.TestCase):
    def setUp(self):
        self.rt, _, _, _ = make()
        live(self.rt)

    def test_routine_admin_notice_is_held_and_a_security_emergency_is_sent_at_once(self):
        r9 = raise_case(self.rt, "R9", "EMP002", "k1")
        f4 = raise_case(self.rt, "F4", "EMP002", "k2")
        res_routine, res_crit = tell_admin(self.rt, r9), tell_admin(self.rt, f4)
        self.assertEqual((res_routine["sent"], res_routine.get("held")), (0, 1))
        self.assertEqual(res_crit["sent"], 1)
        titles = [n["workflow_id"] for n in inbox(self.rt, ASHA)]
        self.assertEqual(titles, [f4], "only the emergency reached the inbox")
        self.assertEqual(len(self.rt.store.notifications_with_status("held")), 1)

    def test_direct_scenarios_employees_and_drills_are_never_held(self):
        att = raise_case(self.rt, "ATT-01", "EMP002", "a")
        self.assertEqual(tell_admin(self.rt, att)["sent"], 1)
        r9 = raise_case(self.rt, "R9", "EMP002", "b")
        res = self.rt.router.call("supervisor", "communication", "notify", {
            "recipients": [{"employee_id": "EMP002", "name": "x", "audience": "employee"}], "template": "x_t",
            "context": {"title": "t", "body": "b", "facts": []}}, r9, "directive")
        self.assertEqual(res["sent"], 1, "an employee hears about their own case")
        manager = self.rt.router.call("supervisor", "communication", "notify", {
            "recipients": [{"employee_id": MINA, "name": "x", "audience": "manager"}], "template": "x_t2",
            "context": {"title": "t", "body": "b", "facts": []}}, r9, "directive")
        self.assertEqual(manager["sent"], 1, "managers are not part of the administrators' digest")

    def test_disabled_digest_keeps_the_old_direct_delivery(self):
        rt, _, _, _ = make()
        rt.settings.l3_digest = False
        r9 = raise_case(rt, "R9", "EMP002", "k")
        self.assertEqual(tell_admin(rt, r9)["sent"], 1)


class DigestContentTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock, self.tables, _ = make()
        live(self.rt)
        # 3 routine cases (two for the same person on different days), 1 high, 1 critical
        self.w = {
            "r9a": raise_case(self.rt, "R9", "EMP002", "a"),
            "r9b": raise_case(self.rt, "R9", "EMP004", "b"),
            "r9a2": raise_case(self.rt, "R9", "EMP002", "a2", day=NOW.date() - timedelta(days=1)),
            "p9": raise_case(self.rt, "P9", None, "proj-1"),
            "r5": raise_case(self.rt, "R5", "EMP005", "loop"),
        }
        for wid in self.w.values():
            tell_admin(self.rt, wid)
        self.crit = raise_case(self.rt, "F5", "EMP006", "inactive")
        tell_admin(self.rt, self.crit)  # sent at once

    def digest(self, to=ASHA):
        run_digest(self.rt)
        notes = digest_notes(self.rt, to)
        self.assertEqual(len(notes), 1, "one digest")
        flow = next(w for w in self.rt.store.list_workflows(limit=500) if w["scenario_id"] == "DIG-01")
        return notes[0], flow["context"]["digests"][to]

    def test_one_consolidated_digest_grouped_by_scenario_person_and_severity(self):
        note, d = self.digest()
        self.assertEqual(d["cases"], 4, "R9 for EMP002 raised on two days is one case with two occurrences")
        self.assertEqual(d["notices"], 5)
        self.assertEqual(d["critical"], 0, "the critical case was already sent on its own")
        self.assertEqual([g["tier"] for g in d["groups"]], ["high", "routine", "routine"])
        r9 = next(g for g in d["groups"] if g["scenario_id"] == "R9")
        self.assertEqual(r9["count"], 2)
        emp2 = next(i for i in r9["items"] if i["employee_id"] == "EMP002")
        self.assertEqual(emp2["occurrences"], 2)
        self.assertEqual(len(emp2["workflow_ids"]), 2, "both workflows stay linked")
        self.assertIn("Cases detected", [f["label"] for f in note["facts"]])
        self.assertEqual(note["severity"], "warning")

    def test_digest_notices_are_marked_digested_and_none_are_sent_twice(self):
        self.digest()
        self.assertEqual(self.rt.store.notifications_with_status("held"), [])
        self.assertEqual(len(self.rt.store.notifications_with_status("digested")), 5)
        run_digest(self.rt)
        self.assertEqual(len(digest_notes(self.rt, ASHA)), 1, "a second run the same day adds nothing")

    def test_a_quiet_day_sends_no_digest(self):
        self.digest()
        self.clock.advance(24 * 60)
        run_digest(self.rt)
        self.assertEqual(len(digest_notes(self.rt, ASHA)), 1, "nothing new, nothing sent")

    def test_each_admin_gets_their_own_digest(self):
        p = {"employee_id": MINA, "name": "Mina", "audience": "admin"}
        self.rt.router.call("supervisor", "communication", "notify", {
            "recipients": [p], "template": "x_digest_test",
            "context": {"title": "t", "body": "b", "facts": []}}, self.w["p9"], "directive")
        run_digest(self.rt)
        self.assertEqual(len(digest_notes(self.rt, ASHA)), 1)
        self.assertEqual(len(digest_notes(self.rt, MINA)), 1)

    def test_digest_never_resolves_a_case_or_touches_experience_records(self):
        before = {w["workflow_id"]: (w["state"], w["status"], w.get("outcome"))
                  for w in self.rt.store.list_workflows(limit=500) if w["scenario_id"] != "DIG-01"}
        exp_before = len(self.rt.store.experiences(since=NOW - timedelta(days=400)))
        run_digest(self.rt)
        self.rt.digest.review(list(self.w.values()), ASHA)
        after = {w["workflow_id"]: (w["state"], w["status"], w.get("outcome"))
                 for w in self.rt.store.list_workflows(limit=500) if w["scenario_id"] != "DIG-01"}
        self.assertEqual(before, after, "being digested or reviewed changes no case")
        self.assertEqual(len(self.rt.store.experiences(since=NOW - timedelta(days=400))), exp_before)

    def test_earlier_unreviewed_cases_are_counted_until_reviewed(self):
        self.digest()
        self.clock.advance(24 * 60)
        late = raise_case(self.rt, "R9", "EMP007", "later", day=self.clock().date())
        tell_admin(self.rt, late)
        run_digest(self.rt)
        notes = digest_notes(self.rt, ASHA)
        self.assertEqual(len(notes), 2)
        flow = sorted((w for w in self.rt.store.list_workflows(limit=500) if w["scenario_id"] == "DIG-01"),
                      key=lambda w: w["workflow_id"])[-1]
        self.assertEqual(flow["context"]["digests"][ASHA]["earlier_unreviewed"], 4)
        self.rt.digest.review([w for w in self.w.values()], ASHA)
        left = [w for w, c in self.rt.digest.case_states().items() if not c.get("reviewed_by")]
        self.assertEqual(left, [late], "only the case from the second digest is still unreviewed")


class FirstStartTest(unittest.TestCase):
    def test_existing_cases_are_summarised_once_and_new_ones_follow_normal_rules(self):
        rt, clock, _, _ = make()
        sup = rt.supervisor
        rt.digest.ensure_baseline(rt.now())  # the first tick ever does this before anything else
        self.assertTrue(rt.digest.baseline_open())
        old = [raise_case(rt, sid, "EMP002", f"k{i}") for i, sid in enumerate(["R9", "R9", "P9", "C2", "V13", "F5", "F4"])]
        before_flood = len(inbox(rt, ASHA))
        for wid in old:
            tell_admin(rt, wid)
        self.assertEqual(len(inbox(rt, ASHA)), before_flood, "nothing reaches the inbox during the window, critical included")
        self.assertEqual(len(rt.store.notifications_with_status("held")), 7)
        clock.advance(5)
        run_digest(rt)
        self.assertEqual(digest_notes(rt, ASHA), [], "not before the window is over")
        clock.advance(6)
        run_digest(rt)
        notes = digest_notes(rt, ASHA)
        self.assertEqual(len(notes), 1, "one summary instead of seven messages")
        self.assertEqual(notes[0]["severity"], "critical")
        self.assertIn("one-time summary", notes[0]["body"])
        flow = next(w for w in rt.store.list_workflows(limit=500) if w["scenario_id"] == "DIG-01")
        d = flow["context"]["digests"][ASHA]
        self.assertTrue(d["first_start"])
        self.assertEqual(d["critical"], 2, "existing critical cases are not discarded")
        self.assertEqual([g["tier"] for g in d["groups"]][:2], ["critical", "critical"], "critical listed first")
        self.assertEqual(rt.digest.baseline()["state"], "done")
        # after the window: a new critical case is immediate, a new routine one waits for the next digest
        new_crit, new_routine = raise_case(rt, "F4", "EMP009", "new1"), raise_case(rt, "R9", "EMP009", "new2")
        self.assertEqual(tell_admin(rt, new_crit)["sent"], 1)
        self.assertEqual(tell_admin(rt, new_routine)["sent"], 0)

    def test_window_with_nothing_found_just_closes(self):
        rt, clock, _, _ = make()
        rt.digest.ensure_baseline(rt.now())
        clock.advance(11)
        run_digest(rt)
        self.assertEqual(rt.digest.baseline()["state"], "done")
        self.assertEqual(digest_notes(rt, ASHA), [])

    def test_baseline_never_opens_for_demo_data(self):
        rt, _, _, _ = make()
        rt.settings.l3_digest = False
        rt.supervisor.tick(rt.now())
        self.assertEqual(rt.digest.baseline(), {})

    def test_first_real_cycle_sends_at_most_one_digest_per_admin(self):
        """The real detection code over the fixture data, from a clean start: no flood."""
        rt, clock, _, _ = make()
        rt.supervisor.tick(rt.now())
        clock.advance(11)
        rt.supervisor.tick(rt.now())
        for admin in (ASHA, MINA):
            self.assertLessEqual(len(digest_notes(rt, admin)), 1)
        admin_msgs = [n for n in rt.store.recent_notifications(5000) if n["audience"] == "admin" and n["status"] == "sent"]
        self.assertLessEqual(len(admin_msgs), 2 + len([n for n in admin_msgs if tier(
            (rt.store.get_workflow(n["workflow_id"]) or {}).get("scenario_id", "")) == "critical"
            or (rt.store.get_workflow(n["workflow_id"]) or {}).get("scenario_id") in DIRECT]))


class ReviewApiTest(unittest.TestCase):
    def setUp(self):
        self.rt, self.clock, _, _ = make()
        self.rt.settings.jwt_secret, self.rt.settings.jwt_algorithm = SECRET, "HS256"
        live(self.rt)
        self.w = [raise_case(self.rt, "R9", "EMP002", "a"), raise_case(self.rt, "P9", None, "b")]
        for wid in self.w:
            tell_admin(self.rt, wid)
        run_digest(self.rt)
        self.c = create_app(self.rt).test_client()

    def hdr(self, emp, level, admin=False):
        tok = jwt.encode({"employee_id": emp, "access_level": level, "is_admin": admin}, SECRET, algorithm="HS256")
        return {"Authorization": "Bearer " + tok}

    def test_l3_sees_the_digest_with_live_case_state_and_review_marks(self):
        r = self.c.get("/agents-api/digest", headers=self.hdr(ASHA, "L3", True)).get_json()["data"]
        self.assertEqual(r["digest"]["cases"], 2)
        self.assertEqual(r["unreviewed"], 2)
        wid = r["digest"]["groups"][0]["workflow_ids"][0]
        self.assertIn(r["cases"][wid]["status"], ("open", "closed"))
        self.assertIsNone(r["cases"][wid]["reviewed_by"])
        self.assertIn(MINA, [a["employee_id"] for a in r["assignees"]])

    def test_review_marks_the_case_and_leaves_it_open(self):
        h = self.hdr(ASHA, "L3", True)
        wid = self.w[0]
        state = self.rt.store.get_workflow(wid)["state"]
        res = self.c.post("/agents-api/digest/review", json={"workflow_ids": [wid, "WF-NOPE"]}, headers=h)
        self.assertEqual(res.status_code, 200)
        data = res.get_json()["data"]
        self.assertEqual(data["updated"], [wid])
        self.assertEqual(data["unknown"], ["WF-NOPE"])
        r = self.c.get("/agents-api/digest", headers=h).get_json()["data"]
        self.assertEqual(r["cases"][wid]["reviewed_by"], ASHA)
        self.assertEqual(r["unreviewed"], 1)
        self.assertEqual(self.rt.store.get_workflow(wid)["state"], state, "reviewing is not resolving")
        self.c.post("/agents-api/digest/review", json={"workflow_ids": [wid], "reviewed": False}, headers=h)
        self.assertEqual(self.c.get("/agents-api/digest", headers=h).get_json()["data"]["unreviewed"], 2)

    def test_assign_only_to_an_administrator(self):
        h = self.hdr(ASHA, "L3", True)
        ok = self.c.post("/agents-api/digest/assign", json={"workflow_ids": self.w, "assignee_id": MINA}, headers=h)
        self.assertEqual(ok.status_code, 200)
        r = self.c.get("/agents-api/digest", headers=h).get_json()["data"]
        self.assertEqual({c["assigned_to"] for c in r["cases"].values()}, {MINA})
        bad = self.c.post("/agents-api/digest/assign", json={"workflow_ids": self.w, "assignee_id": "EMP002"}, headers=h)
        self.assertEqual(bad.status_code, 400)

    def test_everyone_else_is_refused(self):
        for emp, level, admin in (("EMP002", "L1", False), (MINA, "L2", False), ("EMP010", "L4", False)):
            h = self.hdr(emp, level, admin)
            self.assertEqual(self.c.get("/agents-api/digest", headers=h).status_code, 403, level)
            self.assertEqual(self.c.post("/agents-api/digest/review", json={"workflow_ids": self.w}, headers=h).status_code, 403)
        self.assertEqual(self.c.get("/agents-api/digest").status_code, 401)


class NoWritesTest(unittest.TestCase):
    def test_digest_run_reads_only_and_changes_no_app_table(self):
        tables = copy.deepcopy(BASE_TABLES)
        from agents.tests.fixtures_corrections import Session

        session = ReadOnlySession(tables)
        rt, _, _, _ = make(session=session)
        live(rt)
        for i, sid in enumerate(("R9", "P9", "C2")):
            tell_admin(rt, raise_case(rt, sid, "EMP002", f"k{i}"))
        snapshot = copy.deepcopy(tables)
        run_digest(rt)
        self.assertEqual(digest_notes(rt, ASHA)[0]["status"], "sent")
        self.assertTrue(all(m == "GET" for m, _ in session.calls))
        self.assertEqual(tables, snapshot, "no app table changed")


class RestartTest(unittest.TestCase):
    def test_held_notices_and_the_window_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "mem.sqlite3")
            rt, clock, _, _ = make(store=SqliteStore(path))
            rt.digest.ensure_baseline(rt.now())
            tell_admin(rt, raise_case(rt, "R9", "EMP002", "k"))
            rt.store.close()
            rt2, clock2, _, _ = make(store=SqliteStore(path))
            self.assertTrue(rt2.digest.baseline_open(), "the window is remembered, not restarted")
            self.assertEqual(len(rt2.store.notifications_with_status("held")), 1)
            clock2.advance(11)
            run_digest(rt2)
            self.assertEqual(len(digest_notes(rt2, ASHA)), 1)
            rt2.store.close()


if __name__ == "__main__":
    unittest.main()
