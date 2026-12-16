# 03 — Self-Learning Agents: What Is Implemented, and How

*Document 3 of 3. Companion to [`01_SELF_LEARNING_AGENTS_PLAN.md`](01_SELF_LEARNING_AGENTS_PLAN.md) (architecture/catalog) and [`02_LEARNING_MECHANISM_IMPLEMENTATION.md`](02_LEARNING_MECHANISM_IMPLEMENTATION.md) (learning mechanism design). Those two documents are the *plan*; this one is a verified map of the *code that exists today* — file by file, with what each piece actually does. Based on the codebase as of 2026-12-08, all 91 tests in `agents/tests/` passing. Sections 1 to 9 describe the original build; section 10 covers what was added on 2026-12-08.*

---

## 1. One-paragraph summary

Everything in Documents 1 and 2 is implemented. The agent layer still only watches and talks to people — it never writes to the app's own tables, and no learned change reaches production until a named L3 approves it in the Operations Room. What's new on top of the original 5 scenarios: 23 more scenarios (28 total), a `LearningAgent` that computes per-employee/team thresholds from history with a statistical validation gate, an outcome-tracking layer that turns closed workflows into measurable facts, and a Supervisor-level correlation step that bundles related problems into one notification instead of several. The LLM still never decides anything — it only writes the wording of messages.

---

## 2. The three-layer architecture, as built

```
┌─────────────────────────────────────────────────────────────────┐
│  Tick loop (agents/core/runtime.py)                              │
│  Every tick_seconds, holds a DB advisory lock, runs supervisor   │
└───────────────────────────┬───────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│  Supervisor (agents/core/supervisor.py)                          │
│  Opens a workflow per detected situation, drives it through a    │
│  state machine (DETECTED → REMINDED → ESCALATED_* → DONE),       │
│  logs every step. correlate() bundles related open workflows     │
│  for the same person before an escalation goes out.              │
└───────────────────────────┬───────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│  28 scenarios (agents/scenarios/catalog.py)                      │
│  Each: detect(...) → ask a specialist → notify → transition      │
└──────┬──────────┬──────────┬──────────┬──────────┬───────────────┘
       ↓          ↓          ↓          ↓          ↓
  attendance   leave     permission  employee   policy / work /
  .py          .py       .py         .py        analytics / learning
  (specialists, agents/specialists/*.py — deterministic rule ladders,
   SELECT-only against the app's HRMS tables via readonly_repo.py)
```

Nothing here changed shape from Document 1's design. What's new is the **learning** specialist and the data it reads/writes, covered in §4–§6 below.

---

## 3. The 28 scenarios — what actually runs

File: [`agents/scenarios/catalog.py`](agents/scenarios/catalog.py) (950 lines). Every scenario is a class with `id`, `name`, `description`, `defaults`, and a `find`/`step` pair — the same shape the original `ATT-01` used.

| Tier | Scenarios | Status |
|---|---|---|
| 1 — fixed rules | `ATT-01`, `ATT-02`, `PRM-01`, `LEV-01`, `EOD-01` | shipped before this plan |
| 1 — fixed rules | `TS-01..04` (client-side), `LEV-03`, `EMP-02`, `COMPOFF-01`, `ASSET-01`, `ONB-01` | ✅ built |
| 2 — pattern/history | `ATT-03`, `ATT-04`, `PRM-02`, `LEV-02`, `LEV-04`, `TS-05`, `TS-06`, `PRJ-02`, `PRJ-03`, `EMP-01`, `EMP-03`, `POL-01`, `POL-02`, `ANL-02`, `ANL-03`, `FACEAUTH-01` | ✅ built |
| 3 — cross-signal/predictive | `PRJ-01` (milestone risk), plus `supervisor.correlate()` used by `ATT-01`/others | ✅ built |
| learning | `LRN-01` — the nightly learning cycle itself | ✅ built |

