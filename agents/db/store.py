"""Persistence for the agent layer's own data (schema "agents").

Three interchangeable backends:
  * PostgresStore - production, writes only to schema "agents"
  * SqliteStore   - one local file on the agent server (db/sqlite_store.py); the
                    default for the real-data trial so memory survives restarts
  * MemoryStore   - demo mode and tests (nothing leaves the process)
"""
from __future__ import annotations

import copy
import itertools
import json
import threading
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from .pg import Pg

WORKFLOW_FIELDS = ("state", "status", "outcome", "context", "next_action_at", "closed_at", "shadow")
NOTIF_FIELDS = ("status", "email_status", "read_at", "acked_at")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def create_workflow(self, wf: Dict[str, Any]) -> bool: ...
    def get_workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]: ...
    def update_workflow(self, workflow_id: str, **fields) -> None: ...
    def due_workflows(self, now: datetime, limit: int = 200) -> List[Dict[str, Any]]: ...
    def open_workflows(self, scenario_id: Optional[str] = None) -> List[Dict[str, Any]]: ...
    def list_workflows(self, day: Optional[date] = None, status: Optional[str] = None,
                       employee_id: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]: ...
    def add_step(self, workflow_id: str, agent: str, from_state: Optional[str], to_state: Optional[str],
                 summary: str, detail: Optional[Dict[str, Any]] = None) -> None: ...
    def steps(self, workflow_id: str) -> List[Dict[str, Any]]: ...
    def steps_since(self, since_id: int = 0, limit: int = 100) -> List[Dict[str, Any]]: ...
    def log_message(self, msg: Dict[str, Any]) -> int: ...
    def messages_since(self, since_id: int = 0, limit: int = 200) -> List[Dict[str, Any]]: ...
    def messages_for(self, workflow_id: str) -> List[Dict[str, Any]]: ...
    def add_notification(self, n: Dict[str, Any]) -> Optional[int]: ...
    def update_notification(self, notif_id: int, **fields) -> None: ...
    def get_notification(self, notif_id: int) -> Optional[Dict[str, Any]]: ...
    def notifications_for(self, recipient_id: str, limit: int = 30, unread_only: bool = False) -> List[Dict[str, Any]]: ...
    def recent_notifications(self, limit: int = 50) -> List[Dict[str, Any]]: ...
    def notifications_with_status(self, status: str, limit: int = 5000) -> List[Dict[str, Any]]: ...
    def claim_notifications(self, ids: List[int], from_status: str, to_status: str) -> List[int]: ...
    def count_delivered_today(self, recipient_id: str, since: datetime) -> int: ...
    def get_policy(self, key: str, default: Any = None) -> Any: ...
    def set_policy(self, key: str, value: Any, updated_by: str) -> None: ...
    def scenarios(self) -> Dict[str, Dict[str, Any]]: ...
    def upsert_scenario(self, scenario_id: str, name: str, enabled: bool, shadow_mode: bool,
                        settings: Dict[str, Any], updated_by: str, overwrite: bool = True) -> None: ...
    def audit(self, actor: str, action: str, target: Optional[str], details: Optional[Dict[str, Any]] = None) -> None: ...
    def audit_recent(self, limit: int = 50) -> List[Dict[str, Any]]: ...
    def log_llm(self, workflow_id: Optional[str], purpose: str, model: str, ok: bool, latency_ms: int, error: Optional[str]) -> None: ...
    def day_stats(self, day: date, since: datetime) -> Dict[str, Any]: ...
    def try_tick_lock(self) -> bool: return True
    def release_tick_lock(self) -> None: return None

    # ---- self-learning layer (migration 003, Document 2 section 3.5) ----
    def workflows_in_range(self, start: date, end: date, employee_id: Optional[str] = None,
                           scenario_id: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]: ...
    def closed_workflows_without_outcome(self, limit: int = 500) -> List[Dict[str, Any]]: ...
    def write_outcome(self, row: Dict[str, Any]) -> None: ...
    def outcomes_due_for_recheck(self, now: datetime, limit: int = 500) -> List[Dict[str, Any]]: ...
    def update_outcome(self, workflow_id: str, **fields) -> None: ...
    def outcomes(self, scenario_id: Optional[str] = None, employee_id: Optional[str] = None,
                 since: Optional[date] = None) -> List[Dict[str, Any]]: ...
    def write_learned_parameter(self, row: Dict[str, Any]) -> None: ...
    def learned_parameters(self, scenario_id: Optional[str] = None) -> List[Dict[str, Any]]: ...
    def create_suggestion(self, row: Dict[str, Any]) -> int: ...
    def get_suggestion(self, suggestion_id: int) -> Optional[Dict[str, Any]]: ...
    def pending_suggestions(self) -> List[Dict[str, Any]]: ...
    def suggestions(self, status: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]: ...
    def decide_suggestion(self, suggestion_id: int, approve: bool, by: str) -> Optional[Dict[str, Any]]: ...
    def expire_suggestion(self, suggestion_id: int) -> None: ...
    def record_task_assignee(self, task_id: str, assignee: Optional[str]) -> bool: ...
    def task_reassignments(self, min_changes: int = 1) -> Dict[str, int]: ...
    def audit_since(self, action: str, since: datetime) -> List[Dict[str, Any]]: ...

    # ---- learning from corrections (06_LEARNING_FROM_CORRECTIONS_PLAN.md, migration 005) ----
    def write_experience(self, row: Dict[str, Any]) -> bool: ...
    def update_experience(self, workflow_id: str, **fields) -> None: ...
    def get_experience(self, workflow_id: str) -> Optional[Dict[str, Any]]: ...
    def experiences(self, issue_type: Optional[str] = None, module: Optional[str] = None,
                    employee_id: Optional[str] = None, team_id: Optional[str] = None,
                    scenario_id: Optional[str] = None, since: Optional[datetime] = None,
                    limit: int = 5000) -> List[Dict[str, Any]]: ...
    def experiences_due_for_recheck(self, now: datetime, limit: int = 500) -> List[Dict[str, Any]]: ...
    def add_feedback(self, row: Dict[str, Any]) -> int: ...
    def feedback_for(self, workflow_id: Optional[str] = None, employee_id: Optional[str] = None,
                     notification_id: Optional[int] = None) -> List[Dict[str, Any]]: ...
    def playbook_entries(self, status: Optional[str] = None, kind: Optional[str] = None,
                         issue_type: Optional[str] = None, limit: int = 500) -> List[Dict[str, Any]]: ...
    def get_playbook_entry(self, entry_id: int) -> Optional[Dict[str, Any]]: ...
    def create_playbook_entry(self, row: Dict[str, Any]) -> int: ...
    def decide_playbook_entry(self, entry_id: int, approve: bool, by: str,
                              version: Optional[int] = None) -> Optional[Dict[str, Any]]: ...
    def retire_playbook_entry(self, entry_id: int, by: str, status: str = "retired") -> Optional[Dict[str, Any]]: ...

    def active_playbook_version(self) -> int:
        """Bumped on every approve / retire, stamped on each case so behaviour can be traced and replayed."""
        try:
            return int(self.get_policy("learning.playbook_version", 0) or 0)
        except (TypeError, ValueError):
            return 0

    # 13 plan: learning runs, notice exposure, retention and erasure (agents' own data only)
    def log_learning_run(self, row: Dict[str, Any]) -> int: ...
    def learning_runs(self, limit: int = 50) -> List[Dict[str, Any]]: ...
    def upsert_exposure(self, row: Dict[str, Any]) -> None: ...
    def exposures(self, since: Optional[datetime] = None, limit: int = 20000) -> List[Dict[str, Any]]: ...
    def purge_before(self, kind: str, cutoff: datetime) -> int: ...
    def erase_employee(self, employee_id: str) -> Dict[str, int]: ...

    def bump_playbook_version(self, by: str) -> int:
        v = self.active_playbook_version() + 1
        self.set_policy("learning.playbook_version", v, by)
        return v


