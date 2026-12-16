# 14. Real-data learning: closure report for the 13 plan

Date: 2026-12-11. Scope: everything in [13_REAL_DATA_LEARNING_IMPLEMENTATION_PLAN.md](13_REAL_DATA_LEARNING_IMPLEMENTATION_PLAN.md) that can be built in code. Where the plan leaves a choice to you (its section 14), the code uses a safe default behind a setting and the choice is listed in section 9 below. Nothing here writes to the application's database. The agents still read it through the GET-only reader.

Tests: **315 run, all pass, 5 skipped**. The 5 skipped tests are the Postgres store-parity tests; they run only when `AGENTS_TEST_PG_URL` points at a scratch database (no Postgres was available here). 48 tests are new: [agents/tests/test_adapter_cycle.py](agents/tests/test_adapter_cycle.py) (10) and [agents/tests/test_learning13.py](agents/tests/test_learning13.py) (38 including the skipped ones).

## 1. Summary

| Stream (13 plan) | State | Main files | Proof |
|---|---|---|---|
| A. Durable storage (5) | Built. Migration 007, new columns and tables in all three stores, copy tool, refusal to run learning on a memory store | `agents/db/store.py`, `agents/db/sqlite_store.py`, `agents/db/migrations/007_learning_coverage.sql`, `agents/db/migrate_sqlite_to_pg.py`, `agents/config.py` | `MemoryParityTest`, `SqliteParityTest`, `CopyToolTest`, `SettingsTest` |
| B. Adapters (6) | Built. 58 new adapters; every check now has one. 49 are cycle-tested and shown as learning ready | `agents/learning/adapters/scenarios13.py`, `agents/learning/ready.py` | `test_adapter_cycle.py` |
| 6.4 Shared gap | Found and fixed: an open case could be raised a second time | `agents/scenarios/extended.py` | `test_a_watched_case_is_not_raised_twice_while_open` |
| C. Real outcomes (7) | Built: source tagging (live, shadow, backfill), notice exposure, backfill and backtest (off by default) | `agents/learning/experience.py`, `agents/learning/upkeep.py`, `agents/learning/backfill.py` | `ShadowSourceTest`, `UpkeepTest`, `BackfillTest` |
| D. Reaching the gates (8) | Built: weeks-to-gate table, families, a progress line in LRN-02, gate tuning with a floor | `agents/learning/ready.py`, `agents/specialists/learning.py`, `agents/api/app.py` | `PanelsAndApiTest`, `test_gates_have_a_floor` |
| E. Privacy and retention (9) | Built in code: retention job, leaver erasure, L3 erase. The employee notice is yours to approve (section 9) | `agents/learning/upkeep.py` | `UpkeepTest`, `test_erase_endpoint` |
| F. Monitoring and switches (10) | Built: Learning tab (coverage, runs, effect, safety), learning column in the Register, freeze switch | `pages/agentOps.js`, `features/agentApi.js`, `agents/api/app.py` | `LearningApiTest`, `RunLogAndFreezeTest` |

## 2. Stream A: storage

- **New columns on experiences**: `experience_source` (live, shadow or backfill; older rows count as live) and `adapter_version` (`<scenario>@v<n>`). Both are written by every new experience.
- **New tables**: `learning_runs` (one row for each recompute, including which gate held each issue type back) and `notice_exposure` (one row for each delivered notice: opened, button, dismissed, days without a reaction).
- **Where they exist**: MemoryStore and SqliteStore both have them. An older SQLite file gets the new columns automatically when it is opened (`test_an_older_file_gets_the_new_columns`). For PostgresStore they come from migration `007_learning_coverage.sql`, which is idempotent and grants rights to `agents_rw` only if that role exists.
- **New store methods**: `log_learning_run`, `learning_runs`, `upsert_exposure`, `exposures`, `purge_before` and `erase_employee`, the same on all three stores.
- **Copy tool**: `python -m agents.db.migrate_sqlite_to_pg [--apply]`.
  - Without `--apply` it is a dry run that only counts.
  - It keeps IDs, playbook versions and timestamps, and carries the serial counters on.
  - It is safe to run again, because a row that is already there is left alone.
  - It prints the row count of each table in the file and in Postgres, before and after.
  - A table missing on the target is reported as missing, not filled.
- **Refusal at start**: outside the demo, `LEARNING_APPLY=true` with `AGENTS_STORE=memory` is now a startup problem, because learned values would vanish on a restart (`Settings.problems()`).

## 3. Stream B: adapters for every check

All 57 checks added by the 11 plan and Z3 now have an adapter (58 in total). Every scenario in the engine has one (136). The verify modes were chosen from what each check really produces, not only from the plan's table:

