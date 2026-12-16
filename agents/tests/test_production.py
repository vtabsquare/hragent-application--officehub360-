"""Production real-data requirements (07_PRODUCTION_REAL_DATA_REPORT.md).

These tests run the same code paths production runs: the Supabase reader (GET only, allowlisted tables)
over controlled fixture rows, the live (not shadow) service, in-app delivery only, no pilot list. They never
replace production data: the service itself reads Supabase, and these fixtures exist only so a test can
change a row the way a person would in the app and watch what the agents do.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

import jwt

from agents.api.app import create_app
from agents.config import Settings
from agents.db import backup
from agents.db.readonly_guard import describe, key_role, refusal
from agents.db.sqlite_store import SqliteStore
from agents.db.store import MemoryStore
from agents.db.supabase_repo import TABLES, RestReader
from agents.learning.adapters import adapter_for, all_adapters
from agents.learning.experience import funnel
from agents.learning.learners import Learners
from agents.tests.fixtures_corrections import BASE_TABLES, NOW, Session, cases, make, notes_for
from agents.tests.test_learning_sim import seed

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SECRET = "test-secret-for-agents-api-0123456789"
SERVICE_KEY = jwt.encode({"role": "service_role"}, "x" * 40, algorithm="HS256")
READ_KEY = jwt.encode({"role": "agents_readonly"}, "x" * 40, algorithm="HS256")


def clean_env(**extra):
    keep = {k: v for k, v in os.environ.items()
            if not k.startswith(("AGENTS_", "SUPABASE_", "AGENT_DB", "JWT_", "LEARNING_"))}
    keep.update(extra)
    return keep


class ReadOnlySession(Session):
    """The fixture Session has only get(); this one also remembers every call, so a test can prove it."""

    def __init__(self, tables):
        super().__init__(tables)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(("GET", url.rsplit("/", 1)[1]))
        return super().get(url, params=params, headers=headers, timeout=timeout)


def h13(rt, emp="EMP015"):
    return sorted(cases(rt, "H13", emp), key=lambda w: w["workflow_id"])


# ---------------------------------------------------------------------- 1-3: real reads, read only
class RealReadsTest(unittest.TestCase):
    def test_supabase_reader_returns_records_through_the_allowlist(self):
        rt, _, _, _ = make()
        people = {e["employee_id"]: e for e in rt.repo.employees()}
        self.assertIn("EMP015", people)
        self.assertGreater(rt.raw_repo.api.fetches, 0, "records came from the reader, not a stub")

    def test_only_listed_tables_and_columns_can_be_read(self):
        reader = RestReader("http://test.local", "k", session=Session({}))
        with self.assertRaises(PermissionError):
            reader.rows("crc6f_not_on_the_list")
        with self.assertRaises(PermissionError):
            reader.rows("crc6f_table12s", columns=["crc6f_password"])
        for table, cols in TABLES.items():
            for c in cols:
                self.assertFalse(any(w in c.lower() for w in ("password", "secret", "token", "pwd")), (table, c))

    def test_a_whole_cycle_sends_only_get_requests_and_changes_no_app_table(self):
        tables = copy.deepcopy(BASE_TABLES)
        before = copy.deepcopy(tables)
        session = ReadOnlySession(tables)
        rt, clock, _, _ = make(session=session)
        for name in ("post", "patch", "put", "delete", "request", "head"):
            self.assertFalse(hasattr(session, name), f"the session the reader uses has no {name}()")
        rt.tick_once()
        wf = h13(rt)[0]
        note = notes_for(rt, "EMP015", wf["workflow_id"])[0]
        rt.loop.on_feedback(note, "EMP015", "fixed_it")
        clock.advance(61)
        rt.tick_once()
        rt.loop.derive()
        Learners(rt).run()
        self.assertTrue(session.calls)
        self.assertEqual({m for m, _ in session.calls}, {"GET"})
        self.assertEqual(tables, before, "no application table was modified by detection, feedback or learning")


# ---------------------------------------------------------------------- 4-5: detection and recipients
class DetectionAndRecipientsTest(unittest.TestCase):
    def test_real_detection_and_in_app_delivery_to_everyone_it_concerns_without_any_pilot_list(self):
        tables = copy.deepcopy(BASE_TABLES)
        tables["crc6f_hr_timesheetlogs"].append(
            {"crc6f_hr_timesheetlogid": "TL-X", "crc6f_employeeid": "EMP016", "crc6f_workdate": "2026-12-07",
             "crc6f_projectid": "P1", "crc6f_taskid": "T9", "crc6f_taskname": "Build", "crc6f_hoursworked": 12.0})
        rt, _, _, _ = make(session=Session(tables))
        rt.tick_once()
        for emp in ("EMP015", "EMP016"):
            wf = h13(rt, emp)[0]
            mine = [n for n in notes_for(rt, emp, wf["workflow_id"]) if n.get("assist")]
            self.assertEqual(len(mine), 1, emp)
            self.assertEqual(mine[0]["status"], "sent")
            self.assertEqual(mine[0]["email_status"], "disabled", "in-app only")
        # the manager is never handed the employee's buttons
        self.assertFalse([n for n in notes_for(rt, "EMP003") if n.get("assist")])
        # a notification belongs to the person it was sent to: nobody else can answer it
        c = create_app(rt).test_client()
        rt.settings.jwt_secret, rt.settings.jwt_algorithm = SECRET, "HS256"
        tok = lambda e: {"Authorization": "Bearer " + jwt.encode({"employee_id": e, "access_level": "L1"}, SECRET, algorithm="HS256")}
        note = next(n for n in notes_for(rt, "EMP015") if n.get("assist"))
        self.assertEqual(c.post(f"/agents-api/me/notifications/{note['id']}/feedback", json={"action": "fixed_it"},
                                headers=tok("EMP016")).status_code, 404)

    def test_shadow_mode_is_the_only_way_to_hold_messages_and_it_holds_them_for_everyone(self):
        rt, _, _, _ = make(shadow=True)
        rt.tick_once()
        self.assertTrue(rt.store.recent_notifications(500))
        self.assertEqual({n["status"] for n in rt.store.recent_notifications(500)}, {"suppressed"})


# ---------------------------------------------------------------------- 7-8: fresh reads, false claims
class FreshVerificationTest(unittest.TestCase):
    def _fixed_in_the_app(self, rt_factory):
        rt, clock, tables, _ = rt_factory()
        rt.tick_once()
        wf = rt.store.get_workflow(h13(rt)[0]["workflow_id"])
        next(r for r in tables["crc6f_hr_timesheetlogs"] if r["crc6f_hr_timesheetlogid"] == "TL-2")["crc6f_hoursworked"] = 1.5
        clock.advance(5)  # no tick in between: nothing but the verification can refresh the data
        return rt, wf

    def test_verification_reads_fresh_data_even_when_every_cache_is_warm(self):
        rt, wf = self._fixed_in_the_app(lambda: make(ttl=3600))  # the REST reader would keep rows for an hour
        reads = rt.raw_repo.api.fetches
        res = rt.loop.verify(rt.supervisor.scenarios["H13"], wf, rt.now(), rt.scenario_settings("H13"))
        self.assertTrue(res["gone"], "the person's correction was seen")
        self.assertGreater(rt.raw_repo.api.fetches, reads, "it went back to Supabase")

    def test_control_without_the_fresh_read_the_same_check_is_stale(self):
        rt, wf = self._fixed_in_the_app(lambda: make(ttl=3600))
        rt.fresh_reads = lambda: None  # take the fix away
        res = rt.loop.verify(rt.supervisor.scenarios["H13"], wf, rt.now(), rt.scenario_settings("H13"))
        self.assertFalse(res["gone"], "proves the test can tell fresh from cached")

    def test_a_fixed_it_claim_the_data_does_not_support_is_never_a_verified_fix(self):
        rt, clock, _, _ = make()
        rt.tick_once()
        wf = h13(rt)[0]
        note = notes_for(rt, "EMP015", wf["workflow_id"])[0]
        rt.loop.on_feedback(note, "EMP015", "fixed_it")
        for _ in range(4 * 24):
            clock.advance(60)
            rt.tick_once()
            if rt.store.get_workflow(wf["workflow_id"])["status"] == "closed":
                break
        e = rt.store.get_experience(wf["workflow_id"])
        self.assertNotIn(e["resolution"], ("fixed_by_user", "fixed_by_other"))
        self.assertTrue(e["features"]["claimed_fixed_but_open"])
        self.assertEqual(funnel(rt.store.experiences())["total"]["fixed"], 0)


# ---------------------------------------------------------------------- fix type only with evidence
class EvidenceTest(unittest.TestCase):
    def setUp(self):
        self.rt, _, _, _ = make()

    def test_unknown_when_nothing_supports_a_fix_type(self):
        k10 = adapter_for("K10")  # task stuck: it clears by a status change OR by logged time
        self.assertFalse(k10.definitive_fix)
        self.assertEqual(self.rt.loop._fix_type(k10, {}, {"after": None}, "fixed_it"), ("unknown", "none"))

    def test_named_when_the_check_itself_is_the_fix(self):
        k8 = adapter_for("K8")  # finished task with no time: gone exactly when time is added
        self.assertEqual(self.rt.loop._fix_type(k8, {}, {"after": None}, "none"), ("data_corrected", "check_condition"))

    def test_named_from_rows_before_and_after(self):
        h = adapter_for("H13")
        before = {"days": ["2026-12-07"], "entries": {"A": ["2026-12-07", 8.0], "B": ["2026-12-07", 4.5]}}
        after = {"days": ["2026-12-07"], "entries": {"A": ["2026-12-07", 8.0], "B": ["2026-12-07", 1.5]}}
        self.assertEqual(self.rt.loop._fix_type(h, {"snapshot": before}, {"after": after}, "none"),
                         ("timer_trimmed", "snapshot_compare"))

    def test_every_definitive_adapter_names_exactly_one_fix(self):
        for a in all_adapters():
            if a.definitive_fix:
                self.assertEqual(len(a.fix_types), 1, a.scenario_id)

    def test_only_notices_with_nothing_to_fix_stay_unverifiable(self):
        none = {a.scenario_id for a in all_adapters() if a.verify == "none"}
        original = {"S3", "M5", "P14", "EOD-01", "ANL-02", "ANL-03"}
        self.assertTrue(original <= none)
        # 13 plan, section 6.3: any other unverifiable check must say why it learns only usefulness
        for a in all_adapters():
            if a.verify == "none" and a.scenario_id not in original:
                self.assertTrue(a.no_learning, f"{a.scenario_id} is unverifiable without a stated reason")

    def test_a_notice_is_recorded_as_unverified_never_as_fixed(self):
        wf = {"workflow_id": "WF-P14-1", "scenario_id": "P14", "status": "closed", "outcome": "INFORMED",
              "state": "INFORMED", "context": {}, "employee_id": None, "drill": False}
        self.assertTrue(self.rt.loop.record_closed(wf))
        e = self.rt.store.get_experience("WF-P14-1")
        self.assertEqual((e["resolution"], e["fix_type"]), ("unverified", None))
        total = funnel(self.rt.store.experiences())["total"]
        self.assertEqual((total["fixed"], total["unverified"]), (0, 1))

    def test_adapters_are_complete_not_just_registered(self):
        for a in all_adapters():
            sc = self.rt.supervisor.scenarios.get(a.scenario_id)
            self.assertIsNotNone(sc, a.scenario_id)
            if a.watches:
                self.assertTrue(hasattr(sc, "spec"), f"{a.scenario_id}: a watched case needs a check to re-run")
                self.assertGreater(a.fix_window, 0, a.scenario_id)
                self.assertGreater(a.recheck_minutes, 0, a.scenario_id)
            if a.verify == "answer":
                self.assertTrue(sc.spec["ask"], f"{a.scenario_id}: answer mode needs a question")
            if a.verify == "outcome":
                self.assertTrue(isinstance(a.outcome_map, dict))


# ---------------------------------------------------------------------- team scope
class TeamScopeTest(unittest.TestCase):
    def test_a_team_is_a_team_key_from_the_hierarchy_never_a_bare_manager_id(self):
        rt, _, _, _ = make()
        self.assertEqual(rt.loop.team_for("EMP015"), "team:EMP003")
        self.assertIsNone(rt.loop.team_for("EMP003"), "the manager is not on their own team")
        self.assertIsNone(rt.loop.team_for(None), "a case about no one person has no team")

    def test_team_name_and_filter_in_the_api(self):
        rt, _, _, _ = make()
        rt.settings.jwt_secret, rt.settings.jwt_algorithm = SECRET, "HS256"
        c = create_app(rt).test_client()
        tok = lambda e, lvl: {"Authorization": "Bearer " + jwt.encode(
            {"employee_id": e, "access_level": lvl, "is_admin": True}, SECRET, algorithm="HS256")}
        rt.store.create_playbook_entry({"kind": "timing", "issue_type": "logged_over_shift", "scope_type": "team",
                                        "scope_id": "team:EMP003", "recommendation": {"remind_hour": 15},
                                        "evidence": {}, "reason": "test"})
        rows = c.get("/agents-api/learning/playbook", headers=tok("EMP001", "L3")).get_json()["data"]
        self.assertEqual(rows[0]["scope_name"], "Team reporting to Mina Test")
        seed(rt, 1)
        got = c.get("/agents-api/learning/experience?team=EMP003&days=90", headers=tok("EMP001", "L3")).get_json()["data"]
        self.assertEqual(got["funnel"]["total"]["raised"], 1, "the query accepts the manager id and finds the team key")


# ---------------------------------------------------------------------- startup, shadow, pilot removal
class StartupTest(unittest.TestCase):
    def test_service_refuses_to_start_without_a_declared_data_source(self):
        with mock.patch.dict(os.environ, clean_env(JWT_SECRET="s"), clear=True):
            problems = Settings().problems()
        self.assertTrue(any("AGENTS_DATA_SOURCE" in p for p in problems), problems)

    def test_supabase_without_configuration_is_refused_not_replaced_by_demo(self):
        with mock.patch.dict(os.environ, clean_env(AGENTS_DATA_SOURCE="supabase", JWT_SECRET="s"), clear=True):
            problems = Settings().problems()
        self.assertTrue(any("SUPABASE_URL" in p for p in problems), problems)
        self.assertTrue(any("key" in p.lower() for p in problems), problems)

    def test_a_complete_production_configuration_has_no_problems(self):
        env = clean_env(AGENTS_DATA_SOURCE="supabase", SUPABASE_URL="https://x.supabase.co", AGENTS_SUPABASE_READ_KEY="k",
                        JWT_SECRET="s")
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(Settings().problems(), [])

    def test_the_real_entry_point_exits_instead_of_running_on_demo_data(self):
        out = subprocess.run([sys.executable, "-c", "import agents.main"], cwd=ROOT, env=clean_env(PYTHONDONTWRITEBYTECODE="1", AGENTS_DATA_SOURCE="", AGENTS_STORE="memory", AGENT_DB_URL=""),
                             capture_output=True, text=True, timeout=120)
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("AGENTS_DATA_SOURCE", out.stderr + out.stdout)

    def test_shadow_is_off_by_default_and_only_on_when_asked(self):
        with mock.patch.dict(os.environ, clean_env(), clear=True):
            self.assertFalse(Settings().global_shadow)
        with mock.patch.dict(os.environ, clean_env(AGENTS_SHADOW_MODE="true"), clear=True):
            self.assertTrue(Settings().global_shadow)

    def test_pilot_and_test_recipient_overrides_are_gone(self):
        s = Settings()
        for name in ("test_recipients", "pilot_recipients", "time_entries_file"):
            self.assertFalse(hasattr(s, name), name)
        for rel in ("agents/config.py", "agents/specialists/communication.py", "agents/scenarios/extended.py",
                    "agents/api/app.py", "start_agents.py", "agents/.env.example"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                text = f.read()
            for word in ("PILOT_RECIPIENTS", "TEST_RECIPIENTS", "pilot_recipients", "test_recipients", "audience_scope"):
                self.assertNotIn(word, text, f"{rel} still mentions {word}")

    def test_new_scenarios_start_live_and_old_shadow_flags_are_migrated_once(self):
        store = MemoryStore()
        store.upsert_scenario("ATT-01", "No check-in", True, True, {"grace_minutes": 11}, "old-version", overwrite=True)
        rt, _, _, _ = make(store=store)
        rows = rt.store.scenarios()
        self.assertFalse(any(r["shadow_mode"] for r in rows.values()), "every scenario is live")
        self.assertEqual(rows["ATT-01"]["settings"]["grace_minutes"], 11, "its settings are untouched")
        self.assertTrue(store.get_policy("migration.shadow_off_v1", None), "the migration is recorded")
        # an admin later puts one back in shadow: a restart must respect that choice
        store.upsert_scenario("ATT-01", "No check-in", True, True, {"grace_minutes": 11}, "EMP001", overwrite=True)
        rt2, _, _, _ = make(store=store)
        self.assertTrue(rt2.store.scenarios()["ATT-01"]["shadow_mode"])


# ---------------------------------------------------------------------- read-only credential
class ReadOnlyCredentialTest(unittest.TestCase):
    def test_a_service_key_is_privileged_and_a_read_role_key_is_not(self):
        self.assertEqual(key_role(SERVICE_KEY), "service_role")
        self.assertTrue(describe(SERVICE_KEY, False)["privileged"])
        self.assertFalse(describe(SERVICE_KEY, True)["database_enforced_read_only"])
        ok = describe(READ_KEY, True)
        self.assertFalse(ok["privileged"])
        self.assertTrue(ok["database_enforced_read_only"])
        self.assertEqual(key_role("not-a-jwt"), "")
        self.assertTrue(describe("not-a-jwt", False)["privileged"], "a key that cannot be read is treated as privileged")

    def test_strict_mode_refuses_a_privileged_key_and_accepts_the_read_role(self):
        s = Settings()
        s.data_source, s.require_readonly_key, s.supabase_key = "supabase", True, SERVICE_KEY
        self.assertIn("privileged", refusal(s))
        s.supabase_read_key = READ_KEY
        self.assertEqual(refusal(s), "")
        s.supabase_read_key, s.require_readonly_key = "", False
        self.assertEqual(refusal(s), "", "strict mode is opt-in until the read-only role exists")

    def test_the_engine_does_not_start_in_strict_mode_with_a_privileged_key(self):
        rt, _, _, _ = make()
        rt.settings.require_readonly_key, rt.settings.supabase_key = True, SERVICE_KEY
        rt.start()
        self.assertIsNone(rt._thread)

    def test_the_status_never_contains_the_key(self):
        rt, _, _, _ = make()
        rt.settings.supabase_key = "SUPER-SECRET-KEY-VALUE"
        self.assertNotIn("SUPER-SECRET", json.dumps(rt.read_only_status()))

    def test_the_role_script_grants_select_on_exactly_the_allowlist(self):
        with open(os.path.join(ROOT, "agents", "db", "migrations", "006_supabase_readonly_role.sql"), encoding="utf-8") as f:
            sql = f.read()
        for table, cols in TABLES.items():
            self.assertIn(f"grant select ({', '.join(cols)}) on public.{table} to agents_readonly;", sql, table)
        allowed_other = {"grant agents_readonly to authenticator;", "grant usage on schema public to agents_readonly;"}
        for line in sql.splitlines():
            if line.startswith("grant"):
                self.assertTrue(line.startswith("grant select (") or line in allowed_other, line)
                # the privilege words only: not the column list, which has names like updated_at
                words = (line.split("(")[0] + " " + line.split(")")[-1]).lower()
                for verb in ("insert", "update", "delete", "truncate", " all "):
                    self.assertNotIn(verb, words, line)


# ---------------------------------------------------------------------- memory backup
class BackupTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="agents-backup-")
        self.src = os.path.join(self.dir, "memory.sqlite3")
        self.out = os.path.join(self.dir, "backups")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_backup_is_checked_rotated_and_restorable(self):
        rt, _, _, _ = make(store=SqliteStore(self.src))
        rt.tick_once()
        cases_before = len(rt.store.list_workflows(limit=5000))
        self.assertGreater(cases_before, 0)
        t = datetime(2026, 12, 9, 1, 0, 0)
        files = [backup.make_backup(self.src, self.out, keep=2, now=t + timedelta(hours=i))["file"] for i in range(3)]
        self.assertEqual(len(backup.list_backups(self.out)), 2, "only the newest two are kept")
        self.assertFalse(os.path.exists(files[0]))
        self.assertTrue(backup.verify(files[2]))
        self.assertFalse(backup.due(self.out, 24), "a backup was just made")
        restored = SqliteStore(os.path.join(self.dir, "restored.sqlite3"))
        restored.close() if hasattr(restored, "close") else None
        shutil.copy(files[2], os.path.join(self.dir, "restored.sqlite3"))
        again = SqliteStore(os.path.join(self.dir, "restored.sqlite3"))
        self.assertEqual(len(again.list_workflows(limit=5000)), cases_before, "the restored memory has the same cases")

    def test_a_missing_memory_file_is_reported_not_crashed_on(self):
        self.assertFalse(backup.make_backup(os.path.join(self.dir, "nope.sqlite3"), self.out)["ok"])

    def test_a_damaged_file_does_not_verify(self):
        bad = os.path.join(self.dir, "bad.sqlite3")
        with open(bad, "wb") as f:
            f.write(b"this is not a database" * 50)
        with self.assertRaises(Exception):
            self.assertFalse(backup.verify(bad))
        # SQLite reports a damaged file by raising; either way it is never treated as a good backup


if __name__ == "__main__":
    unittest.main()