# experiences hold numbers and categories only: never typed text (plan section 5)
EXPERIENCE_COLUMNS = ("workflow_id", "scenario_id", "module", "issue_type", "employee_id", "team_id", "level",
                      "features", "assist_id", "assist_variant", "playbook_version", "raised_at", "delivered_at",
                      "opened_at", "acted_at", "response", "resolution", "fix_type", "minutes_to_fix",
                      "recurred_within_days", "verified_at", "recheck_after",
                      # 13 plan, section 5.3: where the row came from (live | shadow | backfill) and which adapter
                      # definition produced it ("<scenario>@v<n>"), so learners can keep the sources apart
                      "experience_source", "adapter_version")
EXPERIENCE_SOURCES = ("live", "shadow", "backfill")
# 13 plan, section 5.3: one row per notice (delivered, opened, button, dismissed, no reaction in N days)
EXPOSURE_COLUMNS = ("notification_id", "workflow_id", "scenario_id", "audience", "delivered_at", "opened_at",
                    "button", "dismissed", "no_reaction_days", "updated_at")
# 13 plan, section 5.3: one row per recompute, so "why was nothing learned" can be answered
LEARNING_RUN_COLUMNS = ("id", "at", "experiences", "issue_types", "considered", "proposed", "frozen", "blocked")
EXPERIENCE_FIELDS = tuple(c for c in EXPERIENCE_COLUMNS if c != "workflow_id")
FEEDBACK_ACTIONS = ("opened", "used_assist", "fixed_it", "not_applicable", "later", "approved_overtime")
PLAYBOOK_KINDS = ("assist", "timing", "audience", "escalation_wait", "threshold", "prevention", "retire")

OUTCOME_FIELDS = ("delivered", "responded", "resolved_without_escalation", "required_manager", "required_admin",
                  "minutes_to_resolution", "recurred_within_days", "recur_window_days", "recheck_after")


