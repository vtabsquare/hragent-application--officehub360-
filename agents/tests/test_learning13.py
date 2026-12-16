"""13 plan: stores, source separation, freeze, run log, exposure, retention, erasure, copy tool, settings.

Store parity runs on MemoryStore and SqliteStore always, and on Postgres only when AGENTS_TEST_PG_URL points
at a scratch database that has had migrations 001-007 (otherwise those tests are skipped, not faked).
"""
import os
import random
import sqlite3
import tempfile
import unittest
from datetime import timedelta

from agents.config import Settings
from agents.db.store import MemoryStore
from agents.db.sqlite_store import SqliteStore
from agents.learning import upkeep
from agents.learning.adapters import adapter_for
from agents.learning.learners import LIVE, LIVE_AND_BACKFILL, Learners, by_source
from agents.tests.fixtures_corrections import NOW, make
from agents.tests.test_learning_sim import seed

PG_URL = os.getenv("AGENTS_TEST_PG_URL", "")


def _exp(i, **kw):
    row = {"workflow_id": f"WF-T-{i}", "scenario_id": "H13", "module": "time_tracker", "issue_type": "logged_over_shift",
           "employee_id": f"EMP{100 + i % 6:03d}", "team_id": "team:EMP003", "level": "L1", "features": {"x": 1},
           "raised_at": NOW - timedelta(days=i), "delivered_at": NOW - timedelta(days=i), "resolution": "fixed_by_user",
           "fix_type": "timer_trimmed", "minutes_to_fix": 30, "recheck_after": None, "recurred_within_days": None}
    row.update(kw)
    return row


class StoreParity:
    """Mixed into one TestCase per store kind."""

    def store(self):
        raise NotImplementedError

    def test_learning_runs_are_logged_newest_first(self):
        s = self.store()
        s.log_learning_run({"at": NOW - timedelta(days=1), "experiences": 3, "issue_types": 1, "considered": 0,
                            "proposed": 0, "frozen": False, "blocked": [{"issue_type": "x", "gate": "min_people",
                                                                         "have": 2, "need": 5}]})
        s.log_learning_run({"at": NOW, "experiences": 9, "issue_types": 2, "considered": 1, "proposed": 1,
                            "frozen": True, "blocked": []})
        runs = s.learning_runs(10)
        self.assertEqual([r["experiences"] for r in runs[:2]], [9, 3])
        self.assertTrue(runs[0]["frozen"])
        self.assertEqual(runs[1]["blocked"][0]["gate"], "min_people")

    def test_exposure_upsert_merges_one_row_per_notice(self):
        s = self.store()
        s.upsert_exposure({"notification_id": 7, "workflow_id": "WF-1", "scenario_id": "C7", "audience": "admin",
                           "delivered_at": NOW, "updated_at": NOW, "no_reaction_days": 2})
        s.upsert_exposure({"notification_id": 7, "opened_at": NOW, "button": "later", "no_reaction_days": None,
                           "updated_at": NOW})
        rows = [e for e in s.exposures() if e["notification_id"] == 7]
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["scenario_id"], rows[0]["button"]), ("C7", "later"))
        self.assertIsNone(rows[0]["no_reaction_days"])

    def test_source_and_adapter_version_are_stored(self):
        s = self.store()
        s.write_experience(_exp(1, experience_source="backfill", adapter_version="H13@v1"))
        e = s.get_experience("WF-T-1")
        self.assertEqual((e["experience_source"], e["adapter_version"]), ("backfill", "H13@v1"))

    def test_purge_before_removes_only_older_rows(self):
        s = self.store()
        for i in (1, 400, 800):
            s.write_experience(_exp(i))
        self.assertEqual(s.purge_before("experiences", NOW - timedelta(days=730)), 1)
        self.assertEqual(sorted(e["workflow_id"] for e in s.experiences(limit=100)), ["WF-T-1", "WF-T-400"])
        with self.assertRaises(ValueError):
            s.purge_before("workflows", NOW)

    def test_erase_keeps_numbers_drops_the_person(self):
        s = self.store()
        s.write_experience(_exp(1, employee_id="EMP777"))
        s.add_feedback({"notification_id": 1, "workflow_id": "WF-T-1", "employee_id": "EMP777", "action": "fixed_it",
                        "at": NOW})
        pid = s.create_playbook_entry({"kind": "assist", "issue_type": "logged_over_shift", "scope_type": "employee",
                                       "scope_id": "EMP777", "recommendation": {}, "evidence": {}, "reason": "r"})
        res = s.erase_employee("EMP777")
        self.assertEqual((res["experiences"], res["feedback"], res["playbook"]), (1, 1, 1))
        e = s.get_experience("WF-T-1")
        self.assertIsNone(e["employee_id"])
        self.assertEqual(e["minutes_to_fix"], 30, "the numbers stay for group learning")
        self.assertFalse(s.feedback_for(workflow_id="WF-T-1"))
        self.assertNotIn(pid, [p["id"] for p in s.playbook_entries(status="proposed")])


