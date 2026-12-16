"""The playbook: approved recommendations, scope order, versioning, rollback (plan section 6.7).

Before choosing what to say, the Supervisor asks for the approved
recommendation for that issue type, in this order: employee, then team, then
global (then the issue type's family), then the built-in default. Every approve
or retire bumps the playbook version, which is stamped on each new case, so any
behaviour change can be traced and replayed. Retiring an entry restores the
previous rule on the next case. Rows are never deleted.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .adapters import ADAPTERS, all_adapters, family_of

SCOPE_ORDER = ("employee", "team", "global")


class Playbook:
    def __init__(self, rt):
        self.rt = rt

    @property
    def store(self):
        return self.rt.store

    def version(self) -> int:
        return self.store.active_playbook_version()

    def approved(self, issue_type: str, kind: str) -> List[Dict[str, Any]]:
        names = {issue_type}
        fam = family_of(issue_type)
        if fam:
            names.add(fam)
        return [e for e in self.store.playbook_entries(status="approved", kind=kind) if e["issue_type"] in names]

    def resolve(self, issue_type: str, kind: str, employee_id: Optional[str] = None,
                team_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        rows = self.approved(issue_type, kind)
        if not rows:
            return None
        want = {"employee": employee_id, "team": team_id, "global": ""}
        for scope in SCOPE_ORDER:
            if scope != "global" and not want[scope]:
                continue
            # the issue type's own entry beats its family's, newest first
            hits = [e for e in rows if e["scope_type"] == scope and (e.get("scope_id") or "") == (want[scope] or "")]
            hits.sort(key=lambda e: (e["issue_type"] != issue_type, -(e.get("version") or 0)))
            if hits:
                return hits[0]
        return None

    def scenario_settings(self, scenario_id: str) -> Dict[str, Any]:
        """Settings changed by approved prevention entries that target this scenario (e.g. K15 to everyone)."""
        out: Dict[str, Any] = {}
        rows = sorted(self.store.playbook_entries(status="approved", kind="prevention"),
                      key=lambda e: e.get("version") or 0)
        for e in rows:
            rec = e.get("recommendation") or {}
            if rec.get("scenario_id") == scenario_id:
                out.update(rec.get("settings") or {})
        return out

    def is_retired(self, issue_type: str) -> bool:
        return self.resolve(issue_type, "retire") is not None

    # ------------------------------------------------------------- decisions
    def decide(self, entry_id: int, approve: bool, by: str) -> Dict[str, Any]:
        if not by:
            raise ValueError("a named reviewer is required")
        e = self.store.get_playbook_entry(int(entry_id))
        if not e:
            return {"ok": False, "error": "not found"}
        if e["status"] != "proposed":
            return {"ok": False, "error": f"already {e['status']}"}
        version = self.store.bump_playbook_version(by) if approve else None
        row = self.store.decide_playbook_entry(int(entry_id), bool(approve), by, version)
        if approve:
            for old in self.store.playbook_entries(status="approved", kind=e["kind"], issue_type=e["issue_type"]):
                if old["id"] != e["id"] and (old["scope_type"], old.get("scope_id") or "") == \
                        (e["scope_type"], e.get("scope_id") or ""):
                    self.store.retire_playbook_entry(old["id"], by, status="superseded")
        self.store.audit(by, "playbook.approve" if approve else "playbook.reject", f"playbook:{entry_id}",
                         {"kind": e["kind"], "issue_type": e["issue_type"], "scope_type": e["scope_type"],
                          "scope_id": e.get("scope_id"), "recommendation": e.get("recommendation"), "version": version})
        return {"ok": True, "entry": row, "version": version}

    def retire(self, entry_id: int, by: str) -> Dict[str, Any]:
        if not by:
            raise ValueError("a named reviewer is required")
        e = self.store.get_playbook_entry(int(entry_id))
        if not e:
            return {"ok": False, "error": "not found"}
        if e["status"] not in ("approved", "proposed"):
            return {"ok": False, "error": f"already {e['status']}"}
        was_live = e["status"] == "approved"
        row = self.store.retire_playbook_entry(int(entry_id), by)
        version = self.store.bump_playbook_version(by) if was_live else self.version()
        self.store.audit(by, "playbook.retire", f"playbook:{entry_id}",
                         {"kind": e["kind"], "issue_type": e["issue_type"], "was_live": was_live, "version": version})
        return {"ok": True, "entry": row, "version": version}


def issue_types() -> List[str]:
    return sorted({a.issue_type for a in all_adapters()})


def scenario_for_issue(issue_type: str) -> Optional[str]:
    return next((sid for sid, a in ADAPTERS.items() if a.issue_type == issue_type), None)