# ============================================================== memory store
class MemoryStore(Store):
    def __init__(self):
        self._lock = threading.RLock()
        self._wf: Dict[str, Dict[str, Any]] = {}
        self._wf_keys: Dict[str, str] = {}
        self._steps: Dict[str, List[Dict[str, Any]]] = {}
        self._msgs: List[Dict[str, Any]] = []
        self._notifs: List[Dict[str, Any]] = []
        self._notif_keys = set()
        self._policies: Dict[str, Any] = {}
        self._scenarios: Dict[str, Dict[str, Any]] = {}
        self._audit: List[Dict[str, Any]] = []
        self._llm: List[Dict[str, Any]] = []
        self._ids = itertools.count(1)
        self._msg_ids = itertools.count(1)
        self._notif_ids = itertools.count(1)
        self._max_msgs = 5000
        self._outcomes: Dict[str, Dict[str, Any]] = {}
        self._learned: Dict[tuple, Dict[str, Any]] = {}
        self._suggestions: List[Dict[str, Any]] = []
        self._sugg_ids = itertools.count(1)
        self._task_seen: Dict[str, List[Dict[str, Any]]] = {}
        self._experiences: Dict[str, Dict[str, Any]] = {}
        self._feedback: List[Dict[str, Any]] = []
        self._feedback_ids = itertools.count(1)
        self._playbook: List[Dict[str, Any]] = []
        self._playbook_ids = itertools.count(1)
        self._lruns: List[Dict[str, Any]] = []
        self._lrun_ids = itertools.count(1)
        self._exposure: Dict[int, Dict[str, Any]] = {}

    def create_workflow(self, wf):
        with self._lock:
            if wf["idempotency_key"] in self._wf_keys:
                return False
            row = copy.deepcopy(wf)
            now = utcnow()
            row.setdefault("status", "open")
            row.setdefault("created_at", now)
            row.setdefault("updated_at", now)  # only the demo history seeder passes one
            self._wf[row["workflow_id"]] = row
            self._wf_keys[row["idempotency_key"]] = row["workflow_id"]
            return True

    def get_workflow(self, workflow_id):
        with self._lock:
            wf = self._wf.get(workflow_id)
            return copy.deepcopy(wf) if wf else None

    def update_workflow(self, workflow_id, **fields):
        with self._lock:
            wf = self._wf.get(workflow_id)
            if not wf:
                return
            for k, v in fields.items():
                if k in WORKFLOW_FIELDS:
                    wf[k] = copy.deepcopy(v)
            wf["updated_at"] = utcnow()

    def due_workflows(self, now, limit=200):
        with self._lock:
            rows = [copy.deepcopy(w) for w in self._wf.values()
                    if w["status"] == "open" and w.get("next_action_at") and w["next_action_at"] <= now]
        rows.sort(key=lambda w: w["next_action_at"])
        return rows[:limit]

    def open_workflows(self, scenario_id=None):
        with self._lock:
            return [copy.deepcopy(w) for w in self._wf.values()
                    if w["status"] == "open" and (scenario_id is None or w["scenario_id"] == scenario_id)]

    def list_workflows(self, day=None, status=None, employee_id=None, limit=200):
        with self._lock:
            rows = [copy.deepcopy(w) for w in self._wf.values()
                    if (day is None or w["business_date"] == day)
                    and (status is None or w["status"] == status)
                    and (employee_id is None or w.get("employee_id") == employee_id)]
        rows.sort(key=lambda w: w["updated_at"], reverse=True)
        return rows[:limit]

    def add_step(self, workflow_id, agent, from_state, to_state, summary, detail=None):
        with self._lock:
            self._steps.setdefault(workflow_id, []).append({
                "id": next(self._ids), "workflow_id": workflow_id, "agent": agent, "from_state": from_state,
                "to_state": to_state, "summary": summary, "detail": copy.deepcopy(detail or {}), "created_at": utcnow(),
            })

    def steps(self, workflow_id):
        with self._lock:
            return copy.deepcopy(self._steps.get(workflow_id, []))

    def steps_since(self, since_id=0, limit=100):
        with self._lock:
            rows = [copy.deepcopy(st) for lst in self._steps.values() for st in lst if st["id"] > since_id]
        rows.sort(key=lambda r: r["id"])
        return rows[-limit:] if since_id == 0 else rows[:limit]

    def log_message(self, msg):
        with self._lock:
            row = copy.deepcopy(msg)
            row["id"] = next(self._msg_ids)
            row.setdefault("created_at", utcnow())
            self._msgs.append(row)
            if len(self._msgs) > self._max_msgs:
                del self._msgs[: len(self._msgs) - self._max_msgs]
            return row["id"]

    def messages_since(self, since_id=0, limit=200):
        with self._lock:
            rows = [copy.deepcopy(m) for m in self._msgs if m["id"] > since_id]
        return rows[-limit:] if since_id == 0 else rows[:limit]

    def messages_for(self, workflow_id):
        with self._lock:
            return [copy.deepcopy(m) for m in self._msgs if m.get("workflow_id") == workflow_id]

    def add_notification(self, n):
        with self._lock:
            if n["dedupe_key"] in self._notif_keys:
                return None
            row = copy.deepcopy(n)
            row["id"] = next(self._notif_ids)
            row.setdefault("created_at", utcnow())
            row.setdefault("read_at", None)
            row.setdefault("acked_at", None)
            row.setdefault("email_status", None)
            self._notifs.append(row)
            self._notif_keys.add(n["dedupe_key"])
            return row["id"]

    def update_notification(self, notif_id, **fields):
        with self._lock:
            for n in self._notifs:
                if n["id"] == notif_id:
                    for k, v in fields.items():
                        if k in NOTIF_FIELDS:
                            n[k] = v

    def get_notification(self, notif_id):
        with self._lock:
            for n in self._notifs:
                if n["id"] == notif_id:
                    return copy.deepcopy(n)
        return None

    def notifications_for(self, recipient_id, limit=30, unread_only=False):
        with self._lock:
            rows = [copy.deepcopy(n) for n in self._notifs
                    if n["recipient_id"] == recipient_id and n["status"] == "sent"
                    and (not unread_only or n.get("read_at") is None)]
        rows.sort(key=lambda n: n["id"], reverse=True)
        return rows[:limit]

    def recent_notifications(self, limit=50):
        with self._lock:
            rows = [copy.deepcopy(n) for n in self._notifs]
        rows.sort(key=lambda n: n["id"], reverse=True)
        return rows[:limit]

    def notifications_with_status(self, status, limit=5000):
        with self._lock:
            rows = [copy.deepcopy(n) for n in self._notifs if n["status"] == status]
        rows.sort(key=lambda n: n["id"])
        return rows[:limit]

    def claim_notifications(self, ids, from_status, to_status):
        """Atomic compare-and-set: only the caller that finds a notice still in `from_status` gets it."""
        won = []
        with self._lock:
            for n in self._notifs:
                if n["id"] in ids and n["status"] == from_status:
                    self.update_notification(n["id"], status=to_status)
                    won.append(n["id"])
        return won

    def count_delivered_today(self, recipient_id, since):
        with self._lock:
            return sum(1 for n in self._notifs if n["recipient_id"] == recipient_id
                       and n["status"] == "sent" and n["created_at"] >= since)

    def get_policy(self, key, default=None):
        with self._lock:
            return copy.deepcopy(self._policies.get(key, default))

    def set_policy(self, key, value, updated_by):
        with self._lock:
            self._policies[key] = copy.deepcopy(value)

    def scenarios(self):
        with self._lock:
            return copy.deepcopy(self._scenarios)

    def upsert_scenario(self, scenario_id, name, enabled, shadow_mode, settings, updated_by, overwrite=True):
        with self._lock:
            if scenario_id in self._scenarios and not overwrite:
                return
            self._scenarios[scenario_id] = {"scenario_id": scenario_id, "name": name, "enabled": enabled,
                                            "shadow_mode": shadow_mode, "settings": copy.deepcopy(settings),
                                            "updated_by": updated_by, "updated_at": utcnow()}

    def audit(self, actor, action, target, details=None):
        with self._lock:
            self._audit.append({"id": next(self._ids), "actor": actor, "action": action, "target": target,
                                "details": copy.deepcopy(details or {}), "created_at": utcnow()})

    def audit_recent(self, limit=50):
        with self._lock:
            return copy.deepcopy(self._audit[-limit:][::-1])

    def log_llm(self, workflow_id, purpose, model, ok, latency_ms, error):
        with self._lock:
            self._llm.append({"workflow_id": workflow_id, "purpose": purpose, "model": model, "ok": ok,
                              "latency_ms": latency_ms, "error": error, "created_at": utcnow()})

    def day_stats(self, day, since):
        with self._lock:
            wfs = [w for w in self._wf.values() if w["business_date"] == day]
            notifs = [n for n in self._notifs if n["created_at"] >= since]
            msgs = [m for m in self._msgs if m["created_at"] >= since]
            llm = [x for x in self._llm if x["created_at"] >= since]
        return _stats(wfs, notifs, msgs, llm)

    # ------------------------------------------------------- learning layer
    def workflows_in_range(self, start, end, employee_id=None, scenario_id=None, limit=500):
        with self._lock:
            rows = [copy.deepcopy(w) for w in self._wf.values()
                    if start <= w["business_date"] <= end
                    and (employee_id is None or w.get("employee_id") == employee_id)
                    and (scenario_id is None or w["scenario_id"] == scenario_id)]
        rows.sort(key=lambda w: (w["business_date"], w["workflow_id"]))
        return rows[:limit]

    def closed_workflows_without_outcome(self, limit=500):
        with self._lock:
            rows = [copy.deepcopy(w) for w in self._wf.values()
                    if w["status"] == "closed" and not w.get("drill") and w["workflow_id"] not in self._outcomes]
        rows.sort(key=lambda w: w.get("closed_at") or w["updated_at"])
        return rows[:limit]

    def write_outcome(self, row):
        with self._lock:
            r = copy.deepcopy(row)
            r.setdefault("computed_at", utcnow())
            self._outcomes[r["workflow_id"]] = r

    def outcomes_due_for_recheck(self, now, limit=500):
        with self._lock:
            rows = [copy.deepcopy(o) for o in self._outcomes.values()
                    if o.get("recheck_after") is not None and o["recheck_after"] <= now]
        rows.sort(key=lambda o: o["recheck_after"])
        return rows[:limit]

    def update_outcome(self, workflow_id, **fields):
        with self._lock:
            o = self._outcomes.get(workflow_id)
            if o:
                o.update({k: copy.deepcopy(v) for k, v in fields.items() if k in OUTCOME_FIELDS})

    def outcomes(self, scenario_id=None, employee_id=None, since=None):
        with self._lock:
            return [copy.deepcopy(o) for o in self._outcomes.values()
                    if (scenario_id is None or o["scenario_id"] == scenario_id)
                    and (employee_id is None or o.get("employee_id") == employee_id)
                    and (since is None or (o.get("business_date") or since) >= since)]

    def write_learned_parameter(self, row):
        with self._lock:
            key = (row["scenario_id"], row["param"], row["scope_type"], row.get("scope_id"))
            self._learned[key] = {**copy.deepcopy(row), "computed_at": utcnow()}

    def learned_parameters(self, scenario_id=None):
        with self._lock:
            return [copy.deepcopy(r) for r in self._learned.values() if scenario_id is None or r["scenario_id"] == scenario_id]

    def create_suggestion(self, row):
        with self._lock:
            r = copy.deepcopy(row)
            r.update(id=next(self._sugg_ids), status="pending", created_at=utcnow(), decided_by=None, decided_at=None)
            self._suggestions.append(r)
            return r["id"]

    def get_suggestion(self, suggestion_id):
        with self._lock:
            for s in self._suggestions:
                if s["id"] == suggestion_id:
                    return copy.deepcopy(s)
        return None

    def pending_suggestions(self):
        return self.suggestions(status="pending", limit=1000)

    def suggestions(self, status=None, limit=100):
        with self._lock:
            rows = [copy.deepcopy(s) for s in self._suggestions if status is None or s["status"] == status]
        rows.sort(key=lambda s: s["id"], reverse=True)
        return rows[:limit]

    def decide_suggestion(self, suggestion_id, approve, by):
        with self._lock:
            for s in self._suggestions:
                if s["id"] == suggestion_id and s["status"] == "pending":
                    s.update(status="approved" if approve else "rejected", decided_by=by, decided_at=utcnow())
                    return copy.deepcopy(s)
        return None

    def expire_suggestion(self, suggestion_id):
        with self._lock:
            for s in self._suggestions:
                if s["id"] == suggestion_id and s["status"] == "pending":
                    s.update(status="expired", decided_at=utcnow())

    def record_task_assignee(self, task_id, assignee):
        with self._lock:
            seen = self._task_seen.setdefault(task_id, [])
            if seen and seen[-1]["assignee"] == assignee:
                return False
            seen.append({"assignee": assignee, "seen_at": utcnow()})
            return len(seen) > 1

    def task_reassignments(self, min_changes=1):
        with self._lock:
            return {t: len(v) - 1 for t, v in self._task_seen.items() if len(v) - 1 >= min_changes}

    def audit_since(self, action, since):
        with self._lock:
            return [copy.deepcopy(a) for a in self._audit if a["action"] == action and a["created_at"] >= since]

    # ----------------------------------------------- learning from corrections
    def write_experience(self, row):
        with self._lock:
            if row["workflow_id"] in self._experiences:
                return False
            r = {c: copy.deepcopy(row.get(c)) for c in EXPERIENCE_COLUMNS}
            r["features"] = r["features"] or {}
            r["id"] = len(self._experiences) + 1
            self._experiences[r["workflow_id"]] = r
            return True

    def update_experience(self, workflow_id, **fields):
        with self._lock:
            e = self._experiences.get(workflow_id)
            if e:
                e.update({k: copy.deepcopy(v) for k, v in fields.items() if k in EXPERIENCE_FIELDS})

    def get_experience(self, workflow_id):
        with self._lock:
            e = self._experiences.get(workflow_id)
            return copy.deepcopy(e) if e else None

    def experiences(self, issue_type=None, module=None, employee_id=None, team_id=None, scenario_id=None,
                    since=None, limit=5000):
        with self._lock:
            rows = [copy.deepcopy(e) for e in self._experiences.values()
                    if (issue_type is None or e["issue_type"] == issue_type)
                    and (module is None or e["module"] == module)
                    and (employee_id is None or e.get("employee_id") == employee_id)
                    and (team_id is None or e.get("team_id") == team_id)
                    and (scenario_id is None or e["scenario_id"] == scenario_id)
                    and (since is None or (e.get("raised_at") and e["raised_at"] >= since))]
        rows.sort(key=lambda e: e["id"])
        return rows[-limit:]

    def experiences_due_for_recheck(self, now, limit=500):
        with self._lock:
            rows = [copy.deepcopy(e) for e in self._experiences.values()
                    if e.get("recheck_after") is not None and e["recheck_after"] <= now]
        rows.sort(key=lambda e: e["recheck_after"])
        return rows[:limit]

    def add_feedback(self, row):
        with self._lock:
            r = {"notification_id": row.get("notification_id"), "workflow_id": row.get("workflow_id"),
                 "employee_id": row.get("employee_id"), "action": row["action"], "at": row.get("at") or utcnow()}
            r["id"] = next(self._feedback_ids)
            self._feedback.append(r)
            return r["id"]

    def feedback_for(self, workflow_id=None, employee_id=None, notification_id=None):
        with self._lock:
            return [copy.deepcopy(f) for f in self._feedback
                    if (workflow_id is None or f.get("workflow_id") == workflow_id)
                    and (employee_id is None or f.get("employee_id") == employee_id)
                    and (notification_id is None or f.get("notification_id") == notification_id)]

    def playbook_entries(self, status=None, kind=None, issue_type=None, limit=500):
        with self._lock:
            rows = [copy.deepcopy(p) for p in self._playbook
                    if (status is None or p["status"] == status) and (kind is None or p["kind"] == kind)
                    and (issue_type is None or p["issue_type"] == issue_type)]
        rows.sort(key=lambda p: p["id"], reverse=True)
        return rows[:limit]

    def get_playbook_entry(self, entry_id):
        with self._lock:
            for p in self._playbook:
                if p["id"] == entry_id:
                    return copy.deepcopy(p)
        return None

    def create_playbook_entry(self, row):
        with self._lock:
            r = copy.deepcopy(row)
            r.update(id=next(self._playbook_ids), status="proposed", version=None, created_at=r.get("created_at") or utcnow(),
                     decided_by=None, decided_at=None, retired_at=None)
            r.setdefault("scope_id", "")
            self._playbook.append(r)
            return r["id"]

    def decide_playbook_entry(self, entry_id, approve, by, version=None):
        with self._lock:
            for p in self._playbook:
                if p["id"] == entry_id and p["status"] == "proposed":
                    p.update(status="approved" if approve else "rejected", decided_by=by, decided_at=utcnow(),
                             version=version if approve else None)
                    return copy.deepcopy(p)
        return None

    def retire_playbook_entry(self, entry_id, by, status="retired"):
        with self._lock:
            for p in self._playbook:
                if p["id"] == entry_id and p["status"] in ("approved", "proposed"):
                    p.update(status=status, retired_at=utcnow(), decided_by=p.get("decided_by") or by)
                    return copy.deepcopy(p)
        return None


