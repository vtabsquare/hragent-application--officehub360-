# 15. Plan: agents that do the work, not only alert

Date: 14 December 2026. Status: plan only. No code or data was changed.

Checked by reading the code and by running the assistant's own sentence reader on 16 sample messages. The popups and forms were not clicked through in a signed-in account for this plan.

## 1. The short answer

The agents are good at **noticing** and weak at **doing**. There are 145 server alerts. All of them inform, ask or guide; none of them changes a record. Real actions exist in only two other places: the check-in popup, and the chat assistant.

| What you asked for | Today | What is missing |
|---|---|---|
| At login, "Shall I check you in?" and it checks me in | **Built** | It takes two taps since the popup redesign. The question should be in the first popup. |
| Checked in but no task running: show my tasks, I pick one, it starts | **Half built** | It asks and lists up to 4 tasks. Picking one only opens My Tasks and tells you to press play. The chat can already start a task for real. |
| "I'm not feeling well": draft a proper reason, ask, then apply | **Half built** | It asks and applies. The reason is wrong: with no "because…", it writes "Applied via the assistant." |
| Overdue task: ask for a new task, get approval, create it in the project | **Not built** | The popup offers it, but only opens an email draft. No approval and no task creation. Employees (L1) only. |
| The same for every other scenario | **Mostly not built** | Section 6 gives the action for all 145 alerts. |

## 2. Faults found while checking

These sentences were run through the assistant's reader:

| What the person types | What happens now | What should happen |
|---|---|---|
| "im not feeling well and would like to apply sick today or tomorrow" | Not understood, because the word "leave" is missing. Goes to the older chat. | Sick leave, then "Today, tomorrow, or both?" |
| The same, with "sick leave" added | Reads "today **or** tomorrow" as both days | Ask which day |
| "I'm not feeling well, I want to apply sick leave today" | Reason becomes "I want to apply sick leave today" | A proper reason |
| "need leave on friday for my sister's wedding" | No reason found, so "Applied via the assistant." | "Attending my sister's wedding" |
| "forgot to check out yesterday" | Treated as a request to check out now | Correct yesterday's check-out |
| "I will be late tomorrow by 1 hour" | Shows past late days | Draft a permission request |
| "mark my task as done" | Shows the overdue list | Mark it done |
| "extend due date of payroll task to friday" | Shows the overdue list | Ask the manager for more time |
| "log 2 hours on payroll api" | Shows hours worked | Add the time |
| "I worked on sunday" | Not understood | Draft a comp-off request |
| "create a new task in HRMS", "I am blocked on…", "laptop not working", "work from home tomorrow" | Not understood by the new assistant | Draft the right request. The portal may have no work-from-home request; that needs a decision. |

The optional AI that helps with unfamiliar sentences is switched off (`AGENTS_ASSISTANT_LLM=false`), so these go to the older chat.

## 3. How every action will work

1. **Notice.** An agent sees the situation, or the person types it.
2. **Draft.** It fills in everything it can from real records and asks only for what is missing.
3. **Ask.** It shows exactly what will be saved, with Yes, Edit and Cancel.
4. **Act.** It uses the portal's own buttons and existing functions, so the usual checks still apply.
5. **Check.** It reads the record again and says "Done" only if it was really saved.

Five kinds of action:

| Kind | Meaning | Alerts |
|---|---|---|
| Does it | Your own record. Saved after your Yes. | 22 |
| Gets approval | Drafted, sent to the manager, carried out when approved. | 11 |
| One-tap decision | The manager decides on the popup. | 33 |
| Prepared form | Opens the right place with values suggested. A person saves. | 40 |
| Tells or asks only | Sensitive or informational. A person decides. | 39 |

**Never automatic:** deleting anything, pay and rates, passwords, locking accounts, changing permissions. Nothing is ever saved without a Yes.

## 4. Your examples, step by step

### 4.1 Check in at login
1. First popup: "Good morning. Shall I check you in?" with **Yes, check me in**, **In 15 minutes**, **I'm away today**.
2. Yes: presses the real Check In button and confirms the time.
3. "I'm away today": goes to leave or permission.
4. Stays quiet on Sundays, holidays and approved leave, and if you already worked today (already built).