That's 29 classes total (Document 1 estimated "~28"). Every one has a test in [`agents/tests/test_scenarios.py`](agents/tests/test_scenarios.py) or [`agents/tests/test_new_scenarios.py`](agents/tests/test_new_scenarios.py), in the same facts-in/decision-out shape as the original `ATT-01` test.

---

## 4. The read-only data layer — what each new method backs

File: [`agents/db/readonly_repo.py`](agents/db/readonly_repo.py) (abstract `ReadOnlyRepo`, `PostgresReadOnlyRepo`, `CachedRepo`) and [`agents/db/demo_repo.py`](agents/db/demo_repo.py) (`DemoReadOnlyRepo` for the no-DB demo mode).

| Method | Backs |
|---|---|
| `attendance_history(employee_id, days, end)` | `ATT-03`, the learning agent's arrival-delay observations |
| `leave_decisions_history(manager_id, days, end)` | `LEV-04` (repeat rejections) |
| `permission_history(employee_id, days, end)` | `PRM-02` |
| `task_velocity(scope_id, weeks, end)` | `PRJ-01`, `PRJ-02` |
| `leave_balance(employee_id)` | `LEV-03` |
| `compoff_balance(employee_id)` | `COMPOFF-01` |
| `assets_for(employee_id)` | `ASSET-01` |
| `onboarding_status(employee_id)` | `ONB-01` |
| `faceauth_failures(day)` | `FACEAUTH-01` |

All nine are `SELECT`-only, same safety model as every pre-existing method — confirmed by reading the Postgres implementation directly; no new grant was needed (`agents/db/migrations/002_agent_role.sql` already covers the whole `agents`-owned schema, and the agent's own tables it writes to live in schema `agents`, never the app's).

---

## 5. The learning mechanism — how a threshold actually gets learned

File: [`agents/specialists/learning.py`](agents/specialists/learning.py) + [`agents/domain/learning_stats.py`](agents/domain/learning_stats.py) (the bootstrap-CI and split-half math).

### 5.1 What's being learned right now

The mechanism is generic — adding a new learnable threshold is adding one entry to a `TARGETS` list — but **today only two are wired up**:

| Target | Scope | What it observes |
|---|---|---|
| `ATT-01.grace_minutes` | per employee | minutes between shift start and first check-in |
| `ATT-02.after_shift_end_minutes` | global | minutes past shift end at check-out, pooled org-wide |

This matches Document 2's worked example (§5) exactly — it's not a placeholder, it's the real computation, just scoped to the two thresholds the docs used as the worked case. Extending it to more scenarios (e.g. `PRM-02`'s overrun threshold) is config, not architecture.

### 5.2 The nightly cycle, end to end

Runs as scenario `LRN-01` (`agents/scenarios/catalog.py:902-920`) at 02:00 by default — reusing the existing tick/scenario scheduler, exactly as Document 2 §3.4/§8 specified ("one process, one schedule, no new scheduler"):

1. **`derive_outcomes()`** — for every workflow that closed since the last run, writes one row to `agents.workflow_outcomes`: was it delivered, did the person respond, was it resolved without escalation, did it need a manager/admin, how long did it take, did it recur within the scenario's recur window. Then rechecks any row whose recurrence window has now passed.
2. **`recompute()`** — for each `(scenario, param, scope)` target:
   - Splits history into a **training window** (default 42 days minus the held-out tail) and a **validation window** (default last 14 days) — the candidate value is computed only from training, never validation.
   - Requires ≥20 training samples and ≥10 validation samples, or nothing is written at all.
   - Computes the candidate via the target's statistic (90th percentile for both current targets) and a **bootstrap confidence interval** (1000 resamples, 90% CI) — not the original draft's `1 − stddev/mean` ratio Document 2 rejected.
   - **Gate 1 (distinguishable):** if the current live value falls inside the candidate's CI, stop — it's noise, not a real drift.
   - **Gate 2 (meaningful):** if `|candidate − current| < min_delta` (5 minutes by default), stop — statistically different isn't the same as worth changing.
   - **Gate 3 (Stage A — structural):** splits the training window itself in half and requires both halves to agree within tolerance. Catches a candidate that's really a mid-window shift-time change, not a stable pattern.
   - **Gate 4 (Stage B — outcome, once enough history exists):** replays the validation window's actual arrival/checkout times against both the current and candidate threshold, using each scope's real escalation rate to project how many escalations each would have produced. The candidate is only accepted if it doesn't make either number worse (5% tolerance). `policy.evaluate` is pure/deterministic, so the "replay" is an exact recomputation, not a simulation.
