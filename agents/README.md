# VTAB Agents: multi-agent layer for OfficeHub360

A separate service that **watches** OfficeHub360 and **talks to people**. It never writes to the app's tables. Since the 16 plan it can prepare a change; a person confirms it, and the portal's own route saves it with that person's sign-in.

A **Supervisor Agent** finds situations and opens a workflow for each one. It then hands work to the module sub-agents: Attendance, Leave, Permission, Employee/Hierarchy, Policy, Timesheet, Project, Analytics and Communication. Every agent-to-agent request is logged and shown live in the **Operations Room** (`#/agent-ops`, in the sidebar under Admin Dashboard).

## Safety guarantees

| Guarantee | How it is enforced |
|---|---|
| Existing logic is untouched | The agents run as their own process (`vtab-agents`, port 5100). `backend/` is not modified. |
| App tables cannot be written | The service connects as DB role `officehub_agent`, which only has `SELECT` on app tables. On startup the engine tries a harmless `UPDATE` and **refuses to run unless Postgres says "permission denied"**. |
| New data is isolated | Everything the agents store is in schema `agents`. `DROP SCHEMA agents CASCADE` removes it all. |
| Messages go to the right people only | Global shadow mode is **off** by default (changed 2026-12-09): each check tells the people it is meant for, in the app only, never by email. Set `AGENTS_SHADOW_MODE=true` to watch without delivering. Each person has a daily notification cap. |
| No double runs | The engine runs in one gunicorn worker, and every tick also holds a Postgres advisory lock. |

## Scenarios (v1)

