"""The Supervisor Agent: detects situations, opens workflows, delegates to sub-agents.

Workflows are durable (stored in agents.workflows with next_action_at), so a
"recheck at 10:30" survives restarts. Each tick:
  1. every enabled scenario runs its detector (via sub-agent capabilities)
  2. due workflows are advanced one step
  3. open workflows get a quick "already resolved?" sweep
"""
from __future__ import annotations

import traceback
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from .bus import BaseAgent, capability, jsonable


class SupervisorAgent(BaseAgent):
    key = "supervisor"
    name = "Supervisor Agent"
    role = "Central orchestrator: plans, delegates, escalates, closes"
    icon = "fa-brain"
    color = "#6366f1"
    watches = ["all events"]

    def __init__(self, runtime):
        super().__init__(runtime)
        self.scenarios: Dict[str, Any] = {}
        self.last_tick: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.ticks = 0
        # when each periodic scenario last ran (per runtime; restart re-runs once,
        # and workflow idempotency keys stop that from repeating a notification)
        self.last_runs: Dict[str, datetime] = {}

    def add_scenario(self, scenario):
        self.scenarios[scenario.id] = scenario

    # ------------------------------------------------------------ workflows
    def start_workflow(self, scenario_id: str, day: date, employee_id: Optional[str], key: str,
                       context: Dict[str, Any], next_action_at: datetime, state: str = "DETECTED",
                       drill: bool = False, requester: Optional[Dict[str, Any]] = None) -> Optional[str]:
        sc = self.rt.scenario_state(scenario_id)
        suffix = key.replace(":", "-")
        wf_id = f"WF-{scenario_id.replace('-', '')}-{day:%Y%m%d}-{suffix}"
        if drill:
            wf_id += f"-DRILL{datetime.now(self.rt.settings.tz):%H%M%S}"
        ctx = dict(context)
        if drill:
            ctx["drill_requester"] = requester
        created = self.rt.store.create_workflow({
            "workflow_id": wf_id, "scenario_id": scenario_id, "employee_id": employee_id, "business_date": day,
            "state": state, "shadow": (self.rt.settings.global_shadow or sc["shadow_mode"]) and not drill,
            "drill": drill, "context": jsonable(ctx), "next_action_at": next_action_at,
            "idempotency_key": f"{scenario_id}:{day.isoformat()}:{key}" + (f":drill:{wf_id}" if drill else ""),
        })
        if not created:
            return None
        self.rt.store.add_step(wf_id, self.key, None, state,
                               f"Opened {scenario_id} workflow" + (f" for {context.get('employee_name') or employee_id}" if employee_id else ""),
                               {"drill": drill})
        return wf_id

    def transition(self, wf: Dict[str, Any], to_state: str, summary: str, *, agent: str = "supervisor",
                   next_at: Optional[datetime] = None, outcome: Optional[str] = None,
                   ctx: Optional[Dict[str, Any]] = None, detail: Optional[Dict[str, Any]] = None) -> None:
        context = dict(wf.get("context") or {})
        if ctx:
            context.update(jsonable(ctx))
        fields: Dict[str, Any] = {"state": to_state, "context": context, "next_action_at": next_at}
        if outcome:
            fields.update(status="closed", outcome=outcome, closed_at=datetime.now(self.rt.settings.tz), next_action_at=None)
        self.rt.store.update_workflow(wf["workflow_id"], **fields)
        self.rt.store.add_step(wf["workflow_id"], agent, wf.get("state"), to_state, summary, jsonable(detail or {}))
        wf.update(fields)
        wf["context"] = context

    # ----------------------------------------------------------------- tick
    def tick(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        now = now or self.rt.now()
        day = now.date()
        self._begin("tick")
        summary = {"detected": 0, "advanced": 0, "errors": 0}
        try:
            self.rt.digest.ensure_baseline(now)  # the first tick ever opens the first-start window
            scenarios = self.scenarios  # one may be added from the page while this round runs
            states = {sid: self.rt.scenario_state(sid) for sid in scenarios}
            for sid, sc in scenarios.items():
                if not states[sid]["enabled"]:
                    continue
                try:
                    summary["detected"] += sc.detect(self, now, day, self.rt.scenario_settings(sid)) or 0
                except Exception as exc:
                    summary["errors"] += 1
                    self._fail(f"detect {sid}", exc)
            for wf in self.rt.store.due_workflows(now):
                sc = self.scenarios.get(wf["scenario_id"])
                if not sc:
                    continue
                try:
                    sc.step(self, wf, now, self.rt.scenario_settings(sc.id, drill=bool(wf.get("drill"))))
                    summary["advanced"] += 1
                except Exception as exc:
                    summary["errors"] += 1
                    self._fail(f"step {wf['workflow_id']}", exc)
                    # back off so a broken workflow does not spin every tick
                    self.rt.store.update_workflow(wf["workflow_id"], next_action_at=now + timedelta(minutes=5))
            for sid, sc in scenarios.items():
                if hasattr(sc, "sweep") and states[sid]["enabled"]:
                    try:
                        sc.sweep(self, self.rt.store.open_workflows(sid), now)
                    except Exception as exc:
                        summary["errors"] += 1
                        self._fail(f"sweep {sid}", exc)
            try:
                self.rt.digest.flush_critical(self, now)  # critical alerts whose short window is over
            except Exception as exc:
                summary["errors"] += 1
                self._fail("critical batches", exc)
            self.last_tick = now
            self.ticks += 1
            return summary
        finally:
            self._end(0, summary["errors"] == 0)

    def _fail(self, where: str, exc: Exception):
        self.last_error = f"{where}: {type(exc).__name__}: {exc}"
        print(f"[AGENTS] {self.last_error}\n{traceback.format_exc()}")

    # --------------------------------------------------------- capabilities
    @capability("Engine status: last tick, scenarios and errors")
    def status(self, workflow_id=None) -> Dict[str, Any]:
        return {"last_tick": self.last_tick, "ticks": self.ticks, "last_error": self.last_error,
                "scenarios": list(self.scenarios)}

    @capability("Other cases for the same person this week, across all scenarios (asked before escalating past L2)")
    def correlate(self, employee_id: str, day: date, workflow_id=None, days: int = 7) -> Dict[str, Any]:
        """Tier 3: one notification with 'also true this week' instead of N unrelated pings."""
        if not employee_id:
            return {"items": [], "summary": ""}
        start = day - timedelta(days=days - 1)
        counts: Dict[str, Dict[str, Any]] = {}
        for w in self.rt.store.workflows_in_range(start, day, employee_id=employee_id):
            if w["workflow_id"] == workflow_id or w.get("drill") or w["scenario_id"] in CORRELATION_SKIP:
                continue
            c = counts.setdefault(w["scenario_id"], {"scenario_id": w["scenario_id"], "count": 0, "open": 0, "escalated": 0})
            c["count"] += 1
            c["open"] += 1 if w["status"] == "open" else 0
            c["escalated"] += 1 if "ESCALATED" in str(w.get("state")) or (w.get("context") or {}).get("escalated") else 0
        # a team-wide anomaly covering this person today changes how an absence should be read
        team_flag = any(employee_id in (w.get("context") or {}).get("members", [])
                        for w in self.rt.store.workflows_in_range(day, day, scenario_id="ATT-04"))
        items = sorted(counts.values(), key=lambda c: c["scenario_id"])
        parts = []
        for c in items:
            label = CORRELATION_LABELS.get(c["scenario_id"], c["scenario_id"])
            parts.append(f"{c['count']} {label}" + (f" ({c['open']} still open)" if c["open"] else ""))
        if team_flag:
            parts.insert(0, "whole team missed check-in today (possible data/device issue)")
        return {"items": items, "team_anomaly": team_flag, "summary": "; ".join(parts)}


CORRELATION_SKIP = {"EOD-01", "ANL-02", "ANL-03", "LRN-01", "LRN-02", "REQ-01"}
CORRELATION_LABELS = {
    "ATT-01": "missed check-in(s)", "ATT-02": "late check-out(s)", "ATT-03": "late-arrival pattern flag(s)",
    "PRM-01": "permission overrun(s)", "PRM-02": "permission-pattern flag(s)", "LEV-01": "pending leave nudge(s)",
    "LEV-03": "leave over balance", "TS-05": "missing timesheet(s)", "TS-06": "hours mismatch(es)",
    "FACEAUTH-01": "face-verification problem(s)", "COMPOFF-01": "expiring comp-off",
}
