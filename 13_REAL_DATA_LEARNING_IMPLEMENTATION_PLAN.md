# 13. Plan: make the agents learn from real people and real data, and store it durably

Date: 2026-12-09. Follows [12_SCENARIOS_CLOSURE_REPORT.md](12_SCENARIOS_CLOSURE_REPORT.md), [07_PRODUCTION_REAL_DATA_REPORT.md](07_PRODUCTION_REAL_DATA_REPORT.md) and [06_LEARNING_FROM_CORRECTIONS_PLAN.md](06_LEARNING_FROM_CORRECTIONS_PLAN.md).

**This is a plan only. Nothing in it has been built or changed.**

## 1. Goal

1. Every scenario the agents raise should record what really happened to the people it concerned: was it fixed, how, how fast, did it come back.
2. From those real records the agents propose better behaviour (thresholds, wording, timing, escalation, retirement). An L3 admin approves each one. Nothing is applied automatically.
3. What is learned is stored in a durable, backed-up place that survives restarts, redeploys and server loss.

## 2. Where things stand (verified in code and in docs 07 and 12)

| Fact | Evidence | Effect |
|---|---|---|
| The learning engine works on controlled data | 72 learning tests pass: gates, outcomes, experience capture, playbook, adapters | The mechanism is sound; the problem is data and coverage |
| Real-data run produced 11 experiences, 3 issue types, **0 proposals** | Doc 07, sections 5 and 6 | Nothing has been learned from real people |
| A proposal needs at least 8 cases from at least 5 people (3 for a team) | `GATES` in `agents/learning/learners.py` | Small volumes never reach the gate |
| 78 adapters exist, for the earlier scenarios | `agents/learning/adapters/` (8 module files) | |
| **61 of the 62 scenarios added in doc 12 have no adapter** (only K6 does) | `adapter_for(sid)` returns nothing, so `capture_on` and `apply_on` return False in `agents/learning/experience.py` | The new scenarios raise cases but record no outcome and learn nothing |
| All 57 new checks start switched off | Doc 12, section 3 | They produce no real cases until switched on |
| The agents' memory is a local SQLite file when the data source is Supabase | `AGENTS_STORE` default in `agents/config.py`, file `agents/data/agents_memory.sqlite3` | One machine, one disk. Backups exist (`agents/db/backup.py`) but it is not a production store |
| A Postgres store exists | `agents/db/pg.py`, migrations 001, 003, 005 | Not yet the store in use with Supabase |
| Learning prevention has no real precursor | Doc 07, section 6 | Needs data not in Supabase (running timers) until the app feed is on |

I did not verify, and the work in section 6.4 must confirm, that checks registered in `agents/scenarios/coverage.py` pass through the same WATCHING and verification path as the original scenarios.

## 3. Principles (unchanged and enforced by tests)

- Read-only against the application. Learning reads the application only through the existing read-only guard. All learning writes go to the agents' own store.
- No application database change.
- No free text in learning records. Numbers, booleans and short codes only (`clean_features`).
- A named L3 approves every proposal. Entries are versioned and can be rolled back.
- A learned value is never stricter than the application's own rule.
- Per-person coaching hints go only to that person.
- Real people are told (section 9) that outcomes are recorded.

## 4. The work in six streams

| Stream | Purpose | Section |
|---|---|---|
| A | A durable production store | 5 |
| B | Adapters for the 61 scenarios that cannot learn yet | 6 |
| C | Getting real cases and real outcomes | 7 |
| D | Making the gates reachable with a small workforce, without lowering safety | 8 |
| E | Privacy, retention and consent | 9 |
| F | Proof on real data, monitoring and kill switches | 10 and 11 |

## 5. Stream A: durable storage

### 5.1 Decision needed: where the agents' memory lives

| Option | What it is | Pros | Cons |
|---|---|---|---|
| **1. Separate Postgres database owned by the agents (recommended)** | A small managed Postgres (the repo already has a deployment guide for DigitalOcean) used only by the agents | Cannot touch application tables at all; point-in-time recovery; can use the existing `PgStore` | One more service to run and pay for |
| 2. `agents` schema inside the Supabase project | Same migrations (001, 003, 005), a separate write role limited to that schema | One platform | The application's database then holds agent writes. This may conflict with "no database changes", so it needs your explicit yes |
| 3. Keep SQLite | Local file with the existing backup job | No new service | One disk, one host, restore is manual, no concurrent access. Not suitable for production |

