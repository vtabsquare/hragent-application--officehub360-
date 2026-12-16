# 09. Agent Gap Analysis: what the application does vs what the agents know

**Status 2026-12-09: closed.** Every ranked gap is built; see [12_SCENARIOS_CLOSURE_REPORT.md](12_SCENARIOS_CLOSURE_REPORT.md), section 4. The analysis below is kept as written.

Date: 2026-12-09. Compares [08_APPLICATION_FUNCTIONALITY_INVENTORY.md](08_APPLICATION_FUNCTIONALITY_INVENTORY.md) with the agents in `agents/` and the scenario list in [04_SCENARIO_CATALOG.md](04_SCENARIO_CATALOG.md).

Nothing in the application, the database or the agents was changed. This is analysis only.

## How to read it

| Mark | Meaning |
|---|---|
| Watched | An agent scenario exists in code and reads the real data for this function |
| Partly | Some of the function is watched; the rest is not |
| Planned only | The scenario list names it ("New" or "Data"), but nothing is built |
| Nothing | No scenario in the list and nothing in code |
| App does it | The application already enforces or does it; no agent is needed |

How the marks were set: I took the functions and flows from the inventory (grouped, not all 280 rows, so each row below can cover several inventory lines), then looked for a matching scenario ID in the catalogue and checked that the ID exists in code (`agents/scenarios/catalog.py` and `extended.py`). The catalogue's "Built" statuses matched the scenario IDs in code. "Watched" means the scenario exists and reads real data; it does not mean it was tested against live events for every function. The tests from earlier in this project (218 agent tests) cover the scenario logic, not each row below.

What the agents can do today: read the real data (read-only guard), raise cases, ask a person for a reason, notify employees, managers and administrators in the app, send the daily digest. They cannot change records, approve or reject anything, or send email (email is off).

## Headline

Of the 117 functions and flows assessed:

| Mark | Count | Share |
|---|---|---|
| Watched | 41 | 35% |
| Partly | 25 | 21% |
| Planned only | 25 | 21% |
| Nothing | 24 | 21% |
| App does it | 2 | 2% |

By module:

| Module | Assessed | Watched | Partly | Planned only | Nothing | App does it |
|---|---|---|---|---|---|---|
| 1. Employees | 9 | 1 | 3 | 1 | 3 | 1 |
| 2. Team management | 7 | 2 | 2 | 1 | 2 | 0 |
| 3. Interns | 6 | 0 | 1 | 3 | 2 | 0 |
| 4. Inbox | 7 | 3 | 1 | 3 | 0 | 0 |
| 5. My Tasks | 7 | 1 | 4 | 0 | 2 | 0 |
| 6-7. Timesheets | 7 | 1 | 3 | 3 | 0 | 0 |
| 8. Clients | 4 | 2 | 0 | 1 | 1 | 0 |
| 9. Projects | 13 | 5 | 1 | 2 | 5 | 0 |
| 10. Attendance | 12 | 5 | 4 | 2 | 1 | 0 |
| 11. Holidays | 3 | 1 | 0 | 0 | 2 | 0 |
| 12. Leave | 8 | 5 | 2 | 1 | 0 | 0 |
| 13. Comp-off | 5 | 2 | 1 | 1 | 1 | 0 |
| 14. Permissions | 6 | 5 | 0 | 0 | 1 | 0 |
| 15. Assets | 4 | 2 | 0 | 2 | 0 | 0 |
| 16-17. Leave Settings | 2 | 0 | 1 | 0 | 1 | 0 |
| 18. Shift Settings | 3 | 1 | 1 | 1 | 0 | 0 |
| 19. Login Settings | 5 | 2 | 1 | 0 | 2 | 0 |
| 20. FaceAuth | 4 | 1 | 0 | 1 | 1 | 1 |
| 21. Role Settings, dashboard, backup | 5 | 2 | 0 | 3 | 0 | 0 |

## 1. Employees

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 1.6-1.7 Add employee, auto ID | Partly | E1, R9, V13, F5 | Checks the result afterwards (no manager, no balance, inactive person still has login). Does not check that every new employee actually got a login, a shift and a manager at creation |
| 1.11 Bulk upload | Planned only | E3 (New) | Bad rows are refused by the app; agents do not explain or warn before import |
| 1.10, 1.12 Delete / bulk delete | Partly | ASSET-01, E4 (New) | Leaver with an asset is flagged. Nothing checks open tasks, project contributions, reports or login before deletion, and nothing watches a bulk delete |
| 1.13-1.15 Deleted-employee archive, restore, clear | Nothing | none | Restoring someone, or clearing the archive, is invisible to agents |
| 1.20 Duplicate email / phone | App does it | E2 (App) | The app refuses it |
| 1.24 Login auto-created from designation (L1/L2/L3) | Partly | R2 (EMP-03), R7 | Access level vs duties and admin review are watched; a wrong level at creation is only found later |
| 1.29 Employee flag Intern vs designation | Nothing | none | Flag and designation can disagree; nobody checks |
| 1.30 Delete leaves login, leave and attendance behind | Nothing | none | Orphan records are not looked for |
| Active / Inactive status | Watched | F5, F6, P11, R1 | Inactive people with logins, in projects or managing reports are flagged |