| ID | Situation | What the agents do |
|---|---|---|
| ATT-01 | No check-in after shift start + grace | Check leave, half-day, permission and holiday → remind the employee → recheck → escalate to the team lead / manager → escalate to L2/L3 → close automatically once they check in |
| ATT-02 | Still checked in well after shift end | Remind the employee → inform the manager (the app's midnight auto-checkout stays as the backstop) |
| PRM-01 | Permission ended, employee not back | Remind → inform the manager |
| LEV-01 | Leave starting tomorrow still pending | Nudge the approver (with tasks due during the leave) → escalate to L2/L3 |
| EOD-01 | End of day | Digest for L3 admins |

The timings for each scenario can be edited (`agents.scenarios.settings`). Admins can toggle scenarios on/off and between shadow and live in the Operations Room. **Run a drill** walks the full ladder in about 3 minutes, and every message goes only to the admin who started it.

## Run locally (demo org, no database needed)

```powershell
pip install -r agents/requirements.txt
$env:AGENTS_DEV_AUTH_BYPASS="true"; python -m agents.main
```

Then start the frontend as usual (`npm run dev`) and open **VTAB Agents** in the sidebar. The demo organisation has a late employee, people on leave or permission, a forgotten checkout, and so on. Its times are relative to when the service starts, so activity begins immediately.

To see real-time popups, also run the socket server (`node socket-server/single_server.js`). In the demo, EMP001 and EMP003 receive escalations.

Run the tests:

```powershell
python -m unittest discover -s agents/tests -t .
```

`test_shift_parity.py` runs the app's own shift and grace functions (pulled out of `backend/unified_server.py`) against the agents' copy, so any drift between the two fails the test.

## Production setup

1. Supabase SQL editor (project owner):
   - run `agents/db/migrations/001_agents_schema.sql`
   - run `agents/db/migrations/002_agent_role.sql`, after setting a strong password in it
2. On the server: copy `agents/` to `/var/www/vtab/agents`, then create a venv there and install `requirements.txt`.
3. Create `/var/www/vtab/agents/.env` from `.env.example`:
   - `AGENTS_DATA_SOURCE=postgres`
   - `AGENT_DB_URL` = the Session pooler connection string for `officehub_agent`
   - `JWT_SECRET` / `JWT_ALGORITHM` = the same values as `backend/id.env`
   - `AGENTS_SHADOW_MODE=false` for live delivery (`true` to watch without delivering)
4. Deploy the updated `socket-server/` (it gains an `agent:notification` route), `deploy/nginx.conf` (`/agents-api/`) and `deploy/ecosystem.config.cjs` (`vtab-agents`). Then run `pm2 reload ecosystem.config.cjs`.
5. Check `https://officehub360.vtabsquare.com/agents-api/health`. It should show `read_only_verified: true`.
6. Optional: run with `AGENTS_SHADOW_MODE=true` for a while and review the decisions in the Operations Room first. Email stays off (`AGENTS_EMAIL_ENABLED=false`); set it to `true` only when you decide to send email.

## Chat assistant (L1)

`features/assistant/` answers common questions in the browser. Phrases it does not know go to `POST /agents-api/me/interpret`, which needs the app's login token and asks Gemini only *what the sentence means* (an intent name and a period). Gemini gets the typed sentence, today's date and the previous intent name, never HR records. If the service is off or Gemini fails, the sentence goes to the previous chat as before.

To turn it on, set in `agents/.env`: `AGENTS_ASSISTANT_LLM=true`, `GEMINI_API_KEY`, `JWT_SECRET` and `JWT_ALGORITHM` (the same values as the backend). Free-tier prompts may be used by Google to improve its products.

## Learning from corrections (06 plan)

Every alert is now followed to the end: **detect → help → watch → re-check → record → learn → L3 approves → apply**.

- **Help.** The employee's popup shows a short likely cause, a link to the right screen, and the buttons *Fixed it*, *Not applicable* and *Remind me later* (plus extras per issue, for example *Approved overtime*). The buttons only tell the agent what happened. Nothing in the app is changed.
- **Watch and re-check.** After informing, the case moves to `WATCHING`. The agent re-runs the same check against the app's data (on the case's business date) every `recheck_minutes` until the fix window ends. It then closes the case as `FIXED`, `RESOLVED_ITSELF`, `EXPLAINED`, `NOT_APPLICABLE`, `NOT_FIXED` or `ESCALATED_UNFIXED`. A *Fixed it* press triggers an immediate re-check. If the data still shows the problem, the case is flagged as disputed, not believed.
- **Record.** Each closed case writes one row to `experiences`. That row holds structured features only (numbers, flags, weekday): never names in features, never free text. `assist_feedback` keeps the button presses. After 14 days the agent checks whether the problem came back.
- **Learn.** `learning/learners.py` runs nightly in LRN-01. It proposes playbook entries for the usual fix (likely cause), the better assist variant, the delivery hour, the escalation wait, the alert threshold, prevention (when a precursor exists in the data) and retiring noisy alerts. Every proposal needs 8+ cases from 5+ people (3+ for a team). It also needs a Wilson interval that separates from the alternatives and a check on the newest third of the data held out. Proposals respect a 30-day cool-off after a rejection.
- **Approve.** Only an L3 can approve, reject or retire an entry (*Operations Room → Live channel → Playbook*). Each decision bumps the playbook version, which is stamped on every new case. Scope order is employee > team > global > family.
- **Switches.** `LEARNING_CAPTURE` / `LEARNING_APPLY` turn the whole layer on or off. The per-module switches live in the Playbook tab (by default capture is on everywhere and apply is on for Time Tracker only). A scenario-level `learning` setting overrides both. Variant tests are off unless an L3 sets a share (at most 50%).
- **No pilot list.** There is no pilot or test-recipient mode. Alerts go to the people each check is meant for, in the app only. Learning starts from the first real case.

New checks: **H13** (time logged over the shift in a week, from the timesheet entries) and **K15** (a timer still running past shift end). **K15 is unavailable on Supabase data**: running timers are kept in a local backend file, not in a Supabase table, and the agents read Supabase only, so K15 is switched off and reports nothing. New scenario **LRN-02** sends L3 a weekly note on Mondays at 09:30. It lists proposals waiting, noisy alerts and the funnel. That brings the scenario count from 28 to 29.

**Where the memory lives.** No app tables change. With `AGENTS_DATA_SOURCE=supabase` the agents keep their own state in a local SQLite file (`agents/data/agents_memory.sqlite3`, or `AGENTS_STORE_PATH`). It is written through on every change, so cases, experiences and the playbook survive restarts. With `postgres`, run `db/migrations/005_experience_schema.sql` (schema `agents` only). Demo mode stays in memory.

New endpoints: `POST /me/notifications/<id>/feedback`; `GET /learning/experience` and `GET /learning/quality` (ops, aggregates only); `GET /learning/playbook`, `POST /learning/playbook/<id>/decide`, `POST /learning/playbook/<id>/retire`, `POST /learning/playbook/learn`, and `GET`/`PUT /learning/settings` (L3).

