"""Human-facing wording for every notification the agents can send.

Each template returns (severity, title, body, facts). Facts are label/value
pairs rendered as a neat table in the popup and the email.
"""
from __future__ import annotations

import html
from datetime import date, datetime
from typing import Any, Dict, List, Tuple

Facts = List[Dict[str, str]]


def _t(v: Any) -> str:
    if isinstance(v, datetime):
        return v.strftime("%I:%M %p").lstrip("0")
    if isinstance(v, date):
        return v.strftime("%d %b %Y")
    if isinstance(v, str) and len(v) >= 16 and "T" in v:
        try:
            return datetime.fromisoformat(v).strftime("%I:%M %p").lstrip("0")
        except ValueError:
            return v
    return str(v) if v is not None else "—"


def _hhmm(v: str) -> str:
    try:
        return datetime.strptime(str(v)[:5], "%H:%M").strftime("%I:%M %p").lstrip("0")
    except ValueError:
        return str(v)


def _shift(c: Dict[str, Any]) -> str:
    s = c.get("shift") or {}
    return f"{_hhmm(s.get('shift_start', ''))} – {_hhmm(s.get('shift_end', ''))}"


def render(template: str, c: Dict[str, Any]) -> Tuple[str, str, str, Facts]:
    first = c.get("first_name") or "there"
    name = c.get("employee_name") or c.get("employee_id")
    emp = c.get("employee_id")

    if template == "request":  # 15 plan: a person's own request or its decision
        return (c["severity"], c["title"], c["body"], [])

    if template == "att01_reminder":
        return ("warning", "You haven't checked in yet",
                f"Hi {first}, your shift started at {_hhmm(c['shift']['shift_start'])} and the "
                f"{c['shift'].get('grace_minutes', 15)}-minute grace period has ended. We couldn't find a check-in, "
                f"leave or permission for today. Please check in now, or apply for leave/permission if you're away.",
                [{"label": "Shift", "value": _shift(c)}, {"label": "Grace ended", "value": _t(c.get("deadline"))},
                 {"label": "Leave / permission", "value": "None found"}])

    if template == "att01_pending_leave":
        return ("info", f"{name}'s leave for today needs your decision",
                f"{name} ({emp}) hasn't checked in, and their {c.get('leave_type') or 'leave'} request for today is "
                f"still pending. Approving or rejecting it now keeps attendance accurate. No reminder was sent to them.",
                [{"label": "Employee", "value": f"{name} ({emp})"}, {"label": "Leave", "value": c.get("leave_type") or "Leave"},
                 {"label": "Reason", "value": c.get("leave_reason") or "—"}, {"label": "Shift", "value": _shift(c)}])

    if template in ("att01_escalation_l1", "att01_escalation_admin"):
        lvl = "first" if template.endswith("l1") else "second"
        return ("critical" if lvl == "second" else "warning",
                f"{name} hasn't checked in" + (" — still unresolved" if lvl == "second" else ""),
                c.get("narrative") or (
                    f"{name} ({emp}) has not checked in. Shift started at {_hhmm(c['shift']['shift_start'])}; "
                    f"there is no leave or permission on record. A reminder was sent at {_t(c.get('reminded_at'))} "
                    f"with no check-in since."),
                [{"label": "Employee", "value": f"{name} ({emp})"}, {"label": "Shift", "value": _shift(c)},
                 {"label": "Minutes past grace", "value": str(c.get("minutes_overdue", "—"))},
                 {"label": "Reminder sent", "value": _t(c.get("reminded_at"))},
                 {"label": "Leave / permission", "value": "None found"}] + _also(c))

    if template == "att01_resolved":
        return ("success", f"{name} has checked in",
                f"{name} ({emp}) checked in at {_t(c.get('checkin_at'))}"
                f"{' — ' + str(c.get('late_minutes')) + ' min after shift start' if c.get('late_minutes') else ''}. "
                f"No further action needed; the case is closed.",
                [{"label": "Employee", "value": f"{name} ({emp})"}, {"label": "Checked in", "value": _t(c.get("checkin_at"))}])

    if template == "att02_reminder":
        return ("warning", "Did you forget to check out?",
                f"Hi {first}, your expected checkout was {_t(c.get('expected_checkout')) if c.get('expected_checkout') else _hhmm(c['shift']['shift_end'])} "
                f"but you're still checked in. "
                f"If you've finished for the day, please check out so your hours are recorded correctly.",
                [{"label": "Shift", "value": _shift(c)}, {"label": "Checked in at", "value": _t(c.get("checkin_at"))},
                 {"label": "Expected checkout", "value": _t(c.get("expected_checkout")) if c.get("expected_checkout") else "—"}])

    if template == "att02_manager":
        return ("info", f"{name} is still checked in after shift end",
                f"{name} ({emp}) is still checked in {c.get('minutes_over', '—')} minutes after their expected checkout"
                f"{' (' + _t(c.get('expected_checkout')) + ')' if c.get('expected_checkout') else ''} and "
                f"didn't respond to the reminder. They may be working late or may have forgotten to check out.",
                [{"label": "Employee", "value": f"{name} ({emp})"}, {"label": "Shift", "value": _shift(c)},
                 {"label": "Checked in at", "value": _t(c.get("checkin_at"))}])

    if template == "prm01_reminder":
        return ("warning", "Your permission has ended",
                f"Hi {first}, your permission ({_hhmm(c['start_time'])} – {_hhmm(c['end_time'])}) ended and you haven't "
                f"checked back in yet. Please check in when you're back at work.",
                [{"label": "Permission", "value": f"{_hhmm(c['start_time'])} – {_hhmm(c['end_time'])}"},
                 {"label": "Reason", "value": c.get("reason") or "—"}])

    if template == "prm01_manager":
        return ("info", f"{name} hasn't returned from permission",
                f"{name} ({emp}) had a permission until {_hhmm(c['end_time'])} and still hasn't checked back in, "
                f"even after a reminder.",
                [{"label": "Employee", "value": f"{name} ({emp})"},
                 {"label": "Permission", "value": f"{_hhmm(c['start_time'])} – {_hhmm(c['end_time'])}"}])

    if template == "lev01_nudge":
        tasks = c.get("tasks") or []
        extra = f" They have {len(tasks)} open task(s) due during the leave." if tasks else ""
        facts = [{"label": "Employee", "value": f"{name} ({emp})"}, {"label": "Leave", "value": c.get("leave_type") or "Leave"},
                 {"label": "Dates", "value": f"{_t(c.get('start_date'))} → {_t(c.get('end_date'))}"},
                 {"label": "Reason", "value": c.get("reason") or "—"}]
        for t in tasks[:3]:
            facts.append({"label": f"Task due {_t(t.get('due_date'))}", "value": f"{t.get('name')} ({t.get('priority')})"})
        facts += _also(c)
        return ("info", f"{name}'s leave starts tomorrow and is still pending",
                f"Please approve or reject {name}'s {c.get('leave_type') or 'leave'} request so they can plan their day.{extra}",
                facts)

    if template == "lev01_escalation":
        return ("warning", f"Unapproved leave starting tomorrow: {name}",
                f"{name}'s leave request starting tomorrow is still pending after the approver was reminded.",
                [{"label": "Employee", "value": f"{name} ({emp})"}, {"label": "Leave", "value": c.get("leave_type") or "Leave"},
                 {"label": "Dates", "value": f"{_t(c.get('start_date'))} → {_t(c.get('end_date'))}"}])

    if template == "eod_digest":
        s = c.get("summary") or {}
        a = s.get("agents") or {}
        att = s.get("attendance") or {}
        return ("info", f"Agent digest for {_t(s.get('day'))}",
                f"Today the agents handled {a.get('workflows_total', 0)} case(s), sent {a.get('notifications_sent', 0)} "
                f"notification(s) and escalated {a.get('escalations', 0)}.",
                [{"label": "Checked in", "value": f"{att.get('checked_in', 0)} / {att.get('employees', 0)}"},
                 {"label": "On approved leave", "value": str(s.get("on_leave", 0))},
                 {"label": "Cases handled", "value": str(a.get("workflows_total", 0))},
                 {"label": "Escalations", "value": str(a.get("escalations", 0))},
                 {"label": "Agent messages", "value": str(a.get("agent_messages", 0))}])

    if template == "l3_digest":
        return _render_digest(c.get("digest") or {})
    if template == "l3_critical_batch":
        return _render_critical_batch(c.get("batch") or {})

    found = _render_patterns(template, c, first, name, emp)
    if found:
        return found
    return ("info", c.get("title") or "OfficeHub360 update", c.get("body") or "", c.get("facts") or [])


