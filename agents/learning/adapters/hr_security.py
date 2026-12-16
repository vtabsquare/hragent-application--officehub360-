"""Hierarchy, roles, assets and security for HR and L3 (plan section 8.7).

Small volumes, so the main learning is priority and retirement, not thresholds.
"""
from . import original, register, rollup

register([
    rollup("R4", "hr_security", "large_span"),
    rollup("R5", "hr_security", "reporting_loop"),
    rollup("R7", "hr_security", "admin_access_review", learnable=["retire"], definitive_fix=False),
    rollup("R9", "hr_security", "no_manager"),
    rollup("S5", "hr_security", "asset_conflicts", fix_types={"register_corrected": "correcting the register"}),
    # failed sign-ins fade with time and an account can be reactivated instead of disabled, so the check
    # disappearing does not say which fix happened: definitive_fix stays False and the fix is "unknown"
    rollup("F4", "hr_security", "failed_signins", fix_types={"account_reset": "unlocking or resetting the account"},
           fix_window=1, recheck_minutes=60, definitive_fix=False),
    rollup("F5", "hr_security", "inactive_can_sign_in", fix_types={"account_disabled": "disabling the account"},
           definitive_fix=False),
    rollup("F6", "hr_security", "unused_accounts", fix_types={"account_disabled": "disabling the account"},
           definitive_fix=False),
    original("EMP-01", "hr_security", "orphaned_reports", {}, personal=False),
    original("EMP-02", "hr_security", "new_hire_no_manager", {}, personal=False),
    original("EMP-03", "hr_security", "level_mismatch", {}, personal=False),
    original("FACEAUTH-01", "hr_security", "face_verification_trouble", {
        "RESOLVED": ("fixed_by_user", "verified")}, fix_types={"verified": "trying again with better lighting"}),
    original("ASSET-01", "hr_security", "leaver_assets", {}, personal=False),
])
