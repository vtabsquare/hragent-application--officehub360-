"""Agent memory in one local file (06_LEARNING_FROM_CORRECTIONS_PLAN.md, section 4, option A).

The real-data trial used MemoryStore, so cases, outcomes and suggestions were
lost on every restart. SqliteStore keeps exactly the MemoryStore behaviour (it
*is* a MemoryStore) and writes every change through to one SQLite file on the
agent server. On start it loads the file back.

  * The app's database is never touched: this file is the agents' own memory.
  * The new learning tables (experiences, assist_feedback, playbook) are real
    columns, so they can be queried or copied into the Supabase "agents" schema
    (option B, migration 005) later without reshaping anything.
  * Everything else is stored as one JSON document per record.

Back the file up daily (decision 1). Moving to option B later is a setting
(AGENTS_STORE=postgres) plus copying these rows.
"""
from __future__ import annotations

import itertools
import json
import os
import sqlite3
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional

from .store import EXPERIENCE_COLUMNS, MemoryStore

FEEDBACK_COLUMNS = ("id", "notification_id", "workflow_id", "employee_id", "action", "at")
PLAYBOOK_COLUMNS = ("id", "kind", "issue_type", "scope_type", "scope_id", "recommendation", "evidence", "reason",
                    "status", "version", "created_at", "decided_by", "decided_at", "retired_at")
_JSON_COLS = {"features", "recommendation", "evidence"}
_DT_COLS = {"raised_at", "delivered_at", "opened_at", "acted_at", "verified_at", "recheck_after", "at",
            "created_at", "decided_at", "retired_at"}
