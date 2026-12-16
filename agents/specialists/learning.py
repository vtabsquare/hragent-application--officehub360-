"""Learning Agent: computes thresholds from history and proposes policy changes.

It never applies them. A suggestion only becomes a live scenario setting when
an L3 approves it in the Operations Room (decide(approve=True, by=...)), which
calls the same store.upsert_scenario(...) the admin toggle uses.

Mechanism (Document 2):
  * derive_outcomes() turns closed workflows into outcome facts (section 3)
  * recompute() learns each target on a training window, gates it with a
    bootstrap CI + minimum delta, and validates it on held-out data:
    Stage A = split-half stability, Stage B = replay against real outcomes
    once enough outcome rows exist for that scope (section 2)
"""
from __future__ import annotations

import random
import zlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core.bus import BaseAgent, capability, jsonable
from ..domain import learning_stats as st

# Workflows that are reports, not cases about a person: no outcome to learn from.
NON_CASE_SCENARIOS = {"EOD-01", "ANL-02", "ANL-03", "LRN-01", "LRN-02", "REQ-01"}  # REQ-01: a person's request, not a case

# Scenarios that try to resolve a case before escalating: only for these does
# "resolved without escalation" measure anything.
LADDER_SCENARIOS = {"ATT-01", "ATT-02", "PRM-01", "LEV-01", "FACEAUTH-01", "TS-05", "PRM-02", "PRJ-01"}

LEARNING_DEFAULTS = {
    "lookback_days": 42, "validation_days": 14, "min_training_samples": 20, "min_validation_samples": 10,
    "min_delta": 5, "validation_stage": "outcome", "recur_window_days": 14, "min_outcome_rows": 8,
}

Obs = List[Tuple[date, float]]


@dataclass
class Target:
    scenario_id: str
    param: str
    scope_type: str                     # 'employee' | 'global'
    statistic: str                      # name, for the reason text
    stat_fn: Callable
    unit: str
    lower: Callable[["LearningAgent", str], float]   # never suggest below this
    upper: float
    observe: Callable[["LearningAgent", date, date], Dict[str, Obs]]   # scope_id -> observations
    current: Callable[["LearningAgent", str], Optional[float]]
    what: str                           # human wording of the observation


# ------------------------------------------------------------ observations
def _arrival_delays(agent: "LearningAgent", start: date, end: date) -> Dict[str, Obs]:
    """Minutes between shift start and the first check-in, per employee and day."""
    rt = agent.rt
    book = rt.repo.shift_book()
    out: Dict[str, Obs] = {}
    for r in rt.repo.attendance_history(None, (end - start).days + 1, end):
        cin = r.get("checkin_at")
        if not cin:
            continue
        shift = book.for_employee(r["employee_id"])
        if not shift.is_working_day(r["date"]):
            continue
        mins = (cin - shift.start_at(r["date"], rt.settings.tz)).total_seconds() / 60
        if -180 <= mins <= 240:  # ignore obviously broken rows (wrong day / overnight data)
            out.setdefault(r["employee_id"], []).append((r["date"], round(mins, 1)))
    return out


def _checkout_overruns(agent: "LearningAgent", start: date, end: date) -> Dict[str, Obs]:
    """Minutes past shift end at check-out, pooled across the organisation."""
    rt = agent.rt
    book = rt.repo.shift_book()
    pooled: Obs = []
    for r in rt.repo.attendance_history(None, (end - start).days + 1, end):
        cout = r.get("checkout_at")
        if not cout:
            continue
        shift = book.for_employee(r["employee_id"])
        mins = (cout - shift.end_at(r["date"], rt.settings.tz)).total_seconds() / 60
        if 0 <= mins <= 240:  # only people who stayed past the end are relevant to the reminder
            pooled.append((r["date"], round(mins, 1)))
    return {"*": pooled}


def _att01_lower(agent: "LearningAgent", emp: str) -> float:
    # The agents' grace may be more lenient than the app's, never stricter:
    # chasing someone the app still counts as on time would be wrong.
    return float(agent.rt.repo.shift_book().for_employee(emp).grace_minutes or 15)