## 2. Team management

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 2.4-2.5 Assign / change manager | Partly | R1, R9, R4, R5 | State is checked daily. The act of changing a manager is not logged or explained (R6/G5 need audit data the app does not keep) |
| 2.6 Remove relationship | Partly | R9 | Shows up next day as 'no manager' |
| 2.7 Drag and drop re-assign | Nothing | none | Same as above; no 'team changed' notice to the people concerned |
| 2.8 Loop / self-report / no manager | Watched | R5, R9, NewHireNoManager | Built |
| Manager with too many reports | Watched | R4 | Built |
| Manager on leave with approvals waiting | Planned only | R3 (Data) | Needs a stand-in field the app does not have |
| 2.11 Hierarchy is not used by approvals | Nothing | none | Agents send notices to the hierarchy manager, while any L2/L3 can approve. Nobody checks that these agree |

## 3. Interns

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 3.1-3.2 Intern list (flag Intern) | Nothing | none | Agents never read intern records. Code comment: interns are left out |
| 3.4-3.5 Four phases and dates | Nothing | I1-I5 (New) | Nothing watches phase end dates |
| 3.6 Edit phases / salary | Planned only | I3 (New) | Paid phase with no salary is not checked |
| 3.9 Auto-convert to Employee | Planned only | I5 (New) | Silent. No notice, no approval, no check that an employee record is right |
| 3.8 Intern tasks | Partly | K-series | Intern tasks are watched like anyone's; not as intern progress |
| Probation review pack | Planned only | I4 (New) | Not built |

## 4. Inbox

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 4.5 Leave approve/reject | Watched | LEV-01, Q3, Q5, Q6 | Waiting too long, rejection with no reason, self-approval |
| 4.6 Comp-off approve/reject | Partly | Q3, O4 | Waiting-too-long and 'approved but not credited' are watched |
| 4.9 Permission approve/reject | Watched | M4, Q3, M5 | Built |
| 4.7 Timesheet approve/reject | Planned only | H9, H10 (New) | Approver delay and rejected-not-resubmitted are not watched. Submissions live in a backend file the agents cannot read |
| 4.8 Attendance report approve/reject | Planned only | A13 (New) | Same: not watched |
| 4.12 No reminder / escalation in the screen | Watched | Q3 | Agents add the escalation for leave, permission and comp-off, not for timesheets or attendance reports |
| Context card per request | Planned only | Q4 (New), V7 (Part) | Not built |

## 5. My Tasks

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 5.1-5.2 Task list and who sees it | Partly | K5, K6 | Due and overdue are watched; 'task assigned to someone who cannot see it' is not |
| 5.5 Start/pause/resume, single timer | Partly | K1-K4, K15 | Browser agent covers K1-K4. K15 (timer past shift end) cannot run: running timers are in a local file, not the database |
| 5.7 Stop logs time per day | Partly | K8, H1 | Done-with-no-time is watched; time logged on a closed project is not |
| 5.6 Status change | Partly | K8, K10 | Stale and done-without-time watched; K9 (time after done) planned only |
| 5.4 Manual MAN- tasks (browser only) | Nothing | none | Invisible to agents by design |
| 5.11 Overdue notifier (app job) | Watched | K5, K6 | Agents ask why; the app notifier remains |
| 5.3 Hidden tasks of completed/cancelled projects | Nothing | none | No check that tasks are not left open under a closed project |

## 6-7. Timesheets

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 6.2-6.5 Weekly grid, edit hours | Partly | H1-H8 | Hours vs attendance, copied hours, entries on leave days and very long days are watched |
| 6.8 Submit week | Planned only | TS-05 (hours only), H9, H10 | TS-05 reports people with too few hours logged. It does not look at whether the week was formally submitted |
| 6.9 Rejected week | Planned only | H10 (New) | Not watched |
| 6.10 Billing flag | Watched | C2 | Missing hourly rate on billable work |
| 7.1-7.3 Team month grid and export | Partly | TS-05, H4 | Weekly roll-up per manager; no monthly view |
| 7.5 Admin timesheet monitor | Partly | TS-05 | Same blind spot as submission |
| H11/H12 Prefill, summarise for approver | Planned only | H11, H12 (New) | Not built |

