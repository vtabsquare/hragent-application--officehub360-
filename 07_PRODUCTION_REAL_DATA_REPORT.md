# 07. Production real-data mode: requirement-by-requirement report

Date: 2026-12-09. Scope: the learning-from-corrections layer (plan 06) made to run on the real Supabase data, read-only, with real users, no pilot and no demo mode.

Four labels are used for every item:

- **Done and tested**: built, and a test or a run on real data proves it.
- **Built, not verified on production data**: built and tested on controlled fixtures, but it has not been seen working on the real Supabase data.
- **Partial**: some of it is built. The gap is named.
- **Not done**: not built. The reason is named.

## Summary

| | Count |
|---|---|
| Done and tested | 34 |
| Built, not verified on production data | 3 |
| Partial | 6 |
| Not done | 1 |

Tests: 218 pass (`python -m pytest agents/tests`). Of these, 141 existed before; 33 are new for production mode (`agents/tests/test_production.py` has 32) 22 more cover the daily digest (`agents/tests/test_digest.py`) and 22 more cover critical alert batching (`agents/tests/test_critical_batching.py`). Backend tests are untouched.

**The three things that matter most**

1. **The database itself is still not read-only for the agents.** The code sends GET requests only (245 reads on 19 tables in the real run, no other method). But the key in use is a `service_role` key, which could write if some code ever tried. The fix is a read-only database role. The script is ready (`agents/db/migrations/006_supabase_readonly_role.sql`), but a database administrator has to run it. I did not change the database, as you asked.
2. **Nothing has been learned from real people yet.** The real run made 11 experience rows and 0 playbook proposals. No person has acted on a real alert, and a proposal needs 8 or more cases from 5 or more people. The correction-and-learning path is proven on controlled fixtures through the same code, not on real corrections.
3. **Starting the service now delivers real in-app notifications.** Shadow mode is off by default, as requested. A first real cycle (run into a throw-away memory file, with no socket and no email, so nobody received anything) made 136 messages for 10 people: 34 to employees about their own cases, 14 to managers and 88 to one L3 administrator. The daily cap applies only to employee messages, so the L3 person gets the whole first-cycle backlog in one go.

## 1. Production data source

| Requirement | Status | Evidence |
|---|---|---|
| `AGENTS_DATA_SOURCE=supabase` is the production source | Done and tested | `start_agents.py` sets it. `StartupTest` |
| Fail startup if Supabase configuration is missing | Done and tested | `Settings.problems()`. `agents.main` exits with the reason (a subprocess test imports it with no configuration) |
| No silent fallback to demo | Done and tested | The data source must be set on purpose. `--demo` and `AGENTS_DATA_SOURCE=demo` still exist for development only, and are never the default |
| Read actual production HRMS data | Done and tested | Real run: 245 GET requests, 19 tables, 0 errors |
| Keep the table and column allowlist | Done and tested | Unchanged. `test_only_listed_tables_and_columns_can_be_read`. All 19 tables read were on the list |
| Keep the data normalisation | Done and tested | Unchanged. The existing real-data tests still pass |

## 2. Strict read-only

| Requirement | Status | Evidence |
|---|---|---|
| The agents never write to the HRMS tables | Done and tested | The reader has only `get`. `test_a_whole_cycle_sends_only_get_requests_and_changes_no_app_table` compares every table before and after detection, feedback, verification and learning. Real run: methods used `{GET: 245}` |
| A database-enforced read-only credential | **Partial** | Supported: `AGENTS_SUPABASE_READ_KEY`, strict switch `AGENTS_REQUIRE_READONLY_KEY`, health check shows the key's role (never the key). Not in place: the role does not exist yet, and the key in use is `service_role`. `GET /health` reports `database_enforced_read_only: false` |
| SELECT only on the required tables and columns | Built, not verified on production data | The role script is generated from the allowlist, and a test fails if they ever differ. A database administrator must run it |
| Verify write permissions are denied | Built, not verified on production data | The script ends with `has_table_privilege` checks that must all say false. I did not send a write request to production, even a harmless one |
| Do not use a privileged key as the security boundary | **Partial** | The code uses the read key when one is set, and warns loudly when the key is privileged. Strict mode makes it refuse to start. Until the role exists the privileged key is still the only key, so strict mode is off |
| Agent memory separate from HRMS data | Done and tested | A local SQLite file (`agents/data/agents_memory.sqlite3`). No app table is involved |
| Memory persists across restarts | Done and tested | `SqliteRestartTest`. Real run: a second engine on the same file saw identical cases, messages and experiences (78 / 136 / 11) and did not repeat any message |
| Backup strategy | Done and tested | `agents/db/backup.py`: a checked copy every 24 hours, newest 14 kept, restore steps in the README. `BackupTest` restores a copy and gets the same cases. Real run: a backup was made and passed its integrity check |

