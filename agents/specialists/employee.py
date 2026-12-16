from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from ..core.bus import BaseAgent, capability


class EmployeeAgent(BaseAgent):
    key = "employee"
    name = "Employee & Hierarchy Agent"
    role = "Profiles, reporting lines and access levels"
    icon = "fa-sitemap"
    color = "#8b5cf6"
    watches = ["crc6f_table12s", "crc6f_hierarchies", "crc6f_hr_login_detailses"]

    def _directory(self) -> Dict[str, Dict[str, Any]]:
        acl = self.rt.repo.access_levels()
        out = {}
        for e in self.rt.repo.employees():
            out[e["employee_id"]] = {**e, "level": (acl.get(e["employee_id"]) or {}).get("level", "L1")}
        return out

    @capability("Profile (name, email, department, access level) for an employee")
    def get_profile(self, employee_id: str, workflow_id=None) -> Optional[Dict[str, Any]]:
        return self._directory().get(employee_id)

    @capability("Who to escalate to: reporting managers first, then L2/L3 admins (skips people on leave)")
    def get_escalation_chain(self, employee_id: str, day: date, workflow_id=None) -> Dict[str, Any]:
        directory = self._directory()
        managers = [m for m in self.rt.repo.managers().get(employee_id, []) if m in directory and m != employee_id]
        first_line, skipped = [], []
        for m in managers:
            if not directory[m].get("active"):
                continue
            # agent-to-agent: is this manager on leave today?
            lv = self.ask("leave", "get_leave_on", {"employee_id": m, "day": day}, workflow_id)
            if lv.get("state") == "approved" and not lv.get("half_day"):
                skipped.append(m)
                continue
            first_line.append(_person(directory[m], "manager"))
        admins = [_person(p, "admin") for p in directory.values()
                  if p.get("active") and p["level"] in ("L2", "L3", "L5") and p["employee_id"] != employee_id
                  and p["employee_id"] not in {x["employee_id"] for x in first_line}]
        admins.sort(key=lambda p: (0 if p["level"] in ("L3", "L5") else 1, p["employee_id"]))
        if not first_line:
            first_line = admins[:2]
        return {"first_line": first_line, "admins": admins[:3], "skipped_on_leave": skipped}

    @capability("All L3 admins (for digests)")
    def admins(self, workflow_id=None) -> List[Dict[str, Any]]:
        return [_person(p, "admin") for p in self._directory().values() if p.get("active") and p["level"] in ("L3", "L5")]

    @capability("Display names for a list of employee ids")
    def names(self, employee_ids: List[str], workflow_id=None) -> Dict[str, str]:
        d = self._directory()
        return {e: d[e]["name"] for e in employee_ids if e in d}

    @capability("Everyone in the directory with access level and active flag")
    def directory(self, workflow_id=None) -> List[Dict[str, Any]]:
        return [{"employee_id": p["employee_id"], "name": p["name"], "level": p["level"], "active": p.get("active")}
                for p in self._directory().values()]

    @capability("HR / admin people (L2 and L3) for operational flags")
    def hr_admins(self, workflow_id=None) -> List[Dict[str, Any]]:
        rows = [_person(p, "admin") for p in self._directory().values() if p.get("active") and p["level"] in ("L2", "L3", "L5")]
        return sorted(rows, key=lambda p: (0 if p["level"] in ("L3", "L5") else 1, p["employee_id"]))

    @capability("L4 cross-team viewers: read-only digests and trends only, never escalation targets")
    def viewers(self, workflow_id=None) -> List[Dict[str, Any]]:
        return [_person(p, "viewer") for p in self._directory().values() if p.get("active") and p["level"] == "L4"]

    # ------------------------------------------------ hierarchy health (Phase 1)
    @capability("Employees whose reporting chain is empty (managers inactive, missing or on leave)")
    def orphaned_reports(self, day: date, workflow_id=None) -> List[Dict[str, Any]]:
        directory = self._directory()
        on_leave = set(self.ask("leave", "on_leave", {"day": day}, workflow_id))
        out = []
        for emp, mgrs in sorted(self.rt.repo.managers().items()):
            me = directory.get(emp)
            mgrs = [m for m in mgrs if m and m != emp]
            if not me or not me.get("active") or not mgrs:
                continue
            why = []
            for m in mgrs:
                p = directory.get(m)
                if not p:
                    why.append(f"{m} not in the employee list")
                elif not p.get("active"):
                    why.append(f"{p['name']} is inactive")
                elif m in on_leave:
                    why.append(f"{p['name']} is on leave")
                else:
                    why = []
                    break
            if why:
                out.append({"employee_id": emp, "name": me["name"], "managers": mgrs, "why": "; ".join(why),
                            "temporary": all("on leave" in w for w in why)})
        return out

    @capability("Recent joiners who still have no reporting manager after N days")
    def new_hires_without_manager(self, day: date, after_days: int = 7, recent_days: int = 90,
                                  workflow_id=None) -> List[Dict[str, Any]]:
        directory = self._directory()
        managers = self.rt.repo.managers()
        out = []
        for emp, doj in sorted(self.rt.repo.join_dates().items()):
            p = directory.get(emp)
            if not p or not p.get("active") or not doj:
                continue
            doj = doj if isinstance(doj, date) and not isinstance(doj, datetime) else date.fromisoformat(str(doj)[:10])
            age = (day - doj).days
            if after_days <= age <= recent_days and not [m for m in managers.get(emp, []) if m in directory]:
                out.append({"employee_id": emp, "name": p["name"], "joined": doj, "days_since_joining": age})
        return out

    @capability("People whose access level does not match their role (e.g. L1 with direct reports)")
    def level_mismatches(self, workflow_id=None) -> List[Dict[str, Any]]:
        directory = self._directory()
        reports: Dict[str, List[str]] = {}
        for emp, mgrs in self.rt.repo.managers().items():
            if emp in directory and directory[emp].get("active"):
                for m in mgrs:
                    reports.setdefault(m, []).append(emp)
        out = []
        for m, rs in sorted(reports.items()):
            p = directory.get(m)
            if p and p.get("active") and p["level"] == "L1":
                out.append({"employee_id": m, "name": p["name"], "level": p["level"], "direct_reports": sorted(rs),
                            "issue": f"L1 user manages {len(rs)} people (doing L2 work as L1)"})
        return out

    @capability("Org health: share of employees with a resolvable reporting chain")
    def chain_health(self, day: date, workflow_id=None) -> Dict[str, Any]:
        active = [e for e, p in self._directory().items() if p.get("active")]
        orphans = self.orphaned_reports(day, workflow_id=workflow_id)
        no_mgr = [e for e in active if not self.rt.repo.managers().get(e)]
        bad = {o["employee_id"] for o in orphans} | set(no_mgr)
        return {"employees": len(active), "unresolvable": len(bad),
                "resolvable_pct": round(100 * (len(active) - len(bad)) / len(active)) if active else None}

    # ------------------------------------------------ lifecycle (Phase 2)
    @capability("Assets still assigned to someone who has left (inactive or no longer an employee)")
    def leaver_assets(self, workflow_id=None) -> List[Dict[str, Any]]:
        directory = self._directory()
        out = []
        for a in self.rt.repo.assets_for(None):
            if a.get("status") in ("returned", "available", "retired", "disposed"):
                continue
            p = directory.get(a["employee_id"])
            if p is None or not p.get("active"):
                out.append({**a, "owner_name": (p or {}).get("name") or a.get("assigned_to") or a["employee_id"],
                            "why": "owner is inactive" if p else "owner is no longer in the employee list"})
        return out

    @capability("New-hire onboarding records past their joining date with checklist items still open")
    def onboarding_overdue(self, day: date, overdue_after_days: int = 3, workflow_id=None) -> List[Dict[str, Any]]:
        out = []
        for o in self.rt.repo.onboarding_status(None):
            doj = o.get("doj")
            if not doj:
                continue
            doj = doj if isinstance(doj, date) and not isinstance(doj, datetime) else date.fromisoformat(str(doj)[:10])
            late = (day - doj).days
            open_items = []
            if str(o.get("documents_status") or "").lower() not in ("completed", "complete", "verified", "done"):
                open_items.append(f"documents {str(o.get('documents_status') or 'pending').lower()}")
            if str(o.get("offer_reply") or "").lower() not in ("accepted", "yes"):
                open_items.append("offer not accepted")
            if late >= overdue_after_days and open_items:
                out.append({**o, "days_since_joining": late, "open_items": open_items})
        return out


def _person(p: Dict[str, Any], audience: str) -> Dict[str, Any]:
    return {"employee_id": p["employee_id"], "name": p["name"], "first_name": p.get("first_name"),
            "email": p.get("email"), "level": p.get("level"), "audience": audience}
