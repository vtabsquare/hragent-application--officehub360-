"""The Assist Catalog (plan section 6.2).

A list, written by people, of the concrete help for each issue type. The AI
model never invents help. Each entry has an ID and a variant, so variants can
be compared fairly. Assists only ever explain, link and ask: nothing writes to
the app's data, the person makes the change in the app as today.
"""
from __future__ import annotations

import zlib
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .adapters import STANDARD_BUTTONS, Adapter


@dataclass(frozen=True)
class Assist:
    id: str
    issue_type: str
    variant: str = "A"
    cause_first: bool = False          # B-style: the likely cause is named before anything else
    default_cause: Optional[str] = None  # fix_type assumed most likely until the playbook learns better
    description: str = ""


CATALOG: Dict[str, Assist] = {a.id: a for a in [
    Assist("review_entries_A", "logged_over_shift", "A", False, None,
           "Plain alert: the days and totals, and a link to the timesheet."),
    Assist("review_entries_B", "logged_over_shift", "B", True, "timer_trimmed",
           "Likely cause first: 'Most often a timer was left running', then the days and totals."),
    Assist("stop_timer_A", "timer_past_shift_end", "A", False, None,
           "Your timer is still running after shift end: stop it or keep it if you are still working."),
]}


def catalog_for(adapter: Adapter) -> List[Assist]:
    """Authored assists for this issue type; a plain default when none are written yet."""
    found = [CATALOG[i] for i in adapter.assists if i in CATALOG]
    return found or [Assist(f"{adapter.issue_type}_A", adapter.issue_type, "A", False, None,
                            "Plain alert with the facts and a link to the right page.")]


def _bucket(*parts: Any) -> int:
    return zlib.crc32("|".join(str(p) for p in parts).encode()) % 100


def choose(adapter: Adapter, case_key: str, recommended_variant: Optional[str] = None,
           test_share: float = 0.0) -> Assist:
    """The approved playbook variant wins; otherwise the default (first) assist. A variant test,
    only after an L3 enables it, shows the alternative to a small stable share (default 20%)."""
    options = catalog_for(adapter)
    if recommended_variant:
        hit = next((a for a in options if a.variant == recommended_variant), None)
        if hit:
            return hit
    default = options[0]
    if test_share > 0 and len(options) > 1 and _bucket(adapter.issue_type, case_key) < int(round(test_share * 100)):
        return next((a for a in options if a.id != default.id), default)
    return default


def cause_sentence(adapter: Adapter, fix_type: Optional[str]) -> str:
    text = adapter.likely_cause_text.get(fix_type or "")
    return f"Most often {text}." if text else ""


def buttons(adapter: Adapter) -> List[Dict[str, str]]:
    out = [STANDARD_BUTTONS[0]] + list(adapter.extra_buttons) + STANDARD_BUTTONS[1:]
    return [{"action": a, "label": label} for a, label in out]


def payload(adapter: Adapter, assist: Assist, *, hint: Optional[str], likely_cause: Optional[str],
            version: Optional[int]) -> Dict[str, Any]:
    """What the popup needs: buttons, the action link, the personal hint. No private text."""
    return {"assist_id": assist.id, "variant": assist.variant, "issue_type": adapter.issue_type,
            "buttons": buttons(adapter), "link": adapter.link, "link_label": adapter.link_label,
            "hint": hint, "likely_cause": likely_cause, "playbook_version": version}
