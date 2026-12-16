# 11. Plan: build the scenarios that are not built yet

**Status 2026-12-09: built.** Decisions taken and every item closed in [12_SCENARIOS_CLOSURE_REPORT.md](12_SCENARIOS_CLOSURE_REPORT.md). The plan below is kept as written.

Date: 2026-12-09. Folder: `self learning agent officehub360 dec 9` (the correct folder). **This is a plan only. Nothing has been built or changed.**

Starting point: [04_SCENARIO_CATALOG.md](04_SCENARIO_CATALOG.md) (163 entries) and [09_AGENT_GAP_ANALYSIS.md](09_AGENT_GAP_ANALYSIS.md).

## 1. Short answer to "will these be stored in a knowledge base that the agents check?"

**Not today, and not as the plan below does it.** Here is where things live now:

| Thing | Where it lives today | Does an agent read it while working? |
|---|---|---|
| The scenario rules (what to look for, who to tell, how to escalate) | **Python code** (`agents/scenarios/catalog.py`, `extended.py`) | Yes, because it is the program |
| On/off, shadow mode, thresholds per scenario | The agents' own database, table `agents.scenarios` (editable in the Operations Room) | Yes |
| What the agents learned (suggestions, playbook, per-person values) | The agents' own database, with approval and rollback | Yes, once an L3 approves |
| Message wording and help buttons | Code (`delivery/templates.py`, the Assist Catalog) | Yes |
| The scenario catalogue (`04_SCENARIO_CATALOG.md`) | A document for people | **No.** The agents never read it. It is the to-do list |
| HR policy documents ("what is our notice period?") | Do not exist in the project | No. This is catalogue item Y4 and needs a real knowledge base |

So the agents do not "look up a scenario in a knowledge base and proceed". They are rule-based programs. A new scenario becomes real when someone writes its detector, message and tests. An AI model is used only to word messages and to understand typed sentences. It never decides.

This plan therefore does two separate things:
1. **Builds the scenarios** (sections 3 to 9).
2. **Adds a real, readable knowledge layer** (section 10): a machine-readable scenario register so the Operations Room shows what each scenario is, and an HR policy knowledge base for question answering, if you supply the documents.

## 2. What is left

The catalogue has 163 entries: 94 built, 3 the application already does, **66 not built** (41 New, 13 Data, 10 Part, 2 left aside).

| Group | Count | What happens |
|---|---|---|
| Held back by your earlier instruction (onboarding, offboarding, employee records, interns, new-joiner readiness) | 21 | Not in this plan unless you say so. Listed in section 11 |
| In this plan | 45 | 24 New, 9 Part, 12 Data |

The 21 held back: N2, N5, N6, N7, N8, X2, X3, X4, E1, E3, E4, E5, E6, I1 to I5, S6, Z4, Z5. Note the gap analysis ranked Interns second; that is your call (decision 1 in section 12).

## 3. How one new scenario is built (the recipe)

The framework already exists, so most scenarios are small. For a scenario `Xn`:

1. **Detector.** One function in `agents/scenarios/extended.py` that takes the day's facts (`Env`) and the settings and returns cases (who, what, key, facts). `Env` already offers employees, access levels, shifts, holidays, leaves, tasks, projects, contributors, attendance and logged hours.
2. **Register it** with one `_check(...)` line: ID, owning agent, name, audience (employee, first line, manager, HR, L3), how often it may repeat, and an optional "ask" list so the person can answer with a reason.
3. **New data, if needed.** Add a read in `readonly_repo.py` and `supabase_repo.py`, and a stand-in in `demo_repo.py`. Reads only; the read-only guard stays on.
4. **Message text.** One template named `x_<id>` in `delivery/templates.py`, with the title, body and facts.
5. **Learning hook (optional).** A learning adapter, only where a person's usual pattern should change the threshold.
6. **Tests.** Facts in, expected case and message out (pattern in `tests/test_new_scenarios.py`), plus one test that nothing is written to the app.
7. **Docs.** Update the status in `04_SCENARIO_CATALOG.md` and the counts in `03_IMPLEMENTATION_STATUS.md`.

