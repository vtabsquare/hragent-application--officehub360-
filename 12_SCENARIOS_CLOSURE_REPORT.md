# 12. Closure report: 11 plan and 09 gap analysis

Date: 2026-12-09, final check 2026-12-11 (section 10). Closes [11_SCENARIOS_IMPLEMENTATION_PLAN.md](11_SCENARIOS_IMPLEMENTATION_PLAN.md) and the gaps in [09_AGENT_GAP_ANALYSIS.md](09_AGENT_GAP_ANALYSIS.md). The application's functions are listed in [08_APPLICATION_FUNCTIONALITY_INVENTORY.md](08_APPLICATION_FUNCTIONALITY_INVENTORY.md); the live status of every scenario is in [04_SCENARIO_CATALOG.md](04_SCENARIO_CATALOG.md) and in the Operations Room's Register tab.

## 1. Summary

| | |
|---|---|
| Plan scenarios (section 6) | 42 listed: 37 built as checks, Y4 and Y6 built as API features, Y5 and V12 already in the assistant, A14 blocked |
| Interns (decision 1) | I1 to I5 built |
| 09 gaps | All eight ranked gaps closed (section 4). Every "data the agents cannot see" row is now read, except who edited what, which the application does not store |
| New checks | 57 in `agents/scenarios/coverage.py`, plus K15, which now runs through the feed. All start **switched off** (S9 is on because it only carries reports people make) |
| Tests | 267 agent tests, all passing (218 before; 49 new in `agents/tests/test_coverage.py`). Re-run 2026-12-11 on Python 3.14 |
| Application touched | One addition only: `backend/agents_feed.py` (E3), read-only, off unless `AGENTS_FEED_TOKEN` is set. No database change. One button on the Assets page (Report fault) and one tab set in the Operations Room (Register; Policies with the Y6 letter form) |
| Still not built | Onboarding and offboarding (held back by agreement); A14, S8, E6, E3 (blocked, section 6) |

## 2. Decisions taken (11 plan section 12)

| # | Question | Decision | Where it shows |
|---|---|---|---|
| 1 | Bring interns in? | Yes. They read the existing intern table only | I1 to I5 |
| 2 | Snapshots in the agents' own store? | Yes. Policy rows `snapshot.<name>` in the agents' database, 60 days kept. The application's database is untouched | `agents/db/snapshots.py` |
| 3 | Read-only endpoint in the application? | Built, **off by default**. The route answers 404 unless `AGENTS_FEED_TOKEN` is set in the backend and the same token is sent. GET only, minimal fields (no notes, descriptions, IPs or devices) | `backend/agents_feed.py` |
| 4 | Policy documents? | The knowledge base is built and empty. HR pastes documents in the Policies tab | `agents/knowledge/policy_kb.py` |
| 5 | Location checks? | Built and **off** (`AGENTS_LOCATION_CHECKS=false`). When on, places are rounded to about 10 km | A10, F7 |
| 6 | Language model for drafts? | Templates. Drafts inside cases (K14, C5, H12, P15, H11, P13, I4) are always templates. For HR letters (Y6), `AGENTS_LLM_DRAFTS=true` lets the model tidy wording only; facts stay as written | `agents/llm/provider.py: reword` |

## 3. Every scenario built

State is what a fresh installation starts with. Switch a check on in the Operations Room (Scenarios); the plan's rollout says one at a time, after a dry run.