def _render_digest(d: Dict[str, Any]) -> Tuple[str, str, str, Facts]:
    """The administrator's daily digest. Counts and short lines only; the cases are in the Operations Room."""
    crit, high = d.get("critical", 0), d.get("high", 0)
    sev = "critical" if crit else ("warning" if high else "info")
    body = (f"{d.get('cases', 0)} case(s) across {d.get('categories', 0)} categories, {crit} critical. "
            "Open the Operations Room to review them. A case in this note is not resolved: it closes only when the data shows it fixed.")
    if d.get("first_start"):
        body = ("This is the one-time summary of everything that was already open when the agents started. "
                "New cases are sent normally from now on. " + body)
    facts: Facts = [{"label": "Cases detected", "value": str(d.get("cases", 0))},
                    {"label": "Categories", "value": str(d.get("categories", 0))},
                    {"label": "Critical", "value": str(crit)}]
    groups = d.get("groups") or []
    for g in groups[:9]:
        people = g.get("people") or []
        who = ", ".join(people[:3]) + (f" +{len(people) - 3}" if len(people) > 3 else "")
        label = g["name"] if g["tier"] == "routine" else f"{TIER_SHORT[g['tier']]}: {g['name']}"
        facts.append({"label": label, "value": f"{g['count']}" + (f" - {who}" if who else "")})
    if len(groups) > 9:
        facts.append({"label": "More categories", "value": f"{len(groups) - 9} (see the Operations Room)"})
    if d.get("earlier_unreviewed"):
        facts.append({"label": "Earlier, not yet reviewed", "value": str(d["earlier_unreviewed"])})
    return (sev, "OfficeHub360 - Daily HR Operations Digest", body, facts)


