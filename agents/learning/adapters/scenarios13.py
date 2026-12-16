"""Adapters for the checks added by the 11 plan (doc 12) and Z3 (13 plan, section 6.3).

Reconciled with the code, not only with the hand-made tables in the 13 plan:

  * a check that asks a question (A7, K9, S7, I2) records the chosen reason (verify "answer"), so I2 is
    "asked" here, not "rollup" as the plan's table says;
  * "rollup" is used only where the check really lists items (_rollup); a check that raises one case per
    project or person is a "team_case" or "personal" case;
  * a fix type is named only from evidence (13 plan, section 6.2): rows compared before and after
    (snapshot + classify), the person's own answer, or a check whose own condition IS the fix
    (definitive_fix). Checks whose items simply age out of their look-back window (A15, L1, L2, L3, F3, P16,
    C6) never name a fix: their disappearance is not evidence, so the fix stays "unknown";
  * summaries, drafts and sensitive checks learn only whether their notice is useful (verify "none");
    the reason is in `no_learning`.

Snapshots hold record ids, codes and numbers only (never names or text).
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, Optional

from . import asked, digest, personal, register, rollup, team_case


def _key(case: Dict[str, Any]) -> str:
    return str(case.get("key") or (case.get("context") or {}).get("case_key") or "")


# ------------------------------------------------------------------ T1, T2
def t1_snapshot(env, case) -> Dict[str, Any]:
    pid = _key(case)
    proj = next((p for p in env.projects() if p["project_id"] == pid), {})
    return {"project_status": str(proj.get("status") or "").lower(),
            "open_tasks": sorted(t["task_id"] for t in env.open_tasks() if t["project_id"] == pid and t["task_id"])}


def t1_classify(before, after, response) -> Optional[str]:
    from ...scenarios.extended import CLOSED_PROJECT

    if not before or not after:
        return None
    if before.get("project_status") in CLOSED_PROJECT and after.get("project_status") not in CLOSED_PROJECT:
        return "project_reopened"
    if set(before.get("open_tasks") or []) - set(after.get("open_tasks") or []):
        return "tasks_closed"
    return None


def t2_snapshot(env, case) -> Dict[str, Any]:
    pid = _key(case).split(":")[0]
    team = sorted(env.contributors().get(pid, set()))
    tasks = {t["task_id"]: sorted(t["assignee_ids"]) for t in env.open_tasks() if t["project_id"] == pid and t["task_id"]}
    return {"team": team, "tasks": tasks}


def t2_classify(before, after, response) -> Optional[str]:
    if not before or not after:
        return None
    team_b, team_a = set(before.get("team") or []), set(after.get("team") or [])
    outside = {e for ids in (before.get("tasks") or {}).values() for e in ids if e not in team_b}
    if outside & (team_a - team_b):
        return "contributor_added"
    for tid, ids in (before.get("tasks") or {}).items():
        if set(ids) & outside and tid in (after.get("tasks") or {}) and after["tasks"][tid] != ids:
            return "assignee_changed"
    return None


# ----------------------------------------------------------------------- C1
def c1_snapshot(env, case) -> Dict[str, Any]:
    from ...scenarios.coverage import _cost

    pid = _key(case).split(":")[0]
    proj = next((p for p in env.projects() if p["project_id"] == pid), {})
    rates = {(c["project_id"], c["employee_id"]): c["rate"] for c in env.repo.contributors() if c["rate"] > 0}
    return {"estimate": float(proj.get("estimate") or 0), "cost": round(_cost(env, pid, rates), 2)}


def c1_classify(before, after, response) -> Optional[str]:
    if not before or not after:
        return None
    if after.get("estimate", 0) > before.get("estimate", 0) + 0.01:
        return "estimate_updated"
    if after.get("cost", 0) < before.get("cost", 0) - 0.01:
        return "hours_corrected"
    return None


# ----------------------------------------------------------------------- M6
def m6_snapshot(env, case) -> Dict[str, Any]:
    code = _key(case).split(":", 1)[-1]
    emp = case.get("employee_id")
    perm = next((p for p in env.repo.all_permissions() if p["code"] == code), None)
    on_leave = bool(perm and emp in env.on_leave(perm["date"], full_day_only=True))
    return {"permission": (perm or {}).get("status") or "missing", "full_leave": on_leave}


def m6_classify(before, after, response) -> Optional[str]:
    if not before or not after:
        return None
    if before.get("permission") not in ("rejected", "cancelled", "missing") and \
            after.get("permission") in ("rejected", "cancelled", "missing"):
        return "permission_cancelled"
    if before.get("full_leave") and not after.get("full_leave"):
        return "leave_changed"
    return None


# ----------------------------------------------------------------------- S2
def s2_snapshot(env, case) -> Dict[str, Any]:
    s = env.book.for_employee(case.get("employee_id"))
    return {"shift": f"{s.shift_start}-{s.shift_end}"}


def s2_classify(before, after, response) -> Optional[str]:
    if before and after and before.get("shift") != after.get("shift"):
        return "shift_adjusted"
    return None


# ----------------------------------------------------------------------- S4
def s4_snapshot(env, case) -> Dict[str, Any]:
    ahead = 7
    leaves = {str(x["leave_id"]): [x["start_date"].isoformat(), x["end_date"].isoformat(), x["status"]]
              for x in env.repo.leaves_overlapping(env.day, env.day + timedelta(days=ahead))
              if x.get("leave_id") and x["employee_id"] in env.active}
    shifts = {e: f"{env.book.for_employee(e).shift_start}-{env.book.for_employee(e).shift_end}" for e in sorted(env.active)}
    return {"leaves": leaves, "shifts": shifts}


def s4_classify(before, after, response) -> Optional[str]:
    if not before or not after:
        return None
    lb, la = before.get("leaves") or {}, after.get("leaves") or {}
    if any(k not in la or la[k] != v for k, v in lb.items() if v[2] == "approved"):
        return "leave_moved"
    if (before.get("shifts") or {}) != (after.get("shifts") or {}):
        return "shift_covered"
    return None


# ----------------------------------------------------------------------- O1
def o1_snapshot(env, case) -> Dict[str, Any]:
    emp = case.get("employee_id")
    bal = next((b for b in env.repo.balances() if b["employee_id"] == emp), {})
    return {"compoff": float(bal.get("compoff") or 0)}


def o1_classify(before, after, response) -> Optional[str]:
    if before and after and after.get("compoff", 0) < before.get("compoff", 0) - 0.01:
        return "compoff_used"
    return None


# ----------------------------------------------------------------------- H11
def h11_snapshot(env, case) -> Dict[str, Any]:
    emp = case.get("employee_id")
    start = env.day - timedelta(days=7)
    logged = env.logged(start, env.day)
    return {"hours": round(sum(h for (e, _d), h in logged.items() if e == emp), 2)}


def h11_classify(before, after, response) -> Optional[str]:
    if before and after and after.get("hours", 0) > before.get("hours", 0) + 0.01:
        return "entries_added"
    return None


# ------------------------------------------------------------------- I1, I3
def intern_snapshot(env, case) -> Dict[str, Any]:
    from ...scenarios.coverage import _interns

    emp = case.get("employee_id")
    rec = next((r for r in _interns(env) if r["employee_id"] == emp), None)
    if not rec:
        return {"record": None}
    phases = {ph["name"]: [str(ph.get("start") or ""), str(ph.get("end") or ""), float(ph.get("salary") or 0)]
              for ph in rec.get("phases") or []}
    return {"record": phases}


def intern_classify(before, after, response) -> Optional[str]:
    if before and after and before.get("record") != after.get("record"):
        return "intern_record_updated"
    return None


# ------------------------------------------------------------------- wording
ATT, TASKS, TS, PROJ = "#/attendance-my", "#/time-my-tasks", "#/time-my-timesheet", "#/time-projects"
SUMMARY = "A summary or prepared draft: nothing in the records can show it was acted on, so only its usefulness is learned"
PRIVACY = "Sensitive (security or location): only whether the notice was opened is recorded, never an outcome"
NO_FIELD = "The application stores no field that would show the fix (no stand-in field), so only usefulness is learned"
EXPIRES = "The case ends when its look-back window passes, whatever anyone does, so its disappearance is not evidence"

ADAPTERS = [
    # ------------------------------------------------ attendance and shifts
    asked("A7", "attendance", "auto_checkout_time", fix_window=3, link=ATT, link_label="Open my attendance"),
    digest("A10", "attendance", "checkin_far_from_usual", no_learning=PRIVACY),
    personal("A13", "attendance", "attendance_month_not_submitted", fix_types={"month_submitted": "submitting the month"},
             definitive_fix=True, fix_window=3, recheck_minutes=240, family="approvals_waiting",
             learnable=["assist", "timing", "escalation_wait", "retire"], link=ATT, link_label="Open my attendance"),
    rollup("A13B", "attendance", "attendance_report_waiting", fix_types={"report_decided": "deciding the report"},
           fix_window=3, family="approvals_waiting", learnable=["timing", "escalation_wait", "retire"]),
    rollup("A15", "attendance", "frequent_manual_edits", fix_types={"data_corrected": "correcting at the source"},
           definitive_fix=False, learnable=["retire"]),
    team_case("S2", "attendance", "arrival_offset", fix_types={"shift_adjusted": "updating the shift setting"},
              snapshot=s2_snapshot, classify=s2_classify, fix_window=5, recheck_minutes=720,
              learnable=["threshold", "retire"],
              threshold={"param": "min_minutes", "feature": "median_minutes", "lower": 15, "upper": 90, "step": 5}),
    rollup("S4", "attendance", "shift_understaffed",
           fix_types={"leave_moved": "moving a leave", "shift_covered": "covering the shift"},
           snapshot=s4_snapshot, classify=s4_classify, definitive_fix=False, fix_window=3, family="leave_planning",
           learnable=["timing", "retire"]),
    # ------------------------------------------------ time tracker and tasks
    digest("K7", "time_tracker", "named_as_blocker", personal=True, no_learning=EXPIRES),
    asked("K9", "time_tracker", "time_after_done", family="time_logged_wrong", link=TS, link_label="Open my timesheet"),
    digest("K13", "time_tracker", "morning_plan", personal=True, no_learning=SUMMARY),
    digest("K14", "time_tracker", "daily_status_draft", personal=True, no_learning=SUMMARY),
    team_case("H9", "time_tracker", "timesheet_waiting", fix_types={"timesheet_decided": "deciding the timesheet"},
              definitive_fix=True, fix_window=3, recheck_minutes=120, family="approvals_waiting",
              link="#/time-team-timesheet", link_label="Open team timesheet"),
    personal("H10", "time_tracker", "timesheet_rejected_not_resubmitted",
             fix_types={"resubmitted": "resubmitting the timesheet"}, definitive_fix=True, fix_window=3,
             recheck_minutes=240, learnable=["assist", "timing", "retire"], link=TS, link_label="Open my timesheet"),
    personal("H11", "time_tracker", "timer_longer_than_logged", fix_types={"entries_added": "adding the missing entries"},
             snapshot=h11_snapshot, classify=h11_classify, definitive_fix=True, fix_window=2, recheck_minutes=240,
             family="time_logged_wrong", learnable=["assist", "timing", "retire"], link=TS, link_label="Open my timesheet"),
    digest("H12", "time_tracker", "team_week_summary", no_learning=SUMMARY),
    # ------------------------------------------------ projects and clients
    team_case("P7", "projects", "phase_stuck", fix_types={"phase_advanced": "moving the phase on"}, definitive_fix=True,
              fix_window=5, recheck_minutes=720, learnable=["timing", "retire"], link=PROJ, link_label="Open projects"),
    team_case("P8", "projects", "phase_out_of_order", fix_types={"phase_corrected": "correcting the phases"},
              definitive_fix=True, fix_window=3, recheck_minutes=720, learnable=["retire"], link=PROJ,
              link_label="Open projects"),
    digest("P13", "projects", "who_can_take", no_learning=SUMMARY),
    digest("P15", "projects", "task_list_draft", no_learning=SUMMARY),
    team_case("P16", "projects", "end_date_moved", fix_types={"date_confirmed": "confirming the end date"},
              fix_window=5, recheck_minutes=720, learnable=["retire"], link=PROJ, link_label="Open projects"),
    team_case("T1", "projects", "tasks_under_closed_project",
              fix_types={"tasks_closed": "closing the tasks", "project_reopened": "reopening the project"},
              snapshot=t1_snapshot, classify=t1_classify, fix_window=5, recheck_minutes=720, family="records_wrong",
              learnable=["timing", "retire"], link=PROJ, link_label="Open projects"),
    team_case("T2", "projects", "assignee_not_contributor",
              fix_types={"assignee_changed": "reassigning the task", "contributor_added": "adding the contributor"},
              snapshot=t2_snapshot, classify=t2_classify, fix_window=3, recheck_minutes=720, family="records_wrong",
              learnable=["timing", "retire"], link=PROJ, link_label="Open projects"),
    team_case("C1", "projects", "cost_near_estimate",
              fix_types={"estimate_updated": "updating the estimate", "hours_corrected": "correcting the hours"},
              snapshot=c1_snapshot, classify=c1_classify, fix_window=5, recheck_minutes=720,
              learnable=["threshold", "retire"],
              threshold={"param": "share", "feature": "share", "lower": 0.6, "upper": 1.0, "step": 0.05}),
    digest("C5", "projects", "client_month_summary", no_learning=SUMMARY),
    rollup("C6", "projects", "client_over_plan", fix_types={"plan_updated": "updating the plan"}, definitive_fix=False,
           learnable=["retire"]),
    rollup("C7", "projects", "client_missing", fix_types={"client_linked": "linking an existing client"},
           family="records_wrong"),
    # ------------------------------------------------ leave, permission, comp-off, approvals
    digest("V7", "leave", "leave_context_card", no_learning=SUMMARY),
    digest("Q4", "approvals", "request_context_card", no_learning=SUMMARY),
    digest("V9", "leave", "better_leave_dates", personal=True, no_learning=SUMMARY),
    digest("V11", "leave", "welcome_back", personal=True, no_learning=SUMMARY),
    digest("V10", "leave", "short_leave_near_off_days", no_learning="A pattern for HR: acknowledgement only, nothing to fix"),
    team_case("V14", "leave", "leave_reset_not_run", fix_types={"balances_reset": "running the leave reset"},
              definitive_fix=True, fix_window=5, recheck_minutes=720, learnable=["retire"]),
    rollup("L1", "approvals", "approver_not_manager", fix_types={"decision_reviewed": "reviewing the decision"},
           definitive_fix=False, learnable=["retire"]),
    rollup("L2", "leave", "leave_over_holiday", fix_types={"charge_corrected": "correcting the leave charge"},
           definitive_fix=False, learnable=["retire"]),
    team_case("M6", "permission", "permission_on_leave_day",
              fix_types={"permission_cancelled": "cancelling the permission", "leave_changed": "changing the leave"},
              snapshot=m6_snapshot, classify=m6_classify, fix_window=3, recheck_minutes=240, family="leave_planning",
              learnable=["timing", "retire"]),
    personal("O1", "permission", "compoff_expiring_soon", fix_types={"compoff_used": "using the comp-off"},
             snapshot=o1_snapshot, classify=o1_classify, fix_window=5, recheck_minutes=720,
             learnable=["timing", "retire"], link="#/leave-my", link_label="Apply for leave"),
    digest("R3", "approvals", "manager_away_approvals", no_learning=NO_FIELD),
    # ------------------------------------------------ HR, security, governance, analytics
    team_case("F3", "hr_security", "face_verification_missed", fix_types={"verification_done": "completing verification"},
              definitive_fix=False, fix_window=5, recheck_minutes=720, learnable=["timing", "retire"]),
    digest("F7", "hr_security", "unusual_login_hour", no_learning=PRIVACY),
    digest("F8", "hr_security", "mass_forced_signout", no_learning=PRIVACY),
    team_case("G2", "analytics", "backup_problem", fix_types={"backup_ok": "a successful backup"}, definitive_fix=True,
              fix_window=1, recheck_minutes=120, learnable=["escalation_wait", "retire"]),
    digest("G4", "analytics", "bulk_drop", no_learning=PRIVACY),
    digest("G5", "analytics", "sensitive_settings_changed", no_learning=PRIVACY),
    digest("R6", "hr_security", "role_permissions_changed", no_learning=PRIVACY),
    rollup("L3", "attendance", "absent_on_holiday_or_leave", fix_types={"attendance_corrected": "correcting the day"},
           definitive_fix=False, learnable=["retire"]),
    rollup("O7", "permission", "holiday_list_problems", fix_types={"holiday_list_fixed": "fixing the holiday list"},
           family="records_wrong"),
    rollup("E4", "hr_security", "deleted_employee_leftovers", fix_types={"leftovers_cleared": "reassigning the records"},
           family="records_wrong"),
    digest("E5", "hr_security", "work_anniversary", no_learning=SUMMARY),
    team_case("I1", "hr_security", "intern_phase_ending", fix_types={"intern_record_updated": "updating the intern record"},
              snapshot=intern_snapshot, classify=intern_classify, fix_window=5, recheck_minutes=720,
              learnable=["timing", "retire"], link="#/interns", link_label="Open interns"),
    asked("I2", "hr_security", "intern_phase_ended_no_decision", personal=False, link="#/interns", link_label="Open interns"),
    team_case("I3", "hr_security", "intern_salary_missing", fix_types={"intern_record_updated": "entering the salary"},
              snapshot=intern_snapshot, classify=intern_classify, fix_window=5, recheck_minutes=720,
              learnable=["timing", "retire"], link="#/interns", link_label="Open interns"),
    digest("I4", "hr_security", "probation_review_pack", no_learning=SUMMARY),
    rollup("I5", "hr_security", "intern_record_problems", fix_types={"intern_record_updated": "correcting the intern record"},
           family="records_wrong"),
    asked("S7", "hr_security", "asset_confirmation", fix_window=7, link="#/assets", link_label="Open assets"),
    digest("S9", "hr_security", "asset_fault_reported", no_learning=SUMMARY),
    digest("D3", "analytics", "why_changed_weekly", no_learning=SUMMARY),
    digest("D6", "analytics", "ignored_alerts", no_learning=SUMMARY),
    digest("Z3", "analytics", "combined_private_prompt", no_learning=SUMMARY),
]
register(ADAPTERS)
IDS = frozenset(a.scenario_id for a in ADAPTERS)
