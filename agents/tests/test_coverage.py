"""11_SCENARIOS_IMPLEMENTATION_PLAN.md: every scenario it builds, the enablers, the knowledge layer.

Facts in, expected case out, on a stand-in for the real tables (nothing reaches a database), plus
the rules: new scenarios start switched off, nothing is written to the application, checks that
need data the agents cannot see say why, and the catalogue and the code cannot drift apart.
"""
import copy
import fnmatch
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone

import jwt

from agents.api.app import create_app
from agents.config import Settings
from agents.core.runtime import Runtime
from agents.db.app_feed import AppFeed
from agents.db.store import MemoryStore
from agents.db.supabase_repo import RestReader, SupabaseReadOnlyRepo
from agents.scenarios import coverage, extended, register
from agents.scenarios.extended import Env, answer_question

IST = timezone(timedelta(hours=5, minutes=30))
NOW = datetime(2026, 12, 8, 11, 0, tzinfo=IST)  # Tuesday
DAY = NOW.date()
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SECRET = "test-secret-for-agents-api-0123456789"


def _p(emp, first, active=True, flag="Employee", designation="Engineer", doj="2022-01-10"):
    return {"crc6f_employeeid": emp, "crc6f_firstname": first, "crc6f_lastname": "Test", "crc6f_email": f"{first.lower()}@t.local",
            "crc6f_activeflag": active, "crc6f_employeeflag": flag, "crc6f_designation": designation, "crc6f_doj": doj,
            "crc6f_faceauthrequired": first == "Lee", "crc6f_lastfacealertlevel": "missed" if first == "Lee" else ""}


def _l(n, first, level="L1", email=None, userid=None):
    return {"crc6f_userid": userid or f"USER-{n:03d}", "crc6f_username": email or f"{first.lower()}@t.local",
            "crc6f_accesslevel": level, "crc6f_user_status": "Active"}


def _att(emp, d, cin="09:00:00", cout="18:00:00", manual=False, status="P"):
    return {"crc6f_employeeid": emp, "crc6f_date": d, "crc6f_checkin": cin, "crc6f_checkout": cout, "crc6f_status": status,
            "crc6f_duration_intext": "9 hour(s) [MANUAL:P]" if manual else "9 hour(s)"}


def _lv(lid, emp, s, e, status="approved", approver=None, created="2026-11-20T10:00:00+05:30",
        updated="2026-11-20T10:00:00+05:30", ltype="Casual Leave"):
    return {"crc6f_leaveid": lid, "crc6f_employeeid": emp, "crc6f_startdate": s, "crc6f_enddate": e, "crc6f_status": status,
            "crc6f_leavetype": ltype, "crc6f_dayduration": "Full Day", "crc6f_approvedby": approver,
            "created_at": created, "updated_at": updated}


def _ts(emp, d, pid, tid, hrs, n=[0]):
    n[0] += 1
    return {"crc6f_hr_timesheetlogid": f"TL{n[0]}", "crc6f_employeeid": emp, "crc6f_workdate": d, "crc6f_projectid": pid,
            "crc6f_taskid": tid, "crc6f_taskname": tid, "crc6f_hoursworked": hrs}


def _working(back, count):
    out, d = [], DAY - timedelta(days=1)
    while len(out) < count:
        if d.weekday() != 6 and d.isoformat() not in ("2026-12-03",):
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out