## Changes to existing files (all additive)

- `router.js`: the `#/agent-ops` route and its access check (Admin Dashboard viewers or L2/L3)
- `components/layout.js`: the "VTAB Agents" sidebar link under Admin Dashboard
- `index.js`: loads `features/agentNotifications.js` after the socket connects. It fails silently if the agent service is down.
- `socket-server/index.js`, `socket-server/single_server.js`: a new `agent:notification` case that delivers only to the recipient's room
- `deploy/nginx.conf`, `deploy/ecosystem.config.cjs`: the new service

New frontend files: `features/agentApi.js`, `features/agentNotifications.js`, `pages/agentOps.js`.

## Layout

```
agents/
  main.py, wsgi.py        entry points (engine thread + API)
  config.py               env-driven settings
  core/                   bus (router, base agent), supervisor, runtime/tick loop
  specialists/            the sub-agents
  scenarios/catalog.py    detectors + state machines
  delivery/               templates (popup + HTML email), socket + email channels
  llm/provider.py         optional Gemini wording for escalations (never decisions)
  db/                     read-only repo (SELECT only), agents.* store, local SQLite store, demo org, migrations
  learning/               experiences, adapters per module, assists, playbook, learners (06 plan)
  api/app.py              /agents-api endpoints (JWT from the app)
  tests/
```

## In-app Supervisor (personal assistant layer)

`features/supervisorCompanion.js` (logic) and `features/supervisorUI.js` (popups). It runs in the browser for the logged-in user and works even if the agent service is off. It reads only through the app's existing endpoints and never writes to the database itself.

| Module | When | What the user sees |
|---|---|---|
| Attendance | Not checked in on a working day (not a Sunday, holiday or approved full-day leave) | "Shall I check you in?" On yes, it presses the app's own Check In button, so location, overtime confirmation and errors behave as usual. Snooze 15 min. |
| Time tracker | Just checked in | "What will you work on?" with open tasks, then goes to My Tasks (the user starts the timer) |
| Time tracker | Checked in for 5+ min with no task timer | Reminder to start a task. Snooze 30 min. |
| Time tracker | Friday from 17:00, week not submitted | Week review (hours per day, top tasks, status) with "View week and submit". The user presses SUBMIT. Also available any day from the brain button: **My week**. |
| Inbox | Leave, attendance report or timesheet pending | One summary per day |
| Inbox | Any of these approved or rejected | Popup (rejections stay until closed). The first run only records a baseline. |
| Attendance | First visit of the day | Recap of the last working day: status, times, hours, and any mismatch |

The floating brain button (above the chat bubble) shows today's items and a **Preview the popups** option. "Shown" and "snoozed" state is kept in the browser's localStorage only. Timings are constants at the top of `supervisorCompanion.js`.

### Time Tracker agent (`features/timeTrackerAgent.js`)

It only detects and hands findings to the Supervisor, which delivers them urgent first, one question at a time.

| Code | Situation | Delivery |
|---|---|---|
| T8 | Task timer running while not checked in | Question; repeats after 30 min |
| T6 | Planned time for the running task used up | Question: add 30 min / 1 h, or finish. The plan is asked once per task per day and kept in this browser. |
| T1 / T2 | Tasks overdue or due today; due within 60 min | Card once a day; due-soon card once per task |
| T10 | From 17:00, at least 2 h of attendance has no task logged (not on Fridays) | Card once a day |

The agent never starts, stops or edits a timer, and never submits a timesheet.

## Production real-data mode (2026-12-09)

