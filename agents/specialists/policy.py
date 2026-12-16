from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List

from ..core.bus import BaseAgent, capability


class PolicyAgent(BaseAgent):
    """The referee. Turns facts gathered by other agents into a rule-based decision.

    Rules are deterministic on purpose: whether someone is late or explained
    must be identical every day and auditable. The LLM never decides this.
    """

    key = "policy"
    name = "Policy Agent"
    role = "HR rules, grace periods and escalation ladders"
    icon = "fa-scale-balanced"
    color = "#14b8a6"
    watches = ["shift rules", "leave allocation types", "agents.scenarios"]

    @capability("Thresholds and escalation timings for a scenario")
    def thresholds(self, scenario_id: str, workflow_id=None) -> Dict[str, Any]:
        return self.rt.scenario_settings(scenario_id)

    @capability("Evaluate the facts for a scenario and return a decision with the rule that fired")
    def evaluate(self, scenario_id: str, facts: Dict[str, Any], workflow_id=None) -> Dict[str, Any]:
        if scenario_id == "ATT-01":
            return self._missing_checkin(facts)
        return {"decision": "needs_human", "rule_id": "UNK", "reason": "No rule for this scenario"}

    def _missing_checkin(self, f: Dict[str, Any]) -> Dict[str, Any]:
        window = f.get("window") or {}
        leave = f.get("leave") or {}
        perm = f.get("permission") or {}
        grace = int(window.get("grace_minutes") or 15)

        if window.get("holiday"):
            return {"decision": "explained", "rule_id": "ATT-01.H", "reason": f"Holiday: {window['holiday']}"}
        if not window.get("working_day", True):
            return {"decision": "explained", "rule_id": "ATT-01.W", "reason": "Not a working day for this shift"}
        if leave.get("state") == "approved" and not leave.get("half_day"):
            return {"decision": "explained", "rule_id": "ATT-01.L1",
                    "reason": f"On approved {leave.get('leave_type') or 'leave'}"}
        if leave.get("state") == "approved" and leave.get("half_day") and not f.get("deferred_once"):
            until = _dt(window.get("midpoint")) + timedelta(minutes=grace)
            return {"decision": "defer", "rule_id": "ATT-01.L2", "defer_until": until,
                    "reason": "Approved half-day leave; expected after mid-shift"}
        if perm.get("covering") and not f.get("deferred_once"):
            until = _dt(perm.get("resume_at")) + timedelta(minutes=grace)
            return {"decision": "defer", "rule_id": "ATT-01.P", "defer_until": until,
                    "reason": f"Permission {perm.get('start_time')}–{perm.get('end_time')} covers shift start"}
        if leave.get("state") == "pending":
            return {"decision": "nudge_approver", "rule_id": "ATT-01.L3",
                    "reason": f"{leave.get('leave_type') or 'Leave'} for today is still pending approval"}
        return {"decision": "remind", "rule_id": "ATT-01.R",
                "reason": "No check-in, no leave, no permission after grace period"}

    # ------------------------------------------------ rulebook governance
    @capability("Cases where two scenario rules contradict each other for the same person and day")
    def conflicts(self, day, workflow_id=None) -> List[Dict[str, Any]]:
        wfs = [w for w in self.rt.store.workflows_in_range(day, day, limit=5000) if not w.get("drill")]
        by_emp: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        for w in wfs:
            if w.get("employee_id"):
                by_emp.setdefault(w["employee_id"], {}).setdefault(w["scenario_id"], []).append(w)
        anomaly_members = {m for w in wfs if w["scenario_id"] == "ATT-04" for m in (w.get("context") or {}).get("members", [])}
        out = []
        for emp, sc in sorted(by_emp.items()):
            att01 = sc.get("ATT-01", [])
            escalated = [w for w in att01 if "ESCALATED" in str(w.get("state"))]
            for rule in CONFLICT_RULES:
                hit = rule["when"](sc, att01, escalated, emp in anomaly_members)
                if hit:
                    out.append({"employee_id": emp, "rule_id": rule["id"], "scenarios": rule["scenarios"],
                                "reason": rule["reason"], "workflows": [w["workflow_id"] for w in hit]})
        return out

    @capability("L3 exceptions (excused cases) reused N+ times for the same reason")
    def repeated_exceptions(self, since, min_uses: int = 3, workflow_id=None) -> List[Dict[str, Any]]:
        groups: Dict[tuple, List[Dict[str, Any]]] = {}
        for a in self.rt.store.audit_since("exception.grant", since):
            d = a.get("details") or {}
            groups.setdefault((d.get("scenario_id"), d.get("reason_code")), []).append(
                {"workflow_id": a.get("target"), "employee_id": d.get("employee_id"), "by": a.get("actor"),
                 "note": d.get("note"), "at": a.get("created_at")})
        return [{"scenario_id": s, "reason_code": r, "uses": len(rows), "examples": rows[-5:],
                 "workflow_ids": [x["workflow_id"] for x in rows if x.get("workflow_id")]}
                for (s, r), rows in sorted(groups.items(), key=lambda kv: str(kv[0])) if len(rows) >= min_uses]


# Pairs of rules that should never both fire for one person on one day. When they
# do, an L3 decides which rule wins: they become the human in the loop for the rulebook.
CONFLICT_RULES = [
    {"id": "POL-01.A", "scenarios": ["ATT-01", "ATT-02"],
     "reason": "Flagged for no check-in AND for still being checked in after shift end - the attendance record contradicts itself",
     "when": lambda sc, att01, esc, anomaly: att01 + sc.get("ATT-02", []) if att01 and sc.get("ATT-02") else None},
    {"id": "POL-01.B", "scenarios": ["ATT-01", "FACEAUTH-01"],
     "reason": "Escalated as absent while face verification is failing - may be a device problem, not absence",
     "when": lambda sc, att01, esc, anomaly: esc + sc.get("FACEAUTH-01", []) if esc and sc.get("FACEAUTH-01") else None},
    {"id": "POL-01.C", "scenarios": ["ATT-01", "ATT-04"],
     "reason": "Escalated individually on a day the whole team failed to check in (likely a data issue)",
     "when": lambda sc, att01, esc, anomaly: esc if esc and anomaly else None},
    {"id": "POL-01.D", "scenarios": ["LEV-01", "LEV-03"],
     "reason": "Approver is being pushed to decide a leave that would take the balance negative",
     "when": lambda sc, att01, esc, anomaly: sc.get("LEV-01", []) + sc.get("LEV-03", []) if sc.get("LEV-01") and sc.get("LEV-03") else None},
]


def _dt(v: Any) -> datetime:
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v))