## 8. Clients

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 8.2-8.3 Add / edit client | Watched | C4 | Duplicate or missing contact details |
| 8.4 Delete client | Nothing | none | No check for projects still using the client |
| Client with no active project | Watched | C3 | Built |
| Client hours vs plan, cost vs estimate | Planned only | C1, C5, C6 (New) | Not built |

## 9. Projects

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 9.2-9.5 Create/edit project (dates, status) | Watched | P2, P9, PRJ-01 | Missing manager/end date/contributors, end date passed, end date near with overdue tasks |
| 9.4 Start/end date rule | Watched | P2, P4, P16(Data) | End date passing and forecast built; 'end date moved repeatedly' needs history the app does not keep |
| 9.7-9.8 Bulk upload / delete projects | Nothing | none | Not watched |
| 9.9 Status Cancelled / Completed hides tasks | Nothing | none | Open tasks under a closed project are not found |
| 9.10-9.12 Contributors add/edit/remove | Watched | P11, P12, P9 | Inactive contributor, time logged by a non-contributor |
| 9.14 Contributor sees tasks in My Tasks | Partly | K5, K6 | Task alerts reach the assignee; a task assigned to someone no longer a contributor is not caught |
| 9.17 Removing a contributor leaves tasks open | Nothing | none | Not caught |
| 9.21-9.22 Versions / dates | Nothing | none | Agents have no reader for versions or their dates |
| 9.23-9.26 Task creation and rules | Watched | K11, K12, PRJ-02, PRJ-03 | No due date, too many on one day, concentration, repeated reassignment |
| 9.27 Four phase statuses | Planned only | P7, P8 (New) | Stuck phase and out-of-order phase not watched |
| 9.28-9.30 Task status / edit | Watched | K10, K8, K6 | Built |
| 9.31 Kanban columns | Nothing | none | Not relevant for agents, noted |
| Workload suggestion, task list draft | Planned only | P13, P15 (New) | Not built |

## 10. Attendance

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 10.1-10.2 Check in / out | Watched | ATT-01, ATT-02, A2, A5, A6 | Missing check-in, forgotten checkout, late reason, early leave |
| 10.3 Present / Half / Absent rule | Partly | A11, A12, S2 | Absent without request, incomplete days; no check that the day status matches hours |
| 10.4 Late flag | Watched | ATT-03, A5 | Repeated lateness |
| 10.5-10.6 Overtime and auto-pause | Watched | A16, D5 | Long weeks. Overtime check-in itself is not asked |
| 10.7 Midnight auto-checkout | Partly | G3, A7 | Left-open sessions flagged; A7 (ask real checkout time) is Part |
| 10.10 Absent marking job | Partly | A11 | Does not know about holidays or leave; agents check absence with no request |
| 10.11 Face verification on check-in | Watched | FACEAUTH-01, F2 | Built |
| 10.27 Submit attendance month | Planned only | A13 (New) | Not watched |
| 10.31 Admin manual edit of a day | Partly | A14, A15 (Data) | Manual tag is read; who edited and why is not stored by the app |
| 10.34 Payroll export blocked / wrong | Nothing | none | Not watched |
| 10.40-10.43 Live monitor, overtime insight | Watched | ATT-04, A4 | Whole-team missing; the monitor itself remains the app's |
| Check-in location | Planned only | A10 (New) | Location is stored but not checked |

## 11. Holidays

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 11.2-11.3 Add / edit / delete holiday | Watched | O5, O6, A8 | Next year's list missing; holiday near a deadline; worked a holiday |
| 11.4 Holiday not used by leave counting or absent job | Nothing | none | Mismatch between the holiday list and the leave/absent rules is not flagged |
| Duplicate date or deleted holiday after use | Nothing | none | Not watched |

## 12. Leave

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 12.3-12.7 Apply, paid/unpaid split | Watched | V3, V5, V13 | Over balance, overlap (V5 added because the app has none), no balance row |
| 12.8 Balance deducted at apply | Partly | V3, O4 | Balance rules watched; a deduction that did not come back on reject/cancel is not checked |
| 12.9-12.13 Pending / cancel / update / reject / approve | Watched | LEV-01, Q3, Q5, V4 | Built |
| 12.14 Notifications | Watched | Q1, Q2 | Browser agent |
| 12.20 Team leaves | Watched | LEV-02, V2, Z1, Z2, D4 | Overlap, capacity, owner on leave, deadline week |
| 12.31 Annual reset 1 July | Partly | V8, G3 | Unused balance warned (May-June only). Whether the reset itself ran is not watched |
| 12.16 Leave rules the app lacks (notice period, long runs, next to holidays) | Planned only | V10 (New) | Only 'overlap' is built |
| Tasks during leave | Watched | V6, Z1 | Built |