Recommendation: option 1. Option 3 stays only for the demo and tests.

### 5.2 Steps

1. Provision the store, create an `agents_rw` role that can write only to the agents' own schema, and set `AGENTS_STORE=postgres` plus its connection string. The read-only Supabase key stays a separate credential (`006_supabase_readonly_role.sql`).
2. Add migration `007_learning_coverage.sql` for anything new (section 5.3). Keep migrations idempotent like 001 to 006.
3. Write `python -m agents.db.migrate_sqlite_to_pg`: copy cases, experiences, feedback, playbook, suggestions, learned parameters, snapshots and policy rows, preserving IDs and playbook versions. It must be repeatable and report row counts per table before and after.
4. Store-parity tests: the existing `SqliteRestartTest` cases run against both stores through one parametrized suite. Experience, playbook version and audit rows must read back identically.
5. Backups: managed point-in-time recovery, plus a nightly logical dump. Keep `agents/db/backup.py` for the SQLite fallback only. A restore drill is part of "done" (section 12).
6. The service must refuse to start learning with `learning_apply` on if the store is `memory`, so learned values can never silently vanish.

### 5.3 What is stored (existing, plus small additions)

| Table | Holds | Status |
|---|---|---|
| `agents.workflows` and decisions | Every case and its step history | Exists |
| `agents.experiences` | One row per closed case: issue type, scenario, features (numbers and codes), resolution, fix type, time to fix, recurrence within 14 days, playbook version, team, employee id | Exists (005) |
| `agents.assist_feedback` | Button presses on a notice | Exists |
| `agents.playbook` | Approved, versioned learned entries with scope and evidence | Exists |
| `agents.suggestions`, `agents.learned_parameters` | Threshold proposals and per-person learned values | Exists (003) |
| `agents.snapshots` (policy rows `snapshot.<name>`) | Daily snapshots, 60 days | Exists |
| **New: `agents.learning_runs`** | One row per recompute: time, issue types seen, proposals made, gates that blocked and by how much | To add. Without it, "why nothing was learned" cannot be answered |
| **New: `agents.notice_exposure`** | Per notice: delivered, opened, button pressed, dismissed, no reaction in N days | To add. Lets "ignored alert" learning use real behaviour, not only buttons |
| **New: `agents.experience_source`** column on experiences | `live`, `shadow` or `backfill` (section 7.4) | To add. Keeps the sources separable in every learner |
| **New: `agents.adapter_version`** column on experiences | Which adapter definition produced the row | To add. Lets a changed fix type be traced |

## 6. Stream B: adapters for the 61 scenarios

### 6.1 What an adapter defines (from `agents/learning/adapters/__init__.py`)

Verify mode (`rerun`, `rollup`, `answer`, `outcome`, `none`), the features to remember, the assist text, fix types, fix window, recheck interval, what a person can learn about (`learnable`), a before and after snapshot with a classifier that names the fix from the rows, the escalation audience, buttons, and a deep link.

### 6.2 Fix types must come from evidence

A fix type is recorded only when one of three kinds of evidence exists: rows differ before and after (`classify`), the person's own button, or the check's own condition is itself the fix (`definitive_fix`). Otherwise the fix is `unknown` and no learner uses it. The adapters below follow the same rule. `H13`/`k15_classify` in `agents/learning/adapters/time_tracker.py` is the model.

### 6.3 Proposed adapter for every scenario without one

Module names follow the existing eight files. Mode and fix types are proposals for each module owner to confirm (doc 07, next steps, item 4).

**Attendance and shifts (module `attendance`)**

| ID | Helper | Verify | Fix types (evidence) | Window | Learnable |
|---|---|---|---|---|---|
| A7 | `asked` | answer | `reason_given`; real checkout time entered | 3 d | timing, retire |
| A10 | `digest`-style, no verify | none | none. Privacy: only open and acknowledge are recorded | n/a | retire |
| A13 | `personal` | rerun | `month_submitted` (definitive) | 3 d | assist, timing, escalation_wait, retire |
| A13B | `team_case` | rerun | `report_decided` (definitive: approved or rejected) | 3 d | timing, escalation_wait, retire |
| A15 | `rollup` | rollup | `data_corrected` | 5 d | retire |
| S2 | `rollup` | rollup | `shift_adjusted` (shift row changed) | 5 d | threshold (shift offset), retire |
| S4 | `team_case` | rerun | `leave_moved`, `shift_covered` (compare leave and shift rows) | 3 d | timing, retire |