| ID | Scenario | Phase | Function (`agents/scenarios/coverage.py`) | Told | Starts | Test (`agents/tests/test_coverage.py`) |
|---|---|---|---|---|---|---|
| S4 | Too few people on a shift after leave | 1 existing data | `shift_understaffed` | l3 | off until switched on | `Phase1Test.test_s4_shift_short_after_leave` |
| A7 | Auto check-out closed the day - ask the real time | 1 existing data | `auto_checkout_ask` | employee | off until switched on | `Phase1Test.test_a7_auto_checkout_asks_the_employee` |
| A15 | Attendance often corrected by hand | 1 existing data | `frequent_manual_edits` | hr | off until switched on | `Phase1Test.test_a15_hand_corrections_counted` |
| S2 | Arrivals consistently differ from the shift | 1 existing data | `arrival_vs_shift` | hr | off until switched on | `Phase1Test.test_s2_consistent_late_arrival` |
| K9 | Time logged on a task already done - ask why | 1 existing data | `time_after_done` | employee | off until switched on | `Phase1Test.test_k9_time_after_done` |
| C1 | Labour cost nearing the estimate | 1 existing data | `cost_near_estimate` | manager | off until switched on | `Phase1Test.test_c1_cost_near_estimate` |
| C6 | One client taking far more time than planned | 1 existing data | `client_over_plan` | l3 | off until switched on | `Phase1Test.test_c6_client_over_plan` |
| P13 | Who could take a stuck task | 1 existing data | `who_can_take` | manager | off until switched on | `Phase1Test.test_p13_suggests_a_free_contributor` |
| V7 | Context before approving a leave | 1 existing data | `leave_context` | first_line | off until switched on | `Phase1Test.test_v7_context_before_approving_leave` |
| V9 | Leave dates with less team impact | 1 existing data | `better_leave_dates` | employee | off until switched on | `Phase1Test.test_v9_better_dates` |
| V10 | Frequent short leave next to Sundays or holidays | 1 existing data | `leave_next_to_off_days` | hr | off until switched on | `Phase1Test.test_v10_short_leaves_next_to_sundays` |
| V11 | Welcome back after a long leave | 1 existing data | `welcome_back` | employee | off until switched on | `Phase1Test.test_v11_welcome_back` |
| O1 | Comp-off about to expire | 1 existing data | `compoff_expiring` | employee | off until switched on | `Phase1Test.test_o1_off_until_validity_entered` |
| R3 | Manager away with approvals waiting | 1 existing data | `manager_away_approvals` | l3 | off until switched on | `Phase1Test.test_r3_manager_away_with_requests` |
| Q4 | Context card for a permission or comp-off request | 1 existing data | `request_context` | first_line | off until switched on | `Phase1Test.test_q4_context_cards` |
| D3 | Why did this change? (weekly) | 1 existing data | `why_changed` | l3 | off until switched on | `Phase1Test.test_d3_and_d6_run_on_the_agents_records` |
| D6 | Alerts people ignore | 1 existing data | `ignored_alerts` | l3 | off until switched on | `Phase1Test.test_d3_and_d6_run_on_the_agents_records` |
| P16 | Project end date moved repeatedly | 2 snapshots | `end_date_moved` | l3 | off until switched on | `SnapshotTest.test_p16_end_date_moved_twice` |
| P7 | A task phase stuck too long | 2 snapshots | `phase_stuck` | manager | off until switched on | `SnapshotTest.test_p7_phase_stuck_and_f3_face_missed` |
| R6 | Role permissions changed | 2 snapshots | `role_permission_changed` | l3 | off until switched on | `SnapshotTest.test_r6_and_g5_see_what_changed_not_who` |
| G5 | Sensitive settings changed | 2 snapshots | `sensitive_settings_changed` | l3 | off until switched on | `SnapshotTest.test_r6_and_g5_see_what_changed_not_who` |
| G4 | Sharp drop in records (bulk delete or purge) | 2 snapshots | `bulk_drop` | l3 | off until switched on | `SnapshotTest.test_g4_bulk_delete_and_purge` |
| F3 | Face verification repeatedly missed | 2 snapshots | `face_skipped` | hr | off until switched on | `SnapshotTest.test_p7_phase_stuck_and_f3_face_missed` |
| V14 | 1 July leave reset did not run | 2 snapshots | `leave_reset_check` | l3 | off until switched on | `SnapshotTest.test_v14_leave_reset_not_run` |
| P8 | Later phase started before an earlier one | 3 new reads | `phase_out_of_order` | manager | off until switched on | `Phase3Test.test_p8_phase_out_of_order` |
| A10 | Check-in far from the usual place | 3 new reads | `location_far` | hr | off, needs location checks on | `Phase3Test.test_locations_are_off_by_default_and_coarse_when_on` |
| F7 | Session started at an unusual hour | 3 new reads | `unusual_login` | hr | off, needs location checks on | `Phase3Test.test_locations_are_off_by_default_and_coarse_when_on` |
| H9 | Submitted timesheet not decided | 4 app feed | `timesheet_waiting` | first_line | off, needs the app feed | `FeedTest.test_h9_waiting_and_escalated` |
| H10 | Rejected timesheet not resubmitted | 4 app feed | `timesheet_rejected` | employee | off, needs the app feed | `FeedTest.test_h10_rejected_not_resubmitted` |
| A13 | Attendance month not submitted | 4 app feed | `attendance_not_submitted` | employee | off until switched on | `FeedTest.test_a13_month_not_submitted_and_a13b_waiting` |
| A13B | Attendance report waiting for a decision | 4 app feed | `attendance_report_waiting` | l3 | off until switched on | `FeedTest.test_a13_month_not_submitted_and_a13b_waiting` |
| H11 | Prefill missing entries from timer history | 4 app feed | `timer_prefill` | employee | off, needs the app feed | `FeedTest.test_h11_prefill_from_timer_history` |
| G2 | Backup failed or is old | 4 app feed | `backup_problem` | l3 | off, needs the app feed | `FeedTest.test_g2_backup_failed` |
| K15 | Timer still running after shift end | 4 app feed | `timer_past_shift_end` | employee | off, needs the app feed | `FeedTest.test_k15_works_through_the_feed` |
| K14 | Daily status update drafted | 5 drafts | `daily_status_draft` | employee | off until switched on | `DraftTest.test_drafts_are_prepared_text_for_the_person` |
| K13 | Morning plan: suggested task order | 5 drafts | `morning_plan` | employee | off until switched on | `DraftTest.test_drafts_are_prepared_text_for_the_person` |
| C5 | Monthly client summary drafted | 5 drafts | `client_month_summary` | manager | off until switched on | `DraftTest.test_drafts_are_prepared_text_for_the_person` |
| H12 | Team week summarised for the approver | 5 drafts | `team_week_summary` | manager | off until switched on | `DraftTest.test_drafts_are_prepared_text_for_the_person` |
| P15 | Task list drafted for a new project | 5 drafts | `task_list_draft` | manager | off until switched on | `DraftTest.test_drafts_are_prepared_text_for_the_person` |
| I1 | Intern phase ending soon | interns (decision 1) | `intern_phase_ending` | hr | off until switched on | `InternTest.test_i1_to_i5` |
| I2 | Intern phase ended with no decision | interns (decision 1) | `intern_no_decision` | hr | off until switched on | `InternTest.test_i1_to_i5` |
| I3 | Paid intern phase with no salary | interns (decision 1) | `intern_salary_missing` | hr | off until switched on | `InternTest.test_i1_to_i5` |
| I4 | Probation review pack | interns (decision 1) | `probation_review_pack` | first_line | off until switched on | `InternTest.test_i1_to_i5` |
| I5 | Intern records that disagree | interns (decision 1) | `intern_record_problems` | hr | off until switched on | `InternTest.test_i1_to_i5` |
| E4 | Records left behind by deleted employees | 09 gaps | `deleted_leftovers` | hr | off until switched on | `GapTest.test_removal_consequences` |
| E5 | Work anniversary | 09 gaps | `work_anniversary` | first_line | off until switched on | `GapTest.test_rules_that_disagree` |
| T1 | Open tasks under a closed project | 09 gaps | `tasks_under_closed_project` | manager | off until switched on | `GapTest.test_removal_consequences` |
| T2 | Task assigned outside the project team | 09 gaps | `assignee_not_contributor` | manager | off until switched on | `GapTest.test_removal_consequences` |
| C7 | Project whose client no longer exists | 09 gaps | `client_missing` | l3 | off until switched on | `GapTest.test_removal_consequences` |
| L1 | Decided by someone other than the reporting manager | 09 gaps | `approver_not_manager` | l3 | off until switched on | `GapTest.test_k7_named_blocker_is_told_without_the_note` |
| L2 | Leave charged across a public holiday | 09 gaps | `leave_over_holiday` | l3 | off until switched on | `GapTest.test_rules_that_disagree` |
| L3 | Absent marked on a holiday or leave day | 09 gaps | `absent_marked_wrongly` | l3 | off until switched on | `GapTest.test_rules_that_disagree` |
| M6 | Permission on a full leave day | 09 gaps | `permission_on_leave` | first_line | off until switched on | `GapTest.test_rules_that_disagree` |
| F8 | Many forced sign-outs | 09 gaps | `mass_force_logout` | l3 | off, needs the app feed | `FeedTest.test_f8_many_forced_signouts` |
| O7 | Holiday list problems | 09 gaps | `holiday_list_problems` | l3 | off until switched on | `GapTest.test_rules_that_disagree` |
| K7 | Tell the colleague named as a blocker | 09 gaps | `blocker_named` | employee | off until switched on | `GapTest.test_k7_named_blocker_is_told_without_the_note` |
| S7 | Quarterly asset confirmation | 09 gaps | `asset_confirmation` | employee | off until switched on | `GapTest.test_rules_that_disagree` |
| S9 | Asset fault reported | 09 gaps | `asset_fault_reports` | l3 | on (carries reports) | `SwitchedOffTest.test_every_new_scenario_starts_switched_off` |