def tables():
    t = {
        "crc6f_table12s": [_p("EMP001", "Asha", designation="Admin"), _p("EMP002", "Ravi"), _p("EMP003", "Mina", designation="Manager", doj="2020-12-12"),
                           _p("EMP004", "Gone", active=False), _p("EMP005", "Ivy", flag="Intern", designation="Intern"),
                           _p("EMP006", "Dev"), _p("EMP007", "Kim", designation="Intern"), _p("EMP008", "Lee"),
                           _p("EMP010", "Zoe", flag="Intern", designation="Intern")],
        "crc6f_hr_login_detailses": [_l(1, "Asha", "L3"), _l(2, "Ravi"), _l(3, "Mina", "L2"), _l(5, "Ivy"), _l(6, "Dev"),
                                     _l(7, "Kim"), _l(8, "Lee"), _l(10, "Zoe"),
                                     _l(50, "Old", email="old@t.local", userid="EMP050")],
        "crc6f_hierarchies": [{"crc6f_employeeid": e, "crc6f_managerid": "EMP003"} for e in ("EMP002", "EMP006", "EMP008", "EMP005")]
        + [{"crc6f_employeeid": "EMP010", "crc6f_managerid": "EMP060"}],
        "crc6f_hr_holidayses": [{"crc6f_date": "2026-12-03", "crc6f_holidayname": "Test Day"},
                                {"crc6f_date": "2026-12-25", "crc6f_holidayname": "Christmas"},
                                {"crc6f_date": "2026-12-25", "crc6f_holidayname": "Christmas again"}],
        "crc6f_hr_projectheaders": [
            {"crc6f_projectid": "P1", "crc6f_projectname": "Alpha", "crc6f_manager": "Mina Test", "crc6f_client": "Zen",
             "crc6f_enddate": "2027-03-31", "crc6f_projectstatus": "Active", "crc6f_estimationcost": 9000},
            {"crc6f_projectid": "P2", "crc6f_projectname": "Beta", "crc6f_manager": "Mina Test", "crc6f_client": "Acme",
             "crc6f_enddate": "2027-02-28", "crc6f_projectstatus": "Active", "crc6f_estimationcost": 1000},
            {"crc6f_projectid": "P3", "crc6f_projectname": "Gamma", "crc6f_manager": "Mina Test", "crc6f_client": "Zen",
             "crc6f_enddate": "2026-11-01", "crc6f_projectstatus": "Completed"},
            {"crc6f_projectid": "P4", "crc6f_projectname": "Delta", "crc6f_manager": "Mina Test", "crc6f_client": "Zen",
             "crc6f_startdate": "2026-12-05", "crc6f_enddate": "2027-06-30", "crc6f_projectstatus": "Active",
             "crc6f_projectdescription": "Build the login page.\nAdd password reset.\n- Write the API tests"}],
        "crc6f_hr_clients": [{"crc6f_clientid": "C1", "crc6f_clientname": "Zen", "crc6f_companyname": "Zen Ltd",
                              "crc6f_email": "z@zen.test", "crc6f_phone": "1"}],
        "crc6f_hr_projectcontributorses": [
            {"crc6f_projectid": "P1", "crc6f_employeeid": e, "crc6f_billingtype": "Billable", "crc6f_hourlyrate": 50}
            for e in ("EMP002", "EMP003", "EMP007", "EMP008")] + [
            {"crc6f_projectid": "P2", "crc6f_employeeid": "EMP006", "crc6f_billingtype": "Billable", "crc6f_hourlyrate": 100},
            {"crc6f_projectid": "P4", "crc6f_employeeid": "EMP006", "crc6f_billingtype": "Billable", "crc6f_hourlyrate": 100}],
        "crc6f_hr_taskdetailses": [
            {"crc6f_taskid": "T1", "crc6f_taskname": "Late thing", "crc6f_taskstatus": "In Progress", "crc6f_projectid": "P1",
             "crc6f_assignedto": "EMP002:Ravi Test, EMP003:Mina Test", "crc6f_duedate": "2026-12-01",
             "crc6f_phaseplan": "Open", "crc6f_development": "In Progress", "updated_at": "2026-11-01T10:00:00+00:00"},
            {"crc6f_taskid": "T3", "crc6f_taskname": "Outside job", "crc6f_taskstatus": "New", "crc6f_projectid": "P1",
             "crc6f_assignedto": "EMP006:Dev Test", "crc6f_duedate": "2026-12-20"},
            {"crc6f_taskid": "T9", "crc6f_taskname": "Done job", "crc6f_taskstatus": "Completed", "crc6f_projectid": "P2",
             "crc6f_assignedto": "EMP006:Dev Test", "updated_at": "2026-12-01T10:00:00+05:30"},
            {"crc6f_taskid": "T5", "crc6f_taskname": "Left open", "crc6f_taskstatus": "New", "crc6f_projectid": "P3",
             "crc6f_assignedto": "EMP008:Lee Test"},
            {"crc6f_taskid": "T6", "crc6f_taskname": "Orphan", "crc6f_taskstatus": "New", "crc6f_projectid": "P1",
             "crc6f_assignedto": "EMP050"}]
        + [{"crc6f_taskid": f"TK{i}", "crc6f_taskname": f"Kim task {i}", "crc6f_taskstatus": "New", "crc6f_projectid": "P1",
            "crc6f_assignedto": "EMP008:Lee Test", "crc6f_duedate": f"2026-12-{10 + i}", "crc6f_taskpriority": "High"}
           for i in range(3)],
        "crc6f_hr_timesheetlogs": [_ts("EMP006", "2026-12-03", "P2", "T9", 1.5), _ts("EMP006", "2026-12-04", "P2", "T9", 1.5),
                                   _ts("EMP008", DAY.isoformat(), "P1", "TK0", 2.0)]
        + [_ts("EMP006", d, "P2", "TX", 5.0) for d in _working(0, 8)],
        "crc6f_table14s": [
            _lv("L1", "EMP002", "2026-12-10", "2026-12-10"), _lv("L2", "EMP006", "2026-12-10", "2026-12-10"),
            _lv("L3", "EMP008", "2026-12-10", "2026-12-10"),
            _lv("L4", "EMP003", DAY.isoformat(), DAY.isoformat()),
            _lv("L5", "EMP008", "2026-12-14", "2026-12-15", status="pending"),
            _lv("L6", "EMP002", "2026-12-14", "2026-12-15"), _lv("L7", "EMP006", "2026-12-14", "2026-12-14"),
            _lv("L8", "EMP002", "2026-11-02", "2026-11-02"), _lv("L9", "EMP002", "2026-11-16", "2026-11-16"),
            _lv("L10", "EMP002", "2026-11-30", "2026-11-30", approver="EMP008", updated="2026-12-01T10:00:00+05:30"),
            _lv("L11", "EMP005", "2026-11-30", "2026-12-07"),
            _lv("L12", "EMP006", "2026-12-24", "2026-12-26"),
            _lv("L13", "EMP002", "2026-12-21", "2026-12-21", status="pending"),
            _lv("L14", "EMP001", "2026-12-10", "2026-12-10"), _lv("L15", "EMP010", "2026-12-10", "2026-12-10")],
        "crc6f_permissions": [{"crc6f_permission_code": "PR1", "crc6f_employeeid": "EMP006", "crc6f_date": "2026-12-09",
                               "crc6f_starttime": "15:00", "crc6f_endtime": "16:00", "crc6f_status": "pending"},
                              {"crc6f_permission_code": "PR2", "crc6f_employeeid": "EMP005", "crc6f_date": "2026-12-04",
                               "crc6f_starttime": "15:00", "crc6f_endtime": "16:00", "crc6f_status": "approved"}],
        "crc6f_compensatoryrequests": [{"crc6f_employeeid": "EMP002", "crc6f_workdate": "2026-12-06", "crc6f_status": "Pending"},
                                       {"crc6f_employeeid": "EMP008", "crc6f_workdate": "2026-11-15", "crc6f_status": "Approved",
                                        "crc6f_approvedon": "2026-11-16T10:00:00+05:30", "crc6f_credited": True}],
        "crc6f_hr_leavemangements": [{"crc6f_employeeid": e, "crc6f_cl": 3, "crc6f_sl": 3, "crc6f_compoff": 1 if e == "EMP008" else 0,
                                      "crc6f_leaveallocationtype": "Type 1"} for e in ("EMP002", "EMP003", "EMP005", "EMP006", "EMP008")],
        "crc6f_hr_assetdetailses": [{"crc6f_assetid": "A1", "crc6f_assetname": "Laptop", "crc6f_employeeid": "EMP002",
                                     "crc6f_assetstatus": "In Use", "crc6f_serialnumber": "S1"},
                                    {"crc6f_assetid": "A2", "crc6f_assetname": "Monitor", "crc6f_employeeid": "EMP050",
                                     "crc6f_assetstatus": "In Use"}],
        "crc6f_table13s": [_att("EMP006", "2026-12-07", "09:05:00", "23:59:00"), _att("EMP008", DAY.isoformat(), "09:00:00", None),
                           _att("EMP008", "2026-12-03", None, None, status="A")]
        + [_att("EMP008", d, manual=True) for d in _working(0, 12)[4:8]]
        + [_att("EMP002", d, "09:45:00", "18:30:00") for d in _working(0, 12)]
        + [{"crc6f_employeeid": "EMP002", "crc6f_attendanceid": "SUBMIT-EMP002-2026-11", "crc6f_date": "1826-11-01",
            "crc6f_duration_intext": "sub:pending|EMP002|2026-11|20261201100000"}],
        "crc6f_hr_loginactivitytbs": [],
        "role_permissions": [{"role_key": "L2", "permission_type": "application", "permission_key": "assets", "enabled": True}],
        "shift_presets": [{"id": 1, "name": "General", "shift_start": "09:00", "shift_end": "18:00", "work_week": "Mon-Sat",
                           "grace_minutes": 15, "tolerance_minutes": 15}],
        "crc6f_hr_interndetailses": [
            {"crc6f_internid": "I-5", "crc6f_employeeid": "EMP005", "crc6f_unpaidstart": "2026-06-01", "crc6f_unpaidend": "2026-08-31",
             "crc6f_paidtrainingstart": "2026-12-01", "crc6f_paidtrainingend": "2027-02-28",
             "crc6f_probationstart": "2026-09-01", "crc6f_probationend": "2026-12-20"},
            {"crc6f_internid": "I-10", "crc6f_employeeid": "EMP010", "crc6f_unpaidstart": "2026-09-01", "crc6f_unpaidend": "2026-12-01"},
            {"crc6f_internid": "I-99", "crc6f_employeeid": "EMP099"}],
    }
    return t


