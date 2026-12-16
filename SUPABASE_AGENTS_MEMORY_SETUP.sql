-- ============================================================================
-- OfficeHub360 agents: memory + knowledge base inside Supabase (schema "agents")
-- Run ONCE in the Supabase SQL editor as the project owner.
-- Creates ONLY schema "agents" and a login role "agents_rw".
-- Does NOT create, alter or delete any existing application (public) table.
-- Safe to re-run (IF NOT EXISTS everywhere).
-- BEFORE RUNNING: replace CHANGE_ME_LONG_RANDOM_PASSWORD below.
-- ============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agents_rw') THEN
        CREATE ROLE agents_rw LOGIN PASSWORD 'CHANGE_ME_LONG_RANDOM_PASSWORD' NOINHERIT;
    END IF;
END $$;
ALTER ROLE agents_rw SET statement_timeout = '8s';
ALTER ROLE agents_rw SET idle_in_transaction_session_timeout = '15s';


-- ======================= from 001_agents_schema.sql
-- ============================================================================
-- OfficeHub360 Agent Layer - schema "agents"
-- Run once in the Supabase SQL editor (as the project owner).
--
-- Everything the agent layer stores lives in this schema. No existing table is
-- altered. To remove the whole layer:  DROP SCHEMA agents CASCADE;
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS agents;

