-- ============================================================================
-- OfficeHub360 Agent Layer - self-learning tables (Document 2, section 3.3)
-- Run once in the Supabase SQL editor (as the project owner) AFTER 001 and 002.
--
-- Adds the learning layer's own tables. Nothing here is writable by the app;
-- only the agent service (role officehub_agent) touches it, and only this
-- schema. No new role or grant is needed: 002 already set default privileges
-- for schema "agents". DROP SCHEMA agents CASCADE still removes everything.
-- ============================================================================

-- A learned value per (scenario, param, scope). Computed, never applied by itself.
CREATE TABLE IF NOT EXISTS agents.learned_parameters (
    id                  BIGSERIAL PRIMARY KEY,
    scenario_id         TEXT NOT NULL,
    param               TEXT NOT NULL,              -- e.g. "grace_minutes"
    scope_type          TEXT NOT NULL,              -- 'employee' | 'team' | 'global'
    scope_id            TEXT NOT NULL DEFAULT '',   -- employee_id / manager_id / '*' for global
    value               JSONB NOT NULL,
    training_window     DATERANGE,
    validation_window   DATERANGE,
    training_samples    INTEGER NOT NULL,
    validation_samples  INTEGER NOT NULL,
    ci_low              NUMERIC,
    ci_high             NUMERIC,
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scenario_id, param, scope_type, scope_id)
);

-- What an L3 sees in the Operations Room "Suggestions" tab. This table IS the
-- audit log for "why did this threshold change": rows are never deleted.
CREATE TABLE IF NOT EXISTS agents.suggestions (
    id                BIGSERIAL PRIMARY KEY,
    scenario_id       TEXT NOT NULL,
    param             TEXT NOT NULL,
    scope_type        TEXT NOT NULL,
    scope_id          TEXT,
    current_value     JSONB,
    suggested_value   JSONB NOT NULL,
    reason            TEXT NOT NULL,                       -- human-readable, built from the evidence
    evidence          JSONB NOT NULL DEFAULT '{}'::jsonb,  -- the numbers behind the suggestion
    validation_stage  TEXT NOT NULL DEFAULT 'structural',  -- 'structural' | 'outcome'
    validation_result JSONB NOT NULL DEFAULT '{}'::jsonb,
    status            TEXT NOT NULL DEFAULT 'pending',     -- pending | approved | rejected | expired
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by        TEXT,
    decided_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_agents_sugg_status ON agents.suggestions (status, created_at);

-- Outcome facts derived nightly from workflows / steps / messages already logged.
CREATE TABLE IF NOT EXISTS agents.workflow_outcomes (
    workflow_id                  TEXT PRIMARY KEY REFERENCES agents.workflows(workflow_id) ON DELETE CASCADE,
    scenario_id                  TEXT NOT NULL,
    employee_id                  TEXT,
    business_date                DATE,
    delivered                    BOOLEAN,
    responded                    BOOLEAN,
    resolved_without_escalation  BOOLEAN,
    required_manager             BOOLEAN,
    required_admin               BOOLEAN,
    minutes_to_resolution        INTEGER,
    recurred_within_days         INTEGER,          -- NULL until the recur-window has passed; then a number or NULL (no recurrence)
    recur_window_days            INTEGER NOT NULL DEFAULT 14,
    computed_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    recheck_after                TIMESTAMPTZ        -- set when recurrence can't be judged yet; re-derive after this
);
CREATE INDEX IF NOT EXISTS idx_agents_outcomes_scenario ON agents.workflow_outcomes (scenario_id, computed_at);
CREATE INDEX IF NOT EXISTS idx_agents_outcomes_emp      ON agents.workflow_outcomes (employee_id, scenario_id);
CREATE INDEX IF NOT EXISTS idx_agents_outcomes_recheck  ON agents.workflow_outcomes (recheck_after) WHERE recheck_after IS NOT NULL;

-- PRJ-03: the task table has no assignment history, so the agents keep their
-- own record of each assignee they have observed (agents' memory, not app data).
CREATE TABLE IF NOT EXISTS agents.task_assignments (
    id        BIGSERIAL PRIMARY KEY,
    task_id   TEXT NOT NULL,
    assignee  TEXT,
    seen_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agents_task_assign ON agents.task_assignments (task_id, id);

-- Same as 002's defaults, repeated in case 003 is run by a different owner.
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agents TO officehub_agent;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA agents TO officehub_agent;
