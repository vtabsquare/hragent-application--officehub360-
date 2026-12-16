# OfficeHub360: Multi-Agent Orchestration Layer Build Plan

*Based on the codebase as of 2026-12-02 (`backend/unified_server.py`, schedulers, `supabase_schema.sql`, migrations, `socket-server/`, `deploy/`).*

---

## 0. The one rule everything is designed around

> **The agent layer watches the existing app and talks to people. It never changes the app's code paths, logic or tables.**

There are three hard guarantees, each enforced by **infrastructure** rather than by convention:

| Guarantee | How it is enforced |
|---|---|
| No change to existing logic | The agents run in a **separate process** (`vtab-agents`, its own PM2 app) with its own codebase folder `agents/`. `unified_server.py` and the existing schedulers are not edited. |
| No writes to existing tables | The agent service connects to Supabase Postgres as a **dedicated DB role `officehub_agent`**. That role has `SELECT` only on the existing `crc6f_*` / `employee_shift_settings` / `shift_presets` tables. If a bug ever tried to `UPDATE crc6f_table13s`, **Postgres rejects it**. |
| New data is isolated | Every new table lives in a separate Postgres schema, **`agents`**. You can remove the whole layer with `DROP SCHEMA agents CASCADE`, and the app is untouched. |

The agents never use the Supabase **service_role** key, because it bypasses RLS and grants full write.

---

## 1. What exists today (what the agents will read)

### 1.1 Module → table map (from `supabase_schema.sql` + migrations)

| Module | Tables (read-only for agents) | Key fields agents use |
|---|---|---|
| Employees | `crc6f_table12s` | `crc6f_employeeid`, name, email, `crc6f_activeflag`, designation, department |
| Login / RBAC | `crc6f_hr_login_detailses` | `crc6f_userid`, `crc6f_accesslevel` (L1–L4), `crc6f_user_status` |
| Hierarchy | `crc6f_hierarchies` (+ `backend/storage/team_hierarchy.json`) | `crc6f_employeeid → crc6f_managerid` |
| Attendance | `crc6f_table13s`, `crc6f_hr_loginactivitytbs` | `crc6f_date`, `crc6f_checkin/checkout`, `crc6f_status`, `crc6f_checkin_timestamp` |
| Shifts | `employee_shift_settings`, `shift_presets` | `shift_start`, `shift_end`, `grace_minutes` (=15), `tolerance_minutes`, `work_week` (mon-fri / mon-sat) |
| Leave | `crc6f_table14s`, `crc6f_hr_leavemangements`, `backend/data/leave_allocation_types.json` | start/end date, `crc6f_dayduration` (Full/Half Day), `crc6f_status`, balances CL/SL/CompOff |
| Permission | `crc6f_permissions` | `crc6f_date`, `crc6f_starttime/endtime`, status, `crc6f_pausedat`, compensation fields |
| Comp-off | `crc6f_compensatoryrequests` | work date, status |
| Holidays | `crc6f_hr_holidayses` | `crc6f_date` |
| Time tracker / Timesheet | `crc6f_hr_timesheetlogs` (+ time-tracking tables in `time_tracking.py`) | work date, hours, task |
| Projects / Tasks | `crc6f_hr_projectheaders`, `crc6f_hr_taskdetailses`, contributors | due dates, assignees |
| Assets | `crc6f_hr_assetdetailses` | assigned employee, status |
| Onboarding | onboarding tables (`create_onboarding_tables.sql`) | stage, documents |
| Inbox | `crc6f_hr_inboxes` | the app's own notifications (agents read it and don't write to it) |
| Auth events | `auth_session_events`, `auth_session_policy` | login / force-logout |

### 1.2 Automation that already runs, which the agents must **not duplicate**

These run in-process inside `unified_server.py` today:

| Existing job | File | What it does |
|---|---|---|
| Midnight auto-checkout + mark absent | `attendance_scheduler.py` | closes stale sessions, creates Absent rows |
| Permission auto-pause | `permission.py` → `setup_permission_scheduler` | force-pauses at permission start |
| Expected checkout | `expected_checkout_scheduler.py` | checkout expectations, including compensation hours |
| FaceAuth re-verify alerts | `face_auth_alert_scheduler.py` | due-soon / missed alerts |
| Overdue tasks | `overdue_scheduler.py`, `overdue_tasks_notifier.py` | overdue task notifications |
| Leave reset | `leave_reset_scheduler.py` | annual CL/SL/CompOff reset (July 1) |
| Backups | `backup_scheduler.py` | scheduled backups |

**Rule:** the agents treat the **results** of these jobs as events (for example "employee was auto-checked-out", "marked Absent") and reason on top of them. They never re-implement them.

### 1.3 Things found during analysis that affect the design

1. **The existing schedulers probably run twice in production.** `deploy/ecosystem.config.cjs` starts gunicorn with `--workers 2`, and each worker imports `unified_server.py`, which starts every scheduler. No locks were found (`fcntl`, advisory locks and similar are absent). This is worth verifying in the logs. For the agent layer, it is the main reason it **must be its own single-instance process** and must use DB-level locking.
2. `/emit` already exists on the socket server (`socket-server/index.js:146`). Agents can push real-time events to rooms through it with **no change to the socket server**.
3. `ai_gemini.py` and `ai_automation.py` already exist as a chatbot (`/api/ai/query`). They are left untouched. The agent layer is a separate, event-driven system.
4. Shift resolution logic (`_resolve_employee_shift` in `unified_server.py:1240`) lives inside the Flask app. Importing `unified_server` from the agent process would start all of its schedulers. The agents therefore get a **read-only port of that logic** in `agents/domain/shift.py`, with parity tests against the original (see §9).

---

## 2. Target architecture