| Verify mode | Count | Checks |
|---|---|---|
| Re-run the check on fresh data | 18 | A13, S2, H9, H10, H11, P7, P8, P16, T1, T2, C1, V14, M6, O1, F3, G2, I1, I3 |
| Roll-up (every listed item gone) | 11 | A13B, A15, S4, C6, C7, L1, L2, L3, O7, E4, I5 |
| The reason chosen in the question | 4 | A7, K9, I2, S7 |
| Usefulness only (stated reason) | 25 | summaries and drafts (K13, K14, H12, P13, P15, C5, V7, V9, V11, Q4, I4, E5, S9, D3, D6, Z3), sensitive checks (A10, F7, F8, G4, G5, R6), a pattern for HR (V10), K7 (case expires by itself), R3 (no field shows the fix) |

Where this differs from the plan's table:

- **I2** records the chosen answer (the plan said roll-up). The check asks a question, so the answer is the evidence.
- **A15, L1, L2, L3, F3, P16 and C6** never name a fix. Their items drop out of a look-back window whatever anyone does, so the disappearance is not evidence (13 plan, section 6.2). They record `fix_type = unknown` and learn only whether to retire.
- **K7 and R3** learn usefulness only. K7's case ends when the blocker note ages out. R3 has no field in the application that would show a stand-in was named.

**How each fix type is evidenced**:
- 13 checks name the fix from their own condition (definitive): A13, A13B, C7, E4, G2, H10, H11, H9, I5, O7, P7, P8, V14.
- 10 compare rows kept at detection with the rows afterwards (snapshot and classify): C1 (estimate raised or hours corrected), H11, I1, I3, M6 (permission cancelled or leave changed), O1 (comp-off balance went down), S2 (shift setting changed), S4 (leave moved or shift covered), T1 (tasks closed or project reopened), T2 (task reassigned or contributor added).
- Snapshots hold record IDs, codes and numbers only.

**Thresholds**: C1 (`share`, 0.6 to 1.0) and S2 (`min_minutes`, 15 to 90). Both cases now carry the number the threshold learner compares (`context.metrics`).

**Families** (pooled timing when members are thin):
- approvals_waiting: A13, A13B, H9
- records_wrong: T1, T2, C7, E4, I5, O7
- leave_planning: S4, M6
- time_logged_wrong: H11, K9, together with the existing timesheet checks

**Learning ready** ([agents/learning/ready.py](agents/learning/ready.py)): a check is shown as ready in the Register and the Learning tab only when `test_adapter_cycle.py` runs its whole cycle:
1. facts that trigger the check;
2. the case in the right state, with buttons or a draft where the adapter has them;
3. the facts change the way a person would change them;
4. the recheck closes the case with the expected resolution and fix type;
5. the experience row holds numbers and codes only, with its source and version;
6. no write method exists on the reader.

The test fails if `READY` names a check the suite does not cycle. 49 of the 58 are ready. The 9 not cycled (A10, C5, D3, D6, F3, F7, K7, P16, V14) need multi-day snapshots or location data to trigger. They have adapters and are shown honestly as "not cycled".

## 4. The shared gap the trace found (13 plan, section 6.4)

Tracing the coverage checks through WATCHING showed they use the same path as the original checks. That path had one real fault: `detect()` only skipped case keys raised inside the check's repeat window. A daily check (G2) whose case was still WATCHING the next day raised the same problem again, under a key with a new date.

`CheckScenario.detect` now also skips any case key still open, and any key that matches an open one once its date or week part is removed.

The same trace found a second fault: a roll-up notice held for an administrator's daily digest was counted as "not delivered". Those cases were recorded as if nobody had been told. A notice held for the digest (or a short critical batch) now counts as delivered.

## 5. Stream C: real cases and real outcomes

- **Shadow baseline**: a case raised in shadow mode records `experience_source = shadow`, and its problem disappearing is `resolved_itself` (`ShadowSourceTest`).
- **Notice exposure**: each night `upkeep.exposure` records every delivered notice from the last 30 days: opened (feedback or read time), last button, dismissed ("not applicable"), and the days without any reaction.
- **What each learner reads** (`learners.by_source`):
  - The usual fix, variants, escalation wait, prevention and retire read live rows only.
  - Timing, thresholds and family pooling read live and backfill rows.
  - Shadow rows never reach a learner. They are used only for the Effect panel.
  - Tests prove this: `test_shadow_rows_never_teach_the_usual_fix` and `test_backfill_rows_teach_timing_but_not_the_usual_fix`.
- **Backfill and backtest** (`python -m agents.learning.backfill`): **off by default**. `--apply` refuses unless `AGENTS_LEARNING_BACKFILL=true`. Rows are derived only where the application's timestamps show the outcome:

  | Check | Derived from history |
  |---|---|
  | ATT-01 | A late check-in after the grace time, with minutes late; or a day marked absent |
  | LEV-01 | A leave still pending at 09:00 the day before it starts; decided or not by the start |
  | Q3 | A leave or comp-off request still undecided two working days after it was made |

  - Backfill rows have no delivery time, button or response, because nobody was told at the time.
  - `--apply` can be run again; a row already there is skipped.
  - `--backtest` runs the learners on the older two thirds of the history and checks each timing proposal against the newest third. It writes nothing: no proposal and no learning run.
  - **Not derived**: the other checks the plan lists for backfill (K8 to K10, H3, H4, V1, V3, M1, M3, P1, P2). Deriving them needs per-scenario rules against the real tables, which should be checked on real data first. The module is built so each can be added as one more function.