def _att01_current(agent: "LearningAgent", emp: str) -> Optional[float]:
    learned = agent.learned_override("ATT-01", "grace_minutes", emp)
    return float(learned) if learned is not None else _att01_lower(agent, emp)


def _att02_current(agent: "LearningAgent", _scope: str) -> Optional[float]:
    v = agent.rt.scenario_settings("ATT-02").get("after_shift_end_minutes")
    return float(v) if v is not None else None


TARGETS: List[Target] = [
    Target("ATT-01", "grace_minutes", "employee", "90th percentile", st.p90, "min",
           lower=_att01_lower, upper=60, observe=_arrival_delays, current=_att01_current,
           what="check-ins"),
    Target("ATT-02", "after_shift_end_minutes", "global", "90th percentile", st.p90, "min",
           lower=lambda a, s: 10, upper=120, observe=_checkout_overruns, current=_att02_current,
           what="late check-outs"),
]


def _seed(*parts: Any) -> int:
    return zlib.crc32("|".join(str(p) for p in parts).encode())


def _num(v: Any) -> Any:
    return int(v) if isinstance(v, float) and v.is_integer() else v


class LearningAgent(BaseAgent):
    key = "learning"
    name = "Learning Agent"
    role = "Computes thresholds from history and proposes policy changes — never applies them"
    icon = "fa-graduation-cap"
    color = "#eab308"
    watches = ["agents.learned_parameters", "agents.suggestions", "agents.workflow_outcomes",
               "agents.experiences", "agents.assist_feedback", "agents.playbook"]

    # ------------------------------------------------------------ helpers
    def cfg(self, scenario_id: str) -> Dict[str, Any]:
        return {**LEARNING_DEFAULTS, **self.rt.scenario_settings(scenario_id)}

    def learned_override(self, scenario_id: str, param: str, scope_id: str) -> Optional[Any]:
        overrides = (self.rt.scenario_settings(scenario_id).get("learned_overrides") or {}).get(param) or {}
        return overrides.get(scope_id)

    # ========================================================== outcomes
    @capability("Derive outcome facts for newly-closed workflows and recheck pending recurrence windows")
    def derive_outcomes(self, workflow_id=None) -> Dict[str, Any]:
        store = self.rt.store
        written = rechecked = 0
        for wf in store.closed_workflows_without_outcome():
            if wf["scenario_id"] in NON_CASE_SCENARIOS:
                continue
            store.write_outcome(self.outcome_for(wf))
            written += 1
        for row in store.outcomes_due_for_recheck(self.rt.now()):
            self._recheck_recurrence(row)
            rechecked += 1
        return {"derived": written, "rechecked": rechecked}

    def outcome_for(self, wf: Dict[str, Any]) -> Dict[str, Any]:
        steps = self.rt.store.steps(wf["workflow_id"])
        reached = {str(s.get("to_state") or "") for s in steps} | {str(wf.get("state") or "")}
        required_admin = any(s in ("ESCALATED_ADMIN", "ESCALATED") for s in reached)
        required_manager = required_admin or any("ESCALATED_L1" in s or "MANAGER" in s or "APPROVER" in s for s in reached)
        delivered = self._delivered(wf["workflow_id"])
        outcome = str(wf.get("outcome") or "")
        closed_at, created_at = wf.get("closed_at"), wf.get("created_at")
        minutes = int((closed_at - created_at).total_seconds() // 60) if closed_at and created_at else None
        recur = int(self.cfg(wf["scenario_id"]).get("recur_window_days", 14))
        return {
            "workflow_id": wf["workflow_id"], "scenario_id": wf["scenario_id"], "employee_id": wf.get("employee_id"),
            "business_date": _as_date(wf.get("business_date")), "delivered": delivered,
            "responded": outcome.startswith("RESOLVED") or outcome in ("RETURNED", "DECIDED"),
            "resolved_without_escalation": wf.get("status") == "closed" and not required_manager,
            "required_manager": required_manager, "required_admin": required_admin,
            "minutes_to_resolution": minutes, "recur_window_days": recur, "recurred_within_days": None,
            "recheck_after": (closed_at + timedelta(days=recur)) if closed_at else None,
        }

    def _delivered(self, workflow_id: str) -> Optional[bool]:
        notifies = [m for m in self.rt.store.messages_for(workflow_id)
                    if m.get("to_agent") == "communication" and m.get("capability") == "notify"]
        if not notifies:
            return None
        return any((m.get("reply") or {}).get("sent") for m in notifies)

    def _recheck_recurrence(self, row: Dict[str, Any]) -> None:
        bd = _as_date(row.get("business_date"))
        if not bd or not row.get("employee_id"):
            self.rt.store.update_outcome(row["workflow_id"], recheck_after=None)
            return
        window = int(row.get("recur_window_days") or 14)
        later = [w for w in self.rt.store.workflows_in_range(bd + timedelta(days=1), bd + timedelta(days=window),
                                                               employee_id=row["employee_id"],
                                                               scenario_id=row["scenario_id"])
                 if w["workflow_id"] != row["workflow_id"] and not w.get("drill")]
        days = (_as_date(later[0]["business_date"]) - bd).days if later else None
        self.rt.store.update_outcome(row["workflow_id"], recurred_within_days=days, recheck_after=None)

    # ========================================================== recompute
    @capability("Recompute learned parameters for one or all scenarios")
    def recompute(self, scenario_id: Optional[str] = None, workflow_id=None) -> Dict[str, Any]:
        summary = {"targets": 0, "scopes": 0, "insufficient_data": 0, "not_distinguishable": 0, "below_min_delta": 0,
                   "failed_validation": 0, "suggested": 0, "unchanged": 0, "suggestions": []}
        end = self.rt.now().date() - timedelta(days=1)  # complete days only
        for t in TARGETS:
            if scenario_id and t.scenario_id != scenario_id:
                continue
            if t.scenario_id not in self.rt.supervisor.scenarios:
                continue
            summary["targets"] += 1
            cfg = self.cfg(t.scenario_id)
            lookback, valid_days = int(cfg["lookback_days"]), int(cfg["validation_days"])
            start = end - timedelta(days=lookback - 1)
            split = end - timedelta(days=valid_days - 1)  # first validation day
            for scope_id, obs in sorted(t.observe(self, start, end).items()):
                summary["scopes"] += 1
                verdict = self._learn_one(t, cfg, scope_id, obs, start, split, end)
                summary[verdict["result"]] += 1
                if verdict["result"] == "suggested":
                    summary["suggestions"].append(verdict["suggestion_id"])
        return summary

    def _learn_one(self, t: Target, cfg: Dict[str, Any], scope_id: str, obs: Obs, start: date,
                   split: date, end: date) -> Dict[str, Any]:
        obs = sorted(obs)
        train = [v for d, v in obs if start <= d < split]
        valid = [v for d, v in obs if split <= d <= end]
        if len(train) < int(cfg["min_training_samples"]) or len(valid) < int(cfg["min_validation_samples"]):
            return {"result": "insufficient_data"}

        rng = random.Random(_seed(t.scenario_id, t.param, scope_id, end))
        raw = t.stat_fn(train)
        lower = t.lower(self, scope_id)
        candidate = float(round(min(max(raw, lower), t.upper)))
        ci_low, ci_high = st.bootstrap_ci(train, t.stat_fn, rng=rng)
        current = t.current(self, scope_id)

        # Gate 2: the candidate must be distinguishable from what is live.
        if current is not None and ci_low <= current <= ci_high:
            return {"result": "not_distinguishable"}
        # Gate 3: and different enough to matter in the real world.
        if current is not None and abs(candidate - current) < float(cfg["min_delta"]):
            return {"result": "below_min_delta"}

        # Gate 4: validation on held-out data.
        # Stage A: halves must agree within each other's CI, widened by half of
        # min_delta - drift smaller than a meaningful difference is just noise.
        train_in_order = [v for d, v in obs if start <= d < split]
        stage_a = st.split_half(train_in_order, t.stat_fn, tolerance=float(cfg["min_delta"]) / 2, rng=rng)
        stage, result = "structural", {"stage_a": stage_a}
        if not stage_a["stable"]:
            return {"result": "failed_validation"}
        outcome_rows = self.rt.store.outcomes(scenario_id=t.scenario_id,
                                              employee_id=scope_id if t.scope_type == "employee" else None)
        if cfg.get("validation_stage") == "outcome" and len(outcome_rows) >= int(cfg["min_outcome_rows"]):
            stage = "outcome"
            stage_b = self._replay(valid, current, candidate, outcome_rows)
            result["stage_b"] = stage_b
            if not stage_b["passed"]:
                return {"result": "failed_validation"}

        self.rt.store.write_learned_parameter({
            "scenario_id": t.scenario_id, "param": t.param, "scope_type": t.scope_type, "scope_id": scope_id,
            "value": _num(candidate), "training_window": (start, split - timedelta(days=1)),
            "validation_window": (split, end), "training_samples": len(train), "validation_samples": len(valid),
            "ci_low": round(ci_low, 2), "ci_high": round(ci_high, 2),
        })
        if current is not None and candidate == current:
            return {"result": "unchanged"}

        sid = self._write_suggestion(t, scope_id, current, candidate, train, valid, (ci_low, ci_high), raw,
                                     start, split, end, stage, result, outcome_rows, cfg)
        return {"result": "suggested", "suggestion_id": sid} if sid else {"result": "unchanged"}

    def _replay(self, valid: List[float], current: Optional[float], candidate: float,
                outcome_rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Stage B. A case opens when the observation exceeds the threshold (the same
        comparison the detector makes), so replaying the held-out window under both
        values is exact. Projected escalations use this scope's real escalation rate."""
        cur = current if current is not None else 0.0
        opened_cur = sum(1 for v in valid if v > cur)
        opened_cand = sum(1 for v in valid if v > candidate)
        esc_rate = sum(1 for o in outcome_rows if o.get("required_manager")) / max(1, len(outcome_rows))
        mins = sorted(o["minutes_to_resolution"] for o in outcome_rows if o.get("minutes_to_resolution") is not None)
        tolerance = 0.05
        # Neither metric may regress beyond the tolerance: cases opened, and the
        # escalations those cases are projected to produce at this scope's rate.
        checks = {"cases": opened_cand <= opened_cur * (1 + tolerance),
                  "escalations": opened_cand * esc_rate <= opened_cur * esc_rate * (1 + tolerance) + 1e-9}
        passed = all(checks.values())
        return {"passed": passed, "checks": checks, "cases_current": opened_cur, "cases_candidate": opened_cand,
                "escalation_rate": round(esc_rate, 3),
                "escalations_current": round(opened_cur * esc_rate, 1),
                "escalations_candidate": round(opened_cand * esc_rate, 1),
                "median_minutes_to_resolution": mins[len(mins) // 2] if mins else None,
                "outcome_rows": len(outcome_rows)}

    def _write_suggestion(self, t, scope_id, current, candidate, train, valid, ci, raw, start, split, end,
                          stage, result, outcome_rows, cfg) -> Optional[int]:
        store = self.rt.store
        scope_sid = None if t.scope_type == "global" else scope_id
        same_target = [s for s in store.suggestions(limit=500)
                       if (s["scenario_id"], s["param"], s["scope_type"], s.get("scope_id")) ==
                       (t.scenario_id, t.param, t.scope_type, scope_sid)]
        for s in same_target:
            if s["status"] == "pending" and _num(s["suggested_value"]) == _num(candidate):
                return None  # already waiting for an L3
            if s["status"] == "rejected" and _num(s["suggested_value"]) == _num(candidate) and s.get("decided_at") \
                    and _aware_age_days(s["decided_at"], self.rt.now()) < int(cfg.get("reject_cooldown_days", 30)):
                return None  # an L3 said no recently; don't nag
        for s in same_target:
            if s["status"] == "pending":
                store.expire_suggestion(s["id"])  # superseded by fresher evidence

        who = self._scope_label(t, scope_id)
        weeks = max(1, round(((split - start).days) / 7))
        reason = (f"Based on {len(train)} {t.what} over {weeks} weeks{who}, the {t.statistic} is "
                  f"{raw:.0f} {t.unit} (90% CI {ci[0]:.0f}–{ci[1]:.0f}), clearly different from the current "
                  f"{_num(current)} {t.unit}. It held steady across both halves of that period and on "
                  f"{len(valid)} more recent {t.what} that were not used to compute it.")
        if stage == "outcome":
            b = result["stage_b"]
            reason += (f" Over the last {len(outcome_rows)} {t.scenario_id} cases{who}, "
                       f"{b['escalation_rate'] * 100:.0f}% needed a manager; replaying the recent period with "
                       f"{_num(candidate)} {t.unit} opens {b['cases_candidate']} case(s) instead of "
                       f"{b['cases_current']} (about {b['escalations_candidate']} escalations instead of "
                       f"{b['escalations_current']}).")
        evidence = {"statistic": t.statistic, "raw_value": round(raw, 2), "ci_low": round(ci[0], 2),
                    "ci_high": round(ci[1], 2), "training_samples": len(train), "validation_samples": len(valid),
                    "training_window": [start, split - timedelta(days=1)], "validation_window": [split, end],
                    "lower_bound": t.lower(self, scope_id), "upper_bound": t.upper}
        sid = store.create_suggestion(jsonable({
            "scenario_id": t.scenario_id, "param": t.param, "scope_type": t.scope_type, "scope_id": scope_sid,
            "current_value": _num(current), "suggested_value": _num(candidate), "reason": reason,
            "evidence": evidence, "validation_stage": stage, "validation_result": result,
        }))
        self.report(f"Suggestion #{sid}: {t.scenario_id} {t.param}{who} {_num(current)} → {_num(candidate)} "
                    f"({stage} validation) — waiting for L3 review", {"suggestion_id": sid})
        return sid

    def _scope_label(self, t: Target, scope_id: str) -> str:
        if t.scope_type != "employee":
            return " across the organisation"
        prof = next((e for e in self.rt.repo.employees() if e["employee_id"] == scope_id), None)
        return f" for {(prof or {}).get('name') or scope_id} ({scope_id})"

    # ============================================================ review
    @capability("Pending suggestions an L3 has not reviewed yet")
    def pending(self, workflow_id=None) -> List[Dict[str, Any]]:
        return self.rt.store.pending_suggestions()

    @capability("Approve or reject a suggestion; approving writes into agents.scenarios.settings")
    def decide(self, suggestion_id: int, approve: bool, by: str, workflow_id=None) -> Dict[str, Any]:
        if not by:
            raise ValueError("a named reviewer is required")
        s = self.rt.store.get_suggestion(int(suggestion_id))
        if not s:
            return {"ok": False, "error": "not found"}
        if s["status"] != "pending":
            return {"ok": False, "error": f"already {s['status']}"}
        if approve:
            self._apply(s, by)
        row = self.rt.store.decide_suggestion(int(suggestion_id), bool(approve), by)
        self.rt.store.audit(by, "learning.approve" if approve else "learning.reject", f"suggestion:{suggestion_id}",
                            {"scenario_id": s["scenario_id"], "param": s["param"], "scope_type": s["scope_type"],
                             "scope_id": s.get("scope_id"), "from": s.get("current_value"), "to": s["suggested_value"]})
        return {"ok": True, "suggestion": row}

    def _apply(self, s: Dict[str, Any], by: str) -> None:
        sc = self.rt.supervisor.scenarios[s["scenario_id"]]
        row = self.rt.store.scenarios().get(s["scenario_id"]) or {}
        cfg = dict(self.rt.scenario_settings(s["scenario_id"]))
        if s["scope_type"] == "global":
            cfg[s["param"]] = s["suggested_value"]
        else:
            overrides = {k: dict(v) for k, v in (cfg.get("learned_overrides") or {}).items()}
            overrides.setdefault(s["param"], {})[s["scope_id"]] = s["suggested_value"]
            cfg["learned_overrides"] = overrides
        self.rt.store.upsert_scenario(s["scenario_id"], sc.name, bool(row.get("enabled", True)),
                                      bool(row.get("shadow_mode", True)), cfg, by, overwrite=True)

    @capability("Remove an approved per-person learned value (back to the default rule)")
    def revert_override(self, scenario_id: str, param: str, scope_id: str, by: str, workflow_id=None) -> Dict[str, Any]:
        if not by:
            raise ValueError("a named reviewer is required")
        sc = self.rt.supervisor.scenarios.get(scenario_id)
        if not sc:
            return {"ok": False, "error": "unknown scenario"}
        row = self.rt.store.scenarios().get(scenario_id) or {}
        cfg = dict(self.rt.scenario_settings(scenario_id))
        overrides = {k: dict(v) for k, v in (cfg.get("learned_overrides") or {}).items()}
        old = (overrides.get(param) or {}).pop(scope_id, None)
        if old is None:
            return {"ok": False, "error": "no such override"}
        cfg["learned_overrides"] = overrides
        self.rt.store.upsert_scenario(scenario_id, sc.name, bool(row.get("enabled", True)),
                                      bool(row.get("shadow_mode", True)), cfg, by, overwrite=True)
        self.rt.store.audit(by, "learning.revert", f"{scenario_id}:{param}:{scope_id}", {"from": old})
        return {"ok": True, "removed": old}

    # ============================================ learning from corrections (06 plan)
    @capability("Write experiences for cases closed by their own state machine and check 14-day repeats")
    def derive_experiences(self, workflow_id=None) -> Dict[str, Any]:
        return self.rt.loop.derive()

    @capability("Compare many experiences and propose playbook entries for L3 review (never applies them)")
    def learn_from_experiences(self, workflow_id=None) -> Dict[str, Any]:
        from ..learning.learners import learn

        return learn(self.rt)

    @capability("Approve or reject a playbook entry; approving bumps the playbook version")
    def decide_playbook(self, entry_id: int, approve: bool, by: str, workflow_id=None) -> Dict[str, Any]:
        return self.rt.loop.playbook.decide(int(entry_id), bool(approve), by)

    @capability("Roll back one playbook entry: the next case uses the previous rule")
    def retire_playbook(self, entry_id: int, by: str, workflow_id=None) -> Dict[str, Any]:
        return self.rt.loop.playbook.retire(int(entry_id), by)

    @capability("The weekly note to L3: learned, applied, rolled back, and the fix funnel")
    def weekly_note(self, workflow_id=None) -> Dict[str, Any]:
        from ..learning.experience import funnel

        now = self.rt.now()
        since = now - timedelta(days=7)
        rows = self.rt.store.experiences(since=since)
        f = funnel(rows)["total"]
        entries = self.rt.store.playbook_entries(limit=1000)

        def recent(key):
            out = []
            for e in entries:
                v = e.get(key)
                if isinstance(v, str):
                    v = datetime.fromisoformat(v)
                if v is not None and v.tzinfo is None:
                    v = v.replace(tzinfo=now.tzinfo)
                if v is not None and v >= since:
                    out.append(e)
            return out

        learned = [e for e in recent("created_at")]
        applied = [e for e in recent("decided_at") if e["status"] in ("approved", "superseded", "retired") and e.get("version")]
        rolled = [e for e in recent("retired_at") if e["status"] == "retired"]
        line = lambda es: "; ".join(f"#{e['id']} {e['kind']} {e['issue_type']}" for e in es[:6]) or "none"
        return {"title": f"Learning note: {len(learned)} proposed, {len(applied)} applied, {len(rolled)} rolled back",
                "body": (f"In the last 7 days {f['raised']} case(s) were followed up: {f['delivered']} delivered, "
                         f"{f['opened']} opened, {f['fixed']} fixed. Review proposals in the Operations Room, Playbook tab."),
                "facts": [{"label": "Proposed", "value": line(learned)}, {"label": "Applied", "value": line(applied)},
                          {"label": "Rolled back", "value": line(rolled)},
                          {"label": "Playbook version", "value": str(self.rt.store.active_playbook_version())},
                          {"label": "Median minutes to fix", "value": str(f.get("median_minutes_to_fix") or "-")},
                          {"label": "Collecting", "value": self._progress_line()}]}

    def _progress_line(self) -> str:
        """13 plan: "6 of 8 cases collected for timesheet waiting" for the checks closest to their gate."""
        try:
            from ..learning.ready import coverage

            rows = [r for r in coverage(self.rt, 90) if r.get("adapter") and not r.get("only_usefulness")
                    and not r.get("at_gate") and r.get("experiences")]
        except Exception:
            return "-"
        rows.sort(key=lambda r: r["experiences"] / max(1, r["gate"]["experiences"]), reverse=True)
        parts = [f"{r['experiences']} of {r['gate']['experiences']} cases collected for "
                 f"{str(r['issue_type']).replace('_', ' ')} ({r['people']} of {r['gate']['people']} people)"
                 for r in rows[:4]]
        frozen = " Learning is FROZEN." if getattr(self.rt, "loop", None) and self.rt.loop.frozen() else ""
        return ("; ".join(parts) or "no check is part-way to its evidence gate") + frozen

    # ====================================================== exceptions (POL-02)
    @capability("Compare outcomes of excused cases with the rest of their scenario (POL-02 promotion evidence)")
    def exception_effect(self, scenario_id: str, workflow_ids: List[str], min_rows: int = 3,
                         workflow_id=None) -> Dict[str, Any]:
        """Document 2 section 6: an exception is only promoted to a rule if the cases
        that got it had better outcomes than the ones that didn't."""
        ids = set(workflow_ids or [])
        rows = self.rt.store.outcomes(scenario_id=scenario_id)
        excused = [o for o in rows if o["workflow_id"] in ids]
        rest = [o for o in rows if o["workflow_id"] not in ids]

        def rates(rs: List[Dict[str, Any]]) -> Dict[str, Any]:
            judged = [o for o in rs if o.get("recheck_after") is None]
            return {"cases": len(rs), "judged": len(judged),
                    "escalation_pct": _pct(sum(1 for o in rs if o.get("required_manager")), len(rs)),
                    "recurrence_pct": _pct(sum(1 for o in judged if o.get("recurred_within_days") is not None),
                                           len(judged)) if len(judged) >= min_rows else None}

        a, b = rates(excused), rates(rest)
        if a["cases"] < min_rows or b["cases"] < min_rows:
            return {"verdict": "insufficient", "with_exception": a, "without_exception": b}
        diffs = [a["escalation_pct"] - b["escalation_pct"]]
        if a["recurrence_pct"] is not None and b["recurrence_pct"] is not None:
            diffs.append(a["recurrence_pct"] - b["recurrence_pct"])
        verdict = "better" if all(d <= 0 for d in diffs) and any(d < 0 for d in diffs) else "not_better"
        return {"verdict": verdict, "with_exception": a, "without_exception": b}

    # ========================================================== analytics
    @capability("Outcome metrics per scenario: % resolved without escalation, median minutes, recurrence")
    def outcome_metrics(self, since: Optional[date] = None, workflow_id=None) -> Dict[str, Any]:
        rows = self.rt.store.outcomes(since=since)
        by: Dict[str, Dict[str, Any]] = {}
        for o in rows:
            if o["scenario_id"] not in LADDER_SCENARIOS:
                continue  # inform-only scenarios reach a manager by design; a "clean" rate would mislead
            b = by.setdefault(o["scenario_id"], {"cases": 0, "clean": 0, "minutes": [], "recurred": 0, "judged": 0})
            b["cases"] += 1
            b["clean"] += 1 if o.get("resolved_without_escalation") else 0
            if o.get("minutes_to_resolution") is not None:
                b["minutes"].append(o["minutes_to_resolution"])
            if o.get("recheck_after") is None:
                b["judged"] += 1
                b["recurred"] += 1 if o.get("recurred_within_days") is not None else 0
        out = {}
        for sid, b in sorted(by.items()):
            mins = sorted(b["minutes"])
            out[sid] = {"cases": b["cases"],
                        "resolved_without_escalation_pct": round(100 * b["clean"] / b["cases"]) if b["cases"] else None,
                        "median_minutes": mins[len(mins) // 2] if mins else None,
                        "recurrence_pct": round(100 * b["recurred"] / b["judged"]) if b["judged"] else None}
        return out


def _pct(n: int, d: int) -> Optional[int]:
    return round(100 * n / d) if d else None


def _as_date(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def _aware_age_days(then: Any, now: datetime) -> float:
    if isinstance(then, str):
        then = datetime.fromisoformat(then)
    if then.tzinfo is None:
        then = then.replace(tzinfo=now.tzinfo)
    return (now - then).total_seconds() / 86400
