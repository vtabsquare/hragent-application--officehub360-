"""Daily snapshots in the agents' OWN memory (11 plan, enabler E1).

The application does not record who changed what, or what a value used to be. The agents keep
one small copy a day of the few settings they watch (project end dates, role permissions,
allocation types, shift presets, comp-off balances, head-count, the FaceAuth switch, task phases)
and compare today with earlier days. That tells "what changed", never "who changed it".

Stored as policy rows "snapshot.<name>" in the agents' store (SQLite file or schema agents.*),
never in the application's database. Each keeps the last KEEP_DAYS days.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

KEEP_DAYS = 60
PREFIX = "snapshot."


class Snapshots:
    def __init__(self, store):
        self.store = store

    def _all(self, name: str) -> Dict[str, Any]:
        return self.store.get_policy(PREFIX + name, {}) or {}

    def record(self, name: str, day: date, value: Any) -> None:
        """Today's copy (the last write of a day wins). Older than KEEP_DAYS is dropped."""
        rows = self._all(name)
        rows[day.isoformat()] = value
        cutoff = (day - timedelta(days=KEEP_DAYS)).isoformat()
        rows = {k: v for k, v in rows.items() if k >= cutoff}
        self.store.set_policy(PREFIX + name, rows, "agents:snapshot")

    def history(self, name: str, before: Optional[date] = None) -> List[Tuple[date, Any]]:
        rows = sorted(self._all(name).items())
        out = [(date.fromisoformat(k), v) for k, v in rows]
        return [x for x in out if before is None or x[0] < before]

    def previous(self, name: str, day: date) -> Optional[Tuple[date, Any]]:
        h = self.history(name, before=day)
        return h[-1] if h else None

    def names(self) -> List[str]:
        return []  # policies are not listable on every store; checks know their own names


def diff(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, List[Any]]:
    """Keys added, removed and changed between two flat dicts."""
    old, new = old or {}, new or {}
    return {"added": sorted(k for k in new if k not in old), "removed": sorted(k for k in old if k not in new),
            "changed": sorted(k for k in new if k in old and new[k] != old[k])}