3. Only a candidate that clears **all four gates** gets written to `agents.learned_parameters` and a human-readable row in `agents.suggestions`, with the reasoning spelled out in plain English (e.g. *"Based on 34 check-ins over 4 weeks... 22% of this employee's ATT-01 cases reached manager escalation... replaying the same period with 22 minutes would have resolved the majority automatically."*).

### 5.3 What happens to a suggestion

- It sits as `status = 'pending'` until an L3 acts on it in the Operations Room's **Suggestions** tab (`pages/agentOps.js`).
- **Approve** → `LearningAgent.decide(approve=True, by=<employee_id>)` → writes the value into `agents.scenarios.settings` via the *exact same* `store.upsert_scenario(...)` call a manual admin edit uses. A learned change and a hand-typed one are indistinguishable in the audit trail, as Document 1 §5.1 required.
- **Reject** → the row is marked `rejected`; nothing changes; the same candidate won't be re-suggested for a cooldown period (30 days by default) so L3 isn't nagged about something they already said no to.
- Per-employee learned values are stored as `learned_overrides` inside the scenario's own settings JSON (not a separate table per employee), and there's a `revert_override` capability to remove one back to the default rule — this is additional to what the docs specified, added for operability.
- Both endpoints (`GET /agents-api/learning/suggestions`, `POST /agents-api/learning/suggestions/<id>/decide`) are gated `@require("l3")` **in the API itself**, not just hidden in the UI — matching Document 1 §8's "L4 never approves or configures anything... checked server-side, not just hide the button."

---

## 6. Correlation — the Tier-3 "predict before the threshold is crossed" piece

File: [`agents/core/supervisor.py:130`](agents/core/supervisor.py), method `correlate(employee_id, day, days=7)`.

Before a scenario escalates past L2, it can call `correlate()` to pull every other open/recent workflow for the same person in the last week, across *all* scenarios. A late check-in notification then reads "also true this week: 2 permission overruns, 1 pending leave" instead of three separate pings landing on a manager's phone. This is additive — it doesn't touch the state machine, it just enriches the `ctx` passed into `communication.notify`, exactly as Document 1 §5.5 specified.

`PRJ-01` (milestone risk from task velocity) is the other half of "tier 3": it flags a deadline is at risk from the trend in tasks-closed-per-week, before the deadline itself is missed — again, a statistics-based projection, not a forecasting model.

---

## 7. Safety and governance — what actually enforces "humans decide"

| Guarantee from Document 1 §8 | Where it's enforced in code |
|---|---|
| A learned value never goes live without a named human decision | `LearningAgent.decide()` raises if `by` is empty; `approve=True` is the only call site that writes a scenario setting as a result of learning |
| Every suggestion is explainable | `reason` (plain English) and `evidence` (the numbers) are both `NOT NULL` columns on `agents.suggestions` |
| No action on sparse/unvalidated data | Four-gate check in `recompute()` — min samples, CI distinguishability, min delta, Stage A/B validation — all four must pass or nothing is written |
| L4 never approves or configures anything | `@require("l3")` decorator on both learning endpoints in `agents/api/app.py`, checked server-side |
| Rollback is trivial | Rejecting a suggestion changes nothing; reverting an approved one is `revert_override()` or another manual scenario edit — both already-existing code paths |
| Whole layer is removable | Every new table lives in schema `agents`; `DROP SCHEMA agents CASCADE` removes it all, same as before this plan |
| New scenarios start live (changed 2026-12-09) | `runtime.py` seeds every scenario with `shadow_mode=False` in production and moves old `shadow_mode=true` rows to live once (marker `migration.shadow_off_v1`). Global shadow (`AGENTS_SHADOW_MODE=true`) is the only way to watch without delivering. See section 12 |

