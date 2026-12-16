"""Synthetic organisation used when AGENTS_DATA_SOURCE=demo.

Every time is relative to when the service started, so the Operations Room
shows realistic activity within minutes: some people are late, some are on
leave, one is on a permission, one forgot to check out, and a few check in
late while the agents are chasing them.
"""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta, tzinfo
from typing import Any, Dict, List, Optional

from ..domain.shift import ShiftBook


def _hhmm(dt: datetime) -> str:
    return f"{dt.hour:02d}:{dt.minute:02d}"


PEOPLE = [
    # id, first, last, department, designation, level
    ("EMP001", "Bala", "T", "Management", "Director", "L3"),
    ("EMP002", "Priya", "Raman", "HR", "HR Manager", "L2"),
    ("EMP003", "Karthik", "S", "Engineering", "Team Lead", "L4"),
    ("EMP004", "Divya", "M", "Design", "Team Lead", "L4"),
    ("EMP010", "Naveen", "K", "Engineering", "Developer", "L1"),
    ("EMP011", "Sneha", "R", "Engineering", "Developer", "L1"),
    ("EMP012", "Rahul", "V", "Engineering", "QA Engineer", "L1"),
    ("EMP013", "Meera", "J", "Design", "UI Designer", "L1"),
    ("EMP014", "Vikram", "P", "Engineering", "Developer", "L1"),
    ("EMP015", "Arjun", "D", "Engineering", "Developer", "L1"),
    ("EMP016", "Kavya", "N", "Design", "Illustrator", "L1"),
    ("EMP017", "Suresh", "B", "Engineering", "DevOps", "L1"),
    ("EMP018", "Anitha", "G", "HR", "HR Executive", "L1"),
    ("EMP019", "Farhan", "A", "Engineering", "Developer", "L1"),
    ("EMP020", "Lakshmi", "S", "Design", "Developer", "L1"),
]

MANAGERS = {
    "EMP010": ["EMP003"], "EMP011": ["EMP003"], "EMP012": ["EMP003"], "EMP014": ["EMP003"],
    "EMP015": ["EMP003"], "EMP017": ["EMP003"], "EMP019": ["EMP003"],
    "EMP013": ["EMP004"], "EMP016": ["EMP004"], "EMP020": ["EMP004"],
    "EMP003": ["EMP002"], "EMP004": ["EMP002"], "EMP018": ["EMP002"], "EMP002": ["EMP001"],
}