## 6. Stream D: reaching the gates

- **Gates are unchanged**: 8 experiences from 5 people, 3 for a team.
- **Gate tuning**: `PUT /agents-api/learning/gates` (L3) changes them for one issue type, never below a floor of 5 experiences, 5 people and 3 for a team. Every change is audited.
- **Coverage table** (Learning tab): for each check it shows cases, experiences, people, the gate and the weeks to the gate at the current pace.
- **Learning runs**: each run lists every issue type still held back, by which gate, and how far it is (for example "min_people 2/5").
- **LRN-02 progress line**: the weekly note now has a "Collecting" line such as "6 of 8 cases collected for logged over shift (3 of 5 people)" for the checks nearest their gate. It also says when learning is frozen.

## 7. Stream E: privacy and retention

- **Retention** (nightly, configurable, 0 keeps for ever):
  - experiences 730 days
  - notice exposure 183 days
  - learning runs 730 days
- **Leavers**: an employee deleted in the application (no longer in its employee list) is erased from the learning records once, by a nightly job. An empty read of the employee list never erases anyone (`AGENTS_ERASE_LEAVERS`).
- **Erase on request**: `POST /agents-api/learning/erase` (L3), also a button in the Learning tab's Safety panel. It does the following:
  - Experiences and outcomes keep their numbers but lose the employee ID.
  - Button presses and per-person learned values are deleted. This includes `learned_overrides` in scenario settings.
  - Playbook entries scoped to that person are retired.
  - The action is audited.
- **Not covered by erasure**: case records (workflows and notifications) and the application's own data. Case records keep the retention they already had.

## 8. Stream F: monitoring and switches

- **Learning tab** in the Operations Room has these panels:
  - Safety (L3): frozen or running, capture, apply, backfill, store, retention, people erased, Freeze button, Erase.
  - Coverage
  - Learning runs
  - Effect: when told, the share fixed; when not told (shadow), the share that went away by itself.
- **Quality**: the existing Experience tab already shows "not applicable", "ignored" and "claimed fixed, still open" (button against check).
- **API routes**:

  | Route | Access |
  |---|---|
  | `GET /learning/coverage`, `/learning/runs`, `/learning/effect` | ops |
  | `GET /learning/safety` | L3 |
  | `PUT /learning/freeze`, `PUT /learning/gates`, `POST /learning/erase` | L3 |

  In this codebase "L3" means an administrator who is not L4, as before.
- **Register**: a new Learning column shows ready or not cycled, the verify mode, and the reason when only usefulness is learned.
- **Freeze**: `LEARNING_FREEZE=true` in the environment, or the Freeze button (a reason is required). Experiences keep being recorded. Recompute proposes nothing, nothing learned is applied, and each frozen run is logged as frozen. The existing capture and apply switches are unchanged.

## 9. Decisions still yours (13 plan, section 14)

| # | Decision | What the code does until you decide |
|---|---|---|
| 1 | Store: separate Postgres (recommended), a schema in Supabase, or SQLite | Whatever `AGENTS_STORE` says; SQLite is the default for Supabase. Learning on a memory store is refused outside the demo |
| 2 | Backfill from real history | Off. `AGENTS_LEARNING_BACKFILL=true` plus `--apply` turns it on |
| 3 | Who signs off the employee notice | No notice text is shipped; it needs HR and legal wording. The 13 plan's section 9 lists what it must say |
| 4 | Wave order and who owns each module's fix types | Every new check starts switched off as before. The fix types in section 3 are proposals for module owners to review |
| 5 | Retention periods | 24 months, 6 months, 24 months, in `AGENTS_RETAIN_*` |
| 6 | Scope of per-person learning | Unchanged: per-person values only for the threshold targets and assist hints, never a per-person score |

## 10. Not verified here

- **No Postgres was available.** Migration 007, the PostgresStore methods and the copy tool against a real Postgres are not run. The parity tests run against Postgres as soon as `AGENTS_TEST_PG_URL` is set, and the copy tool's logic is tested against a stand-in.
- **No live data.** Case volumes, weeks to gate, and whether real people's fixes match the proposed fix types depend on the real-data dry run and the waves.
- **Not built**: the Safety panel's "a value applied that later made things worse" check, and the verified-by-data and unknown-fix shares as separate figures.
- **The Learning tab was not driven in a browser.** `node --check` passes, and every route it calls is covered by an API test.
- **Not run on real data**: the restore drill and point-in-time recovery (13 plan, definition of done, item 1) belong to the Postgres you choose.
