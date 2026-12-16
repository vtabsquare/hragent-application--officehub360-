"""Experiences derived from history, and a backtest of the learners (13 plan, section 7.4; decision 2).

OFF by default. Nothing is written unless AGENTS_LEARNING_BACKFILL=true AND the command is run with --apply.

    python -m agents.learning.backfill                 what could be derived (counts only)
    python -m agents.learning.backfill --apply         write the rows (experience_source = "backfill")
    python -m agents.learning.backfill --backtest      learners on the older two thirds, checked on the newest third

Only outcomes the application's own timestamps really show are derived. Nobody was told at the time, so a
backfill row never has a delivery time, a button or a fix chosen by a person beyond what the record shows:

  ATT-01  not_checked_in            raised at shift start + grace; a later check-in is "checked_in" after
                                    N minutes; a day marked absent is "not_fixed"
  LEV-01  leave_pending_near_start  raised the day before the leave starts at 09:00 while still pending; the
                                    decision time is the request's last update (updated_at), so it is an upper bound
  Q3      request_waiting           a leave or comp-off request still undecided two working days after it was made

Every other scenario is reported as "not derivable": its outcome was never recorded. Learners use backfill rows
for thresholds and timing only (learners.LIVE_AND_BACKFILL), never for the usual fix or prevention.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from .adapters import adapter_for

DERIVABLE = ("ATT-01", "LEV-01", "Q3")
DECIDED = ("approved", "accepted", "rejected", "cancelled", "declined")


def _working_after(day: date, n: int, holidays) -> date:
    d = day
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() != 6 and d not in holidays:
            n -= 1
    return d


def _row(rt, sid: str, key: str, emp: Optional[str], raised: datetime, resolution: str, fix_type: Optional[str],
         minutes: Optional[int], features: Dict[str, Any], teams: Dict[str, str]) -> Dict[str, Any]:
    a = adapter_for(sid)
    return {"workflow_id": f"BF-{sid}-{key}", "scenario_id": sid, "module": a.module, "issue_type": a.issue_type,
            "employee_id": emp, "team_id": teams.get(emp or ""), "level": None,
            "features": {**features, "backfill": True}, "assist_id": None, "assist_variant": None, "playbook_version": None,
            "raised_at": raised, "delivered_at": None, "opened_at": None, "acted_at": None, "response": None,
            "resolution": resolution, "fix_type": fix_type, "minutes_to_fix": minutes, "recurred_within_days": None,
            "verified_at": raised, "recheck_after": None, "experience_source": "backfill",
            "adapter_version": a.version_tag}


def _teams(rt) -> Dict[str, str]:
    try:
        return {e: f"team:{ms[0]}" for e, ms in (rt.repo.managers() or {}).items() if ms}
    except Exception:
        return {}


def _holidays(rt) -> set:
    return {h["date"] for h in (rt.repo.holidays() or []) if h.get("date")}


def att01(rt, days: int, end: date, teams) -> List[Dict[str, Any]]:
    tz = rt.settings.tz
    book = rt.repo.shift_book()
    holidays = _holidays(rt)
    out = []
    for r in rt.repo.attendance_history(None, days, end=end):
        d, emp = r["date"], r["employee_id"]
        if d.weekday() == 6 or d in holidays or r.get("manual"):
            continue
        try:
            due = book.for_employee(emp).grace_deadline(d, tz)
        except (ValueError, AttributeError):
            continue
        cin, status = r.get("checkin_at"), str(r.get("status") or "").upper()
        if cin and cin > due:
            late = int((cin - due).total_seconds() // 60)
            out.append(_row(rt, "ATT-01", f"{emp}:{d}", emp, due, "fixed_by_user", "checked_in", late,
                            {"minutes_late": late, "weekday": d.weekday()}, teams))
        elif not cin and status in ("A", "ABSENT"):
            out.append(_row(rt, "ATT-01", f"{emp}:{d}", emp, due, "not_fixed", None, None,
                            {"weekday": d.weekday()}, teams))
    return out


def lev01(rt, days: int, end: date, teams) -> List[Dict[str, Any]]:
    tz, start = rt.settings.tz, end - timedelta(days=days)
    out = []
    for x in rt.repo.all_leaves():
        created, s = x.get("created_at"), x["start_date"]
        if not created or not (start <= s <= end):
            continue
        raised = datetime.combine(s - timedelta(days=1), time(9, 0), tz)
        if created >= raised:
            continue  # applied too late for the check to have been raised
        decided = x.get("updated_at") if x["status"] in DECIDED else None
        if decided and decided <= raised:
            continue  # decided before the check would have run: no case
        if decided and decided.astimezone(tz).date() <= s:
            mins = int((decided - raised).total_seconds() // 60)
            out.append(_row(rt, "LEV-01", str(x["leave_id"]), x["employee_id"], raised, "fixed_by_other", "decided",
                            mins, {"days": x.get("total_days") or 0, "decision_time": "updated_at"}, teams))
        else:
            out.append(_row(rt, "LEV-01", str(x["leave_id"]), x["employee_id"], raised, "not_fixed", None, None,
                            {"days": x.get("total_days") or 0}, teams))
    return out


def q3(rt, days: int, end: date, teams) -> List[Dict[str, Any]]:
    tz, start = rt.settings.tz, end - timedelta(days=days)
    holidays = _holidays(rt)
    reqs = [("leave", str(x["leave_id"]), x["employee_id"], x.get("created_at"), x["status"],
             x.get("updated_at") if x["status"] in DECIDED else None) for x in rt.repo.all_leaves()]
    reqs += [("compoff", f"{c['employee_id']}:{c['work_date']}", c["employee_id"], c.get("created_at"), c["status"],
              c.get("approved_on") if c["status"] in DECIDED else None) for c in rt.repo.compoff_requests()]
    out = []
    for kind, key, emp, created, status, decided in reqs:
        if not created or not (start <= created.astimezone(tz).date() <= end):
            continue
        raised = datetime.combine(_working_after(created.astimezone(tz).date(), 2, holidays), time(10, 0), tz)
        if raised.date() > end or (decided and decided <= raised):
            continue
        if decided:
            out.append(_row(rt, "Q3", f"{kind}:{key}", emp, raised, "fixed_by_other", "decided",
                            int((decided - raised).total_seconds() // 60), {"kind": kind}, teams))
        elif status == "pending":
            out.append(_row(rt, "Q3", f"{kind}:{key}", emp, raised, "not_fixed", None, None, {"kind": kind}, teams))
    return out


def derive(rt, days: int = 90, end: Optional[date] = None) -> Dict[str, Any]:
    """Rows that history supports, per scenario. Writes nothing."""
    end = end or rt.now().astimezone(rt.settings.tz).date()
    teams = _teams(rt)
    rows: List[Dict[str, Any]] = []
    errors: Dict[str, str] = {}
    for sid, fn in (("ATT-01", att01), ("LEV-01", lev01), ("Q3", q3)):
        try:
            rows += fn(rt, days, end, teams)
        except Exception as exc:  # one table missing must not hide the others
            errors[sid] = type(exc).__name__
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["scenario_id"]] = counts.get(r["scenario_id"], 0) + 1
    return {"rows": rows, "counts": counts, "errors": errors, "derivable": list(DERIVABLE),
            "not_derivable": "every other scenario: its outcome was never recorded"}


def write(rt, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Refuses unless AGENTS_LEARNING_BACKFILL is on. Rows already there are left alone (repeatable)."""
    if not getattr(rt.settings, "learning_backfill", False):
        return {"ok": False, "error": "Backfill is off. Set AGENTS_LEARNING_BACKFILL=true once you have decided to "
                                      "use history (13 plan, decision 2)."}
    written = 0
    for r in rows:
        if rt.store.get_experience(r["workflow_id"]) is None:
            rt.store.write_experience(r)
            written += 1
    rt.store.audit("system", "learning.backfill", None, {"written": written, "offered": len(rows)})
    return {"ok": True, "written": written, "already_there": len(rows) - written}