---

## 8. What this system does **not** do

Worth stating plainly, since "self-learning" and "intelligent" invite more than what's built:

- **No LLM decision-making.** The LLM used by `agents/llm/` only phrases notification text. Every detection, escalation, and threshold change is a plain rule or a statistic you can read line by line — this is Document 1's Tier 4 ("autonomous judgment"), explicitly out of scope.
- **Nothing learned is ever applied automatically.** A suggestion is a row waiting for a click. If no L3 reviews it, behavior doesn't change.
- **Learning is currently scoped to two thresholds** (`ATT-01.grace_minutes`, `ATT-02.after_shift_end_minutes`), not all 28 scenarios — the mechanism generalizes, but each new target has to be added to the `TARGETS` list deliberately.
- **Prediction = trend extrapolation from logged history**, not a trained forecasting model. "Milestone at risk" and "also true this week" are both straightforward statistics over data the app already logs, not a black-box prediction.
- **It can't invent a new kind of problem.** It only ever reasons inside the scenarios that have been written (28, plus the 56 in section 10).

---

## 9. One documentation gap, no code gap

[`agents/README.md`](agents/README.md) still describes only the original 5 scenarios and doesn't mention the Learning Agent, the Suggestions tab, or the other 23 scenarios that are actually running. The code, schema, tests (79/79 passing), and safety gates are all current — only that one file is stale.

---

## 10. Added on 2026-12-08: real data and 56 more checks

### How it reads your data

[`agents/db/supabase_repo.py`](agents/db/supabase_repo.py) reads the app's Supabase database over its REST interface.

- It only makes `GET` requests. It has no code that inserts, updates or deletes.
- It reads a fixed list of tables and columns, and never the password column.
- Cases, answers and messages are held in the agent service's memory. They are lost when it restarts.
- It uses the app's own service key, which is technically able to write. A read-only key would need a database change, so none was made.
- Days an admin marked by hand hold placeholder times, so their times are ignored.

### What was added

[`agents/scenarios/extended.py`](agents/scenarios/extended.py) holds the checks. [04_SCENARIO_CATALOG.md](04_SCENARIO_CATALOG.md) lists each one, and says where a check is narrower than its catalog wording. They run only with the real-data reader. Their messages have a separate daily allowance, so they do not use up the original reminders' limit.

Seven of them ask for a reason: late arrival, leaving early, overdue task, unlogged hours, project past its end date, tasks due during leave, and rejection without a reason. The person picks from a list and may add a note. The note is visible to the author, their manager, L2 and L3.

### How to start and test

```powershell
python start_agents.py --now
```

**Changed 2026-12-09.** This starts on real Supabase data and runs **live**: people receive the in-app notifications each check is meant for, and email stays off. To watch without delivering anything, set `AGENTS_SHADOW_MODE=true` first. The `--test` recipient option is gone, and the service stops with the reason if Supabase is not configured (it never falls back to demo data). `python start_agents.py --demo` is a development-only option.

### Verified

One run on real data: 84 scenarios, no errors, 135 messages prepared and all held back, 39 database requests and all of them `GET`. The question popup was checked in a browser with the server calls stubbed, not with a signed-in user.

### Limits and known problems