## 3. Pilot and demo restrictions removed

| Requirement | Status | Evidence |
|---|---|---|
| Remove `AGENTS_PILOT_RECIPIENTS`, `AGENTS_TEST_RECIPIENTS`, the preview override, pilot-only suppression and the `--test` option | Done and tested | `test_pilot_and_test_recipient_overrides_are_gone` checks the settings and six source files |
| Remove the K15 pilot audience | Done and tested | The setting is gone. K15 itself is unavailable (section 4) |
| Scenarios reach their real recipients, access rules still enforced | Done and tested | Real run: 34 of 34 employee messages went to the person the case is about; 3 of 3 manager messages went to the reporting manager; 88 of 88 administrator messages went to an L3 person. The existing API permission tests pass |
| Global shadow off | Done and tested | Default is off. `start_agents.py` sets it off unless `AGENTS_SHADOW_MODE=true` |
| New scenarios do not start in shadow, and old shadow flags are migrated | Done and tested | `test_new_scenarios_start_live_and_old_shadow_flags_are_migrated_once`: settings are kept, it runs once, and a later admin choice to put a scenario in shadow survives a restart |
| Email stays off, in-app only | Done and tested | `start_agents.py` forces it off. Real run: every row has email status `disabled` |
| No HRMS write capability | Done and tested | See section 2 |

## 4. Real-data verification

| Requirement | Status | Evidence |
|---|---|---|
| Every watched case captures its starting record ids and numbers | Done and tested | Each watched case keeps `before` (ids and numbers). Checks with a row-level view (H13, H6) also keep the exact rows |
| Re-read the data after a response | Done and tested | A button press schedules a check at the next tick (within a minute), which reads fresh |
| Verify the original issue is really resolved | Done and tested | `FreshVerificationTest`, `VerifyTest` |
| Compare before and after | **Partial** | Row by row for H13 and H6 only. Every other check compares how many records were reported before and after (`records_before`, `records_still_open`) |
| Name the correction type only with evidence, otherwise unknown | Done and tested | `EvidenceTest`. Three kinds of evidence: rows before and after, the person's own button, or a check that is itself the fix. Otherwise `unknown`, which no learner uses |
| Detect recurrence within the follow-up window | Done and tested | The 14-day check, in the EMP015 golden test |
| Fresh reads that bypass the REST and repository caches | Done and tested | Control test: with the cache warm for an hour, verification sees the person's correction; with the fresh read removed the same check is stale. Real run: every verification (22 check types) made 5 to 11 reads on Supabase |
| K15 stops using a local timer file | Done and tested | The file reader is deleted. The 50 tables Supabase exposes include no timer table, so K15 is switched off and marked unavailable in the API and screen. H13 no longer reads timers, and has no prevention precursor for now |

## 5. Module adapters

| Requirement | Status | Evidence |
|---|---|---|
| Replace "no verification" where records support it | Done and tested | P11, Z2, O6, A16 and D4 now re-check the data. The test pins the list of what stays unverifiable: S3, M5, P14, EOD-01, ANL-02, ANL-03 |
| Record notices with nothing to fix as unverified | Done and tested | `test_a_notice_is_recorded_as_unverified_never_as_fixed`. The funnel counts them apart from fixed |
| Correct team scope | Done and tested | A team is `team:<manager id>` from the reporting hierarchy, never a bare manager id, never the recipient of the message. `TeamScopeTest` |
| Each adapter proven end to end (detect, assist, feedback, verify, record, learn) | **Partial** | The shared path is proven end to end on H13 (golden test), K6 (answer path) and ATT-01 (original). A structural test covers all 87 adapters. On real data, 30 adapters raised cases and 22 check types re-verified. A fixture that "fixes" each of the other checks and watches the experience form was **not** written |
| Which fix types are definitive | **Partial** | I decided per adapter whether the check's disappearance is itself the fix (for example a missing timesheet entry is fixed by adding it). Those choices are mine and should be reviewed by the person who owns each module |

## 6. Learning engine