class Resp:
    def __init__(self, rows, status=200):
        self._rows, self.status_code = rows, status

    def json(self):
        return self._rows


class FakeSession:
    def __init__(self, t):
        self.t, self.asked = t, []

    def get(self, url, params=None, headers=None, timeout=None):
        table = url.rsplit("/", 1)[1]
        q = dict((k, v) for k, v in params if k in ("select", "limit", "offset"))
        self.asked.append(table)
        rows = list(self.t.get(table, []))
        for col, cond in params:
            if col in ("select", "limit", "offset", "order"):
                continue
            op, val = cond.split(".", 1)
            test = {"eq": lambda a: a == val, "gte": lambda a: a >= val, "lte": lambda a: a <= val,
                    "like": lambda a: fnmatch.fnmatchcase(a, val)}[op]
            rows = [r for r in rows if r.get(col) is not None and test(str(r.get(col)))]
        cols = q["select"].split(",")
        start = int(q["offset"])
        return Resp([{c: r.get(c) for c in cols} for r in rows][start:start + int(q["limit"])])


class FakeFeed:
    def __init__(self, data):
        self.data = data

    def get(self, name):
        return copy.deepcopy(self.data[name])


FEED = {
    "portal_events": [], "security_refusals": [],
    "timesheet_submissions": [
        {"employee_id": "EMP006", "date": "2026-11-23", "status": "pending", "submitted_at": "2026-11-28T10:00:00+05:30", "hours": 8},
        {"employee_id": "EMP002", "date": "2026-11-23", "status": "rejected", "decided_at": "2026-11-30T10:00:00+05:30"},
        {"employee_id": "EMP008", "date": DAY.isoformat(), "status": "pending", "submitted_at": NOW.isoformat()}],
    "running_timers": [{"employee_id": "EMP006", "start": (NOW - timedelta(hours=10)).isoformat()}],
    "timer_history": [{"employee_id": "EMP008", "start": "2026-12-07T09:00:00+05:30", "end": "2026-12-07T13:00:00+05:30"}],
    "backup_status": {"enabled": True, "frequency": "weekly", "last_backup_date": "2026-11-01", "last_backup_status": "failed",
                      "history": [{"at": "2026-12-07T23:00:00+05:30", "status": "success", "purged": 120}]},
    "auth_events": [{"event": "forced_logout", "employee_id": f"EMP00{i}", "at": (NOW - timedelta(hours=1)).isoformat()}
                    for i in range(1, 7)],
    "allocation_types": [{"type": "Type 1", "experience": 3, "cl": 6, "sl": 6, "total": 12}],
    "deleted_employees": [{"employee_id": "EMP050", "deleted_at": "2026-11-01"}],
}