## 13. Comp-off

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 13.1 Request earned comp-off | Watched | O2, A8 | Claim with no attendance on the date; worked-day-off prompt |
| 13.3 Approve credits balance | Watched | O4 | Built |
| 13.5 Use comp-off as leave | Partly | V3 | Balance check only |
| 13.6 Edit balance (L3 only) | Nothing | none | A manual balance edit is invisible and unaudited |
| 13.7 Expiry | Planned only | O1 (Part) | App has no expiry rule, so nothing to watch yet |

## 14. Permissions

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 14.1 Request, pending near start time | Watched | M4 | Built |
| 14.4 Auto-pause, not back | Watched | PRM-01, M1 | Built |
| 14.6 Compensation due | Watched | M3 | Built |
| 14.8 Applied for others | Watched | M5 | Built |
| Repeated overruns | Watched | PRM-02 | Built |
| Monthly limit / overlap with leave | Nothing | none | The app has no limit; no scenario either |

## 15. Assets

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 15.2-15.5 Add / edit / delete asset | Watched | S5 | Two owners, or in use with no owner |
| Leaver still holds asset | Watched | ASSET-01, X1 | Built |
| New joiner has no asset | Planned only | S6 (New) | Not built |
| Warranty, quarterly confirmation, fault reports | Planned only | S7-S9 (Data) | The app stores no warranty date |

## 16-17. Leave Settings

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 17.1-17.2 Allocation types | Partly | V13 | Missing allocation checked; a type edited with side effects is not |
| 17.3 Per-employee allocation edit | Nothing | none | Not logged, not watched |

## 18. Shift Settings

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 18.1-18.2 Presets | Partly | S1, S3 | No shift assigned and 'shift changed' are watched; a bad preset is not |
| 18.4 Assign shift to employee | Watched | S1, S3, S2 | Built |
| Too few people on a shift after leave | Planned only | S4 (New) | Not built |

## 19. Login Settings

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 19.1-19.2 Login accounts | Watched | F5, F6, R2 | Inactive with login, unused 60 days, access level mismatch |
| 19.3 Lockout after 3 attempts | Watched | F4 | Built |
| 19.6-19.8 Force logout, session log | Nothing | none | Mass force-logout is not watched |
| Unusual hours / place | Partly | F7 (Part) | Not built |
| 19.12 Password rules | Nothing | none | App has none |

## 20. FaceAuth

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 20.1 Per-employee switch | Nothing | none | Turning it off for one person is invisible |
| 20.3 Re-verify cycle | App does it | F1 (App) | The app does it |
| Repeated failures | Watched | FACEAUTH-01, F2 | Built |
| Verification skipped repeatedly | Planned only | F3 (New) | Not built |

## 21. Role Settings, dashboard, backup

| Function or flow | Mark | Scenarios | What is missing or how far it goes |
|---|---|---|---|
| 21.4 Custom roles, 21.2 permission switches | Planned only | R6 (Data) | Role changes not logged; agents cannot see role settings |
| Admin access review | Watched | R7 | Quarterly review |
| 21.17 Backup schedule and logs | Planned only | G2 (New) | Failed or old backup is not watched |
| 21.18 Purge of old data | Planned only | G4 (Data) | Not watched |
| 21.10-21.15 Dashboard | Watched | D1, D2, ANL | Digests cover similar ground |
## 22. Data the agents cannot see today

A scenario cannot be written for something the agents cannot read. I searched the agents' code for each of these and found no reader.

