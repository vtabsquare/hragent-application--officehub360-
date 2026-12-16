"""The real-data (read-only web API) source and the catalogue checks.

Uses a stand-in HTTP session holding a few rows shaped like the real tables, so
nothing here ever reaches a database.
"""
import inspect
import unittest
from datetime import datetime, timedelta, timezone

from agents.config import Settings
from agents.core.runtime import Runtime
from agents.db import supabase_repo
from agents.db.store import MemoryStore
from agents.db.supabase_repo import RestReader, SupabaseReadOnlyRepo
from agents.scenarios import extended

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 8, 11, 0, tzinfo=IST)  # a Tuesday


def _person(emp, first, active=True):
    return {"crc6f_employeeid": emp, "crc6f_firstname": first, "crc6f_lastname": "Test",
            "crc6f_email": f"{first.lower()}@test.local", "crc6f_activeflag": active}


def _login(n, first, level="L1", status="Active"):
    return {"crc6f_userid": f"USER-{n:03d}", "crc6f_username": f"{first.lower()}@test.local",
            "crc6f_accesslevel": level, "crc6f_user_status": status, "crc6f_password": "never-read-me"}


TABLES = {
    "crc6f_table12s": [_person("EMP001", "Asha"), _person("EMP002", "Ravi"), _person("EMP003", "Mina"),
                       _person("EMP004", "Gone", active=False)],
    "crc6f_hr_login_detailses": [_login(1, "Asha", "L3"), _login(2, "Ravi"), _login(3, "Mina"), _login(4, "Gone")],
    "crc6f_hierarchies": [{"crc6f_employeeid": "EMP002", "crc6f_managerid": "EMP003"}],
    "crc6f_hr_taskdetailses": [
        {"crc6f_taskid": "T1", "crc6f_taskname": "Late thing", "crc6f_taskstatus": "In Progress",
         "crc6f_assignedto": "EMP002:Ravi Test, EMP003:Mina Test", "crc6f_duedate": "2026-12-01",
         "crc6f_projectid": "P1", "updated_at": "2026-11-01T10:00:00+00:00"}],
    "crc6f_hr_projectheaders": [{"crc6f_projectid": "P1", "crc6f_projectname": "Alpha", "crc6f_manager": "Mina Test",
                                 "crc6f_enddate": "2026-11-30", "crc6f_projectstatus": "Active"}],
    "crc6f_hr_assetdetailses": [{"crc6f_assetid": "A1", "crc6f_assetname": "Laptop", "crc6f_employeeid": "EMP-002",
                                 "crc6f_assetstatus": "In Use"}],
    "crc6f_table13s": [
        {"crc6f_employeeid": "EMP002", "crc6f_date": "2026-12-07", "crc6f_checkin": "09:00:00",
         "crc6f_checkout": "18:00:00", "crc6f_duration_intext": "9 hour(s) 0 minute(s) [MANUAL:P]"}],
}


class Resp:
    status_code = 200

    def __init__(self, rows):
        self._rows = rows

    def json(self):
        return self._rows


class FakeSession:
    """Only has get(): anything that tried to write would fail loudly."""

    def __init__(self):
        self.asked = []

    def get(self, url, params=None, headers=None, timeout=None):
        table = url.rsplit("/", 1)[1]
        q = dict((k, v) for k, v in params if k in ("select", "limit", "offset"))
        self.asked.append((table, q["select"]))
        rows = list(TABLES.get(table, []))
        for col, cond in params:
            if col in ("select", "limit", "offset", "order"):
                continue
            op, val = cond.split(".", 1)
            test = {"eq": lambda a: a == val, "gte": lambda a: a >= val, "lte": lambda a: a <= val}[op]
            rows = [r for r in rows if test(str(r.get(col)))]
        cols = q["select"].split(",")
        start = int(q["offset"])
        return Resp([{c: r.get(c) for c in cols} for r in rows][start:start + int(q["limit"])])


def make_runtime(shadow=True):
    session = FakeSession()
    s = Settings()
    s.data_source, s.global_shadow, s.email_enabled, s.llm_enabled = "supabase", shadow, False, False
    s.socket_server_url, s.run_now = "", True
    repo = SupabaseReadOnlyRepo(RestReader("http://test.local", "k", session=session), IST)
    return Runtime(settings=s, repo=repo, store=MemoryStore(), clock=lambda: NOW), session


def cases(rt, sid):
    return [w for w in rt.store.list_workflows(limit=1000) if w["scenario_id"] == sid]


class ReadOnlyTest(unittest.TestCase):
    def test_reader_has_no_way_to_write(self):
        source = inspect.getsource(supabase_repo)
        for verb in (".post(", ".patch(", ".put(", ".delete(", ".request("):
            self.assertNotIn(verb, source)

    def test_password_and_unlisted_tables_are_refused(self):
        reader = RestReader("http://test.local", "k", session=FakeSession())
        with self.assertRaises(PermissionError):
            reader.rows("crc6f_hr_login_detailses", ("crc6f_password",))
        with self.assertRaises(PermissionError):
            reader.rows("crc6f_hr_login_detailses", ("*",))
        with self.assertRaises(PermissionError):
            reader.rows("crc6f_hr_messageses")

    def test_rows_are_normalised_to_how_the_app_stores_them(self):
        rt, _ = make_runtime()
        self.assertEqual(rt.repo.all_open_tasks()[0]["assignee_ids"], ["EMP002", "EMP003"])
        self.assertEqual(rt.repo.projects()[0]["manager_id"], "EMP003")
        self.assertEqual(rt.repo.assets_for(None)[0]["employee_id"], "EMP002")
        self.assertEqual(rt.repo.access_levels()["EMP001"]["level"], "L3")  # linked by email, not USER-001

    def test_hand_marked_days_have_no_times(self):
        rt, _ = make_runtime()
        row = rt.repo.attendance_history("EMP002", 3, NOW.date())[0]
        self.assertTrue(row["manual"])
        self.assertIsNone(row["checkin_at"])


