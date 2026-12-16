"""Projects, boards and tasks (plan section 8.3)."""
from . import asked, original, personal, register, rollup, team_case

TASKS, PROJECTS = "#/time-my-tasks", "#/time-projects"

register([
    asked("K6", "projects", "task_overdue", link=TASKS, link_label="Open my tasks",
          learnable=["timing", "retire"]),
    asked("P2", "projects", "project_past_end", link=PROJECTS, link_label="Open projects", personal=False),
    team_case("P4", "projects", "project_likely_late", fix_types={"plan_changed": "changing the plan or the date"},
              fix_window=10, recheck_minutes=720, link=PROJECTS, link_label="Open projects"),
    original("PRJ-01", "projects", "milestone_risk", {"OWNER_INFORMED": ("unknown", None), "ESCALATED": ("escalated", None)},
             personal=False),
    personal("K10", "projects", "task_stuck", fix_types={"status_updated": "updating the status"}, fix_window=5,
             recheck_minutes=240, link=TASKS, link_label="Open my tasks"),
    team_case("P10", "projects", "project_idle", fix_types={"time_logged": "logging time or changing the status"},
              fix_window=7, recheck_minutes=720),
    original("PRJ-02", "projects", "task_concentration", {}, personal=False),
    original("PRJ-03", "projects", "reassignment_churn", {}, personal=False),
    team_case("K12", "projects", "deadline_pileup", fix_types={"dates_moved": "moving some dates"}, fix_window=3),
    team_case("K11", "projects", "tasks_without_dates", fix_types={"dates_added": "adding due dates"}, fix_window=5),
    team_case("P11", "projects", "contributor_unavailable", fix_window=5, recheck_minutes=720),
    team_case("P12", "projects", "outsider_time", fix_types={"data_corrected": "adding contributors or fixing entries"},
              definitive_fix=True),
    # P14 is a weekly status note: nothing to fix, so only whether it was opened. Unverified.
    team_case("P14", "projects", "weekly_status", verify="none", learnable=["retire"]),
    team_case("O6", "projects", "holiday_near_deadline", fix_window=5, recheck_minutes=720),
    team_case("Z1", "projects", "overdue_owner_away", fix_types={"reassigned": "reassigning the work"}, fix_window=2),
    team_case("Z2", "projects", "deadline_team_away", fix_window=3, recheck_minutes=720),
    rollup("P9", "projects", "project_setup_gaps"),
    rollup("C2", "projects", "billing_rate_missing"),
    rollup("C3", "projects", "client_idle"),
    rollup("C4", "projects", "client_record_problems"),
])