### 4.2 Checked in, no task running
1. "You're checked in, but no task is running. Which one shall I start?"
2. Lists all open tasks, in this order: overdue, due today, the one you last worked on, then the rest. Search if there are many.
3. You pick one. The agent starts the timer and checks that the server recorded it.
4. No open tasks: "Shall I ask your manager for one?" (4.4).

### 4.3 "I'm not feeling well"
1. "Sorry to hear that. Is it for today, tomorrow, or both?" Asked only when unclear.
2. The draft: **Sick Leave, Mon 14 Dec, 1 day, paid (4 days left)** (example figures). Reason: "I am feeling unwell and need to rest today."
3. Buttons: **Yes, apply**, **Change the reason**, **Half day**, **Cancel**.
4. The leave is submitted through the real form, then confirmed as pending.
5. Then: "You have a task due today. Shall I ask for more time?"

Rules for the reason: keep the person's own facts, never invent an illness, and never mention the assistant. The same applies to permission and comp-off, which have similar filler text today.

### 4.4 Overdue task: more time or a new task
1. "'Payroll export' is 3 days overdue. What would help?" with **It's done**, **More time**, **A new task**, **I'm blocked**.
2. **A new task:** the agent drafts it:

| Field | Filled from |
|---|---|
| Project and board | The overdue task's project, or pick another of yours |
| Name, description, type | What the person types, tidied up |
| Priority | Suggested; can be changed |
| Assigned to | The person asking |
| Start date, due date, due time | Suggested from the workload and leave; can be changed |
| Start time | No such field exists (see decision 2) |

3. It goes to the manager: "Priya is asking for a new task in HRMS." **Approve**, **Change**, **Reject with a reason**.
4. On approval the task is created in the project by the portal's own create-task function, once only, even if Approve is pressed twice.
5. The employee hears: "Approved. Shall I start it now?" A rejection arrives with its reason.
6. **More time** works the same way and changes the due date when approved.

## 5. What must be built

| Part | What it does | Database change? |
|---|---|---|
| Action list | One shared list of actions used by both popups and chat, so they behave the same | No |
| Request and approval desk | Keeps each request: waiting, approved, rejected, done, failed. Passes it to a stand-in if the manager is away | No change to the portal's database. Requests are kept in the agents' own storage |
| Better understanding | New sentence types, "or" dates, missing details, reason drafting | No |
| Action popup | Pick lists, editable drafts, Yes, Edit and Cancel inside the popup | No |
| History | Who asked, who approved, what was saved | No change to the portal's database |

**One risk to settle before real use.** Most of the portal's save functions do not check who is calling (see `05_SECURITY_FIX_PLAN.md`). The approval desk will check the signed-in person, but someone could still go around it until that plan is completed.

### Order of work

| Phase | What you get | Finished when |
|---|---|---|
| 1. Your daily popups (built 14 Dec 2026, tested with sample data only) | 4.1, 4.2, 4.3 and the leave sentences in section 2 | Check-in takes one tap, the picked task is running on the server, and no leave says "Applied via the assistant." |
| 2. Requests and approvals | 4.4: new task and more time, for all roles | An approved request creates exactly one task with the right details; a rejected one creates none |
| 3. Fix my own records | The rest of "Does it" and "Gets approval": time, attendance, comp-off, resubmits | Each alert can be resolved from its popup and then closes by itself |
| 4. Manager decisions | The 33 one-tap decisions | Nobody can approve their own request or someone outside their team |
| 5. Prepared forms | The 40 administrator items | The right record opens with the suggested values; nothing saves by itself |
| 6. Safety and go-live | Caller checks, full test, switched on team by team | All role tests pass and you sign off |

Phases 1 and 2 cover every example you gave. Build and check each phase before starting the next.

### Decisions needed

| # | Question | Recommendation |
|---|---|---|
| 1 | Who approves new tasks and more time? | The reporting manager; a stand-in if they are away. |
| 2 | Tasks have a start date, due date and due time, but no start time. | Write it in the task description for now. A real field needs a database change, which I will not make without your approval. |
| 3 | How should reasons be written? | Built-in wording first. Using AI would send the person's sentence, which can contain health details, to Google. |
| 4 | Testing creates real leave and tasks. | Give me one test employee, one test manager and one test project to use. |

## 6. All 145 alerts and what the agent will do

