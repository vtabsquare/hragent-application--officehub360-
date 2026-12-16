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
