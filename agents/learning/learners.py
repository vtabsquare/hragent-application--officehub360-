"""Learn from many experiences (plan section 6.6). Not a trained black box.

Every learned item is a rule you can read, with its evidence:

  assist           usual fixes (name the likely cause first) and variant A vs B
  timing           fix rate by hour bucket, inside working hours only
  escalation_wait  how long people really take to fix, so escalations are not pointless
  threshold        from labelled outcomes: "fixed" = true alert, "not applicable" = false alarm
  prevention       the starting condition most fixed cases share -> an earlier check
  retire           alerts mostly dismissed or ignored -> logged only

Guardrails (all adjustable per issue type in policy "learning.gates"):
  * nothing for the whole organisation from fewer than 8 experiences from at least 5 people
  * a team needs 8 experiences from at least 3 of its people; one person's fix never
    changes anyone else's behaviour (that is only a personal hint)
  * held-out validation: the finding must also hold on the newest third of the data
  * proportions are compared with Wilson intervals: B beats A only if B's lower bound
    beats A's upper bound, and it is no worse on recurrence
  * learned values stay inside the adapter's bounds
  * a rejected proposal is not repeated for 30 days
  * every proposal is replayed on the last 30 days before an L3 sees it
Nothing is applied here: an L3 approves each entry in the Operations Room.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..core.bus import jsonable
from .adapters import FAMILIES, Adapter, adapters_for_issue, all_adapters

FIXED = ("fixed_by_user", "fixed_by_other")
GATES = {"min_experiences": 8, "min_people": 5, "team_min_people": 3, "cause_share": 0.5, "cause_low": 0.45,
         "precursor_low": 0.6, "retire_min": 30, "retire_share": 0.8, "reject_cooldown_days": 30,
         "replay_days": 30, "bucket_min": 8, "threshold_keep_true": 0.9, "threshold_min_false_removed": 0.25}
HOUR_BUCKETS = ((9, 11), (11, 13), (13, 15), (15, 18))
Z_COMPARE = 1.96          # comparisons between groups: 95% intervals must not overlap
Z_BUCKETS = 2.5           # the best of four hour buckets: corrected for picking the best one

Proposal = Dict[str, Any]


# ----------------------------------------------------------------- stats
def wilson(k: int, n: int, z: float = 1.645) -> Tuple[float, float]:
    """90% Wilson score interval for a proportion: sane for small samples and 0% / 100%."""
    if n <= 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def _pct(x: float) -> int:
    return int(round(100 * x))


def _people(rows: Iterable[Dict[str, Any]]) -> int:
    return len({r.get("employee_id") for r in rows if r.get("employee_id")})


def _split(rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Older two thirds to learn from, newest third held out to check the finding still holds."""
    rows = sorted(rows, key=lambda r: str(r.get("raised_at") or ""))
    cut = max(1, (2 * len(rows)) // 3)
    return rows[:cut], rows[cut:]


def _when(r: Dict[str, Any], key: str = "raised_at") -> Optional[datetime]:
    v = r.get(key)
    if isinstance(v, datetime) or v is None:
        return v
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def _recent(rows: List[Dict[str, Any]], now: datetime, days: int) -> List[Dict[str, Any]]:
    since = now - timedelta(days=days)
    return [r for r in rows if (_when(r) or now) >= since]


# ============================================================== learners
class Learners:
    def __init__(self, rt):
        self.rt = rt
        self.now = rt.now()

    @property
    def store(self):
        return self.rt.store

    def gates(self, issue_type: str) -> Dict[str, Any]:
        saved = (self.store.get_policy("learning.gates", {}) or {}).get(issue_type) or {}
        return {**GATES, **saved}

    def enough(self, rows: List[Dict[str, Any]], g: Dict[str, Any], scope_type: str) -> bool:
        need_people = g["min_people"] if scope_type == "global" else g["team_min_people"]
        return len(rows) >= g["min_experiences"] and _people(rows) >= need_people

    def scopes(self, rows: List[Dict[str, Any]], g: Dict[str, Any], teams: bool) -> List[Tuple[str, str, List[Dict[str, Any]]]]:
        out = [("global", "", rows)] if self.enough(rows, g, "global") else []
        if teams:
            by: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                if r.get("team_id"):
                    by.setdefault(r["team_id"], []).append(r)
            out += [("team", t, rs) for t, rs in sorted(by.items()) if self.enough(rs, g, "team")]
        return out

    # ------------------------------------------------------------- run
    def run(self) -> Dict[str, Any]:
        rows = self.store.experiences(limit=50000)
        by_issue: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            by_issue.setdefault(r["issue_type"], []).append(r)
        loop = getattr(self.rt, "loop", None)
        frozen = bool(loop and loop.frozen())
        blocked = self.blocked(by_issue)
        if frozen:  # 13 plan, section 10.3: recording continues, nothing is recomputed
            out = {"experiences": len(rows), "issue_types": len(by_issue), "considered": 0, "proposed": 0,
                   "entry_ids": [], "frozen": True, "blocked": blocked}
            self.log_run(out)
            return out
        proposals: List[Proposal] = []
        for issue, rs in sorted(by_issue.items()):
            adapters = adapters_for_issue(issue)
            if not adapters:
                continue
            a = adapters[0]
            g = self.gates(issue)
            learnable = set(a.learnable)
            # 13 plan, sections 7.2 and 7.4: each learner reads only the sources it may use
            live, timed = by_source(rs, LIVE), by_source(rs, LIVE_AND_BACKFILL)
            if "assist" in learnable:
                proposals += self.usual_fix(a, live, g) + self.variants(a, live, g)
            if "timing" in learnable:
                proposals += self.timing(issue, timed, g)
            if "escalation_wait" in learnable:
                proposals += self.escalation_wait(a, live, g)
            if "threshold" in learnable and a.threshold:
                proposals += self.threshold(a, timed, g)
            if "prevention" in learnable and a.precursors:
                proposals += self.prevention(a, live, g)
            if "retire" in learnable:
                proposals += self.retire(a, live, g)
        # small workforce: pool timing across a family ("time logged is wrong") when members are thin
        for fam, members in sorted(FAMILIES.items()):
            pooled = by_source([r for m in members for r in by_issue.get(m, [])], LIVE_AND_BACKFILL)
            thin = [m for m in members if not self.enough(by_source(by_issue.get(m, []), LIVE_AND_BACKFILL),
                                                          self.gates(m), "global")]
            if pooled and thin:
                proposals += self.timing(fam, pooled, self.gates(fam))
        created = [pid for pid in (self.propose(p) for p in proposals) if pid]
        out = {"experiences": len(rows), "issue_types": len(by_issue), "considered": len(proposals),
               "proposed": len(created), "entry_ids": created, "frozen": False, "blocked": blocked}
        self.log_run(out)
        return out

    # ------------------------------------------------ 13 plan: why nothing was learned
    def blocked(self, by_issue: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        """For each issue type with an adapter that learns something: which gate it has not reached, and how far."""
        out = []
        for issue in sorted({a.issue_type for a in all_adapters() if set(a.learnable) - {"retire"}} | set(by_issue)):
            if not adapters_for_issue(issue):
                continue
            rs = by_source(by_issue.get(issue, []), LIVE_AND_BACKFILL)
            g = self.gates(issue)
            people = _people(rs)
            if len(rs) < g["min_experiences"]:
                out.append({"issue_type": issue, "gate": "min_experiences", "have": len(rs), "need": g["min_experiences"],
                            "people": people})
            elif people < g["min_people"]:
                out.append({"issue_type": issue, "gate": "min_people", "have": people, "need": g["min_people"],
                            "people": people})
        return out

    def log_run(self, out: Dict[str, Any]) -> None:
        try:
            self.store.log_learning_run({"at": self.now, **{k: out.get(k) for k in
                                         ("experiences", "issue_types", "considered", "proposed", "frozen", "blocked")}})
        except Exception:  # a store without the 13-plan tables must not stop learning
            pass

    # ------------------------------------------------------- usual fixes
    def usual_fix(self, a: Adapter, rows, g) -> List[Proposal]:
        fixed = [r for r in rows if r.get("resolution") in FIXED and r.get("fix_type") in a.likely_cause_text]
        out = []
        for scope_type, scope_id, rs in self.scopes(fixed, g, teams=False):
            counts: Dict[str, int] = {}
            for r in rs:
                counts[r["fix_type"]] = counts.get(r["fix_type"], 0) + 1
            top = max(counts, key=counts.get)
            k, n = counts[top], len(rs)
            low, high = wilson(k, n)
            if k / n < g["cause_share"] or low < g["cause_low"]:
                continue
            train, valid = _split(rs)
            v_share = sum(1 for r in valid if r["fix_type"] == top) / max(1, len(valid))
            if len(valid) < 3 or v_share < g["cause_share"] - 0.1:
                continue  # the finding did not hold on the newest data
            current = self._current(a.issue_type, "assist", scope_type, scope_id)
            if (current or {}).get("likely_cause") == top:
                continue
            recent = _recent([r for r in rows if r.get("delivered_at")], self.now, g["replay_days"])
            out.append(self._p("assist", a.issue_type, scope_type, scope_id, {**(current or {}), "likely_cause": top,
                                                                             "share": round(k / n, 2)},
                               {"fix_counts": counts, "fixed_cases": n, "people": _people(rs), "share": round(k / n, 2),
                                "ci90": [round(low, 2), round(high, 2)], "held_out_share": round(v_share, 2),
                                "held_out_cases": len(valid),
                                "replay": {"days": g["replay_days"], "messages_that_would_name_the_cause": len(recent)}},
                               f"{_pct(k / n)}% of {n} fixed '{a.issue_type}' cases ({_people(rs)} people) were fixed by "
                               f"{a.fix_types.get(top, top)} (90% CI {_pct(low)}–{_pct(high)}%), and "
                               f"{_pct(v_share)}% of the newest {len(valid)} as well. Name it first in the message: "
                               f"'{a.likely_cause_text[top][0].upper() + a.likely_cause_text[top][1:]}'. "
                               f"In the last {g['replay_days']} days this would have changed {len(recent)} message(s)."))
        return out

    # ---------------------------------------------------- which help works
    def variants(self, a: Adapter, rows, g) -> List[Proposal]:
        told = [r for r in rows if r.get("delivered_at") and r.get("assist_variant")]
        if not self.enough(told, g, "global"):
            return []
        by: Dict[str, List[Dict[str, Any]]] = {}
        for r in told:
            by.setdefault(r["assist_variant"], []).append(r)
        if len(by) < 2:
            return []
        stats = {}
        for v, rs in by.items():
            k = sum(1 for r in rs if r.get("resolution") in FIXED)
            judged = [r for r in rs if r.get("resolution") in FIXED and r.get("recheck_after") is None]
            rec = sum(1 for r in judged if r.get("recurred_within_days") is not None)
            stats[v] = {"cases": len(rs), "fixed": k, "rate": round(k / len(rs), 3),
                        "ci90": [round(x, 3) for x in wilson(k, len(rs), Z_COMPARE)],
                        "recurrence": round(rec / len(judged), 3) if judged else None}
        current = self._current(a.issue_type, "assist", "global", "") or {}
        live = current.get("variant") or "A"
        best = max(stats, key=lambda v: stats[v]["ci90"][0])
        if best == live or live not in stats or stats[best]["cases"] < g["min_experiences"]:
            return []
        if stats[best]["ci90"][0] <= stats[live]["ci90"][1]:
            return []  # not clearly better: ties keep the default
        rb, rl = stats[best]["recurrence"], stats[live]["recurrence"]
        if rb is not None and rl is not None and rb > rl + 0.05:
            return []  # fixes more, but they come back: not better
        return [self._p("assist", a.issue_type, "global", "", {**current, "variant": best},
                        {"variants": stats, "live": live},
                        f"Variant {best} fixed {_pct(stats[best]['rate'])}% of {stats[best]['cases']} cases (90% CI "
                        f"{_pct(stats[best]['ci90'][0])}–{_pct(stats[best]['ci90'][1])}%), variant {live} "
                        f"{_pct(stats[live]['rate'])}% of {stats[live]['cases']} "
                        f"({_pct(stats[live]['ci90'][0])}–{_pct(stats[live]['ci90'][1])}%). {best}'s lower bound beats "
                        f"{live}'s upper bound and it is no worse on repeats. A fix rate shows correlation; this comes "
                        f"from the variant test, so it is the fair comparison.")]

    # ----------------------------------------------------- when to remind
    def timing(self, issue: str, rows, g) -> List[Proposal]:
        told = [r for r in rows if _when(r, "delivered_at")]
        out = []
        for scope_type, scope_id, rs in self.scopes(told, g, teams=True):
            buckets: Dict[int, List[int]] = {}
            for r in rs:
                h = _when(r, "delivered_at").hour
                b = next((lo for lo, hi in HOUR_BUCKETS if lo <= h < hi), None)
                if b is None:
                    continue  # outside working hours: never learned, never proposed
                quick = r.get("resolution") in FIXED and (r.get("minutes_to_fix") or 0) <= 24 * 60
                buckets.setdefault(b, []).append(1 if quick else 0)
            usable = {b: xs for b, xs in buckets.items() if len(xs) >= g["bucket_min"]}
            if len(usable) < 2:
                continue
            best = max(usable, key=lambda b: wilson(sum(usable[b]), len(usable[b]), Z_BUCKETS)[0])
            rest = [x for b, xs in usable.items() if b != best for x in xs]
            bl, bh = wilson(sum(usable[best]), len(usable[best]), Z_BUCKETS)
            rl, rh = wilson(sum(rest), len(rest), Z_BUCKETS)
            if bl <= rh:
                continue
            _, valid = _split(rs)  # the newest third must show the same hour ahead
            vb = [r for r in valid if (_when(r, "delivered_at").hour - best) in (0, 1)]
            vr = [r for r in valid if r not in vb]
            quick = lambda r: r.get("resolution") in FIXED and (r.get("minutes_to_fix") or 0) <= 24 * 60
            if not vb or not vr or sum(map(quick, vb)) / len(vb) <= sum(map(quick, vr)) / len(vr):
                continue
            current = self._current(issue, "timing", scope_type, scope_id) or {}
            if current.get("remind_hour") == best:
                continue
            table = {f"{b:02d}:00": {"cases": len(xs), "fixed_within_a_day": _pct(sum(xs) / len(xs))} for b, xs in sorted(usable.items())}
            out.append(self._p("timing", issue, scope_type, scope_id, {"remind_hour": best},
                               {"buckets": table, "best_ci90": [round(bl, 2), round(bh, 2)],
                                "rest_ci90": [round(rl, 2), round(rh, 2)]},
                               f"Messages sent from {best:02d}:00 were fixed within a day {_pct(sum(usable[best]) / len(usable[best]))}% "
                               f"of the time ({len(usable[best])} cases), against {_pct(sum(rest) / len(rest))}% at other hours "
                               f"({len(rest)} cases); the intervals do not overlap. Send these at {best:02d}:00 "
                               f"(working hours only)."))
        return out

    # ------------------------------------------- how long before escalating
    def escalation_wait(self, a: Adapter, rows, g) -> List[Proposal]:
        fixed = [r for r in rows if r.get("resolution") in FIXED and r.get("minutes_to_fix") is not None
                 and not (r.get("features") or {}).get("escalated")]
        if not self.enough(fixed, g, "global") or a.verify not in ("rerun", "rollup"):
            return []
        current_days = float((self._current(a.issue_type, "escalation_wait", "global", "") or {}).get("fix_window_days")
                             or a.fix_window)
        window_min = current_days * 24 * 60
        mins = sorted(r["minutes_to_fix"] for r in fixed)
        p75 = mins[min(len(mins) - 1, int(0.75 * len(mins)))]
        late = sum(1 for m in mins if m >= 0.75 * window_min)
        low, _ = wilson(late, len(mins))
        unfixed = [r for r in rows if r.get("resolution") in ("not_fixed", "escalated")]
        _, valid = _split(fixed)
        v_late = sum(1 for r in valid if r["minutes_to_fix"] >= 0.75 * window_min) / max(1, len(valid))
        v_p75 = sorted(r["minutes_to_fix"] for r in valid)[min(len(valid) - 1, int(0.75 * len(valid)))] if valid else None
        # by chance a quarter of fixes land in the last quarter: only a clear excess, also seen in the newest third, counts
        if low >= 0.38 and v_late >= 0.4:  # many fixes only just make it: people need longer, escalations are premature
            new = min(10.0, current_days + 1)
            why = (f"{_pct(late / len(mins))}% of {len(mins)} fixes came in the last quarter of the {current_days:g}-day "
                   f"window, so some of the {len(unfixed)} escalated or unfixed cases were probably about to be fixed.")
        elif p75 < 0.4 * window_min and current_days > 0.5 and v_p75 is not None and v_p75 < 0.5 * window_min:
            new = max(0.5, math.ceil(2 * p75 / (24 * 60)) / 2)
            why = (f"75% of {len(mins)} fixes happened within {p75 / 60:.0f} hours, well inside the {current_days:g}-day "
                   f"window, so a case still open after {new:g} day(s) is unlikely to be fixed without help.")
        else:
            return []
        if abs(new - current_days) < 0.5:
            return []
        recent = _recent(rows, self.now, g["replay_days"])
        affected = sum(1 for r in recent if r.get("resolution") in FIXED and r.get("minutes_to_fix") is not None
                       and r["minutes_to_fix"] > new * 24 * 60)
        return [self._p("escalation_wait", a.issue_type, "global", "", {"fix_window_days": new},
                        {"fixes": len(mins), "p75_minutes": p75, "late_fixes": late, "current_days": current_days,
                         "replay": {"days": g["replay_days"], "cases": len(recent),
                                    "fixed_cases_that_would_escalate_first": affected,
                                    "unfixed_or_escalated": sum(1 for r in recent if r.get("resolution") in ("not_fixed", "escalated"))}},
                        f"{why} Wait {new:g} working day(s) instead of {current_days:g}. Replaying the last "
                        f"{g['replay_days']} days: {affected} case(s) fixed by the person would have been escalated first.")]

    # --------------------------------------------- thresholds from labels
    def _label(self, a: Adapter, r: Dict[str, Any]) -> Optional[bool]:
        th = a.threshold or {}
        reason = (r.get("features") or {}).get("reason")
        if r.get("response") in ("not_applicable", "approved_overtime") or reason in th.get("false_reasons", ()):
            return False
        if reason in th.get("true_reasons", ()):
            return True
        if r.get("resolution") in FIXED and r.get("fix_type") not in (None, "reason_given", "approved_overtime", "unknown"):
            return True
        return None

    def threshold(self, a: Adapter, rows, g) -> List[Proposal]:
        th = a.threshold
        feat = th["feature"]
        labelled = [(float((r.get("features") or {})[feat]), self._label(a, r), r) for r in rows
                    if (r.get("features") or {}).get(feat) is not None]
        labelled = [(v, lab, r) for v, lab, r in labelled if lab is not None]
        out = []
        for scope_type, scope_id, rs in self.scopes([r for _, _, r in labelled], g, teams=True):
            ids = {id(r) for r in rs}
            pts = [(v, lab) for v, lab, r in labelled if id(r) in ids]
            trues = sorted(v for v, lab in pts if lab)
            falses = [v for v, lab in pts if not lab]
            if len(trues) < 5 or len(falses) < 3:
                continue
            current = float((self._current(a.issue_type, "threshold", scope_type, scope_id) or {}).get("value")
                            or self.rt.scenario_settings(a.scenario_id).get(th["param"], th["lower"]))
            step, best = float(th.get("step", 0.25)), None
            t = th["lower"]
            while t <= th["upper"] + 1e-9:
                keep = sum(1 for v in trues if v > t) / len(trues)
                removed = sum(1 for v in falses if v <= t) / len(falses)
                if keep >= g["threshold_keep_true"] and removed >= g["threshold_min_false_removed"]:
                    if best is None or removed > best[1] or (removed == best[1] and t < best[0]):
                        best = (round(t, 2), removed, keep)
                t += step
            if not best or abs(best[0] - current) < step - 1e-9:
                continue
            lost = sum(1 for v in trues if v <= best[0])
            cut = sum(1 for v in falses if v <= best[0])
            # many cut-offs were tried, so the separation must hold at the stricter level
            if wilson(cut, len(falses), Z_BUCKETS)[0] <= wilson(lost, len(trues), Z_BUCKETS)[1]:
                continue  # the cut-off does not separate false alarms from real problems clearly enough
            # held out: the newest third must agree (keeps true alerts, drops some false ones)
            _, valid = _split(rs)
            vt = [float(r["features"][feat]) for r in valid if self._label(a, r)]
            vf = [float(r["features"][feat]) for r in valid if self._label(a, r) is False]
            if vt and sum(1 for v in vt if v > best[0]) / len(vt) < g["threshold_keep_true"] - 0.1:
                continue
            recent = _recent(rs, self.now, g["replay_days"])
            gone = sum(1 for r in recent if float(r["features"][feat]) <= best[0])
            lost_true = sum(1 for r in recent if float(r["features"][feat]) <= best[0] and self._label(a, r))
            who = "across the organisation" if scope_type == "global" else f"for the team reporting to {str(scope_id).replace('team:', '', 1)}"
            out.append(self._p("threshold", a.issue_type, scope_type, scope_id, {"param": th["param"], "value": best[0]},
                               {"true_alerts": len(trues), "false_alarms": len(falses), "keeps_true_pct": _pct(best[2]),
                                "removes_false_pct": _pct(best[1]), "current": current, "bounds": [th["lower"], th["upper"]],
                                "held_out": {"true": len(vt), "false": len(vf)},
                                "replay": {"days": g["replay_days"], "cases": len(recent), "not_raised": gone,
                                           "true_alerts_lost": lost_true}},
                               f"{th['param'].replace('_', ' ')} {current:g} → {best[0]:g} {who}: keeps {_pct(best[2])}% of the "
                               f"{len(trues)} alerts people fixed and removes {_pct(best[1])}% of the {len(falses)} they marked "
                               f"not applicable. Replaying the last {g['replay_days']} days: {gone} case(s) would not have been "
                               f"raised, {lost_true} of them a real problem."))
        return out

    # --------------------------------------------------------- prevention
    def prevention(self, a: Adapter, rows, g) -> List[Proposal]:
        fixed = [r for r in rows if r.get("resolution") in FIXED]
        out = []
        for flag, rec in a.precursors.items():
            have = [r for r in fixed if (r.get("features") or {}).get(flag) is not None]
            if not self.enough(have, g, "global"):
                continue
            k = sum(1 for r in have if r["features"][flag])
            low, high = wilson(k, len(have))
            if low < g["precursor_low"]:
                continue
            _, valid = _split(have)
            vs = sum(1 for r in valid if r["features"][flag]) / max(1, len(valid))
            if len(valid) < 3 or vs < 0.6:
                continue
            if any((e.get("recommendation") or {}).get("scenario_id") == rec.get("scenario_id") and
                   (e.get("recommendation") or {}).get("settings") == rec.get("settings")
                   for e in self.store.playbook_entries(status="approved", kind="prevention")):
                continue
            recent = _recent(rows, self.now, g["replay_days"])
            early = sum(1 for r in recent if (r.get("features") or {}).get(flag))
            out.append(self._p("prevention", a.issue_type, "global", "", {**rec, "precursor": flag},
                               {"fixed_cases": len(have), "with_precursor": k, "share": round(k / len(have), 2),
                                "ci90": [round(low, 2), round(high, 2)], "held_out_share": round(vs, 2),
                                "replay": {"days": g["replay_days"], "cases": len(recent), "could_have_been_warned_earlier": early}},
                               f"{_pct(k / len(have))}% of {len(have)} fixed '{a.issue_type}' cases began with "
                               f"{flag.replace('_', ' ')} (90% CI {_pct(low)}–{_pct(high)}%; {_pct(vs)}% of the newest). "
                               f"{rec.get('text', 'Warn earlier')}. In the last {g['replay_days']} days {early} case(s) "
                               f"could have been warned before they became a bad row."))
        return out

    # ------------------------------------------------------------- retire
    def retire(self, a: Adapter, rows, g) -> List[Proposal]:
        told = [r for r in rows if r.get("delivered_at")]
        if len(told) < g["retire_min"]:
            return []
        na = sum(1 for r in told if r.get("response") == "not_applicable")
        ignored = sum(1 for r in told if r.get("response") in (None, "none") and r.get("resolution") not in FIXED)
        share = (na + ignored) / len(told)
        if share < g["retire_share"] or self._current(a.issue_type, "retire", "global", ""):
            return []
        recent = _recent(told, self.now, g["replay_days"])
        return [self._p("retire", a.issue_type, "global", "", {"mode": "logged_only"},
                        {"delivered": len(told), "not_applicable": na, "ignored": ignored, "share": round(share, 2),
                         "replay": {"days": g["replay_days"], "messages_avoided": len(recent)}},
                        f"{_pct(share)}% of {len(told)} '{a.issue_type}' alerts were marked not applicable ({na}) or "
                        f"ignored ({ignored}). Downgrade it to logged only (cases are still recorded, nobody is "
                        f"messaged). That is {len(recent)} fewer message(s) over the last {g['replay_days']} days.")]

    # ------------------------------------------------------------ helpers
    def _current(self, issue: str, kind: str, scope_type: str, scope_id: str) -> Optional[Dict[str, Any]]:
        for e in self.store.playbook_entries(status="approved", kind=kind, issue_type=issue):
            if e["scope_type"] == scope_type and (e.get("scope_id") or "") == (scope_id or ""):
                return e.get("recommendation") or {}
        return None

    def _p(self, kind, issue, scope_type, scope_id, rec, evidence, reason) -> Proposal:
        return {"kind": kind, "issue_type": issue, "scope_type": scope_type, "scope_id": scope_id or "",
                "recommendation": jsonable(rec), "evidence": jsonable({**evidence, "computed_at": self.now}),
                "reason": reason}

    def propose(self, p: Proposal) -> Optional[int]:
        """Dedupe, cool-off after a rejection, supersede stale proposals, then write for L3 review."""
        same_target = [e for e in self.store.playbook_entries(kind=p["kind"], issue_type=p["issue_type"], limit=2000)
                       if (e["scope_type"], e.get("scope_id") or "") == (p["scope_type"], p["scope_id"])]
        cool = int(self.gates(p["issue_type"])["reject_cooldown_days"])
        for e in same_target:
            if e.get("recommendation") != p["recommendation"]:
                continue
            if e["status"] in ("proposed", "approved"):
                return None
            if e["status"] == "rejected" and e.get("decided_at") and _age_days(e["decided_at"], self.now) < cool:
                return None
        for e in same_target:
            if e["status"] == "proposed":
                self.store.retire_playbook_entry(e["id"], "learning", status="superseded")
        eid = self.store.create_playbook_entry(p)
        self.rt.router.report("learning", "supervisor",
                              f"Playbook #{eid}: {p['kind']} for {p['issue_type']} ({p['scope_type']}) - waiting for L3 review",
                              {"entry_id": eid}, None)
        return eid


LIVE = ("live",)
LIVE_AND_BACKFILL = ("live", "backfill")


def by_source(rows: List[Dict[str, Any]], sources: Tuple[str, ...]) -> List[Dict[str, Any]]:
    """Rows from the given sources. A row from before the 13 plan has no source and counts as live."""
    return [r for r in rows if (r.get("experience_source") or "live") in sources]


def _age_days(then: Any, now: datetime) -> float:
    if isinstance(then, str):
        then = datetime.fromisoformat(then)
    if then.tzinfo is None:
        then = then.replace(tzinfo=now.tzinfo)
    return (now - then).total_seconds() / 86400


def learn(rt) -> Dict[str, Any]:
    return Learners(rt).run()