| Data in the application | Where it lives | Effect |
|---|---|---|
| Intern records and phase dates | Intern details table | All of Interns is invisible (I1-I5) |
| Timesheet submissions and approvals | A file kept by the backend, not the database | Weekly submit, approve, reject cannot be watched (H9, H10). TS-05 therefore reports "too few hours logged", not "not submitted" |
| Attendance month submissions and approvals | Markers inside attendance data | A13 cannot be built from what the agents read |
| Running task timers | A local backend file | K15 is switched off on real data |
| Project versions (boards), date grouping and the four phase statuses | Boards table, phase columns | P7, P8 not possible; version/date structure unknown to agents |
| Role permissions and custom roles | Role permission tables | Changes to who can see what are invisible (R6) |
| Leave allocation types and per-employee allocation edits | Allocation tables | Only the learning code touches them |
| Deleted-employee archive | A CSV file kept by the backend | Restores and clears are invisible |
| Force logouts and the auth session log | Auth events table | Mass or repeated force-logout is invisible |
| Backup schedule and execution log | A config file and logs | G2 not possible |
| Face-auth on/off switch per employee | Login table column | Not confirmed whether the agents read it |
| Who edited what, and when | Not stored by the application | A14, A15, R6, G5, 13.6 are blocked until the application records it |

## 23. Where the agents and the application disagree or overlap

1. **Who gets told vs who can approve.** Agents send a leave or permission notice to the person's reporting manager from Team Management. The application lets any manager or admin role approve. Team Leaves, in the application, uses the same department, not the reporting manager. So an agent can tell manager A while manager B approves. Nothing checks that these agree.
2. **"Timesheet not submitted" means two things.** The agent counts hours logged. The application counts a formal weekly submit. A person can have hours and not have submitted; the agent will not notice.
3. **Holidays.** The agents know holidays (O5, O6, Q3 waiting-days). The application's leave day count and absent-marking job do not. A leave over a public holiday is charged by the application; the agent's own checks treat the holiday as a day off.
4. **Silent automatic actions in the application with no agent watching:** intern auto-convert, midnight auto-checkout (partly), absent marking (partly), annual leave reset (partly), backup and purge of old data.
5. **Pending approvals for timesheets and attendance reports** have no waiting-time rule anywhere. Leave, permission and comp-off have Q3.

## 24. Gaps ranked

Ranked by how much real harm or silence they leave, and how much work they need. This is my recommendation, not a decision.

| Rank | Gap | Why it matters | Needs |
|---|---|---|---|
| 1 | Timesheet and attendance-report approvals unwatched (H9, H10, A13); TS-05 counts hours, not submissions | Approvals can wait for weeks with nobody told; payroll depends on them | A read-only way to see submissions (they are in a backend file, not the database). That is a small addition to the application, not a database change |
| 2 | Interns module (I1-I5) | Stage ends and the silent conversion to Employee happen with no notice; your manager asked about this | A read of the existing intern table (read-only) |
| 3 | Removal consequences: deleting an employee, a client, a contributor, or closing a project leaves things behind (login, tasks, assets, open tasks under a closed project) | Orphans and silent leakage | Data already read; new rules only |
| 4 | Project phases and versions (P7, P8) | Phase status is the new part of Projects and no agent knows it | A read of the phase columns |
| 5 | Settings changes with no trace: role permissions, allocation edits, comp-off balance edit, shift preset edits, FaceAuth switch, mass force-logout, backup failures | Sensitive changes are invisible | The application does not record who changed what; an agent can only compare today's state with yesterday's snapshot |
| 6 | Application rules that disagree with each other (holiday vs leave days, absent job vs leave, hierarchy vs approver) | Wrong charges and wrong notices | A decision on the rule first |
| 7 | Bulk operations (employee, project upload and delete) | Large mistakes in one action | Compare data before and after |
| 8 | Ideas already in the catalogue marked New (C1, C5, C6, P13, P15, V9-V11, Q4, H11, H12, S4, S6) | Helpful, not urgent | Build order from 04 |

## 25. Blocked by your constraints

- Anything marked "Data" in the catalogue needs the application to store something new (who edited, expiry dates, warranty, stand-in manager, policy documents). Under "no database changes" these stay blocked.
- Agents cannot act, only watch, ask and tell. Everything marked "Auto" in the catalogue is outside the current rules.
- Email is off, so only in-app notices reach people.

## 26. What I did not check

- Whether each "Watched" scenario fires correctly on live events for every function; earlier tests covered the logic, not every row.
- The row counts depend on how I grouped the inventory. A different grouping would change the percentages but not the list of gaps.
- Chat, Meet and the AI assistant are outside the inventory, so outside this analysis.
- Onboarding and offboarding were excluded by you.

## 27. Decisions for you

1. Should the next build be the unwatched approvals (rank 1) or interns (rank 2)? Rank 1 needs a small read-only addition to the application to expose submissions. Rank 2 only needs reads of an existing table.
2. For rank 6, which side is right when the application and the agents disagree (for example, should a public holiday inside a leave be charged)? That is a business rule, not a code question.
3. For rank 5, do you want a "snapshot and compare" watcher for settings (it can say "this changed" but not "who did it")?
