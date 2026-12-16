# 04 — AI Scenario Catalog, Module by Module

Every situation found where an agent could alert, ask, assist, automate or govern. Built from the app's pages, backend routes, schedulers and database field names as of 2026-12-08.

This is a backlog to choose from, not a commitment.

**Update 2026-12-08:** 56 of these are now built. They read your real data and run in shadow mode (cases appear in the Operations Room, nothing is sent, nothing is written to the database). Onboarding, offboarding, employee records, and interns and probation were left aside. See [03_IMPLEMENTATION_STATUS.md](03_IMPLEMENTATION_STATUS.md), section 10.

**Update 2026-12-09:** the service now runs live on real data (no shadow default, no pilot list). Learning from corrections adds H13 (time logged over the shift) and K15 (timer running past shift end). **K15 is unavailable on Supabase data**, because running timers are kept in a local backend file and no Supabase table holds them (50 tables checked). P11, Z2, O6, A16 and D4 now re-check the data after they alert. S3, M5, P14, EOD-01, ANL-02 and ANL-03 are notices with nothing to fix, so their outcome is recorded as unverified. See [07_PRODUCTION_REAL_DATA_REPORT.md](07_PRODUCTION_REAL_DATA_REPORT.md).

**Update 2026-12-09 (11 plan):** the 45 scenarios of 11_SCENARIOS_IMPLEMENTATION_PLAN.md and the gaps of 09_AGENT_GAP_ANALYSIS.md are built. Every new one starts switched off; L3 switches them on in the Operations Room, where the Register tab shows each row below with its code, owner agent, on/off and why it cannot run. Checks that read backend files (H9, H10, H11, G2, F8, K15) need the read-only app feed; location checks (A10, F7) need a privacy review first. A14, S8, E6 and E3 stay blocked for the reason given in their row. Onboarding and offboarding stay left aside as agreed.

## How to read it

**Type**

| Type | The agent... |
|---|---|
| Alert | tells the right person |
| Ask | asks for a reason or a decision and records the answer |
| Assist | prepares the answer, draft or summary; the person acts |
| Auto | does a routine step after a person has allowed it |
| Govern | watches for rule breaks, risk or misuse and keeps evidence |

**Status**

| Status | Meaning |
|---|---|
| Built | Code exists in the agents or browser agents. Server-side scenarios read real data in shadow mode; `python start_agents.py --demo` uses sample data |
| App | The application itself already does this |
| Part | Some of it exists |
| New | The app stores the data needed; the rule is not written |
| Data | Something must be captured first |

---

## 1. Attendance and check-in

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| A1 | Not checked in after shift start and grace | Alert | Employee, manager | Built (`ATT-01`) |
| A2 | Still checked in after shift end | Alert | Employee, manager | Built (`ATT-02`) |
| A3 | Repeatedly late in two weeks | Alert | Manager | Built (`ATT-03`) |
| A4 | Whole team missing on one day, likely a system fault | Govern | Manager | Built (`ATT-04`) |
| A5 | Late today: ask the reason, attach it to the day | Ask | Employee | Built 2026-12-08, asks for a reason |
| A6 | Left much earlier than shift end with no permission or leave | Ask | Employee, manager | Built 2026-12-08, asks for a reason |
| A7 | Auto-checkout closed the day: ask for the real checkout time and raise a correction | Ask | Employee | Built 2026-12-09, off until switched on |
| A8 | Checked in on a Sunday or holiday: suggest a comp-off request | Assist | Employee | Built 2026-12-08 |
| A9 | Checked in while on approved leave | Govern | Employee, HR | Built 2026-12-08 |
| A10 | Check-in location far from the usual one | Govern | HR | Built 2026-12-09, off (location checks off until a privacy review) |
| A11 | Absent with no leave request: draft one for the employee | Assist | Employee | Built 2026-12-08 |
| A12 | Month-end: list days that are missing, odd or half recorded before submission | Assist | Employee | Built 2026-12-08 (narrower: only days with a check-in and no check-out) |
| A13 | Attendance month not submitted by the cutoff | Alert | Employee, manager | Built 2026-12-09, off until switched on |
| A14 | Manual edit of an attendance day: record it and ask for a reason | Govern | HR | Blocked: The application does not store who edited an attendance day or why (A15 counts the edits) |
| A15 | Same person's attendance manually corrected often | Govern | HR | Built 2026-12-09, off until switched on |
| A16 | Overtime beyond a weekly limit for several weeks | Alert | Manager, HR | Built 2026-12-08 |

