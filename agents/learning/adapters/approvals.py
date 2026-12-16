"""Approvals and inbox (plan section 8.6)."""
from . import asked, register, rollup, team_case

register([
    team_case("Q3", "approvals", "request_waiting", fix_types={"decided": "deciding the request"}, fix_window=3,
              definitive_fix=True, recheck_minutes=120, link="#/inbox", link_label="Open inbox"),
    team_case("M4", "approvals", "permission_pending_near_start", fix_types={"decided": "deciding the request"},
              definitive_fix=True, fix_window=0.5, recheck_minutes=15, link="#/inbox", link_label="Open inbox"),
    asked("Q5", "approvals", "rejection_without_reason", personal=False),
    # self-approval: nothing to learn, a governance record only
    rollup("Q6", "approvals", "self_approval", learnable=[]),
])