def _render_critical_batch(b: Dict[str, Any]) -> Tuple[str, str, str, Facts]:
    """Critical alerts for one administrator and one category that arrived in the same short window.
    One alert alone is sent as itself; several are listed, each still its own case."""
    items = b.get("items") or []
    if len(items) == 1:
        i = items[0]
        return ("critical", i.get("title") or "Critical alert", i.get("body") or "", i.get("facts") or [])
    esc = b.get("escalations", 0)
    body = (f"{len(items)} critical cases in the same category were raised within {b.get('window_seconds', 60)} seconds. "
            "Each is still its own case in the Operations Room. Telling you does not resolve any of them."
            + (f" {esc} of them {'is' if esc == 1 else 'are'} still unfixed after the follow-up window." if esc else ""))
    facts: Facts = []
    for i in items[:10]:
        who = i.get("employee_name") or i.get("employee_id") or "Whole organisation"
        facts.append({"label": who + (" (escalated)" if i.get("escalation") else ""),
                      "value": str(i.get("title") or i.get("name") or "")[:90]})
    if len(items) > 10:
        facts.append({"label": "More", "value": f"{len(items) - 10} (see the Operations Room)"})
    return ("critical", f"{len(items)} critical alerts: {b.get('category', 'Escalations')}", body, facts)


TIER_SHORT = {"critical": "Critical", "high": "High"}


def _also(c: Dict[str, Any]) -> Facts:
    return [{"label": "Also this week", "value": c["also_this_week"]}] if c.get("also_this_week") else []


def _people(rows: List[Dict[str, Any]], fmt) -> str:
    return "; ".join(fmt(r) for r in rows[:8]) + (f" (+{len(rows) - 8} more)" if len(rows) > 8 else "")


