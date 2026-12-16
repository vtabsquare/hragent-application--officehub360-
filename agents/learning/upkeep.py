"""Nightly upkeep of the agents' learning records (13 plan, sections 5.3, 7.3 and 9).

  exposure()   one row per delivered notice: opened, button, dismissed, or no reaction for N days
  retention()  deletes learning records older than the agreed periods (24 months, 6 months, 24 months)
  leavers()    an employee deleted in the application loses their id from the agents' learning records

Everything here touches the agents' own store only. The application is read, never written.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

DISMISS = ("not_applicable",)
EXPOSURE_DAYS = 30  # notices younger than this are (re)summarised each night


def _dt(v: Any) -> Optional[datetime]:
    if v is None or isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def exposure(rt, days: int = EXPOSURE_DAYS) -> Dict[str, int]:
    """Summarise what happened to each delivered notice. Buttons come from the popup feedback; "opened" from the
    feedback or the notification's read time. A notice with neither gets its days without a reaction."""
    store, now = rt.store, rt.now()
    since = now - timedelta(days=days)
    wf_cache: Dict[str, Optional[Dict[str, Any]]] = {}
    written = 0
    for n in store.recent_notifications(20000):
        created = _dt(n.get("created_at"))
        if n.get("status") != "sent" or not n.get("id") or (created and created < since):
            continue
        wid = n.get("workflow_id")
        if wid and wid not in wf_cache:
            wf_cache[wid] = store.get_workflow(wid)
        wf = wf_cache.get(wid) or {}
        if wf.get("drill"):
            continue
        acts = store.feedback_for(notification_id=n["id"])
        buttons = [f["action"] for f in acts if f["action"] != "opened"]
        opened = next((_dt(f["at"]) for f in acts if f["action"] == "opened"), None) or _dt(n.get("read_at"))
        reacted = bool(opened or buttons)
        row = {"notification_id": int(n["id"]), "workflow_id": wid, "scenario_id": wf.get("scenario_id"),
               "audience": n.get("audience"), "delivered_at": created, "opened_at": opened,
               "button": buttons[-1] if buttons else None, "dismissed": any(b in DISMISS for b in buttons),
               "no_reaction_days": None if reacted or not created else max(0, (now - created).days),
               "updated_at": now}
        store.upsert_exposure(row)
        written += 1
    return {"exposure_rows": written}


def retention(rt) -> Dict[str, int]:
    """Delete beyond the agreed periods (13 plan, section 9). A period of 0 keeps the records."""
    s, now, out = rt.settings, rt.now(), {}
    for kind, days in (("experiences", s.retain_experience_days), ("exposure", s.retain_exposure_days),
                       ("learning_runs", s.retain_learning_run_days)):
        out[f"purged_{kind}"] = rt.store.purge_before(kind, now - timedelta(days=int(days))) if int(days or 0) > 0 else 0
    if any(out.values()):
        rt.store.audit("system", "learning.retention", None, out)
    return out


def erase(rt, employee_id: str, by: str) -> Dict[str, Any]:
    """On request (L3) or for a leaver: remove the person from the agents' learning records.
    Experiences and outcomes keep their numbers for group learning but lose the employee id; button presses and
    per-person learned values are deleted; playbook entries scoped to the person are retired."""
    emp = str(employee_id or "").strip().upper()
    if not emp:
        return {"ok": False, "error": "employee_id is required"}
    res = rt.store.erase_employee(emp)
    # per-person learned overrides kept in scenario settings (the original learned-threshold mechanism)
    overrides_removed = 0
    for sid, row in (rt.store.scenarios() or {}).items():
        cfg = dict(row.get("settings") or {})
        lo = cfg.get("learned_overrides") or {}
        changed = False
        for param, per in list(lo.items()):
            if isinstance(per, dict) and emp in per:
                per = {k: v for k, v in per.items() if k != emp}
                lo[param] = per
                changed = True
                overrides_removed += 1
        if changed:
            cfg["learned_overrides"] = lo
            rt.store.upsert_scenario(sid, row.get("name") or sid, bool(row.get("enabled", True)),
                                     bool(row.get("shadow_mode", False)), cfg, by, overwrite=True)
    res["learned_overrides"] = overrides_removed
    erased = rt.store.get_policy("learning.erased", {}) or {}
    erased[emp] = {"at": rt.now().isoformat(), "by": by}
    rt.store.set_policy("learning.erased", erased, by)
    rt.store.audit(by, "learning.erase", emp, res)
    return {"ok": True, "employee_id": emp, **res}


def leavers(rt) -> Dict[str, int]:
    """Employees deleted in the application (no longer in its employee list at all) are erased once."""
    if not getattr(rt.settings, "erase_leavers", True):
        return {"leavers_erased": 0}
    try:
        known = {e["employee_id"] for e in rt.repo.employees()}
    except Exception:
        return {"leavers_erased": 0}
    if not known:  # an empty read must never erase everyone
        return {"leavers_erased": 0}
    done = set((rt.store.get_policy("learning.erased", {}) or {}).keys())
    seen = {e.get("employee_id") for e in rt.store.experiences(limit=50000) if e.get("employee_id")}
    gone = sorted(seen - known - done)
    for emp in gone:
        erase(rt, emp, "retention:leaver")
    return {"leavers_erased": len(gone)}


def nightly(rt) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for step in (exposure, retention, leavers):
        try:
            out.update(step(rt))
        except Exception as exc:  # upkeep never stops the learning cycle
            out[f"{step.__name__}_error"] = type(exc).__name__
    return out