Not scheduled checks, so not in the table above:

| ID | What | Where |
|---|---|---|
| Y4 | Policy answers from HR's documents, source quoted; "please ask HR" when nothing matches | `POST /agents-api/me/policy-answer`; the assistant tries it when it does not recognise a question; Policies tab for HR |
| Y6 | Letters and emails drafted from templates for HR (experience, relieving, probation confirmation, internship completion, leave decision) | `POST /agents-api/drafts/letter` (L2/L3 only); Operations Room > Policies > "Draft a letter or email", with Copy draft |
| Y5, V12 | Act after confirmation; fill the leave popup from a typed sentence | Already in `features/assistant/actions.js` (`apply_leave`, `task_timer`, ...). The person always presses the final button |

## 4. The 09 gaps

| Rank / section | Gap | Closed by |
|---|---|---|
| 1 | Timesheet and attendance-report approvals unwatched; TS-05 counts hours | H9, H10, A13, A13B; TS-05 counts the real weekly submit when the feed is on (`specialists/work.py`) |
| 2 | Interns | I1 to I5 |
| 3 | Removal consequences | E4, T1, T2, C7 |
| 4 | Project phases | P7, P8 |
| 5 | Settings changes with no trace | R6, G5 (shift presets, allocation types, comp-off balances, FaceAuth switch), F8 (mass force-logout), G2 (backups). They say what changed, never who: the application does not record that |
| 6 | Rules that disagree | L1 (approver vs reporting manager), L2 (leave over a holiday), L3 (absent on a holiday or leave day), M6 (permission on a leave day). They report the disagreement; which rule is right stays a business decision (09 section 27.2) |
| 7 | Bulk operations | G4 (sharp drop in counts, backup purges, deleted-employee archive) |
| 8 | Catalogue ideas marked New | C1, C5, C6, P13, P15, V9, V10, V11, Q4, H11, H12, S4. S6 is onboarding (held back) |
| 22 | Data the agents cannot see | Intern table, phase columns, role permissions, shift presets, FaceAuth switch and attendance-month markers are now read from Supabase (allowlist in `agents/db/supabase_repo.py`, grants regenerated in `agents/db/migrations/006_supabase_readonly_role.sql`). Timesheet submissions, timers, backups, auth events, allocation types and the deleted-employee archive come through the feed. "Who edited what" is not stored by the application: A14 stays blocked |
| 23.4 | Silent automatic actions | Intern auto-convert (I2, I5), midnight auto-checkout (A7), absent marking (L3), annual leave reset (V14), backup and purge (G2, G4) |
| 23.5 | No waiting-time rule for timesheet and attendance approvals | H9, A13B |