# 13 plan: columns added to experiences after the first release; an older file gets them on open
_ADDED_EXPERIENCE_COLUMNS = (("experience_source", "TEXT DEFAULT 'live'"), ("adapter_version", "TEXT"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
    kind TEXT NOT NULL,
    key  TEXT NOT NULL,
    doc  TEXT NOT NULL,
    PRIMARY KEY (kind, key)
);
CREATE TABLE IF NOT EXISTS experiences (
    id INTEGER PRIMARY KEY,
    workflow_id TEXT UNIQUE NOT NULL,
    scenario_id TEXT NOT NULL,
    module TEXT NOT NULL,
    issue_type TEXT NOT NULL,
    employee_id TEXT, team_id TEXT, level TEXT,
    features TEXT NOT NULL DEFAULT '{}',
    assist_id TEXT, assist_variant TEXT, playbook_version INTEGER,
    raised_at TEXT NOT NULL, delivered_at TEXT, opened_at TEXT, acted_at TEXT,
    response TEXT, resolution TEXT, fix_type TEXT, minutes_to_fix INTEGER,
    recurred_within_days INTEGER, verified_at TEXT, recheck_after TEXT,
    experience_source TEXT DEFAULT 'live', adapter_version TEXT
);
CREATE INDEX IF NOT EXISTS experiences_issue ON experiences (issue_type, raised_at);
CREATE TABLE IF NOT EXISTS assist_feedback (
    id INTEGER PRIMARY KEY, notification_id INTEGER, workflow_id TEXT, employee_id TEXT,
    action TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS playbook (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, issue_type TEXT NOT NULL, scope_type TEXT NOT NULL,
    scope_id TEXT NOT NULL DEFAULT '', recommendation TEXT NOT NULL, evidence TEXT NOT NULL, reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'proposed', version INTEGER, created_at TEXT NOT NULL,
    decided_by TEXT, decided_at TEXT, retired_at TEXT
);
"""


# --------------------------------------------------------------- encoding
def _enc(v: Any) -> Any:
    if isinstance(v, datetime):
        return {"$dt": v.isoformat()}
    if isinstance(v, date):
        return {"$d": v.isoformat()}
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {str(k): _enc(x) for k, x in v.items()}
    if isinstance(v, set):
        return {"$set": [_enc(x) for x in v]}
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    return v


def _dec(v: Any) -> Any:
    if isinstance(v, dict):
        if len(v) == 1:
            if "$dt" in v:
                return datetime.fromisoformat(v["$dt"])
            if "$d" in v:
                return date.fromisoformat(v["$d"])
            if "$set" in v:
                return {_dec(x) for x in v["$set"]}
        return {k: _dec(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_dec(x) for x in v]
    return v


def dumps(v: Any) -> str:
    return json.dumps(_enc(v), separators=(",", ":"))


def loads(s: str) -> Any:
    return _dec(json.loads(s))


def _col_out(col: str, v: Any) -> Any:
    if v is None:
        return None
    if col in _JSON_COLS:
        return dumps(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def _col_in(col: str, v: Any) -> Any:
    if v is None:
        return None
    if col in _JSON_COLS:
        return loads(v)
    if col in _DT_COLS and isinstance(v, str):
        return datetime.fromisoformat(v)
    return v


# ================================================================== store
class SqliteStore(MemoryStore):
    def __init__(self, path: str):
        super().__init__()
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        self.path = path
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        have = {row[1] for row in self._db.execute("PRAGMA table_info(experiences)")}
        for col, decl in _ADDED_EXPERIENCE_COLUMNS:
            if col not in have:  # an older memory file: add the column, existing rows count as live
                self._db.execute(f"ALTER TABLE experiences ADD COLUMN {col} {decl}")
        self._llm_ids = itertools.count(1)
        self._load()

    # ------------------------------------------------------------ low level
    def _put(self, kind: str, key: Any, doc: Any) -> None:
        self._db.execute("INSERT OR REPLACE INTO docs (kind, key, doc) VALUES (?,?,?)", (kind, str(key), dumps(doc)))

    def _docs(self, kind: str) -> Iterable[Any]:
        for (doc,) in self._db.execute("SELECT doc FROM docs WHERE kind=?", (kind,)):
            yield loads(doc)

    def _row(self, table: str, cols: Iterable[str], row: Dict[str, Any]) -> None:
        cols = list(cols)
        self._db.execute(f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                         [_col_out(c, row.get(c)) for c in cols])

    def _rows(self, table: str) -> List[Dict[str, Any]]:
        cur = self._db.execute(f"SELECT * FROM {table} ORDER BY id")
        names = [d[0] for d in cur.description]
        return [{n: _col_in(n, v) for n, v in zip(names, r)} for r in cur.fetchall()]

    def close(self) -> None:
        try:
            self._db.close()
        except Exception:
            pass

    # ----------------------------------------------------------------- load
    def _load(self) -> None:
        with self._lock:
            for wf in self._docs("wf"):
                self._wf[wf["workflow_id"]] = wf
                self._wf_keys[wf["idempotency_key"]] = wf["workflow_id"]
            for st in self._docs("step"):
                self._steps.setdefault(st["workflow_id"], []).append(st)
            for lst in self._steps.values():
                lst.sort(key=lambda r: r["id"])
            self._msgs = sorted(self._docs("msg"), key=lambda m: m["id"])
            self._notifs = sorted(self._docs("notif"), key=lambda n: n["id"])
            self._notif_keys = {n["dedupe_key"] for n in self._notifs}
            for p in self._docs("policy"):
                self._policies[p["key"]] = p["value"]
            for sc in self._docs("scenario"):
                self._scenarios[sc["scenario_id"]] = sc
            self._audit = sorted(self._docs("audit"), key=lambda a: a["id"])
            self._llm = sorted(self._docs("llm"), key=lambda x: x.get("_n", 0))
            for o in self._docs("outcome"):
                self._outcomes[o["workflow_id"]] = o
            for r in self._docs("learned"):
                self._learned[(r["scenario_id"], r["param"], r["scope_type"], r.get("scope_id"))] = r
            self._suggestions = sorted(self._docs("sugg"), key=lambda x: x["id"])
            for t in self._docs("task"):
                self._task_seen[t["task_id"]] = t["seen"]
            for e in self._rows("experiences"):
                e["features"] = e.get("features") or {}
                self._experiences[e["workflow_id"]] = e
            self._feedback = self._rows("assist_feedback")
            self._playbook = self._rows("playbook")
            self._lruns = sorted(self._docs("lrun"), key=lambda x: x["id"])
            for x in self._docs("expo"):
                self._exposure[int(x["notification_id"])] = x

            def nxt(*groups: Iterable[Dict[str, Any]], key: str = "id") -> itertools.count:
                return itertools.count(max([0] + [int(r.get(key) or 0) for g in groups for r in g]) + 1)

            self._ids = nxt([st for lst in self._steps.values() for st in lst], self._audit)
            self._msg_ids = nxt(self._msgs)
            self._notif_ids = nxt(self._notifs)
            self._sugg_ids = nxt(self._suggestions)
            self._feedback_ids = nxt(self._feedback)
            self._playbook_ids = nxt(self._playbook)
            self._llm_ids = nxt(self._llm, key="_n")
            self._lrun_ids = nxt(self._lruns)

    def counts(self) -> Dict[str, int]:
        with self._lock:
            return {"workflows": len(self._wf), "experiences": len(self._experiences), "feedback": len(self._feedback),
                    "playbook": len(self._playbook), "notifications": len(self._notifs), "outcomes": len(self._outcomes),
                    "learning_runs": len(self._lruns), "notice_exposure": len(self._exposure)}

    # ------------------------------------------------------- write-through
    def create_workflow(self, wf):
        with self._lock:
            ok = super().create_workflow(wf)
            if ok:
                self._put("wf", wf["workflow_id"], self._wf[wf["workflow_id"]])
            return ok

    def update_workflow(self, workflow_id, **fields):
        with self._lock:
            super().update_workflow(workflow_id, **fields)
            if workflow_id in self._wf:
                self._put("wf", workflow_id, self._wf[workflow_id])

    def add_step(self, workflow_id, agent, from_state, to_state, summary, detail=None):
        with self._lock:
            super().add_step(workflow_id, agent, from_state, to_state, summary, detail)
            st = self._steps[workflow_id][-1]
            self._put("step", st["id"], st)

    def log_message(self, msg):
        with self._lock:
            mid = super().log_message(msg)
            self._put("msg", mid, self._msgs[-1])
            if mid % 250 == 0 and self._msgs:  # keep the file the same size as the in-memory window
                self._db.execute("DELETE FROM docs WHERE kind='msg' AND CAST(key AS INTEGER) < ?", (self._msgs[0]["id"],))
            return mid

    def add_notification(self, n):
        with self._lock:
            nid = super().add_notification(n)
            if nid is not None:
                self._put("notif", nid, self._notifs[-1])
            return nid

    def update_notification(self, notif_id, **fields):
        with self._lock:
            super().update_notification(notif_id, **fields)
            row = next((x for x in self._notifs if x["id"] == notif_id), None)
            if row:
                self._put("notif", notif_id, row)

    def set_policy(self, key, value, updated_by):
        with self._lock:
            super().set_policy(key, value, updated_by)
            self._put("policy", key, {"key": key, "value": self._policies[key], "updated_by": updated_by})

    def upsert_scenario(self, scenario_id, name, enabled, shadow_mode, settings, updated_by, overwrite=True):
        with self._lock:
            super().upsert_scenario(scenario_id, name, enabled, shadow_mode, settings, updated_by, overwrite)
            self._put("scenario", scenario_id, self._scenarios[scenario_id])

    def audit(self, actor, action, target, details=None):
        with self._lock:
            super().audit(actor, action, target, details)
            self._put("audit", self._audit[-1]["id"], self._audit[-1])

    def log_llm(self, workflow_id, purpose, model, ok, latency_ms, error):
        with self._lock:
            super().log_llm(workflow_id, purpose, model, ok, latency_ms, error)
            row = self._llm[-1]
            row["_n"] = next(self._llm_ids)
            self._put("llm", row["_n"], row)

    def write_outcome(self, row):
        with self._lock:
            super().write_outcome(row)
            self._put("outcome", row["workflow_id"], self._outcomes[row["workflow_id"]])

    def update_outcome(self, workflow_id, **fields):
        with self._lock:
            super().update_outcome(workflow_id, **fields)
            if workflow_id in self._outcomes:
                self._put("outcome", workflow_id, self._outcomes[workflow_id])

    def write_learned_parameter(self, row):
        with self._lock:
            super().write_learned_parameter(row)
            key = (row["scenario_id"], row["param"], row["scope_type"], row.get("scope_id"))
            self._put("learned", json.dumps(key), self._learned[key])

    def _save_suggestion(self, suggestion_id: int) -> None:
        row = next((x for x in self._suggestions if x["id"] == suggestion_id), None)
        if row:
            self._put("sugg", suggestion_id, row)

    def create_suggestion(self, row):
        with self._lock:
            sid = super().create_suggestion(row)
            self._save_suggestion(sid)
            return sid

    def decide_suggestion(self, suggestion_id, approve, by):
        with self._lock:
            out = super().decide_suggestion(suggestion_id, approve, by)
            self._save_suggestion(suggestion_id)
            return out

    def expire_suggestion(self, suggestion_id):
        with self._lock:
            super().expire_suggestion(suggestion_id)
            self._save_suggestion(suggestion_id)

    def record_task_assignee(self, task_id, assignee):
        with self._lock:
            out = super().record_task_assignee(task_id, assignee)
            self._put("task", task_id, {"task_id": task_id, "seen": self._task_seen.get(task_id, [])})
            return out

    # ------------------------------------------------ learning tables (columns)
    def write_experience(self, row):
        with self._lock:
            ok = super().write_experience(row)
            if ok:
                self._row("experiences", ("id",) + EXPERIENCE_COLUMNS, self._experiences[row["workflow_id"]])
            return ok

    def update_experience(self, workflow_id, **fields):
        with self._lock:
            super().update_experience(workflow_id, **fields)
            if workflow_id in self._experiences:
                self._row("experiences", ("id",) + EXPERIENCE_COLUMNS, self._experiences[workflow_id])

    def add_feedback(self, row):
        with self._lock:
            fid = super().add_feedback(row)
            self._row("assist_feedback", FEEDBACK_COLUMNS, self._feedback[-1])
            return fid

    def _save_playbook(self, entry_id: Optional[int]) -> None:
        row = next((x for x in self._playbook if x["id"] == entry_id), None)
        if row:
            self._row("playbook", PLAYBOOK_COLUMNS, row)

    def create_playbook_entry(self, row):
        with self._lock:
            pid = super().create_playbook_entry(row)
            self._save_playbook(pid)
            return pid

    def decide_playbook_entry(self, entry_id, approve, by, version=None):
        with self._lock:
            out = super().decide_playbook_entry(entry_id, approve, by, version)
            self._save_playbook(entry_id)
            return out

    def retire_playbook_entry(self, entry_id, by, status="retired"):
        with self._lock:
            out = super().retire_playbook_entry(entry_id, by, status)
            self._save_playbook(entry_id)
            return out

    # ----------------------------------------------------------- 13 plan
    def log_learning_run(self, row):
        with self._lock:
            rid = super().log_learning_run(row)
            self._put("lrun", rid, self._lruns[-1])
            return rid

    def upsert_exposure(self, row):
        with self._lock:
            super().upsert_exposure(row)
            nid = int(row["notification_id"])
            self._put("expo", nid, self._exposure[nid])

    def purge_before(self, kind, cutoff):
        with self._lock:
            if kind == "experiences":
                before = set(self._experiences)
            elif kind == "exposure":
                before = set(self._exposure)
            else:
                before = {r["id"] for r in self._lruns}
            n = super().purge_before(kind, cutoff)
            if kind == "experiences":
                for wid in before - set(self._experiences):
                    self._db.execute("DELETE FROM experiences WHERE workflow_id=?", (wid,))
            elif kind == "exposure":
                for nid in before - set(self._exposure):
                    self._db.execute("DELETE FROM docs WHERE kind='expo' AND key=?", (str(nid),))
            else:
                for rid in before - {r["id"] for r in self._lruns}:
                    self._db.execute("DELETE FROM docs WHERE kind='lrun' AND key=?", (str(rid),))
            return n

    def erase_employee(self, employee_id):
        with self._lock:
            touched = [wid for wid, e in self._experiences.items() if e.get("employee_id") == employee_id]
            outcomes = [wid for wid, o in self._outcomes.items() if o.get("employee_id") == employee_id]
            learned = [k for k, r in self._learned.items()
                       if r.get("scope_type") == "employee" and r.get("scope_id") == employee_id]
            out = super().erase_employee(employee_id)
            for wid in touched:
                self._row("experiences", ("id",) + EXPERIENCE_COLUMNS, self._experiences[wid])
            for wid in outcomes:
                self._put("outcome", wid, self._outcomes[wid])
            self._db.execute("DELETE FROM assist_feedback WHERE employee_id=?", (employee_id,))
            for k in learned:
                self._db.execute("DELETE FROM docs WHERE kind='learned' AND key=?", (json.dumps(k),))
            return out