- **Start:** `python start_agents.py` (real Supabase data, GET only, live, in-app only). It exits with the reason if Supabase or `JWT_SECRET` is missing. `AGENTS_DATA_SOURCE` must be set on purpose; `python -m agents.main` without it exits instead of using demo data.
- **Read-only credential:** a database role with `SELECT` only on the allowlisted tables and columns is the real boundary. `agents/db/migrations/006_supabase_readonly_role.sql` (run by a DBA, generated from the allowlist) creates it and lists checks that must all say `false`. Put its key in `AGENTS_SUPABASE_READ_KEY` and set `AGENTS_REQUIRE_READONLY_KEY=true`. `GET /agents-api/health` shows `database_access` (role, whether it is privileged, never the key).
- **Memory and backups:** the agents' own memory is `agents/data/agents_memory.sqlite3`. A checked copy is made every `AGENTS_BACKUP_HOURS` (default 24) into `agents/data/backups`, newest `AGENTS_BACKUP_KEEP` (default 14) kept. `python -m agents.db.backup` makes one now, `--list` and `--verify FILE` inspect. To restore: stop the service, copy a backup over the memory file, delete its `-wal`/`-shm` files, start the service.
- **Moving the memory to Postgres (13 plan):** run migrations 001-007 on the target, then `python -m agents.db.migrate_sqlite_to_pg` (dry run, counts) and `--apply` (copy; safe to repeat). Then set `AGENTS_STORE=postgres` and `AGENT_DB_URL`. Postgres parity tests run when `AGENTS_TEST_PG_URL` points at a scratch database.
- **Backfill and backtest (13 plan, off by default):** `python -m agents.learning.backfill` (counts), `--apply` (needs `AGENTS_LEARNING_BACKFILL=true`), `--backtest` (learners on older history checked on the newest third; writes nothing).
- **Freeze learning:** `LEARNING_FREEZE=true` or the Operations Room's Learning tab. Recording continues; recompute and apply stop.
- **Verification reads:** before a correction is verified both read caches are dropped. A case that the check still reports is never closed as fixed because someone pressed *Fixed it*.
- **Fix types:** named only with evidence (rows before and after, or a check that is itself the fix). Otherwise `unknown`. Notices with nothing to fix are `unverified`.
- **Tests:** `python -m pytest agents/tests` (218). `agents/tests/test_production.py` covers reads, read-only, fresh verification, startup, shadow migration, the read-only credential and backups.

## Administrators' daily digest (2026-12-09)

Before this, one administrator received a message for every case (88 on the first real cycle). Now:

- **Critical, immediate:** repeated failed sign-ins (F4), an inactive employee who can still sign in (F5), a request approved by its own requester (Q6).
- **High priority, in the digest and listed first:** reporting loops (R5), asset conflicts (S5), approved comp-off not credited (O4), check-in during approved leave (A9), admin access review (R7), sessions left open overnight (G3).
- **Everything else for an administrator is routine:** one digest a day at 09:00 (scenario `DIG-01`), grouped by category, with the people named and the same case raised on several days counted once.
- **Unchanged:** time-sensitive escalations (ATT-01, ATT-02, PRM-01, LEV-01), the weekly learning and analytics notes, and every message to an employee or a manager.
- **First start:** for `AGENTS_DIGEST_BASELINE_MINUTES` (10) all admin notices are held, then ONE summary goes out, critical cases first. Nothing is dropped. Cases found after that follow the rules above. The window is remembered across restarts.
- **Review:** *Operations Room, Digest tab* (L3 only) shows each case with its live state, a link that opens the case, *Mark reviewed* and *Assign to*. Reviewing or assigning records who saw it; it never closes the case. Endpoints: `GET /digest`, `POST /digest/review`, `POST /digest/assign`.
- **Safe:** held notices are stored in the agents' own memory (status `held`, then `digested`). Cases, experiences and learning are untouched. Nothing is written to Supabase.
- **Switch:** `AGENTS_L3_DIGEST=false` returns to one message per case. Demo data keeps direct delivery.

### Critical alert batching (2026-12-09)

Critical alerts for an administrator no longer go out one by one when several arrive together.

- **Window:** `AGENTS_CRITICAL_BATCH_SECONDS` (60). A critical alert (F5 inactive employee can sign in, Q6 self-approved request) or an escalation ("still not fixed") waits up to that long. Related ones leave as **one message per administrator and category** ("Security and access", "Approvals and policy", "Escalations"). A single alert is sent as itself.
- **Never delayed:** security emergencies in `AGENTS_EMERGENCY_SCENARIOS` (default F4, repeated failed sign-ins; add F5 if you want it immediate), and the urgent attendance, leave and permission escalations (ATT-01, ATT-02, PRM-01, LEV-01).
- **Detail kept:** each case keeps its workflow id, severity, employee, and a link that opens it. The batch is listed at the top of *Operations Room, Digest*.
- **No repeats:** a workflow is told once. The same case with the same words is never sent again on later ticks. If the message has materially changed, or a genuine escalation follows, it is sent once more.
- **Restart and workers:** waiting alerts are stored in the agents' memory (status `batching`) with the time they started waiting, so a restart neither loses them nor restarts the window. A batch is taken with an atomic claim (`sending`), so two workers cannot send it, and its message has a fixed idempotency key made from the exact notices in it, so a retry after a crash cannot send it twice. A claim that is never finished is given back after 5 minutes.
- **Cases:** delivery and review never close a case. Escalation stays with the existing rules.