class MemoryParityTest(StoreParity, unittest.TestCase):
    def store(self):
        return MemoryStore()


class SqliteParityTest(StoreParity, unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "m.sqlite3")
        self.opened = []

    def tearDown(self):
        for s in self.opened:
            s.close()
        self.dir.cleanup()

    def store(self):
        s = SqliteStore(self.path)
        self.opened.append(s)
        return s

    def test_everything_survives_a_restart(self):
        s = self.store()
        s.write_experience(_exp(2, experience_source="shadow", adapter_version="C7@v1"))
        s.log_learning_run({"at": NOW, "experiences": 1, "issue_types": 1, "considered": 0, "proposed": 0,
                            "frozen": False, "blocked": []})
        s.upsert_exposure({"notification_id": 3, "delivered_at": NOW, "updated_at": NOW, "button": "fixed_it"})
        s.close()
        self.opened.remove(s)
        again = self.store()
        self.assertEqual(again.get_experience("WF-T-2")["experience_source"], "shadow")
        self.assertEqual(len(again.learning_runs()), 1)
        self.assertEqual(again.exposures()[0]["button"], "fixed_it")
        self.assertEqual(again.log_learning_run({"at": NOW, "blocked": []}), 2, "ids continue after a restart")
        self.assertEqual(again.counts()["learning_runs"], 2)

    def test_an_older_file_gets_the_new_columns(self):
        db = sqlite3.connect(self.path)
        db.execute("CREATE TABLE experiences (id INTEGER PRIMARY KEY, workflow_id TEXT UNIQUE NOT NULL, scenario_id TEXT "
                   "NOT NULL, module TEXT NOT NULL, issue_type TEXT NOT NULL, employee_id TEXT, team_id TEXT, level TEXT, "
                   "features TEXT NOT NULL DEFAULT '{}', assist_id TEXT, assist_variant TEXT, playbook_version INTEGER, "
                   "raised_at TEXT NOT NULL, delivered_at TEXT, opened_at TEXT, acted_at TEXT, response TEXT, "
                   "resolution TEXT, fix_type TEXT, minutes_to_fix INTEGER, recurred_within_days INTEGER, "
                   "verified_at TEXT, recheck_after TEXT)")
        db.execute("INSERT INTO experiences (workflow_id, scenario_id, module, issue_type, raised_at) "
                   "VALUES ('WF-OLD','H13','time_tracker','logged_over_shift','2026-01-01T00:00:00')")
        db.commit()
        db.close()
        s = self.store()
        cols = {r[1] for r in s._db.execute("PRAGMA table_info(experiences)")}
        self.assertTrue({"experience_source", "adapter_version"} <= cols)
        self.assertEqual(s.get_experience("WF-OLD")["experience_source"], "live", "older rows count as live")


@unittest.skipUnless(PG_URL, "AGENTS_TEST_PG_URL is not set: Postgres parity is not run here")
class PostgresParityTest(StoreParity, unittest.TestCase):
    def store(self):
        from agents.db.pg import Pg
        from agents.db.store import PostgresStore

        pg = Pg(PG_URL, "agents-tests")
        for t in ("experiences", "assist_feedback", "playbook", "learning_runs", "notice_exposure", "workflow_outcomes",
                  "learned_parameters"):
            pg.execute(f"DELETE FROM agents.{t}")
        return PostgresStore(pg)


