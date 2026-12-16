from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from ..core.bus import BaseAgent, capability

INACTIVE = {"rejected", "cancelled", "canceled"}


def _at(day: date, hhmm: str, tz) -> datetime:
    hh, mm = (int(x) for x in str(hhmm)[:5].split(":"))
    return datetime.combine(day, time(hh, mm), tz)


class PermissionAgent(BaseAgent):
    key = "permission"
    name = "Permission Agent"
    role = "Short permissions and comp-off"
    icon = "fa-hourglass-half"
    color = "#f59e0b"
    watches = ["crc6f_permissions", "crc6f_compensatoryrequests"]

    def _windows(self, employee_id: str, day: date) -> List[Dict[str, Any]]:
        tz = self.rt.settings.tz
        out = []
        for p in self.rt.repo.permissions_on(day):
            if p["employee_id"] != employee_id or p["status"] in INACTIVE:
                continue
            out.append({**p, "start_at": _at(day, p["start_time"], tz), "end_at": _at(day, p["end_time"], tz)})
        return out

    @capability("Does a permission cover a moment of the day? Returns the window and resume time")
    def get_permission_window(self, employee_id: str, day: date, at: datetime, workflow_id=None) -> Dict[str, Any]:
        for w in self._windows(employee_id, day):
            # covers if it started before/at the moment and has not ended yet
            if w["start_at"] <= at + timedelta(minutes=15) and w["end_at"] > at - timedelta(minutes=15):
                return {"covering": True, "code": w.get("code"), "status": w["status"], "reason": w.get("reason"),
                        "start_time": w["start_time"], "end_time": w["end_time"], "resume_at": w["end_at"]}
        return {"covering": False}

    @capability("Permissions that ended a while ago where the employee has not checked back in")
    def scan_unreturned(self, day: date, now: datetime, after_minutes: int = 15, window_minutes: int = 60,
                        workflow_id=None) -> List[Dict[str, Any]]:
        tz = self.rt.settings.tz
        att = self.rt.repo.attendance_on(day)
        out = []
        for p in self.rt.repo.permissions_on(day):
            if p["status"] in INACTIVE:
                continue
            end_at = _at(day, p["end_time"], tz)
            due = end_at + timedelta(minutes=after_minutes)
            if not (due <= now < due + timedelta(minutes=window_minutes)):
                continue
            snap = att.get(p["employee_id"]) or {}
            if not snap.get("checkin_at") or snap.get("active"):
                continue  # never checked in today (ATT-01 territory) or already back
            out.append({**p, "end_at": end_at, "due": due})
        return out

    @capability("All permission windows for an employee on a date")
    def windows(self, employee_id: str, day: date, workflow_id=None) -> List[Dict[str, Any]]:
        return self._windows(employee_id, day)

    # ------------------------------------------------ patterns (Phase 1/2)
    @capability("Employees with N+ permission overruns (not back after a permission) in the last D days")
    def overrun_pattern(self, day: date, days: int = 30, min_overruns: int = 4, workflow_id=None) -> List[Dict[str, Any]]:
        # An overrun is a PRM-01 case the agents opened: the employee was still not
        # back `after_end_minutes` after the permission ended. Agents' memory, not app data.
        start = day - timedelta(days=days - 1)
        by: Dict[str, List[Dict[str, Any]]] = {}
        for w in self.rt.store.workflows_in_range(start, day, scenario_id="PRM-01"):
            if w.get("drill") or not w.get("employee_id"):
                continue
            by.setdefault(w["employee_id"], []).append({"date": w["business_date"], "outcome": w.get("outcome") or w["state"]})
        out = []
        for emp, rows in sorted(by.items()):
            if len(rows) >= min_overruns:
                perms = self.rt.repo.permission_history(emp, days, day)
                out.append({"employee_id": emp, "overruns": rows, "count": len(rows),
                            "permissions_taken": len([p for p in perms if p["status"] not in INACTIVE]),
                            "window_days": days})
        return out

    @capability("Earned comp-off days that will expire unused soon")
    def compoff_expiring(self, day: date, validity_days: int = 30, warn_days: int = 7, workflow_id=None) -> List[Dict[str, Any]]:
        out = []
        for row in self.rt.repo.compoff_balance(None):
            if float(row.get("balance") or 0) <= 0:
                continue  # nothing left to lose
            for e in row.get("earned", []):
                wd = e.get("work_date")
                if not wd:
                    continue
                wd = wd if isinstance(wd, date) and not isinstance(wd, datetime) else date.fromisoformat(str(wd)[:10])
                expires = wd + timedelta(days=validity_days)
                left = (expires - day).days
                if 0 <= left <= warn_days:
                    out.append({"employee_id": row["employee_id"], "balance": row["balance"], "earned_on": wd,
                                "expires_on": expires, "days_left": left, "days": e.get("days", 1)})
        return out