**Time tracker and tasks**

| ID | Helper | Verify | Fix types | Window | Learnable |
|---|---|---|---|---|---|
| K7 | `personal` | rerun | `blocker_cleared` (task status or due date changes) | 3 d | timing, retire |
| K9 | `asked` | answer | `reason_given` | 3 d | timing, retire |
| K13, K14 | `digest` | none | none. Record whether the draft was copied | n/a | retire |
| K15 | `personal` | rerun | `timer_stopped` (`k15_classify` already exists) | 1 d | timing, prevention |
| H9 | `team_case` | rerun | `timesheet_decided` (definitive) | 3 d | timing, escalation_wait, retire |
| H10 | `personal` | rerun | `resubmitted` (definitive) | 3 d | assist, timing, retire |
| H11 | `personal` | rerun | `entries_added` (compare timesheet rows) | 2 d | assist, timing, retire |
| H12 | `digest` | none | none. Record whether the summary was opened | n/a | retire |

**Projects, clients (module `projects`)**

| ID | Helper | Verify | Fix types | Window | Learnable |
|---|---|---|---|---|---|
| P7 | `team_case` | rerun | `phase_advanced` (snapshot compare) | 5 d | timing, retire |
| P8 | `team_case` | rerun | `phase_corrected` | 3 d | retire |
| P13 | `digest` | none | none. Record whether the suggested person was picked | n/a | retire |
| P15 | `digest` | none | none. Copy used | n/a | retire |
| P16 | `rollup` | rollup | `date_confirmed` | 5 d | retire |
| T1 | `team_case` | rerun | `tasks_closed`, `project_reopened` (compare rows) | 5 d | timing, retire |
| T2 | `team_case` | rerun | `assignee_changed`, `contributor_added` (compare rows) | 3 d | timing, retire |
| C1 | `team_case` | rerun | `estimate_updated`, `hours_corrected` (compare rows) | 5 d | threshold (percent of estimate), retire |
| C5 | `digest` | none | none | n/a | retire |
| C6 | `rollup` | rollup | `plan_updated` | 5 d | threshold, retire |
| C7 | `rollup` | rollup | `client_linked` (definitive) | 5 d | retire |

**Leave, permission, comp-off, approvals**

| ID | Helper | Verify | Fix types | Window | Learnable |
|---|---|---|---|---|---|
| V7, Q4 | `digest` | none | none. Record whether the card was opened before the decision | n/a | retire |
| V9, V11 | `digest` | none | none. V9 records whether the dates were changed | n/a | retire |
| V10 | `rollup` | rollup | none. HR acknowledgement only | n/a | retire |
| V14 | `rollup` | rollup | `balances_reset` (definitive) | 5 d | retire |
| L1 | `rollup` | rollup | `decision_reviewed` | 5 d | retire |
| L2 | `rollup` | rollup | `charge_corrected` | 5 d | retire |
| M6 | `team_case` | rerun | `permission_cancelled`, `leave_changed` (compare rows) | 3 d | timing, retire |
| O1 | `personal` | rerun | `compoff_used`, `compoff_claimed` | 5 d | timing, retire |
| R3 | `team_case` | rerun | `stand_in_set` (needs the stand-in field; otherwise acknowledged only) | 2 d | timing, retire |

**HR, security, governance, analytics**

| ID | Helper | Verify | Fix types | Window | Learnable |
|---|---|---|---|---|---|
| F3 | `team_case` | rerun | `verification_done` (definitive) | 5 d | timing, retire |
| F7, F8 | `digest` | none | none. Acknowledgement only (privacy) | n/a | retire |
| G2 | `rollup` | rollup | `backup_ok` (definitive) | 1 d | escalation_wait, retire |
| G4, G5, R6 | `digest` | none | none. Acknowledgement only | n/a | retire |
| L3 | `rollup` | rollup | `attendance_corrected` | 5 d | retire |
| O7 | `rollup` | rollup | `holiday_list_fixed` (definitive) | 5 d | retire |
| E4 | `rollup` | rollup | `leftovers_cleared` | 5 d | retire |
| E5 | `digest` | none | none | n/a | retire |
| I1, I2, I3, I5 | `rollup` | rollup | `intern_record_updated` (compare rows) | 5 d | timing, retire |
| I4 | `digest` | none | none. Pack opened | n/a | retire |
| S7 | `asked` | answer | `confirmed` | 7 d | timing, retire |
| S9 | `digest` | none | none | n/a | retire |
| D3, D6 | `digest` | none | none | n/a | retire |

