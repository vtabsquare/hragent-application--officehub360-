"""Re-check one alert on request ("I'm done, check it"), for every scenario that can be checked.

The agent never takes "I fixed it" on trust: it runs the same detection that raised the case, for that one case,
against the data as it is now. The case closes only when the detection no longer finds it.

Results: "gone" (closed now), "still" (the problem is still in the data), "unknown" (this kind of alert has nothing
to re-check, for example a digest).
"""
from __future__ import annotations

from typing import Any, Dict

# summaries and digests: there is nothing to put right, so nothing to re-check
NOT_FIXABLE = {"EOD-01", "ANL-02", "ANL-03", "LRN-01", "LRN-02", "DIG-01", "P14", "C5", "K13", "K14", "E5", "I4"}


def _suffix(workflow_id: str) -> str:
    """WF-H13-20261215-EMP015-2026W51 -> EMP015-2026W51 (the case key with ':' written as '-')."""
    parts = str(workflow_id or "").split("-", 3)
    return parts[3] if len(parts) == 4 else ""


def recheck(rt, wf: Dict[str, Any]) -> str:
    sid = wf.get("scenario_id") or ""
    if wf.get("status") != "open":
        return "gone"
    sup = rt.supervisor
    sc = sup.scenarios.get(sid)
    if not sc or sid in NOT_FIXABLE or wf.get("drill"):
        return "unknown"
    now = rt.now()
    day, emp, wid = now.date(), wf.get("employee_id"), wf["workflow_id"]

    # the live ladders: the person's own state today answers it
    if sid in ("ATT-01", "ATT-02", "PRM-01") and emp:
        status = sup.ask("attendance", "get_today_status", {"employee_id": emp, "day": day}, wid)
        fixed = {"ATT-01": bool(status.get("checked_in")), "ATT-02": not status.get("active"),
                 "PRM-01": bool(status.get("active"))}[sid]
        return "gone" if fixed else "still"

    from ..scenarios.catalog import PatternScenario
    from ..scenarios.extended import CheckScenario

    cfg = rt.scenario_settings(sid)
    if isinstance(sc, CheckScenario):
        loop = getattr(rt, "loop", None)
        run_cfg = loop.effective_settings(sid, cfg) if loop else cfg
        cases = sup.ask(sc.agent, f"check_{sid.lower()}", {"day": day, "now": now, "settings": run_cfg}, wid)
    elif isinstance(sc, PatternScenario) and type(sc).find is not PatternScenario.find:
        cases = sc.find(sup, now, day, cfg)
    else:
        return "unknown"
    want = _suffix(wid)
    key = (wf.get("context") or {}).get("case_key")
    for c in cases or []:
        k = str(c.get("key") or "")
        if (key and k == key) or k.replace(":", "-") == want:
            return "still"
    return "gone"


def close_fixed(rt, wf: Dict[str, Any], employee_id: str) -> None:
    sc = rt.supervisor.scenarios.get(wf.get("scenario_id"))
    rt.supervisor.transition(wf, "FIXED", f"{employee_id} said it was fixed; the agent checked the data again and "
                                          f"the problem is gone", agent=getattr(sc, "agent", "supervisor"),
                             outcome="RESOLVED")