## 5. Enablers (11 plan section 4)

| # | Enabler | Built as |
|---|---|---|
| E1 | Snapshot store | `agents/db/snapshots.py` (record, history, previous, diff) |
| E2 | New read-only readers | `attendance_submissions`, `login_locations`, `shift_presets`, `role_permissions`, `intern_records`, task phases, project descriptions, employee flag, FaceAuth switch (`agents/db/supabase_repo.py`) |
| E3 | Read-only access to backend files | `backend/agents_feed.py` (served) and `agents/db/app_feed.py` (read, cached, GET only) |
| E4 | Drafts | `context["draft"]` on a case; shown under "Prepared draft" with a Copy button in the notification popup. Nothing is sent or saved |
| E5 | Scenario register | `agents/scenarios/register.py`, `GET /agents-api/ops/register`, Register tab. The test `RegisterTest.test_catalogue_and_code_cannot_drift` fails if the catalogue and the code disagree |

Also from section 7 of the plan: every new check has a switch (off), a repeat window, an audience and a run time; digest tiers are set in `agents/core/digest.py` (critical: F8, R6; high: G2, G4, G5, V14, E4, L1, I5; the rest routine); all are kept out of the "also this week" line.

## 6. Not built, and why

| ID | Scenario | Reason |
|---|---|---|
| A14 | Who corrected attendance, and why | The application does not store who edited a day. A15 counts the edits instead |
| S8 | Warranty or licence expiry | No expiry date is stored for assets |
| E6 | Salary revision date | No revision date is stored |
| E3 | Explain bulk-upload errors before import | The upload is checked in the browser before any agent can see it; the application already lists refused rows |
| N2 to N8, X2 to X4, S6, Z4, Z5 | Onboarding and offboarding | Held back by your instruction |

## 7. Safety rules (11 plan section 8), and the test that holds each