```
                       ┌─────────────────────────────────────────────┐
  Existing (unchanged) │ React/JS frontend ── Flask unified_server ── │── Supabase Postgres (crc6f_* tables)
                       │ socket-server (/emit)     existing schedulers│            ▲  SELECT only
                       └─────────────────────────────────────────────┘            │  (role officehub_agent)
                                        ▲ /emit (push)                            │
                                        │                                         │
┌───────────────────────────────── vtab-agents (NEW process) ──────────────────────┼──────────┐
│                                                                                  │          │
│  1. Event Detection        Change Watcher (polls created_at/updated_at cursors) ─┘          │
│                            Clock (per-minute ticks: shift start+grace, EOD, deadlines)       │
│                                     │ emits domain events                                    │
│                                     ▼                                                        │
│  2. Event Bus              agents.events  (Postgres queue, SKIP LOCKED)                      │
│                                     │                                                        │
│                                     ▼                                                        │
│  3. SUPERVISOR AGENT       scenario router → creates workflow → plans steps → delegates      │
│                            durable workflow state in agents.workflows (timers, rechecks)     │
│                                     │  typed agent-to-agent requests (Message Router)        │
│        ┌─────────┬─────────┬────────┼─────────┬──────────┬──────────┬──────────┐            │
│        ▼         ▼         ▼        ▼         ▼          ▼          ▼          ▼            │
│   Attendance   Leave   Permission Employee  Policy   Timesheet   Project    Communication   │
│     Agent      Agent   & CompOff  & Hier.   Agent     Agent      /Task      Agent           │
│                          Agent     Agent                          Agent     (only agent     │
│                                                                              that "speaks") │
│  4. Shared data            agents.* tables: workflows, messages, notifications, audit, memory│
│  5. Agent API (Flask, :5100)  → notifications feed, workflow timeline, admin console, ack    │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 2.1 What "agent" means here (this is not a chatbot)

Each agent is a **module expert**. It has three parts:

1. **Read tools**: typed, read-only functions over its module's tables, for example `LeaveAgent.get_leave_on(emp, date)`.
2. **Capabilities**: what other agents may ask it. These are registered in the **Agent Registry** with input/output schemas.
3. **Reasoning**: deterministic rules first. The LLM is used only where judgment or language is needed.

The Supervisor never queries module tables directly. It asks the agents. That is what makes this multi-agent: every fact in a decision is traceable to the agent that supplied it.

### 2.2 Where the LLM is (and is not) used

| Use the LLM for | Do **not** use the LLM for |
|---|---|
| Unknown or ambiguous situations ("leave is *pending*, employee is half-day, and a permission overlaps — what now?") | Deciding whether 10:16 > 10:15 |
| Writing human messages (reminder tone, manager escalation summary with context) | Looking up data. That is done through tools. |
| EOD / weekly narrative summaries, anomaly explanations | Writing to any DB (it cannot: no tool exists) |
| Classifying free-text (leave reasons, permission reasons) | Anything that must be identical every day (compliance rules) |
| Admin "Ask the Supervisor" queries over agent findings | |

This keeps the system **cheap, fast and auditable**. A 9:15 sweep over 200 employees is SQL. The LLM is called only for the few cases that are actually ambiguous, plus message writing.

**Model provider:** use a thin adapter (`agents/llm/provider.py`). The project already has a Gemini key (`ai_gemini.py`), so Gemini can be the day-one provider, and swapping providers is a config change. Every LLM call gets structured JSON output, a schema-validated response, a timeout, and a **deterministic fallback**: if the LLM fails, the rule outcome stands and a template message is sent.

---

## 3. The agents

| Agent | Watches / owns | Capabilities other agents can call | Proactive scenarios it raises |
|---|---|---|---|
| **Supervisor** | all events | `start_workflow`, `get_workflow`, `ask` | routes every event, plans, escalates, closes |
| **Attendance** | `crc6f_table13s`, `loginactivitytbs`, shift tables, holidays | `get_today_status(emp)`, `get_expected_window(emp, date)`, `is_working_day(emp, date)`, `late_minutes(emp, date)` | no check-in after grace; forgot checkout; short day vs `tolerance_minutes`; repeated lateness pattern; checked in on holiday/leave day |
| **Leave** | `crc6f_table14s`, `leavemangements` | `get_leave_on(emp, date)` → `{none\|approved\|pending\|rejected, type, half_day_part}`, `get_balance(emp)`, `team_on_leave(team, date)` | pending leave starting tomorrow but not approved (nudge approver); low balance + new request; team overlap (too many off the same day); leave applied for a day already checked in |
| **Permission & Comp-off** | `crc6f_permissions`, `compensatoryrequests` | `get_permission_window(emp, date)`, `owed_compensation(emp)` | permission ended but employee did not return; compensation still owed near the end of the week; comp-off pending too long |
| **Employee & Hierarchy** | `table12s`, `hierarchies`, `login_detailses` | `get_profile(emp)`, `get_escalation_chain(emp)` → `[L4, L2, L3]`, `is_active(emp)` | (support agent; rarely raises events) |
| **Policy** | shift config, `leave_allocation_types.json`, holidays, `agents.policies` | `evaluate(scenario, facts)` → `{violation, rule_id, grace, next_step}` | none; it is the referee |
| **Timesheet / Time Tracker** | `crc6f_hr_timesheetlogs`, time-tracking tables | `hours_logged(emp, date)`, `submission_state(emp, period)` | timesheet not submitted by deadline; attendance hours ≫ logged hours; timer left running after checkout |
| **Project / Task** | projects, tasks, contributors | `open_tasks(emp)`, `reassign_candidates(task)` | employee on leave with tasks due during the leave (the existing overdue notifier already covers plain overdue) |
| **Asset** (P3) | `assetdetailses` | `assets_held(emp)` | employee deactivated or exiting with assets not returned |
| **Onboarding** (P3) | onboarding tables | `stage(candidate)` | documents pending past N days |
| **Analytics** (P3) | reads all + `agents.*` | `daily_metrics(date)` | EOD summary to L2/L3, weekly trends |
| **Communication** | `agents.notifications` | `notify(recipient, template, context, channel)` | the only agent that sends anything. It handles dedupe, quiet hours, rate limits and channel choice. |

---

## 4. Agent-to-agent communication

### 4.1 Message envelope (every request is logged)

```json
{
  "msg_id": "uuid",
  "workflow_id": "WF-ATT-20261202-EMP015",
  "from": "attendance",
  "to": "leave",
  "capability": "get_leave_on",
  "payload": {"employee_id": "EMP015", "date": "2026-12-02"},
  "reply": {"state": "none"},
  "latency_ms": 41,
  "created_at": "..."
}
```

### 4.2 Implementation

- **Phase 1:** agents are Python classes in one process. The **Message Router** calls `registry[to].handle(capability, payload)`, validates input and output with Pydantic, and writes the row to `agents.agent_messages`. This is simple and debuggable, and it still enforces the contract.
- **Later, if needed:** the same envelope goes over Redis Streams, so agents can scale out without any agent code changing. Don't add Redis or Celery on day one. A Postgres queue (`SELECT … FOR UPDATE SKIP LOCKED`) is enough for this company's scale and avoids new infrastructure.

### 4.3 Who may talk to whom

| From | To | Purpose |
|---|---|---|
| Attendance | Leave, Permission, Employee, Policy | is the absence explained, who to tell, is it a violation |
| Leave | Attendance, Project, Employee | leave vs actual presence, tasks due during the leave, approver |
| Permission | Attendance, Policy | return-after-permission check, compensation rules |
| Timesheet | Attendance, Project | hours present vs hours logged |
| Supervisor | Communication | the **only** path to send anything |
| Any | Policy | rule evaluation |

---

## 5. Worked scenario: EMP015 has not checked in (shift 10:00, grace 15 min)

### 5.1 Workflow state machine (durable, survives restarts)

```
DETECTED ─► GATHERING_CONTEXT ─► DECIDED ─┬─► EXPLAINED (on leave / permission / holiday) ─► CLOSED
                                          ├─► REMINDED ─(recheck +15m)─┬─► RESOLVED_LATE ─► CLOSED
                                          │                            └─► ESCALATED_L4 ─(recheck +30m)─► ESCALATED_L2/L3 ─► CLOSED_AT_EOD
                                          └─► NEEDS_HUMAN (ambiguous; LLM summary sent to manager)
