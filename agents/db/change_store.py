"""Storage for prepared changes, prompt history and scenarios added from the page (16 plan, section 13).

The same three record kinds on every store: memory (tests, demo), the agents' local SQLite file, and the agents'
own Postgres schema (migration 008). Never the portal's tables.
"""
from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from .sqlite_store import SqliteStore
from .store import MemoryStore, PostgresStore

ACTION_COLUMNS = ("id", "card_id", "action", "agent", "source", "workflow_id", "target", "about", "fields", "old_value",
                  "new_value", "reason", "state", "requested_by", "confirmed_by", "error", "created_at", "expires_at",
                  "started_at", "finished_at")
CUSTOM_COLUMNS = ("id", "version", "name", "description", "rule", "state", "created_by", "created_at")
PROMPT_COLUMNS = ("id", "employee_id", "prompt", "kind", "query", "row_count", "action_id", "ms", "created_at")
JSON_COLUMNS = {"fields", "old_value", "new_value", "rule"}


def _now():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------- memory and SQLite
def _bucket(store, kind: str) -> Dict[str, Dict[str, Any]]:
    buckets = store.__dict__.setdefault("_changes", {})
    if kind not in buckets:
        buckets[kind] = {}
        if isinstance(store, SqliteStore):
            from .sqlite_store import loads

            for key, doc in store._db.execute("SELECT key, doc FROM docs WHERE kind=?", (kind,)):
                buckets[kind][key] = loads(doc)
    return buckets[kind]


def _write(store, kind: str, key: str, row: Dict[str, Any]) -> None:
    _bucket(store, kind)[key] = copy.deepcopy(row)
    if isinstance(store, SqliteStore):
        store._put(kind, key, row)


class _Memory:
    changes_ready = True

    def save_action(self, row):
        with self._lock:
            _write(self, "action", row["id"], {c: row.get(c) for c in ACTION_COLUMNS})

    def get_action(self, action_id):
        with self._lock:
            return copy.deepcopy(_bucket(self, "action").get(action_id))

    def claim_action(self, action_id, from_states: Sequence[str], **fields) -> Optional[Dict[str, Any]]:
        """Moves the row on only when it is still in one of these states: one caller wins, whoever else tries gets None."""
        with self._lock:
            row = _bucket(self, "action").get(action_id)
            if not row or row["state"] not in from_states:
                return None
            row = {**row, **fields}
            _write(self, "action", action_id, row)
            return copy.deepcopy(row)

    def actions(self, states=None, card_id=None, since=None, limit=500):
        with self._lock:
            rows = [r for r in _bucket(self, "action").values()
                    if (not states or r["state"] in states) and (not card_id or r["card_id"] == card_id)
                    and (not since or r["created_at"] >= since)]
            return copy.deepcopy(sorted(rows, key=lambda r: (r["created_at"], r["id"]), reverse=True)[:limit])

    def save_custom(self, row):
        with self._lock:
            _write(self, "custom", f"{row['id']}:{int(row['version']):05d}", {c: row.get(c) for c in CUSTOM_COLUMNS})

    def customs(self, every_version: bool = False):
        with self._lock:
            rows = [copy.deepcopy(_bucket(self, "custom")[k]) for k in sorted(_bucket(self, "custom"))]
        return rows if every_version else list({r["id"]: r for r in rows}.values())

    def add_prompt(self, row):
        with self._lock:
            b = _bucket(self, "prompt")
            pid = max([int(k) for k in b] or [0]) + 1
            _write(self, "prompt", str(pid), {**{c: row.get(c) for c in PROMPT_COLUMNS}, "id": pid, "created_at": row.get("created_at") or _now()})
            return pid

    def prompts(self, employee_id=None, limit=100):
        with self._lock:
            rows = [r for r in _bucket(self, "prompt").values() if not employee_id or r["employee_id"] == employee_id]
            return copy.deepcopy(sorted(rows, key=lambda r: r["id"], reverse=True)[:limit])

    def purge_prompts(self, before):
        with self._lock:
            gone = [k for k, r in _bucket(self, "prompt").items() if r["created_at"] < before]
            for k in gone:
                del _bucket(self, "prompt")[k]
                if isinstance(self, SqliteStore):
                    self._db.execute("DELETE FROM docs WHERE kind='prompt' AND key=?", (k,))
            return len(gone)


