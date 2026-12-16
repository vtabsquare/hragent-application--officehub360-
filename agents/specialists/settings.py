from __future__ import annotations

from typing import Any, Dict, List

from ..core.bus import BaseAgent, capability


class SettingsAgent(BaseAgent):
    """Looks after login, role, shift, holiday, leave type and face verification settings (16 plan, D2).

    It prepares changes and reports what is locked or missing. The change itself goes through the action engine:
    a person confirms, the portal saves, and the database access here stays read-only like every other agent's.
    """

    key = "settings"
    name = "Settings Agent"
    role = "Login, roles, shifts, holidays, leave types and face verification"
    icon = "fa-gear"
    color = "#64748b"
    watches = ["crc6f_hr_login_detailses", "employee_shift_settings", "shift_presets", "crc6f_hr_holidayses", "role_permissions"]

    @capability("Accounts that are locked right now, with the number of wrong passwords")
    def locked_accounts(self, workflow_id=None) -> List[Dict[str, Any]]:
        read = getattr(self.rt.repo, "accounts", None)
        return [a for a in read() if a["status"] == "locked" and a["employee_id"]] if read else []

    @capability("The shift, working week and preset that count for a person today")
    def shift_of(self, employee_id: str, workflow_id=None) -> Dict[str, Any]:
        s = self.rt.repo.shift_book().for_employee(employee_id)
        return {"start": s.shift_start, "end": s.shift_end, "work_week": s.work_week, "preset": s.preset_name,
                "grace_minutes": s.grace_minutes}

    @capability("What this agent can prepare; a person always confirms")
    def can_change(self, workflow_id=None) -> List[str]:
        return [a.title for a in self.rt.actions.actions.values() if a.agent == self.key]
