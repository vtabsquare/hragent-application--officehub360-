"""Scenario register (11 plan, enabler E5 and section 10a).

A machine-readable list built from the catalogue document (04_SCENARIO_CATALOG.md) and the running
code: ID, name, type, audience, catalogue status, the code scenario that implements it, owner agent,
on/off, shadow, why it cannot run, last run, cases in the last 30 days. The Operations Room shows it.

The agents still run from code. The register is for people and for audit; tests/test_coverage.py
fails if the catalogue and the code drift apart.
"""
from __future__ import annotations

import os
import re
from datetime import timedelta
from typing import Any, Dict, List

CATALOGUE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                         "04_SCENARIO_CATALOG.md")
ROW = re.compile(r"^\|\s*([A-Z]{1,8}-?\d+[A-Z]?)\s*\|(.+?)\|(.+?)\|(.+?)\|(.+?)\|\s*$")
CODE_ID = re.compile(r"`([A-Z]+-?\d+[A-Z]?)`")
# Built as browser agents (Supervisor Companion, Time Tracker detector, assistant), not as server scenarios
BROWSER = {"K1", "K2", "K3", "K4", "K5", "H1", "Q1", "Q2", "Y1", "Y2", "Y3", "Y5", "V12"}
# Built as API features of the agents service, used on request rather than on a schedule
API = {"Y4": "/me/policy-answer", "Y6": "/drafts/letter"}


def parse_catalogue(path: str = CATALOGUE) -> List[Dict[str, Any]]:
    out, section = [], ""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    for line in lines:
        if line.startswith("## "):
            section = line[3:].strip()
        m = ROW.match(line)
        if m:
            cid, name, typ, aud, status = (x.strip() for x in m.groups())
            out.append({"id": cid, "name": name, "type": typ, "for": aud, "status": status, "section": section,
                        "code_ids": CODE_ID.findall(status)})
    return out


def _status_word(status: str) -> str:
    s = status.lower()
    for w in ("built", "part", "app", "new", "data", "left aside", "blocked"):
        if s.startswith(w):
            return w
    return s.split(" ")[0] if s else ""


def build(rt) -> Dict[str, Any]:
    from ..learning.ready import learning_field

    sup = rt.supervisor
    rows = rt.store.scenarios()
    since = rt.now().date() - timedelta(days=30)
    counts: Dict[str, int] = {}
    for w in rt.store.workflows_in_range(since, rt.now().date(), limit=50000):
        counts[w["scenario_id"]] = counts.get(w["scenario_id"], 0) + 1

    def code_row(sid: str) -> Dict[str, Any]:
        sc = sup.scenarios.get(sid)
        st = rows.get(sid) or {}
        last = sup.last_runs.get(sid)
        return {"scenario_id": sid, "in_code": bool(sc), "agent": getattr(sc, "agent", None),
                "enabled": bool(st.get("enabled")) if st else False, "shadow": bool(st.get("shadow_mode")),
                "unavailable": getattr(sc, "unavailable", None), "last_run": last.isoformat() if last else None,
                "cases_30d": counts.get(sid, 0), "settings": st.get("settings") or getattr(sc, "defaults", {}),
                "learning": learning_field(sid)}  # 13 plan: adapter, verify mode, learning ready

    entries, seen = [], set()
    for c in parse_catalogue():
        ids = [i for i in ([c["id"]] + c["code_ids"]) if i in sup.scenarios] or c["code_ids"]
        seen.update(ids)
        entries.append({**c, "status_word": _status_word(c["status"]), "code": [code_row(i) for i in ids],
                        "runs_in": "browser" if c["id"] in BROWSER else "api" if c["id"] in API
                        else ("server" if ids else "")})
    extra = [{"id": sid, "name": getattr(sc, "name", sid), "type": "", "for": getattr(sc, "audience", ""),
              "status": "In code, not in the catalogue", "status_word": "code only", "section": "",
              "code_ids": [sid], "code": [code_row(sid)], "runs_in": "server"}
             for sid, sc in sorted(sup.scenarios.items()) if sid not in seen]
    summary: Dict[str, int] = {}
    for e in entries:
        summary[e["status_word"]] = summary.get(e["status_word"], 0) + 1
    return {"catalogue_rows": len(entries), "summary": summary, "entries": entries + extra,
            "code_only": [e["id"] for e in extra]}