# --------------------------------------------------------------------------- Postgres
def _val(col: str, v: Any) -> Any:
    from .store import _j

    return _j(v if v is not None else {}) if col in JSON_COLUMNS else v


def _marks(cols) -> str:
    return ",".join("%s::jsonb" if c in JSON_COLUMNS else "%s" for c in cols)


class _Postgres:
    @property
    def changes_ready(self) -> bool:
        """False until migration 008 was run: actions, the prompt box and own scenarios then stay off."""
        if not getattr(self, "_ready_008", False):
            r = self.pg.one("SELECT to_regclass('agents.actions') IS NOT NULL AND to_regclass('agents.prompts') IS NOT NULL "
                            "AND to_regclass('agents.custom_scenarios') IS NOT NULL AS ok")
            self._ready_008 = bool(r and r["ok"])
        return self._ready_008

    def save_action(self, row):
        sets = ",".join(f"{c}=EXCLUDED.{c}" for c in ACTION_COLUMNS if c != "id")
        self.pg.execute(f"INSERT INTO agents.actions ({','.join(ACTION_COLUMNS)}) VALUES ({_marks(ACTION_COLUMNS)}) "
                        f"ON CONFLICT (id) DO UPDATE SET {sets}", [_val(c, row.get(c)) for c in ACTION_COLUMNS])

    def get_action(self, action_id):
        return self.pg.one("SELECT * FROM agents.actions WHERE id=%s", (action_id,))

    def claim_action(self, action_id, from_states, **fields):
        cols = [c for c in fields if c in ACTION_COLUMNS]
        sets = ",".join(f"{c}=%s" + ("::jsonb" if c in JSON_COLUMNS else "") for c in cols)
        return self.pg.one(f"UPDATE agents.actions SET {sets} WHERE id=%s AND state = ANY(%s) RETURNING *",
                           [_val(c, fields[c]) for c in cols] + [action_id, list(from_states)])

    def actions(self, states=None, card_id=None, since=None, limit=500):
        where, vals = ["TRUE"], []
        for sql, v in (("state = ANY(%s)", list(states) if states else None), ("card_id=%s", card_id), ("created_at >= %s", since)):
            if v:
                where.append(sql)
                vals.append(v)
        return self.pg.all(f"SELECT * FROM agents.actions WHERE {' AND '.join(where)} ORDER BY created_at DESC, id DESC LIMIT %s",
                           vals + [limit])

    def save_custom(self, row):
        self.pg.execute(f"INSERT INTO agents.custom_scenarios ({','.join(CUSTOM_COLUMNS)}) VALUES ({_marks(CUSTOM_COLUMNS)}) "
                        "ON CONFLICT (id, version) DO UPDATE SET state=EXCLUDED.state, rule=EXCLUDED.rule, name=EXCLUDED.name, "
                        "description=EXCLUDED.description", [_val(c, row.get(c)) for c in CUSTOM_COLUMNS])

    def customs(self, every_version=False):
        return self.pg.all("SELECT * FROM agents.custom_scenarios ORDER BY id, version" if every_version else
                           "SELECT DISTINCT ON (id) * FROM agents.custom_scenarios ORDER BY id, version DESC")

    def add_prompt(self, row):
        cols = [c for c in PROMPT_COLUMNS if c != "id"]
        r = self.pg.one(f"INSERT INTO agents.prompts ({','.join(cols)}) VALUES ({_marks(cols)}) RETURNING id",
                        [row.get(c) if c != "created_at" else (row.get(c) or _now()) for c in cols])
        return r["id"]

    def prompts(self, employee_id=None, limit=100):
        if employee_id:
            return self.pg.all("SELECT * FROM agents.prompts WHERE employee_id=%s ORDER BY id DESC LIMIT %s", (employee_id, limit))
        return self.pg.all("SELECT * FROM agents.prompts ORDER BY id DESC LIMIT %s", (limit,))

    def purge_prompts(self, before):
        return int(self.pg.execute("DELETE FROM agents.prompts WHERE created_at < %s", (before,)) or 0)


for _src, _dst in ((_Memory, MemoryStore), (_Postgres, PostgresStore)):
    for _name, _fn in vars(_src).items():
        if not _name.startswith("__"):
            setattr(_dst, _name, _fn)
