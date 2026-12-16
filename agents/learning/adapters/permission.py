"""Permission and comp-off (plan section 8.5)."""
from . import original, personal, register, rollup, team_case

register([
    original("PRM-01", "permission", "not_back_from_permission", {
        "RESOLVED": ("fixed_by_user", "returned"), "MANAGER_INFORMED": ("escalated", None)},
        fix_types={"returned": "checking back in"}, link="#/attendance-my", link_label="Open my attendance"),
    original("PRM-02", "permission", "permission_overrun_pattern", {
        "COACHING_REQUESTED": ("unknown", None), "ESCALATED_RECURRING": ("escalated", None)}, personal=False),
    personal("M3", "permission", "makeup_not_done", fix_types={"marked_made_up": "making up the time"},
             definitive_fix=True, fix_window=5, recheck_minutes=240, link="#/permission", link_label="Open permission"),
    personal("A8", "permission", "day_off_not_claimed", fix_types={"claim_raised": "raising a comp-off claim"},
             definitive_fix=True, fix_window=5, recheck_minutes=240, link="#/compoff", link_label="Claim comp-off"),
    team_case("O2", "permission", "compoff_without_attendance", fix_types={"decided": "deciding the claim"},
              definitive_fix=True),
    rollup("O4", "permission", "compoff_not_credited", fix_types={"credited": "crediting the balance"}),
    rollup("O5", "permission", "holidays_not_entered", fix_types={"holidays_added": "entering the holidays"}),
    # M5 is a notice that permission was raised for someone else: nothing to fix. Unverified.
    personal("M5", "permission", "permission_for_others", verify="none", learnable=["retire"]),
    original("COMPOFF-01", "permission", "compoff_expiring", {"NOTIFIED": ("unknown", None)}),
])