The tables should cover every ID that `coverage.py` registers without an adapter (61 by my count); the first task of phase 4 is to generate that list from code and reconcile it with these tables, since I assembled them by hand. The `digest` and `none` ones learn only whether a notice is useful (retire), which is intended: they are summaries or sensitive checks where outcome learning would add risk and little value.

### 6.4 Prerequisite check before writing any adapter

For one check from `coverage.py` (suggest `T1`), trace a case end to end and confirm each of the following. If any fails, fix the shared path first, once, rather than per adapter.

1. The supervisor places the case in WATCHING after informing (`watches` true).
2. `Supervisor`/`ExperienceRecorder.verify` re-runs the check through `_rerun_cases` for a coverage-style check, using the same `case_key`.
3. `finish()` writes one experience row with the adapter's module and issue type.
4. The notification popup shows the adapter's buttons and `Copy` for drafts.
5. The repeat window of coverage checks (their own, doc 12 section 5) does not clash with the learning recheck so that a case is not re-raised during WATCHING.

### 6.5 Adapter test generator (closes the gap doc 07 listed)

Doc 07 says a fixture that fixes each adapter's issue was not written for every adapter. Add one parametrized suite, `agents/tests/test_adapter_cycle.py`, that for each adapter:

1. builds facts that trigger the check,
2. runs a cycle and asserts the case, the buttons and the draft or assist text,
3. changes the facts so the problem is gone, runs the recheck, and asserts the resolution and fix type,
4. asserts the experience row holds only numbers and codes,
5. asserts nothing was written to the application.

A scenario cannot be marked "learning ready" in the register until this passes for it.

## 7. Stream C: getting real cases and real outcomes

The core reason nothing has been learned: **no real person has acted on a real alert**, because the checks are off and the earlier alerts were few. Learning needs a real flow of cases. This stream is operations as much as code.

### 7.1 Rollout waves

Switch on in waves, each at least two weeks, so each check can reach the gate (section 8) and its noise can be judged. Use the dry run first (`python -m agents.dry_run`) and the register's cases per 30 days.

| Wave | Scenarios | Why this order |
|---|---|---|
| 0 | Fix the prerequisites: read-only Supabase key, store (Stream A), adapters (Stream B) | Without them, switching on only creates cases that teach nothing |
| 1 | Already-adapted high-volume checks: ATT-01, ATT-02, ATT-03, K6, K8, K10, A5, A6, V1, M1, Q3 | Highest volume of real, personal, verifiable cases |
| 2 | New personal checks with definitive fixes: A13, H10, H11, K9, A7, O1 | Verifiable by a record changing |
| 3 | Manager and approver checks: H9, A13B, S4, T1, T2, P7, P8, M6 | Needs the app feed for H9 |
| 4 | HR roll-ups: A15, S2, V10, L1, L2, L3, O7, E4, I1 to I5 | Low volume, retire-only learning |
| 5 | Summaries and sensitive checks: V7, Q4, K13, K14, C5, H12, P15, G4, G5, R6, F8, A10, F7 | Last; record usefulness only |

### 7.2 Run each wave in shadow first

Shadow mode creates cases and sends nothing. The agents still re-check the data and record what happened on its own (`RESOLVED_ITSELF`). That gives a **baseline** of how often the problem fixes itself without help. Then, when the check goes live, an experience is compared against this baseline, so the learner can say whether the alert actually changed the outcome and not only that the problem went away. Mark these rows `experience_source = shadow` and never mix them into assist-wording learners, which need real notices.

### 7.3 Make outcomes verifiable without relying on button presses

People rarely press buttons. Every learner must work mostly from the verification path (the check re-run on fresh data), with buttons as extra evidence. For each adapter in section 6.3 the "fix types" column says which rows to compare. Where evidence is missing the fix stays `unknown` (never guessed).

Also record per notice (`notice_exposure`): delivered, opened, button, no reaction. The existing ignored-alert learner (D6) can then use real exposure.

### 7.4 Historical bootstrap from real data already in Supabase

Some outcomes can be derived from the real history, so learning does not have to start from zero.