## 2. Shifts

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| S1 | Employee has no shift assigned, so defaults apply silently | Alert | HR | Built 2026-12-08 |
| S2 | Actual arrival times consistently differ from the assigned shift | Assist | HR | Built 2026-12-09, off until switched on |
| S3 | Shift changed: tell the employee and manager what changes for lateness | Alert | Employee | Built 2026-12-08 (narrower: when the shift record changed in the last 24 hours) |
| S4 | Too few people on a shift on a given day after leave | Alert | Manager | Built 2026-12-09, off until switched on |

## 3. Face verification and login security

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| F1 | Re-verification due or missed | Alert | Employee | App |
| F2 | Repeated verification failures, likely camera or lighting | Assist | Employee, manager | Built (`FACEAUTH-01`) |
| F3 | Verification repeatedly skipped by one person | Govern | HR | Built 2026-12-09, off until switched on |
| F4 | Many failed logins or account locked | Govern | HR | Built 2026-12-08 |
| F5 | Account of an inactive employee still enabled or used | Govern | HR | Built 2026-12-08 |
| F6 | Account not used for 60 days | Govern | HR | Built 2026-12-08 |
| F7 | Login at an unusual hour or from an unusual place | Govern | HR | Built 2026-12-09, off (location checks off until a privacy review) |

## 4. Time tracker and tasks

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| K1 | Checked in with no task timer | Ask | Employee | Built |
| K2 | Planned time for the running task used up | Ask | Employee | Built |
| K3 | Timer running while not checked in | Alert | Employee | Built |
| K4 | One timer running for 10 hours | Ask | L1 employee | Built |
| K5 | Task due soon, today or overdue | Alert | Employee | Built |
| K6 | Overdue task: ask why (blocked, unclear, underestimated, other work) and show the manager | Ask | Employee, manager | Built 2026-12-08, asks for a reason |
| K7 | Blocker named in K6 is another person: tell that person | Alert | Colleague | Built 2026-12-09, off until switched on |
| K8 | Task marked done with no time logged | Ask | Employee | Built 2026-12-08 |
| K9 | Much time logged on a task already marked done | Ask | Employee | Built 2026-12-09, off until switched on |
| K10 | Task open with no activity for 5 working days | Ask | Employee | Built 2026-12-08 (narrower: in-progress tasks, 7 days) |
| K11 | Task created without a due date, description or priority | Assist | Creator | Built 2026-12-08 (narrower: due date only; told to the project manager) |
| K12 | Too many tasks due the same day for one person | Alert | Manager | Built 2026-12-08 (narrower: 5 or more tasks) |
| K13 | Morning plan: suggest the order of today's tasks | Assist | Employee | Built 2026-12-09, off until switched on |
| K14 | Draft the daily status update from timer logs | Assist | Employee | Built 2026-12-09, off until switched on |

## 5. Timesheets

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| H1 | Logged hours well below attended hours, same day | Alert | Employee | Built |
| H2 | The same gap, next day, 3 hours or more | Alert | Manager | Built (`TS-06`) |
| H3 | Ask what the unlogged hours were spent on (meeting, support, training, waiting) | Ask | Employee | Built 2026-12-08, asks for a reason |
| H4 | Short logging repeats over several weeks | Alert | Manager | Built 2026-12-08 |
| H5 | Week not submitted on Friday | Alert | Employee, manager | Built (`TS-05`) |
| H6 | Logged hours exceed attended hours | Govern | Manager | Built 2026-12-08 (narrower: more than 14 hours logged in a day) |
| H7 | Identical hours copied day after day | Govern | Manager | Built 2026-12-08 |
| H8 | Entries on a leave day or holiday | Govern | Employee | Built 2026-12-08 |
| H9 | Approver has not acted on a submitted timesheet | Alert | Approver | Built 2026-12-09, off (needs the read-only app feed) |
| H10 | Rejected timesheet not resubmitted | Alert | Employee | Built 2026-12-09, off (needs the read-only app feed) |
| H11 | Prefill the missing entries from timer history for the employee to confirm | Assist | Employee | Built 2026-12-09, off (needs the read-only app feed) |
| H12 | Summarise a team's week for the approver, with unusual rows first | Assist | Approver | Built 2026-12-09, off until switched on |