"Alert today" exists in the code. The last column is **planned**, not built, except that ATT-01's check-in already works through the login popup. Some alerts start switched off, and K15 may not run on your current data source; each will be confirmed in its phase.

### Does it (22)

| ID | Alert today | What the agent will do |
|---|---|---|
| ATT-01 | No check-in after grace period | "Shall I check you in?" Yes = checks in. "I'm away" = starts leave or permission |
| ATT-02 | Still checked in after shift end | "Finished for the day?" Yes = pauses the task, then checks out |
| A8 | Worked a day off without claiming comp-off | Drafts the comp-off request for that day and submits it on Yes |
| A11 | Absent with no leave request | Drafts the leave request for the missed day and submits it on Yes |
| A13 | Attendance month not submitted | Shows the month summary and submits attendance on Yes |
| H3 | Unlogged hours - ask what they were | Asks what the time was for, then adds it to the chosen task |
| H8 | Time logged on a leave day | Offers to move the hours to another day, or to ask for the leave to be cancelled |
| H10 | Rejected timesheet not resubmitted | Shows the reason and the day to fix; resubmits on Yes |
| H11 | Prefill missing entries from timer history | Fills the missing time from the timer history on Yes |
| H13 | Logged more than your own shift length | Asks for the real time and corrects the entry on Yes |
| K8 | Finished task with no time logged | Asks how long it took and adds the time |
| K9 | Time logged on a task already done - ask why | Asks "reopened, or wrong task?", then reopens the task or moves the time |
| K10 | Task in progress with no activity | "Finished, paused or blocked?" and updates the task status |
| K13 | Morning plan: suggested task order | Shows the suggested order with a Start button on each task |
| K15 | Timer still running after shift end | Pauses the running timer on Yes |
| PRM-01 | Not back after permission | "Are you back?" Yes = checks in. "Need longer" = drafts more permission time |
| V8 | Unused leave before the reset | Suggests dates, drafts the leave and submits it on Yes |
| V9 | Leave dates with less team impact | Offers the easier dates and updates the pending request on Yes |
| V11 | Welcome back after a long leave | Lists what is waiting, with a Start button on each task |
| O1 | Comp-off about to expire | Suggests a day and submits the comp-off leave on Yes |
| COMPOFF-01 | Comp-off expiring unused | Suggests a day and submits the comp-off leave on Yes |
| M3 | Permission time not made up | Plans the make-up time and reminds the person on the day |

### Gets approval (11)

| ID | Alert today | What the agent will do |
|---|---|---|
| K6 | Overdue tasks - ask why | New task, more time, or help: drafts it, sends it to the manager, carries it out when approved |
| K7 | Tell the colleague named as a blocker | Sends the reply or agreed date to the colleague who is waiting |
| A5 | Late today - ask why | Takes the reason; if time is needed, drafts a permission request |
| A6 | Left early - ask why | Takes the reason; if time is needed, drafts a permission request |
| A7 | Auto check-out closed the day - ask the real time | Asks the real finish time and sends the correction for approval |
| A9 | Checked in while on approved leave | "Did you work?" Then asks for the leave to be cancelled, or the check-in to be corrected |
| A12 | Incomplete days before month end | Goes day by day: correct the time, or apply leave; sends each for approval |
| V6 | Tasks due during leave - ask who covers | Asks who can cover, asks that person, then asks the manager to reassign |
| S2 | Arrivals consistently differ from the shift | Drafts a shift change request for the manager |
| M5 | Permission raised on someone's behalf | "Is this right?" No = tells the manager and asks for it to be cancelled |
| S9 | Asset fault reported | Drafts the repair or replacement request for the asset owner |

### One-tap decision (33)