- Source rows from the real attendance, leave, task, timesheet and permission history for the last N months through the existing read-only readers.
- Only for scenarios where a past outcome is derivable from data alone: A1, A2, A3, A5, A6 (when the person checked in or out and how late), K8, K9, K10, H3, H4 (when hours were logged), V1, V3 (decision and time to decision), M1, M3 (return times), Q3 (decision time), P1, P2 (end date outcome).
- Write them as `experience_source = backfill`, with `resolution` derived from data and no fix type unless the evidence rule applies.
- Backfill rows count toward threshold and timing learners only, never toward assist-wording or prevention learners, and are reported separately.
- The same run is the **backtest**: replay the learners on the earlier part of the history and check their proposals against the later part (the held-out newest third already exists in the gates).

This is the fastest route to real, data-driven proposals, because it does not wait for people to act on live alerts.

### 7.5 Real feedback channels already available

- The popup buttons and "Remind me later".
- Questions the agents ask (K6, A7, K9, A5): the chosen reason is recorded as a category, never the typed note.
- Approver decisions (approve or reject, time to decide) for Q3, H9 and A13B.
- L3 decisions on suggestions and playbook entries, which are themselves a signal of usefulness.

## 8. Stream D: reaching the gates with a small workforce

Current gates (`GATES` in `agents/learning/learners.py`, editable per issue type in the policy store): 8 experiences from 5 people (3 for a team), Wilson separation, a held-out newest-third check and a 30-day cool-off after a rejection. These exist to avoid false proposals (1 in 150 random histories in the noise simulation). **Do not lower them.** Make them reachable instead:

1. **Measure expected volume first.** From the dry run, compute cases per week per scenario. Weeks to first gate = 8 divided by weekly cases from distinct people. Publish this as a table in the Operations Room so the wait is visible and not mistaken for a failure.
2. **Pool related issues.** The family mechanism already pools timing across similar issue types when members are thin. Give every new adapter a `family` (for example `approvals_waiting`, `records_wrong`, `leave_planning`, `time_logged_wrong`).
3. **Scope.** Where employees are few, learn globally for timing and retirement, and per person only for assist and threshold when evidence is strong.
4. **Show progress, not silence.** The weekly L3 note (LRN-02) should say "X of 8 cases collected for Y" for each issue type that is close.
5. **Per-issue gate tuning** stays an L3 action with the existing audit, with a hard floor of 5 cases so a single person's pattern can never change everyone.

## 9. Stream E: privacy, consent, retention

Learning from real people needs organisational agreement, not only code.

| Item | Proposed rule |
|---|---|
| Notice to employees | A short in-app notice and policy line: the system records whether an alert was fixed and how (categories and numbers only, never what you typed). Needs HR and legal sign-off before wave 1 |
| What is stored | Numbers, booleans, short codes. No text, no names beyond the existing employee id, no locations finer than about 10 km (A10, F7 stay off by default) |
| Who can see | Experiences and playbook: L3 only. Per-person hints: that person only. Team aggregates: no names for L4 |
| Retention | Experiences 24 months, notice exposure 6 months, snapshots 60 days (existing), learning runs 24 months. A scheduled job deletes beyond that |
| Leaver and erasure | When an employee is deleted in the application, a job removes or anonymises their experience, feedback and per-person learned values on request or after the retention period. The playbook keeps only group-level entries |
| Not used for | Performance rating, ranking or discipline. Learning outputs adjust reminders and wording only. This is stated in the notice and enforced by there being no per-person score output |
| Audit | Every approval, rejection, retirement and rollback of a learned entry has a named approver and time (exists) |

## 10. Stream F: proof, monitoring, kill switches

### 10.1 Acceptance on real data (read-only)

1. Dry run on production data: counts per scenario, sample titles with names hidden.
2. Shadow wave for at least two weeks per wave with the baseline of section 7.2.
3. Live wave with L3 reviewing proposals in the Playbook and Suggestions tabs.
4. Backtest of the learners on historical data (section 7.4) with results published.

### 10.2 Monitoring in the Operations Room

| Panel | Shows |
|---|---|
| Learning coverage | For each scenario: adapter present, learning ready (cycle test passes), cases, experiences, people, weeks to gate |
| Learning runs | Each recompute: proposals, blocked-by-which-gate |
| Quality | Share of resolutions verified by data, `unknown` fix share, button-vs-check disagreement, notices ignored |
| Effect | Alert vs shadow baseline: share fixed within the window with and without the alert |
| Safety | Proposals approved, rejected, rolled back; any value applied that later made things worse |

### 10.3 Switches that must keep working