Rule for every new scenario: **it starts switched off** (`default_enabled=False`). Production starts new scenarios live by design, so switching off is the safe default. An L3 switches each one on in the Operations Room after looking at what it would raise (section 9).

## 4. What has to be built once (enablers)

| # | Enabler | What it is | Unlocks | Size |
|---|---|---|---|---|
| E1 | **Snapshot store** | The agents keep their own daily snapshot of a few settings and counts (project end dates, role permissions, leave balances and allocations, comp-off balances, head-count, shift presets) in **their own database, not the application's**. Today-versus-yesterday gives "what changed", though not "who changed it" | P16, P7, R6, G5, G4, F3, settings-change watching | M |
| E2 | **New read-only readers** on tables that already exist | Project task phase columns (P8), attendance location (A10), login location and hour (F7) | P8, A10, F7 | S each |
| E3 | **Read-only access to data the application keeps in files** | Timesheet submissions and approvals, running timers, backup logs are in backend files, not the database. Needs a small read-only endpoint added to the application | H9, H10, H11, A13, G2, K15 | M. Touches the application, so your approval first |
| E4 | **Draft output type** | A case type that carries a prepared text (summary, draft) for the person to copy; nothing is sent or saved by the agent | K14, C5, H12, P15, Y6 | S |
| E5 | **Scenario register** | A machine-readable list built from the catalogue so the Operations Room shows status, owner, data used and last run for every scenario | Section 10 | S |

E1 is worth a decision: it adds tables to the agents' own database, not the application's. I believe that fits "no database changes", which I understand to mean the application's Supabase data, but I want you to confirm (decision 2).

## 5. Build order

| Phase | Contents | Needs | Items |
|---|---|---|---|
| **0. Foundation** | E5 register, E4 draft type, a shared test helper, `default_enabled=False` for all new checks | Nothing | - |
| **1. Existing data only** | Rules and templates on data the agents already read | Nothing new | S4, K9, C1, C6, V7, V9, V10, V11, A7, A15, O1, R3 (lite), Q4, D3, D6, S2 (finish), P13 |
| **2. Snapshots** | E1, then change-watching | E1 | P16, P7, R6, G5 (what changed, not who), G4 (head-count drop), F3 |
| **3. Small new reads** | E2 | E2 | P8, A10, F7 |
| **4. Application-held data** | E3, then the unwatched approvals | E3 and your approval | H9, H10, A13, H11, G2 |
| **5. Drafts and chat** | E4 | E4 | K14, C5, H12, P15 (templated first), Y6, K13, V12, Y5 |
| **6. Knowledge base** | Section 10 | Policy documents from HR | Y4 |
| **Stays blocked** | The application must store something first | - | A14, K7, S7, S8, S9 |

Why this order: phase 1 shows value with no new data and no risk; phase 2 unlocks the "changed settings" family; phases 3 and 4 depend on decisions or application access.

## 6. Scenario by scenario

Size: S = one detector, one template, tests (about a day); M = also a reader or storage (a few days); L = new storage, language model or screens (a week or more). These are my estimates, not measured.