## 11 plan: the remaining scenarios (2026-12-09)

Everything in `11_SCENARIOS_IMPLEMENTATION_PLAN.md` and the gaps in `09_AGENT_GAP_ANALYSIS.md`. The full
item-by-item closure is in `12_SCENARIOS_CLOSURE_REPORT.md`.

* **Checks:** `scenarios/coverage.py` (57 checks, each a small function: facts in, cases out). They are
  installed with the existing ones by `scenarios/extended.py: install()` and **all start switched off**
  (S9 is the exception: it only carries fault reports people make). L3 switches them on in the Operations Room.
* **Snapshots (E1):** `db/snapshots.py`. Daily copies of a few settings and counts in the agents' own store
  (policy rows `snapshot.<name>`, 60 days kept). Today against yesterday gives "what changed", never "who".
* **Read-only app feed (E3):** `backend/agents_feed.py` + `db/app_feed.py`. Timesheet submissions, timers,
  backup status, auth events, allocation types and the deleted-employee archive live in backend files; the
  backend serves minimal fields from them over `GET /api/agents-feed/<name>`, only when `AGENTS_FEED_TOKEN`
  is set there and the request carries it. Off by default. TS-05 then counts real submissions.
* **Drafts (E4):** a case may carry `context["draft"]`; the notification shows it with a Copy button.
  Nothing is sent or saved. Always templates; `AGENTS_LLM_DRAFTS=true` only tidies HR letter wording (Y6).
* **Register (E5):** `scenarios/register.py`, `GET /agents-api/ops/register`, Register tab in the
  Operations Room. `tests/test_coverage.py` fails if 04_SCENARIO_CATALOG.md and the code drift apart.
* **Knowledge:** `knowledge/policy_kb.py` (Y4: HR adds policy text in the Policies tab; the assistant
  answers from it with the source quoted, or says it does not know) and `knowledge/letters.py` (Y6).
* **New API:** `POST /me/policy-answer`, `GET|POST /knowledge/documents`, `POST /knowledge/documents/<id>/retire`,
  `POST /drafts/letter`, `POST /me/asset-fault`, `GET /ops/register`; `/me/questions/<id>/answer` takes `about`.
* **Dry run on real data:** `python -m agents.dry_run` (counts only, nothing delivered or stored;
  `--sample` adds one title per check, which can contain a name).

## 16 plan: changes, prompt box, own scenarios (2026-12-15)

* **Changes:** `core/actions.py` (prepare, confirm, cancel, history) and `core/action_list.py` (the 36 changes). `prepare` saves
  nothing. `confirm` reads the record again, stops if it changed meanwhile, saves through the portal with the person's own
  sign-in, and reads it back. There is no action that deletes or that touches a password. `core/alert_actions.py` gives each alert its buttons.
* **Critical alerts:** `scenarios/critical.py` (20) and `core/watch.py` for when the database or the portal is away.
* **Prompt box:** `core/prompts.py`, `llm/planner.py` (patterns first, then Gemini with names of tables only) and
  `core/safe_query.py`: every question runs in a private in-memory copy that holds only the rows this person may see.
* **Own scenarios:** `scenarios/custom.py` and `llm/scenario_draft.py`. IDs are USR-001 and so on.
* **API:** `GET|POST /me/prompt`, `GET|POST /me/actions`, `/me/actions/<ref>/confirm`, `/cancel`, `GET /ops/actions`, `GET /ops/prompts`,
  `GET|POST /ops/custom-scenarios`, `/draft`, `/preview`, `/<id>/state`, `POST /ops/custom-suggestions/<key>`.
* **Off switches:** `AGENTS_ACTIONS`, `AGENTS_PROMPT_BOX`, `AGENTS_PROMPT_LLM`, `AGENTS_CUSTOM_SCENARIOS`.
* **Tests:** `python -m pytest backend/tests` joins the real portal and the real agents on made-up data in memory.