| ID | Alert today | What the agent will do |
|---|---|---|
| LEV-01 | Leave starting tomorrow still pending | Approve or reject on the popup, with the background shown |
| LEV-03 | Pending leave exceeds balance | Approve or reject with a drafted reason |
| V5 | Overlapping leave requests | Shows the clashing dates side by side; decide each one |
| V7 | Context before approving a leave | Background plus Approve and Reject |
| Q3 | Request waiting too long | Approve, reject, or pass to a stand-in |
| Q4 | Context card for a permission or comp-off request | Background plus Approve and Reject |
| M4 | Permission pending close to its start | Approve or reject before it starts |
| M6 | Permission on a full leave day | Reject the one that isn't needed, with a drafted reason |
| O2 | Comp-off claim with no attendance | Ask the person what they worked on, or approve or reject |
| A13B | Attendance report waiting for a decision | Approve or reject the attendance report |
| H9 | Submitted timesheet not decided | Approve or reject the timesheet |
| H12 | Team week summarised for the approver | Approves the normal weeks one by one; unusual ones are opened first |
| R3 | Manager away with approvals waiting | Decide the urgent ones, or pass them to a stand-in |
| P13 | Who could take a stuck task | "Give it to this person?" Yes = reassigns the task |
| PRJ-01 | Overdue tasks threaten a project end date | Pick a new date or a new owner for each overdue task |
| PRJ-02 | One person holds most of a project's open tasks | Suggests which tasks to move and to whom; reassigns on Yes |
| PRJ-03 | Task reassigned repeatedly | Pick one owner; assigns on Yes |
| K11 | Open tasks without a due date | Suggests a due date for each task; saves on Yes |
| K12 | Many tasks due the same day | Suggests which tasks to move; changes the dates on Yes |
| Z1 | Overdue task whose owner is on leave | Reassign the task or move its date |
| P11 | Contributor inactive or on long leave | Reassign the work that can't wait |
| P7 | A task phase stuck too long | Ask the owner, reassign, or update the phase |
| P8 | Later phase started before an earlier one | Correct the phase status on Yes |
| P12 | Time logged by non-contributors | Add the person as a contributor, or ask them to fix the time |
| T1 | Open tasks under a closed project | Close the tasks, or reopen the project |
| T2 | Task assigned outside the project team | Add the person to the project, or reassign the task |
| P15 | Task list drafted for a new project | Tick the drafted tasks you want; creates them on Yes |
| TS-05 | Team timesheets not submitted | Sends a drafted reminder to each missing person on Yes |
| TS-06 | Logged vs attended hours mismatch | Sends a drafted question about the biggest gaps on Yes |
| H4 | Short time logging, repeatedly | Sends a drafted question to the person on Yes |
| H6 | Implausibly long logged day | Asks the person to correct that day on Yes |
| Q5 | Rejection with no reason - ask for one | Adds the missing rejection reason and tells the person |
| E5 | Work anniversary | Sends a drafted congratulations message on Yes |

### Prepared form (40)

| ID | Alert today | What the agent will do |
|---|---|---|
| S1 | No shift assigned | Opens shift settings with the people selected and a shift suggested |
| V13 | No leave allocation set up | Opens leave settings with the standard allocation filled in |
| V14 | 1 July leave reset did not run | Shows what is wrong and opens the reset page |
| O4 | Approved comp-off not credited | Opens the comp-off balance with the missing credit filled in |
| O5 | Next year's holidays not entered | Opens the holiday form; dates must come from you |
| O7 | Holiday list problems | Opens each faulty holiday entry |
| P2 | Project past its end date - ask why | Asks the reason, then opens the project with a new end date suggested |
| P4 | Forecast: likely to miss the end date | Opens the project with a new end date suggested |
| P16 | Project end date moved repeatedly | Opens the project with the history beside it |
| P9 | Project missing manager, date, people or tasks | Opens each project at the missing fields |
| P10 | No time logged on an active project | Asks the team, then opens the project status |
| C2 | Billable work with no hourly rate | Opens each project at the rate fields; never suggests an amount |
| C3 | Client with no active project | Opens the client with a follow-up drafted |
| C4 | Client record problems | Opens the duplicate or incomplete client |
| C7 | Project whose client no longer exists | Opens the project at the client field |
| C5 | Monthly client summary drafted | Monthly summary drafted; you send it |
| EMP-01 | Reports with no reachable manager | Opens team management with a manager suggested |
| EMP-02 | New hire without a manager | Opens team management with a manager suggested |
| R9 | No reporting manager | Opens team management with a manager suggested |
| R5 | Reporting loop | Opens the wrong reporting line |
| R4 | Manager with a very large team | Suggests people who could move; you choose |
| EMP-03 | Access level does not match role | Opens the account with the expected level shown |
| F4 | Repeated failed sign-ins | Opens the account; asks the person first. An admin locks it |
| F5 | Inactive employee can still sign in | Opens each account to disable |
| F6 | Accounts not used recently | Lists the accounts to disable; you confirm each |
| R7 | Review of admin access | Yes or no for each person, then opens the ones to remove |
| ASSET-01 | Asset still assigned to a leaver | Opens the asset as "returned", ready to save |
| S5 | Asset record conflicts | Opens each conflicting asset |
| ONB-01 | Onboarding checklist overdue | Opens the unfinished onboarding step |
| I1 | Intern phase ending soon | Opens the intern at the next phase |
| I2 | Intern phase ended with no decision | Asks what was decided, then opens the phase |
| I3 | Paid intern phase with no salary | Opens the salary field; never suggests an amount |
| I5 | Intern records that disagree | Opens each conflicting intern record |
| E4 | Records left behind by deleted employees | Lists leftover records; deleting stays manual |
| L2 | Leave charged across a public holiday | Opens the leave record with the lost day worked out |
| L3 | Absent marked on a holiday or leave day | Opens that day with the right status suggested |
| FACEAUTH-01 | Repeated face-verification failures | Asks the person to retry, then opens re-registration |
| POL-01 | Two rules conflict for one person | Opens both rules side by side |
| POL-02 | An L3 exception keeps being reused | Drafts a rule change for an administrator to approve |
| G3 | Sessions left open overnight | Opens each unfinished session with a check-out suggested |

