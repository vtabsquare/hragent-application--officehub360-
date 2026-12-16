from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from ..core.bus import BaseAgent, capability


def expected_checkout_at(shift, snap: Dict[str, Any], day: date, tz) -> datetime:
    """The Attendance Monitor's expected checkout: this session's start plus what is still owed of the shift
    (shift length + owed permission make-up hours - time worked in earlier sessions today). Without a session
    start it falls back to the plain shift end."""
    start = snap.get("last_session_start")
    if not start:
        return shift.end_at(day, tz)
    begin, end = shift.start_at(day, tz), shift.end_at(day, tz)
    length = (end - begin).total_seconds() / 60
    if length <= 0:
        length += 24 * 60  # shift crossing midnight
    owed = float(snap.get("owed_comp_hours") or 0) * 60
    remaining = max(0.0, length + owed - int(snap.get("base_seconds") or 0) // 60)
    return start + timedelta(minutes=remaining)


class AttendanceAgent(BaseAgent):
    key = "attendance"
    name = "Attendance Agent"
    role = "Check-ins, check-outs, shifts and lateness"
    icon = "fa-clock"
    color = "#3b82f6"
    watches = ["crc6f_table13s", "crc6f_hr_loginactivitytbs", "employee_shift_settings", "shift_presets"]

    # ---------------------------------------------------------- helpers
    def _active_employees(self) -> List[Dict[str, Any]]:
        acl = self.rt.repo.access_levels()
        out = []
        for e in self.rt.repo.employees():
            if not e.get("active"):
                continue
            status = (acl.get(e["employee_id"]) or {}).get("status", "active")
            if status not in ("active", "", None):
                continue
            out.append(e)
        return out

    # ------------------------------------------------------ capabilities
    @capability("Employees whose grace period ended without any check-in")
    def scan_missing_checkins(self, day: date, now: datetime, window_minutes: int = 60,
                              grace_overrides: Optional[Dict[str, Any]] = None, workflow_id=None) -> List[Dict[str, Any]]:
        holiday = self.rt.repo.holiday_on(day)
        if holiday:
            return []
        book = self.rt.repo.shift_book()
        att = self.rt.repo.attendance_on(day)
        tz = self.rt.settings.tz
        overrides = grace_overrides or {}
        out = []
        for e in self._active_employees():
            emp = e["employee_id"]
            shift = book.for_employee(emp)
            if not shift.is_working_day(day):
                continue
            info = shift.as_dict()
            # An L3-approved learned grace can only make the agents MORE lenient than the app.
            learned = overrides.get(emp)
            if learned is not None and int(learned) > int(shift.grace_minutes or 0):
                info = {**info, "grace_minutes": int(learned), "app_grace_minutes": shift.grace_minutes, "learned_grace": True}
            deadline = shift.start_at(day, tz) + timedelta(minutes=int(info["grace_minutes"]))
            if not (deadline <= now < deadline + timedelta(minutes=window_minutes)):
                continue
            if (att.get(emp) or {}).get("checkin_at"):
                continue
            out.append({"employee_id": emp, "name": e["name"], "shift": info, "deadline": deadline})
        return out

    # ------------------------------------------------ patterns (Phase 1/2)
    @capability("Employees late (past grace) on at least N days within the last D days")
    def late_pattern(self, day: date, days: int = 14, min_late: int = 3, workflow_id=None) -> List[Dict[str, Any]]:
        book = self.rt.repo.shift_book()
        tz = self.rt.settings.tz
        names = {e["employee_id"]: e["name"] for e in self._active_employees()}
        late: Dict[str, List[Dict[str, Any]]] = {}
        for r in self.rt.repo.attendance_history(None, days, day):
            emp, cin = r["employee_id"], r.get("checkin_at")
            if emp not in names or not cin:
                continue
            shift = book.for_employee(emp)
            if not shift.is_working_day(r["date"]):
                continue
            mins = int((cin - shift.start_at(r["date"], tz)).total_seconds() // 60)
            if int(shift.grace_minutes or 15) < mins <= 240:
                late.setdefault(emp, []).append({"date": r["date"], "minutes_late": mins})
        out = []
        for emp, rows in sorted(late.items()):
            if len(rows) >= min_late:
                out.append({"employee_id": emp, "name": names[emp], "late_days": rows, "count": len(rows),
                            "avg_minutes_late": round(sum(x["minutes_late"] for x in rows) / len(rows)),
                            "window_days": days})
        return out

    @capability("Teams where almost nobody has checked in by now (likely a data or device issue)")
    def team_anomaly(self, day: date, now: datetime, min_team: int = 3, missing_ratio: float = 0.8,
                     workflow_id=None) -> List[Dict[str, Any]]:
        if self.rt.repo.holiday_on(day):
            return []
        book = self.rt.repo.shift_book()
        att = self.rt.repo.attendance_on(day)
        tz = self.rt.settings.tz
        on_leave = set(self.ask("leave", "on_leave", {"day": day}, workflow_id))
        names = {e["employee_id"]: e["name"] for e in self._active_employees()}
        teams: Dict[str, List[str]] = {}
        for emp, mgrs in self.rt.repo.managers().items():
            if emp in names:
                for m in mgrs[:1]:
                    teams.setdefault(m, []).append(emp)
        out = []
        for mgr, members in sorted(teams.items()):
            expected = [m for m in members if m not in on_leave and book.for_employee(m).is_working_day(day)
                        and book.for_employee(m).grace_deadline(day, tz) <= now]
            if len(expected) < min_team:
                continue
            missing = [m for m in expected if not (att.get(m) or {}).get("checkin_at")]
            if len(missing) / len(expected) >= missing_ratio:
                out.append({"manager_id": mgr, "expected": len(expected), "missing": len(missing),
                            "members": missing, "member_names": [names[m] for m in missing]})
        return out

    @capability("Attended hours (check-in to check-out) per employee on a date")
    def attended_hours(self, day: date, workflow_id=None) -> Dict[str, float]:
        out = {}
        for r in self.rt.repo.attendance_history(None, 1, day):
            cin, cout = r.get("checkin_at"), r.get("checkout_at")
            if cin and cout and cout > cin:
                out[r["employee_id"]] = round((cout - cin).total_seconds() / 3600, 2)
        return out

    @capability("Checked-in employees whose face re-verification is overdue or missed")
    def faceauth_trouble(self, day: date, workflow_id=None) -> List[Dict[str, Any]]:
        names = {e["employee_id"]: e["name"] for e in self._active_employees()}
        return [{**r, "name": names.get(r["employee_id"], r["employee_id"])}
                for r in self.rt.repo.faceauth_failures(day) if r["employee_id"] in names]

    @capability("Employees still checked in well after their shift ended")
    def scan_open_sessions(self, day: date, now: datetime, after_minutes: int = 30, window_minutes: int = 240,
                           workflow_id=None) -> List[Dict[str, Any]]:
        book = self.rt.repo.shift_book()
        att = self.rt.repo.attendance_on(day)
        names = {e["employee_id"]: e["name"] for e in self._active_employees()}
        tz = self.rt.settings.tz
        out = []
        for emp, snap in att.items():
            if emp not in names or not snap.get("active"):
                continue
            shift = book.for_employee(emp)
            expected = expected_checkout_at(shift, snap, day, tz)
            due = expected + timedelta(minutes=after_minutes)
            if due <= now < due + timedelta(minutes=window_minutes):
                out.append({"employee_id": emp, "name": names[emp], "shift": shift.as_dict(),
                            "checkin_at": snap.get("checkin_at"), "expected_checkout": expected, "due": due})
        return out

    @capability("Today's attendance status for one employee")
    def get_today_status(self, employee_id: str, day: date, workflow_id=None) -> Dict[str, Any]:
        snap = self.rt.repo.attendance_on(day).get(employee_id) or {}
        shift = self.rt.repo.shift_book().for_employee(employee_id)
        cin: Optional[datetime] = snap.get("checkin_at")
        late = None
        if cin:
            late = max(0, int((cin - shift.start_at(day, self.rt.settings.tz)).total_seconds() // 60))
        return {"checked_in": bool(cin), "checkin_at": cin, "checkout_at": snap.get("checkout_at"),
                "active": bool(snap.get("active")), "late_minutes": late}

    @capability("Resolved shift, grace and working-day flag for an employee")
    def expected_window(self, employee_id: str, day: date, workflow_id=None) -> Dict[str, Any]:
        shift = self.rt.repo.shift_book().for_employee(employee_id)
        tz = self.rt.settings.tz
        return {**shift.as_dict(), "working_day": shift.is_working_day(day),
                "holiday": self.rt.repo.holiday_on(day),
                "start_at": shift.start_at(day, tz), "grace_deadline": shift.grace_deadline(day, tz),
                "midpoint": shift.midpoint(day, tz), "end_at": shift.end_at(day, tz)}

    @capability("Head-count snapshot for a day (checked in, active, missing)")
    def day_snapshot(self, day: date, workflow_id=None) -> Dict[str, Any]:
        att = self.rt.repo.attendance_on(day)
        active_emps = self._active_employees()
        checked = sum(1 for e in active_emps if (att.get(e["employee_id"]) or {}).get("checkin_at"))
        live = sum(1 for e in active_emps if (att.get(e["employee_id"]) or {}).get("active"))
        return {"employees": len(active_emps), "checked_in": checked, "currently_active": live}
