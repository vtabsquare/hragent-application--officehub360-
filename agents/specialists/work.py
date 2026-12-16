"""Timesheet, Project and Analytics agents."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from ..core.bus import BaseAgent, capability


def _d(v: Any) -> Optional[date]:
    if not v:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _overall(metrics: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Roll per-scenario outcome metrics into org-wide figures (case-weighted)."""
    rows = [m for m in (metrics or {}).values() if m.get("cases")]
    cases = sum(m["cases"] for m in rows)

    def weighted(key: str) -> Optional[int]:
        have = [m for m in rows if m.get(key) is not None]
        n = sum(m["cases"] for m in have)
        return round(sum(m[key] * m["cases"] for m in have) / n) if n else None

    meds = sorted(m["median_minutes"] for m in rows if m.get("median_minutes") is not None)
    return {"cases": cases, "resolved_without_escalation_pct": weighted("resolved_without_escalation_pct"),
            "median_minutes": meds[len(meds) // 2] if meds else None, "recurrence_pct": weighted("recurrence_pct")}


class TimesheetAgent(BaseAgent):
    key = "timesheet"
    name = "Timesheet Agent"
    role = "Logged hours and timesheet submissions"
    icon = "fa-business-time"
    color = "#06b6d4"
    watches = ["crc6f_hr_timesheetlogs"]

    @capability("Hours an employee logged on a date")
    def hours_logged(self, employee_id: str, day: date, workflow_id=None) -> Dict[str, Any]:
        return {"hours": round(self.rt.repo.hours_logged(day).get(employee_id, 0.0), 2)}

    @capability("Employees who logged less than N hours in a period (timesheet not submitted)")
    def unsubmitted(self, start: date, end: date, min_hours: float = 1.0, employee_ids: Optional[List[str]] = None,
                    workflow_id=None) -> List[Dict[str, Any]]:
        logged = self.rt.repo.hours_logged_between(start, end)
        ids = employee_ids if employee_ids is not None else [
            e["employee_id"] for e in self.rt.repo.employees() if e.get("active")]
        submitted = self._submitted_between(start, end)
        out = []
        for emp in sorted(ids):
            hrs = round(sum((logged.get(emp) or {}).values()), 2)
            if submitted is not None:
                # 11 plan fix: the application's real weekly submit (pending or accepted) is what counts
                if emp not in submitted:
                    out.append({"employee_id": emp, "hours": hrs, "by": "submission"})
            elif hrs < min_hours:
                out.append({"employee_id": emp, "hours": hrs})
        return out

    def _submitted_between(self, start: date, end: date) -> Optional[set]:
        """People with a pending or accepted timesheet submission dated in the week, from the app's feed.
        None when the feed is not configured or not reachable: then hours logged are used as before."""
        feed = getattr(self.rt, "feed", None)
        if not feed:
            return None
        try:
            rows = feed.get("timesheet_submissions") or []
        except Exception:
            return None
        out = set()
        for r in rows:
            d = str(r.get("date") or "")[:10]
            if r.get("status") in ("pending", "accepted", "approved") and d and start.isoformat() <= d <= end.isoformat():
                out.add(str(r.get("employee_id") or "").upper())
        return out

    @capability("Logged hours that differ a lot from attended hours on a date")
    def hours_mismatch(self, day: date, min_gap_hours: float = 3.0, workflow_id=None) -> List[Dict[str, Any]]:
        attended = self.ask("attendance", "attended_hours", {"day": day}, workflow_id)
        logged = self.rt.repo.hours_logged(day)
        out = []
        for emp, att in sorted(attended.items()):
            got = round(logged.get(emp, 0.0), 2)
            if abs(att - got) >= min_gap_hours:
                out.append({"employee_id": emp, "attended_hours": att, "logged_hours": got, "gap": round(att - got, 2)})
        return out

    @capability("Timesheet compliance: share of active employees who logged hours in a period")
    def compliance(self, start: date, end: date, min_hours: float = 1.0, workflow_id=None) -> Dict[str, Any]:
        active = [e["employee_id"] for e in self.rt.repo.employees() if e.get("active")]
        missing = self.unsubmitted(start, end, min_hours, active, workflow_id=workflow_id)
        return {"employees": len(active), "missing": len(missing),
                "on_time_pct": round(100 * (len(active) - len(missing)) / len(active)) if active else None}


class ProjectAgent(BaseAgent):
    key = "project"
    name = "Project & Task Agent"
    role = "Tasks, due dates and workload"
    icon = "fa-diagram-project"
    color = "#22c55e"
    watches = ["crc6f_hr_taskdetailses", "crc6f_hr_projectheaders"]

    @capability("Open tasks assigned to an employee that are due on or before a date")
    def tasks_due_by(self, employee_id: str, until: date, workflow_id=None) -> List[Dict[str, Any]]:
        return self.rt.repo.open_tasks(employee_id, until)

    def _open_by_project(self) -> Dict[str, List[Dict[str, Any]]]:
        by: Dict[str, List[Dict[str, Any]]] = {}
        for t in self.rt.repo.all_open_tasks():
            if t.get("project_id"):
                by.setdefault(t["project_id"], []).append(t)
        return by

    @capability("Projects ending soon with overdue tasks; at risk when open work outpaces recent velocity")
    def milestone_risks(self, day: date, horizon_days: int = 21, velocity_weeks: int = 4,
                        workflow_id=None) -> List[Dict[str, Any]]:
        open_by = self._open_by_project()
        out = []
        for p in self.rt.repo.projects():
            end = _d(p.get("end_date"))
            if not end or p.get("status") in ("completed", "closed", "cancelled", "on hold") or not (day <= end <= day + timedelta(days=horizon_days)):
                continue
            tasks = open_by.get(p["project_id"], [])
            overdue = [t for t in tasks if _d(t.get("due_date")) and _d(t["due_date"]) < day]
            if not overdue:
                continue
            vel = self.rt.repo.task_velocity(p["project_id"], velocity_weeks, day)
            weeks_left = max(0.5, (end - day).days / 7)
            capacity = vel["per_week"] * weeks_left
            out.append({"project_id": p["project_id"], "project_name": p.get("name"), "manager_id": p.get("manager_id"),
                        "end_date": end, "open_tasks": len(tasks), "overdue": len(overdue),
                        "overdue_tasks": [{"task_id": t["task_id"], "name": t.get("name"), "assignee_id": t.get("assignee_id"),
                                           "due_date": t.get("due_date")} for t in overdue[:5]],
                        "velocity_per_week": vel["per_week"], "weeks_left": round(weeks_left, 1),
                        "at_risk": len(tasks) > capacity})
        return out

    @capability("Projects where one person holds most of the open tasks (overload / bus factor)")
    def concentration(self, min_open_tasks: int = 5, share: float = 0.7, workflow_id=None) -> List[Dict[str, Any]]:
        managers = {p["project_id"]: p for p in self.rt.repo.projects()}
        out = []
        for pid, tasks in sorted(self._open_by_project().items()):
            if len(tasks) < min_open_tasks:
                continue
            counts: Dict[str, int] = {}
            for t in tasks:
                if t.get("assignee_id"):
                    counts[t["assignee_id"]] = counts.get(t["assignee_id"], 0) + 1
            if not counts:
                continue
            emp, n = max(counts.items(), key=lambda kv: kv[1])
            if n / len(tasks) >= share:
                p = managers.get(pid) or {}
                out.append({"project_id": pid, "project_name": p.get("name") or pid, "manager_id": p.get("manager_id"),
                            "employee_id": emp, "held": n, "open_tasks": len(tasks), "share_pct": round(100 * n / len(tasks))})
        return out

    @capability("Record current task assignees; return open tasks reassigned N+ times")
    def reassignment_churn(self, min_changes: int = 3, workflow_id=None) -> List[Dict[str, Any]]:
        tasks = self.rt.repo.all_open_tasks()
        for t in tasks:  # agents' own memory of who held each task (agents.task_assignments)
            self.rt.store.record_task_assignee(str(t["task_id"]), t.get("assignee_id"))
        churn = self.rt.store.task_reassignments(min_changes)
        projects = {p["project_id"]: p for p in self.rt.repo.projects()}
        out = []
        for t in tasks:
            n = churn.get(str(t["task_id"]))
            if n:
                p = projects.get(t.get("project_id")) or {}
                out.append({"task_id": t["task_id"], "name": t.get("name"), "project_id": t.get("project_id"),
                            "project_name": p.get("name"), "manager_id": p.get("manager_id"),
                            "assignee_id": t.get("assignee_id"), "reassignments": n})
        return out


class AnalyticsAgent(BaseAgent):
    key = "analytics"
    name = "Analytics Agent"
    role = "Daily digests and trends"
    icon = "fa-chart-pie"
    color = "#a855f7"
    watches = ["agents.*", "all module agents"]

    @capability("End-of-day summary built from the other agents and today's workflows")
    def daily_summary(self, day: date, workflow_id=None) -> Dict[str, Any]:
        tz = self.rt.settings.tz
        since = datetime.combine(day, time.min, tz)
        stats = self.rt.store.day_stats(day, since)
        snap = self.ask("attendance", "day_snapshot", {"day": day}, workflow_id)
        on_leave = self.ask("leave", "on_leave", {"day": day}, workflow_id)
        return {"day": day, "attendance": snap, "on_leave": len(on_leave), "agents": stats}

    @capability("Weekly trend digest: cases, escalations and outcomes vs the week before (no names)")
    def weekly_trends(self, day: date, workflow_id=None) -> Dict[str, Any]:
        this_start, prev_start = day - timedelta(days=6), day - timedelta(days=13)

        def week(start: date, end: date) -> Dict[str, Any]:
            wfs = [w for w in self.rt.store.workflows_in_range(start, end, limit=5000) if not w.get("drill")]
            by: Dict[str, int] = {}
            for w in wfs:
                by[w["scenario_id"]] = by.get(w["scenario_id"], 0) + 1
            esc = sum(1 for w in wfs if "ESCALATED" in str(w.get("state")) or (w.get("context") or {}).get("escalated"))
            return {"cases": len(wfs), "escalations": esc, "by_scenario": by}

        cur, prev = week(this_start, day), week(prev_start, this_start - timedelta(days=1))
        late = self.ask("attendance", "late_pattern", {"day": day, "days": 14, "min_late": 3}, workflow_id)
        metrics = self.ask("learning", "outcome_metrics", {"since": day - timedelta(days=27)}, workflow_id) \
            if "learning" in self.rt.router.agents else {}
        return {"week_ending": day, "this_week": cur, "last_week": prev,
                "change_pct": round(100 * (cur["cases"] - prev["cases"]) / prev["cases"]) if prev["cases"] else None,
                "people_with_late_pattern": len(late), "outcomes": metrics}

    @capability("Org health: % resolvable reporting chains and % on-time timesheets")
    def org_health(self, day: date, workflow_id=None) -> Dict[str, Any]:
        chains = self.ask("employee", "chain_health", {"day": day}, workflow_id)
        start = day - timedelta(days=day.weekday() + 7)  # last full week
        ts = self.ask("timesheet", "compliance", {"start": start, "end": start + timedelta(days=4)}, workflow_id)
        metrics = self.ask("learning", "outcome_metrics", {"since": day - timedelta(days=27)}, workflow_id) \
            if "learning" in self.rt.router.agents else {}
        return {"day": day, "chains": chains, "timesheets": ts, "timesheet_week_start": start,
                "outcomes": _overall(metrics)}