class SourcesTest(unittest.TestCase):
    def test_learners_read_only_the_sources_they_may_use(self):
        rows = [{"experience_source": "live"}, {"experience_source": "shadow"}, {"experience_source": "backfill"}, {}]
        self.assertEqual(len(by_source(rows, LIVE)), 2, "an older row without a source counts as live")
        self.assertEqual(len(by_source(rows, LIVE_AND_BACKFILL)), 3)

    def test_shadow_rows_never_teach_the_usual_fix(self):
        rt, _, _, _ = make()
        seed(rt, 40, fix=lambda i, r: "timer_trimmed")
        for e in rt.store.experiences(limit=100):
            rt.store.update_experience(e["workflow_id"], experience_source="shadow")
        Learners(rt).run()
        self.assertFalse([p for p in rt.store.playbook_entries(status="proposed") if p["kind"] == "assist"])

    def test_backfill_rows_teach_timing_but_not_the_usual_fix(self):
        rt, _, _, _ = make()
        # sent at 09:00: fixed within the hour; sent at 15:00: mostly not fixed
        seed(rt, 80, fix=lambda i, r: "timer_trimmed", hour=lambda i: 9 if i % 2 else 15,
             fixed=lambda i, r: i % 2 == 1 or i % 10 == 0, minutes=lambda i, r: 20)
        for e in rt.store.experiences(limit=100):
            rt.store.update_experience(e["workflow_id"], experience_source="backfill")
        Learners(rt).run()
        kinds = {p["kind"] for p in rt.store.playbook_entries(status="proposed")}
        self.assertNotIn("assist", kinds)
        self.assertIn("timing", kinds)


class RunLogAndFreezeTest(unittest.TestCase):
    def test_every_run_is_logged_with_the_gate_that_blocked(self):
        rt, _, _, _ = make()
        seed(rt, 3, people=2)
        out = Learners(rt).run()
        run = rt.store.learning_runs(1)[0]
        self.assertEqual(run["experiences"], out["experiences"])
        b = next(x for x in run["blocked"] if x["issue_type"] == "logged_over_shift")
        self.assertEqual((b["gate"], b["have"], b["need"]), ("min_experiences", 3, 8))
        seed(rt, 20, people=2, start=3)
        Learners(rt).run()
        b = next(x for x in rt.store.learning_runs(1)[0]["blocked"] if x["issue_type"] == "logged_over_shift")
        self.assertEqual((b["gate"], b["have"], b["need"]), ("min_people", 2, 5))

    def test_freeze_stops_learning_and_applying_but_not_recording(self):
        rt, _, _, _ = make()
        seed(rt, 40, fix=lambda i, r: "timer_trimmed")
        rt.store.set_policy("learning.freeze", {"on": True}, "l3")
        self.assertTrue(rt.loop.frozen())
        out = Learners(rt).run()
        self.assertTrue(out["frozen"])
        self.assertEqual(out["proposed"], 0)
        self.assertTrue(rt.store.learning_runs(1)[0]["frozen"])
        self.assertFalse(rt.loop.apply_on("H13"))
        rt.store.write_experience(_exp(99))  # recording continues
        self.assertIsNotNone(rt.store.get_experience("WF-T-99"))
        rt.store.set_policy("learning.freeze", {"on": False}, "l3")
        rt.settings.learning_freeze = True  # the environment switch freezes too
        self.assertTrue(rt.loop.frozen())