### Tells or asks only (39)

| ID | Alert today | What the agent will do |
|---|---|---|
| ATT-03 | Repeated late arrivals | Suggests a private chat and can open it |
| ATT-04 | Whole-team check-in anomaly | Tells managers it is probably a system fault |
| A10 | Check-in far from the usual place | Suggests a question; location can be a client visit |
| A15 | Attendance often corrected by hand | Points at the likely cause |
| A16 | Long weeks in a row | Suggests relief; a person decides |
| S3 | Shift settings changed | Shows the person their new shift |
| S4 | Too few people on a shift after leave | Shows the cover gap with who is free |
| S7 | Quarterly asset confirmation | "Still have these items?" and records the answer |
| F3 | Face verification repeatedly missed | Suggests asking about the camera |
| F7 | Session started at an unusual hour | Suggests asking the person |
| F8 | Many forced sign-outs | Shows who was signed out |
| PRM-02 | Repeated permission overruns | Suggests a chat |
| LEV-02 | Team capacity risk from overlapping leave | Shows who overlaps |
| LEV-04 | Same employee's leave rejected repeatedly | Suggests a chat |
| V10 | Frequent short leave next to Sundays or holidays | Shows the dates; never accuses |
| H7 | Identical hours day after day | Suggests a look at the entries |
| K14 | Daily status update drafted | Daily update drafted to copy |
| P14 | Weekly project status | Weekly project status |
| C1 | Labour cost nearing the estimate | Cost against estimate |
| C6 | One client taking far more time than planned | Client's share of time |
| O6 | Holiday in a project's final week | Holiday close to a deadline |
| Z2 | Deadline with half the team away | Deadline with people away |
| Z3 | Several signals for one person - one private prompt | Private prompt to check in with someone |
| D4 | Thin staffing in the next two weeks | Thin staffing ahead |
| D3 | Why did this change? (weekly) | Why numbers changed |
| D6 | Alerts people ignore | Alerts people ignore |
| I4 | Probation review pack | Probation facts gathered; the decision is a person's |
| L1 | Decided by someone other than the reporting manager | Shows who decided |
| Q6 | Request approved by its own requester | Asks an administrator to confirm it |
| R6 | Role permissions changed | Asks whether the change was expected |
| G2 | Backup failed or is old | Asks the technical team to check the backup |
| G4 | Sharp drop in records (bulk delete or purge) | Asks whether the deletion was planned |
| G5 | Sensitive settings changed | Asks whether the change was expected |
| EOD-01 | End-of-day digest | Summary of the day |
| ANL-02 | Weekly trend digest (L4) | Weekly trends |
| ANL-03 | Org-health digest (L4) | Organisation overview |
| DIG-01 | Daily digest to administrators | Daily summary, with owners assigned |
| LRN-01 | Nightly learning cycle | Runs in the background |
| LRN-02 | Weekly learning note to L3 | What the agents learned |
