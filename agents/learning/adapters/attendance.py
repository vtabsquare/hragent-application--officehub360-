"""Attendance and shifts (plan section 8.2)."""
from . import asked, original, personal, register, rollup, team_case

LINK, LABEL = "#/attendance-my", "Open my attendance"

register([
    original("ATT-01", "attendance", "not_checked_in", {
        "RESOLVED": ("fixed_by_user", "checked_in"), "RESOLVED_LATE": ("fixed_by_user", "checked_in"),
        "EXPLAINED": ("explained", "leave_or_permission"), "UNRESOLVED_AT_SHIFT_END": ("not_fixed", None),
        "ESCALATED": ("escalated", None)},
        fix_types={"checked_in": "checking in", "leave_or_permission": "raising leave or permission"},
        link=LINK, link_label=LABEL),
    original("ATT-02", "attendance", "checkout_missing", {
        "RESOLVED": ("fixed_by_user", "checked_out"), "MANAGER_INFORMED": ("escalated", None)},
        fix_types={"checked_out": "checking out"}, link=LINK, link_label=LABEL),
    asked("A5", "attendance", "late_arrival_reason", link=LINK, link_label=LABEL),
    asked("A6", "attendance", "left_early_reason", link=LINK, link_label=LABEL),
    personal("A11", "attendance", "absent_no_request", fix_types={"request_raised": "raising a leave request"},
             fix_window=3, link="#/leave-my", link_label="Apply for leave"),
    personal("A12", "attendance", "checkout_missing_month_end", fix_types={"data_corrected": "getting the days corrected"},
             definitive_fix=True, fix_window=5, link=LINK, link_label=LABEL),
    personal("A9", "attendance", "present_on_leave", fix_types={"data_corrected": "cancelling the leave or fixing the check-in"},
             link="#/leave-my", link_label="Open my leave"),
    rollup("S1", "attendance", "shift_not_assigned", fix_types={"shift_assigned": "assigning a shift"}),
    # S3 is a notice that a shift changed: nothing in the records can show anyone "fixed" it. Unverified.
    personal("S3", "attendance", "shift_changed", verify="none", learnable=["retire"]),
    # A16: a repeated-long-weeks pattern; checked again on the next days' data, cause not knowable
    team_case("A16", "attendance", "long_weeks", fix_window=7, recheck_minutes=720),
])
