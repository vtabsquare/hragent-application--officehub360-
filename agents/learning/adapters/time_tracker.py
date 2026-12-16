"""Time tracker and timesheets: the flagship module (plan section 8.1)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Optional

from . import asked, original, personal, register, team_case

LINK, LINK_LABEL = "#/time-my-timesheet", "Open my timesheet"


# ------------------------------------------------------------ H13 snapshot
def _entries(env, emp: str, days) -> Dict[str, Any]:
    """IDs and hours of this person's timesheet rows around the flagged days (never task text)."""
    if not days:
        return {"days": [], "entries": {}}
    ds = sorted(date.fromisoformat(str(d)[:10]) for d in days)
    rows = [r for r in env.repo.timesheets(ds[0] - timedelta(days=7), ds[-1] + timedelta(days=7))
            if r["employee_id"] == emp]
    entries: Dict[str, Any] = {}
    seen: Dict[str, int] = {}
    for r in rows:
        rid = r.get("entry_id")
        if not rid:  # no row id from the source: fall back to task + date + position
            base = f"{r.get('task_id')}|{r['date']}"
            seen[base] = seen.get(base, 0) + 1
            rid = f"{base}|{seen[base]}"
        entries[str(rid)] = [r["date"].isoformat(), round(float(r["hours"] or 0), 2)]
    return {"days": [d.isoformat() for d in ds], "entries": entries}


def h13_snapshot(env, case) -> Dict[str, Any]:
    ctx = case.get("context") or {}
    return _entries(env, case.get("employee_id"), ctx.get("over_days") or [])


def h13_classify(before: Dict[str, Any], after: Dict[str, Any], response: Optional[str]) -> Optional[str]:
    """Compare IDs and numbers before and after: which change brought the days back inside the shift."""
    b, a = (before or {}).get("entries") or {}, (after or {}).get("entries") or {}
    days = set((before or {}).get("days") or [])
    score = {"moved_to_right_day": 0.0, "timer_trimmed": 0.0, "duplicate_removed": 0.0}
    for rid, (d, h) in b.items():
        if d not in days:
            continue
        if rid not in a:
            score["duplicate_removed"] += h
        elif a[rid][0] != d:
            score["moved_to_right_day"] += h
        elif a[rid][1] < h - 0.01:
            score["timer_trimmed"] += h - a[rid][1]
    best = max(score, key=score.get)
    if score[best] > 0:
        return best
    if response == "approved_overtime":
        return "approved_overtime"
    return None


def k15_classify(before, after, response) -> Optional[str]:
    return "timer_stopped"


FIX_WORDS = {"timer_trimmed": "trimming a long timer", "duplicate_removed": "removing a duplicate entry",
             "moved_to_right_day": "moving hours to the right day", "approved_overtime": "confirming approved overtime"}
CAUSE_WORDS = {"timer_trimmed": "a timer was left running", "duplicate_removed": "an entry was logged twice",
               "moved_to_right_day": "hours were logged on the wrong day"}

register([
    personal("H13", "time_tracker", "logged_over_shift", assists=["review_entries_A", "review_entries_B"],
             fix_types=FIX_WORDS, likely_cause_text=CAUSE_WORDS, snapshot=h13_snapshot, classify=h13_classify,
             fix_window=3, recheck_minutes=60, escalate_to="first_line", family="time_logged_wrong",
             extra_buttons=[("approved_overtime", "It is correct, approved overtime")],
             learnable=["assist", "timing", "escalation_wait", "threshold", "prevention", "retire"],
             threshold={"param": "tolerance_hours", "feature": "excess_hours", "lower": 0.25, "upper": 3.0,
                        "step": 0.25},
             # prevention (warn before it happens) needs a precursor that exists in Supabase data. The only one,
             # a timer left running past shift end (K15), has no data there, so none is declared. Add one here the
             # day a check can see it.
             link=LINK, link_label=LINK_LABEL),
    personal("K15", "time_tracker", "timer_past_shift_end", assists=["stop_timer_A"],
             fix_types={"timer_stopped": "stopping the timer"}, classify=k15_classify,
             fix_window=1, recheck_minutes=15, family="time_logged_wrong",
             learnable=["timing", "retire"], link="#/time-my-tasks", link_label="Open my tasks"),
    team_case("H6", "time_tracker", "implausible_hours", fix_types=FIX_WORDS, snapshot=h13_snapshot,
              classify=h13_classify, family="time_logged_wrong", link="#/time-team-timesheet",
              link_label="Open team timesheet"),
    asked("H3", "time_tracker", "under_logged", family="time_logged_wrong", link=LINK, link_label=LINK_LABEL,
          learnable=["timing", "threshold", "retire"],
          threshold={"param": "min_gap_hours", "feature": "gap_hours", "lower": 1.0, "upper": 5.0, "step": 0.5,
                     "false_reasons": ["meeting", "support", "training", "break"],
                     "true_reasons": ["forgot", "waiting"]}),
    team_case("H4", "time_tracker", "under_logged_pattern", family="time_logged_wrong"),
    team_case("H7", "time_tracker", "copied_hours", family="time_logged_wrong", definitive_fix=True,
              fix_types={"data_corrected": "changing the copied entries"}),
    personal("H8", "time_tracker", "hours_on_leave", family="time_logged_wrong", definitive_fix=True,
             fix_types={"data_corrected": "correcting the entry or the leave"}, link=LINK, link_label=LINK_LABEL),
    personal("K8", "time_tracker", "task_done_no_time", fix_types={"data_corrected": "adding the time"},
             definitive_fix=True, fix_window=2, link=LINK, link_label=LINK_LABEL),
    original("TS-05", "time_tracker", "timesheet_not_submitted", {
        "SUBMITTED": ("fixed_by_other", "submitted"), "ESCALATED": ("escalated", None)},
        personal=False, fix_types={"submitted": "submitting the timesheet"}),
    original("TS-06", "time_tracker", "hours_mismatch", {}, personal=False),
])
