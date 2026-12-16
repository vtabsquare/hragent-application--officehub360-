"""Scenario catalogue v1.

Each scenario = a detector (which sub-agents to ask, what counts as a case)
plus a state machine (what to do at each step). All data access goes through
sub-agent capabilities, so every fact in a decision is logged as an
agent-to-agent message.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List

from ..core.supervisor import SupervisorAgent


def _dt(v: Any) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def _at(day: date, hhmm: str, tz) -> datetime:
    hh, mm = (int(x) for x in str(hhmm)[:5].split(":"))
    return datetime.combine(day, time(hh, mm), tz)


# Learning-layer keys (Document 2 section 4). Defaults live with the scenario they tune.
LEARNING = {"lookback_days": 42, "validation_days": 14, "min_training_samples": 20, "min_validation_samples": 10,
            "min_delta": 5, "validation_stage": "outcome", "recur_window_days": 14, "min_outcome_rows": 8}


def _correlate(sup: SupervisorAgent, emp: str, day: date, wf_id: str) -> str:
    try:
        return sup.ask("supervisor", "correlate", {"employee_id": emp, "day": day}, wf_id).get("summary") or ""
    except Exception:  # correlation only enriches a message; never block an escalation on it
        return ""


def _employee_recipient(sup: SupervisorAgent, emp: str, wf_id: str) -> List[Dict[str, Any]]:
    p = sup.ask("employee", "get_profile", {"employee_id": emp}, wf_id, kind="request")
    if not p:
        return [{"employee_id": emp, "name": emp, "first_name": emp, "email": None, "audience": "employee"}]
    return [{"employee_id": p["employee_id"], "name": p["name"], "first_name": p.get("first_name"),
             "email": p.get("email"), "audience": "employee"}]


class Scenario:
    id = ""
    name = ""
    description = ""
    defaults: Dict[str, Any] = {}

    def detect(self, sup: SupervisorAgent, now: datetime, day: date, cfg: Dict[str, Any]) -> int:
        return 0

    def step(self, sup: SupervisorAgent, wf: Dict[str, Any], now: datetime, cfg: Dict[str, Any]) -> None:
        raise NotImplementedError


# ======================================================================= ATT-01
class MissingCheckIn(Scenario):
    id = "ATT-01"
    name = "No check-in after grace period"
    description = ("Shift start + grace passed with no check-in. Checks leave, permission and holidays, then "
                   "reminds the employee, rechecks, and escalates to the manager and then L2/L3.")
    defaults = {"window_minutes": 60, "recheck_minutes": 15, "escalate_admin_after_minutes": 30, **LEARNING}

    def detect(self, sup, now, day, cfg):
        payload = {"day": day, "now": now, "window_minutes": cfg["window_minutes"]}
        learned = (cfg.get("learned_overrides") or {}).get("grace_minutes")
        if learned:  # L3-approved per-person grace (Learning Agent suggestion)
            payload["grace_overrides"] = learned
        found = sup.ask("attendance", "scan_missing_checkins", payload)
        new = 0
        for c in found:
            wf = sup.start_workflow(self.id, day, c["employee_id"], c["employee_id"],
                                    {"employee_id": c["employee_id"], "employee_name": c["name"], "shift": c["shift"],
                                     "deadline": c["deadline"]}, now)
            new += 1 if wf else 0
        if new:
            sup.rt.router.report("attendance", "supervisor", f"{new} employee(s) missed check-in after grace",
                                 {"employees": [c["employee_id"] for c in found]}, None)
        return new

    def start_drill(self, sup, day, now, employee: Dict[str, Any], requester: Dict[str, Any]):
        window = sup.ask("attendance", "expected_window", {"employee_id": employee["employee_id"], "day": day})
        return sup.start_workflow(self.id, day, employee["employee_id"], employee["employee_id"],
                                  {"employee_id": employee["employee_id"], "employee_name": employee["name"],
                                   "shift": {k: window[k] for k in ("shift_start", "shift_end", "grace_minutes", "work_week")},
                                   "deadline": window["grace_deadline"]}, now, drill=True, requester=requester)

    def _checked_in(self, sup, wf, day):
        if wf.get("drill"):
            return {"checked_in": False}
        return sup.ask("attendance", "get_today_status", {"employee_id": wf["employee_id"], "day": day}, wf["workflow_id"])

    def _resolve(self, sup, wf, status, now):
        c = wf["context"]
        alerted = c.get("alerted") or []
        summary = f"{c.get('employee_name')} checked in at {status.get('checkin_at'):%H:%M}" if isinstance(
            status.get("checkin_at"), datetime) else f"{c.get('employee_name')} checked in"
        if alerted:
            sup.ask("communication", "notify", {
                "recipients": alerted, "template": "att01_resolved", "tag": "resolved",
                "context": {**c, "checkin_at": status.get("checkin_at"), "late_minutes": status.get("late_minutes")},
                "via": ["in_app"]}, wf["workflow_id"], kind="directive")
        outcome = "RESOLVED_LATE" if wf["state"] != "DETECTED" else "RESOLVED"
        sup.transition(wf, outcome, summary + ("; alerted managers informed" if alerted else ""), agent="attendance",
                       outcome=outcome, ctx={"checkin_at": status.get("checkin_at"), "late_minutes": status.get("late_minutes")})

    def step(self, sup, wf, now, cfg):
        wid, emp, day, c = wf["workflow_id"], wf["employee_id"], now.date(), wf["context"]
        status = self._checked_in(sup, wf, day)
        if status.get("checked_in"):
            return self._resolve(sup, wf, status, now)

        if wf["state"] in ("DETECTED", "DEFERRED"):
            window = sup.ask("attendance", "expected_window", {"employee_id": emp, "day": day}, wid)
            leave = sup.ask("leave", "get_leave_on", {"employee_id": emp, "day": day}, wid)
            perm = sup.ask("permission", "get_permission_window", {"employee_id": emp, "day": day,
                                                                   "at": window["start_at"]}, wid)
            if wf.get("drill"):  # drills always exercise the full ladder
                leave, perm = {"state": "none"}, {"covering": False}
            decision = sup.ask("policy", "evaluate", {"scenario_id": self.id, "facts": {
                "window": window, "leave": leave, "permission": perm, "deferred_once": wf["state"] == "DEFERRED"}}, wid)
            d = decision["decision"]
            facts = {"leave": leave, "permission": perm, "decision": decision}
            if d == "explained":
                return sup.transition(wf, "EXPLAINED", f"Explained: {decision['reason']}", agent="policy",
                                      outcome="EXPLAINED", ctx=facts)
            if d == "defer":
                until = _dt(decision["defer_until"])
                return sup.transition(wf, "DEFERRED", f"Deferred to {until:%H:%M}: {decision['reason']}",
                                      agent="policy", next_at=until, ctx=facts)
            chain = sup.ask("employee", "get_escalation_chain", {"employee_id": emp, "day": day}, wid)
            if d == "nudge_approver":
                sup.ask("communication", "notify", {
                    "recipients": chain["first_line"], "template": "att01_pending_leave",
                    "context": {**c, "leave_type": leave.get("leave_type"), "leave_reason": leave.get("reason")}},
                    wid, kind="directive")
                return sup.transition(wf, "APPROVER_NUDGED", f"Leave pending — nudged {_names(chain['first_line'])}",
                                      outcome="PENDING_LEAVE_NUDGED", ctx={**facts, "chain": chain})
            # remind the employee
            res = sup.ask("communication", "notify", {"recipients": _employee_recipient(sup, emp, wid),
                                                      "template": "att01_reminder", "context": c}, wid, kind="directive")
            return sup.transition(wf, "REMINDED", f"Reminder sent to {c.get('employee_name')} ({_delivery(res)})",
                                  next_at=now + timedelta(minutes=cfg["recheck_minutes"]),
                                  ctx={**facts, "chain": chain, "reminded_at": now})

        if wf["state"] == "REMINDED":
            chain = c.get("chain") or sup.ask("employee", "get_escalation_chain", {"employee_id": emp, "day": day}, wid)
            overdue = int((now - _dt(c["deadline"])).total_seconds() // 60)
            ctx = {**c, "minutes_overdue": overdue, "also_this_week": _correlate(sup, emp, day, wid)}
            ctx["narrative"] = sup.rt.llm.narrative("Escalate a missing check-in to the reporting manager", {
                "employee": c.get("employee_name"), "shift_start": c["shift"]["shift_start"], "minutes_past_grace": overdue,
                "leave": "none", "permission": "none", "reminder_sent_at": str(c.get("reminded_at"))}, "", wid) or None
            res = sup.ask("communication", "notify", {"recipients": chain["first_line"], "template": "att01_escalation_l1",
                                                      "context": ctx}, wid, kind="directive")
            return sup.transition(wf, "ESCALATED_L1", f"Escalated to {_names(chain['first_line'])} ({_delivery(res)})",
                                  next_at=now + timedelta(minutes=cfg["escalate_admin_after_minutes"]),
                                  ctx={"escalated": True, "alerted": chain["first_line"], "minutes_overdue": overdue,
                                       "also_this_week": ctx["also_this_week"]})

        if wf["state"] == "ESCALATED_L1":
            chain = c.get("chain") or {}
            admins = [a for a in chain.get("admins", []) if a["employee_id"] not in {x["employee_id"] for x in c.get("alerted", [])}]
            overdue = int((now - _dt(c["deadline"])).total_seconds() // 60)
            end_at = _at(day, c["shift"]["shift_end"], sup.rt.settings.tz)
            if admins:
                also = _correlate(sup, emp, day, wid)  # Tier 3: check the whole week before going past L2
                res = sup.ask("communication", "notify", {"recipients": admins, "template": "att01_escalation_admin",
                                                          "context": {**c, "minutes_overdue": overdue, "also_this_week": also}},
                              wid, kind="directive")
                summary = f"Still unresolved — escalated to {_names(admins)} ({_delivery(res)})"
            else:
                summary = "Still unresolved — no further admins to escalate to"
            nxt = now + timedelta(minutes=1) if wf.get("drill") else max(end_at, now + timedelta(minutes=1))
            return sup.transition(wf, "ESCALATED_ADMIN", summary, next_at=nxt,
                                  ctx={"alerted": (c.get("alerted") or []) + admins, "minutes_overdue": overdue})

        if wf["state"] == "ESCALATED_ADMIN":
            return sup.transition(wf, "CLOSED_AT_SHIFT_END",
                                  "No check-in by shift end — final status left to the app's absent-marking job",
                                  outcome="UNRESOLVED_AT_SHIFT_END")

    def sweep(self, sup, open_wfs, now):
        """Close chased workflows the moment the employee checks in (no waiting for the next checkpoint)."""
        day = now.date()
        for wf in open_wfs:
            if wf.get("drill") or wf["state"] not in ("REMINDED", "ESCALATED_L1", "ESCALATED_ADMIN", "DEFERRED"):
                continue
            snap = sup.rt.repo.attendance_on(day).get(wf["employee_id"]) or {}
            if snap.get("checkin_at"):
                status = sup.ask("attendance", "get_today_status", {"employee_id": wf["employee_id"], "day": day},
                                 wf["workflow_id"])
                self._resolve(sup, wf, status, now)


# ======================================================================= ATT-02
class MissingCheckOut(Scenario):
    id = "ATT-02"
    name = "Still checked in after shift end"
    description = "Reminds employees who are still checked in well after their shift ended, then informs the manager."
    defaults = {"after_shift_end_minutes": 30, "manager_after_minutes": 60, "window_minutes": 240, **LEARNING}

    def detect(self, sup, now, day, cfg):
        found = sup.ask("attendance", "scan_open_sessions", {"day": day, "now": now,
                                                             "after_minutes": cfg["after_shift_end_minutes"],
                                                             "window_minutes": cfg["window_minutes"]})
        new = 0
        for c in found:
            new += 1 if sup.start_workflow(self.id, day, c["employee_id"], c["employee_id"],
                                           {"employee_id": c["employee_id"], "employee_name": c["name"],
                                            "shift": c["shift"], "checkin_at": c["checkin_at"],
                                            "expected_checkout": c["expected_checkout"].isoformat()}, now) else 0
        if new:
            sup.rt.router.report("attendance", "supervisor", f"{new} session(s) still open after shift end", {}, None)
        return new

    def step(self, sup, wf, now, cfg):
        wid, emp, day, c = wf["workflow_id"], wf["employee_id"], now.date(), wf["context"]
        status = sup.ask("attendance", "get_today_status", {"employee_id": emp, "day": day}, wid)
        if not status.get("active"):
            return sup.transition(wf, "CHECKED_OUT", f"{c.get('employee_name')} has checked out", agent="attendance",
                                  outcome="RESOLVED")
        end_at = _at(day, c["shift"]["shift_end"], sup.rt.settings.tz)
        if c.get("expected_checkout"):  # the Attendance Monitor's figure, not the plain shift end
            end_at = datetime.fromisoformat(str(c["expected_checkout"]))
        if wf["state"] == "DETECTED":
            hours = sup.ask("timesheet", "hours_logged", {"employee_id": emp, "day": day}, wid)
            res = sup.ask("communication", "notify", {"recipients": _employee_recipient(sup, emp, wid),
                                                      "template": "att02_reminder", "context": c}, wid, kind="directive")
            return sup.transition(wf, "REMINDED", f"Checkout reminder sent ({_delivery(res)}); {hours['hours']}h logged today",
                                  next_at=now + timedelta(minutes=cfg["manager_after_minutes"]), ctx={"hours_logged": hours["hours"]})
        if wf["state"] == "REMINDED":
            chain = sup.ask("employee", "get_escalation_chain", {"employee_id": emp, "day": day}, wid)
            over = int((now - end_at).total_seconds() // 60)
            res = sup.ask("communication", "notify", {"recipients": chain["first_line"], "template": "att02_manager",
                                                      "context": {**c, "minutes_over": over}, "via": ["in_app"]},
                          wid, kind="directive")
            return sup.transition(wf, "MANAGER_INFORMED",
                                  f"Manager informed ({_delivery(res)}); the app's midnight auto-checkout remains the backstop",
                                  outcome="MANAGER_INFORMED")


# ======================================================================= PRM-01
class UnreturnedPermission(Scenario):
    id = "PRM-01"
    name = "Not back after permission"
    description = "A permission ended but the employee has not checked back in: remind, then inform the manager."
    defaults = {"after_end_minutes": 15, "recheck_minutes": 20, "window_minutes": 60}

    def detect(self, sup, now, day, cfg):
        found = sup.ask("permission", "scan_unreturned", {"day": day, "now": now, "after_minutes": cfg["after_end_minutes"],
                                                          "window_minutes": cfg["window_minutes"]})
        new = 0
        for p in found:
            prof = sup.ask("employee", "get_profile", {"employee_id": p["employee_id"]})
            new += 1 if sup.start_workflow(self.id, day, p["employee_id"], f"{p['employee_id']}:{p.get('code')}",
                                           {"employee_id": p["employee_id"], "employee_name": (prof or {}).get("name"),
                                            "start_time": p["start_time"], "end_time": p["end_time"],
                                            "reason": p.get("reason"), "code": p.get("code")}, now) else 0
        if new:
            sup.rt.router.report("permission", "supervisor", f"{new} employee(s) not back after permission", {}, None)
        return new

    def step(self, sup, wf, now, cfg):
        wid, emp, day, c = wf["workflow_id"], wf["employee_id"], now.date(), wf["context"]
        status = sup.ask("attendance", "get_today_status", {"employee_id": emp, "day": day}, wid)
        if status.get("active"):
            return sup.transition(wf, "RETURNED", f"{c.get('employee_name')} is back", agent="attendance", outcome="RESOLVED")
        if wf["state"] == "DETECTED":
            res = sup.ask("communication", "notify", {"recipients": _employee_recipient(sup, emp, wid),
                                                      "template": "prm01_reminder", "context": c}, wid, kind="directive")
            return sup.transition(wf, "REMINDED", f"Reminder sent ({_delivery(res)})",
                                  next_at=now + timedelta(minutes=cfg["recheck_minutes"]))
        if wf["state"] == "REMINDED":
            chain = sup.ask("employee", "get_escalation_chain", {"employee_id": emp, "day": day}, wid)
            res = sup.ask("communication", "notify", {"recipients": chain["first_line"], "template": "prm01_manager",
                                                      "context": c}, wid, kind="directive")
            return sup.transition(wf, "MANAGER_INFORMED", f"Informed {_names(chain['first_line'])} ({_delivery(res)})",
                                  outcome="MANAGER_INFORMED", ctx={"escalated": True})


# ======================================================================= LEV-01
class PendingLeaveTomorrow(Scenario):
    id = "LEV-01"
    name = "Leave starting tomorrow still pending"
    description = "Nudges the approver (with tasks due during the leave), then escalates to L2/L3 if still pending."
    defaults = {"nudge_at": "16:00", "escalate_at": "18:30"}

    def detect(self, sup, now, day, cfg):
        tz = sup.rt.settings.tz
        if now < _at(day, cfg["nudge_at"], tz) or now.hour >= 23:
            return 0
        tomorrow = day + timedelta(days=1)
        pending = sup.ask("leave", "pending_leaves_starting", {"day": tomorrow})
        new = 0
        for lv in pending:
            prof = sup.ask("employee", "get_profile", {"employee_id": lv["employee_id"]})
            new += 1 if sup.start_workflow(self.id, day, lv["employee_id"], f"{lv['employee_id']}:{lv.get('leave_id')}",
                                           {"employee_id": lv["employee_id"], "employee_name": (prof or {}).get("name"),
                                            "leave_id": lv.get("leave_id"), "leave_type": lv.get("leave_type"),
                                            "start_date": lv["start_date"], "end_date": lv["end_date"],
                                            "reason": lv.get("reason")}, now) else 0
        if new:
            sup.rt.router.report("leave", "supervisor", f"{new} leave request(s) for tomorrow still pending", {}, None)
        return new

    def step(self, sup, wf, now, cfg):
        wid, emp, day, c = wf["workflow_id"], wf["employee_id"], now.date(), wf["context"]
        start = date.fromisoformat(str(c["start_date"])[:10])
        leave = sup.ask("leave", "get_leave_on", {"employee_id": emp, "day": start}, wid)
        if leave.get("state") != "pending":
            return sup.transition(wf, "DECIDED", "Approver has acted on the request", agent="leave", outcome="RESOLVED")
        chain = sup.ask("employee", "get_escalation_chain", {"employee_id": emp, "day": day}, wid)
        if wf["state"] == "DETECTED":
            tasks = sup.ask("project", "tasks_due_by", {"employee_id": emp, "until": date.fromisoformat(str(c["end_date"])[:10])}, wid)
            res = sup.ask("communication", "notify", {"recipients": chain["first_line"], "template": "lev01_nudge",
                                                      "context": {**c, "tasks": tasks,
                                                                  "also_this_week": _correlate(sup, emp, day, wid)}},
                          wid, kind="directive")
            esc_at = _at(day, cfg["escalate_at"], sup.rt.settings.tz)
            return sup.transition(wf, "APPROVER_NUDGED",
                                  f"Nudged {_names(chain['first_line'])}; {len(tasks)} task(s) due during leave ({_delivery(res)})",
                                  next_at=max(esc_at, now + timedelta(minutes=1)), ctx={"tasks": tasks})
        if wf["state"] == "APPROVER_NUDGED":
            res = sup.ask("communication", "notify", {"recipients": chain["admins"], "template": "lev01_escalation",
                                                      "context": c}, wid, kind="directive")
            return sup.transition(wf, "ESCALATED", f"Still pending — escalated to {_names(chain['admins'])} ({_delivery(res)})",
                                  outcome="ESCALATED", ctx={"escalated": True})


# ======================================================================= EOD-01
class EndOfDayDigest(Scenario):
    id = "EOD-01"
    name = "End-of-day digest"
    description = "Analytics Agent compiles the day's attendance and agent activity for L3 admins."
    defaults = {"digest_at": "19:00"}

    def detect(self, sup, now, day, cfg):
        if now < _at(day, cfg["digest_at"], sup.rt.settings.tz):
            return 0
        return 1 if sup.start_workflow(self.id, day, None, "digest", {"employee_name": "Daily digest"}, now) else 0

    def step(self, sup, wf, now, cfg):
        wid = wf["workflow_id"]
        summary = sup.ask("analytics", "daily_summary", {"day": now.date()}, wid)
        admins = sup.ask("employee", "admins", {}, wid)
        res = sup.ask("communication", "notify", {"recipients": admins, "template": "eod_digest",
                                                  "context": {"summary": summary}}, wid, kind="directive")
        sup.transition(wf, "SENT", f"Digest sent to {_names(admins)} ({_delivery(res)})", agent="analytics",
                       outcome="DIGEST_SENT", ctx={"summary": summary})


# =================================================== pattern scenarios (Phase 1+)
def _week_key(day: date) -> str:
    y, w, _ = day.isocalendar()
    return f"{y}W{w:02d}"


def _recipient(p: Dict[str, Any], audience: str) -> Dict[str, Any]:
    return {"employee_id": p["employee_id"], "name": p.get("name"), "first_name": p.get("first_name"),
            "email": p.get("email"), "level": p.get("level"), "audience": audience}


class PatternScenario(Scenario):
    """A detector that runs once a day after `run_at` (optionally on one `weekday`,
    0=Mon) or every `every_minutes`, opens one workflow per case (keyed per period,
    so nobody gets a daily nag for the same thing) and informs the right level."""

    agent = "supervisor"
    template = ""
    audience = "first_line"      # employee | first_line | manager | hr (L2/L3) | l3 | l4
    final_state = "INFORMED"
    outcome = "INFORMED"
    via: Any = None
    correlate = False            # attach "also this week" for the person (Tier 3)

    def due(self, sup, now, day, cfg) -> bool:
        last = sup.last_runs.get(self.id)
        every = cfg.get("every_minutes")
        if every:
            return last is None or now - last >= timedelta(minutes=int(every))
        if last is not None and last.date() == day:
            return False
        wd = cfg.get("weekday", -1)
        if wd is not None and int(wd) >= 0 and day.weekday() != int(wd):
            return False
        return now >= _at(day, cfg.get("run_at", "10:00"), sup.rt.settings.tz)

    def detect(self, sup, now, day, cfg):
        if not self.due(sup, now, day, cfg):
            return 0
        cases = self.find(sup, now, day, cfg)
        sup.last_runs[self.id] = now
        new = 0
        for c in cases:
            new += 1 if sup.start_workflow(self.id, day, c.get("employee_id"), c["key"], c["context"], now) else 0
        if new:
            sup.rt.router.report(self.agent, "supervisor", f"{self.id}: {new} new case(s) - {self.name.lower()}", {}, None)
        return new

    def find(self, sup, now, day, cfg) -> List[Dict[str, Any]]:
        return []

    def recipients(self, sup, wf, day, audience: str = "") -> List[Dict[str, Any]]:
        aud = audience or self.audience
        wid, c, emp = wf["workflow_id"], wf.get("context") or {}, wf.get("employee_id")
        if aud == "employee":
            return _employee_recipient(sup, emp, wid)
        if aud == "first_line":
            if emp:
                return sup.ask("employee", "get_escalation_chain", {"employee_id": emp, "day": day}, wid)["first_line"]
            aud = "manager"
        if aud == "manager":
            mgr = c.get("manager_id")
            p = sup.ask("employee", "get_profile", {"employee_id": mgr}, wid) if mgr else None
            if p and p.get("active", True):
                return [_recipient(p, "manager")]
            return sup.ask("employee", "hr_admins", {}, wid)[:2]  # no usable manager: same fallback as the chain
        if aud == "hr":
            return sup.ask("employee", "hr_admins", {}, wid)
        if aud == "l3":
            return sup.ask("employee", "admins", {}, wid)
        if aud == "l4":
            return sup.ask("employee", "viewers", {}, wid)
        return []

    def context_for(self, sup, wf, day) -> Dict[str, Any]:
        ctx = dict(wf.get("context") or {})
        if self.correlate and wf.get("employee_id"):
            ctx["also_this_week"] = _correlate(sup, wf["employee_id"], day, wf["workflow_id"])
        return ctx

    def inform(self, sup, wf, day, audience: str, template: str, ctx: Dict[str, Any], via: Any = None):
        people = self.recipients(sup, wf, day, audience)
        if not people:
            return people, None
        payload = {"recipients": people, "template": template, "context": ctx}
        if via or self.via:
            payload["via"] = via or self.via
        return people, sup.ask("communication", "notify", payload, wf["workflow_id"], kind="directive")

    def step(self, sup, wf, now, cfg):
        day = now.date()
        ctx = self.context_for(sup, wf, day)
        people, res = self.inform(sup, wf, day, self.audience, self.template, ctx)
        if res is None:
            return sup.transition(wf, "NO_RECIPIENT", f"{self.name}: nobody at level '{self.audience}' to inform",
                                  agent=self.agent, outcome="NO_RECIPIENT")
        sup.transition(wf, self.final_state, f"{self.name} - informed {_names(people)} ({_delivery(res)})",
                       agent=self.agent, outcome=self.outcome,
                       ctx={"also_this_week": ctx.get("also_this_week")} if ctx.get("also_this_week") else None)


def _names_of(sup, ids: List[str]) -> Dict[str, str]:
    return sup.ask("employee", "names", {"employee_ids": sorted(set(i for i in ids if i))})


# ------------------------------------------------------------------ attendance
class LatePattern(PatternScenario):
    id, agent = "ATT-03", "attendance"
    name = "Repeated late arrivals"
    description = "3+ late check-ins in 2 weeks: the manager gets the pattern once a week instead of a daily nag."
    defaults = {"run_at": "11:00", "window_days": 14, "min_late": 3}
    template, audience, final_state, outcome, correlate = "att03_pattern", "first_line", "MANAGER_INFORMED", "PATTERN_SHARED", True

    def find(self, sup, now, day, cfg):
        wk = _week_key(day)
        rows = sup.ask("attendance", "late_pattern", {"day": day, "days": cfg["window_days"], "min_late": cfg["min_late"]})
        return [{"key": f"{r['employee_id']}:{wk}", "employee_id": r["employee_id"],
                 "context": {"employee_id": r["employee_id"], "employee_name": r["name"], "late_days": r["late_days"][-6:],
                             "count": r["count"], "avg_minutes_late": r["avg_minutes_late"], "window_days": r["window_days"]}}
                for r in rows]


class TeamAnomaly(PatternScenario):
    id, agent = "ATT-04", "attendance"
    name = "Whole-team check-in anomaly"
    description = ("Most of one team has no check-in on the same day - more likely a device or data problem than "
                   "individual absence. The team's manager is asked to check before anyone is chased.")
    defaults = {"run_at": "11:30", "min_team": 3, "missing_ratio": 0.8}
    template, audience, final_state, outcome = "att04_anomaly", "manager", "MANAGER_ASKED", "DATA_CHECK_REQUESTED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("attendance", "team_anomaly", {"day": day, "now": now, "min_team": cfg["min_team"],
                                                      "missing_ratio": cfg["missing_ratio"]})
        names = _names_of(sup, [r["manager_id"] for r in rows])
        return [{"key": r["manager_id"], "context": {**r, "manager_name": names.get(r["manager_id"]),
                                                    "employee_name": f"{names.get(r['manager_id'], r['manager_id'])}'s team"}}
                for r in rows]


class FaceAuthTrouble(PatternScenario):
    id, agent = "FACEAUTH-01", "attendance"
    name = "Repeated face-verification failures"
    description = ("Checked-in employee whose face re-verification is overdue/missed: reassure them and point to the "
                   "fallback (device/lighting, not absenteeism); inform the manager only if it persists.")
    defaults = {"every_minutes": 10, "persist_minutes": 60}

    def find(self, sup, now, day, cfg):
        rows = sup.ask("attendance", "faceauth_trouble", {"day": day})
        return [{"key": r["employee_id"], "employee_id": r["employee_id"],
                 "context": {"employee_id": r["employee_id"], "employee_name": r["name"], "level": r.get("level"),
                             "last_verified_at": r.get("last_verified_at")}} for r in rows]

    def step(self, sup, wf, now, cfg):
        day, wid, c = now.date(), wf["workflow_id"], wf["context"]
        if wf["state"] == "DETECTED":
            people, res = self.inform(sup, wf, day, "employee", "faceauth01_employee", c)
            return sup.transition(wf, "REASSURED", f"Told {c.get('employee_name')} to use the fallback ({_delivery(res or {})})",
                                  agent=self.agent, next_at=now + timedelta(minutes=int(cfg["persist_minutes"])))
        still = [r for r in sup.ask("attendance", "faceauth_trouble", {"day": day}, wid) if r["employee_id"] == wf["employee_id"]]
        if not still:
            return sup.transition(wf, "VERIFIED", f"{c.get('employee_name')} verified again", agent=self.agent, outcome="RESOLVED")
        people, res = self.inform(sup, wf, day, "first_line", "faceauth01_manager", c)
        sup.transition(wf, "MANAGER_INFORMED", f"Still failing - informed {_names(people)} ({_delivery(res or {})})",
                       agent=self.agent, outcome="MANAGER_INFORMED")


# ------------------------------------------------------------------ permission
class PermissionPattern(PatternScenario):
    id, agent = "PRM-02", "permission"
    name = "Repeated permission overruns"
    description = ("4+ permission overruns in 30 days: the manager gets a coaching prompt with the pattern; "
                   "L3 is added only if it recurs after an earlier coaching prompt.")
    defaults = {"run_at": "17:30", "window_days": 30, "min_overruns": 4, "recur_lookback_days": 90}
    template, correlate = "prm02_pattern", True

    def find(self, sup, now, day, cfg):
        rows = sup.ask("permission", "overrun_pattern", {"day": day, "days": cfg["window_days"],
                                                        "min_overruns": cfg["min_overruns"]})
        names = _names_of(sup, [r["employee_id"] for r in rows])
        return [{"key": f"{r['employee_id']}:{day:%Y-%m}", "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": names.get(r["employee_id"], r["employee_id"])}} for r in rows]

    def step(self, sup, wf, now, cfg):
        day, emp = now.date(), wf["employee_id"]
        ctx = self.context_for(sup, wf, day)
        earlier = [w for w in sup.rt.store.workflows_in_range(day - timedelta(days=int(cfg["recur_lookback_days"])),
                                                              day - timedelta(days=1), employee_id=emp, scenario_id=self.id)
                   if w["workflow_id"] != wf["workflow_id"]]
        ctx["recurring"] = bool(earlier)
        people, res = self.inform(sup, wf, day, "first_line", "prm02_pattern", ctx)
        summary = f"Coaching prompt to {_names(people)} ({_delivery(res or {})})"
        if earlier:
            admins, res2 = self.inform(sup, wf, day, "l3", "prm02_pattern", ctx)
            summary += f"; recurred after an earlier prompt - also {_names(admins)} ({_delivery(res2 or {})})"
            return sup.transition(wf, "ESCALATED_ADMIN", summary, agent=self.agent, outcome="ESCALATED_RECURRING",
                                  ctx={"escalated": True, "recurring": True})
        sup.transition(wf, "MANAGER_INFORMED", summary, agent=self.agent, outcome="COACHING_REQUESTED")


class CompoffExpiring(PatternScenario):
    id, agent = "COMPOFF-01", "permission"
    name = "Comp-off expiring unused"
    description = ("Earned comp-off about to expire: the employee is told, the manager is made aware (in-app). "
                   "The app has no expiry rule of its own, so this stays silent until HR sets validity_days "
                   "to the company's comp-off policy.")
    defaults = {"run_at": "10:00", "validity_days": None, "warn_days": 7}

    def find(self, sup, now, day, cfg):
        if not cfg.get("validity_days"):
            return []  # no company policy configured: never warn about an expiry nobody enforces
        rows = sup.ask("permission", "compoff_expiring", {"day": day, "validity_days": cfg["validity_days"],
                                                         "warn_days": cfg["warn_days"]})
        names = _names_of(sup, [r["employee_id"] for r in rows])
        return [{"key": f"{r['employee_id']}:{r['earned_on']}", "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": names.get(r["employee_id"], r["employee_id"])}} for r in rows]

    def step(self, sup, wf, now, cfg):
        day, c = now.date(), wf["context"]
        people, res = self.inform(sup, wf, day, "employee", "compoff01_employee", c)
        mgrs, res2 = self.inform(sup, wf, day, "first_line", "compoff01_manager", c, via=["in_app"])
        sup.transition(wf, "NOTIFIED", f"Told {c.get('employee_name')} ({_delivery(res or {})}); "
                                       f"{_names(mgrs)} aware ({_delivery(res2 or {})})", agent=self.agent, outcome="NOTIFIED")


# ----------------------------------------------------------------------- leave
class TeamLeaveOverlap(PatternScenario):
    id, agent = "LEV-02", "leave"
    name = "Team capacity risk from overlapping leave"
    description = "2+ people in one team on approved leave in the same week: the manager gets a capacity note."
    defaults = {"run_at": "10:00", "lookahead_days": 14, "min_people": 2}
    template, audience, final_state, outcome = "lev02_capacity", "manager", "MANAGER_INFORMED", "CAPACITY_NOTED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("leave", "team_overlaps", {"start": day, "end": day + timedelta(days=int(cfg["lookahead_days"])),
                                                  "min_people": cfg["min_people"]})
        names = _names_of(sup, [r["manager_id"] for r in rows] + [p["employee_id"] for r in rows for p in r["people"]])
        out = []
        for r in rows:
            people = [{**p, "name": names.get(p["employee_id"], p["employee_id"])} for p in r["people"]]
            out.append({"key": f"{r['manager_id']}:{r['week_start']}", "context": {
                "manager_id": r["manager_id"], "week_start": r["week_start"], "people": people,
                "employee_name": f"{names.get(r['manager_id'], r['manager_id'])}'s team"}})
        return out


class LeaveOverBalance(PatternScenario):
    id, agent = "LEV-03", "leave"
    name = "Pending leave exceeds balance"
    description = "Approving this pending request would take the balance negative: the approver gets the numbers first."
    defaults = {"run_at": "10:00", "lookahead_days": 60}
    template, audience, final_state, outcome, correlate = "lev03_shortfall", "first_line", "APPROVER_WARNED", "APPROVER_WARNED", True

    def find(self, sup, now, day, cfg):
        rows = sup.ask("leave", "balance_shortfalls", {"start": day, "end": day + timedelta(days=int(cfg["lookahead_days"]))})
        names = _names_of(sup, [r["employee_id"] for r in rows])
        return [{"key": f"{r['employee_id']}:{r.get('leave_id')}", "employee_id": r["employee_id"],
                 "context": {"employee_id": r["employee_id"], "employee_name": names.get(r["employee_id"], r["employee_id"]),
                             "leave_id": r.get("leave_id"), "leave_type": r.get("leave_type"), "start_date": r.get("start_date"),
                             "end_date": r.get("end_date"), "requested": r["requested"], "balance": r["balance"],
                             "after": r["after"], "balance_field": r["balance_field"]}} for r in rows]


class RepeatedRejections(PatternScenario):
    id, agent = "LEV-04", "leave"
    name = "Same employee's leave rejected repeatedly"
    description = "2+ rejections for one person this quarter: L3 is asked to review the policy, not the employee."
    defaults = {"run_at": "10:00", "min_rejections": 2}
    template, audience, final_state, outcome = "lev04_policy", "l3", "POLICY_REVIEW", "POLICY_REVIEW_REQUESTED"

    def find(self, sup, now, day, cfg):
        q = (day.month - 1) // 3
        start = date(day.year, 3 * q + 1, 1)
        end = (date(day.year + 1, 1, 1) if q == 3 else date(day.year, 3 * q + 4, 1)) - timedelta(days=1)
        rows = sup.ask("leave", "repeated_rejections", {"start": start, "end": end, "min_count": cfg["min_rejections"]})
        names = _names_of(sup, [r["employee_id"] for r in rows])
        return [{"key": f"{r['employee_id']}:{day.year}Q{q + 1}", "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": names.get(r["employee_id"], r["employee_id"]), "quarter": f"Q{q + 1} {day.year}"}}
                for r in rows]


# ------------------------------------------------------------------- timesheet
def _teams(sup) -> Dict[str, List[str]]:
    teams: Dict[str, List[str]] = {}
    for emp, mgrs in sup.rt.repo.managers().items():
        for m in mgrs[:1]:
            teams.setdefault(m, []).append(emp)
    return teams


class TimesheetRollup(PatternScenario):
    id, agent = "TS-05", "timesheet"
    name = "Team timesheets not submitted"
    description = ("Friday 17:00: one rollup per manager listing who has not logged hours this week (not N pings); "
                   "L3 if still missing at the payroll cutoff.")
    defaults = {"run_at": "17:00", "weekday": 4, "min_hours": 1.0, "escalate_after_hours": 64}

    def find(self, sup, now, day, cfg):
        week_start = day - timedelta(days=day.weekday())
        active = {e["employee_id"]: e["name"] for e in sup.ask("employee", "directory", {}) if e.get("active")}
        on_leave = set(sup.ask("leave", "on_leave", {"day": day}))
        out = []
        names = _names_of(sup, list(_teams(sup)))
        for mgr, members in sorted(_teams(sup).items()):
            members = [m for m in members if m in active and m not in on_leave]
            if not members:
                continue
            missing = sup.ask("timesheet", "unsubmitted", {"start": week_start, "end": day, "min_hours": cfg["min_hours"],
                                                           "employee_ids": members})
            if missing:
                out.append({"key": f"{mgr}:{week_start}", "context": {
                    "manager_id": mgr, "week_start": week_start, "team_size": len(members),
                    "members": [{**m, "name": active.get(m["employee_id"], m["employee_id"])} for m in missing],
                    "employee_name": f"{names.get(mgr, mgr)}'s team"}})
        return out

    def step(self, sup, wf, now, cfg):
        day, c, wid = now.date(), wf["context"], wf["workflow_id"]
        if wf["state"] == "DETECTED":
            people, res = self.inform(sup, wf, day, "manager", "ts05_rollup", c)
            return sup.transition(wf, "ROLLUP_SENT", f"{len(c['members'])} missing timesheet(s) - one rollup to "
                                                     f"{_names(people)} ({_delivery(res or {})})", agent=self.agent,
                                  next_at=now + timedelta(hours=float(cfg["escalate_after_hours"])))
        still = sup.ask("timesheet", "unsubmitted", {"start": date.fromisoformat(str(c["week_start"])[:10]), "end": day,
                                                     "min_hours": cfg["min_hours"],
                                                     "employee_ids": [m["employee_id"] for m in c["members"]]}, wid)
        if not still:
            return sup.transition(wf, "SUBMITTED", "All timesheets in before the cutoff", agent=self.agent, outcome="RESOLVED")
        people, res = self.inform(sup, wf, day, "l3", "ts05_rollup", {**c, "members": [
            m for m in c["members"] if m["employee_id"] in {s["employee_id"] for s in still}], "cutoff": True})
        sup.transition(wf, "ESCALATED", f"{len(still)} still missing at cutoff - {_names(people)} ({_delivery(res or {})})",
                       agent=self.agent, outcome="ESCALATED", ctx={"escalated": True})


class HoursMismatch(PatternScenario):
    id, agent = "TS-06", "timesheet"
    name = "Logged vs attended hours mismatch"
    description = "Yesterday's logged hours differ from attended hours by 3h+: one note per manager."
    defaults = {"run_at": "10:00", "min_gap_hours": 3.0}
    template, audience, final_state, outcome = "ts06_mismatch", "manager", "MANAGER_INFORMED", "FLAGGED"

    def find(self, sup, now, day, cfg):
        y = day - timedelta(days=1)
        rows = sup.ask("timesheet", "hours_mismatch", {"day": y, "min_gap_hours": cfg["min_gap_hours"]})
        mgr_of = {emp: mgrs[0] for emp, mgrs in sup.rt.repo.managers().items() if mgrs}
        names = _names_of(sup, [r["employee_id"] for r in rows] + list(mgr_of.values()))
        groups: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            groups.setdefault(mgr_of.get(r["employee_id"], ""), []).append({**r, "name": names.get(r["employee_id"], r["employee_id"])})
        return [{"key": f"{mgr or 'none'}:{y}", "context": {"manager_id": mgr or None, "day": y, "members": items,
                                                            "employee_name": f"{names.get(mgr, mgr or 'Unassigned')}'s team"}}
                for mgr, items in sorted(groups.items())]


# --------------------------------------------------------------------- project
class MilestoneRisk(PatternScenario):
    id, agent = "PRJ-01", "project"
    name = "Overdue tasks threaten a project end date"
    description = ("Project ending soon with overdue tasks: the project manager owns the fix; L3 is added when open "
                   "work exceeds what recent velocity can close before the end date.")
    defaults = {"run_at": "10:00", "horizon_days": 21, "velocity_weeks": 4}

    def find(self, sup, now, day, cfg):
        rows = sup.ask("project", "milestone_risks", {"day": day, "horizon_days": cfg["horizon_days"],
                                                      "velocity_weeks": cfg["velocity_weeks"]})
        return [{"key": f"{r['project_id']}:{_week_key(day)}", "context": {**r, "employee_name": r.get("project_name")}}
                for r in rows]

    def step(self, sup, wf, now, cfg):
        day, c = now.date(), wf["context"]
        people, res = self.inform(sup, wf, day, "manager", "prj01_risk", c)
        summary = f"{c['overdue']} overdue task(s) - {_names(people)} ({_delivery(res or {})})"
        if c.get("at_risk"):
            admins, res2 = self.inform(sup, wf, day, "l3", "prj01_risk", {**c, "admin_copy": True})
            return sup.transition(wf, "ESCALATED", summary + f"; end date at risk - {_names(admins)} ({_delivery(res2 or {})})",
                                  agent=self.agent, outcome="ESCALATED", ctx={"escalated": True})
        sup.transition(wf, "OWNER_INFORMED", summary, agent=self.agent, outcome="OWNER_INFORMED")


class TaskConcentration(PatternScenario):
    id, agent = "PRJ-02", "project"
    name = "One person holds most of a project's open tasks"
    description = "70%+ of a project's open tasks on one person: overload / bus-factor note to the project manager."
    defaults = {"run_at": "10:00", "min_open_tasks": 5, "share": 0.7}
    template, audience, final_state, outcome = "prj02_concentration", "manager", "MANAGER_INFORMED", "FLAGGED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("project", "concentration", {"min_open_tasks": cfg["min_open_tasks"], "share": cfg["share"]})
        names = _names_of(sup, [r["employee_id"] for r in rows])
        return [{"key": f"{r['project_id']}:{r['employee_id']}:{_week_key(day)}", "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": names.get(r["employee_id"], r["employee_id"])}} for r in rows]


class ReassignmentChurn(PatternScenario):
    id, agent = "PRJ-03", "project"
    name = "Task reassigned repeatedly"
    description = ("A task passed between people 3+ times and still open: process flag to the project manager. "
                   "The agents keep their own record of assignees (agents.task_assignments).")
    defaults = {"every_minutes": 60, "min_changes": 3}
    template, audience, final_state, outcome = "prj03_churn", "manager", "MANAGER_INFORMED", "FLAGGED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("project", "reassignment_churn", {"min_changes": cfg["min_changes"]})
        return [{"key": str(r["task_id"]), "context": {**r, "employee_name": r.get("name") or r["task_id"]}} for r in rows]


# -------------------------------------------------------------- hierarchy / HR
class OrphanedReports(PatternScenario):
    id, agent = "EMP-01", "employee"
    name = "Reports with no reachable manager"
    description = ("Manager inactive, missing or on leave, so the escalation chain is empty (today it silently falls "
                   "back to admins). L3 gets one alert per new set of orphaned reports.")
    defaults = {"run_at": "09:30"}
    template, audience, final_state, outcome = "emp01_orphaned", "l3", "ADMIN_ALERTED", "ADMIN_ALERTED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("employee", "orphaned_reports", {"day": day})
        if not rows:
            return []
        sig = ",".join(sorted(r["employee_id"] for r in rows))
        import zlib
        return [{"key": f"{_week_key(day)}:{zlib.crc32(sig.encode()):08x}",
                 "context": {"employee_name": "Reporting lines", "people": rows}}]


class NewHireNoManager(PatternScenario):
    id, agent = "EMP-02", "employee"
    name = "New hire without a manager"
    description = "Someone who joined N+ days ago still has no reporting manager: L3 alerted once."
    defaults = {"run_at": "09:30", "after_days": 7, "recent_days": 90}
    template, audience, final_state, outcome = "emp02_new_hire", "l3", "ADMIN_ALERTED", "ADMIN_ALERTED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("employee", "new_hires_without_manager", {"day": day, "after_days": cfg["after_days"],
                                                                "recent_days": cfg["recent_days"]})
        return [{"key": r["employee_id"], "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": r["name"]}} for r in rows]


class LevelMismatch(PatternScenario):
    id, agent = "EMP-03", "employee"
    name = "Access level does not match role"
    description = "e.g. an L1 user with direct reports (doing L2 work as L1): L3 reviews, once a month."
    defaults = {"run_at": "09:30"}
    template, audience, final_state, outcome = "emp03_level", "l3", "ADMIN_ALERTED", "REVIEW_REQUESTED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("employee", "level_mismatches", {})
        return [{"key": f"{r['employee_id']}:{day:%Y-%m}", "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": r["name"]}} for r in rows]


class LeaverAssets(PatternScenario):
    id, agent = "ASSET-01", "employee"
    name = "Asset still assigned to a leaver"
    description = "An asset is still assigned to someone who is inactive or no longer an employee: flagged to HR (L2/L3)."
    defaults = {"run_at": "10:00"}
    template, audience, final_state, outcome = "asset01_leaver", "hr", "FLAGGED", "FLAGGED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("employee", "leaver_assets", {})
        return [{"key": str(r["asset_id"]), "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": r["owner_name"]}} for r in rows]


class OnboardingOverdue(PatternScenario):
    id, agent = "ONB-01", "employee"
    name = "Onboarding checklist overdue"
    description = "A new hire is past their joining date with onboarding items still open: flagged to HR weekly."
    defaults = {"run_at": "10:00", "overdue_after_days": 3}
    template, audience, final_state, outcome = "onb01_overdue", "hr", "FLAGGED", "FLAGGED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("employee", "onboarding_overdue", {"day": day, "overdue_after_days": cfg["overdue_after_days"]})
        return [{"key": f"{r['onboarding_id']}:{_week_key(day)}",
                 "context": {**r, "employee_name": r.get("name") or r.get("email")}} for r in rows]


# ---------------------------------------------------------------------- policy
class RuleConflict(PatternScenario):
    id, agent = "POL-01", "policy"
    name = "Two rules conflict for one person"
    description = "Two scenarios' rules contradict each other for the same person/day: L3 decides which rule wins."
    defaults = {"every_minutes": 15}
    template, audience, final_state, outcome = "pol01_conflict", "l3", "NEEDS_DECISION", "NEEDS_DECISION"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("policy", "conflicts", {"day": day})
        names = _names_of(sup, [r["employee_id"] for r in rows])
        return [{"key": f"{r['employee_id']}:{r['rule_id']}", "employee_id": r["employee_id"],
                 "context": {**r, "employee_name": names.get(r["employee_id"], r["employee_id"])}} for r in rows]


class RepeatedException(PatternScenario):
    id, agent = "POL-02", "policy"
    name = "An L3 exception keeps being reused"
    description = ("The same exception granted 3+ times in 30 days, and the excused cases had better outcomes than "
                   "the rest: L3 is asked whether to promote it to a rule.")
    defaults = {"run_at": "18:30", "window_days": 30, "min_uses": 3, "min_outcome_rows": 3}
    template, audience, final_state, outcome = "pol02_promote", "l3", "PROMOTION_PROPOSED", "PROMOTION_PROPOSED"

    def find(self, sup, now, day, cfg):
        rows = sup.ask("policy", "repeated_exceptions", {"since": now - timedelta(days=int(cfg["window_days"])),
                                                        "min_uses": cfg["min_uses"]})
        out = []
        for r in rows:
            # Document 2 section 6: promote only if the excused cases did better than
            # the ones that weren't. Too little outcome data yet -> wait, ask again later.
            effect = sup.ask("learning", "exception_effect", {"scenario_id": r["scenario_id"],
                                                              "workflow_ids": r.get("workflow_ids") or [],
                                                              "min_rows": int(cfg["min_outcome_rows"])})
            if effect["verdict"] != "better":
                continue
            out.append({"key": f"{r['scenario_id']}:{r['reason_code']}:{day:%Y-%m}",
                        "context": {**r, "effect": effect,
                                    "employee_name": f"{r['scenario_id']} exception: {r['reason_code']}"}})
        return out


# ------------------------------------------------------------------- analytics
class WeeklyTrends(PatternScenario):
    id, agent = "ANL-02", "analytics"
    name = "Weekly trend digest (L4)"
    description = "Monday: cases, escalations and outcome rates vs the week before - numbers only, for L4 viewers."
    defaults = {"run_at": "09:00", "weekday": 0}

    def find(self, sup, now, day, cfg):
        return [{"key": _week_key(day), "context": {"employee_name": "Weekly trends"}}]

    def step(self, sup, wf, now, cfg):
        trends = sup.ask("analytics", "weekly_trends", {"day": now.date()}, wf["workflow_id"])
        people, res = self.inform(sup, wf, now.date(), "l4", "anl02_trends", {"trends": trends})
        sup.transition(wf, "SENT", f"Weekly trends to {_names(people)} ({_delivery(res or {})})", agent=self.agent,
                       outcome="DIGEST_SENT" if people else "NO_RECIPIENT", ctx={"trends": trends})


class OrgHealth(PatternScenario):
    id, agent = "ANL-03", "analytics"
    name = "Org-health digest (L4)"
    description = "Monday: % of employees with a resolvable reporting chain and % on-time timesheets, for L4 viewers."
    defaults = {"run_at": "09:15", "weekday": 0}

    def find(self, sup, now, day, cfg):
        return [{"key": _week_key(day), "context": {"employee_name": "Org health"}}]

    def step(self, sup, wf, now, cfg):
        health = sup.ask("analytics", "org_health", {"day": now.date()}, wf["workflow_id"])
        people, res = self.inform(sup, wf, now.date(), "l4", "anl03_health", {"health": health})
        sup.transition(wf, "SENT", f"Org health to {_names(people)} ({_delivery(res or {})})", agent=self.agent,
                       outcome="DIGEST_SENT" if people else "NO_RECIPIENT", ctx={"health": health})


# -------------------------------------------------------------------- learning
class LearningCycle(PatternScenario):
    id, agent = "LRN-01", "learning"
    name = "Nightly learning cycle"
    description = ("Derives outcome facts for closed cases, then recomputes learned thresholds. Writes suggestions "
                   "for L3 review only - nothing is applied until an L3 approves it.")
    defaults = {"run_at": "02:00"}

    def find(self, sup, now, day, cfg):
        return [{"key": "learning", "context": {"employee_name": "Nightly learning cycle"}}]

    def step(self, sup, wf, now, cfg):
        wid = wf["workflow_id"]
        out = sup.ask("learning", "derive_outcomes", {}, wid)  # first, so fresh outcomes can enable Stage B tonight
        rec = sup.ask("learning", "recompute", {}, wid)
        # learning from corrections: experiences for closed cases, then readable playbook proposals
        exp = sup.ask("learning", "derive_experiences", {}, wid)
        pb = sup.ask("learning", "learn_from_experiences", {}, wid)
        sup.transition(wf, "DONE", f"{out['derived']} outcome(s) derived, {out['rechecked']} recurrence check(s); "
                                   f"{rec['scopes']} scope(s) evaluated, {rec['suggested']} new suggestion(s) for L3 review; "
                                   f"{exp['experiences_written']} experience(s) recorded, {pb['proposed']} playbook "
                                   f"proposal(s)",
                       agent=self.agent, outcome="LEARNING_DONE", ctx={"derive": out, "recompute": {
                           k: v for k, v in rec.items() if k != "suggestions"}, "suggestion_ids": rec["suggestions"],
                           "experiences": exp, "playbook": {k: v for k, v in pb.items() if k != "entry_ids"},
                           "playbook_ids": pb.get("entry_ids", [])})


class LearningDigest(PatternScenario):
    id, agent = "LRN-02", "learning"
    name = "Weekly learning note to L3"
    description = ("One note a week: what was learned (new playbook proposals), what was applied and what was "
                   "rolled back, with the fix funnel. Numbers only.")
    audience = "l3"
    template = "lrn02_digest"
    defaults = {"run_at": "09:30", "weekday": 0}

    def find(self, sup, now, day, cfg):
        return [{"key": _week_key(day), "context": {"employee_name": "Learning note"}}]

    def step(self, sup, wf, now, cfg):
        note = sup.ask("learning", "weekly_note", {}, wf["workflow_id"])
        people, res = self.inform(sup, wf, now.date(), "l3", self.template, note)
        if res is None:
            return sup.transition(wf, "NO_RECIPIENT", "Learning note: no L3 to send it to", agent=self.agent,
                                  outcome="NO_RECIPIENT")
        sup.transition(wf, "SENT", f"Learning note - {_names(people)} ({_delivery(res)})", agent=self.agent,
                       outcome="DIGEST_SENT")


class DailyDigest(PatternScenario):
    id, agent = "DIG-01", "supervisor"
    name = "Daily digest to administrators"
    description = ("One note a day to each administrator with the cases that are not urgent, grouped by category. "
                   "Urgent security cases are still sent at once. On first start it sends one summary of what was "
                   "already open. A case in a digest is not resolved by it.")
    defaults = {"run_at": "09:00"}

    def due(self, sup, now, day, cfg) -> bool:
        dg = sup.rt.digest
        if not dg.enabled:
            return False
        if dg.baseline_open():
            return dg.baseline_elapsed(now)  # the first-start summary goes as soon as the window is over
        return super().due(sup, now, day, cfg)

    def find(self, sup, now, day, cfg):
        dg = sup.rt.digest
        first = dg.baseline_open()
        if not dg.has_held():
            if first:
                dg.close_baseline(now, 0)
            return []
        return [{"key": "first-start" if first else day.isoformat(),
                 "context": {"employee_name": "Daily digest", "first_start": first}}]

    def step(self, sup, wf, now, cfg):
        dg = sup.rt.digest
        if (wf.get("context") or {}).get("batch_key"):
            # a critical-alert batch whose sender stopped before closing it: only closing is left to do
            return sup.transition(wf, "SENT", "Critical alert batch closed", agent=self.agent, outcome="CRITICAL_BATCH_SENT")
        first = bool((wf.get("context") or {}).get("first_start"))
        out = dg.deliver(sup, wf, now, first)
        if first:
            dg.close_baseline(now, out["cases"])
        sup.transition(wf, "SENT", f"Digest to {len(out['sent_to'])} administrator(s) covering {out['cases']} case(s)",
                       agent=self.agent, outcome="DIGEST_SENT" if out["sent_to"] else "NO_RECIPIENT",
                       ctx={"digests": out["digests"], "first_start": first})


ALL_SCENARIOS = [
    # shipped (phase 0)
    MissingCheckIn(), MissingCheckOut(), UnreturnedPermission(), PendingLeaveTomorrow(), EndOfDayDigest(),
    # phase 1 - data already in readonly_repo
    LatePattern(), TeamAnomaly(), PermissionPattern(), TeamLeaveOverlap(), LeaveOverBalance(), RepeatedRejections(),
    TimesheetRollup(), HoursMismatch(), MilestoneRisk(), TaskConcentration(), ReassignmentChurn(),
    OrphanedReports(), NewHireNoManager(), LevelMismatch(), RuleConflict(), RepeatedException(),
    WeeklyTrends(), OrgHealth(),
    # phase 2 - new read-only data sources
    CompoffExpiring(), LeaverAssets(), OnboardingOverdue(), FaceAuthTrouble(),
    # phase 3 - learning
    LearningCycle(), LearningDigest(),
    # notification hygiene: the administrators' daily digest
    DailyDigest(),
]


def _names(people: List[Dict[str, Any]]) -> str:
    names = [p.get("name") or p.get("employee_id") for p in people or []]
    return ", ".join(names) if names else "nobody"


def _delivery(res: Dict[str, Any]) -> str:
    if not res:
        return "no recipients"
    if res.get("sent"):
        return f"{res['sent']} delivered"
    if res.get("suppressed"):
        return "shadow mode: logged, not delivered" if not res.get("rate_limited") else "rate-limited"
    return "already sent"
