"""The module adapter: the only per-module work (plan section 7).

Each module group declares, per check, five things: what to remember
(features), which help to offer (assists), how to tell whether the problem is
gone (verify), how it was fixed (fix types) and how long to watch (fix window).
Everything else in agents/learning is shared code.

verify modes
  rerun    inform-only checks: the case stays open in WATCHING and the same
           check is re-run on fresh data until the case is no longer reported
  rollup   like rerun, but one case lists many items (for L3/HR); verified item
           by item and the experience stores the share fixed
  answer   ask-and-answer checks: a chosen reason is the "fix" (reason_given)
  outcome  the original 28 scenarios: their own state machine already decides,
           so its outcome is read into an experience without changing it
  none     digests and reports: only whether they were opened is recorded
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

Case = Dict[str, Any]


@dataclass
class Adapter:
    module: str
    issue_type: str
    scenario_id: str
    verify: str = "rerun"                     # rerun | rollup | answer | outcome | none
    # numbers and categories to remember (no text). Default: the case's "metrics" dict
    features: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None
    assists: List[str] = field(default_factory=list)
    # fix_type -> plain words used in hints ("trimming a long timer")
    fix_types: Dict[str, str] = field(default_factory=dict)
    # True when the check's own condition IS the single fix named in fix_types (a missing check-in is fixed
    # by checking in), so "the check no longer reports it" is evidence of that fix type. When False and no
    # classify function can compare rows, a fix is recorded as "unknown" instead of guessing.
    definitive_fix: bool = False
    fix_window: float = 3.0                   # working days to watch
    recheck_minutes: int = 60
    learnable: List[str] = field(default_factory=lambda: ["assist", "timing", "escalation_wait", "retire"])
    # IDs and numbers of the rows involved, taken at detection and again at verification
    snapshot: Optional[Callable[[Any, Case], Dict[str, Any]]] = None
    classify: Optional[Callable[[Dict[str, Any], Dict[str, Any], Optional[str]], Optional[str]]] = None
    personal: bool = True                     # the case is about the person who is told
    escalate_to: Optional[str] = None         # audience told when still not fixed at window end
    # starting conditions worth preventing: feature flag -> what to propose (prevention learner)
    precursors: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    # threshold learnable from labelled outcomes: param, feature, bounds, step
    threshold: Optional[Dict[str, Any]] = None
    family: Optional[str] = None              # pooled with similar issue types when evidence is thin
    # original scenarios: outcome code (or final state) -> (resolution, fix_type)
    outcome_map: Dict[str, Tuple[str, Optional[str]]] = field(default_factory=dict)
    # the response buttons beyond Fixed it / Not applicable / Remind me later
    extra_buttons: List[Tuple[str, str]] = field(default_factory=list)
    link: str = "#/"
    link_label: str = "Open"
    likely_cause_text: Dict[str, str] = field(default_factory=dict)   # fix_type -> "a timer was left running"
    # 13 plan, section 5.3: bump when verify, fix types or the classifier change, so old rows can be told apart
    version: int = 1
    # 13 plan, section 6.3: why a check learns nothing beyond whether its notice is useful (digests, privacy)
    no_learning: Optional[str] = None

    def features_for(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        raw = self.features(ctx) if self.features else (ctx.get("metrics") or {})
        return clean_features(raw)

    @property
    def watches(self) -> bool:
        return self.verify in ("rerun", "rollup")

    @property
    def version_tag(self) -> str:
        return f"{self.scenario_id}@v{self.version}"


def clean_features(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Numbers, booleans and short category codes only: never free text (privacy test)."""
    out: Dict[str, Any] = {}
    for k, v in (raw or {}).items():
        if isinstance(v, bool) or v is None:
            out[str(k)] = v
        elif isinstance(v, (int, float)):
            out[str(k)] = round(float(v), 2) if isinstance(v, float) else v
        elif isinstance(v, str) and len(v) <= 24 and " " not in v.strip():
            out[str(k)] = v
    return out


# ---------------------------------------------------------------- registry
ADAPTERS: Dict[str, Adapter] = {}
FAMILIES: Dict[str, List[str]] = {}

STANDARD_BUTTONS = [("fixed_it", "Fixed it"), ("not_applicable", "Not applicable"), ("later", "Remind me later")]


def register(adapters: Iterable[Adapter]) -> None:
    for a in adapters:
        ADAPTERS[a.scenario_id] = a
        if a.family:
            FAMILIES.setdefault(a.family, [])
            if a.issue_type not in FAMILIES[a.family]:
                FAMILIES[a.family].append(a.issue_type)


def adapter_for(scenario_id: str) -> Optional[Adapter]:
    _load()
    return ADAPTERS.get(scenario_id)


def adapters_for_issue(issue_type: str) -> List[Adapter]:
    _load()
    return [a for a in ADAPTERS.values() if a.issue_type == issue_type]


def all_adapters() -> List[Adapter]:
    _load()
    return list(ADAPTERS.values())


def family_of(issue_type: str) -> Optional[str]:
    _load()
    return next((f for f, members in FAMILIES.items() if issue_type in members), None)


MODULES = ("time_tracker", "attendance", "projects", "leave", "permission", "approvals", "hr_security", "analytics")
_loaded = False


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from . import analytics, approvals, attendance, hr_security, leave, permission, projects, time_tracker  # noqa: F401
    from . import scenarios13  # noqa: F401  (13 plan: the checks doc 12 added)


# --------------------------------------------------------------- helpers
def personal(sid: str, module: str, issue_type: str, **kw) -> Adapter:
    return Adapter(module=module, issue_type=issue_type, scenario_id=sid, verify=kw.pop("verify", "rerun"), **kw)


def team_case(sid: str, module: str, issue_type: str, **kw) -> Adapter:
    """A case told to a manager or first-line lead about someone else's records."""
    kw.setdefault("personal", False)
    kw.setdefault("learnable", ["timing", "escalation_wait", "retire"])
    return Adapter(module=module, issue_type=issue_type, scenario_id=sid, verify=kw.pop("verify", "rerun"), **kw)


def rollup(sid: str, module: str, issue_type: str, **kw) -> Adapter:
    """One case listing many items for HR / L3: small volumes, so priority and retirement."""
    kw.setdefault("personal", False)
    kw.setdefault("fix_window", 5.0)
    kw.setdefault("recheck_minutes", 240)
    kw.setdefault("learnable", ["escalation_wait", "retire"])
    kw.setdefault("fix_types", {"data_corrected": "correcting the records"})
    kw.setdefault("definitive_fix", True)  # the list is about records that are wrong: right records = corrected
    return Adapter(module=module, issue_type=issue_type, scenario_id=sid, verify="rollup", **kw)


def asked(sid: str, module: str, issue_type: str, **kw) -> Adapter:
    kw.setdefault("fix_types", {"reason_given": "giving a reason"})
    kw.setdefault("learnable", ["timing", "retire"])
    return Adapter(module=module, issue_type=issue_type, scenario_id=sid, verify="answer", **kw)


def original(sid: str, module: str, issue_type: str, outcome_map: Dict[str, Tuple[str, Optional[str]]], **kw) -> Adapter:
    kw.setdefault("learnable", ["timing", "escalation_wait", "retire"])
    return Adapter(module=module, issue_type=issue_type, scenario_id=sid, verify="outcome", outcome_map=outcome_map, **kw)


def digest(sid: str, module: str, issue_type: str, **kw) -> Adapter:
    kw.setdefault("personal", False)
    kw.setdefault("learnable", ["retire"])
    return Adapter(module=module, issue_type=issue_type, scenario_id=sid, verify="none", **kw)