## 6. Projects, boards and phases

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| P1 | End date within 21 days with overdue tasks | Alert | Project manager | Built (`PRJ-01`) |
| P2 | End date passed and project not closed | Alert | Project manager, L3 | Built 2026-12-08, asks for a reason |
| P3 | Ask the project manager for the delay reason and a new date | Ask | Project manager | Built (asked inside `P2`; a new date is not stored) |
| P4 | Forecast the likely finish date from the recent closing pace | Assist | Project manager | Built 2026-12-08 |
| P5 | One person holds most of the open tasks | Alert | Project manager | Built (`PRJ-02`) |
| P6 | Task reassigned three or more times | Govern | Project manager | Built (`PRJ-03`) |
| P7 | A phase (plan, development, testing, deployment) stuck too long | Alert | Project manager | Built 2026-12-09, off until switched on |
| P8 | Later phase started while an earlier one is still open | Govern | Project manager | Built 2026-12-09, off until switched on |
| P9 | Project with no manager, end date, contributors or tasks | Govern | L3 | Built 2026-12-08 |
| P10 | No time logged on an active project for two weeks | Alert | Project manager | Built 2026-12-08 |
| P11 | Contributor is inactive, leaving or on long leave | Alert | Project manager | Built 2026-12-08 |
| P12 | Time logged by someone who is not a contributor | Govern | Project manager | Built 2026-12-08 |
| P13 | Suggest who can take a task from workload and leave | Assist | Project manager | Built 2026-12-09, off until switched on |
| P14 | Weekly project status written from tasks and hours | Assist | Project manager | Built 2026-12-08 |
| P15 | Draft a task list for a new project from its description | Assist | Project manager | Built 2026-12-09, off until switched on |
| P16 | End date moved repeatedly | Govern | L3 | Built 2026-12-09, off until switched on |

## 7. Clients and billing

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| C1 | Labour cost (hours × contributor rate) nearing the estimate | Alert | Project manager, L3 | Built 2026-12-09, off until switched on |
| C2 | Billable project with contributors missing an hourly rate | Govern | L3 | Built 2026-12-08 |
| C3 | Client with no active project | Assist | L3 | Built 2026-12-08 |
| C4 | Duplicate client records or missing contact details | Govern | Admin | Built 2026-12-08 |
| C5 | Monthly client hours and progress summary draft | Assist | Project manager | Built 2026-12-09, off until switched on |
| C6 | One client taking far more time than planned | Alert | L3 | Built 2026-12-09, off until switched on |

## 8. Leave

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| V1 | Leave starts tomorrow and is still pending | Alert | Approver | Built (`LEV-01`) |
| V2 | Several teammates on leave the same week | Alert | Manager | Built (`LEV-02`) |
| V3 | Request takes the balance below zero | Govern | Approver | Built (`LEV-03`) |
| V4 | Repeated rejections for one person | Govern | L3 | Built (`LEV-04`) |
| V5 | Dates overlap an existing request (no overlap check found when applying) | Govern | Employee | Built 2026-12-08 |
| V6 | Tasks due during the leave: ask who covers them | Ask | Employee, manager | Built 2026-12-08, asks for a reason |
| V7 | Before approving, show balance, team overlap and deadlines together | Assist | Approver | Built 2026-12-09, off until switched on |
| V8 | Unused balance before the 30 June reset | Alert | Employee | Built 2026-12-08 (narrower: runs in May and June only) |
| V9 | Suggest dates with the least team impact | Assist | Employee | Built 2026-12-09, off until switched on |
| V10 | Frequent short leave next to Sundays or holidays | Govern | HR | Built 2026-12-09, off until switched on |
| V11 | Long absence ending: welcome-back summary of what changed | Assist | Employee | Built 2026-12-09, off until switched on |
| V12 | Fill a leave request from a typed sentence | Assist | Employee | Built (assistant: fills the leave popup; the person submits) |
| V13 | Employee has no balance row or allocation type | Govern | HR | Built 2026-12-08 |