- Real hierarchy has only 2 rows, so most alerts meant for a manager go to administrators.
- Hourly rates and project estimates are empty, so cost checks cannot work.
- Many sessions are exactly 10 hours, which looks like auto check-out. Unlogged hours may be overstated on those days.
- **Existing problem, not changed:** rules meant to raise a case once a week or month (for example `ATT-03`) raise a new one every day, because the duplicate guard in `Supervisor.start_workflow` includes the date. The new checks have their own repeat window.
- **Existing problem, not changed:** the original Postgres reader expects different formats from your real data (task assignees, project manager names, login IDs, asset IDs). Only the new reader handles them.
- Next step, not built: agents that remember how problems were fixed and learn from it across every module. See [06_LEARNING_FROM_CORRECTIONS_PLAN.md](06_LEARNING_FROM_CORRECTIONS_PLAN.md).
- Backend security: a record-only caller check was added ([05_SECURITY_FIX_PLAN.md](05_SECURITY_FIX_PLAN.md)). Nothing is blocked yet.

## 11. Added on 2026-12-09: learning from corrections (06 plan)

The crucial missing piece was the loop after the alert. The agents used to message and escalate, but they never checked whether the problem was actually fixed. So they could only learn thresholds, never what help works. This is now built for every module:

- **Watch and re-check.** After informing, a case waits in `WATCHING`. The agent re-runs the same check on the case's business date until the fix window ends. It then closes the case with a real result (`FIXED`, `RESOLVED_ITSELF`, `EXPLAINED`, `NOT_APPLICABLE`, `NOT_FIXED`, `ESCALATED_UNFIXED`).
- **Help, not just a nudge.** Each issue type has an adapter (`agents/learning/adapters/`, 8 module files). An adapter defines how to verify the issue, which features to record, the fix types, the fix window, the escalation path and the button set. The popup shows a likely cause, a deep link and *Fixed it / Not applicable / Remind me later*.
- **Experiences.** Each closed case writes one structured row (no free text), with button presses recorded alongside. A 14-day recurrence check runs afterwards.
- **Learners.** These propose playbook entries for the usual fix, the better assist variant, delivery timing, escalation wait, threshold, prevention and retirement. Gates are 8 cases from 5 people (3 for a team), Wilson separation, a held-out newest-third check and a 30-day cool-off after a rejection. In a noise simulation, 1 false proposal came from 150 random histories, and planted patterns were found.
- **Playbook.** Only an L3 approves. Entries are versioned and the version is stamped on every new case. Scope order is employee > team > global > family. Entries can be retired.
- **Storage.** No app DB changes. The agents' own memory is a local SQLite file (`agents/data/agents_memory.sqlite3`), written through on every change. Postgres users can run `005_experience_schema.sql` instead.
- **New checks.** H13 (time logged over the shift) and K15 (a timer running past shift end; unavailable on Supabase data, see section 12). New scenario LRN-02 is a weekly L3 note. The scenario count is now 29; the original 28 keep their behaviour.
- **UI.** The popups have assist buttons. The Operations Room has an *Experience* tab (funnel, measures, alert quality) and a *Playbook* tab for L3 (review, retire, learn now, per-module switches).
- **Tests.** 141 tests pass (`py -3 -m unittest discover -s agents/tests -t .`), including the golden EMP015 case, verify paths, SQLite restart, API permissions and learner simulations.

---

## 12. Production real-data hardening (2026-12-09)

The learning-from-corrections layer from section 11 was completed for production on real Supabase data. Full requirement-by-requirement report with evidence: [07_PRODUCTION_REAL_DATA_REPORT.md](07_PRODUCTION_REAL_DATA_REPORT.md).