class UpkeepTest(unittest.TestCase):
    def test_exposure_records_opened_buttons_and_silence(self):
        rt, clock, _, _ = make()
        rt.tick_once()
        notes = [n for n in rt.store.recent_notifications(500) if n["status"] == "sent"]
        self.assertTrue(notes)
        first = notes[0]
        rt.store.add_feedback({"notification_id": first["id"], "workflow_id": first["workflow_id"],
                               "employee_id": first["recipient_id"], "action": "not_applicable", "at": rt.now()})
        for n in rt.store._notifs:  # the store stamps wall-clock time; put the notices on the test clock
            n["created_at"] = rt.now()
        clock.advance(60 * 24 * 3)
        out = upkeep.exposure(rt)
        self.assertEqual(out["exposure_rows"], len(notes))
        rows = {e["notification_id"]: e for e in rt.store.exposures()}
        self.assertTrue(rows[first["id"]]["dismissed"])
        self.assertIsNone(rows[first["id"]]["no_reaction_days"])
        silent = [e for e in rows.values() if e["notification_id"] != first["id"]]
        if silent:
            self.assertGreaterEqual(silent[0]["no_reaction_days"], 3)

    def test_retention_uses_the_configured_periods(self):
        rt, _, _, _ = make()
        rt.store.write_experience(_exp(800))
        rt.store.write_experience(_exp(10))
        out = upkeep.retention(rt)
        self.assertEqual(out["purged_experiences"], 1)
        rt.settings.retain_experience_days = 0  # 0 keeps for ever
        rt.store.write_experience(_exp(900))
        self.assertEqual(upkeep.retention(rt)["purged_experiences"], 0)

    def test_leavers_are_erased_once_and_never_on_an_empty_read(self):
        rt, _, _, _ = make()
        rt.store.write_experience(_exp(1, employee_id="EMP900"))
        real = rt.repo.employees
        rt.repo.employees = lambda: []
        self.assertEqual(upkeep.leavers(rt)["leavers_erased"], 0, "an empty list must never erase everyone")
        rt.repo.employees = real
        self.assertEqual(upkeep.leavers(rt)["leavers_erased"], 1)
        self.assertIsNone(rt.store.get_experience("WF-T-1")["employee_id"])
        self.assertIn("EMP900", rt.store.get_policy("learning.erased", {}))
        self.assertEqual(upkeep.leavers(rt)["leavers_erased"], 0, "only once")

    def test_erase_also_removes_per_person_learned_overrides(self):
        rt, _, _, _ = make()
        row = rt.store.scenarios()["H13"]
        cfg = {**(row.get("settings") or {}), "learned_overrides": {"grace": {"EMP015": 20, "EMP016": 10}}}
        rt.store.upsert_scenario("H13", row["name"], row["enabled"], row["shadow_mode"], cfg, "t", overwrite=True)
        res = upkeep.erase(rt, "emp015", "l3:EMP001")
        self.assertTrue(res["ok"])
        self.assertEqual(res["learned_overrides"], 1)
        self.assertEqual(rt.store.scenarios()["H13"]["settings"]["learned_overrides"]["grace"], {"EMP016": 10})
        self.assertTrue(any(a["action"] == "learning.erase" for a in rt.store.audit_recent(20)))

    def test_nightly_derive_runs_upkeep(self):
        rt, _, _, _ = make()
        out = rt.loop.derive()
        self.assertIn("exposure_rows", out)
        self.assertIn("purged_experiences", out)
        self.assertIn("leavers_erased", out)


class SettingsTest(unittest.TestCase):
    def test_memory_store_with_learning_apply_is_refused_outside_the_demo(self):
        s = Settings()
        s.data_source, s.store_kind, s.learning_apply, s.jwt_secret = "supabase", "memory", True, "x"
        self.assertTrue(any("AGENTS_STORE=memory" in p for p in s.problems()))
        s.learning_apply = False
        self.assertFalse(any("AGENTS_STORE=memory" in p for p in s.problems()))
        s.data_source, s.learning_apply = "demo", True
        self.assertFalse(any("AGENTS_STORE=memory" in p for p in s.problems()), "the demo may use memory")

    def test_defaults_match_the_plan(self):
        s = Settings()
        self.assertFalse(s.learning_backfill, "backfill stays off until you decide (decision 2)")
        self.assertFalse(s.learning_freeze)
        self.assertEqual((s.retain_experience_days, s.retain_exposure_days, s.retain_learning_run_days), (730, 183, 730))


class FakePg:
    """Enough of Pg for the copy tool: information_schema, counts, inserts with ON CONFLICT DO NOTHING."""

    COLS = {"experiences": {"id": "int8", "workflow_id": "text", "features": "jsonb", "raised_at": "timestamptz",
                            "experience_source": "text"},
            "learned_parameters": {"scenario_id": "text", "param": "text", "training_window": "daterange",
                                   "value": "jsonb"}}

    def __init__(self):
        self.rows = {t: {} for t in self.COLS}
        self.calls = []

    def all(self, sql, params=()):
        if "information_schema" in sql:
            return [{"column_name": c, "udt_name": u} for c, u in self.COLS.get(params[0], {}).items()]
        return []

    def one(self, sql, params=()):
        table = sql.split("agents.")[1].split()[0]
        return {"n": len(self.rows.get(table, {}))}

    def execute(self, sql, params=()):
        self.calls.append((sql, params))
        if sql.startswith("INSERT"):
            table = sql.split("agents.")[1].split()[0]
            key = params[0]
            if key in self.rows[table]:
                return 0
            self.rows[table][key] = params
            return 1
        return 0