-- ---------------------------------------------------------------- config ---
CREATE TABLE IF NOT EXISTS agents.policies (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL,
    updated_by  TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agents.scenarios (
    scenario_id TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    enabled     BOOLEAN NOT NULL DEFAULT TRUE,
    shadow_mode BOOLEAN NOT NULL DEFAULT TRUE,   -- decide + log only, deliver nothing
    settings    JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_by  TEXT,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------- workflows ---
CREATE TABLE IF NOT EXISTS agents.workflows (
    workflow_id     TEXT PRIMARY KEY,
    scenario_id     TEXT NOT NULL,
    employee_id     TEXT,
    business_date   DATE NOT NULL,
    state           TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'open',      -- open | closed
    outcome         TEXT,
    shadow          BOOLEAN NOT NULL DEFAULT TRUE,
    drill           BOOLEAN NOT NULL DEFAULT FALSE,
    context         JSONB NOT NULL DEFAULT '{}'::jsonb,
    next_action_at  TIMESTAMPTZ,
    idempotency_key TEXT NOT NULL UNIQUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_agents_wf_due     ON agents.workflows (status, next_action_at);
CREATE INDEX IF NOT EXISTS idx_agents_wf_date    ON agents.workflows (business_date);
CREATE INDEX IF NOT EXISTS idx_agents_wf_emp     ON agents.workflows (employee_id, business_date);
CREATE INDEX IF NOT EXISTS idx_agents_wf_updated ON agents.workflows (updated_at);

CREATE TABLE IF NOT EXISTS agents.workflow_steps (
    id          BIGSERIAL PRIMARY KEY,
    workflow_id TEXT NOT NULL REFERENCES agents.workflows(workflow_id) ON DELETE CASCADE,
    agent       TEXT NOT NULL,
    from_state  TEXT,
    to_state    TEXT,
    summary     TEXT,
    detail      JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agents_steps_wf ON agents.workflow_steps (workflow_id, id);

-- ---------------------------------------------- agent-to-agent messages ---
CREATE TABLE IF NOT EXISTS agents.agent_messages (
    id          BIGSERIAL PRIMARY KEY,
    workflow_id TEXT,
    from_agent  TEXT NOT NULL,
    to_agent    TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'request',   -- request | report | directive
    capability  TEXT NOT NULL,
    payload     JSONB NOT NULL DEFAULT '{}'::jsonb,
    reply       JSONB,
    ok          BOOLEAN NOT NULL DEFAULT TRUE,
    error       TEXT,
    latency_ms  INTEGER,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agents_msg_created ON agents.agent_messages (created_at);
CREATE INDEX IF NOT EXISTS idx_agents_msg_wf      ON agents.agent_messages (workflow_id, id);

-- ---------------------------------------------------------- notifications ---
CREATE TABLE IF NOT EXISTS agents.notifications (
    id            BIGSERIAL PRIMARY KEY,
    workflow_id   TEXT,
    recipient_id  TEXT NOT NULL,
    recipient_name TEXT,
    recipient_email TEXT,
    audience      TEXT NOT NULL DEFAULT 'employee',   -- employee | manager | admin
    severity      TEXT NOT NULL DEFAULT 'info',       -- info | warning | critical | success
    title         TEXT NOT NULL,
    body          TEXT NOT NULL,
    facts         JSONB NOT NULL DEFAULT '[]'::jsonb,
    channels      TEXT[] NOT NULL DEFAULT ARRAY['in_app'],
    status        TEXT NOT NULL DEFAULT 'queued',     -- queued | sent | suppressed | failed
    email_status  TEXT,
    read_at       TIMESTAMPTZ,
    acked_at      TIMESTAMPTZ,
    dedupe_key    TEXT NOT NULL UNIQUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_agents_notif_recipient ON agents.notifications (recipient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agents_notif_created   ON agents.notifications (created_at);

-- ------------------------------------------------------------ governance ---
CREATE TABLE IF NOT EXISTS agents.audit_log (
    id         BIGSERIAL PRIMARY KEY,
    actor      TEXT NOT NULL,
    action     TEXT NOT NULL,
    target     TEXT,
    details    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agents.llm_calls (
    id          BIGSERIAL PRIMARY KEY,
    workflow_id TEXT,
    purpose     TEXT NOT NULL,
    model       TEXT,
    ok          BOOLEAN NOT NULL,
    latency_ms  INTEGER,
    error       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS agents.heartbeats (
    agent       TEXT PRIMARY KEY,
    status      TEXT NOT NULL,
    task        TEXT,
    stats       JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Keep the agent tables out of the public PostgREST API.
REVOKE ALL ON SCHEMA agents FROM anon, authenticated;

-- ======================= from 003_learning_schema.sql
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

-- ======================= from 005_experience_schema.sql
-- ============================================================================
-- OfficeHub360 Agent Layer - learning from corrections (06_LEARNING_FROM_CORRECTIONS_PLAN.md)
--
-- ONLY needed for option B (agent memory in the Supabase "agents" schema,
-- AGENTS_STORE=postgres). Option A (the default for the real-data trial) keeps
-- the same tables in a local SQLite file and needs no database change at all.
--
-- Run once in the Supabase SQL editor (as the project owner) AFTER 001-004.
-- Touches schema "agents" only. The app's own tables are never written.
-- No free text typed by a person is stored here: numbers and categories only.
-- ============================================================================

-- One row per case once it has been followed up: the "corrected event".
CREATE TABLE IF NOT EXISTS agents.experiences (
    id                   BIGSERIAL PRIMARY KEY,
    workflow_id          TEXT UNIQUE NOT NULL,
    scenario_id          TEXT NOT NULL,            -- e.g. H13
    module               TEXT NOT NULL,            -- time_tracker | attendance | projects | leave ...
    issue_type           TEXT NOT NULL,            -- stable name, e.g. logged_over_shift
    employee_id          TEXT,
    team_id              TEXT,                     -- manager id, for team-level learning
    level                TEXT,
    features             JSONB NOT NULL DEFAULT '{}'::jsonb,   -- numbers and categories only
    assist_id            TEXT,                     -- which authored help was shown
    assist_variant       TEXT,                     -- A, B ...
    playbook_version     INTEGER,                  -- which learned rules were active
    raised_at            TIMESTAMPTZ NOT NULL,
    delivered_at         TIMESTAMPTZ,
    opened_at            TIMESTAMPTZ,
    acted_at             TIMESTAMPTZ,
    response             TEXT,                     -- used_assist | fixed_it | not_applicable | later | approved_overtime | none
    resolution           TEXT,                     -- fixed_by_user | fixed_by_other | resolved_itself | explained | dismissed | not_fixed | escalated | unknown
    fix_type             TEXT,                     -- timer_trimmed | duplicate_removed | moved_to_right_day | approved_overtime | reason_given ...
    minutes_to_fix       INTEGER,
    recurred_within_days INTEGER,                  -- filled after the follow-up window
    verified_at          TIMESTAMPTZ,
    recheck_after        TIMESTAMPTZ               -- when the recurrence window closes
);
CREATE INDEX IF NOT EXISTS experiences_issue_idx ON agents.experiences (issue_type, raised_at);
CREATE INDEX IF NOT EXISTS experiences_emp_idx ON agents.experiences (employee_id, issue_type);

-- Button presses on a popup.
CREATE TABLE IF NOT EXISTS agents.assist_feedback (
    id              BIGSERIAL PRIMARY KEY,
    notification_id BIGINT,
    workflow_id     TEXT,
    employee_id     TEXT,
    action          TEXT NOT NULL,                 -- opened | used_assist | fixed_it | not_applicable | later | approved_overtime
    at              TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS assist_feedback_wf_idx ON agents.assist_feedback (workflow_id);

-- Learned recommendations. Every row is evidence plus a decision. Never deleted.
CREATE TABLE IF NOT EXISTS agents.playbook (
    id              BIGSERIAL PRIMARY KEY,
    kind            TEXT NOT NULL,                 -- assist | timing | audience | escalation_wait | threshold | prevention | retire
    issue_type      TEXT NOT NULL,
    scope_type      TEXT NOT NULL,                 -- global | team | employee
    scope_id        TEXT NOT NULL DEFAULT '',
    recommendation  JSONB NOT NULL,
    evidence        JSONB NOT NULL,                -- counts, rates, intervals, windows, replay
    reason          TEXT NOT NULL,                 -- plain-language "why", built from the evidence
    status          TEXT NOT NULL DEFAULT 'proposed',   -- proposed | approved | rejected | retired | superseded
    version         INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by      TEXT,
    decided_at      TIMESTAMPTZ,
    retired_at      TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS playbook_lookup_idx ON agents.playbook (issue_type, kind, status);

-- ======================= from 007_learning_coverage.sql
-- ============================================================================
-- OfficeHub360 Agent Layer - learning from real people and real data
-- (13_REAL_DATA_LEARNING_IMPLEMENTATION_PLAN.md, section 5.3)
--
-- For the agents' own Postgres store (AGENTS_STORE=postgres). Run AFTER 001, 003
-- and 005, as the owner of schema "agents". Safe to run more than once.
-- Touches schema "agents" only. The application's tables are never written.
-- No free text typed by a person is stored here: numbers, booleans and codes only.
-- ============================================================================

-- Where each experience came from, and which adapter definition produced it.
--   live     a case raised and delivered by the running engine
--   shadow   a case raised while its check was in shadow mode (nobody was told): the baseline
--   backfill an outcome derived from history (python -m agents.learning.backfill)
ALTER TABLE agents.experiences ADD COLUMN IF NOT EXISTS experience_source TEXT NOT NULL DEFAULT 'live';
ALTER TABLE agents.experiences ADD COLUMN IF NOT EXISTS adapter_version TEXT;
DO $$ BEGIN
    ALTER TABLE agents.experiences ADD CONSTRAINT experiences_source_chk
        CHECK (experience_source IN ('live', 'shadow', 'backfill'));
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE INDEX IF NOT EXISTS experiences_source_idx ON agents.experiences (experience_source, issue_type);

-- One row per learning recompute: what was seen, what was proposed, and which gate blocked the rest.
CREATE TABLE IF NOT EXISTS agents.learning_runs (
    id           BIGSERIAL PRIMARY KEY,
    at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    experiences  INTEGER,
    issue_types  INTEGER,
    considered   INTEGER,
    proposed     INTEGER,
    frozen       BOOLEAN NOT NULL DEFAULT FALSE,
    blocked      JSONB NOT NULL DEFAULT '[]'::jsonb    -- [{issue_type, gate, have, need}]
);
CREATE INDEX IF NOT EXISTS learning_runs_at_idx ON agents.learning_runs (at);

-- One row per notice: delivered, opened, button pressed, dismissed, or no reaction for N days.
CREATE TABLE IF NOT EXISTS agents.notice_exposure (
    notification_id  BIGINT PRIMARY KEY,
    workflow_id      TEXT,
    scenario_id      TEXT,
    audience         TEXT,
    delivered_at     TIMESTAMPTZ,
    opened_at        TIMESTAMPTZ,
    button           TEXT,                 -- fixed_it | not_applicable | later | used_assist | approved_overtime | NULL
    dismissed        BOOLEAN NOT NULL DEFAULT FALSE,
    no_reaction_days INTEGER,              -- days since delivery with no open and no button (NULL once reacted)
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS notice_exposure_scenario_idx ON agents.notice_exposure (scenario_id, delivered_at);

-- Write role limited to the agents' own schema (13 plan, section 5.2 step 1). Create the login role first:
--   CREATE ROLE agents_rw LOGIN PASSWORD '<a long random value>';
-- then run the grants below. The read-only Supabase key (006) stays a separate credential.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agents_rw') THEN
        GRANT USAGE ON SCHEMA agents TO agents_rw;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agents TO agents_rw;
        GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA agents TO agents_rw;
        ALTER DEFAULT PRIVILEGES IN SCHEMA agents GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO agents_rw;
        ALTER DEFAULT PRIVILEGES IN SCHEMA agents GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO agents_rw;
    END IF;
END $$;

-- ============================================================ permissions ===
-- agents_rw may write ONLY inside schema "agents"; nothing in public.
GRANT USAGE ON SCHEMA agents TO agents_rw;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA agents TO agents_rw;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA agents TO agents_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA agents GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO agents_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA agents GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO agents_rw;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM agents_rw;

-- Keep the agents schema out of the public REST API (anon / authenticated).
REVOKE ALL ON SCHEMA agents FROM anon, authenticated;

-- Check: should list the agents tables (policies = knowledge base, experiences/playbook = memory).
SELECT table_name FROM information_schema.tables WHERE table_schema = 'agents' ORDER BY 1;