def make(t=None, feed=None, now=NOW, locations=False, shadow=True):
    t = t if t is not None else tables()
    s = Settings()
    s.data_source, s.global_shadow, s.email_enabled, s.llm_enabled = "supabase", shadow, False, False
    s.socket_server_url, s.run_now, s.location_checks = "", True, locations
    s.jwt_secret, s.jwt_algorithm = SECRET, "HS256"
    session = FakeSession(t)
    repo = SupabaseReadOnlyRepo(RestReader("http://test.local", "k", session=session, ttl_seconds=0), IST)
    rt = Runtime(settings=s, repo=repo, store=MemoryStore(), clock=lambda: now, feed=feed)
    return rt, t, session


def run(rt, sid, now=NOW, **over):
    cfg = {**rt.scenario_settings(sid), **over}
    rt.repo.invalidate()
    spec = rt.supervisor.scenarios[sid].spec
    return spec["fn"](Env(rt.supervisor, now.date(), now), cfg)


def text(cases):
    return json.dumps([c["context"] for c in cases], default=str)


class SwitchedOffTest(unittest.TestCase):
    def test_every_new_scenario_starts_switched_off(self):
        rt, _, _ = make(feed=FakeFeed(FEED))
        states = rt.store.scenarios()
        for spec in coverage.COVERAGE:
            want = spec["id"] == "S9"
            self.assertEqual(bool(states[spec["id"]]["enabled"]), want, spec["id"])
        # K15 is registered with the older checks but now runs through the feed: it starts off too (12 report, section 3)
        self.assertFalse(states["K15"]["enabled"], "K15 starts switched off even when the feed is configured")

    def test_a_full_cycle_with_everything_switched_on_is_clean_and_writes_nothing(self):
        rt, _, session = make(feed=FakeFeed(FEED), locations=True)
        for spec in coverage.COVERAGE:
            rt.store.upsert_scenario(spec["id"], spec["name"], True, False, rt.scenario_settings(spec["id"]), "test")
        summary = rt.tick_once()
        self.assertEqual(summary["errors"], 0, rt.supervisor.last_error)
        self.assertEqual({n["status"] for n in rt.store.recent_notifications(5000)}, {"suppressed"})
        self.assertFalse(hasattr(session, "post") or hasattr(session, "patch") or hasattr(session, "delete"))
        self.assertFalse(hasattr(AppFeed, "post"))

    def test_checks_that_need_the_feed_say_why_until_it_is_configured(self):
        rt, _, _ = make()
        for sid in ("H9", "H10", "H11", "G2", "F8", "K15"):
            self.assertIn("AGENTS_APP_FEED_URL", rt.supervisor.scenarios[sid].unavailable, sid)
        self.assertIn("AGENTS_LOCATION_CHECKS", rt.supervisor.scenarios["A10"].unavailable)
        rt2, _, _ = make(feed=FakeFeed(FEED), locations=True)
        for sid in ("H9", "K15", "A10"):
            self.assertIsNone(rt2.supervisor.scenarios[sid].unavailable, sid)
        self.assertIsNone(rt2.supervisor.scenarios["A13"].unavailable, "attendance markers are in the database")

    def test_every_check_runs_on_its_own(self):
        rt, _, _ = make(feed=FakeFeed(FEED), locations=True)
        for spec in coverage.COVERAGE:
            for c in run(rt, spec["id"]):
                self.assertTrue(c["key"] and c["context"]["title"], spec["id"])


class Phase1Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rt, _, _ = make(feed=FakeFeed(FEED))

    def has(self, sid, needle, **over):
        cases = run(self.rt, sid, **over)
        self.assertIn(needle, text(cases), f"{sid}: {text(cases)[:400]}")
        return cases

    def test_s4_shift_short_after_leave(self):
        self.has("S4", "10 Dec 2026 09:00-18:00: 3 of 8 available")

    def test_a7_auto_checkout_asks_the_employee(self):
        c = self.has("A7", "closed automatically")
        self.assertEqual(c[0]["employee_id"], "EMP006")

    def test_a15_hand_corrections_counted(self):
        self.has("A15", "Lee Test: 4")

    def test_s2_consistent_late_arrival(self):
        self.has("S2", "45 min after")

    def test_k9_time_after_done(self):
        self.has("K9", "3 hours logged on 'T9 Done job'")

    def test_c1_cost_near_estimate(self):
        self.has("C1", "Beta: labour cost at")

    def test_c6_client_over_plan(self):
        self.has("C6", "Acme")

    def test_p13_suggests_a_free_contributor(self):
        c = self.has("P13", "Kim Test (0 open)")
        self.assertNotIn("Lee Test", text(c), "away that week")
        self.assertIn("draft", c[0]["context"])

    def test_v7_context_before_approving_leave(self):
        c = self.has("V7", "Before you decide: Lee Test")
        self.assertIn("Ravi Test", text(c), "team away then")

    def test_v9_better_dates(self):
        self.has("V9", "clashes less")

    def test_v10_short_leaves_next_to_sundays(self):
        c = self.has("V10", "Ravi Test: 4 short leaves")
        self.assertNotIn("21 Dec", text(c), "a pending request is not counted against anyone")

    def test_v11_welcome_back(self):
        c = self.has("V11", "Welcome back")
        self.assertEqual(c[0]["employee_id"], "EMP005")

    def test_o1_off_until_validity_entered(self):
        self.assertEqual(run(self.rt, "O1"), [])
        self.has("O1", "expires", valid_days=30)

    def test_r3_manager_away_with_requests(self):
        self.has("R3", "Mina Test is on leave")

    def test_q4_context_cards(self):
        self.has("Q4", "comp-off claim")
        self.has("Q4", "permission")

    def test_d3_and_d6_run_on_the_agents_records(self):
        self.assertIsInstance(run(self.rt, "D3"), list)
        self.assertIsInstance(run(self.rt, "D6"), list)