```

### 5.2 Step by step

| Time | Who | What actually happens (against real tables) |
|---|---|---|
| 10:15:00 | Clock | The per-minute tick selects employees whose resolved `shift_start + grace_minutes` = now (from `employee_shift_settings` / `shift_presets` defaults), on a working day per `work_week`, and not a date in `crc6f_hr_holidayses`. |
| 10:15:01 | Attendance | One batch query finds employees with no `crc6f_table13s` row with `crc6f_checkin` for today **and** no `crc6f_hr_loginactivitytbs` row. Emits `attendance.missing_checkin{EMP015}`. |
| 10:15:01 | Supervisor | Idempotency key `missing_checkin:EMP015:2026-12-02`. If the workflow exists, stop. Otherwise create `WF-ATT-…` and delegate. |
| 10:15:02 | → Leave | `get_leave_on` → checks `crc6f_table14s` with `startdate ≤ today ≤ enddate`.<br>• approved full day → **EXPLAINED, close, no notification**<br>• approved half-day → move the expected check-in to mid-shift and **reschedule** the workflow<br>• **pending** → do not treat as absent. Ask Communication to nudge the approver ("EMP015 has a pending leave for today"). |
| 10:15:02 | → Permission | `get_permission_window` → if a `crc6f_permissions` row today covers shift start, the new expected check-in is `endtime + grace`, so reschedule. |
| 10:15:02 | → Employee | `get_escalation_chain` → manager from `crc6f_hierarchies`, then the L4/L2/L3 chain from `login_detailses.accesslevel`. |
| 10:15:03 | → Policy | `evaluate("missing_checkin", facts)` → `{violation: true, rule: ATT-01, recheck_after: 15m, escalate_to: "L4"}`. |
| 10:15:03 | Supervisor | Decision: REMIND. → Communication: in-app (socket `/emit` to the employee's room + `agents.notifications`) and email. |
| 10:30 | Clock → Attendance | Recheck. If checked in: **RESOLVED_LATE**. Record late minutes in the workflow only; the app's own late-flag logic stays authoritative. Close. |
| 10:30 | Supervisor | Still missing: **ESCALATED_L4**. Communication sends the team lead one message with the full context: shift, no leave, no permission, reminder sent at 10:15, unread. |
| 11:00 | Supervisor | Still missing: escalate to L2/L3. |
| Anytime | Change Watcher | A `crc6f_table13s` check-in row appears → event `attendance.checked_in` → the Supervisor closes any open workflow for that employee and day, and tells the escalated managers it is "resolved". |
| EOD | Analytics | Daily summary: how many reminders were sent, how many resolved, how many escalated. The Supervisor closes leftovers as `CLOSED_AT_EOD`. Final absent marking remains the existing `mark_absent_employees` job's responsibility. |

### 5.3 Edge cases handled explicitly

- The employee is inactive (`crc6f_activeflag=false`) or the login user status is not active: skip.
- Weekend for a `mon-fri` shift, or a holiday: skip.
- The shift preset changed today: always resolve the shift at tick time.
- The employee checked in, the existing auto-pause then paused them (permission), and they are now checked out: this is **not** a missing check-in. Only "no check-in at all today" counts.
- The agent service was down from 10:10 to 10:40: on start-up it runs a **catch-up sweep** for windows missed today, and it never sends stale reminders more than 60 minutes late (configurable).
- Manager is on leave: the escalation chain skips approvers who are themselves on leave today (via the Leave agent).
- No manager mapped: fall back to L3 admins.

---

## 6. More what-if scenarios (scenario catalogue v1)

Each scenario is a **row in `agents.scenarios`**, not code scattered around. It has a trigger, the agents consulted, a decision rule, actions and an escalation ladder. Admins can enable or disable each one and tune thresholds from the agent console.

| ID | Trigger | Agents consulted | Default action |
|---|---|---|---|
| ATT-01 | No check-in after shift start + grace | Leave, Permission, Employee, Policy | remind → L4 → L2/L3 |
| ATT-02 | Checked in, no checkout 30 min after expected checkout (and the existing expected-checkout job did not close it) | Permission (compensation), Timesheet | remind employee; tell manager at +2h |
| ATT-03 | Late 3+ times in a rolling 7 days | Policy, Employee | private note to L4 with the pattern (LLM summary) |
| ATT-04 | Worked hours < shift − `tolerance_minutes` | Permission, Leave | ask the employee to apply for permission or half-day |
| ATT-05 | Checked in on a day with an approved leave | Leave | tell the employee and approver; suggest cancelling the leave |
| LEV-01 | Leave starts tomorrow, still pending at 4 PM today | Employee | nudge the approver; at EOD, escalate to L3 |
| LEV-02 | 3+ members of the same team off on the same day | Employee, Project | heads-up to the manager |
| LEV-03 | Leave applied with insufficient balance | Policy | tell the approver before they approve |
| PRM-01 | Permission ended 15 min ago and no return check-in | Attendance | remind the employee |
| PRM-02 | Owed compensation not completed by the end of the work week | Attendance, Policy | remind the employee; inform L4 |
| TS-01 | Timesheet not submitted by the deadline | Attendance, Project | remind → escalate if overdue |
| TS-02 | Attendance 9h, logged 3h | Project | gentle nudge to log time |
| TS-03 | Task timer running after checkout | Attendance | remind the employee (the agents never stop it themselves) |
| PRJ-01 | Employee going on leave with tasks due during the leave | Leave, Project | tell the manager with reassignment candidates |
| AST-01 | Employee deactivated or exiting with assets assigned | Asset, Employee | tell L3 admin |
| ONB-01 | Candidate documents pending more than N days | Onboarding | tell HR |
| EOD-01 | Daily at shift end (per shift preset) | Analytics, all | EOD digest to L2/L3 |
| UNK-* | Any event with no rule match, or contradictory facts | Supervisor + LLM | **NEEDS_HUMAN**: LLM writes a context summary for a manager. No automated action. |

---

## 7. New database objects (all in schema `agents`)

These are created in Supabase. None of the existing tables are altered.

```sql
CREATE SCHEMA IF NOT EXISTS agents;