## 9. Permission (short leave)

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| M1 | Not back after the permission ended | Alert | Employee, manager | Built (`PRM-01`) |
| M2 | Frequent overruns | Alert | Manager | Built (`PRM-02`) |
| M3 | Make-up hours due and not done by the make-up date | Alert | Employee, manager | Built 2026-12-08 |
| M4 | Permission request pending close to its start time | Alert | Approver | Built 2026-12-08 |
| M5 | Permission raised for someone else: confirm with them | Govern | Employee | Built 2026-12-08 |

## 10. Comp-off and holidays

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| O1 | Comp-off about to expire | Alert | Employee | Built 2026-12-09, off (enter the comp-off validity first) |
| O2 | Comp-off claim with no attendance on the worked date | Govern | Approver | Built 2026-12-08 |
| O3 | Worked a holiday but never claimed | Assist | Employee | Built (same check as `A8`) |
| O4 | Approved comp-off not credited to the balance | Govern | HR | Built 2026-12-08 |
| O5 | Holiday list for next year not entered | Alert | HR | Built 2026-12-08 |
| O6 | Upcoming holiday affects a project deadline | Alert | Project manager | Built 2026-12-08 (narrower: holiday in the last week before the end date) |

## 11. Employee records

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| E1 | Missing manager, department, designation or joining date | Govern | HR | Part (`EMP-02`) |
| E2 | Duplicate email or phone | Govern | HR | App |
| E3 | Wrong or malformed values in a bulk upload, explained before import | Assist | HR | Blocked: Bulk upload is checked in the browser before the agents can see it; the application already lists refused rows |
| E4 | Deleting an employee who still holds assets, tasks or reports | Govern | HR | Built 2026-12-09, off until switched on |
| E5 | Work anniversary and birthday reminders | Alert | Manager | Built 2026-12-09, off until switched on |
| E6 | Salary revision date approaching | Alert | HR only | Blocked: The application stores no salary revision date |

## 12. Hierarchy and roles

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| R1 | Reports left under an inactive manager | Govern | HR | Built (`EMP-01`) |
| R2 | Manager's access level does not match their duties | Govern | HR | Built (`EMP-03`) |
| R3 | Manager on leave with approvals waiting: name a stand-in | Ask | Manager | Built 2026-12-09, off until switched on |
| R4 | One manager with too many direct reports | Alert | L3 | Built 2026-12-08 |
| R5 | Reporting loop or person reporting to themselves | Govern | HR | Built 2026-12-08 |
| R6 | Role permission changed: log and tell L3 | Govern | L3 | Built 2026-12-09, off until switched on |
| R7 | Quarterly review of who has admin access | Govern | L3 | Built 2026-12-08 |
| R9 | Active employee with no reporting manager | Govern | L3 | Built 2026-12-08 |

## 13. Recruitment and onboarding

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| N1 | Checklist or stage overdue | Alert | HR | Built (`ONB-01`) |
| N2 | Interview scheduled, result not recorded | Alert | HR | Left aside (onboarding and offboarding, held back by agreement) |
| N3 | Offer sent, no reply after a few days | Assist (draft follow-up) | HR | Left aside (onboarding and offboarding, held back by agreement) |
| N4 | Documents requested and not uploaded | Assist (draft reminder) | HR | Left aside (onboarding and offboarding, held back by agreement) |
| N5 | Documents uploaded and waiting for verification | Alert | HR | Left aside (onboarding and offboarding, held back by agreement) |
| N6 | Joining date near with no login, asset, shift or manager | Alert | HR, IT | Left aside (onboarding and offboarding, held back by agreement) |
| N7 | First-week guide for the new joiner | Assist | Employee | Left aside (onboarding and offboarding, held back by agreement) |
| N8 | Summarise a candidate's progress for the decision maker | Assist | HR | Left aside (onboarding and offboarding, held back by agreement) |

