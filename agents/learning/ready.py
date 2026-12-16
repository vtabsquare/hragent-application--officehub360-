"""Which scenarios are "learning ready" (13 plan, section 6.5).

A scenario is listed here only when agents/tests/test_adapter_cycle.py runs its whole cycle and passes:
facts that trigger the check -> a case with the right buttons or draft -> the facts change -> the recheck closes
it with the expected resolution and fix type -> an experience row of numbers and codes only -> nothing written to
the application. The test fails if this list names a scenario the suite does not cycle, so the register can
never claim more than the tests show.
"""

READY = frozenset({
    # verified by re-running the check on changed data (rerun / rollup)
    "S4", "A13", "A13B", "A15", "S2", "H9", "H10", "H11", "G2", "P8", "T1", "T2", "C1", "C6", "C7", "L1", "L2", "L3",
    "M6", "O1", "O7", "I1", "I3", "I5", "E4", "P7",
    # ask-and-answer: the chosen reason is recorded
    "A7", "K9", "I2", "S7",
    # notices: only whether they are useful (unverified, never "fixed")
    "Z3", "P13", "V7", "V9", "V10", "V11", "R3", "Q4", "G4", "K13", "K14", "H12", "P15", "I4", "E5", "F8", "R6", "G5",
    "S9",
})


# ------------------------------------------------------------------ Operations Room, Learning tab
def is_ready(sid: str) -> bool:
    """Cycled by test_adapter_cycle.py, or an adapter from before the 13 plan (cycled by test_experience.py and
    test_adapters.py)."""
    from .adapters import adapter_for
    from .adapters.scenarios13 import IDS

    return sid in READY or (adapter_for(sid) is not None and sid not in IDS)


def learning_field(sid: str) -> dict:
    """The register's "learning" column for one scenario."""
    from .adapters import adapter_for

    a = adapter_for(sid)
    if not a:
        return {"adapter": False, "ready": False}
    return {"adapter": True, "verify": a.verify, "issue_type": a.issue_type, "ready": is_ready(sid),
            "learns": list(a.learnable), "only_usefulness": a.verify == "none", "why_not": a.no_learning,
            "version": a.version_tag}


def coverage(rt, days: int = 90) -> list:
    """Per scenario: adapter, ready, cases, experiences, people, and how many weeks until the gate at this pace."""
    from datetime import timedelta

    from .adapters import adapter_for
    from .learners import GATES, LIVE_AND_BACKFILL, by_source

    now = rt.now()
    since = now - timedelta(days=days)
    weeks = max(days / 7, 1)
    cases: dict = {}
    for w in rt.store.workflows_in_range(since.date(), now.date(), limit=50000):
        if not w.get("drill"):
            cases[w["scenario_id"]] = cases.get(w["scenario_id"], 0) + 1
    exps: dict = {}
    for e in by_source(rt.store.experiences(since=since, limit=50000), LIVE_AND_BACKFILL):
        exps.setdefault(e["scenario_id"], []).append(e)
    gates = rt.store.get_policy("learning.gates", {}) or {}
    out = []
    for sid in sorted(set(rt.supervisor.scenarios) | set(exps)):
        a = adapter_for(sid)
        rows = exps.get(sid, [])
        people = len({r.get("employee_id") for r in rows if r.get("employee_id")})
        g = {**GATES, **(gates.get(a.issue_type, {}) if a else {})}
        need = g["min_experiences"]
        pace = len(rows) / weeks
        learns = bool(a and set(a.learnable) - {"retire"} and a.verify != "none")
        out.append({"scenario_id": sid, **learning_field(sid), "cases": cases.get(sid, 0), "experiences": len(rows),
                    "people": people, "gate": {"experiences": need, "people": g["min_people"]},
                    "at_gate": len(rows) >= need and people >= g["min_people"],
                    "weeks_to_gate": (None if not learns else 0 if len(rows) >= need
                                      else (round((need - len(rows)) / pace, 1) if pace else None))})
    return out


def effect(rows: list) -> list:
    """Live against the shadow baseline, per issue type: share fixed within the window when people were told,
    against the share that went away by itself when nobody was told. Only issue types that have both."""
    from .learners import FIXED

    by: dict = {}
    for r in rows:
        src = r.get("experience_source") or "live"
        if src in ("live", "shadow") and r.get("resolution") not in (None, "unverified"):
            by.setdefault(r["issue_type"], {"live": [], "shadow": []})[src].append(r)
    out = []
    for issue, d in sorted(by.items()):
        if not d["live"] or not d["shadow"]:
            continue
        live = sum(1 for r in d["live"] if r["resolution"] in FIXED) / len(d["live"])
        base = sum(1 for r in d["shadow"] if r["resolution"] in FIXED + ("resolved_itself",)) / len(d["shadow"])
        out.append({"issue_type": issue, "live_cases": len(d["live"]), "shadow_cases": len(d["shadow"]),
                    "live_fixed": round(live, 2), "baseline_gone": round(base, 2), "difference": round(live - base, 2)})
    return out


def safety(rt) -> dict:
    s = rt.settings
    runs = rt.store.learning_runs(1)
    return {"frozen": rt.loop.frozen(), "freeze_env": bool(s.learning_freeze),
            "freeze_policy": rt.store.get_policy("learning.freeze", {}) or {},
            "capture": s.learning_capture, "apply": s.learning_apply, "backfill": s.learning_backfill,
            "store": s.resolved_store_kind, "erase_leavers": s.erase_leavers,
            "retention_days": {"experiences": s.retain_experience_days, "exposure": s.retain_exposure_days,
                               "learning_runs": s.retain_learning_run_days},
            "erased": len(rt.store.get_policy("learning.erased", {}) or {}),
            "gates": rt.store.get_policy("learning.gates", {}) or {}, "gate_floor": GATE_FLOOR,
            "last_run": runs[0] if runs else None}


# a gate below these would let a handful of cases change everyone's notices (13 plan, section 7.1)
GATE_FLOOR = {"min_experiences": 5, "min_people": 5, "team_min_people": 3}
