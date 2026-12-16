"""The shared loop: Help -> Observe -> Verify -> Record (plan sections 6.2-6.5), plus Apply (6.7).

Written once for every module. Each check only declares an adapter.

  prepare()      at detection: features, snapshot of row IDs and numbers, the
                 assist (catalog + playbook + variant test), the personal hint
  WATCHING       after the person is told, the case stays open; each recheck
                 re-runs the same check on fresh data (a read, nothing written)
  on_feedback()  button presses on the popup (Fixed it, Not applicable, ...)
  finish()       closes the case and writes one experience row
  record_closed() experiences for cases closed by their own state machine
                 (the original 28 scenarios, ask-and-answer checks, digests)

Experiences hold numbers and categories only. Typed notes stay on the case.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

from ..core.bus import jsonable
from . import assists as catalog
from .adapters import MODULES, Adapter, adapter_for, clean_features
from .playbook import Playbook

DEFAULT_MODULES = {m: {"capture": True, "apply": m == "time_tracker"} for m in MODULES}
FIXED = ("fixed_by_user", "fixed_by_other")
RESPONSE_ORDER = ("fixed_it", "approved_overtime", "not_applicable", "used_assist", "later", "opened")
TEAM_PREFIX = "team:"
UNKNOWN_FIX = "unknown"  # the problem is gone but nothing shows how: never taught to a learner
RECUR_WINDOW_DAYS = 14
SNOOZE_HOURS = 4
WORK_START, WORK_END = 9, 18


def generic_snapshot(case: Dict[str, Any]) -> Dict[str, Any]:
    """What a watched case started with: the ids of the records involved and the numbers that describe them."""
    ctx = case.get("context") or {}
    nums = {str(k): v for k, v in (ctx.get("metrics") or {}).items()
            if isinstance(v, (int, float)) and not isinstance(v, bool)}
    ids = [str(i) for i in (ctx.get("items") or [])][:300] or [str(case.get("key") or "")]
    return {"ids": ids, "numbers": nums}


def _dt(v: Any) -> Optional[datetime]:
    if v is None or isinstance(v, datetime):
        return v
    try:
        return datetime.fromisoformat(str(v))
    except ValueError:
        return None


def _d(v: Any) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def add_working_days(start: datetime, days: float) -> datetime:
    """Window end: whole days skip Sundays (the app's default week is Monday to Saturday)."""
    whole, part = int(days), days - int(days)
    out = start
    while whole > 0:
        out += timedelta(days=1)
        if out.weekday() != 6:
            whole -= 1
    return out + timedelta(days=part)


class LearningLoop:
    def __init__(self, rt):
        self.rt = rt
        self.playbook = Playbook(rt)
        self._rerun: Dict[Tuple[str, str, str], Any] = {}

    @property
    def store(self):
        return self.rt.store

    # ============================================================ switches
    def module_settings(self) -> Dict[str, Dict[str, bool]]:
        saved = self.store.get_policy("learning.modules", {}) or {}
        return {m: {**DEFAULT_MODULES[m], **(saved.get(m) or {})} for m in MODULES}

    def _scenario_flag(self, sid: str, key: str) -> Optional[bool]:
        flags = (self.rt.scenario_settings(sid).get("learning") or {}) if sid in self.rt.supervisor.scenarios else {}
        return flags.get(key) if isinstance(flags, dict) else None

    def capture_on(self, sid: str) -> bool:
        a = adapter_for(sid)
        if not a or not self.rt.settings.learning_capture:
            return False
        flag = self._scenario_flag(sid, "capture")
        return bool(flag) if flag is not None else bool(self.module_settings()[a.module]["capture"])

    def frozen(self) -> bool:
        """13 plan, section 10.3: frozen = keep recording, stop recompute and apply (an incident switch)."""
        if getattr(self.rt.settings, "learning_freeze", False):
            return True
        return bool((self.store.get_policy("learning.freeze", {}) or {}).get("on"))

    def apply_on(self, sid: str) -> bool:
        a = adapter_for(sid)
        if not a or not self.rt.settings.learning_apply or not self.capture_on(sid) or self.frozen():
            return False
        flag = self._scenario_flag(sid, "apply")
        return bool(flag) if flag is not None else bool(self.module_settings()[a.module]["apply"])

    def variant_share(self, issue_type: str) -> float:
        tests = self.store.get_policy("learning.variant_tests", {}) or {}
        try:
            return max(0.0, min(0.5, float(tests.get(issue_type) or 0)))
        except (TypeError, ValueError):
            return 0.0

    # ======================================================= detection side
    def effective_settings(self, sid: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """Built-in settings plus what approved playbook entries change for this check."""
        if not self.apply_on(sid):
            return cfg
        out = {**cfg, **self.playbook.scenario_settings(sid)}
        a = adapter_for(sid)
        th = a.threshold if a else None
        if th and "threshold" in a.learnable and th["param"] in out:
            vals = [float((e.get("recommendation") or {}).get("value")) for e in self.playbook.approved(a.issue_type, "threshold")
                    if (e.get("recommendation") or {}).get("param") == th["param"]]
            if vals:  # detect with the most lenient value in use; each case is then held to its own scope
                out[th["param"]] = min([float(out[th["param"]])] + vals)
        return out

    def keep_case(self, sid: str, case: Dict[str, Any], env) -> bool:
        """A learned threshold for this person's scope (employee > team > global) may drop a case."""
        a = adapter_for(sid)
        if not a or not a.threshold or not self.apply_on(sid):
            return True
        th = a.threshold
        val = (case.get("context") or {}).get("metrics", {}).get(th["feature"])
        if val is None:
            return True
        emp = case.get("employee_id")
        team = self.team_for(emp)
        e = self.playbook.resolve(a.issue_type, "threshold", emp, team)
        rec = (e or {}).get("recommendation") or {}
        if rec.get("param") != th["param"]:
            return True
        limit = float(rec["value"])
        return float(val) >= limit if th.get("op", ">") == ">=" else float(val) > limit

    def team_for(self, emp: Optional[str]) -> Optional[str]:
        """The team a person belongs to, as a TEAM key ("team:<their reporting manager's id>").
        It comes only from the reporting hierarchy, never from whoever a message happened to be sent to, and
        it is never a bare manager id, so a manager's own id cannot be mistaken for a team."""
        if not emp:
            return None
        mgr = next((m for m in self.rt.repo.managers().get(emp, []) if m != emp), None)
        return f"{TEAM_PREFIX}{mgr}" if mgr else None

    def personal_hint(self, a: Adapter, employee_id: Optional[str]) -> Optional[str]:
        """'Last time, trimming a long timer fixed this' - from this person's own history only."""
        if not employee_id or not a.personal:
            return None
        mine = [e for e in self.store.experiences(issue_type=a.issue_type, employee_id=employee_id)
                if e.get("resolution") == "fixed_by_user" and e.get("fix_type") in a.fix_types]
        if not mine:
            return None
        last = mine[-1]
        return f"Last time, {a.fix_types[last['fix_type']]} fixed this."

    def likely_cause(self, a: Adapter, assist: catalog.Assist, employee_id, team_id) -> Optional[str]:
        e = self.playbook.resolve(a.issue_type, "assist", employee_id, team_id)
        learned = ((e or {}).get("recommendation") or {}).get("likely_cause")
        if learned:
            return learned
        return assist.default_cause if assist.cause_first else None

    def prepare(self, sid: str, case: Dict[str, Any], env, now: datetime) -> Optional[Dict[str, Any]]:
        """Called at detection for catalogue checks. Returns the case's 'learn' block, or None."""
        a = adapter_for(sid)
        if not a or not self.capture_on(sid):
            return None
        ctx = case.get("context") or {}
        emp = case.get("employee_id")
        team = self.team_for(emp)
        learn: Dict[str, Any] = {
            "issue_type": a.issue_type, "module": a.module, "features": a.features_for(ctx),
            "team_id": team, "level": env.level.get(emp) if emp else None, "raised_at": now,
            "watch": a.watches, "verify": a.verify, "playbook_version": None,
        }
        if a.watches:
            # every watched case remembers the record ids and numbers it started with ...
            learn["before"] = generic_snapshot(case)
        if a.snapshot and a.watches:
            # ... and checks with a row-level view also keep the exact rows, to tell HOW it was fixed
            try:
                learn["snapshot"] = a.snapshot(env, case)
            except Exception as exc:  # a snapshot only sharpens the fix type; never block a case on it
                learn["snapshot_error"] = type(exc).__name__
        if a.verify == "rollup":
            learn["items"] = list(ctx.get("items") or [])[:300]
        apply = self.apply_on(sid)
        variant = None
        if apply:
            rec = self.playbook.resolve(a.issue_type, "assist", emp, team)
            variant = ((rec or {}).get("recommendation") or {}).get("variant")
            learn["playbook_version"] = self.playbook.version()
        assist = catalog.choose(a, case.get("key", ""), variant, self.variant_share(a.issue_type) if apply else 0.0)
        learn.update(assist_id=assist.id, assist_variant=assist.variant)
        if a.personal and emp and a.watches:
            cause = self.likely_cause(a, assist, emp, team) if apply else None
            hint = self.personal_hint(a, emp) if apply else None
            learn["assist"] = catalog.payload(a, assist, hint=hint, likely_cause=cause,
                                              version=learn["playbook_version"])
            sentence = catalog.cause_sentence(a, cause)
            if sentence:
                learn["cause_sentence"] = sentence
        if apply:
            window = self.playbook.resolve(a.issue_type, "escalation_wait", emp, team)
            days = ((window or {}).get("recommendation") or {}).get("fix_window_days")
            if days:
                learn["fix_window"] = float(days)
            timing = self.playbook.resolve(a.issue_type, "timing", emp, team)
            hour = ((timing or {}).get("recommendation") or {}).get("remind_hour")
            if hour is not None:
                learn["deliver_at"] = self.next_hour(now, int(hour))
        return jsonable(learn)

    def next_hour(self, now: datetime, hour: int) -> datetime:
        """The learned best hour to tell people, inside working hours, today if not yet past."""
        hour = max(WORK_START, min(WORK_END - 1, hour))
        if hour <= now.hour < hour + 2:
            return now
        at = datetime.combine(now.date(), time(hour, 0), now.tzinfo)
        if at <= now:
            at += timedelta(days=1)
        while at.weekday() == 6:
            at += timedelta(days=1)
        return at

    def message(self, ctx: Dict[str, Any], body: str) -> str:
        """The body with the likely cause named first (variant B or a learned playbook entry)."""
        sentence = (ctx.get("learn") or {}).get("cause_sentence")
        return f"{body} {sentence}".strip() if sentence and sentence not in (body or "") else body

    # ========================================================== watching
    def window_end(self, wf: Dict[str, Any]) -> datetime:
        learn = (wf.get("context") or {}).get("learn") or {}
        a = adapter_for(wf["scenario_id"])
        days = float(learn.get("fix_window") or (a.fix_window if a else 3))
        return add_working_days(_dt(learn.get("delivered_at")) or _dt(learn.get("raised_at")) or self.rt.now(), days)

    def start_watching(self, sup, wf, now: datetime, delivered: bool, summary: str, agent: str) -> None:
        a = adapter_for(wf["scenario_id"])
        learn = dict((wf.get("context") or {}).get("learn") or {})
        learn["delivered_at"] = now if delivered else None
        learn["delivered"] = bool(delivered)
        wf["context"] = {**(wf.get("context") or {}), "learn": jsonable(learn)}
        next_at = now + timedelta(minutes=a.recheck_minutes if a else 60)
        sup.transition(wf, "WATCHING", f"{summary} · watching until it is fixed", agent=agent, next_at=next_at,
                       ctx={"learn": jsonable(learn)})

    def _rerun_cases(self, sc, wf, now: datetime, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        from ..scenarios.extended import Env  # local: extended imports this module's package

        day = _d(wf.get("business_date")) or now.date()
        key = (sc.id, day.isoformat(), now.isoformat()[:16])
        if key not in self._rerun:
            if len(self._rerun) > 200:
                self._rerun.clear()
            # verification never trusts a cached read: drop the repository and REST caches first, so the check
            # sees the data as it is now (a person who just fixed it must not be judged on 45-second-old rows)
            self.rt.fresh_reads()
            env = Env(self.rt.supervisor, day, now)
            self._rerun[key] = (env, sc.spec["fn"](env, self.effective_settings(sc.id, cfg)))
        return self._rerun[key]

    def verify(self, sc, wf, now: datetime, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """Re-run the same check on fresh data: is the problem gone? Nothing is written."""
        ctx = wf.get("context") or {}
        learn = ctx.get("learn") or {}
        env, cases = self._rerun_cases(sc, wf, now, cfg)
        same = next((c for c in cases if c["key"] == ctx.get("case_key")), None)
        a = adapter_for(sc.id)
        out: Dict[str, Any] = {"gone": same is None}
        before = learn.get("before") or {}
        still = list(((same or {}).get("context") or {}).get("items") or ([same["key"]] if same else []))
        out["records_before"] = len(before.get("ids") or []) or None
        out["records_still_open"] = len(still)
        if learn.get("verify") == "rollup":
            before = set(learn.get("items") or [])
            after = set((same or {}).get("context", {}).get("items") or []) if same else set()
            out["share_fixed"] = round(1 - len(before & after) / len(before), 2) if before else (1.0 if same is None else 0.0)
            out["gone"] = same is None or (bool(before) and not (before & after))
        if a and a.snapshot and "snapshot" in learn:
            try:
                out["after"] = a.snapshot(env, {"employee_id": wf.get("employee_id"), "context": ctx})
            except Exception:
                out["after"] = None
        return out

    def watch_step(self, sc, sup, wf, now: datetime, cfg: Dict[str, Any]) -> None:
        a = adapter_for(sc.id)
        ctx = wf.get("context") or {}
        learn = dict(ctx.get("learn") or {})
        res = self.verify(sc, wf, now, cfg)
        response = self.response_for(wf)
        base = {k: res[k] for k in ("share_fixed", "records_before", "records_still_open") if res.get(k) is not None}
        base["verified_fresh"] = True
        if res["gone"]:
            fix_type, evidence = self._fix_type(a, learn, res, response)
            return self.finish(sup, wf, now, self._resolution(a, learn, fix_type, response), fix_type, response,
                               {**base, "fix_evidence": evidence}, verified=True)
        if learn.get("claimed_fixed") and not learn.get("claim_disputed"):
            learn["claim_disputed"] = True  # the person pressed Fixed it but the check still sees it: data-quality flag
        if now >= self.window_end(wf):
            extra = dict(base)
            if learn.get("claim_disputed"):
                extra["claimed_fixed_but_open"] = True
            escalated = False
            if a and a.escalate_to and learn.get("delivered"):
                body = f"{ctx.get('title')}. It is still showing after the follow-up window."
                people, r = sc.inform(sup, wf, now.date(), a.escalate_to, f"{sc.template}_unfixed",
                                      {"title": f"Still not fixed: {ctx.get('title')}", "body": body,
                                       "facts": ctx.get("facts"), "manager_id": ctx.get("manager_id")})
                escalated = r is not None
            return self.finish(sup, wf, now, "escalated" if escalated else "not_fixed", None, response, extra,
                               verified=True)
        # still open: a snoozed reminder ("Remind me later") goes out once its time comes
        remind_at = _dt(learn.get("remind_at"))
        if remind_at and remind_at <= now and learn.get("delivered"):
            n = int(learn.get("reminders") or 0) + 1
            people = sc.recipients(sup, wf, now.date(), "employee")
            if people:
                sup.ask("communication", "notify", {"recipients": people, "template": sc.template,
                                                    "context": sc._message(ctx), "via": ["in_app"],
                                                    "tag": f"reminder{n}"}, wf["workflow_id"], kind="directive")
            learn.update(remind_at=None, reminders=n)
            remind_at = None
        nxt = now + timedelta(minutes=a.recheck_minutes if a else 60)
        if remind_at:
            nxt = min(nxt, remind_at)
        nxt = min(nxt, self.window_end({**wf, "context": {**ctx, "learn": learn}}))
        # a recheck that changes nothing is not a decision: update quietly, no step in the feed
        ctx = {**ctx, "learn": jsonable(learn)}
        self.store.update_workflow(wf["workflow_id"], context=ctx, next_action_at=nxt)
        wf.update(context=ctx, next_action_at=nxt)

    def _fix_type(self, a: Optional[Adapter], learn, res, response) -> Tuple[str, str]:
        """(fix type, evidence). A fix type is named only when something supports it:
        the rows before and after (snapshot_compare), the person's own words (button), or a check whose
        own condition IS the fix (check_condition). Anything else is recorded as "unknown": the problem is
        gone, but nothing says how, and a learner must not be taught a guess."""
        if a and a.classify and learn.get("snapshot") is not None:
            ft = a.classify(learn.get("snapshot"), res.get("after"), response)
            if ft:
                return ft, "snapshot_compare"
        if response == "approved_overtime":
            return "approved_overtime", "button"
        if a and a.definitive_fix and len(a.fix_types) == 1:
            return next(iter(a.fix_types)), "check_condition"
        return UNKNOWN_FIX, "none"

    def _resolution(self, a: Optional[Adapter], learn, fix_type, response) -> str:
        """fixed_by_user when the person pressed a button or their own records changed; a case told to
        someone else is fixed_by_other; nothing told and nothing changed is resolved_itself."""
        known = fix_type not in (None, UNKNOWN_FIX)
        if a and a.personal:
            if response in ("fixed_it", "used_assist", "approved_overtime") or known:
                return "fixed_by_user"
            return "resolved_itself"
        return "fixed_by_other" if learn.get("delivered") else "resolved_itself"

    # ============================================================ closing
    OUTCOME = {"fixed_by_user": "FIXED", "fixed_by_other": "FIXED", "resolved_itself": "RESOLVED_ITSELF",
               "explained": "EXPLAINED", "dismissed": "NOT_APPLICABLE", "not_fixed": "NOT_FIXED",
               "escalated": "ESCALATED_UNFIXED", "unverified": "CLOSED", "unknown": "CLOSED"}

    def finish(self, sup, wf, now: datetime, resolution: str, fix_type: Optional[str], response: Optional[str],
               extra_features: Optional[Dict[str, Any]] = None, verified: bool = False, agent: Optional[str] = None) -> None:
        sc = self.rt.supervisor.scenarios.get(wf["scenario_id"])
        words = {"FIXED": "Fixed", "RESOLVED_ITSELF": "No longer reported", "EXPLAINED": "Explained",
                 "NOT_APPLICABLE": "Marked not applicable", "NOT_FIXED": "Not fixed in the window",
                 "ESCALATED_UNFIXED": "Not fixed in the window - escalated", "CLOSED": "Closed"}
        outcome = self.OUTCOME.get(resolution, "CLOSED")
        label = f"{words[outcome]}" + (f" ({fix_type.replace('_', ' ')})" if fix_type else "")
        sup.transition(wf, outcome, label, agent=agent or getattr(sc, "agent", "supervisor"), outcome=outcome)
        self.write(wf, resolution, fix_type, response, now if verified else None, extra_features, closed_at=now)

    def write(self, wf, resolution, fix_type, response, verified_at, extra_features=None,
              closed_at: Optional[datetime] = None) -> bool:
        a = adapter_for(wf["scenario_id"])
        if not a or not self.rt.settings.learning_capture or wf.get("drill"):
            return False
        ctx = wf.get("context") or {}
        learn = ctx.get("learn") or {}
        feedback = self.store.feedback_for(workflow_id=wf["workflow_id"])
        raised = _dt(learn.get("raised_at")) or _dt(wf.get("created_at")) or self.rt.now()
        closed = closed_at or verified_at or _dt(wf.get("closed_at")) or self.rt.now()
        features = clean_features({**(learn.get("features") or a.features_for(ctx)), **(extra_features or {})})
        minutes = None
        if resolution in FIXED + ("explained",):
            minutes = max(0, int((closed - raised).total_seconds() // 60))
        opened = self._opened_at(wf, feedback)
        acted = next((_dt(f["at"]) for f in feedback if f["action"] in ("fixed_it", "used_assist", "approved_overtime",
                                                                       "not_applicable")), None)
        row = {
            "workflow_id": wf["workflow_id"], "scenario_id": wf["scenario_id"], "module": a.module,
            "issue_type": a.issue_type, "employee_id": wf.get("employee_id"),
            "team_id": learn.get("team_id") or self.team_for(wf.get("employee_id")), "level": learn.get("level"),
            "features": features, "assist_id": learn.get("assist_id"), "assist_variant": learn.get("assist_variant"),
            "playbook_version": learn.get("playbook_version"), "raised_at": raised,
            "delivered_at": _dt(learn.get("delivered_at")) or (self._delivered_at(wf) if not learn else None),
            "opened_at": opened, "acted_at": acted, "response": response or "none", "resolution": resolution,
            "fix_type": fix_type, "minutes_to_fix": minutes, "recurred_within_days": None,
            "verified_at": verified_at,
            "recheck_after": closed + timedelta(days=RECUR_WINDOW_DAYS) if resolution in FIXED + ("explained",) else None,
            # 13 plan, section 7.2: a case raised in shadow mode reached nobody; it is the baseline, kept apart
            "experience_source": "shadow" if wf.get("shadow") else "live",
            "adapter_version": a.version_tag,
        }
        return self.store.write_experience(row)

    def _opened_at(self, wf, feedback) -> Optional[datetime]:
        hit = next((_dt(f["at"]) for f in feedback if f["action"] == "opened"), None)
        if hit:
            return hit
        emp = wf.get("employee_id")
        reads = [_dt(n.get("read_at")) for n in self.store.recent_notifications(1000)
                 if n.get("workflow_id") == wf["workflow_id"] and n.get("read_at")
                 and (not emp or n.get("recipient_id") == emp)]
        reads = [r for r in reads if r]
        return min(reads) if reads else None

    def _delivered_at(self, wf) -> Optional[datetime]:
        sent = [_dt(n.get("created_at")) for n in self.store.recent_notifications(1000)
                if n.get("workflow_id") == wf["workflow_id"] and n.get("status") == "sent"]
        sent = [s for s in sent if s]
        return min(sent) if sent else None

    def response_for(self, wf) -> str:
        acts = [f["action"] for f in self.store.feedback_for(workflow_id=wf["workflow_id"])]
        for a in RESPONSE_ORDER:
            if a in acts:
                return a
        return "none"

    # ============================================================ feedback
    def on_feedback(self, notification: Dict[str, Any], employee_id: str, action: str) -> Dict[str, Any]:
        """A button press on the popup. Only explains, links and asks: nothing is written to the app."""
        wid = notification.get("workflow_id")
        self.store.add_feedback({"notification_id": notification.get("id"), "workflow_id": wid,
                                 "employee_id": employee_id, "action": action, "at": self.rt.now()})
        wf = self.store.get_workflow(wid) if wid else None
        if not wf or wf.get("status") != "open" or wf.get("state") != "WATCHING":
            return {"ok": True, "state": (wf or {}).get("state")}
        sup, now = self.rt.supervisor, self.rt.now()
        ctx = wf.get("context") or {}
        learn = dict(ctx.get("learn") or {})
        sc = sup.scenarios.get(wf["scenario_id"])
        agent = getattr(sc, "agent", "supervisor")
        if action == "not_applicable":
            self.finish(sup, wf, now, "dismissed", None, action, agent=agent)
        elif action == "approved_overtime":
            self.finish(sup, wf, now, "explained", "approved_overtime", action, agent=agent)
        elif action in ("fixed_it", "used_assist"):
            if action == "fixed_it":
                learn["claimed_fixed"] = True
            sup.transition(wf, "WATCHING", f"{employee_id} pressed “{action.replace('_', ' ')}” · checking now",
                           agent=agent, next_at=now, ctx={"learn": jsonable(learn)})
        elif action == "later":
            learn["remind_at"] = self._snooze(now)
            sup.transition(wf, "WATCHING", f"{employee_id} asked to be reminded later", agent=agent,
                           next_at=min(_dt(learn["remind_at"]), _dt(wf.get("next_action_at")) or _dt(learn["remind_at"])),
                           ctx={"learn": jsonable(learn)})
        return {"ok": True, "state": wf.get("state")}

    def _snooze(self, now: datetime) -> datetime:
        at = now + timedelta(hours=SNOOZE_HOURS)
        if at.hour >= WORK_END or at.date() != now.date():
            at = datetime.combine(now.date() + timedelta(days=1), time(WORK_START + 1, 0), now.tzinfo)
            while at.weekday() == 6:
                at += timedelta(days=1)
        return at

    def assist_for_notification(self, n: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The popup's buttons, link and hint, only for the person the case is about, while it is watched."""
        wid = n.get("workflow_id")
        if not wid or n.get("audience") != "employee":
            return None
        wf = self.store.get_workflow(wid)
        if not wf or wf.get("employee_id") != n.get("recipient_id"):
            return None
        learn = (wf.get("context") or {}).get("learn") or {}
        if not learn.get("assist"):
            return None
        return {**learn["assist"], "open": wf.get("status") == "open" and wf.get("state") == "WATCHING"}

    # ====================================================== closure path
    def record_closed(self, wf: Dict[str, Any]) -> bool:
        """Experiences for cases their own state machine closed (the original scenarios keep their
        behaviour; their outcome is only read), ask-and-answer checks and digests."""
        a = adapter_for(wf["scenario_id"])
        if not a or wf.get("status") != "closed" or wf.get("drill") or not self.capture_on(wf["scenario_id"]):
            return False
        if self.store.get_experience(wf["workflow_id"]):
            return False
        outcome, state = str(wf.get("outcome") or ""), str(wf.get("state") or "")
        if outcome in ("NO_RECIPIENT",):
            return False
        ctx = wf.get("context") or {}
        response = self.response_for(wf)
        extra: Dict[str, Any] = {}
        if a.verify == "outcome":
            resolution, fix_type = a.outcome_map.get(state) or a.outcome_map.get(outcome) or ("unverified", None)
            if resolution in ("fixed_by_user", "fixed_by_other") and not a.personal:
                resolution = "fixed_by_other"
            extra["escalated"] = bool(ctx.get("escalated")) or "ESCALATED" in state
        elif a.verify == "answer":
            if outcome == "ANSWERED":
                resolution, fix_type = ("fixed_by_user" if a.personal else "fixed_by_other"), "reason_given"
                extra["reason"] = (ctx.get("answer") or {}).get("choice")
                response = "used_assist"
            elif outcome == "NO_ANSWER":
                resolution, fix_type = "not_fixed", None
            else:
                return False  # shadow mode: nobody was asked, nothing to learn
        elif a.verify == "none" or outcome in ("INFORMED", "SHADOW_LOGGED"):
            # inform-only (nothing in the records can show a correction), or a watched check closed before
            # learning was switched on: recorded as UNVERIFIED, never as fixed
            resolution, fix_type = "unverified", None
        else:
            return False  # watched cases write their own experience in finish()
        return self.write(wf, resolution, fix_type, response, None, extra)

    def derive(self, days: int = 45) -> Dict[str, int]:
        today = self.rt.now().date()
        written = 0
        for wf in self.store.workflows_in_range(today - timedelta(days=days), today, limit=20000):
            if wf.get("status") == "closed" and self.record_closed(wf):
                written += 1
        rechecked = 0
        for e in self.store.experiences_due_for_recheck(self.rt.now()):
            self._recheck(e)
            rechecked += 1
        from .upkeep import nightly  # 13 plan: notice exposure, retention, leavers

        return {"experiences_written": written, "recurrence_checked": rechecked, **nightly(self.rt)}

    def _recheck(self, e: Dict[str, Any]) -> None:
        """Reported again within 14 days after it was fixed? (the existing recheck idea, per experience)"""
        start = _d(e.get("verified_at") or e.get("raised_at"))
        if not start or not e.get("employee_id"):
            self.store.update_experience(e["workflow_id"], recheck_after=None)
            return
        later = [w for w in self.store.workflows_in_range(start + timedelta(days=1), start + timedelta(days=RECUR_WINDOW_DAYS),
                                                          employee_id=e["employee_id"], scenario_id=e["scenario_id"])
                 if w["workflow_id"] != e["workflow_id"] and not w.get("drill")]
        days = (_d(later[0]["business_date"]) - start).days if later else None
        self.store.update_experience(e["workflow_id"], recurred_within_days=days, recheck_after=None)


# ================================================================ reporting
STAGES = ("raised", "delivered", "opened", "helped", "fixed", "recurred")


def funnel(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """raised -> delivered -> opened -> helped -> fixed -> recurred, per module and issue type."""
    def count(rs):
        return {"raised": len(rs), "delivered": sum(1 for r in rs if r.get("delivered_at")),
                "opened": sum(1 for r in rs if r.get("opened_at")),
                "helped": sum(1 for r in rs if r.get("response") in ("used_assist", "fixed_it", "approved_overtime")),
                "fixed": sum(1 for r in rs if r.get("resolution") in FIXED),
                "recurred": sum(1 for r in rs if r.get("recurred_within_days") is not None),
                "unverified": sum(1 for r in rs if r.get("resolution") in ("unverified", "unknown")),
                "median_minutes_to_fix": _median([r["minutes_to_fix"] for r in rs
                                                  if r.get("minutes_to_fix") is not None and r.get("resolution") in FIXED])}
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault((r["module"], r["issue_type"]), []).append(r)
    return {"total": count(rows),
            "by_issue": [{"module": m, "issue_type": i, **count(rs)} for (m, i), rs in sorted(groups.items())]}


def quality(rows: List[Dict[str, Any]], min_cases: int = 5) -> List[Dict[str, Any]]:
    """Which alerts people dismiss as not applicable, ignore, or claim fixed while still open."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        if r.get("delivered_at"):
            groups.setdefault(r["issue_type"], []).append(r)
    out = []
    for issue, rs in sorted(groups.items()):
        n = len(rs)
        na = sum(1 for r in rs if r.get("response") == "not_applicable")
        ignored = sum(1 for r in rs if r.get("response") in (None, "none") and r.get("resolution") not in FIXED)
        disputed = sum(1 for r in rs if (r.get("features") or {}).get("claimed_fixed_but_open"))
        out.append({"issue_type": issue, "module": rs[0]["module"], "delivered": n,
                    "not_applicable_pct": round(100 * na / n), "ignored_pct": round(100 * ignored / n),
                    "claimed_fixed_but_open": disputed, "noisy": n >= min_cases and (na + ignored) / n >= 0.6})
    return sorted(out, key=lambda x: (-(x["not_applicable_pct"] + x["ignored_pct"]), x["issue_type"]))


def measures(rows: List[Dict[str, Any]], people: int, weeks: float) -> Dict[str, Any]:
    """The plan's section 12 measures, tracked from the first day so before-and-after is visible."""
    n = len(rows)
    if not n:
        return {"cases": 0}
    fixed = [r for r in rows if r.get("resolution") in FIXED]
    judged = [r for r in fixed if r.get("recheck_after") is None]
    return {"cases": n, "fixed_in_window_pct": round(100 * len(fixed) / n),
            "median_minutes_to_fix": _median([r["minutes_to_fix"] for r in fixed if r.get("minutes_to_fix") is not None]),
            "repeat_within_14_days_pct": round(100 * sum(1 for r in judged if r.get("recurred_within_days") is not None)
                                               / len(judged)) if judged else None,
            "escalations_per_100": round(100 * sum(1 for r in rows if r.get("resolution") == "escalated") / n),
            "not_applicable_pct": round(100 * sum(1 for r in rows if r.get("response") == "not_applicable") / n),
            "notifications_per_person_week": round(sum(1 for r in rows if r.get("delivered_at"))
                                                   / max(1, people) / max(0.15, weeks), 2)}


def _median(xs: List[float]) -> Optional[float]:
    xs = sorted(x for x in xs if x is not None)
    return xs[len(xs) // 2] if xs else None