| Requirement | Status | Evidence |
|---|---|---|
| Usual fix, personal hints, variant comparison, timing, escalation wait, thresholds, retire noisy alerts | Done and tested | `test_learning_sim.py`, `test_playbook.py`, golden test |
| Prevention | **Partial** | The learner is built and tested with an injected precursor. No real precursor exists, because the only one (K15) needs timers that are not in Supabase |
| Scope order employee, team, global; minimum evidence; held-out validation; historical replay | Done and tested | `test_playbook.py`, `test_learning_sim.py` |
| L3 approval, rejection cool-off, rollback, versioning | Done and tested | `PlaybookTest`, `ApiTest` |
| One person's correction never changes everyone | Done and tested | `GuardrailTest` |
| Learning on production data | **Not done** | Real run: 11 experiences, 3 issue types, 0 proposals. Needs real people acting on real alerts first |

## 7. Real-user application integration

| Requirement | Status | Evidence |
|---|---|---|
| Notifications reach the right employee, manager and L3 | Done and tested | Real-run counts in section 3, plus `DetectionAndRecipientsTest` |
| Feedback endpoints authenticate, and only on your own notifications | Done and tested | `ApiTest`, `DetectionAndRecipientsTest` |
| Experience linked to the right workflow | Done and tested | One experience row per workflow, in the golden test |
| Operations Room shows real experience and proposals | Built, not verified on production data | The screens are written and their syntax checks pass, but I did not open them in a browser, and the served bundle in `dist/` was not rebuilt (`npm run build`) |

## 8. The 15 mandatory tests

| # | Test | Where |
|---|---|---|
| 1 | Supabase reads real records | `RealReadsTest`, real run |
| 2 | All repository operations read-only | `test_a_whole_cycle_sends_only_get_requests...` |
| 3 | No application table modified | same test, compares every table |
| 4 | Real detection works | `DetectionAndRecipientsTest`, real run (78 cases) |
| 5 | Notifications reach the intended recipients | `DetectionAndRecipientsTest`, real run counts |
| 6 | Feedback persisted | `ApiTest`, `SqliteRestartTest` |
| 7 | Fresh reads verify corrections | `FreshVerificationTest` (with a control) |
| 8 | Incorrect "Fixed it" claims are not verified | `test_a_fixed_it_claim_the_data_does_not_support...` |
| 9 | Personal hints | golden test, `GuardrailTest` |
| 10 | Recommendations meet evidence thresholds | `PlantedPatternTest`, `NoiseTest` |
| 11 | L3 approval changes later behaviour | `PlaybookTest` |
| 12 | Rollback restores earlier behaviour | `PlaybookTest` |
| 13 | Recurrence detection | golden test |
| 14 | Restart persistence | `SqliteRestartTest`, `BackupTest`, real run |
| 15 | Existing tests still pass | 141 existed. Seven tests checked behaviour you asked to remove, so they were rewritten: the pilot message and timer file tests (`test_experience.py`), the prevention test (it now injects its precursor), the new-scenario shadow test, and the tester-recipient test. All others are unchanged |

No destructive test was run against production data.

## 9. Production validation evidence (real Supabase, read-only)

Run into a throw-away memory file, with the socket address empty and email off, so nobody was notified.

| Evidence asked for | Result |
|---|---|
| Actual table reads | 245 GET requests, 19 allowlisted tables, 0 other methods |
| Actual scenario execution | 87 scenarios, cycle 1 detected 78 cases, cycle 2 none (no repeats), 0 errors |
| Actual recipient resolution | 34 / 34 employee messages to the person concerned, 3 / 3 manager messages to the reporting manager, 88 / 88 administrator messages to an L3 person |
| Read-only permission verification | The key is `service_role` (privileged). **Not database-enforced yet.** Code level: GET only |
| Agent memory persistence | Identical state after a restart, no repeated messages, a verified backup |
| End-to-end correction verification | **Not on production data.** It needs a real person to correct real data. It is proven on fixtures by the golden test |
| Learning proposal generation | **None on production data** (0 proposals). Proven on planted fixtures |

I did not invent any employee action and did not count a button press as a correction.

## 10. Documentation

Updated: `03_IMPLEMENTATION_STATUS.md` (section 12), `04_SCENARIO_CATALOG.md`, `06_LEARNING_FROM_CORRECTIONS_PLAN.md` (status update), `agents/README.md`, `agents/.env.example`. This file is new.

## What you need to decide or do next

1. **Ask a database administrator to run** `agents/db/migrations/006_supabase_readonly_role.sql`, create the key for that role, set `AGENTS_SUPABASE_READ_KEY`, then set `AGENTS_REQUIRE_READONLY_KEY=true`. This is the only way to make "read-only" true at the database level.
2. **Decide how the first live start should go.** The first cycle produces about 136 messages for about 10 people, 88 of them to one L3 administrator. You may want to send those roll-ups as one daily digest first. I did not change that.
3. **Rebuild the front end** (`npm run build`) so the changed screens are served.
4. **Have each module's owner review the "definitive fix" choices** in `agents/learning/adapters/`.