def _render_patterns(template: str, c: Dict[str, Any], first: str, name: Any, emp: Any):
    """Phase 1-3 scenarios (Document 1 section 6)."""
    who = f"{name} ({emp})" if emp else str(name)

    if template == "att03_pattern":
        days = ", ".join(f"{_t(d.get('date'))} (+{d.get('minutes_late')}m)" for d in c.get("late_days", []))
        return ("info", f"{name} has been late {c.get('count')} times in {c.get('window_days')} days",
                f"{name} checked in after the grace period {c.get('count')} times in the last {c.get('window_days')} days "
                f"(about {c.get('avg_minutes_late')} min late on average). This is a pattern summary, sent once a week "
                f"instead of daily reminders - a quiet conversation may help more than another alert.",
                [{"label": "Employee", "value": who}, {"label": "Late days", "value": days or "-"}] + _also(c))

    if template == "att04_anomaly":
        return ("warning", f"{c.get('missing')} of {c.get('expected')} in your team have not checked in",
                f"Almost nobody in {c.get('manager_name') or 'your'} team has a check-in today. When a whole team is "
                f"missing at once it is usually a device, network or data problem rather than absence - please check "
                f"before anyone is chased.",
                [{"label": "Missing", "value": ", ".join(c.get("member_names") or [])},
                 {"label": "Expected by now", "value": str(c.get("expected"))}])

    if template == "faceauth01_employee":
        return ("info", "Face verification is not going through",
                f"Hi {first}, your face re-verification is {c.get('level') or 'overdue'}. This usually means lighting "
                f"or the camera, not anything you did - your attendance is not affected. Try again in good light, or use "
                f"the fallback check-in option if it keeps failing.",
                [{"label": "Last verified", "value": _t(c.get("last_verified_at"))}])

    if template == "faceauth01_manager":
        return ("info", f"{name} keeps failing face verification",
                f"{name} ({emp}) is checked in but face re-verification has been failing for a while. It is likely a "
                f"device or lighting problem; they were already told to use the fallback.",
                [{"label": "Employee", "value": who}, {"label": "State", "value": c.get("level") or "-"},
                 {"label": "Last verified", "value": _t(c.get("last_verified_at"))}])

    if template == "prm02_pattern":
        dates = ", ".join(_t(o.get("date")) for o in c.get("overruns", [])[-6:])
        return ("warning" if c.get("recurring") else "info",
                f"{name}: {c.get('count')} permission overruns in {c.get('window_days')} days"
                + (" - again" if c.get("recurring") else ""),
                f"{name} did not return on time after a permission {c.get('count')} times in the last "
                f"{c.get('window_days')} days ({c.get('permissions_taken')} permissions taken). A coaching conversation "
                f"is suggested" + (", and this recurred after an earlier prompt." if c.get("recurring") else "."),
                [{"label": "Employee", "value": who}, {"label": "Overrun dates", "value": dates or "-"}] + _also(c))

    if template == "compoff01_employee":
        return ("info", f"Your comp-off expires in {c.get('days_left')} day(s)",
                f"Hi {first}, the comp-off you earned for working on {_t(c.get('earned_on'))} expires on "
                f"{_t(c.get('expires_on'))}. Apply for it before then so you don't lose it.",
                [{"label": "Earned for", "value": _t(c.get("earned_on"))}, {"label": "Expires", "value": _t(c.get("expires_on"))},
                 {"label": "Comp-off balance", "value": str(c.get("balance"))}])

    if template == "compoff01_manager":
        return ("info", f"{name}'s comp-off expires soon",
                f"{name} has comp-off expiring on {_t(c.get('expires_on'))} that hasn't been used. They have been told; "
                f"this is so you can plan for it.",
                [{"label": "Employee", "value": who}, {"label": "Expires", "value": _t(c.get("expires_on"))}])

    if template == "lev02_capacity":
        ppl = _people(c.get("people", []), lambda p: f"{p.get('name')} ({', '.join(_t(d) for d in p.get('dates', []))})")
        return ("info", f"{len(c.get('people', []))} people on leave in the week of {_t(c.get('week_start'))}",
                f"Several people in your team have approved leave in the same week. Worth checking cover for that week.",
                [{"label": "On leave", "value": ppl}])

    if template == "lev03_shortfall":
        return ("warning", f"{name}'s pending leave exceeds their balance",
                f"Approving {name}'s {c.get('leave_type') or 'leave'} request ({c.get('requested')} day(s)) would take "
                f"their {str(c.get('balance_field')).upper()} balance from {c.get('balance')} to {c.get('after')}. "
                f"You may want to approve part of it, or as unpaid leave.",
                [{"label": "Employee", "value": who}, {"label": "Dates", "value": f"{_t(c.get('start_date'))} → {_t(c.get('end_date'))}"},
                 {"label": "Balance after approval", "value": str(c.get("after"))}] + _also(c))

    if template == "lev04_policy":
        return ("info", f"Leave rejected {c.get('count')} times for {name} in {c.get('quarter')}",
                f"{name}'s leave was rejected {c.get('count')} times this quarter. This is raised as a question about "
                f"the leave policy or its approval rules, not about the employee.",
                [{"label": "Employee", "value": who},
                 {"label": "Rejected", "value": ", ".join(f"{l.get('leave_type')} {_t(l.get('start_date'))}" for l in c.get("leaves", []))}])

    if template == "ts05_rollup":
        ppl = _people(c.get("members", []), lambda m: f"{m.get('name')} ({m.get('hours')}h)")
        return ("warning" if c.get("cutoff") else "info",
                f"{len(c.get('members', []))} timesheet(s) missing for the week of {_t(c.get('week_start'))}"
                + (" - payroll cutoff" if c.get("cutoff") else ""),
                "One summary instead of a ping per person: these people have not logged hours this week."
                + (" They were still missing at the payroll cutoff." if c.get("cutoff") else ""),
                [{"label": "Not logged", "value": ppl}])

    if template == "ts06_mismatch":
        ppl = _people(c.get("members", []), lambda m: f"{m.get('name')}: attended {m.get('attended_hours')}h, logged {m.get('logged_hours')}h")
        return ("info", f"Logged hours don't match attendance for {_t(c.get('day'))}",
                "These people's logged hours differ from their attended hours by a lot. It may be a missed timesheet "
                "entry or a wrong check-out.", [{"label": "Mismatches", "value": ppl}])

    if template == "prj01_risk":
        tasks = _people(c.get("overdue_tasks", []), lambda t: f"{t.get('name')} (due {_t(t.get('due_date'))})")
        copy = "[Admin copy] " if c.get("admin_copy") else ""
        note = ("Admin copy: you are receiving this because of your admin role, not because it is yours. "
                f"Owner: {c.get('manager_name') or c.get('manager_id') or 'the project manager'}. ") if c.get("admin_copy") else ""
        return ("critical" if c.get("at_risk") else "warning",
                f"{copy}{c.get('project_name')}: {c.get('overdue')} overdue task(s) before the {_t(c.get('end_date'))} end date",
                f"{note}{c.get('open_tasks')} task(s) are still open with {c.get('weeks_left')} week(s) left; recent pace is "
                f"{c.get('velocity_per_week')} closed per week."
                + (" At that pace the end date is at risk." if c.get("at_risk") else ""),
                [{"label": "Overdue", "value": tasks}, {"label": "End date", "value": _t(c.get("end_date"))}])

    if template == "prj02_concentration":
        return ("info", f"{name} holds {c.get('share_pct')}% of {c.get('project_name')}'s open tasks",
                f"{c.get('held')} of {c.get('open_tasks')} open tasks on {c.get('project_name')} are assigned to {name}. "
                f"That is an overload and bus-factor risk.",
                [{"label": "Employee", "value": who}, {"label": "Project", "value": str(c.get("project_name"))}])

    if template == "prj03_churn":
        return ("info", f"Task reassigned {c.get('reassignments')} times: {c.get('name')}",
                f"“{c.get('name')}” on {c.get('project_name') or c.get('project_id')} has changed hands "
                f"{c.get('reassignments')} times and is still open. It may need clearer ownership or scope.",
                [{"label": "Task", "value": str(c.get("task_id"))}, {"label": "Now with", "value": str(c.get("assignee_id"))}])

    if template == "emp01_orphaned":
        ppl = _people(c.get("people", []), lambda p: f"{p.get('name')} - {p.get('why')}")
        return ("warning", f"{len(c.get('people', []))} employee(s) have no reachable manager",
                "Their reporting manager is inactive, missing or on leave, so agent escalations for them fall back to "
                "admins. Please assign a manager or a temporary delegate.", [{"label": "Affected", "value": ppl}])

    if template == "emp02_new_hire":
        return ("warning", f"New hire {name} has no manager yet",
                f"{name} joined on {_t(c.get('joined'))} ({c.get('days_since_joining')} days ago) and still has no reporting "
                f"manager, so nobody will be told if they need help.", [{"label": "Employee", "value": who}])

    if template == "emp03_level":
        return ("info", f"Access level review: {name}",
                f"{name} is {c.get('level')} but has {len(c.get('direct_reports', []))} direct report(s). Their access "
                f"level may need updating.", [{"label": "Employee", "value": who},
                                              {"label": "Direct reports", "value": ", ".join(c.get("direct_reports", []))}])

    if template == "asset01_leaver":
        return ("warning", f"Asset still assigned: {c.get('name')}",
                f"{c.get('name')} ({c.get('asset_id')}) is still assigned to {c.get('owner_name')}, whose {c.get('why')}. "
                f"Please arrange its return or reassignment.",
                [{"label": "Asset", "value": f"{c.get('name')} ({c.get('category')})"}, {"label": "Assigned since", "value": _t(c.get("assigned_on"))}])

    if template == "onb01_overdue":
        return ("warning", f"Onboarding overdue: {c.get('name')}",
                f"{c.get('name')} joined on {_t(c.get('doj'))} ({c.get('days_since_joining')} days ago) and these items "
                f"are still open: {', '.join(c.get('open_items', []))}.",
                [{"label": "Department", "value": str(c.get("department") or "-")}, {"label": "Step", "value": str(c.get("progress_step") or "-")}])

    if template == "pol01_conflict":
        return ("warning", f"Rule conflict for {name}: {' vs '.join(c.get('scenarios', []))}",
                f"{c.get('reason')}. The agents will not pick a side - please decide which rule should win here.",
                [{"label": "Employee", "value": who}, {"label": "Rule", "value": str(c.get("rule_id"))},
                 {"label": "Cases", "value": ", ".join(c.get("workflows", []))}])

    if template == "pol02_promote":
        e = c.get("effect") or {}
        w, wo = e.get("with_exception") or {}, e.get("without_exception") or {}
        rec = lambda m: f", {m['recurrence_pct']}% recurred" if m.get("recurrence_pct") is not None else ""
        return ("info", f"Exception used {c.get('uses')} times - make it a rule?",
                f"The exception “{c.get('reason_code')}” on {c.get('scenario_id')} was granted {c.get('uses')} times "
                f"recently, and those cases turned out better than the ones without it. It may belong in the "
                f"rulebook instead of being granted by hand.",
                [{"label": "Scenario", "value": str(c.get("scenario_id"))}, {"label": "Reason", "value": str(c.get("reason_code"))},
                 {"label": "With the exception", "value": f"{w.get('escalation_pct')}% needed a manager{rec(w)} ({w.get('cases', 0)} cases)"},
                 {"label": "Without it", "value": f"{wo.get('escalation_pct')}% needed a manager{rec(wo)} ({wo.get('cases', 0)} cases)"}])

    if template == "anl02_trends":
        t = c.get("trends") or {}
        cur, prev = t.get("this_week") or {}, t.get("last_week") or {}
        rates = "; ".join(f"{sid}: {m.get('resolved_without_escalation_pct')}% clean"
                          for sid, m in (t.get("outcomes") or {}).items() if m.get("cases"))
        return ("info", f"Weekly trends to {_t(t.get('week_ending'))}",
                f"{cur.get('cases', 0)} case(s) this week vs {prev.get('cases', 0)} last week; "
                f"{cur.get('escalations', 0)} escalation(s) vs {prev.get('escalations', 0)}.",
                [{"label": "Change", "value": f"{t.get('change_pct')}%" if t.get("change_pct") is not None else "-"},
                 {"label": "People with a late pattern", "value": str(t.get("people_with_late_pattern", 0))},
                 {"label": "Resolved without escalation", "value": rates or "-"}])

    if template == "anl03_health":
        h = c.get("health") or {}
        ch, ts, oc = h.get("chains") or {}, h.get("timesheets") or {}, h.get("outcomes") or {}
        pct = lambda v: f"{v}%" if v is not None else "-"
        facts = [{"label": "Reachable manager", "value": f"{ch.get('resolvable_pct')}% ({ch.get('unresolvable')} without)"},
                 {"label": "Timesheets on time", "value": f"{ts.get('on_time_pct')}% ({ts.get('missing')} missing)"}]
        if oc.get("cases"):
            facts += [{"label": "Cases resolved without escalation (4 weeks)",
                       "value": f"{pct(oc.get('resolved_without_escalation_pct'))} of {oc['cases']}"},
                      {"label": "Median time to resolution",
                       "value": f"{oc['median_minutes']} min" if oc.get("median_minutes") is not None else "-"},
                      {"label": "Recurred within the window", "value": pct(oc.get("recurrence_pct"))}]
        return ("info", "Org health this week",
                f"{ch.get('resolvable_pct')}% of employees have a reachable manager; {ts.get('on_time_pct')}% logged "
                f"their timesheet last week.", facts)
    return None