- **Real data only.** The service stops at startup, with the reason, when `AGENTS_DATA_SOURCE` is not set or Supabase is not configured. It never falls back to demo data. The table and column allowlist is unchanged.
- **Read only.** The agents send GET requests only. A read-only database credential is supported (`AGENTS_SUPABASE_READ_KEY`, role script `agents/db/migrations/006_supabase_readonly_role.sql`, `AGENTS_REQUIRE_READONLY_KEY=true` to insist on it). Until a DBA creates that role the service still works with the privileged key and says so in its log and in `/health`.
- **No pilot or test mode.** `AGENTS_PILOT_RECIPIENTS`, `AGENTS_TEST_RECIPIENTS`, the `--test` option and the K15 audience restriction were removed. Alerts reach the people each check is meant for. Global shadow is off by default.
- **Fresh verification.** Before a correction is verified, both read caches are dropped, so the check sees the data as it is now.
- **Fix types only with evidence.** A fix type is named from the rows before and after, or when the check itself is the fix. Otherwise it is recorded as `unknown`. Notices with nothing to fix are recorded as `unverified`.
- **K15** is unavailable: task timers are kept in a local backend file, and no Supabase table holds them (50 tables checked). H13 no longer reads that file, and has no prevention precursor for now.
- **Team scope** is a team key (`team:<manager id>`) taken from the reporting hierarchy, never a bare manager id and never the person a message was sent to.
- **More checks are verified:** P11, Z2, O6, A16 and D4 now re-check the data. Only S3, M5, P14 and the three digests stay unverifiable.
- **Backups.** The agent memory file is copied every 24 hours (checked, newest 14 kept): `python -m agents.db.backup`.
- **Tests.** 218 pass (`python -m pytest agents/tests`), including 22 for the digest and 22 for critical batching in section 13.

---

## 13. Administrators' daily digest (2026-12-09)

On the first real cycle one L3 administrator would have received 88 separate messages. The administrator audience now gets a prioritised daily digest. Details and the list of categories: `agents/README.md`, section "Administrators' daily digest".

| Requirement | Done |
|---|---|
| Critical alerts stay immediate | F4 (failed sign-ins), F5 (inactive account can sign in), Q6 (self-approved request) are delivered at once |
| Data integrity and access reviews | R5, S5, O4, A9, R7, G3 are in the digest, listed first as "High priority" |
| Aggregate by scenario, person and severity | One entry per scenario and person, with a count of how many times it was raised |
| Deduplicate across cycles | The same case raised on several days is one entry; a notice is in exactly one digest (status `held`, then `digested`) |
| One digest per day | `DIG-01` at 09:00, one note per administrator; a quiet day sends nothing |
| Links to the cases | The popup opens Operations Room, Digest tab; every case opens its drawer |
| Review tracking | *Mark reviewed* and *Assign to* (assignee must be an active L2/L3); kept in the agents' memory |
| A digest never resolves a case | Reviewing and assigning change no workflow, outcome or experience record (tested) |
| Learning data preserved | Every case keeps its own workflow and experience record |
| No change to HRMS data | GET only, no app table changes (tested) |
| First-start watermark | For 10 minutes every admin notice is held, then one summary with critical cases at the top; nothing is discarded; the window survives a restart |

Real-data run (read-only, nobody notified): 88 administrator messages became 84 held notices and one digest for each of the 4 administrators, with the critical case (F5) first. A third cycle produced nothing new.

Not changed: time-sensitive escalations (ATT-01, ATT-02, PRM-01, LEV-01), weekly notes (LRN-02, ANL-02, ANL-03), and everything sent to employees and managers. Email stays off.

Known limits: there is no cap on how many *critical* notices can arrive at once after the first start (a burst of new inactive accounts would be sent one by one); the Digest tab and popup link are written and syntax-checked but need `npm run build` and a look in the browser; the critical/high lists are a first proposal for the HR owner to confirm.

### Critical alert batching (added to DIG-01)