def _memory_13(cls):
    """13 plan additions for MemoryStore (and so SqliteStore, which is a MemoryStore)."""

    def log_learning_run(self, row):
        with self._lock:
            r = {c: copy.deepcopy(row.get(c)) for c in LEARNING_RUN_COLUMNS}
            r["id"], r["at"] = next(self._lrun_ids), row.get("at") or utcnow()
            r["blocked"] = r["blocked"] or []
            self._lruns.append(r)
            return r["id"]

    def learning_runs(self, limit=50):
        with self._lock:
            return [copy.deepcopy(r) for r in self._lruns[-limit:]][::-1]

    def upsert_exposure(self, row):
        with self._lock:
            nid = int(row["notification_id"])
            cur = self._exposure.get(nid, {})
            self._exposure[nid] = {**cur, **{c: copy.deepcopy(row.get(c, cur.get(c))) for c in EXPOSURE_COLUMNS}}

    def exposures(self, since=None, limit=20000):
        with self._lock:
            rows = [copy.deepcopy(e) for e in self._exposure.values()
                    if since is None or (e.get("delivered_at") and e["delivered_at"] >= since)]
        rows.sort(key=lambda e: e["notification_id"])
        return rows[-limit:]

    def purge_before(self, kind, cutoff):
        with self._lock:
            if kind == "experiences":
                gone = [k for k, e in self._experiences.items() if e.get("raised_at") and e["raised_at"] < cutoff]
                for k in gone:
                    del self._experiences[k]
            elif kind == "exposure":
                gone = [k for k, e in self._exposure.items() if (e.get("delivered_at") or e.get("updated_at")) and
                        (e.get("delivered_at") or e.get("updated_at")) < cutoff]
                for k in gone:
                    del self._exposure[k]
            elif kind == "learning_runs":
                gone = [r for r in self._lruns if r["at"] < cutoff]
                self._lruns = [r for r in self._lruns if r["at"] >= cutoff]
            else:
                raise ValueError(f"unknown kind {kind!r}")
            return len(gone)

    def erase_employee(self, employee_id):
        """Leaver or erasure request: their experiences and outcomes lose the employee id (group counts stay),
        their button presses and per-person learned values are deleted, entries scoped to them are retired."""
        out = {"experiences": 0, "outcomes": 0, "feedback": 0, "learned_parameters": 0, "playbook": 0}
        with self._lock:
            for e in self._experiences.values():
                if e.get("employee_id") == employee_id:
                    e["employee_id"] = None
                    out["experiences"] += 1
            for o in self._outcomes.values():
                if o.get("employee_id") == employee_id:
                    o["employee_id"] = None
                    out["outcomes"] += 1
            keep = [f for f in self._feedback if f.get("employee_id") != employee_id]
            out["feedback"] = len(self._feedback) - len(keep)
            self._feedback = keep
            gone = [k for k, r in self._learned.items() if r.get("scope_type") == "employee" and r.get("scope_id") == employee_id]
            for k in gone:
                del self._learned[k]
            out["learned_parameters"] = len(gone)
            ids = [e["id"] for e in self._playbook if e["scope_type"] == "employee" and e.get("scope_id") == employee_id
                   and e["status"] in ("approved", "proposed")]
        for pid in ids:
            self.retire_playbook_entry(pid, "erasure", status="retired")
        out["playbook"] = len(ids)
        return out

    for fn in (log_learning_run, learning_runs, upsert_exposure, exposures, purge_before, erase_employee):
        setattr(cls, fn.__name__, fn)
    return cls