class CopyToolTest(unittest.TestCase):
    def test_copy_is_repeatable_and_keeps_ids(self):
        from agents.db.migrate_sqlite_to_pg import migrate

        src = MemoryStore()
        src.write_experience(_exp(1, experience_source="backfill"))
        src.write_learned_parameter({"scenario_id": "ATT-01", "param": "grace", "scope_type": "global", "scope_id": "",
                                     "value": 12, "training_window": [NOW.date() - timedelta(days=60), NOW.date()],
                                     "validation_window": [NOW.date(), NOW.date()], "training_samples": 1,
                                     "validation_samples": 1, "ci_low": 1, "ci_high": 2})
        pg = FakePg()
        lines = []
        first = migrate(src, pg, apply=True, out=lines.append)
        self.assertEqual(first["experiences"]["copied"], 1)
        self.assertEqual(first["workflows"]["before"], -1, "a table missing on the target is reported, not invented")
        insert = next(p for s, p in pg.calls if s.startswith("INSERT INTO agents.learned_parameters"))
        self.assertTrue(any(isinstance(v, str) and v.startswith("[") and v.endswith("]") for v in insert))
        again = migrate(src, pg, apply=True, out=lines.append)
        self.assertEqual(again["experiences"]["copied"], 0, "a second run copies nothing")
        self.assertTrue(any("postgres before" in l for l in lines))

    def test_dry_run_writes_nothing(self):
        from agents.db.migrate_sqlite_to_pg import migrate

        src = MemoryStore()
        src.write_experience(_exp(1))
        pg = FakePg()
        migrate(src, pg, apply=False, out=lambda *_: None)
        self.assertFalse([s for s, _ in pg.calls if s.startswith("INSERT")])


if __name__ == "__main__":
    unittest.main()


class BackfillTest(unittest.TestCase):
    def setUp(self):
        from agents.tests.test_coverage import make as make_cov

        self.rt, self.t, _ = make_cov()

    def test_off_by_default_and_derives_only_what_history_shows(self):
        from agents.learning import backfill

        res = backfill.derive(self.rt, 60)
        self.assertEqual(set(res["counts"]) - set(backfill.DERIVABLE), set())
        self.assertTrue(res["counts"].get("ATT-01"))
        self.assertFalse(backfill.write(self.rt, res["rows"])["ok"], "refused while the switch is off")
        self.assertFalse(self.rt.store.experiences(limit=10))
        for r in res["rows"]:
            self.assertEqual(r["experience_source"], "backfill")
            self.assertIsNone(r["delivered_at"], "nobody was told at the time")
            self.assertIsNone(r["response"])
            self.assertIn(r["resolution"], ("fixed_by_user", "fixed_by_other", "not_fixed"))
        late = next(r for r in res["rows"] if r["scenario_id"] == "ATT-01" and r["resolution"] == "fixed_by_user")
        self.assertEqual(late["minutes_to_fix"], late["features"]["minutes_late"])

    def test_apply_is_repeatable_and_backtest_writes_nothing(self):
        from agents.learning import backfill

        self.rt.settings.learning_backfill = True
        rows = backfill.derive(self.rt, 60)["rows"]
        first = backfill.write(self.rt, rows)
        self.assertEqual(first["written"], len(rows))
        self.assertEqual(backfill.write(self.rt, rows)["written"], 0)
        before = len(self.rt.store.playbook_entries(limit=1000))
        bt = backfill.backtest(self.rt)
        self.assertEqual(bt["train"] + bt["holdout"], len(rows))
        self.assertEqual(len(self.rt.store.playbook_entries(limit=1000)), before)
        self.assertFalse(self.rt.store.learning_runs(5), "a backtest is not a learning run")