`LEARNING_CAPTURE`, `LEARNING_APPLY`, the per-module switches and per-scenario learning flags (tested today in `SwitchesTest`). Add a single "freeze learning" switch that stops recompute and apply but keeps recording, for an incident.

## 11. Build order

Effort labels are my estimates, not measured: S about a day, M a few days, L a week or more.

| Phase | Work | Needs | Size |
|---|---|---|---|
| 0 | Decide the store (5.1), the read-only key, the consent notice | Your decisions | n/a |
| 1 | Provision the Postgres store, migration 007, SQLite-to-Postgres copy, parity tests, backups and a restore drill | Phase 0 | M |
| 2 | Trace one coverage scenario through WATCHING and fix any shared gap (6.4) | None | S to M |
| 3 | Add the three new columns and two new tables (5.3), notice exposure capture, learning-runs log | Phase 1 | M |
| 4 | Write the 61 adapters in the order of the waves (6.3), one module file at a time, with the cycle test generator (6.5) | Phase 2 | L |
| 5 | Historical bootstrap and backtest (7.4) | Phase 3 | M |
| 6 | Operations Room panels (10.2) and the weekly "progress to the gate" line in LRN-02 | Phase 3 | M |
| 7 | Retention and erasure jobs (9) | Phase 1 | S |
| 8 | Rollout waves 1 to 5 with shadow then live (7.1, 7.2), one check at a time | Phases 1 to 6 | Calendar time, not effort: at least 2 weeks per wave |
| 9 | Review of first real proposals by L3; tune gates per issue type | Wave data | Ongoing |

Phases 1, 2 and 7 can run in parallel with each other. Phase 4 can start once phase 2 passes. Waves cannot start before their adapters, the store and the consent notice are done.

## 12. Definition of done

1. The agents' memory is in a production database, backed up with point-in-time recovery, and a restore drill has passed.
2. Every scenario in the catalogue marked built has an adapter or an explicit "no learning" reason, and the register shows "learning ready" only when its cycle test passes.
3. The real-data dry run and a shadow period have run for the waves switched on, and the register shows real case counts.
4. At least one real proposal has been produced from real or backfilled data, reviewed by a named L3, and either applied or rejected with the audit visible. If none has, the learning-runs panel shows which gate blocked it and by how much.
5. The consent notice is live and the retention and erasure jobs run.
6. All tests pass, including the new adapter cycle suite, the store-parity suite and the existing read-only and privacy tests.

## 13. Risks

| Risk | Mitigation |
|---|---|
| Too few cases to ever reach the gates | Volume table (section 8), pooling by family, backfill (7.4); the gates stay strict |
| Shadow baseline and live results differ because the workforce is small | Report both with intervals; do not apply the effect panel's numbers without the L3 review |
| An adapter's fix type is wrong, so the learner repeats a wrong habit | Evidence rule (6.2): `unknown` is the default; module owners review fix types; any entry can be retired or rolled back |
| Alert fatigue when many checks go live | Waves, per-person daily cap (exists), digest tiers for routine checks, retire learner (D6) |
| Real people feel monitored | Consent notice, no per-person scoring, group-level playbook, L3-only access |
| A learned change makes outcomes worse | Held-out validation, 30-day cool-off, rollback, a "worse after change" check in the Safety panel |
| Production store outage | Learning is not on the critical path: if the store is down, detection still works from code defaults and learned values are ignored with a visible warning |

## 14. Decisions needed from you

1. **Store:** option 1 (separate agents-owned Postgres, recommended), option 2 (an `agents` schema inside Supabase, which writes to the application's database and needs your explicit approval) or option 3 (keep SQLite).
2. **Backfill (7.4):** may the agents derive outcome rows from existing real history to start learning sooner, marked as backfill?
3. **Consent:** who signs off the employee notice and the retention periods (HR, legal)?
4. **Wave order:** is the order in 7.1 right, and who owns each module's fix types for review?
5. **Retention:** are 24 months for experiences and 6 months for notice exposure acceptable?
6. **Scope of per-person learning:** keep per-person learned values for the two threshold targets and assist hints only, or allow more?

## 15. What I have not verified

- That the coverage-registered checks flow through WATCHING and verification the same way as the original ones (section 6.4 is the first task).
- The expected number of real cases per scenario. It depends on your real data and the dry run has not been run against live Supabase from here.
- The module owners' choice of fix types in section 6.3. They are proposals.
- That `PgStore` currently passes every test that the SQLite store passes (section 5.2 step 4 will show).