-- registry & config
agents.agent_registry      (agent_key PK, version, capabilities JSONB, enabled BOOL, updated_at)
agents.scenarios           (scenario_id PK, name, trigger JSONB, rule JSONB, escalation JSONB,
                            enabled BOOL, shadow_mode BOOL, updated_by, updated_at)
agents.policies            (key PK, value JSONB)            -- recheck delays, quiet hours, ladders

-- event bus & workflows
agents.events              (id BIGSERIAL, type, employee_id, payload JSONB, dedupe_key UNIQUE,
                            status, locked_at, created_at)
agents.watch_cursors       (source_table PK, last_seen_at, last_seen_id)
agents.workflows           (workflow_id PK, scenario_id, employee_id, business_date, state,
                            context JSONB, next_action_at, attempts, idempotency_key UNIQUE,
                            created_at, closed_at, outcome)
agents.workflow_steps      (id, workflow_id FK, step, from_state, to_state, decision JSONB, created_at)

-- communication
agents.agent_messages      (msg_id PK, workflow_id, from_agent, to_agent, capability,
                            payload JSONB, reply JSONB, latency_ms, error, created_at)
agents.notifications       (id, workflow_id, recipient_employee_id, role, channel, title, body,
                            dedupe_key UNIQUE, status[queued|sent|read|acked|failed], sent_at, read_at)

