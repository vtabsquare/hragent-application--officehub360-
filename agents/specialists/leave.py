from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from ..core.bus import BaseAgent, capability

APPROVED = {"approved", "accepted"}
PENDING = {"pending", "submitted", "awaiting approval"}


class LeaveAgent(BaseAgent):
    key = "leave"
    name = "Leave Agent"
    role = "Leave requests, approvals and balances"
    icon = "fa-umbrella-beach"
    color = "#ec4899"
    watches = ["crc6f_table14s", "crc6f_hr_leavemangements"]

    @capability("Is the employee on leave on a date? (approved / pending / none, half-day aware)")
    def get_leave_on(self, employee_id: str, day: date, workflow_id=None) -> Dict[str, Any]:
        rows = [r for r in self.rt.repo.leaves_overlapping(day, day) if r["employee_id"] == employee_id]
        best = None
        for r in rows:
            st = r["status"]
            rank = 2 if st in APPROVED else 1 if st in PENDING else 0
            if rank and (best is None or rank > best[0]):
                best = (rank, r)
        if not best:
            return {"state": "none"}
        r = best[1]
        half = str(r.get("day_duration") or "").lower().startswith("half") or (r.get("total_days") == 0.5)
        return {"state": "approved" if best[0] == 2 else "pending", "leave_id": r.get("leave_id"),
                "leave_type": r.get("leave_type"), "half_day": half, "reason": r.get("reason"),
                "start_date": r.get("start_date"), "end_date": r.get("end_date")}

    @capability("Pending leave requests that start on a given date")
    def pending_leaves_starting(self, day: date, workflow_id=None) -> List[Dict[str, Any]]:
        return [r for r in self.rt.repo.leaves_overlapping(day, day)
                if r["start_date"] == day and r["status"] in PENDING]

    @capability("Everyone on approved leave on a date")
    def on_leave(self, day: date, workflow_id=None) -> List[str]:
        return sorted({r["employee_id"] for r in self.rt.repo.leaves_overlapping(day, day) if r["status"] in APPROVED})

    # ------------------------------------------------ patterns (Phase 1)
    @capability("Teams with 2+ people on approved leave in the same week (capacity risk)")
    def team_overlaps(self, start: date, end: date, min_people: int = 2, workflow_id=None) -> List[Dict[str, Any]]:
        leaves = [r for r in self.rt.repo.leaves_overlapping(start, end) if r["status"] in APPROVED]
        managers = self.rt.repo.managers()
        groups: Dict[tuple, Dict[str, Any]] = {}
        for r in leaves:
            for mgr in managers.get(r["employee_id"], [])[:1]:
                d = max(_d(r["start_date"]), start)
                while d <= min(_d(r["end_date"]), end):
                    wk = d - timedelta(days=d.weekday())
                    g = groups.setdefault((mgr, wk), {"manager_id": mgr, "week_start": wk, "people": {}})
                    g["people"].setdefault(r["employee_id"], set()).add(d)
                    d += timedelta(days=1)
        out = []
        for (mgr, wk), g in sorted(groups.items()):
            if len(g["people"]) >= min_people:
                out.append({"manager_id": mgr, "week_start": wk,
                            "people": [{"employee_id": e, "dates": sorted(ds)} for e, ds in sorted(g["people"].items())]})
        return out

    @capability("Pending leave requests that would take the employee's balance below zero")
    def balance_shortfalls(self, start: date, end: date, workflow_id=None) -> List[Dict[str, Any]]:
        out = []
        for r in self.rt.repo.leaves_overlapping(start, end):
            if r["status"] not in PENDING:
                continue
            bal = self.rt.repo.leave_balance(r["employee_id"])
            if not bal:
                continue
            field = _balance_field(r.get("leave_type"))
            if field is None:
                continue
            have = float(bal.get(field) or 0)
            need = float(r.get("total_days") or 1)
            if need > have:
                out.append({**r, "balance_field": field, "balance": have, "requested": need, "after": round(have - need, 1)})
        return out

    @capability("Employees with N+ rejected leave requests in a period")
    def repeated_rejections(self, start: date, end: date, min_count: int = 2, workflow_id=None) -> List[Dict[str, Any]]:
        by: Dict[str, List[Dict[str, Any]]] = {}
        for r in self.rt.repo.leaves_overlapping(start, end):
            if r["status"] in ("rejected", "declined"):
                by.setdefault(r["employee_id"], []).append(
                    {"leave_id": r.get("leave_id"), "leave_type": r.get("leave_type"), "start_date": r.get("start_date")})
        return [{"employee_id": e, "count": len(rows), "leaves": rows} for e, rows in sorted(by.items()) if len(rows) >= min_count]

    @capability("How fast an approver decides leave requests (median hours)")
    def approver_response(self, manager_id: Optional[str], days: int = 90, workflow_id=None) -> Dict[str, Any]:
        hrs = sorted(r["hours_to_decide"] for r in self.rt.repo.leave_decisions_history(manager_id, days)
                     if r.get("hours_to_decide") is not None)
        return {"decisions": len(hrs), "median_hours": hrs[len(hrs) // 2] if hrs else None}


def _d(v: Any) -> date:
    return v if isinstance(v, date) and not isinstance(v, datetime) else date.fromisoformat(str(v)[:10])


def _balance_field(leave_type: Any) -> Optional[str]:
    t = str(leave_type or "").lower()
    if "casual" in t or t == "cl":
        return "cl"
    if "sick" in t or t == "sl":
        return "sl"
    if "comp" in t:
        return "compoff"
    if "unpaid" in t or "lop" in t or "loss of pay" in t:
        return None  # unpaid leave never goes negative
    return "total"