class DemoReadOnlyRepo:
    def __init__(self, tz: tzinfo, now: Optional[datetime] = None, clock=None):
        self.tz = tz
        self._clock = clock or (lambda: datetime.now(tz))
        self._lock = threading.RLock()
        self.t0 = (now or datetime.now(tz)).astimezone(tz).replace(second=0, microsecond=0)
        self.today = self.t0.date()
        self._build()

    # ---------------------------------------------------------------- world
    def _build(self):
        t0 = self.t0
        day_start = datetime.combine(self.today, datetime.min.time(), self.tz)
        day_end = day_start + timedelta(hours=23, minutes=59)

        def clamp(dt):
            return min(max(dt, day_start), day_end)

        def shift(start: datetime, hours: float = 9):
            s = clamp(start)
            e = clamp(s + timedelta(hours=hours))
            if e <= s:
                s = clamp(e - timedelta(hours=2))
            return {"shift_start": _hhmm(s), "shift_end": _hhmm(e), "grace_minutes": 15,
                    "tolerance_minutes": 15, "work_week": "all"}

        # shift start offsets (minutes relative to t0). Grace is 15 min, so an
        # offset of -16 means "grace ran out one minute ago".
        offsets = {
            "EMP001": -180, "EMP002": -180, "EMP003": -180, "EMP004": -180, "EMP018": -180,
            "EMP010": -120, "EMP011": -120, "EMP012": -120,
            "EMP015": -16,   # ATT-01: no check-in, no leave -> remind/escalate
            "EMP016": -17,   # approved full-day leave -> explained
            "EMP019": -16,   # pending leave today -> approver nudged
            "EMP014": -17,   # permission covers shift start -> deferred
            "EMP020": -16,   # half-day leave -> deferred to mid-shift
            "EMP013": -14,   # crosses grace in ~1 min, checks in late at +3
            "EMP017": -560,  # shift ended ~20 min ago, still checked in -> ATT-02
        }
        self.shift_rows = []
        for emp, *_ in PEOPLE:
            off = offsets.get(emp, -60)
            row = shift(t0 + timedelta(minutes=off), hours=9)
            row["employee_id"] = emp
            self.shift_rows.append(row)

        # attendance at t0
        self.attendance: Dict[str, Dict[str, Any]] = {}
        for emp in ("EMP001", "EMP002", "EMP003", "EMP004", "EMP018", "EMP010", "EMP011", "EMP012"):
            cin = t0 - timedelta(minutes=170 if emp < "EMP010" else 115)
            self.attendance[emp] = {"checkin_at": cin, "checkout_at": None, "status": None, "active": True}
        # EMP017 checked in long ago and never checked out
        self.attendance["EMP017"] = {"checkin_at": t0 - timedelta(minutes=555), "checkout_at": None, "status": None, "active": True}
        # EMP012 went on a permission that ended 16 min ago and has not come back
        self.attendance["EMP012"] = {"checkin_at": t0 - timedelta(minutes=115), "checkout_at": t0 - timedelta(minutes=75),
                                     "status": None, "active": False}

        # scheduled future check-ins (minutes after t0) -> agents see them appear
        self.scheduled_checkins = {"EMP013": 3, "EMP015": 7}

        self.leaves = [
            {"leave_id": "LV-DEMO-1", "employee_id": "EMP016", "leave_type": "Casual Leave", "start_date": self.today,
             "end_date": self.today, "total_days": 1.0, "day_duration": "Full Day", "status": "approved", "reason": "Family function"},
            {"leave_id": "LV-DEMO-2", "employee_id": "EMP019", "leave_type": "Sick Leave", "start_date": self.today,
             "end_date": self.today, "total_days": 1.0, "day_duration": "Full Day", "status": "pending", "reason": "Fever"},
            {"leave_id": "LV-DEMO-3", "employee_id": "EMP020", "leave_type": "Casual Leave", "start_date": self.today,
             "end_date": self.today, "total_days": 0.5, "day_duration": "Half Day", "status": "approved", "reason": "Bank work"},
            {"leave_id": "LV-DEMO-4", "employee_id": "EMP011", "leave_type": "Casual Leave",
             "start_date": self.today + timedelta(days=1), "end_date": self.today + timedelta(days=2), "total_days": 2.0,
             "day_duration": "Full Day", "status": "pending", "reason": "Travel"},
        ]
        perm_start = t0 - timedelta(minutes=30)
        self.permissions = [
            {"code": "PRM-DEMO-1", "employee_id": "EMP014", "date": self.today, "start_time": _hhmm(perm_start),
             "end_time": _hhmm(t0 + timedelta(minutes=4)), "status": "approved", "reason": "Hospital visit"},
            {"code": "PRM-DEMO-2", "employee_id": "EMP012", "date": self.today,
             "start_time": _hhmm(t0 - timedelta(minutes=75)), "end_time": _hhmm(t0 - timedelta(minutes=16)),
             "status": "approved", "reason": "Personal errand"},
        ]
        self.tasks = {
            "EMP011": [{"task_id": "TSK-204", "name": "Payroll export API", "due_date": self.today + timedelta(days=1),
                        "priority": "high", "project_id": "PRJ-HRMS"},
                       {"task_id": "TSK-219", "name": "Leave calendar fixes", "due_date": self.today + timedelta(days=2),
                        "priority": "medium", "project_id": "PRJ-HRMS"}],
        }
        self.hours = {"EMP001": 2.5, "EMP003": 3.0, "EMP010": 1.5, "EMP017": 4.0}
        self._build_history()

    # -------------------------------------------------------------- history
    def _build_history(self):
        """Eight weeks of synthetic past, shaped so the pattern scenarios and the
        learning loop have something real to find:
          * EMP010 arrives 14-24 min after shift start almost every day (ATT-03, learned grace)
          * EMP014 logged far fewer hours than attended yesterday (TS-06)
          * EMP015 / EMP019 logged nothing this week (TS-05)
          * EMP010 + EMP014 both have approved leave next week (LEV-02)
          * EMP011's pending 2-day leave exceeds a 1-day CL balance (LEV-03)
          * EMP018 had two rejected leaves this quarter (LEV-04)
        """
        import random

        today, tz = self.today, self.tz
        book = ShiftBook(self.shift_rows, [])
        self.history_days = 56
        self.att_history: List[Dict[str, Any]] = []
        self.ts_history: Dict[str, Dict[str, float]] = {}
        for n in range(self.history_days, 0, -1):
            d = today - timedelta(days=n)
            for emp, *_ in PEOPLE:
                rng = random.Random(f"{emp}-{d.isoformat()}")
                shift = book.for_employee(emp)
                if emp == "EMP010":
                    delay = rng.uniform(14, 24)
                else:
                    delay = rng.uniform(-10, 8)
                cin = shift.start_at(d, tz) + timedelta(minutes=round(delay))
                cout = cin + timedelta(hours=9) + timedelta(minutes=round(rng.uniform(0, 25)))
                self.att_history.append({"employee_id": emp, "date": d, "checkin_at": cin, "checkout_at": cout, "status": "P"})
                hours = round((cout - cin).total_seconds() / 3600 - 1.0, 1)
                if emp == "EMP014" and n == 1:
                    hours = 3.0
                if emp in ("EMP015", "EMP019") and n <= 7:
                    hours = 0.0
                if hours:
                    self.ts_history.setdefault(emp, {})[d.isoformat()] = hours

        nxt = today + timedelta(days=7 - today.weekday())  # next Monday
        q_start = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
        rej1 = max(q_start, today - timedelta(days=20))
        rej2 = max(q_start, today - timedelta(days=9))
        self.leaves += [
            {"leave_id": "LV-DEMO-5", "employee_id": "EMP010", "leave_type": "Casual Leave", "start_date": nxt + timedelta(days=1),
             "end_date": nxt + timedelta(days=2), "total_days": 2.0, "day_duration": "Full Day", "status": "approved",
             "reason": "Wedding", "approver_id": "EMP003", "created_at": self.t0 - timedelta(days=6),
             "decided_at": self.t0 - timedelta(days=5, hours=20)},
            {"leave_id": "LV-DEMO-6", "employee_id": "EMP014", "leave_type": "Sick Leave", "start_date": nxt + timedelta(days=2),
             "end_date": nxt + timedelta(days=2), "total_days": 1.0, "day_duration": "Full Day", "status": "approved",
             "reason": "Surgery follow-up", "approver_id": "EMP003", "created_at": self.t0 - timedelta(days=3),
             "decided_at": self.t0 - timedelta(days=2, hours=1)},
            {"leave_id": "LV-DEMO-7", "employee_id": "EMP018", "leave_type": "Casual Leave", "start_date": rej1,
             "end_date": rej1, "total_days": 1.0, "day_duration": "Full Day", "status": "rejected",
             "reason": "Personal", "approver_id": "EMP002", "created_at": self.t0 - timedelta(days=22),
             "decided_at": self.t0 - timedelta(days=21)},
            {"leave_id": "LV-DEMO-8", "employee_id": "EMP018", "leave_type": "Casual Leave", "start_date": rej2,
             "end_date": rej2, "total_days": 1.0, "day_duration": "Full Day", "status": "rejected",
             "reason": "Personal", "approver_id": "EMP002", "created_at": self.t0 - timedelta(days=11),
             "decided_at": self.t0 - timedelta(days=10)},
        ]
        self.balances = {e: {"cl": 6.0, "sl": 6.0, "compoff": 0.0, "total": 12.0, "actual_total": 12.0,
                             "allocation_type": "Annual"} for e, *_ in PEOPLE}
        self.balances["EMP011"]["cl"] = 1.0
        self.balances["EMP017"]["compoff"] = 1.0
        self.compoff = {"EMP017": [{"work_date": today - timedelta(days=26), "days": 1.0,
                                    "approved_on": self.t0 - timedelta(days=24)}]}
        self.assets = [
            {"asset_id": "AST-101", "name": "MacBook Pro 14", "category": "Laptop", "status": "assigned",
             "employee_id": "EMP009", "assigned_to": "Former employee", "assigned_on": today - timedelta(days=400)},
            {"asset_id": "AST-102", "name": "Dell Latitude", "category": "Laptop", "status": "assigned",
             "employee_id": "EMP010", "assigned_to": "Naveen K", "assigned_on": today - timedelta(days=200)},
        ]
        self.onboarding = [
            {"onboarding_id": "ONB-DEMO-1", "first_name": "Harini", "last_name": "P", "name": "Harini P",
             "email": "harini@demo.officehub360.local", "department": "Engineering", "doj": today - timedelta(days=5),
             "progress_step": "Documents", "documents_status": "Pending", "offer_mail": "Sent", "offer_reply": "Accepted",
             "converted": False},
        ]
        self.faceauth = {"EMP010": {"level": "missed", "last_verified_at": self.t0 - timedelta(hours=3)}}
        self.project_rows = [
            {"project_id": "PRJ-HRMS", "name": "HRMS Revamp", "manager_id": "EMP003", "start_date": today - timedelta(days=60),
             "end_date": today + timedelta(days=10), "status": "active"},
            {"project_id": "PRJ-SITE", "name": "Marketing site", "manager_id": "EMP004", "start_date": today - timedelta(days=20),
             "end_date": today + timedelta(days=45), "status": "active"},
        ]
        self.tasks.setdefault("EMP011", []).extend([
            {"task_id": f"TSK-23{i}", "name": f"Leave policy engine part {i}", "due_date": today + timedelta(days=5 + i),
             "priority": "medium", "project_id": "PRJ-HRMS"} for i in range(3)])
        self.tasks["EMP010"] = [{"task_id": "TSK-190", "name": "Attendance export", "due_date": today - timedelta(days=3),
                                 "priority": "high", "project_id": "PRJ-HRMS"}]
        self.tasks["EMP014"] = [{"task_id": "TSK-191", "name": "Shift preset migration", "due_date": today - timedelta(days=1),
                                 "priority": "high", "project_id": "PRJ-HRMS"}]
        self.tasks["EMP013"] = [{"task_id": "TSK-301", "name": "Landing page hero", "due_date": today + timedelta(days=12),
                                 "priority": "medium", "project_id": "PRJ-SITE"}]
        self.closed_tasks = {"PRJ-HRMS": [today - timedelta(days=d) for d in (3, 10, 18, 25)]}
        self.doj = {e: today - timedelta(days=700) for e, *_ in PEOPLE}
        self.doj["EMP020"] = today - timedelta(days=10)

    # ------------------------------------------------------------- clock
    def _apply_schedule(self, now: datetime):
        with self._lock:
            for emp, mins in list(self.scheduled_checkins.items()):
                at = self.t0 + timedelta(minutes=mins)
                if now >= at:
                    self.attendance[emp] = {"checkin_at": at, "checkout_at": None, "status": None, "active": True}
                    del self.scheduled_checkins[emp]

    def simulate_checkin(self, employee_id: str, when: Optional[datetime] = None):
        when = when or self._clock()
        with self._lock:
            self.attendance[employee_id] = {"checkin_at": when, "checkout_at": None, "status": None, "active": True}

    # ------------------------------------------------------- repo interface
    def employees(self):
        return [{"employee_id": e, "first_name": f, "name": f"{f} {l}", "email": f"{f.lower()}.{e.lower()}@demo.officehub360.local",
                 "department": d, "designation": des, "active": True} for e, f, l, d, des, _ in PEOPLE]

    def access_levels(self):
        return {e: {"level": lvl, "status": "active"} for e, *_r, lvl in PEOPLE}

    def shift_book(self):
        return ShiftBook(self.shift_rows, [])

    def holiday_on(self, day: date):
        return None

    def attendance_on(self, day: date):
        self._apply_schedule(self._clock())
        if day != self.today:
            return {}
        with self._lock:
            return {k: dict(v) for k, v in self.attendance.items()}

    def leaves_overlapping(self, start: date, end: date):
        return [dict(lv) for lv in self.leaves if lv["start_date"] <= end and lv["end_date"] >= start]

    def permissions_on(self, day: date):
        return [dict(p) for p in self.permissions if p["date"] == day]

    def managers(self):
        return {k: list(v) for k, v in MANAGERS.items()}

    def open_tasks(self, employee_id: str, due_until: date):
        return [t for t in self.tasks.get(employee_id, []) if t["due_date"] <= due_until]

    def hours_logged(self, day: date):
        if day == self.today:
            return dict(self.hours)
        return {e: h[day.isoformat()] for e, h in self.ts_history.items() if day.isoformat() in h}

    # ------------------------------------------------- history / extra modules
    def _window(self, days: int, end: Optional[date]):
        end = end or self.today
        return end - timedelta(days=max(1, int(days)) - 1), end

    def attendance_history(self, employee_id, days, end=None):
        start, end = self._window(days, end)
        rows = [dict(r) for r in self.att_history if start <= r["date"] <= end
                and (not employee_id or r["employee_id"] == employee_id)]
        if start <= self.today <= end:
            for emp, snap in self.attendance_on(self.today).items():
                if not employee_id or emp == employee_id:
                    rows.append({"employee_id": emp, "date": self.today, "checkin_at": snap.get("checkin_at"),
                                 "checkout_at": snap.get("checkout_at"), "status": snap.get("status")})
        return rows

    def leave_decisions_history(self, manager_id, days, end=None):
        start, end = self._window(days, end)
        out = []
        for lv in self.leaves:
            created = lv.get("created_at")
            if not created or not (start <= created.date() <= end):
                continue
            if manager_id and lv.get("approver_id") != manager_id:
                continue
            decided = lv.get("decided_at") if lv["status"] != "pending" else None
            out.append({**lv, "hours_to_decide": round((decided - created).total_seconds() / 3600, 2) if decided else None})
        return out

    def permission_history(self, employee_id, days, end=None):
        start, end = self._window(days, end)
        return [dict(p) for p in self.permissions if start <= p["date"] <= end
                and (not employee_id or p["employee_id"] == employee_id)]

    def task_velocity(self, scope_id, weeks, end=None):
        start, end = self._window(int(weeks) * 7, end)
        ids = {p["project_id"] for p in self.project_rows if scope_id in (p["project_id"], p["manager_id"])}
        closed = [d for pid in ids for d in self.closed_tasks.get(pid, []) if start <= d <= end]
        by_week: Dict[str, int] = {}
        for d in closed:
            wk = (d - timedelta(days=d.weekday())).isoformat()
            by_week[wk] = by_week.get(wk, 0) + 1
        return {"scope_id": scope_id, "weeks": int(weeks), "closed_by_week": by_week, "closed_total": len(closed),
                "per_week": round(len(closed) / max(1, int(weeks)), 2)}

    def leave_balance(self, employee_id):
        return dict(self.balances.get(employee_id) or {})

    def compoff_balance(self, employee_id=None):
        out = []
        for emp, bal in self.balances.items():
            if employee_id and emp != employee_id:
                continue
            earned = [dict(x) for x in self.compoff.get(emp, [])]
            if bal.get("compoff") or earned:
                out.append({"employee_id": emp, "balance": bal.get("compoff", 0.0), "earned": earned})
        return out

    def assets_for(self, employee_id=None):
        return [dict(a) for a in self.assets if not employee_id or a["employee_id"] == employee_id]

    def onboarding_status(self, employee_id=None):
        return [dict(o) for o in self.onboarding if not o.get("converted")]

    def faceauth_failures(self, day):
        if day != self.today:
            return []
        att = self.attendance_on(day)
        return [{"employee_id": e, **v} for e, v in self.faceauth.items() if (att.get(e) or {}).get("active")]

    def projects(self):
        return [dict(p) for p in self.project_rows]

    def all_open_tasks(self):
        return [{**t, "assignee_id": emp, "status": "in progress"} for emp, ts in self.tasks.items() for t in ts]

    def hours_logged_between(self, start, end):
        out: Dict[str, Dict[str, float]] = {}
        for emp, days in self.ts_history.items():
            for d, h in days.items():
                if start.isoformat() <= d <= end.isoformat():
                    out.setdefault(emp, {})[d] = h
        if start <= self.today <= end:
            for emp, h in self.hours.items():
                out.setdefault(emp, {})[self.today.isoformat()] = h
        return out

    def join_dates(self):
        return dict(self.doj)

    def assert_read_only(self) -> bool:
        return True