-- governance
agents.audit_log           (id, actor, action, target, details JSONB, created_at)  -- append-only
agents.llm_calls           (id, workflow_id, purpose, model, prompt_hash, tokens_in, tokens_out,
                            latency_ms, ok, created_at)
agents.memory              (employee_id, key, value JSONB, expires_at)               -- e.g. lateness streaks
```

### 7.1 DB role (this is what enforces "agents don't affect the DB")

```sql
CREATE ROLE officehub_agent LOGIN PASSWORD '***' NOINHERIT;
GRANT USAGE ON SCHEMA public TO officehub_agent;
GRANT SELECT ON crc6f_table12s, crc6f_table13s, crc6f_table14s, crc6f_hr_leavemangements,
               crc6f_permissions, crc6f_compensatoryrequests, crc6f_hr_holidayses,
               crc6f_hierarchies, crc6f_hr_login_detailses, crc6f_hr_loginactivitytbs,
               crc6f_hr_timesheetlogs, crc6f_hr_projectheaders, crc6f_hr_taskdetailses,
               crc6f_hr_assetdetailses, employee_shift_settings, shift_presets
            TO officehub_agent;                       -- SELECT only. No INSERT/UPDATE/DELETE.
GRANT USAGE, CREATE ON SCHEMA agents TO officehub_agent;
GRANT ALL ON ALL TABLES IN SCHEMA agents TO officehub_agent;
ALTER ROLE officehub_agent SET statement_timeout = '5s';   -- agents can never hold long locks
```

Notes:

- RLS on the existing tables uses `USING (true)` policies, so `SELECT` works for this role. Verify this in staging.
- Do **not** grant `crc6f_hr_login_detailses.crc6f_password` access. Use column-level grants on that table: `GRANT SELECT (crc6f_userid, crc6f_accesslevel, crc6f_user_status, crc6f_username) …`.
- Connect through the Supabase **session pooler** connection string with this role, using `psycopg`, which is already in `requirements.txt`. Keep the pool small (≤ 5 connections).
- Read load: one batch query per tick per scenario (not per employee), all on columns that already have indexes (`crc6f_date`, `crc6f_employeeid`, `crc6f_status`, `crc6f_startdate/enddate`).

---

## 8. Integration points: how users see it without touching existing code

| Surface | How | Touches existing code? |
|---|---|---|
| Real-time toast / bell | Agent service → `POST {SOCKET_SERVER_URL}/emit` with event `agent:notification` to the employee's room | **No.** It uses the existing endpoint. |
| Notification feed | New page **"AI Agent Center"** + a bell panel that read the agent API (`/agents-api/notifications`) | **Additive** frontend files only (new `pages/agentCenter.js`, `features/agentApi.js`), plus one nav entry behind a feature flag |
| Manager actions | "Acknowledge", "Mark as excused", "Snooze" buttons write to `agents.*` only | No |
| Email | Agent service sends through its own SMTP config (same mailbox credentials as `mail_app.py`, separate code) | No |
| Admin console (L3) | scenario toggles, shadow mode, thresholds, workflow timeline (the sequence-diagram view from the architecture image), agent-message log, LLM cost | New page |
| Auth | The agent API verifies the **same JWT** the app issues (shared `JWT_SECRET`, verify-only) and applies L1–L4 rules: L1 sees own items, L4 sees team, L2 sees reports, L3 sees all | No |
| Deployment | New PM2 app `vtab-agents` (single instance, port 5100) + one nginx `location /agents-api/` block | Config only |

**Actions that change HR data** (for example "auto-apply LOP", "mark half-day", "reassign task") are **out of scope until Phase 4**. Even then, they go only through the app's **existing REST APIs**, never direct SQL, and only after a human clicks Approve in the Agent Center. Each one is logged in `agents.audit_log`. The agent DB role never gets write access to app tables.

---

## 9. Safety, reliability and rollout controls

1. **Shadow mode (mandatory for the first 1–2 weeks).** Every scenario runs, decides and logs, but sends nothing. Compare its decisions against what actually happened, and review false positives with HR before enabling each scenario.
2. **Kill switches:** `AGENTS_ENABLED`, per-agent `enabled`, per-scenario `enabled` / `shadow_mode`. These are config only and need no redeploy.
3. **Idempotency:** every workflow and notification has a unique dedupe key, so a restart or double tick can never double-notify.
4. **Single-runner guarantee:** the scheduler takes a Postgres advisory lock (`pg_try_advisory_lock`) on each tick, so two agent instances can never both run the 10:15 sweep. This avoids the problem the existing in-Flask schedulers likely have (§1.3).
5. **Rate limits and quiet hours:** at most N notifications per employee per day; nothing outside working hours except EOD digests to managers.
6. **Shift-logic parity tests:** `agents/domain/shift.py` re-implements `_resolve_employee_shift`, `_is_late_login_for_shift` and work-week handling. A test suite feeds the same fixtures to both implementations (importing only the pure functions) and fails CI if they diverge.
7. **LLM guardrails:** tools are read-only, output is schema-validated, there is a timeout and a deterministic fallback, the LLM never decides an escalation alone, PII is minimised (employee ID + first name only in prompts), and every call is logged in `agents.llm_calls` with cost.
8. **Observability:** a `/agents-api/health` endpoint, per-tick metrics (employees scanned, events, workflows open, p95 agent latency), and an error budget alert to L3.

---

## 10. Code layout (new folder, nothing else modified)

```
agents/
  main.py                 # process entry: scheduler + watcher + worker + API
  config.py               # env, feature flags
  db/
    pool.py               # psycopg pool with officehub_agent role
    readonly_repo.py      # ALL queries against crc6f_* live here (SELECT only)
    agent_repo.py         # agents.* reads/writes
    migrations/001_agents_schema.sql, 002_role_grants.sql
  domain/
    shift.py              # read-only port of shift/grace/work-week logic
    calendar.py           # holidays, working days, IST handling
  bus/
    events.py             # event types (Pydantic), Postgres queue
    router.py             # agent-to-agent message router + logging
    registry.py
  detection/
    clock.py              # per-minute ticks (APScheduler, already a dependency)
    change_watcher.py     # cursor polling on created_at/updated_at
  supervisor/
    supervisor.py         # scenario routing, planning, delegation
    workflow_engine.py    # durable state machine, timers, rechecks
    scenarios/            # one file per scenario: att_01_missing_checkin.py, …
  agents/
    base.py               # BaseAgent: capabilities, tools, reason()
    attendance.py  leave.py  permission.py  employee.py  policy.py
    timesheet.py   project.py  communication.py  analytics.py  asset.py  onboarding.py
  llm/
    provider.py           # adapter (Gemini today, swappable)
    prompts/              # versioned prompt templates
  api/
    app.py                # Flask :5100 — notifications, workflows, console, health
  tests/
    test_shift_parity.py  test_att01_scenarios.py  fixtures/