| Requirement | Done |
|---|---|
| 60-second window, configurable | `AGENTS_CRITICAL_BATCH_SECONDS`; 0 turns the wait off |
| Grouped by administrator and category | One message per administrator and category; a single alert is sent as itself |
| Keep case id, severity, employee, link | Every item in the batch keeps all four; the Digest tab lists the batches with live state, review and assign |
| Emergencies and urgent escalations not delayed | `AGENTS_EMERGENCY_SCENARIOS` (default F4); ATT-01, ATT-02, PRM-01, LEV-01 are never batched |
| Deduplicate by workflow id | One entry per workflow; same words are not sent again; a material change or a genuine escalation (`..._unfixed`) is sent once |
| Persist and recover | Status `batching` and the start time are in the SQLite memory; the window survives a restart |
| No duplicate across workers; idempotent | Atomic claim (`batching` to `sending`), delivery key built from the exact notices in the batch, stuck claims returned after 5 minutes |
| Escalation and case state | Existing escalation rules untouched; delivery and review never close a case |
| Safety | GET only, no HRMS write, experiences untouched, email off, existing digest and Operations Room kept |

Real-data run (read-only, nobody notified): 4 critical F5 notices waited, were still waiting at 30 s, and went out after the window as 4 messages (one per administrator, each a single alert so sent as itself). 80 routine notices stayed in the digest. Later ticks sent nothing new. 74 GET requests, 0 errors.

Decision to confirm: F5 (inactive employee can still sign in) is batched, not an emergency. Set `AGENTS_EMERGENCY_SCENARIOS=F4,F5` to make it immediate.

## 14. Added on 2026-12-09: the remaining scenarios (11 plan) and the gap analysis (09)

All 42 scenarios in section 6 of the 11 plan, the five intern checks, the knowledge layer and the 09 gaps
are built. Item by item, with the file and the test for each: [12_SCENARIOS_CLOSURE_REPORT.md](12_SCENARIOS_CLOSURE_REPORT.md).

| Part | What runs |
|---|---|
| Checks | 57 new checks in `agents/scenarios/coverage.py`, plus K15 now running through the feed, all switched off at first (S9 on) |
| Enablers | E1 snapshots in the agents' store; E2 new readers (phases, locations, intern table, role permissions, shift presets, attendance-month markers); E3 read-only backend feed behind a token; E4 drafts with a Copy button; E5 scenario register |
| Knowledge | Policy answers from HR's documents (Y4), letter drafts (Y6) |
| Fix | TS-05 counts the real weekly submit when the feed is on (09 section 23.2) |
| Tests | 265 agent tests, all passing (218 before; 47 new in `tests/test_coverage.py`) |

Still not built, by agreement or for lack of data: onboarding and offboarding (N2, N5-N8, X2-X4, S6, Z4, Z5),
A14, S8, E6 and E3 (bulk upload). The reasons are in the catalogue rows.

## 15. Added on 2026-12-11: learning from real data (13 plan)

Item-by-item report: [14_REAL_DATA_LEARNING_CLOSURE_REPORT.md](14_REAL_DATA_LEARNING_CLOSURE_REPORT.md).

- **Adapters**: every check has one (58 new). 49 of them are cycle-tested and shown as "learning ready" in the Register.
- **Experience rows**: each now carries its source (live, shadow, backfill) and its adapter version. Learners keep the sources apart.
- **Store**: migration 007 adds `learning_runs` and `notice_exposure`. `python -m agents.db.migrate_sqlite_to_pg` copies the SQLite memory to Postgres. Learning on a memory store is refused outside the demo.
- **Nightly upkeep**: notice exposure, retention (24 / 6 / 24 months) and leaver erasure. L3s can also erase on request.
- **Freeze switch**: `LEARNING_FREEZE` or the Learning tab. It stops recompute and apply but keeps recording.
- **Backfill and backtest**: ATT-01, LEV-01 and Q3, off by default (`AGENTS_LEARNING_BACKFILL`).
- **Operations Room**: a Learning tab (coverage and weeks to gate, runs, effect against the shadow baseline, safety). LRN-02 now says how many cases each check has collected toward its gate.
- **Fixed**: an open case is no longer raised twice. A notice held for the admin digest now counts as delivered.