AI should never rank, accept or reject candidates.

## 14. Interns and probation

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| I1 | Internship, training or probation ending in 15 days | Alert | HR, manager | Built 2026-12-09, off until switched on |
| I2 | Phase ended and no decision recorded | Ask | HR | Built 2026-12-09, off until switched on |
| I3 | Paid phase starting: check the salary figure is filled | Govern | HR | Built 2026-12-09, off until switched on |
| I4 | Gather attendance and task history for a probation review | Assist | Manager | Built 2026-12-09, off until switched on |
| I5 | Marked converted but no employee record | Govern | HR | Built 2026-12-09, off until switched on |

## 15. Offboarding

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| X1 | Asset still assigned after the person left | Alert | HR | Built (`ASSET-01`) |
| X2 | Exit checklist: assets, tasks, projects, reports, login | Assist | HR | Left aside (onboarding and offboarding, held back by agreement) |
| X3 | Hand over open tasks before the last day | Ask | Manager | Left aside (onboarding and offboarding, held back by agreement) |
| X4 | Login still active after the release date | Govern | HR | Left aside (onboarding and offboarding, held back by agreement) |

## 16. Assets

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| S5 | One asset assigned to two people, or "in use" with no owner | Govern | Admin | Built 2026-12-08 |
| S6 | New joiner with no asset | Alert | IT | Left aside (onboarding and offboarding, held back by agreement) |
| S7 | Ask holders to confirm what they have, each quarter | Ask | Employee | Built 2026-12-09, off until switched on |
| S8 | Warranty or licence expiry | Alert | IT | Blocked: The application stores no warranty or licence expiry date for assets |
| S9 | Report a fault from chat | Assist | Employee | Built 2026-12-09 (on: carries reports made from the Assets page) |

## 17. Inbox and approvals (all request types)

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| Q1 | Daily summary of what is waiting | Alert | Approver | Built |
| Q2 | Result of your request | Alert | Employee | Built |
| Q3 | Any request older than 2 working days, then escalate | Alert | Approver, L3 | Built 2026-12-08 |
| Q4 | Context card per request: history, balance, clashes | Assist | Approver | Built 2026-12-09, off until switched on |
| Q5 | Rejection with no reason | Ask | Approver | Built 2026-12-08, asks for a reason |
| Q6 | Someone approving their own request | Govern | L3 | Built 2026-12-08 |

## 18. Assistant chat

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| Y1 | Questions about own attendance, leave and tasks | Assist | Employee | Built |
| Y2 | Team questions for managers, limited by access level | Assist | Manager | Built |
| Y3 | "What needs my attention?" | Assist | Employee | Built (L1) |
| Y4 | Answer HR policy questions from your policy documents | Assist | Everyone | Built 2026-12-09 (empty until HR adds policy documents) |
| Y5 | Do an action after confirmation (start timer, apply leave) | Auto | Employee | Built (assistant: acts only after the person confirms) |
| Y6 | Draft emails and letters | Assist | HR | Built 2026-12-09 (templates; HR checks and sends) |

## 19. Management analytics

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| D1 | End-of-day digest | Assist | L3 | Built (`EOD-01`) |
| D2 | Weekly trends and organisation health | Assist | L3, L4 | Built (`ANL-02`, `ANL-03`) |
| D3 | Plain-language answer to "why did this change?" | Assist | L3 | Built 2026-12-09, off until switched on |
| D4 | Capacity for the next two weeks after leave and holidays | Assist | L3 | Built 2026-12-08 |
| D5 | Sustained overwork signals, as a support prompt and never a score | Alert | Manager | Built (same check as `A16`) |
| D6 | Which alerts are ignored, so they can be retired | Govern | L3 | Built 2026-12-09, off until switched on |