class PanelsAndApiTest(unittest.TestCase):
    def test_coverage_effect_and_weekly_progress(self):
        from agents.learning.ready import coverage, effect, is_ready

        rt, _, _, _ = make()
        seed(rt, 6, people=3)
        rows = {r["scenario_id"]: r for r in coverage(rt, 90)}
        h13 = rows["H13"]
        self.assertTrue(h13["adapter"] and h13["ready"])
        self.assertEqual((h13["experiences"], h13["people"], h13["at_gate"]), (6, 3, False))
        self.assertIsNotNone(h13["weeks_to_gate"])
        self.assertTrue(is_ready("T1") and not is_ready("K7"), "only what the cycle suite covers is ready")
        note = rt.router.call("console", "learning", "weekly_note", {}, None)
        line = next(f["value"] for f in note["facts"] if f["label"] == "Collecting")
        self.assertIn("6 of 8 cases collected for logged over shift", line)
        live = [{"issue_type": "x", "experience_source": "live", "resolution": "fixed_by_user"}] * 3
        shadow = [{"issue_type": "x", "experience_source": "shadow", "resolution": "resolved_itself"},
                  {"issue_type": "x", "experience_source": "shadow", "resolution": "not_fixed"}]
        self.assertEqual(effect(live + shadow)[0]["difference"], 0.5)

    def test_register_shows_the_learning_field(self):
        from agents.scenarios.register import build

        rt, _, _, _ = make()
        reg = build(rt)
        codes = {c["scenario_id"]: c for e in reg["entries"] for c in e["code"]}
        self.assertTrue(codes["T1"]["learning"]["ready"])
        self.assertTrue(codes["Z3"]["learning"]["only_usefulness"])


class LearningApiTest(unittest.TestCase):
    def setUp(self):
        import jwt

        from agents.api.app import create_app
        from agents.tests.test_adapters import SECRET

        self.jwt, self.secret = jwt, SECRET
        self.rt, _, _, _ = make()
        self.rt.settings.jwt_secret, self.rt.settings.jwt_algorithm = SECRET, "HS256"
        self.client = create_app(self.rt).test_client()

    def h(self, emp, level="L1", admin=False):
        tok = self.jwt.encode({"employee_id": emp, "access_level": level, "is_admin": admin}, self.secret, algorithm="HS256")
        return {"Authorization": f"Bearer {tok}"}

    def test_panels_and_l3_controls(self):
        l3, l1 = self.h("EMP001", "L3", True), self.h("EMP015")
        for path in ("coverage", "runs", "effect"):
            self.assertEqual(self.client.get(f"/agents-api/learning/{path}", headers=l3).status_code, 200, path)
        self.assertEqual(self.client.get("/agents-api/learning/safety", headers=l1).status_code, 403)
        self.assertEqual(self.client.put("/agents-api/learning/freeze", json={"on": True}, headers=l3).status_code, 400,
                         "a reason is required")
        r = self.client.put("/agents-api/learning/freeze", json={"on": True, "reason": "incident"}, headers=l3)
        self.assertTrue(r.get_json()["data"]["frozen"])
        self.assertTrue(self.client.get("/agents-api/learning/safety", headers=l3).get_json()["data"]["frozen"])
        self.client.put("/agents-api/learning/freeze", json={"on": False}, headers=l3)
        self.assertFalse(self.rt.loop.frozen())

    def test_gates_have_a_floor(self):
        l3 = self.h("EMP001", "L3", True)
        bad = self.client.put("/agents-api/learning/gates", json={"issue_type": "logged_over_shift", "min_people": 2},
                              headers=l3)
        self.assertEqual(bad.status_code, 400)
        okr = self.client.put("/agents-api/learning/gates", json={"issue_type": "logged_over_shift",
                                                                  "min_experiences": 12}, headers=l3)
        self.assertEqual(okr.status_code, 200)
        self.assertEqual(Learners(self.rt).gates("logged_over_shift")["min_experiences"], 12)

    def test_erase_endpoint(self):
        self.rt.store.write_experience(_exp(1, employee_id="EMP777"))
        l3 = self.h("EMP001", "L3", True)
        self.assertEqual(self.client.post("/agents-api/learning/erase", json={}, headers=l3).status_code, 400)
        self.assertEqual(self.client.post("/agents-api/learning/erase", json={"employee_id": "EMP777"},
                                          headers=self.h("EMP003", "L2", False)).status_code, 403)
        r = self.client.post("/agents-api/learning/erase", json={"employee_id": "EMP777"}, headers=l3)
        self.assertEqual(r.get_json()["data"]["experiences"], 1)
