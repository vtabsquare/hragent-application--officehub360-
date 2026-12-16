-- ============================================================================
-- OfficeHub360 Agent Layer - dedicated database role
--
-- This role is what GUARANTEES the agents cannot change the existing app's
-- data: it can only SELECT from the application tables and can only write
-- inside schema "agents". If agent code ever tried to UPDATE/INSERT/DELETE an
-- application table, Postgres rejects it with "permission denied".
--
-- Run once in the Supabase SQL editor (as the project owner) AFTER 001.
-- Replace the password before running, then put the connection string in
-- agents/.env as AGENT_DB_URL (use the Supabase "Session pooler" host).
-- ============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'officehub_agent') THEN
        CREATE ROLE officehub_agent LOGIN PASSWORD 'CHANGE_ME_STRONG_PASSWORD' NOINHERIT;
    END IF;
END $$;

-- Agents must never hold long locks or run away with a query.
ALTER ROLE officehub_agent SET statement_timeout = '8s';
ALTER ROLE officehub_agent SET idle_in_transaction_session_timeout = '15s';

-- ---------------------------------------------- application tables: READ ---
GRANT USAGE ON SCHEMA public TO officehub_agent;

GRANT SELECT ON
    public.crc6f_table12s,              -- employees
    public.crc6f_table13s,              -- attendance
    public.crc6f_table14s,              -- leave requests
    public.crc6f_hr_leavemangements,    -- leave balances
    public.crc6f_permissions,           -- hour-based permissions
    public.crc6f_compensatoryrequests,  -- comp-off
    public.crc6f_hr_holidayses,         -- holidays
    public.crc6f_hierarchies,           -- reporting lines
    public.crc6f_hr_loginactivitytbs,   -- check-in sessions
    public.crc6f_hr_timesheetlogs,      -- timesheets
    public.crc6f_hr_taskdetailses,      -- project tasks
    public.crc6f_hr_projectheaders,     -- projects
    public.employee_shift_settings,     -- per-employee shifts
    public.shift_presets                -- shift presets
TO officehub_agent;

-- Login table: only the columns the agents need. Never the password column.
GRANT SELECT (crc6f_userid, crc6f_username, crc6f_accesslevel, crc6f_user_status, crc6f_employeename)
    ON public.crc6f_hr_login_detailses TO officehub_agent;

-- Explicitly make sure nothing else was granted earlier.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM officehub_agent;

-- RLS: the existing tables use permissive "USING (true)" policies, so SELECT
-- works for this role. If a table has RLS without such a policy, add:
--   CREATE POLICY agent_read ON public.<table> FOR SELECT TO officehub_agent USING (true);

-- --------------------------------------------------- agent schema: WRITE ---
GRANT USAGE ON SCHEMA agents TO officehub_agent;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agents TO officehub_agent;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA agents TO officehub_agent;
ALTER DEFAULT PRIVILEGES IN SCHEMA agents GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO officehub_agent;
ALTER DEFAULT PRIVILEGES IN SCHEMA agents GRANT USAGE, SELECT ON SEQUENCES TO officehub_agent;

-- ------------------------------------------------------------ self-check ---
-- After running, connect as officehub_agent and confirm this FAILS:
--   UPDATE public.crc6f_table13s SET crc6f_status = crc6f_status WHERE false;
--   -> ERROR: permission denied for table crc6f_table13s
-- The agent service runs the same check on startup (see agents/db/safety.py).
