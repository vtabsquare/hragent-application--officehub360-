"""Leave (plan section 8.4)."""
from . import asked, original, personal, register, rollup, team_case

register([
    original("LEV-01", "leave", "leave_pending_near_start", {
        "RESOLVED": ("fixed_by_other", "decided"), "DECIDED": ("fixed_by_other", "decided"),
        "ESCALATED": ("escalated", None)}, personal=False, fix_types={"decided": "deciding the request"},
        link="#/leave-team", link_label="Open team leave"),
    original("LEV-02", "leave", "team_leave_overlap", {}, personal=False),
    original("LEV-03", "leave", "leave_over_balance", {}, personal=False),
    asked("V6", "leave", "deadlines_during_leave", link="#/time-my-tasks", link_label="Open my tasks"),
    personal("V8", "leave", "unused_balance", fix_types={"leave_applied": "applying for leave"}, fix_window=10,
             recheck_minutes=720, link="#/leave-my", link_label="Open my leave"),
    team_case("V5", "leave", "overlapping_requests", fix_types={"request_cancelled": "cancelling one request"}),
    rollup("V13", "leave", "no_leave_allocation"),
])