## 20. System, data and governance

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| G1 | Nightly backup | Auto | Admin | App |
| G2 | Backup failed or is old | Alert | Admin | Built 2026-12-09, off (needs the read-only app feed) |
| G3 | A scheduled job (leave reset, auto-checkout) did not run | Alert | Admin | Built 2026-12-08 (narrower: only sessions left open overnight) |
| G4 | Bulk delete or data purge requested | Govern | L3 | Built 2026-12-09, off until switched on |
| G5 | Record who changed sensitive data | Govern | L3 | Built 2026-12-09, off until switched on |
| G6 | Two agent rules disagree about one person | Govern | L3 | Built (`POL-01`) |
| G7 | The same exception granted repeatedly | Govern | L3 | Built (`POL-02`) |

**Blocker for G4, G5, A14 and A15.** In the code read for this catalog, most backend write routes do not check who is calling, including deleting an employee (`DELETE /api/employees/<id>`), editing attendance (`/api/attendance/manual-edit`) and purging old data (`/api/admin/purge-old-data`). The Nginx config adds no check either. This was found by reading code and was not tested. It is a security problem to fix in its own right, and until it is fixed no agent can say who did something. The fix is planned in [05_SECURITY_FIX_PLAN.md](05_SECURITY_FIX_PLAN.md); only its record-only stage has been added.

## 21. Across modules

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| Z1 | Task overdue and its owner is on approved leave | Alert | Project manager | Built 2026-12-08 |
| Z2 | Deadline week with most of the team on leave | Alert | Project manager | Built 2026-12-08 |
| Z3 | Late, low logging and overdue tasks together: one private check-in prompt, not three alerts | Ask | Manager | Built 2026-12-08 |
| Z4 | New joiner readiness across account, asset, shift, manager and tasks | Assist | HR | Left aside (employee module) |
| Z5 | Leaver clearance across the same five | Assist | HR | Left aside (employee module) |

---

## 22. Added while building (gap analysis 09 and the engine itself)

| # | Scenario | Type | For | Status |
|---|---|---|---|---|
| V14 | The 1 July leave reset did not run (balances unchanged) | Govern | HR | Built 2026-12-09, off until switched on |
| A13B | Attendance month report waiting for a decision | Alert | Approver | Built 2026-12-09, off until switched on |
| T1 | Open tasks under a completed or closed project | Govern | Project manager | Built 2026-12-09, off until switched on |
| T2 | Task assigned to someone outside the project team | Govern | Project manager | Built 2026-12-09, off until switched on |
| C7 | Project whose client no longer exists | Govern | L3 | Built 2026-12-09, off until switched on |
| L1 | Leave decided by someone other than the reporting manager | Govern | HR | Built 2026-12-09, off until switched on |
| L2 | Leave charged across a public holiday | Govern | HR | Built 2026-12-09, off until switched on |
| L3 | Absent marked on a holiday or an approved leave day | Govern | HR | Built 2026-12-09, off until switched on |
| M6 | Permission taken on a full leave day | Govern | HR | Built 2026-12-09, off until switched on |
| F8 | Many forced sign-outs in a short time | Govern | L3 | Built 2026-12-09, off (needs the read-only app feed) |
| O7 | Holiday list problems (duplicates, Sundays, missing year) | Govern | HR | Built 2026-12-09, off until switched on |
| H13 | Time logged over the shift length | Ask | Employee | Built 2026-12-09 (`H13`) |
| K15 | Task timer still running after shift end | Alert | Employee | Built 2026-12-09, off (needs the read-only app feed) |
| COMPOFF-01 | Comp-off claim waiting for a decision | Alert | Approver | Built (`COMPOFF-01`) |
| DIG-01 | Daily digest for administrators | Assist | L3 | Built (`DIG-01`) |
| LRN-01 | Learned thresholds proposed for review | Govern | L3 | Built (`LRN-01`) |
| LRN-02 | Learned playbook entries proposed for review | Govern | L3 | Built (`LRN-02`) |

---

## 23. Critical alerts with buttons (16 plan)

Sent at once, never held for the daily digest, each with the buttons that solve it. The alert closes by itself when the problem is solved. While one of these is on, the older check it covers stays quiet, so nobody is told twice.