## 11. Follow-up: administrators' daily digest (2026-12-09)

The first-live-start burst (88 messages to one L3 administrator) is fixed. See `03_IMPLEMENTATION_STATUS.md`, section 13.

| Requirement | Status | Evidence |
|---|---|---|
| Priority tiers: critical immediate, high and routine in the digest | Done and tested | `PriorityTest`, `HoldingTest`. F4, F5, Q6 immediate; R5, S5, O4, A9, R7, G3 high |
| Aggregate by scenario, person, severity; deduplicate across cycles | Done and tested | `DigestContentTest` |
| One digest per administrator per day, quiet day sends nothing | Done and tested | `DigestContentTest` |
| Links to the Operations Room cases | Built, not verified on production data | Popup and tab are written and syntax-checked; not opened in a browser; `dist/` not rebuilt |
| Track reviewed cases, assign | Done and tested | `ReviewApiTest` (API only; screen not run) |
| Never mark a case resolved because of a digest | Done and tested | `test_digest_never_resolves_a_case_or_touches_experience_records` |
| Individual experience records preserved | Done and tested | same test |
| No change to Supabase | Done and tested | `NoWritesTest` (GET only, tables identical); real run GET only |
| First-start watermark: summarise existing cases once, keep critical, new cases follow normal rules | Done and tested | `FirstStartTest`, `RestartTest`; real run below |
| Email stays off | Done and tested | unchanged |

Real-data run (read-only, memory in a temporary file, nobody notified): cycle 1 detected 78 cases; the 88 administrator notices were 4 weekly learning notes (sent) and 84 held (76 routine, 4 high, 4 critical). After the window, one digest per administrator (4), the critical F5 case first, all 84 notices marked digested. A third cycle sent nothing new. 58 GET requests, no other method, 0 errors.

Not done: a cap on a burst of *new* critical notices; confirmation of the critical and high lists by the HR owner; the order items 1 (database read-only role), 5 (front-end build and browser check), 6 and 7 of your list are still open.

## 12. Follow-up: critical alert batching (2026-12-09)

Extends DIG-01. It does not replace it.

| Requirement | Status | Evidence |
|---|---|---|
| Configurable 60-second window; group by administrator and category | Done and tested | `WindowTest` |
| Keep case ids, severity, employee context, Operations Room links | Done and tested | `test_simultaneous_critical_alerts...`, `ApiTest` (API only) |
| Security emergencies and urgent attendance/leave/permission escalations not delayed | Done and tested | `test_a_security_emergency_is_never_delayed...`, `test_urgent_attendance_leave_and_permission_escalations_are_never_delayed` |
| Deduplicate by workflow id; no resend every tick; allow on material change or genuine escalation | Done and tested | `DeduplicationTest` |
| Persist pending batches in SQLite and recover after a restart | Done and tested | `PersistenceTest` (restart keeps the batch and its window) |
| No duplicate delivery across workers; idempotency keys | Done and tested for workers sharing one store, with threads | `WorkersTest`, crash tests. The Postgres version of the atomic claim (`UPDATE ... WHERE status=... RETURNING`) is written but **not run**: no Postgres in this environment |
| Case tracking and escalation by existing rules; delivery and review never resolve | Done and tested | `CaseStateTest` (a batched and reviewed case still escalates to its manager at the end of its window) |
| GET only, no HRMS write, experiences kept, email off, digest and Operations Room kept | Done and tested | `SafetyTest`; all 22 digest tests pass unchanged apart from F5 now being batched |
| Operations Room shows batches | Built, not verified on production data | Written and syntax-checked; not opened in a browser; `dist/` not rebuilt |

Real-data run (read-only, nobody notified): 4 critical F5 notices waited and went out after the window, one per administrator; 80 routine notices stayed for the digest; later ticks sent nothing; 74 GET requests, 0 errors.

Choices to confirm:
- **F5 is batched, F4 is the only emergency.** Add F5 to `AGENTS_EMERGENCY_SCENARIOS` to make it immediate.
- **Window precision is one tick** (about a minute in production), so "60 seconds" means between 60 and about 120 seconds.
- **"Genuine escalation"** means the existing "still not fixed" message after a case's follow-up window. An escalation from any scenario to an administrator now waits only the short window, not the daily digest.
- **Cross-process locking:** workers that share one SQLite file are not supported (the memory is loaded per process); the claim protects workers that share Postgres or one process.
