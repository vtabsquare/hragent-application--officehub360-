-- ============================================================================
-- OfficeHub360 Agent Layer - extra READ grants for Phase 2 scenarios
-- (ASSET-01, ONB-01). Run once AFTER 002, as the project owner.
--
-- Still SELECT-only: the agent role gets no write access to any app table.
-- Comp-off (crc6f_compensatoryrequests), leave balances (crc6f_hr_leavemangements)
-- and face-auth state (columns on crc6f_table12s) were already granted in 002.
-- ============================================================================

GRANT SELECT ON
    public.crc6f_hr_assetdetailses,          -- asset register (ASSET-01)
    public.crc6f_hr_onboardings,             -- onboarding records (ONB-01)
    public.crc6f_hr_onboardingprogresslogs   -- onboarding progress (ONB-01)
TO officehub_agent;

-- Onboarding tables have RLS enabled with a FOR ALL USING (true) policy, which
-- already covers SELECT for this role. Nothing else to add.

-- Re-assert: nothing but SELECT on the app schema.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM officehub_agent;
