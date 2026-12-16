-- ============================================================================
-- OfficeHub360 Agent Layer - prepared changes, own scenarios and prompt history
-- (16_REVIEW_PLAN.md, section 13)
--
-- NOT NEEDED while the agents keep their memory in the local file (AGENTS_STORE=sqlite, the default).
-- Needed only for AGENTS_STORE=postgres. Run AFTER 001 to 007, as the owner of schema "agents". Safe to run twice.
-- Part 1 touches schema "agents" only. Part 2 gives the agents' read-only key SELECT a few columns of three small portal tables.
-- No portal table is changed and no portal row is written.
-- ============================================================================

-- Part 1: the agents' own tables -------------------------------------------------
CREATE TABLE IF NOT EXISTS agents.actions (   -- every prepared and confirmed change
    id            TEXT PRIMARY KEY,
    card_id       TEXT NOT NULL,              -- several people on one card share it
    action        TEXT NOT NULL,              -- for example settings.shift
    agent         TEXT NOT NULL,
    source        TEXT NOT NULL,              -- popup | prompt | scenario | page
    workflow_id   TEXT,
    target        TEXT NOT NULL,              -- employee, task or record
    about         TEXT,                       -- the employee it is about, when there is one
    fields        JSONB NOT NULL DEFAULT '{}'::jsonb,
    old_value     JSONB NOT NULL DEFAULT '{}'::jsonb,
    new_value     JSONB NOT NULL DEFAULT '{}'::jsonb,
    reason        TEXT,
    state         TEXT NOT NULL CHECK (state IN ('prepared', 'requested', 'saving', 'done', 'failed', 'refused', 'cancelled', 'expired')),
    requested_by  TEXT NOT NULL,
    confirmed_by  TEXT,
    error         TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at    TIMESTAMPTZ,
    started_at    TIMESTAMPTZ,
    finished_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS actions_state_idx ON agents.actions (state, created_at);
CREATE INDEX IF NOT EXISTS actions_card_idx ON agents.actions (card_id);

CREATE TABLE IF NOT EXISTS agents.custom_scenarios (   -- scenarios added from the page
    id            TEXT NOT NULL,              -- for example USR-001
    version       INT  NOT NULL DEFAULT 1,
    name          TEXT NOT NULL,
    description   TEXT NOT NULL,              -- the admin's own words
    rule          JSONB NOT NULL,             -- query, schedule, audience, message, actions
    state         TEXT NOT NULL DEFAULT 'draft' CHECK (state IN ('draft', 'on', 'off', 'retired')),
    created_by    TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (id, version)
);

CREATE TABLE IF NOT EXISTS agents.prompts (   -- prompt box history, removed after 180 days by the agents
    id            BIGSERIAL PRIMARY KEY,
    employee_id   TEXT NOT NULL,
    prompt        TEXT NOT NULL,
    kind          TEXT NOT NULL,              -- question | action | unclear | refused
    query         TEXT,
    row_count     INT,
    action_id     TEXT,
    ms            INT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS prompts_person_idx ON agents.prompts (employee_id, id);

DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agents_rw') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON agents.actions, agents.custom_scenarios, agents.prompts TO agents_rw;
        GRANT USAGE, SELECT ON SEQUENCE agents.prompts_id_seq TO agents_rw;
    END IF;
END $$;

-- Part 2: three smaller portal tables the prompt box can answer questions about -----
-- READ only, only the columns listed here, and only for the agents' read-only role from 006. A table or column that
-- doesn't exist in your database is skipped. The prompt box works without this part; it then says these are not readable yet.
DO $$
DECLARE
    want JSONB := '{
        "crc6f_hr_projectdetailses": ["crc6f_hr_projectdetailsid", "crc6f_projectid", "crc6f_boardid", "crc6f_boardname", "crc6f_boarddescription", "crc6f_boardstatus", "crc6f_updatedate"],
        "crc6f_hr_projectcolumns": ["crc6f_hr_projectcolumnid", "crc6f_boardid", "crc6f_columnname"],
        "crc6f_hr_onboardingprogresslogs": ["crc6f_hr_onboardingprogresslogid", "crc6f_onboardingid", "crc6f_progresssteps", "crc6f_stagenumber", "crc6f_timestamps"]
    }';
    t TEXT;
    cols TEXT;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'agents_readonly') THEN
        FOR t IN SELECT jsonb_object_keys(want) LOOP
            SELECT string_agg(quote_ident(c.column_name), ', ') INTO cols
              FROM information_schema.columns c
             WHERE c.table_schema = 'public' AND c.table_name = t AND want -> t ? c.column_name;
            IF cols IS NOT NULL THEN
                EXECUTE format('GRANT SELECT (%s) ON public.%I TO agents_readonly', cols, t);
            END IF;
        END LOOP;
    END IF;
END $$;
-- If row-level security is switched on for one of them, the role also needs a policy that lets it read (see the end of 006).