### Phase 1 (existing data)
| ID | What it does | Type | Who is told | Data used | Size |
|---|---|---|---|---|---|
| S4 | Too few people on a shift on a given day once leave is counted | Alert | L3 | Shifts, leaves, holidays, employees | S |
| K9 | Much time logged on a task already marked done | Ask | Employee, then manager | Tasks, timesheet logs | S |
| C1 | Hours times contributor rate is nearing the project estimate | Alert | Project manager, L3 | Logs, hourly rates, estimate cost | S |
| C6 | One client is taking far more time than planned | Alert | L3 | Logs, estimates, projects | S |
| V7 | Before approving a leave, show balance, team overlap and deadlines together | Assist | Approver | Balances, leaves, tasks | M (also in the assistant) |
| V9 | Suggest the dates with the least team impact | Assist | Employee | Leaves, holidays, tasks | S |
| V10 | Frequent short leave next to Sundays or holidays | Govern | HR | Leaves, holidays | S |
| V11 | Welcome-back summary after a long leave | Assist | Employee | Leaves, tasks, approvals | S |
| A7 | Auto-checkout closed the day: ask for the real checkout time | Ask | Employee | Attendance, sessions | S |
| A15 | The same person's attendance is often corrected by hand | Govern | HR | The manual-edit tag already read | S (counts only; who edited is not stored) |
| O1 | Comp-off expiring: switch on by entering the company's validity days | Alert | Employee, manager | Comp-off | S (a setting, not code) |
| R3 (lite) | Manager on leave while approvals wait: tell L3. Naming a stand-in needs a new field | Alert | L3 | Leaves, pending requests | S |
| Q4 | A context card per request: history, balance, clashes | Assist | Approver | Leaves, permissions, tasks | M |
| D3 | Plain answer to "why did this change?" from the two latest digests | Assist | L3, L4 | Digest history | M |
| D6 | Which alerts are ignored, so they can be retired | Govern | L3 | Notice feedback, outcomes | S |
| S2 | Learned grace for consistent early or late arrivals: finish the approval step | Assist | L3 | Learning data | S |
| P13 | Suggest who can take a task from workload and leave | Assist | Manager | Tasks, leaves, contributors | M |

### Phase 2 (snapshots)
| ID | What it does | Size |
|---|---|---|
| P16 | A project end date moved repeatedly | S after E1 |
| P7 | A phase stuck too long (needs when a phase changed, from snapshots) | M |
| R6 | A role's permissions changed: tell L3 what changed (not who) | S |
| G5 | Sensitive settings changed: allocation types, shift presets, comp-off balances | M |
| G4 | Head-count or record count dropped sharply in a day (bulk delete or purge) | S |
| F3 | One person's face verification is repeatedly overdue or missed | S |

### Phase 3 (small new reads)
| ID | What it does | Size |
|---|---|---|
| P8 | A later phase started while an earlier one is still open | S |
| A10 | Check-in location far from the person's usual one | M (privacy review) |
| F7 | Login at an unusual hour or place | M (privacy review) |

### Phase 4 (application-held data, needs your approval)
| ID | What it does | Who | Size |
|---|---|---|---|
| H9 | The approver has not acted on a submitted timesheet | Approver, then L3 | M |
| H10 | A rejected timesheet has not been resubmitted | Employee, manager | S |
| A13 | The attendance month was not submitted by the cutoff | Employee, manager | M |
| H11 | Prefill missing timesheet entries from timer history for the employee to confirm | Employee | L (assist, never saves) |
| G2 | The backup failed or is old | L3 | M |
| (fix) | TS-05 should use the real submitted flag, not hours logged | - | S |

### Phase 5 (drafts and chat)
| ID | What it does | Size |
|---|---|---|
| K14 | Draft the daily status update from timer logs | S, templated |
| C5 | Monthly client hours and progress summary draft | S |
| H12 | Summarise a team's week for the approver, unusual rows first | M |
| P15 | Draft a task list for a new project from its description | L (needs the language model, and a decision on what leaves the system) |
| Y6 | Draft emails and letters | L |
| K13 | Morning plan: suggest the order of today's tasks | M |
| V12 | Fill a leave request from a typed sentence: the assistant already does most of this | S |
| Y5 | Do an action after confirmation: assistant already covers the common ones; extend the list | M |

### Stays blocked
| ID | Why |
|---|---|
| A14 | The application does not store who edited an attendance day |
| K7 | The "blocked by" answer does not name a person |
| S7, S8, S9 | The application has no quarterly confirmation, warranty date or fault-report record |
| Y4 | Needs the knowledge base in section 10 |

## 7. Settings every new scenario gets