| ID | Scenario | Type | For | Status |
|---|---|---|---|---|
| SEC-01 | Account locked | Alert | L3, manager | Built 2026-12-15 (`SEC-01`), on; covers F4 |
| SEC-02 | Several accounts locked together | Alert | L3 | Built 2026-12-15 (`SEC-02`), on |
| SEC-03 | Someone became an admin | Alert | L3 | Built 2026-12-15 (`SEC-03`), on |
| SEC-04 | Inactive employee can still sign in | Alert | L3 | Built 2026-12-15 (`SEC-04`), on; covers F5 |
| SEC-05 | Password of an admin changed | Alert | L3 | Built 2026-12-15 (`SEC-05`), on; needs the read-only app feed |
| SEC-06 | Many refused requests from one person | Alert | L3 | Built 2026-12-15 (`SEC-06`), on; needs the read-only app feed |
| SYS-01 | Database can’t be reached | Alert | L3 | Built 2026-12-15 (`SYS-01`), on |
| SYS-02 | Portal server doesn’t answer | Alert | L3 | Built 2026-12-15 (`SYS-02`), on |
| SYS-03 | The same server error again and again | Alert | L3 | Built 2026-12-15 (`SYS-03`), on; needs the read-only app feed |
| SYS-04 | A nightly job didn’t run | Alert | L3 | Built 2026-12-15 (`SYS-04`), on; covers G2, V14 |
| SYS-05 | Emails are failing | Alert | L3 | Built 2026-12-15 (`SYS-05`), on; needs the read-only app feed |
| SYS-06 | A change by an agent was not saved | Alert | L3 | Built 2026-12-15 (`SYS-06`), on |
| SET-01 | Active employee without a usable shift | Alert | L3 | Built 2026-12-15 (`SET-01`), on; covers S1 |
| SET-02 | Shift preset changed while in use | Alert | L3 | Built 2026-12-15 (`SET-02`), on |
| SET-03 | A role lost a page it needs | Alert | L3 | Built 2026-12-15 (`SET-03`), on |
| DATA-01 | Login missing or double | Alert | L3 | Built 2026-12-15 (`DATA-01`), on |
| DATA-02 | Attendance that can’t be right | Alert | Manager, L3 | Built 2026-12-15 (`DATA-02`), on |
| DATA-03 | Leave balance below zero | Alert | L3 | Built 2026-12-15 (`DATA-03`), on |
| DATA-04 | Open task of someone who left | Alert | Project manager | Built 2026-12-15 (`DATA-04`), on |
| APR-01 | Request with nobody to approve it | Alert | L3 | Built 2026-12-15 (`APR-01`), on |

## 24. Added by your own admins

"+ Add scenario" on the agents page. They get the codes USR-001, USR-002 and so on, are listed on that page with all their versions, and are not repeated here. A new one starts switched off, and one that would send more than 25 alerts in one go switches itself off.

---

## Rules for what AI may do

| Level | Examples | Rule |
|---|---|---|
| May do alone | Detect, remind, summarise, draft | Capped per person per day |
| After one click by the person | Check in, start a timer, send a drafted request | Uses the app's own buttons and checks |
| Human decision only | Approvals, salary, hiring, probation outcome, discipline, attendance corrections | AI supplies facts, never the verdict |
| Never | Rank employees, judge reasons for lateness or illness, use face or location data beyond its stated purpose | — |

Reasons people type can contain health or family details. Show them only to the manager and HR, and set how long they are kept.

## Suggested build order

| Order | Build | Unlocks |
|---|---|---|
| 0 | Caller checks on backend write routes (record-only so far) | Safety, and any audit scenario |
| 1 | Connect the agent service to real data in shadow mode (done) | Every `Built` server scenario |
| 2 | One shared "ask and record the answer" popup (done); a table to keep the answers (not done) | A5, A6, K6, H3, P3, V6 |
| 3 | Overdue project and approval ageing | P2, Q3, H9, M4 |
| 4 | Date-based reminders | I1, I2, N2–N5, M3, V8 |
| 5 | Joiner and leaver checklists | N6, X2–X4, Z4, Z5 |
| 6 | Drafting and question answering with an AI model | P14, H11, Y4, Y6, D3 |

Steps 1 to 5 are ordinary rules and need no AI model. A language model matters at step 6, for writing and understanding text.