SEVERITY_COLORS = {"info": "#4f46e5", "warning": "#d97706", "critical": "#dc2626", "success": "#059669"}


def email_html(title: str, body: str, facts: Facts, severity: str, portal_url: str, drill: bool = False) -> str:
    color = SEVERITY_COLORS.get(severity, "#4f46e5")
    rows = "".join(
        f'<tr><td style="padding:8px 0;color:#64748b;font-size:13px;width:42%;vertical-align:top">{html.escape(f["label"])}</td>'
        f'<td style="padding:8px 0;color:#0f172a;font-size:13px;font-weight:600">{html.escape(str(f["value"]))}</td></tr>'
        for f in facts)
    drill_banner = ('<div style="background:#fef3c7;color:#92400e;font-size:12px;padding:8px 14px;border-radius:8px;'
                    'margin-bottom:16px">Drill — this is a preview sent only to you. No employee was contacted.</div>') if drill else ""
    return f"""<!doctype html><html><body style="margin:0;padding:0;background:#f1f5f9;font-family:Inter,Segoe UI,Arial,sans-serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f9;padding:32px 12px"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 8px 24px rgba(15,23,42,.08)">
<tr><td style="background:linear-gradient(135deg,#312e81,#4f46e5);padding:20px 28px">
<div style="color:#c7d2fe;font-size:11px;letter-spacing:.12em;text-transform:uppercase">OfficeHub360 · VTAB Agents</div>
<div style="color:#ffffff;font-size:15px;font-weight:600;margin-top:4px">Automated workplace assistant</div></td></tr>
<tr><td style="height:4px;background:{color}"></td></tr>
<tr><td style="padding:28px">{drill_banner}
<h1 style="margin:0 0 12px;font-size:20px;line-height:1.3;color:#0f172a">{html.escape(title)}</h1>
<p style="margin:0 0 20px;font-size:14px;line-height:1.6;color:#334155">{html.escape(body)}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;margin-bottom:24px">{rows}</table>
<a href="{html.escape(portal_url)}" style="display:inline-block;background:{color};color:#ffffff;text-decoration:none;font-size:14px;font-weight:600;padding:11px 22px;border-radius:10px">Open OfficeHub360</a>
</td></tr>
<tr><td style="padding:16px 28px;background:#f8fafc;color:#94a3b8;font-size:11px;line-height:1.5">
Sent by the OfficeHub360 agent layer. The agents only read your HR data and never change it. Reply to your manager or HR if something looks wrong.</td></tr>
</table></td></tr></table></body></html>"""