class ChecksTest(unittest.TestCase):
    def test_one_cycle_is_clean_silent_and_never_asks_for_the_password(self):
        rt, session = make_runtime()
        summary = rt.tick_once()
        self.assertEqual(summary["errors"], 0, rt.supervisor.last_error)
        self.assertTrue(rt.store.recent_notifications(500))
        self.assertEqual({n["status"] for n in rt.store.recent_notifications(500)}, {"suppressed"})
        self.assertFalse([1 for _, select in session.asked if "password" in select or "*" in select])
        for sid in ("K6", "P2", "SEC-04"):  # SEC-04 covers F5 since the 16 plan
            self.assertTrue(cases(rt, sid), sid)
        self.assertFalse(cases(rt, "A6"), "a hand-marked day must not count as leaving early")

    def test_every_check_runs_on_its_own(self):
        rt, _ = make_runtime()
        env = extended.Env(rt.supervisor, NOW.date(), NOW)
        for spec in extended.CHECKS:
            for case in spec["fn"](env, rt.scenario_settings(spec["id"])):
                self.assertTrue(case["key"] and case["context"]["title"], spec["id"])

    def test_not_raised_again_inside_the_repeat_window(self):
        rt, _ = make_runtime()
        rt.tick_once()
        before = len(cases(rt, "K6"))
        rt.supervisor.last_runs.clear()
        rt.supervisor.tick(NOW + timedelta(days=1))
        self.assertEqual(len(cases(rt, "K6")), before)

    def test_demo_mode_is_unchanged(self):
        s = Settings()
        s.data_source, s.socket_server_url = "demo", ""
        rt = Runtime(settings=s, clock=lambda: NOW)
        self.assertFalse(rt.has_extended)
        self.assertNotIn("K6", rt.supervisor.scenarios)

    def test_new_messages_do_not_use_up_the_original_daily_allowance(self):
        rt, _ = make_runtime()
        comm = rt.router.agents["communication"]
        since = datetime.combine(datetime.now(IST).date(), datetime.min.time(), IST)
        for i in range(6):
            rt.store.add_notification({"recipient_id": "EMP002", "status": "sent", "dedupe_key": f"w{i}:x_k6:EMP002:"})
        self.assertEqual(comm._delivered_today("EMP002", since, "att01_reminder"), 0)
        self.assertEqual(comm._delivered_today("EMP002", since, "x_k6"), 6)


class QuestionTest(unittest.TestCase):
    def test_in_shadow_nobody_is_asked_and_silence_is_not_chased(self):
        rt, _ = make_runtime()
        rt.tick_once()
        self.assertEqual(extended.open_questions(rt, "EMP002"), [])
        rt.supervisor.tick(NOW + timedelta(days=2))
        self.assertIn("SHADOW_LOGGED", {w["outcome"] for w in cases(rt, "K6")})
        self.assertNotIn("NO_ANSWER", {w["outcome"] for w in cases(rt, "K6")})

    def test_person_can_answer_only_their_own_question(self):
        rt, _ = make_runtime(shadow=False)  # live: the person is asked, with no special list
        rt.tick_once()
        q = next(q for q in extended.open_questions(rt, "EMP002") if q["workflow_id"].startswith("WF-K6-"))
        other = extended.answer_question(rt, q["workflow_id"], {"employee_id": "EMP003"}, "blocked", "")
        self.assertEqual(other["status"], 404)
        bad = extended.answer_question(rt, q["workflow_id"], {"employee_id": "EMP002"}, "nonsense", "")
        self.assertEqual(bad["status"], 400)
        done = extended.answer_question(rt, q["workflow_id"], {"employee_id": "EMP002"}, "blocked", "private note")
        self.assertTrue(done["ok"])
        wf = rt.store.get_workflow(q["workflow_id"])
        self.assertEqual((wf["outcome"], wf["context"]["answer"]["label"]), ("ANSWERED", "Blocked by someone"))
        # the typed note stays on the case: never in messages or the agent log
        self.assertNotIn("private note", str(rt.store.recent_notifications(500)))
        self.assertNotIn("private note", str(rt.store.messages_since(0, 5000)))

    def test_note_is_hidden_from_viewers(self):
        wf = {"context": {"answer": {"note": "health", "by": "EMP002"}}}
        seen = extended.hide_private_notes([dict(wf)], {"employee_id": "EMP009", "level": "L4"}, {})
        self.assertEqual(seen[0]["context"]["answer"]["note"], "(hidden)")
        seen = extended.hide_private_notes([dict(wf)], {"employee_id": "EMP003", "level": "L1"}, {"EMP002": ["EMP003"]})
        self.assertEqual(seen[0]["context"]["answer"]["note"], "health")


if __name__ == "__main__":
    unittest.main()