- A switch (default off), a repeat window, an audience, and its own run time.
- A tier for the daily digest: routine, high or critical. Only failures of the F4 kind (security, immediate harm) may be critical.
- The per-person daily cap and de-duplication already apply.
- It is left out of the "also this week" line unless it should join it.

## 8. Safety rules (unchanged and enforced by tests)

- Read-only against the application. Any new read goes through the existing read-only guard.
- No application database changes. Snapshots and drafts live in the agents' own database.
- No change to existing application logic or screens. The only application touch in this plan is E3, which needs your approval.
- Employees are told about their own cases only; patterns about a person go to their manager or HR, as in the current rules.
- Typed notes stay private under the existing rule (HR, admins and the person's manager only).
- Email stays off.
- Language-model use is optional and for wording only. No decision is made by a model.

## 9. Rollout and testing

1. **Unit tests** for each detector with facts in and the expected case out, plus the "writes nothing" check. The suite today is 218 agent tests; every new scenario adds its own.
2. **Real-data dry run, read-only.** The same method used for the production report: run the detector against live data without sending anything and look at the counts and a sample (names hidden where needed).
3. **Enable one at a time.** An L3 switches a scenario on in the Operations Room, watches the cases for a few days, and tunes the threshold before the next one.
4. **Digest first.** New checks start in the daily digest tier unless there is a reason to alert at once.
5. **Done means:** tests pass, a real-data dry run is clean, the catalogue and status documents are updated, and the Operations Room shows the scenario.

## 10. The knowledge layer (answers your question properly)

### 10a. Scenario register (Phase 0)
A machine-readable file generated from the catalogue and the code: ID, name, owner agent, data used, audience, status, thresholds, last run, last case count. The Operations Room shows it, so a person can see what any scenario is and whether it is on. The agents still run from code. The register is for people and for audit, so the catalogue document and the running system cannot drift apart without a test noticing.

### 10b. HR policy knowledge base (Phase 6, optional)
For questions like "what is the notice period" or "how many comp-offs can I carry".
- **Source:** the HR policy documents you provide. I did not find any in the project.
- **Storage:** the agents' own database, split into passages with the document name and date.
- **Search:** keyword search first; a language-model step only to read the matching passages and phrase the answer.
- **What the model sees:** the question and the policy passages only, never a person's data.
- **Answer style:** a short answer with the source quoted. If nothing matches, it says so and points to HR; it does not guess.
- **Who maintains it:** HR adds or retires documents; each change is logged.
- **Where it shows:** in the assistant chat (catalogue Y4).

### 10c. What this still does not make the agents do
They will not "read the catalogue and decide". They will run the scenarios you have switched on, with settings and approved learning from their own database, and answer policy questions from the documents HR loads.

## 11. Held back (21)

| Area | Entries |
|---|---|
| Employee records | E1, E3, E4, E5, E6 |
| Interns | I1, I2, I3, I4, I5 |
| New-joiner assets and readiness | S6, Z4, Z5 |

## 12. Decisions needed

1. **Interns.** Bring I1 to I5 into this plan (reads the existing intern table, no application change)? They were left aside earlier, but the gap analysis ranked them second.
2. **Snapshots (E1).** Are new tables in the agents' own database acceptable under "no database changes"? Phase 2 depends on it.
3. **Application access (E3).** May we add one small read-only endpoint to the application to expose timesheet and attendance submissions, timers and backup status? Phase 4 depends on it, and it is the only application touch in this plan.
4. **Policy documents.** Can HR supply the policy documents for the knowledge base (Phase 6)?
5. **Location data (A10, F7).** Do you want location checks at all? They are sensitive; a privacy review comes first.
6. **Language model for drafts (P15, Y6).** Allowed, or templates only?

## 13. Suggested first step

Phase 0 plus the six cheapest Phase 1 items (S4, K9, C1, V10, A7, A15). They need no new data and no approvals, they are easy to review, and they prove the recipe before the larger phases.
