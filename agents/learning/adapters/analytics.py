"""Management analytics and system (plan section 8.8): digests learn which ones get opened."""
from . import digest, register, rollup, team_case

register([
    digest("EOD-01", "analytics", "daily_digest"),
    digest("ANL-02", "analytics", "weekly_trends_digest"),
    digest("ANL-03", "analytics", "org_health_digest"),
    # thin staffing is a condition that can end (people back, work moved): checked again on the same day's data
    team_case("D4", "analytics", "thin_staffing", fix_window=1, recheck_minutes=240),
    # open sessions close by themselves, so nothing says someone fixed them
    rollup("G3", "analytics", "sessions_left_open", fix_window=1, recheck_minutes=240, definitive_fix=False),
])