class SnapshotTest(unittest.TestCase):
    def test_p16_end_date_moved_twice(self):
        rt, t, _ = make()
        for i, end in enumerate(("2027-01-31", "2027-02-28", "2027-03-31")):
            t["crc6f_hr_projectheaders"][1]["crc6f_enddate"] = end
            got = run(rt, "P16", now=NOW + timedelta(days=i))
        self.assertIn("end date moved 2 times", text(got))

    def test_r6_and_g5_see_what_changed_not_who(self):
        rt, t, _ = make(feed=FakeFeed(FEED))
        self.assertEqual(run(rt, "R6"), [], "first day: nothing to compare with")
        run(rt, "G5")
        t["role_permissions"][0]["enabled"] = False
        t["shift_presets"][0]["grace_minutes"] = 30
        t["crc6f_hr_leavemangements"][2]["crc6f_compoff"] = 5
        t["crc6f_table12s"][7]["crc6f_faceauthrequired"] = False
        nxt = NOW + timedelta(days=1)
        self.assertIn("L2 application assets: off", text(run(rt, "R6", now=nxt)))
        g5 = text(run(rt, "G5", now=nxt))
        self.assertIn("grace 30", g5)
        self.assertIn("Comp-off balance of Ivy Test: 0 -> 5", g5)
        self.assertIn("FaceAuth for Lee Test: OFF", g5)

    def test_g4_bulk_delete_and_purge(self):
        rt, t, _ = make(feed=FakeFeed(FEED))
        self.assertIn("120 old row(s) removed", text(run(rt, "G4")), "last night's backup purge")
        del t["crc6f_table12s"][5:8]
        got = text(run(rt, "G4", now=NOW + timedelta(days=1)))
        self.assertIn("employees: 9 -> 6", got)
        self.assertNotIn("removed", got, "an old purge is not reported again")

    def test_p7_phase_stuck_and_f3_face_missed(self):
        rt, _, _ = make()
        for i in range(12, 0, -1):
            d = DAY - timedelta(days=i)
            rt.snapshots.record("task_phases", d, {"T1": {"plan": "open", "development": "in progress"}})
            rt.snapshots.record("face_alerts", d, {"EMP008": "missed" if i < 4 else ""})
        self.assertIn("development in progress for 12+ days", text(run(rt, "P7")))
        self.assertIn("Lee Test: face verification missed on 4 day(s)", text(run(rt, "F3")))

    def test_v14_leave_reset_not_run(self):
        rt, t, _ = make()
        june, july = datetime(2027, 6, 30, 23, 30, tzinfo=IST), datetime(2027, 7, 2, 23, 30, tzinfo=IST)
        self.assertEqual(run(rt, "V14", now=june), [], "only checked in the first week of July")
        got = run(rt, "V14", now=july)
        self.assertIn("may not have run", text(got))
        rt2, t2, _ = make()
        run(rt2, "V14", now=june)
        for b in t2["crc6f_hr_leavemangements"]:
            b["crc6f_cl"] = 6
        self.assertEqual(run(rt2, "V14", now=july), [], "balances changed: the reset ran")

    def test_snapshots_live_in_the_agents_store_only(self):
        rt, _, _ = make()
        run(rt, "P16")
        self.assertTrue(rt.store.get_policy("snapshot.project_end_dates"))


class Phase3Test(unittest.TestCase):
    def test_p8_phase_out_of_order(self):
        rt, _, _ = make()
        self.assertIn("development started, plan still open", text(run(rt, "P8")))

    def test_locations_are_off_by_default_and_coarse_when_on(self):
        t = tables()
        hist = [{"crc6f_employeeid": "EMP002", "crc6f_date": d, "crc6f_checkin_timestamp": int(datetime.fromisoformat(d + "T09:30:00+05:30").timestamp()),
                 "crc6f_checkinlocation": "13.0827, 80.2707"} for d in _working(0, 12)]
        hist.append({"crc6f_employeeid": "EMP002", "crc6f_date": DAY.isoformat(),
                     "crc6f_checkin_timestamp": int(datetime(2026, 12, 8, 3, 0, tzinfo=IST).timestamp()),
                     "crc6f_checkinlocation": "28.6139, 77.2090"})
        t["crc6f_hr_loginactivitytbs"] = hist
        off, _, _ = make(t=t)
        self.assertEqual(run(off, "A10") + run(off, "F7"), [])
        on, _, _ = make(t=t, locations=True)
        a10 = text(run(on, "A10"))
        self.assertIn("unusual place", a10)
        self.assertIn("28.6,77.2", a10, "rounded to about 10 km")
        self.assertNotIn("28.6139", a10)
        self.assertIn("started a session at 03:00", text(run(on, "F7")))


class FeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rt, _, _ = make(feed=FakeFeed(FEED))

    def test_h9_waiting_and_escalated(self):
        c = run(self.rt, "H9")
        self.assertEqual([x["employee_id"] for x in c], ["EMP006"])
        self.assertTrue(c[0]["escalate"])

    def test_h10_rejected_not_resubmitted(self):
        self.assertEqual([x["employee_id"] for x in run(self.rt, "H10")], ["EMP002"])

    def test_a13_month_not_submitted_and_a13b_waiting(self):
        c = run(self.rt, "A13")
        who = {x["employee_id"] for x in c}
        self.assertIn("EMP006", who)
        self.assertNotIn("EMP002", who, "EMP002 submitted November")
        self.assertIn("Ravi Test: 2026-11", text(run(self.rt, "A13B")))

    def test_h11_prefill_from_timer_history(self):
        c = run(self.rt, "H11")
        self.assertIn("timer 4.0h, logged 0h", c[0]["context"]["draft"])

    def test_g2_backup_failed(self):
        self.assertIn("failed", text(run(self.rt, "G2")))

    def test_k15_works_through_the_feed(self):
        self.assertIn("timer is still running", text(run(self.rt, "K15", now=NOW.replace(hour=19))))

    def test_f8_many_forced_signouts(self):
        self.assertIn("6 forced sign-out", text(run(self.rt, "F8")))

    def test_ts05_counts_the_real_submit_when_the_feed_is_on(self):
        start = DAY - timedelta(days=DAY.weekday())
        missing = self.rt.router.agents["timesheet"].unsubmitted(start, DAY, 1.0, ["EMP006", "EMP008"])
        self.assertEqual([m["employee_id"] for m in missing], ["EMP006"], "EMP008 submitted this week")
        plain, _, _ = make()
        by_hours = plain.router.agents["timesheet"].unsubmitted(start, DAY, 1.0, ["EMP006", "EMP008"])
        self.assertEqual(by_hours, [], "without the feed hours count as submitted (the old TS-05 behaviour)")


class DraftTest(unittest.TestCase):
    def test_drafts_are_prepared_text_for_the_person(self):
        rt, _, _ = make()
        k14 = run(rt, "K14", now=NOW.replace(hour=17, minute=30))
        self.assertIn("- TK0: 2h", k14[0]["context"]["draft"])
        k13 = run(rt, "K13")
        self.assertEqual(k13[0]["employee_id"], "EMP008")
        self.assertIn("1. TK0 Kim task 0", k13[0]["context"]["draft"])
        self.assertIn("unusual", text(run(rt, "H12")))
        p15 = run(rt, "P15")
        self.assertIn("2. Add password reset.", p15[0]["context"]["draft"])
        self.assertIn("3. Write the API tests", p15[0]["context"]["draft"])
        self.assertEqual(run(rt, "C5"), [], "only in the first days of a month")
        self.assertIn("Acme: November summary", text(run(rt, "C5", now=datetime(2026, 12, 2, 10, tzinfo=IST))))


class InternTest(unittest.TestCase):
    def test_a_moved_end_date_is_told_again_while_the_old_case_is_open(self):
        t = tables()
        row = {"crc6f_internid": "I-10", "crc6f_employeeid": "EMP010", "crc6f_unpaidstart": "2026-12-01"}
        t["crc6f_hr_interndetailses"] = [row]
        rt, _, _ = make(t)
        new = []
        for days in (1, 1, 2, 2):
            row["crc6f_unpaidend"] = (NOW.date() + timedelta(days=days)).isoformat()
            rt.supervisor.last_runs.pop("I1", None)
            rt.repo.invalidate()
            new.append(rt.supervisor.scenarios["I1"].detect(rt.supervisor, NOW.replace(hour=12), NOW.date(), rt.scenario_settings("I1")))
        self.assertEqual(new, [1, 0, 1, 0])

    @classmethod
    def setUpClass(cls):
        cls.rt, _, _ = make()

    def test_i1_to_i5(self):
        self.assertIn("probation ends 20 Dec 2026", text(run(self.rt, "I1")))
        i2 = run(self.rt, "I2")
        self.assertIn("Zoe Test: unpaid internship ended", text(i2))
        self.assertTrue(i2[0]["ask_who"], "HR is asked")
        self.assertIn("paid internship has no salary", text(run(self.rt, "I3")))
        self.assertIn("Probation review: Ivy Test", run(self.rt, "I4")[0]["context"]["draft"])
        i5 = text(run(self.rt, "I5"))
        self.assertIn("EMP099, which does not exist", i5)
        self.assertIn("Kim Test: designation 'Intern' but flag 'Employee'", i5)


class GapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rt, _, _ = make()

    def test_removal_consequences(self):
        e4 = text(run(self.rt, "E4"))
        for needle in ("EMP050: login still active", "EMP050: open task 'T6 Orphan'", "EMP050: holds A2"):
            self.assertIn(needle, e4)
        self.assertIn("Gamma is completed with 1 open task", text(run(self.rt, "T1")))
        self.assertIn("Outside job: Dev Test", text(run(self.rt, "T2")))
        self.assertIn("Beta: client 'Acme'", text(run(self.rt, "C7")))

    def test_rules_that_disagree(self):
        self.assertIn("decided by Lee Test, manager is Mina Test", text(run(self.rt, "L1")))
        self.assertIn("includes Christmas", text(run(self.rt, "L2")))
        self.assertIn("Lee Test 03 Dec 2026: absent, but Test Day", text(run(self.rt, "L3")))
        self.assertIn("permission on a full leave day", text(run(self.rt, "M6")))
        self.assertIn("entered 2 times", text(run(self.rt, "O7")))
        self.assertIn("Mina Test: 6 year(s)", text(run(self.rt, "E5")))
        self.assertIn("Laptop", text(run(self.rt, "S7")))

    def test_k7_named_blocker_is_told_without_the_note(self):
        rt, _, _ = make(shadow=False)
        rt.store.upsert_scenario("K6", "K6", True, False, rt.scenario_settings("K6"), "test")
        rt.tick_once()
        wf = next(w for w in rt.store.list_workflows(limit=500) if w["scenario_id"] == "K6" and w["employee_id"] == "EMP002")
        bad = answer_question(rt, wf["workflow_id"], {"employee_id": "EMP002", "level": "L1"}, "blocked", "private", "EMP004")
        self.assertTrue(bad["ok"])
        self.assertIsNone(rt.store.get_workflow(wf["workflow_id"])["context"]["answer"]["about"], "inactive: ignored")
        rt.store.update_workflow(wf["workflow_id"], state="ASKED", status="open")
        answer_question(rt, wf["workflow_id"], {"employee_id": "EMP002", "level": "L1"}, "blocked", "private note", "EMP008")
        got = run(rt, "K7")
        self.assertEqual([c["employee_id"] for c in got], ["EMP008"])
        self.assertNotIn("private note", text(got))