_memory_13(MemoryStore)


def _stats(wfs, notifs, msgs, llm):
    by_outcome: Dict[str, int] = {}
    by_scenario: Dict[str, int] = {}
    for w in wfs:
        by_scenario[w["scenario_id"]] = by_scenario.get(w["scenario_id"], 0) + 1
        if w.get("outcome"):
            by_outcome[w["outcome"]] = by_outcome.get(w["outcome"], 0) + 1
    lat = [m.get("latency_ms") or 0 for m in msgs if m.get("latency_ms") is not None]
    return {
        "workflows_total": len(wfs),
        "workflows_open": sum(1 for w in wfs if w["status"] == "open"),
        "escalations": sum(1 for w in wfs if "ESCALATED" in str(w.get("state")) or (w.get("context") or {}).get("escalated")),
        "by_outcome": by_outcome,
        "by_scenario": by_scenario,
        "notifications_sent": sum(1 for n in notifs if n["status"] == "sent"),
        "notifications_suppressed": sum(1 for n in notifs if n["status"] == "suppressed"),
        "emails_sent": sum(1 for n in notifs if n.get("email_status") == "sent"),
        "agent_messages": len(msgs),
        "avg_latency_ms": round(sum(lat) / len(lat), 1) if lat else 0,
        "llm_calls": len(llm),
    }


# ============================================================ postgres store
def _j(v: Any) -> str:
    return json.dumps(v, default=str)


