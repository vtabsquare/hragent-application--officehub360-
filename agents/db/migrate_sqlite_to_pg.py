"""Copy the agents' memory from the SQLite file into the Postgres "agents" schema (13 plan, section 5.2).

    python -m agents.db.migrate_sqlite_to_pg                     dry run: counts only, nothing written
    python -m agents.db.migrate_sqlite_to_pg --apply             copy
    python -m agents.db.migrate_sqlite_to_pg --apply --sqlite PATH --pg-url URL

  * Run migrations 001-007 on the target first.
  * Repeatable: a row that is already there (same id or same unique key) is left as it is, so running it
    twice copies nothing the second time. Ids, playbook versions and timestamps are kept.
  * Tables whose rows carry no id of their own (llm_calls, task_assignments) are copied only into an empty
    table, so a second run never duplicates them.
  * Prints the row count of every table in the file and in Postgres, before and after.
  * Reads the SQLite file only. The application's database is never involved.

Afterwards: stop the service, set AGENTS_STORE=postgres and AGENT_DB_URL, start it, and compare the
Operations Room counts with the "after" figures printed here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from typing import Any, Callable, Dict, List, Tuple

# target table -> how to read its rows from a loaded SqliteStore (which is a MemoryStore)
SOURCES: Dict[str, Callable[[Any], List[Dict[str, Any]]]] = {
    "policies": lambda s: [{"key": k, "value": v} for k, v in s._policies.items()],
    "scenarios": lambda s: list(s._scenarios.values()),
    "workflows": lambda s: list(s._wf.values()),
    "workflow_steps": lambda s: [st for lst in s._steps.values() for st in lst],
    "agent_messages": lambda s: list(s._msgs),
    "notifications": lambda s: list(s._notifs),
    "audit_log": lambda s: list(s._audit),
    "llm_calls": lambda s: list(s._llm),
    "workflow_outcomes": lambda s: list(s._outcomes.values()),
    "learned_parameters": lambda s: list(s._learned.values()),
    "suggestions": lambda s: list(s._suggestions),
    "task_assignments": lambda s: [{"task_id": t, **x} for t, lst in s._task_seen.items() for x in lst],
    "experiences": lambda s: list(s._experiences.values()),
    "assist_feedback": lambda s: list(s._feedback),
    "playbook": lambda s: list(s._playbook),
    "learning_runs": lambda s: list(s._lruns),
    "notice_exposure": lambda s: list(s._exposure.values()),
}
# parents first, so foreign keys (workflow_steps -> workflows) are satisfied
ORDER = list(SOURCES)
ONLY_INTO_EMPTY = {"llm_calls", "task_assignments"}


def _json_default(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, (set, tuple)):
        return list(v)
    return str(v)


def _value(v: Any, udt: str) -> Any:
    if v is None:
        return None
    if udt in ("jsonb", "json"):
        return json.dumps(v, default=_json_default)
    if udt == "daterange" and isinstance(v, (list, tuple)) and len(v) == 2:
        a, b = (x.isoformat() if isinstance(x, (date, datetime)) else str(x) for x in v)
        return f"[{a},{b}]"
    if udt.startswith("_") and isinstance(v, (set, tuple)):
        return list(v)
    return v


def _columns(pg, table: str) -> Dict[str, str]:
    rows = pg.all("SELECT column_name, udt_name FROM information_schema.columns "
                  "WHERE table_schema='agents' AND table_name=%s", (table,))
    return {r["column_name"]: r["udt_name"] for r in rows}


def _pg_count(pg, table: str) -> int:
    return int(pg.one(f"SELECT count(*) AS n FROM agents.{table}")["n"])


def plan_rows(src, table: str, cols: Dict[str, str]) -> Tuple[str, List[Tuple[Any, ...]]]:
    """The INSERT statement and its parameter rows for one table (only columns the target has)."""
    rows = SOURCES[table](src)
    names = [c for c in cols if any(c in r for r in rows)]
    if not names:
        return "", []
    casts = ", ".join(f"%s::{cols[c]}" if cols[c] in ("jsonb", "json", "daterange") else "%s" for c in names)
    sql = (f"INSERT INTO agents.{table} ({', '.join(names)}) VALUES ({casts}) ON CONFLICT DO NOTHING")
    return sql, [tuple(_value(r.get(c), cols[c]) for c in names) for r in rows]


def migrate(src, pg, apply: bool, out=print) -> Dict[str, Dict[str, int]]:
    report: Dict[str, Dict[str, int]] = {}
    for table in ORDER:
        cols = _columns(pg, table)
        n_src = len(SOURCES[table](src))
        if not cols:
            out(f"  {table:20} file {n_src:>7}   postgres: TABLE MISSING (run migrations 001-007)")
            report[table] = {"file": n_src, "before": -1, "after": -1, "copied": 0}
            continue
        before = _pg_count(pg, table)
        copied = 0
        if apply and n_src and not (table in ONLY_INTO_EMPTY and before):
            sql, params = plan_rows(src, table, cols)
            for p in params:
                copied += max(0, int(pg.execute(sql, p) or 0))
            if "id" in cols:  # serial ids continue after the copied ones
                pg.execute(f"SELECT setval(pg_get_serial_sequence('agents.{table}','id'), "
                           f"GREATEST((SELECT COALESCE(max(id),0) FROM agents.{table}), 1))")
        after = _pg_count(pg, table) if apply else before
        report[table] = {"file": n_src, "before": before, "after": after, "copied": copied}
        out(f"  {table:20} file {n_src:>7}   postgres before {before:>7}   after {after:>7}   copied {copied:>7}")
    return report


def _main(argv: List[str]) -> int:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from agents.db.pg import Pg
    from agents.db.sqlite_store import SqliteStore

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sqlite", default=os.getenv("AGENTS_STORE_PATH") or "agents/data/agents_memory.sqlite3")
    ap.add_argument("--pg-url", default=os.getenv("AGENT_DB_URL", ""))
    ap.add_argument("--apply", action="store_true", help="copy (without it: counts only)")
    a = ap.parse_args(argv)
    if not os.path.exists(a.sqlite):
        print(f"No SQLite file at {a.sqlite}")
        return 2
    if not a.pg_url:
        print("AGENT_DB_URL (or --pg-url) is required")
        return 2
    src = SqliteStore(a.sqlite)
    try:
        print(("Copying" if a.apply else "Dry run (add --apply to copy)") + f": {a.sqlite} -> agents schema")
        report = migrate(src, Pg(a.pg_url, "officehub-agents-migrate"), a.apply)
    finally:
        src.close()
    missing = [t for t, r in report.items() if r["before"] < 0]
    short = [t for t, r in report.items() if a.apply and r["after"] >= 0 and r["after"] < r["file"]
             and t not in ("agent_messages",)]
    if missing:
        print("Missing tables: " + ", ".join(missing))
    if short:
        print("Fewer rows in Postgres than in the file (check for errors above): " + ", ".join(short))
    return 1 if missing or short else 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