class RegisterTest(unittest.TestCase):
    def test_catalogue_and_code_cannot_drift(self):
        rt, _, _ = make(feed=FakeFeed(FEED))
        reg = register.build(rt)
        self.assertGreater(reg["catalogue_rows"], 160)
        ids = {e["id"] for e in reg["entries"]}
        built = [e for e in reg["entries"] if e["status_word"] == "built"]
        for e in built:
            self.assertTrue(any(c["in_code"] for c in e["code"]) or e["runs_in"] in ("browser", "api"),
                            f"{e['id']} is marked Built in the catalogue but no scenario in code: {e['code_ids']}")
        for spec in extended.all_specs():
            self.assertIn(spec["id"], ids, f"{spec['id']} runs in code but is not in 04_SCENARIO_CATALOG.md")
        self.assertEqual(reg["code_only"], [], "every scenario in code has a catalogue row")
        for e in reg["entries"]:
            if e["id"] in {s["id"] for s in coverage.COVERAGE} and e["code"] and e["code"][0]["in_code"]:
                self.assertIn(e["status_word"], ("built", "part"), f"{e['id']} is built; the catalogue says {e['status']}")

    def test_every_plan_item_is_built_or_explained(self):
        plan = ("S4 K9 C1 C6 V7 V9 V10 V11 A7 A15 O1 R3 Q4 D3 D6 S2 P13 P16 P7 R6 G5 G4 F3 P8 A10 F7 H9 H10 A13 H11 G2 "
                "K14 C5 H12 P15 K13 I1 I2 I3 I4 I5 E4 E5 K7 S7 S9").split()
        code = {s["id"] for s in extended.all_specs()}
        for sid in plan:
            self.assertIn(sid, code, sid)
        for sid in ("A14", "S8", "E6", "E3"):
            self.assertIn(sid, coverage.BLOCKED)


class KnowledgeTest(unittest.TestCase):
    POLICY = ("# Leave policy\n\nNotice period: employees must give 30 days notice before resigning.\n\n"
              "## Comp-off\n\nUnused comp-off can be carried for 60 days, after which it lapses.\n\n"
              "## Holidays\n\nThe holiday list is published each November.")

    def setUp(self):
        self.rt, _, _ = make()
        self.client = create_app(self.rt).test_client()

    def h(self, emp, level="L1", admin=False):
        return {"Authorization": "Bearer " + jwt.encode({"employee_id": emp, "access_level": level, "is_admin": admin},
                                                        SECRET, algorithm="HS256")}

    def ask(self, q, emp="EMP002"):
        return self.client.post("/agents-api/me/policy-answer", json={"question": q}, headers=self.h(emp)).get_json()["data"]

    def test_policy_answers_quote_the_source_and_never_guess(self):
        self.assertFalse(self.ask("what is the notice period?")["found"])
        self.assertEqual(self.client.post("/agents-api/knowledge/documents", json={"name": "HR policy", "text": self.POLICY},
                                          headers=self.h("EMP002")).status_code, 403)
        r = self.client.post("/agents-api/knowledge/documents", json={"name": "HR policy", "text": self.POLICY,
                                                                      "effective": "2026-04-01"}, headers=self.h("EMP003", "L2"))
        self.assertEqual(r.status_code, 200)
        a = self.ask("What is the notice period?")
        self.assertTrue(a["found"])
        self.assertIn("30 days notice", a["answer"])
        self.assertIn("HR policy (effective 2026-04-01)", a["sources"][0]["source"])
        self.assertIn("60 days", self.ask("how long can I carry comp-off?")["answer"])
        self.assertFalse(self.ask("what is the cafeteria menu today")["found"])
        doc_id = r.get_json()["data"]["id"]
        self.client.post(f"/agents-api/knowledge/documents/{doc_id}/retire", headers=self.h("EMP003", "L2"))
        self.assertFalse(self.ask("What is the notice period?")["found"])

    def test_headings_without_blank_lines_still_split_sections(self):
        from agents.knowledge.policy_kb import split_passages

        parts = split_passages("# Notice period\nEmployees must give 30 days notice.\n# Comp-off\nCarried for 60 days.\r\n"
                               "## Holidays\r\nPublished each November.")
        self.assertEqual(len(parts), 3, parts)
        self.assertTrue(parts[1].startswith("# Comp-off") and "60 days" in parts[1] and "30 days" not in parts[1])
        self.assertEqual(split_passages("Line one\nline two"), ["Line one\nline two"], "no headings: one passage")

    def test_letters_are_drafts_for_hr_only(self):
        self.assertEqual(self.client.post("/agents-api/drafts/letter", json={"kind": "experience", "employee_id": "EMP002"},
                                          headers=self.h("EMP002")).status_code, 403)
        d = self.client.post("/agents-api/drafts/letter", json={"kind": "experience", "employee_id": "EMP002",
                                                                "fields": {"last_day": "31 December 2026"}},
                             headers=self.h("EMP003", "L2")).get_json()["data"]
        self.assertIn("Ravi Test (EMP002)", d["draft"])
        self.assertIn("31 December 2026", d["draft"])
        # no fields, or fields that are not an object, still give a draft (no server error)
        for fields in (None, [], "x"):
            r = self.client.post("/agents-api/drafts/letter", json={"kind": "relieving", "employee_id": "EMP002", "fields": fields},
                                 headers=self.h("EMP003", "L2"))
            self.assertEqual(r.status_code, 200, fields)
            self.assertIn("[last working day]", r.get_json()["data"]["draft"])
        r = self.client.post("/agents-api/drafts/letter", json={"kind": "leave_decision", "employee_id": "EMP002",
                                                                "fields": {"decision": "rejected", "reason": "Peak release week"}},
                             headers=self.h("EMP003", "L2")).get_json()["data"]
        self.assertIn("has been rejected. Reason: Peak release week", r["draft"])
        self.assertEqual(self.client.post("/agents-api/drafts/letter", json={"kind": "nope", "employee_id": "EMP002"},
                                          headers=self.h("EMP003", "L2")).status_code, 400)

    def test_asset_fault_reaches_admins_and_register_is_served(self):
        bad = self.client.post("/agents-api/me/asset-fault", json={"asset_id": "A2", "problem": "broken"}, headers=self.h("EMP002"))
        self.assertEqual(bad.status_code, 404, "not your asset")
        r = self.client.post("/agents-api/me/asset-fault", json={"asset_id": "A1", "problem": "broken"}, headers=self.h("EMP002"))
        self.assertTrue(r.get_json()["data"]["reported"])
        self.rt.tick_once()
        notes = [n for n in self.rt.store.recent_notifications(500) if (n.get("workflow_id") or "").startswith("WF-S9-")]
        self.assertTrue(notes and notes[0]["recipient_id"] == "EMP001")
        reg = self.client.get("/agents-api/ops/register", headers=self.h("EMP003", "L2")).get_json()["data"]
        self.assertTrue(any(e["id"] == "H9" for e in reg["entries"]))


class BackendFeedTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="feed-")
        spec = importlib.util.spec_from_file_location("agents_feed_under_test", os.path.join(ROOT, "backend", "agents_feed.py"))
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        files = {k: os.path.join(self.dir, os.path.basename(v)) for k, v in self.mod.FILES.items()}
        self.mod.FILES.update(files)
        with open(files["timesheet_entries"], "w") as f:
            json.dump([{"id": "TS-1", "employee_id": "emp006", "date": "2026-11-23", "status": "Pending",
                        "description": "secret detail", "submitted_at": "2026-11-28T10:00:00"}], f)
        with open(files["time_entries"], "w") as f:
            json.dump([{"id": "TE-1", "user_id": "EMP006", "start": "2026-12-08T03:00:00+00:00"},
                       {"id": "TE-2", "user_id": "EMP006", "start": "2026-12-07T03:00:00+00:00", "end": "2026-12-07T05:00:00+00:00"}], f)
        with open(files["auth_events"], "w") as f:
            json.dump([{"event_type": "forced_logout", "employee_id": "EMP002", "ip_address": "10.0.0.1",
                        "user_agent": "x", "occurred_at_utc": "2026-12-08T05:00:00+00:00"}], f)
        from flask import Flask

        app = Flask(__name__)
        app.register_blueprint(self.mod.bp_agents_feed)
        self.client = app.test_client()
        self.old = os.environ.get("AGENTS_FEED_TOKEN")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)
        if self.old is None:
            os.environ.pop("AGENTS_FEED_TOKEN", None)
        else:
            os.environ["AGENTS_FEED_TOKEN"] = self.old

    def test_off_without_a_token_and_get_only(self):
        os.environ.pop("AGENTS_FEED_TOKEN", None)
        self.assertEqual(self.client.get("/api/agents-feed/running_timers").status_code, 404)
        os.environ["AGENTS_FEED_TOKEN"] = "t0ken"
        self.assertEqual(self.client.get("/api/agents-feed/running_timers", headers={"X-Agents-Feed-Token": "wrong"}).status_code, 404)
        ok = self.client.get("/api/agents-feed/running_timers", headers={"X-Agents-Feed-Token": "t0ken"}).get_json()
        self.assertEqual([r["id"] for r in ok["data"]], ["TE-1"], "running timers only")
        self.assertEqual(self.client.post("/api/agents-feed/running_timers", headers={"X-Agents-Feed-Token": "t0ken"}).status_code, 405)
        self.assertEqual(self.client.get("/api/agents-feed/passwords", headers={"X-Agents-Feed-Token": "t0ken"}).status_code, 404)

    def test_feeds_carry_only_the_fields_a_check_needs(self):
        os.environ["AGENTS_FEED_TOKEN"] = "t0ken"
        h = {"X-Agents-Feed-Token": "t0ken"}
        sub = self.client.get("/api/agents-feed/timesheet_submissions", headers=h).get_json()["data"][0]
        self.assertEqual((sub["employee_id"], sub["status"]), ("EMP006", "pending"))
        self.assertNotIn("description", sub)
        ev = self.client.get("/api/agents-feed/auth_events", headers=h).get_json()["data"][0]
        self.assertNotIn("ip_address", ev)
        self.assertNotIn("user_agent", ev)
        self.assertEqual(self.client.get("/api/agents-feed/backup_status", headers=h).get_json()["data"]["history"], [])


if __name__ == "__main__":
    unittest.main()
