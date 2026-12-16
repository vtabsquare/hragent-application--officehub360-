"""Answers "What do you do when an account is locked?" from what the agents really are set to do (16 plan, G2).

Nothing is written down twice: the answer is put together from the scenarios themselves, also the ones added from the
page, with their current on/off state. So it can't go out of date.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, Optional

from .policy_kb import _stem, _tokens

KINDS = {"does": "The person gets a popup and I can do it for them after they say yes.",
         "approval": "I prepare it for the person, and their manager decides in a popup.",
         "decide": "The people who are told can decide in the popup itself.",
         "form": "The popup offers the change with the old and the new value. Nothing is saved until somebody confirms.",
         "tell": "I only tell or ask, because a person has to decide."}
TOLD = {"employee": "the person", "manager": "the reporting manager", "l3": "the admins", "pm": "the project manager"}
NOISE = {"someone", "somebody", "person", "employee", "people", "get", "got", "doe", "happen", "one", "anyone", "an", "still", "been"}


def words(text: str):
    return {w for w in (_stem(x) for x in _tokens(text)) if w not in NOISE}


def explain(rt, topic: str) -> Optional[Dict[str, Any]]:
    from ..core.alert_actions import ALERTS

    q = words(topic)
    rows = [sc for sc in rt.supervisor.scenarios.values() if not getattr(sc, "replaced_by", None)]
    if not q or not rows:
        return None
    docs = {sc.id: words(f"{sc.name} {sc.description}") for sc in rows}
    weight = {w: math.log(1 + len(docs) / (1 + sum(w in d for d in docs.values()))) for w in q}

    def score(sc):
        near = sum(weight[w] for w in q if w in docs[sc.id]) / (sum(weight.values()) or 1)
        return near + 0.25 * len(q & words(sc.name)) / len(q) + (0.1 if getattr(sc, "critical", False) else 0)
    best = max(rows, key=score)
    if score(best) < 0.55:
        return None
    st, entry = rt.scenario_state(best.id), ALERTS.get(best.id) or {}
    about = best.description.rstrip(".") + "."
    if not about.lower().startswith(best.name.lower()):
        about = f"{best.name}. {about}"
    parts = [about]
    told = TOLD.get(getattr(best, "audience", ""))
    if told and not re.search(r"admins|manager|is told", about):
        parts.append(f"I tell {told}.")
    offers = getattr(best, "offers_text", None) or KINDS["form" if getattr(best, "critical", False) else entry.get("kind", "tell")]
    parts.append(offers)
    if getattr(best, "unavailable", None):
        parts.append(f"It can’t run at the moment: {best.unavailable}")
    elif not st["enabled"]:
        parts.append("It is switched off at the moment.")
    return {"title": f"{best.id}: {best.name}", "text": " ".join(parts), "agent": best.agent, "scenario": best.id}