class PostgresStore(Store):
    LOCK_KEY = 736_100_360  # arbitrary constant for pg_try_advisory_lock

    def __init__(self, pg: Pg):
        self.pg = pg

    def create_workflow(self, wf):
        n = self.pg.execute(
            """INSERT INTO agents.workflows (workflow_id, scenario_id, employee_id, business_date, state, status,
                   shadow, drill, context, next_action_at, idempotency_key)
               VALUES (%s,%s,%s,%s,%s,'open',%s,%s,%s::jsonb,%s,%s)
               ON CONFLICT (idempotency_key) DO NOTHING""",
            (wf["workflow_id"], wf["scenario_id"], wf.get("employee_id"), wf["business_date"], wf["state"],
             wf.get("shadow", True), wf.get("drill", False), _j(wf.get("context", {})), wf.get("next_action_at"),
             wf["idempotency_key"]),
        )
        return bool(n)

    def get_workflow(self, workflow_id):
        return self.pg.one("SELECT * FROM agents.workflows WHERE workflow_id=%s", (workflow_id,))

    def update_workflow(self, workflow_id, **fields):
        sets, vals = [], []
        for k, v in fields.items():
            if k not in WORKFLOW_FIELDS:
                continue
            if k == "context":
                sets.append("context=%s::jsonb")
                vals.append(_j(v))
            else:
                sets.append(f"{k}=%s")
                vals.append(v)
        if not sets:
            return
        sets.append("updated_at=now()")
        vals.append(workflow_id)
        self.pg.execute(f"UPDATE agents.workflows SET {', '.join(sets)} WHERE workflow_id=%s", vals)

    def due_workflows(self, now, limit=200):
        return self.pg.all(
            """SELECT * FROM agents.workflows WHERE status='open' AND next_action_at <= %s
               ORDER BY next_action_at LIMIT %s""", (now, limit))

    def open_workflows(self, scenario_id=None):
        if scenario_id:
            return self.pg.all("SELECT * FROM agents.workflows WHERE status='open' AND scenario_id=%s", (scenario_id,))
        return self.pg.all("SELECT * FROM agents.workflows WHERE status='open'")

    def list_workflows(self, day=None, status=None, employee_id=None, limit=200):
        where, vals = ["TRUE"], []
        if day:
            where.append("business_date=%s"); vals.append(day)
        if status:
            where.append("status=%s"); vals.append(status)
        if employee_id:
            where.append("employee_id=%s"); vals.append(employee_id)
        vals.append(limit)
        return self.pg.all(f"SELECT * FROM agents.workflows WHERE {' AND '.join(where)} ORDER BY updated_at DESC LIMIT %s", vals)

    def add_step(self, workflow_id, agent, from_state, to_state, summary, detail=None):
        self.pg.execute(
            """INSERT INTO agents.workflow_steps (workflow_id, agent, from_state, to_state, summary, detail)
               VALUES (%s,%s,%s,%s,%s,%s::jsonb)""", (workflow_id, agent, from_state, to_state, summary, _j(detail or {})))

    def steps(self, workflow_id):
        return self.pg.all("SELECT * FROM agents.workflow_steps WHERE workflow_id=%s ORDER BY id", (workflow_id,))

    def steps_since(self, since_id=0, limit=100):
        if since_id == 0:
            return self.pg.all("SELECT * FROM agents.workflow_steps ORDER BY id DESC LIMIT %s", (limit,))[::-1]
        return self.pg.all("SELECT * FROM agents.workflow_steps WHERE id > %s ORDER BY id LIMIT %s", (since_id, limit))

    def log_message(self, msg):
        row = self.pg.one(
            """INSERT INTO agents.agent_messages (workflow_id, from_agent, to_agent, kind, capability, payload,
                   reply, ok, error, latency_ms)
               VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s,%s) RETURNING id""",
            (msg.get("workflow_id"), msg["from_agent"], msg["to_agent"], msg.get("kind", "request"), msg["capability"],
             _j(msg.get("payload", {})), _j(msg.get("reply")), msg.get("ok", True), msg.get("error"), msg.get("latency_ms")))
        return row["id"]

    def messages_since(self, since_id=0, limit=200):
        if since_id == 0:
            rows = self.pg.all("SELECT * FROM agents.agent_messages ORDER BY id DESC LIMIT %s", (limit,))
            return rows[::-1]
        return self.pg.all("SELECT * FROM agents.agent_messages WHERE id > %s ORDER BY id LIMIT %s", (since_id, limit))

    def messages_for(self, workflow_id):
        return self.pg.all("SELECT * FROM agents.agent_messages WHERE workflow_id=%s ORDER BY id", (workflow_id,))

    def add_notification(self, n):
        row = self.pg.one(
            """INSERT INTO agents.notifications (workflow_id, recipient_id, recipient_name, recipient_email, audience,
                   severity, title, body, facts, channels, status, dedupe_key)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s)
               ON CONFLICT (dedupe_key) DO NOTHING RETURNING id""",
            (n.get("workflow_id"), n["recipient_id"], n.get("recipient_name"), n.get("recipient_email"),
             n.get("audience", "employee"), n.get("severity", "info"), n["title"], n["body"], _j(n.get("facts", [])),
             list(n.get("channels", ["in_app"])), n.get("status", "queued"), n["dedupe_key"]))
        return row["id"] if row else None

    def update_notification(self, notif_id, **fields):
        sets, vals = [], []
        for k, v in fields.items():
            if k in NOTIF_FIELDS:
                sets.append(f"{k}=%s"); vals.append(v)
        if sets:
            vals.append(notif_id)
            self.pg.execute(f"UPDATE agents.notifications SET {', '.join(sets)} WHERE id=%s", vals)

    def get_notification(self, notif_id):
        return self.pg.one("SELECT * FROM agents.notifications WHERE id=%s", (notif_id,))

    def notifications_for(self, recipient_id, limit=30, unread_only=False):
        extra = " AND read_at IS NULL" if unread_only else ""
        return self.pg.all(
            f"""SELECT * FROM agents.notifications WHERE recipient_id=%s AND status='sent'{extra}
                ORDER BY id DESC LIMIT %s""", (recipient_id, limit))

    def recent_notifications(self, limit=50):
        return self.pg.all("SELECT * FROM agents.notifications ORDER BY id DESC LIMIT %s", (limit,))

    def notifications_with_status(self, status, limit=5000):
        return self.pg.all("SELECT * FROM agents.notifications WHERE status=%s ORDER BY id LIMIT %s", (status, limit))

    def claim_notifications(self, ids, from_status, to_status):
        if not ids:
            return []
        rows = self.pg.all("UPDATE agents.notifications SET status=%s WHERE id = ANY(%s) AND status=%s RETURNING id",
                           (to_status, list(ids), from_status))
        return [r["id"] for r in rows]

    def count_delivered_today(self, recipient_id, since):
        r = self.pg.one("""SELECT count(*) AS c FROM agents.notifications
                           WHERE recipient_id=%s AND status='sent' AND created_at >= %s""", (recipient_id, since))
        return int(r["c"]) if r else 0

    def get_policy(self, key, default=None):
        r = self.pg.one("SELECT value FROM agents.policies WHERE key=%s", (key,))
        return r["value"] if r else default

    def set_policy(self, key, value, updated_by):
        self.pg.execute(
            """INSERT INTO agents.policies (key, value, updated_by) VALUES (%s,%s::jsonb,%s)
               ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_by=EXCLUDED.updated_by, updated_at=now()""",
            (key, _j(value), updated_by))

    def scenarios(self):
        return {r["scenario_id"]: r for r in self.pg.all("SELECT * FROM agents.scenarios")}

    def upsert_scenario(self, scenario_id, name, enabled, shadow_mode, settings, updated_by, overwrite=True):
        conflict = ("DO UPDATE SET name=EXCLUDED.name, enabled=EXCLUDED.enabled, shadow_mode=EXCLUDED.shadow_mode, "
                    "settings=EXCLUDED.settings, updated_by=EXCLUDED.updated_by, updated_at=now()") if overwrite else "DO NOTHING"
        self.pg.execute(
            f"""INSERT INTO agents.scenarios (scenario_id, name, enabled, shadow_mode, settings, updated_by)
                VALUES (%s,%s,%s,%s,%s::jsonb,%s) ON CONFLICT (scenario_id) {conflict}""",
            (scenario_id, name, enabled, shadow_mode, _j(settings), updated_by))

    def audit(self, actor, action, target, details=None):
        self.pg.execute("INSERT INTO agents.audit_log (actor, action, target, details) VALUES (%s,%s,%s,%s::jsonb)",
                        (actor, action, target, _j(details or {})))

    def audit_recent(self, limit=50):
        return self.pg.all("SELECT * FROM agents.audit_log ORDER BY id DESC LIMIT %s", (limit,))

    def log_llm(self, workflow_id, purpose, model, ok, latency_ms, error):
        self.pg.execute("""INSERT INTO agents.llm_calls (workflow_id, purpose, model, ok, latency_ms, error)
                           VALUES (%s,%s,%s,%s,%s,%s)""", (workflow_id, purpose, model, ok, latency_ms, error))

    def day_stats(self, day, since):
        wfs = self.pg.all("SELECT scenario_id, state, status, outcome, context FROM agents.workflows WHERE business_date=%s", (day,))
        notifs = self.pg.all("SELECT status, email_status, created_at FROM agents.notifications WHERE created_at >= %s", (since,))
        msgs = self.pg.all("SELECT latency_ms, created_at FROM agents.agent_messages WHERE created_at >= %s", (since,))
        llm = self.pg.all("SELECT ok, created_at FROM agents.llm_calls WHERE created_at >= %s", (since,))
        return _stats(wfs, notifs, msgs, llm)

    # ------------------------------------------------------- learning layer
    def workflows_in_range(self, start, end, employee_id=None, scenario_id=None, limit=500):
        where, vals = ["business_date BETWEEN %s AND %s"], [start, end]
        if employee_id:
            where.append("employee_id=%s"); vals.append(employee_id)
        if scenario_id:
            where.append("scenario_id=%s"); vals.append(scenario_id)
        vals.append(limit)
        return self.pg.all(f"SELECT * FROM agents.workflows WHERE {' AND '.join(where)} "
                           "ORDER BY business_date, workflow_id LIMIT %s", vals)

    def closed_workflows_without_outcome(self, limit=500):
        return self.pg.all(
            """SELECT w.* FROM agents.workflows w
                 LEFT JOIN agents.workflow_outcomes o ON o.workflow_id = w.workflow_id
                WHERE w.status='closed' AND NOT w.drill AND o.workflow_id IS NULL
                ORDER BY w.closed_at NULLS FIRST LIMIT %s""", (limit,))

    def write_outcome(self, row):
        self.pg.execute(
            """INSERT INTO agents.workflow_outcomes (workflow_id, scenario_id, employee_id, business_date, delivered,
                   responded, resolved_without_escalation, required_manager, required_admin, minutes_to_resolution,
                   recurred_within_days, recur_window_days, recheck_after)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (workflow_id) DO NOTHING""",
            (row["workflow_id"], row["scenario_id"], row.get("employee_id"), row.get("business_date"),
             row.get("delivered"), row.get("responded"), row.get("resolved_without_escalation"),
             row.get("required_manager"), row.get("required_admin"), row.get("minutes_to_resolution"),
             row.get("recurred_within_days"), row.get("recur_window_days", 14), row.get("recheck_after")))

    def outcomes_due_for_recheck(self, now, limit=500):
        return self.pg.all("""SELECT * FROM agents.workflow_outcomes WHERE recheck_after IS NOT NULL
                              AND recheck_after <= %s ORDER BY recheck_after LIMIT %s""", (now, limit))

    def update_outcome(self, workflow_id, **fields):
        sets, vals = [], []
        for k, v in fields.items():
            if k in OUTCOME_FIELDS:
                sets.append(f"{k}=%s"); vals.append(v)
        if sets:
            vals.append(workflow_id)
            self.pg.execute(f"UPDATE agents.workflow_outcomes SET {', '.join(sets)} WHERE workflow_id=%s", vals)

    def outcomes(self, scenario_id=None, employee_id=None, since=None):
        where, vals = ["TRUE"], []
        if scenario_id:
            where.append("scenario_id=%s"); vals.append(scenario_id)
        if employee_id:
            where.append("employee_id=%s"); vals.append(employee_id)
        if since:
            where.append("business_date >= %s"); vals.append(since)
        return self.pg.all(f"SELECT * FROM agents.workflow_outcomes WHERE {' AND '.join(where)}", vals)

    def write_learned_parameter(self, row):
        self.pg.execute(
            """INSERT INTO agents.learned_parameters (scenario_id, param, scope_type, scope_id, value, training_window,
                   validation_window, training_samples, validation_samples, ci_low, ci_high)
               VALUES (%s,%s,%s,%s,%s::jsonb,daterange(%s,%s,'[]'),daterange(%s,%s,'[]'),%s,%s,%s,%s)
               ON CONFLICT (scenario_id, param, scope_type, scope_id) DO UPDATE SET value=EXCLUDED.value,
                   training_window=EXCLUDED.training_window, validation_window=EXCLUDED.validation_window,
                   training_samples=EXCLUDED.training_samples, validation_samples=EXCLUDED.validation_samples,
                   ci_low=EXCLUDED.ci_low, ci_high=EXCLUDED.ci_high, computed_at=now()""",
            (row["scenario_id"], row["param"], row["scope_type"], row.get("scope_id") or "", _j(row["value"]),
             row["training_window"][0], row["training_window"][1], row["validation_window"][0],
             row["validation_window"][1], row["training_samples"], row["validation_samples"],
             row.get("ci_low"), row.get("ci_high")))

    def learned_parameters(self, scenario_id=None):
        if scenario_id:
            return self.pg.all("SELECT * FROM agents.learned_parameters WHERE scenario_id=%s", (scenario_id,))
        return self.pg.all("SELECT * FROM agents.learned_parameters")

    def create_suggestion(self, row):
        r = self.pg.one(
            """INSERT INTO agents.suggestions (scenario_id, param, scope_type, scope_id, current_value, suggested_value,
                   reason, evidence, validation_stage, validation_result)
               VALUES (%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s::jsonb,%s,%s::jsonb) RETURNING id""",
            (row["scenario_id"], row["param"], row["scope_type"], row.get("scope_id"), _j(row.get("current_value")),
             _j(row["suggested_value"]), row["reason"], _j(row.get("evidence", {})),
             row.get("validation_stage", "structural"), _j(row.get("validation_result", {}))))
        return r["id"]

    def get_suggestion(self, suggestion_id):
        return self.pg.one("SELECT * FROM agents.suggestions WHERE id=%s", (suggestion_id,))

    def pending_suggestions(self):
        return self.suggestions(status="pending", limit=1000)

    def suggestions(self, status=None, limit=100):
        if status:
            return self.pg.all("SELECT * FROM agents.suggestions WHERE status=%s ORDER BY id DESC LIMIT %s", (status, limit))
        return self.pg.all("SELECT * FROM agents.suggestions ORDER BY id DESC LIMIT %s", (limit,))

    def decide_suggestion(self, suggestion_id, approve, by):
        return self.pg.one(
            """UPDATE agents.suggestions SET status=%s, decided_by=%s, decided_at=now()
                WHERE id=%s AND status='pending' RETURNING *""",
            ("approved" if approve else "rejected", by, suggestion_id))

    def expire_suggestion(self, suggestion_id):
        self.pg.execute("UPDATE agents.suggestions SET status='expired', decided_at=now() WHERE id=%s AND status='pending'",
                        (suggestion_id,))

    def record_task_assignee(self, task_id, assignee):
        last = self.pg.one("""SELECT assignee FROM agents.task_assignments WHERE task_id=%s
                              ORDER BY id DESC LIMIT 1""", (task_id,))
        if last is not None and last["assignee"] == assignee:
            return False
        self.pg.execute("INSERT INTO agents.task_assignments (task_id, assignee) VALUES (%s,%s)", (task_id, assignee))
        return last is not None

    def task_reassignments(self, min_changes=1):
        rows = self.pg.all("""SELECT task_id, count(*) - 1 AS n FROM agents.task_assignments
                              GROUP BY task_id HAVING count(*) - 1 >= %s""", (min_changes,))
        return {r["task_id"]: int(r["n"]) for r in rows}

    def audit_since(self, action, since):
        return self.pg.all("SELECT * FROM agents.audit_log WHERE action=%s AND created_at >= %s ORDER BY id",
                           (action, since))

    # ----------------------------------------------- learning from corrections (migration 005)
    def write_experience(self, row):
        cols = list(EXPERIENCE_COLUMNS)
        vals = [_j(row.get(c) or {}) if c == "features" else row.get(c) for c in cols]
        marks = ",".join("%s::jsonb" if c == "features" else "%s" for c in cols)
        n = self.pg.execute(f"INSERT INTO agents.experiences ({','.join(cols)}) VALUES ({marks}) "
                            "ON CONFLICT (workflow_id) DO NOTHING", vals)
        return bool(n)

    def update_experience(self, workflow_id, **fields):
        sets, vals = [], []
        for k, v in fields.items():
            if k not in EXPERIENCE_FIELDS:
                continue
            if k == "features":
                sets.append("features=%s::jsonb"); vals.append(_j(v or {}))
            else:
                sets.append(f"{k}=%s"); vals.append(v)
        if sets:
            vals.append(workflow_id)
            self.pg.execute(f"UPDATE agents.experiences SET {', '.join(sets)} WHERE workflow_id=%s", vals)

    def get_experience(self, workflow_id):
        return self.pg.one("SELECT * FROM agents.experiences WHERE workflow_id=%s", (workflow_id,))

    def experiences(self, issue_type=None, module=None, employee_id=None, team_id=None, scenario_id=None,
                    since=None, limit=5000):
        where, vals = ["TRUE"], []
        for col, v in (("issue_type", issue_type), ("module", module), ("employee_id", employee_id),
                       ("team_id", team_id), ("scenario_id", scenario_id)):
            if v is not None:
                where.append(f"{col}=%s"); vals.append(v)
        if since is not None:
            where.append("raised_at >= %s"); vals.append(since)
        vals.append(limit)
        rows = self.pg.all(f"SELECT * FROM agents.experiences WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT %s", vals)
        return rows[::-1]

    def experiences_due_for_recheck(self, now, limit=500):
        return self.pg.all("""SELECT * FROM agents.experiences WHERE recheck_after IS NOT NULL AND recheck_after <= %s
                              ORDER BY recheck_after LIMIT %s""", (now, limit))

    def add_feedback(self, row):
        r = self.pg.one("""INSERT INTO agents.assist_feedback (notification_id, workflow_id, employee_id, action)
                           VALUES (%s,%s,%s,%s) RETURNING id""",
                        (row.get("notification_id"), row.get("workflow_id"), row.get("employee_id"), row["action"]))
        return r["id"]

    def feedback_for(self, workflow_id=None, employee_id=None, notification_id=None):
        where, vals = ["TRUE"], []
        for col, v in (("workflow_id", workflow_id), ("employee_id", employee_id), ("notification_id", notification_id)):
            if v is not None:
                where.append(f"{col}=%s"); vals.append(v)
        return self.pg.all(f"SELECT * FROM agents.assist_feedback WHERE {' AND '.join(where)} ORDER BY id", vals)

    def playbook_entries(self, status=None, kind=None, issue_type=None, limit=500):
        where, vals = ["TRUE"], []
        for col, v in (("status", status), ("kind", kind), ("issue_type", issue_type)):
            if v is not None:
                where.append(f"{col}=%s"); vals.append(v)
        vals.append(limit)
        return self.pg.all(f"SELECT * FROM agents.playbook WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT %s", vals)

    def get_playbook_entry(self, entry_id):
        return self.pg.one("SELECT * FROM agents.playbook WHERE id=%s", (entry_id,))

    def create_playbook_entry(self, row):
        r = self.pg.one(
            """INSERT INTO agents.playbook (kind, issue_type, scope_type, scope_id, recommendation, evidence, reason)
               VALUES (%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s) RETURNING id""",
            (row["kind"], row["issue_type"], row["scope_type"], row.get("scope_id") or "", _j(row["recommendation"]),
             _j(row.get("evidence", {})), row["reason"]))
        return r["id"]

    def decide_playbook_entry(self, entry_id, approve, by, version=None):
        return self.pg.one(
            """UPDATE agents.playbook SET status=%s, decided_by=%s, decided_at=now(), version=%s
                WHERE id=%s AND status='proposed' RETURNING *""",
            ("approved" if approve else "rejected", by, version if approve else None, entry_id))

    def retire_playbook_entry(self, entry_id, by, status="retired"):
        return self.pg.one(
            """UPDATE agents.playbook SET status=%s, retired_at=now(), decided_by=COALESCE(decided_by, %s)
                WHERE id=%s AND status IN ('approved','proposed') RETURNING *""", (status, by, entry_id))

    # ----------------------------------------------- 13 plan (migration 007)
    def log_learning_run(self, row):
        r = self.pg.one(
            """INSERT INTO agents.learning_runs (at, experiences, issue_types, considered, proposed, frozen, blocked)
               VALUES (COALESCE(%s, now()),%s,%s,%s,%s,%s,%s::jsonb) RETURNING id""",
            (row.get("at"), row.get("experiences"), row.get("issue_types"), row.get("considered"), row.get("proposed"),
             bool(row.get("frozen")), _j(row.get("blocked") or [])))
        return r["id"]

    def learning_runs(self, limit=50):
        return self.pg.all("SELECT * FROM agents.learning_runs ORDER BY id DESC LIMIT %s", (limit,))

    def upsert_exposure(self, row):
        cols = [c for c in EXPOSURE_COLUMNS if c in row]
        sets = ", ".join(f"{c}=EXCLUDED.{c}" for c in cols if c != "notification_id")
        self.pg.execute(f"INSERT INTO agents.notice_exposure ({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))}) "
                        f"ON CONFLICT (notification_id) DO UPDATE SET {sets}", [row[c] for c in cols])

    def exposures(self, since=None, limit=20000):
        if since is None:
            rows = self.pg.all("SELECT * FROM agents.notice_exposure ORDER BY notification_id DESC LIMIT %s", (limit,))
        else:
            rows = self.pg.all("""SELECT * FROM agents.notice_exposure WHERE delivered_at >= %s
                                  ORDER BY notification_id DESC LIMIT %s""", (since, limit))
        return rows[::-1]

    PURGE = {"experiences": ("agents.experiences", "raised_at"),
             "exposure": ("agents.notice_exposure", "COALESCE(delivered_at, updated_at)"),
             "learning_runs": ("agents.learning_runs", "at")}

    def purge_before(self, kind, cutoff):
        if kind not in self.PURGE:
            raise ValueError(f"unknown kind {kind!r}")
        table, col = self.PURGE[kind]
        return int(self.pg.execute(f"DELETE FROM {table} WHERE {col} < %s", (cutoff,)) or 0)

    def erase_employee(self, employee_id):
        out = {"experiences": self.pg.execute("UPDATE agents.experiences SET employee_id=NULL WHERE employee_id=%s",
                                              (employee_id,)),
               "outcomes": self.pg.execute("UPDATE agents.workflow_outcomes SET employee_id=NULL WHERE employee_id=%s",
                                           (employee_id,)),
               "feedback": self.pg.execute("DELETE FROM agents.assist_feedback WHERE employee_id=%s", (employee_id,)),
               "learned_parameters": self.pg.execute(
                   "DELETE FROM agents.learned_parameters WHERE scope_type='employee' AND scope_id=%s", (employee_id,)),
               "playbook": self.pg.execute(
                   """UPDATE agents.playbook SET status='retired', retired_at=now(), decided_by=COALESCE(decided_by,'erasure')
                      WHERE scope_type='employee' AND scope_id=%s AND status IN ('approved','proposed')""", (employee_id,))}
        return {k: int(v or 0) for k, v in out.items()}

    def try_tick_lock(self):
        r = self.pg.one("SELECT pg_try_advisory_lock(%s) AS ok", (self.LOCK_KEY,))
        return bool(r and r["ok"])

    def release_tick_lock(self):
        try:
            self.pg.execute("SELECT pg_advisory_unlock(%s)", (self.LOCK_KEY,))
        except Exception:
            pass
