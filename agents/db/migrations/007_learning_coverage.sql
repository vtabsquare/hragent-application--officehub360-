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