frontend (additive):
  pages/agentCenter.js   features/agentApi.js   features/agentSocket.js
deploy (additive):
  ecosystem entry "vtab-agents", nginx location /agents-api/
```

Python stack: reuse what is already in `requirements.txt` (Flask, APScheduler, psycopg, requests, PyJWT, python-dotenv) and add only **pydantic**. LangGraph is optional. The durable workflow engine above is about 300 lines over Postgres and is easier for your team to debug. Adopt LangGraph later only if the reasoning graphs for `UNK-*` cases grow complex.

---

## 11. Delivery phases

| Phase | Scope | Exit criteria |
|---|---|---|
| **P0: Foundation** (≈1.5 wks) | `agents` schema + read-only role, process skeleton, registry, router with message logging, workflow engine, clock + watcher, Communication agent (socket + in-app feed), Agent API + JWT, PM2/nginx entries, shift parity tests | Health green; a role-permission test proves `UPDATE crc6f_table13s` fails; parity tests pass |
| **P1: Attendance core** (≈2 wks) | Attendance, Leave, Permission, Employee, Policy agents; **ATT-01** end to end (remind → recheck → L4 → L2/L3 → resolve); Agent Center feed for employees and managers; **shadow mode 1 week**, then live | ATT-01 false-positive rate < 2% in shadow review; zero duplicate notifications |
| **P2: Leave & Permission intelligence** (≈2 wks) | ATT-02/04/05, LEV-01/02/03, PRM-01/02; LLM message composer and NEEDS_HUMAN summaries; admin console (toggles, thresholds, timeline) | HR signs off on each scenario in shadow mode before live |
| **P3: Timesheet, Projects, Assets, Onboarding, Analytics** (≈2–3 wks) | TS-01/02/03, PRJ-01, AST-01, ONB-01, EOD digest per shift preset, weekly trends | EOD digest delivered for 5 consecutive days without error |
| **P4: Human-approved actions** (optional) | "Approve suggested action" buttons that call existing APIs (for example apply a half-day on the employee's behalf, reassign a task); "Ask the Supervisor" natural-language queries over agent findings | Every action audited; no direct DB writes |

---

## 12. Decisions to confirm with your lead before starting

1. **Escalation ladder and timings:** remind at grace end, L4 at +15 min, L2/L3 at +45 min? Does a **pending** leave suppress escalation? (Recommended: yes, and nudge the approver instead.)
2. **Channels:** in-app + socket only at first, or email from day one? WhatsApp/SMS later?
3. **Source of truth for hierarchy:** `crc6f_hierarchies` table or `backend/storage/team_hierarchy.json`? Both exist.
4. **LLM provider:** keep Gemini (key already present) or standardise on another provider? The adapter makes this a config switch.
5. **Permission for the Supabase DB role:** someone with Supabase owner access must run the role/grant script once.
6. **Shadow-mode reviewer:** who in HR signs off each scenario before it goes live?
