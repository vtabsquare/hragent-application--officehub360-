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