def seed_agent_history(store, today: date, tz: tzinfo) -> int:
    """Past agent workflows for the demo org (agents' own memory, never app data).

    Gives the learning loop closed cases to derive outcomes from and gives PRM-02
    a real 30-day pattern. Only ever called for the in-memory demo store.
    """
    seeded = 0

    def add(sid, emp, day, states, outcome, minutes, key=None):
        nonlocal seeded
        start = datetime.combine(day, datetime.min.time(), tz) + timedelta(hours=9, minutes=20)
        wf_id = f"WF-{sid.replace('-', '')}-{day:%Y%m%d}-{key or emp}"
        closed = start + timedelta(minutes=minutes)
        if not store.create_workflow({
            "workflow_id": wf_id, "scenario_id": sid, "employee_id": emp, "business_date": day, "state": states[-1],
            "status": "closed", "outcome": outcome, "shadow": False, "drill": False, "seeded": True,
            "context": {"employee_id": emp, "employee_name": emp, "seeded": True}, "next_action_at": None,
            "idempotency_key": f"{sid}:{day.isoformat()}:{key or emp}", "created_at": start, "updated_at": closed,
            "closed_at": closed,
        }):
            return
        prev = None
        for st in states:
            store.add_step(wf_id, "supervisor", prev, st, f"(history) {sid} {st.lower()}", {"seeded": True})
            prev = st
        seeded += 1

    for i, back in enumerate(range(55, 14, -4)):  # ATT-01 for EMP010: ~11 cases, every 3rd escalated
        esc = i % 3 == 0
        states = ["DETECTED", "REMINDED"] + (["ESCALATED_L1"] if esc else []) + ["RESOLVED_LATE"]
        add("ATT-01", "EMP010", today - timedelta(days=back), states, "RESOLVED_LATE", 45 if esc else 12)
    for back in (3, 9, 16, 24):  # PRM-01 for EMP012: 4 overruns in the last 30 days
        add("PRM-01", "EMP012", today - timedelta(days=back), ["DETECTED", "REMINDED", "MANAGER_INFORMED"],
            "MANAGER_INFORMED", 40, key=f"EMP012-PRM-H{back}")
    return seeded