| Rule | Held by |
|---|---|
| Read-only against the application | `SwitchedOffTest.test_a_full_cycle_with_everything_switched_on_is_clean_and_writes_nothing`; the read session has no write methods; the feed client has no POST; `BackendFeedTest` checks the route refuses POST |
| No application database change | Snapshots and policy documents are rows in the agents' own store (`SnapshotTest.test_snapshots_live_in_the_agents_store_only`) |
| Only application touch is E3, off by default | `BackendFeedTest.test_off_without_a_token_and_get_only` |
| Minimal data through the feed | `BackendFeedTest.test_feeds_carry_only_the_fields_a_check_needs` (no descriptions, IPs or devices) |
| Employees told about their own cases; patterns go to manager or HR | Audience set per check (table in section 3); V10, S2, A15, F3 go to HR or the manager, never to colleagues |
| Typed notes stay private | K7 tells the named colleague only that someone is waiting on them, never the note (`GapTest.test_k7_named_blocker_is_told_without_the_note`) |
| Email stays off | Unchanged; in-app notices only |
| A model never decides | No check calls a model. Policy answers fall back to the quoted passage; letters are templates unless `AGENTS_LLM_DRAFTS` is on |
| New checks start off | `SwitchedOffTest.test_every_new_scenario_starts_switched_off` |
| Location data | Off by default; rounded to about 10 km when on (`Phase3Test.test_locations_are_off_by_default_and_coarse_when_on`) |

## 8. Turning things on

1. **Dry run on real data** (plan section 9, step 2). Nothing is delivered or stored; only counts are printed:
   `python -m agents.dry_run` (add `--sample` to see one title per check; titles can contain names).
2. **Switch on one check at a time** in the Operations Room, watch it for a few days, tune its settings, then the next.
3. **The feed (H9, H10, H11, G2, F8, K15, TS-05 by submission).** Set the same long random value as `AGENTS_FEED_TOKEN` in `backend/.env` and `AGENTS_APP_FEED_TOKEN` in `agents/.env`, set `AGENTS_APP_FEED_URL` to the backend's address (for example `http://127.0.0.1:5000`), and restart both. Until then those checks show "cannot run" with the reason.
4. **Supabase read-only role.** Four tables and some columns were added to the allowlist. If you use the read-only key, re-run `agents/db/migrations/006_supabase_readonly_role.sql` in the Supabase SQL editor so the role can read them.
5. **Policies.** HR opens Operations Room > Policies and pastes each document. Until then the assistant says no documents have been added.
6. **O1** needs the comp-off validity in days (`AGENTS_COMPOFF_VALID_DAYS`, or the check's own setting). The application has no expiry rule, so it reports nothing until this is set.

## 9. What could not be verified

- The dry run was not run against your live Supabase. Every check was run against a stand-in for the real tables with the real column names. Run `python -m agents.dry_run` on the server before switching anything on (section 8, step 1).
- The Report fault button and the notification popup (Copy draft, colleague picker on "Blocked by someone") need the main backend and the socket server, so they were syntax-checked and covered by API tests but not clicked in a browser. The Register and Policies tabs were clicked through (section 10).

## 10. Final check and fixes (2026-12-11)

Every row of sections 3 to 7 was checked against the code by script (ID, function, audience, starting state, needs, test name). Every row matched except the first item below. Fixed:

| # | Found | Fix | Test |
|---|---|---|---|
| 1 | K15 is registered with the older checks, so on a fresh install with the feed configured it started **on**. Section 3 says it starts off | Starts off like every other 11-plan check (`agents/scenarios/extended.py`, after `CHECKS`). Existing installations keep their own choice | `SwitchedOffTest.test_every_new_scenario_starts_switched_off` now also checks K15 |
| 2 | Y4: a policy pasted with headings straight under the previous line (no blank line) became one passage, so the assistant quoted the whole document for any question | A heading line always starts a new passage (`agents/knowledge/policy_kb.py: split_passages`) | `test_headings_without_blank_lines_still_split_sections` |
| 3 | Y6: `/drafts/letter` failed with a server error when `fields` was missing or not an object | `fields` defaults to empty; a reason is added only when one is given (`agents/knowledge/letters.py`) | `test_letters_are_drafts_for_hr_only` (extended) |
| 4 | Y6 had an API but no screen, so HR could not use it | Operations Room > Policies (HR only): letter type, employee ID, the fields that template uses, Draft, Copy draft. Nothing is sent or saved (`pages/agentOps.js`) | Clicked through in a browser |

Browser check against the demo agents (`AGENTS_DATA_SOURCE=demo`, dev sign-in bypass): the Register tab lists 182 catalogue rows, with A14 blocked and K15, H9 and A10 off with their reasons. In Policies, a document was added and answered from, and an experience letter was drafted for a demo employee with the given last working day.