# ------------------------------------------------------------------------------------ backtest
class _View:
    """The runtime, seen through a store that holds only the training rows."""

    def __init__(self, rt, store):
        self._rt, self.store, self.loop = rt, store, None

    def __getattr__(self, name):
        return getattr(self._rt, name)


def backtest(rt, rows: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Run the learners on the older two thirds of the experiences and report what they would have proposed,
    with each timing proposal checked against the newest third. Writes nothing anywhere."""
    from ..db.store import MemoryStore
    from .learners import FIXED, Learners

    rows = sorted(rows if rows is not None else rt.store.experiences(limit=50000), key=lambda r: r["raised_at"])
    cut = (len(rows) * 2) // 3
    train, hold = rows[:cut], rows[cut:]
    mem = MemoryStore()
    gates = rt.store.get_policy("learning.gates", {})
    if gates:
        mem.set_policy("learning.gates", gates, "backtest")
    for r in train:
        mem.write_experience(r)
    collected: List[Dict[str, Any]] = []

    class Dry(Learners):
        def propose(self, p):
            collected.append(p)
            return None

        def log_run(self, out):
            pass

    summary = Dry(_View(rt, mem)).run()
    checks = []
    for p in collected:
        if p["kind"] != "timing":
            checks.append({"kind": p["kind"], "issue_type": p["issue_type"], "check": "not checked on the hold-out"})
            continue
        hour = p["recommendation"].get("remind_hour")
        hs = [r for r in hold if r["issue_type"] == p["issue_type"] and r.get("delivered_at")]
        quick = lambda r: r.get("resolution") in FIXED and (r.get("minutes_to_fix") or 0) <= 24 * 60
        at = [r for r in hs if r["delivered_at"].hour in (hour, hour + 1)]
        rest = [r for r in hs if r not in at]
        rate = lambda xs: round(sum(map(quick, xs)) / len(xs), 2) if xs else None
        checks.append({"kind": "timing", "issue_type": p["issue_type"], "remind_hour": hour, "holdout_at_hour": rate(at),
                       "holdout_other_hours": rate(rest), "held": bool(at and rest and rate(at) > rate(rest))})
    return {"train": len(train), "holdout": len(hold), "considered": summary["considered"],
            "proposals": [{k: p[k] for k in ("kind", "issue_type", "scope_type", "scope_id", "recommendation")}
                          for p in collected], "checks": checks}


def _main(argv: List[str]) -> int:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from agents.config import Settings
    from agents.core.runtime import Runtime

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--backtest", action="store_true")
    a = ap.parse_args(argv)
    rt = Runtime(settings=Settings())
    res = derive(rt, a.days)
    print(f"Derivable from history ({a.days} days): {res['counts'] or 'none'}")
    if res["errors"]:
        print(f"Could not read: {res['errors']}")
    if a.apply:
        print(write(rt, res["rows"]))
    if a.backtest:
        rows = rt.store.experiences(limit=50000)
        if not a.apply:
            known = {r["workflow_id"] for r in rows}
            rows = rows + [r for r in res["rows"] if r["workflow_id"] not in known]  # nothing is written
        bt = backtest(rt, rows)
        print(f"Backtest: trained on {bt['train']}, checked on {bt['holdout']}, "
              f"{len(bt['proposals'])} proposal(s) would have been made")
        for c in bt["checks"]:
            print("  ", c)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
