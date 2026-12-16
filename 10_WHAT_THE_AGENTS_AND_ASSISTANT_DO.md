# 10. What the agents and the HR assistant do

Date: 2026-12-09. Written from the code in `agents/`, `features/assistant/`, `features/supervisor*.js`, `components/AiAssistant.js` and `backend/ai_*.py`. Where a statement comes from a plan document and not from code I read, it says so.

## 1. The three layers

| Layer | Where it runs | Who it talks to | Can it change data? |
|---|---|---|---|
| A. Server agent team: a Supervisor plus ten sub-agents | Separate Flask service `agents/` (port 5100), ticks every 30 seconds | Employees, managers, HR and admins, by in-app notice | No. Read-only on your data; writes only to its own agent database |
| B. Browser agents (Supervisor Companion and the Time Tracker detector) | In each user's browser | The logged-in person, as popups | Only presses the app's own Check In button after the person says yes |
| C. HR assistant chatbot | Chat window in the browser: a new assistant layer on top, with the old chat behind it | The logged-in person, in conversation | New layer: acts only after a confirm, through the app's own buttons and forms. Old chat: can write directly (section 8) |

## 2. The Supervisor Agent

It is the orchestrator. It does not know HR rules itself; it asks sub-agents for facts and a Policy decision, and moves each case through steps.

Every tick (30 seconds):
1. **Detect.** Each enabled scenario looks for situations by asking sub-agents (for example "who has not checked in after grace").
2. **Open a workflow.** One durable case per person and situation per day (an idempotency key stops duplicates, and a restart does not repeat a notice).
3. **Advance due cases.** Each case is a small state machine with a next-action time that is stored, so "recheck at 10:30" survives a restart.
4. **Sweep.** Open cases are re-checked in case the problem already fixed itself.
5. **Flush critical batches** (section 5).
6. A failed case backs off for 5 minutes instead of looping.

Other Supervisor abilities: `status`, and `correlate` (when one person has several signals in a week, send one message saying "also true this week" instead of several separate pings).

Example, the full ladder for **ATT-01 No check-in after grace**:
1. Policy checks holiday, non-working day, approved leave, half-day leave, permission window, pending leave.
2. If explained (holiday, leave, off day) the case closes as Explained. A half-day leave or a permission defers the check until later.
3. If leave is pending, the approver is nudged. Otherwise the employee gets a reminder.
4. Recheck every 15 minutes. Still no check-in: the first-line manager is told.
5. 30 minutes later: L2/L3 admins are told.
6. When the person checks in, the case closes and anyone who was alerted is told it is resolved.

## 3. The sub-agents

Each sub-agent exposes "capabilities" the Supervisor can ask for. These are the real ones in the code.

| Agent | Role | What it can answer or do |
|---|---|---|
| **Attendance Agent** | Check-ins, check-outs, shifts, lateness | Who has no check-in after grace; who is late N times in D days; teams where almost nobody checked in (likely a device or data fault); attended hours per person; who is checked in with face re-verification overdue; who is still checked in well after shift end; today's status for one person; the person's resolved shift, grace and working-day flag; head-count for a day |
| **Leave Agent** | Leave requests, approvals, balances | Is a person on leave on a date (approved, pending, half-day aware); pending leaves starting on a date; who is on leave; teams with two or more people away in the same week; pending leaves that would take a balance below zero; people with repeated rejections; how fast an approver decides (median hours) |
| **Permission Agent** | Short permissions and comp-off | Whether a permission covers a moment and when the person should resume; who is not back after a permission ended; all permission windows for a person on a date; repeated overruns; comp-off days about to expire |
| **Employee and Hierarchy Agent** | Profiles, reporting lines, access levels | Profile; who to escalate to (reporting managers first, then L2/L3, skipping people on leave); all L3 admins; names for ids; directory; HR/admin people; L4 read-only viewers (digests only, never escalation targets); people with no reachable manager; new joiners with no manager; access level that does not match the role; org health (share with a resolvable reporting chain); assets still held by someone who left; onboarding records past joining date with open items |
| **Timesheet Agent** | Logged hours | Hours a person logged on a date; who logged fewer than N hours in a period (it counts logged hours, not the formal weekly submit); logged hours that differ a lot from attended hours; timesheet compliance share |
| **Project and Task Agent** | Tasks, due dates, workload | Open tasks due by a date for a person; projects ending soon with overdue tasks (at risk when open work outpaces recent velocity); projects where one person holds most open tasks; records assignees and finds tasks reassigned N or more times |
| **Analytics Agent** | Digests and trends | End-of-day summary; weekly trend digest (cases, escalations, outcomes against the week before, no names); org health (% resolvable reporting chains, % on-time timesheets) |
| **Communication Agent** | The only agent allowed to contact people | Sends in-app notices (and email if switched on); handles shadow mode, drills, a per-person daily cap, de-duplication, and holding notices for the digest |
| **Policy Agent** | HR rules and escalation timings | Gives thresholds and timings for a scenario; evaluates facts and returns a decision with the rule that fired (rule IDs like ATT-01.L1); finds two rules that contradict for one person and day; finds L3 exceptions reused N or more times for the same reason |
| **Learning Agent** | Learns from history, never applies on its own | Derives outcome facts for closed cases; recomputes learned thresholds and writes suggestions; approves or rejects a suggestion (approval writes into the agent's own settings); removes a learned per-person value; writes experiences for closed cases and checks 14-day repeats; proposes playbook entries; approves, rejects or rolls back a playbook entry; produces the weekly note to L3; outcome metrics per scenario |

## 4. What the agents watch: 88 scenarios

30 core scenarios plus 58 catalogue checks. K15 (timer still running after shift end) cannot run on Supabase data, so 87 work in practice.

**Core scenarios (30)**
| ID | What it does |
|---|---|
| ATT-01 | No check-in after grace period: reminder, recheck, escalate to manager, then admins |
| ATT-02 | Still checked in after shift end |
| ATT-03 | Repeated late arrivals |
| ATT-04 | Whole-team check-in anomaly (likely a system fault) |
| FACEAUTH-01 | Repeated face-verification failures |
| PRM-01 | Not back after a permission |
| PRM-02 | Repeated permission overruns |
| LEV-01 | Leave starting tomorrow still pending |
| LEV-02 | Several teammates on leave the same week |
| LEV-03 | Pending leave exceeds the balance |
| LEV-04 | One person's leave rejected repeatedly |
| COMPOFF-01 | Comp-off expiring unused (the app has no expiry rule, so this only fires if one is configured) |
| TS-05 | Team timesheets not submitted (Friday roll-up per manager, by hours logged) |
| TS-06 | Logged hours differ from attended hours |
| PRJ-01 | Overdue tasks threaten a project end date |
| PRJ-02 | One person holds most of a project's open tasks |
| PRJ-03 | Task reassigned repeatedly |
| EMP-01 | Reports with no reachable manager |
| EMP-02 | New hire without a manager |
| EMP-03 | Access level does not match role |
| ASSET-01 | Asset still assigned to a leaver |
| ONB-01 | Onboarding checklist overdue |
| POL-01 | Two rules conflict for one person |
| POL-02 | An L3 exception keeps being reused |
| EOD-01 | End-of-day digest |
| ANL-02, ANL-03 | Weekly trends and org-health digests (L4) |
| LRN-01 | Nightly learning cycle (02:00) |
| LRN-02 | Weekly learning note to L3 |
| DIG-01 | Daily digest to administrators |

**Catalogue checks (58)**
- **Attendance and shifts:** A5 late today, ask why; A6 left early, ask why; A8 worked a day off without claiming comp-off; A9 checked in on approved leave; A11 absent with no leave request; A12 incomplete days before month end; A16 long weeks in a row; S1 no shift assigned; S3 shift settings changed.
- **Security and accounts:** F4 repeated failed sign-ins (emergency, sent at once); F5 inactive employee can still sign in; F6 accounts unused for 60 days.
- **Tasks:** K6 overdue tasks, ask why; K8 finished task with no time logged; K10 task in progress with no activity; K11 open tasks with no due date; K12 many tasks due the same day.
- **Timesheets:** H3 unlogged hours, ask what they were; H4 short logging repeatedly; H6 implausibly long logged day; H7 identical hours day after day; H8 time on a leave day; H13 logged more than own shift length; K15 timer running after shift end (cannot run on Supabase).
- **Projects and clients:** P2 project past end date, ask why; P4 forecast of a missed end date; P9 project missing manager, date, people or tasks; P10 no time logged on an active project; P11 contributor inactive or on long leave; P12 time logged by a non-contributor; P14 weekly project status (Mondays 09:00); O6 holiday in a project's final week; C2 billable work with no hourly rate; C3 client with no active project; C4 client record problems.
- **Leave:** V5 overlapping requests; V6 tasks due during leave, ask who covers; V8 unused balance before the reset; V13 no leave allocation.
- **Permission, comp-off, holidays:** M3 permission time not made up; M4 permission pending close to its start; M5 permission raised for someone else; O2 comp-off claim with no attendance; O4 approved comp-off not credited; O5 next year's holidays not entered.
- **People and assets:** R4 manager with a very large team; R5 reporting loop; R7 quarterly review of admin access; R9 no reporting manager; S5 asset record conflicts.
- **Inbox and governance:** Q3 request waiting too long (leave, permission, comp-off), then escalate; Q5 rejection with no reason; Q6 request approved by its own requester.
- **Cross-module:** D4 thin staffing in the next two weeks; G3 sessions left open overnight; Z1 overdue task whose owner is on leave; Z2 deadline with half the team away; Z3 several signals for one person, one private prompt.

## 5. How people are contacted

| Rule | Detail |
|---|---|
| Audiences | Employee, first-line manager, manager, HR (L2/L3), L3 admin, L4 viewers |
| Channels | In-app popup in real time through the socket server, plus unread catch-up on login and a 60-second polling fallback. Email is built (Brevo or SMTP) but switched off by default |
| Per-person limit | 6 notices a day for original reminders; the catalogue checks have their own allowance so they cannot use up the reminders |
| De-duplication | The same case with the same words is not sent twice; a materially changed one is sent once |
| Daily digest (DIG-01) | Routine and high-tier items for admins are held and sent as one daily digest. The first start opens a 10-minute baseline window so existing problems are not announced as new |
| Critical alerts | Critical admin alerts wait 60 seconds so related ones leave as one message. F4 (failed sign-ins) is an emergency and is never delayed. Alerts still open after the window escalate |
| Shadow mode | Global or per-scenario switch: cases are created, nothing is sent |
| Drills | Admins can run a test case that goes only to the person who asked |
| Feedback | Notices can carry buttons (for example "fixed it", "not applicable", "later", "approved overtime") that feed the learning loop |
| Privacy | Notes about a person are hidden from people who should not see them; a person's own coaching hint goes only to that person, never to a manager or admin |

## 6. What administrators can do in the Operations Room (and the agents' API)

From the code of `agents/api/app.py` and `pages/agentOps.js`:
- Overview, live feed, list and open any case with its step-by-step history, trends, an audit log.
- Switch a scenario on or off, change its thresholds, set shadow mode per scenario.
- Run a drill, run a tick now.
- Excuse a case (an L3 exception, with a reason).
- Review the daily digest and assign items.
- Learning: see suggestions and approve or reject them, see and revert learned per-person values, trigger a recompute, review and approve or retire playbook entries, view experience and quality metrics, learning settings.
- For each person: their notices, mark read, acknowledge, give feedback, answer questions the agents asked them.

## 7. Learning, and where an AI model is used

- **Learning.** The agents record the outcome of every closed case (resolved, escalated, repeated within 14 days). From that they propose per-person values (for example a longer check-in grace) and playbook entries (which wording and which buttons work). **Nothing is applied until an L3 approves it, and every approval or retirement bumps a playbook version so the change can be traced and rolled back.** Help text comes from a human-written Assist Catalog; the model never invents it.
- **AI model (Gemini), optional and off by default.** Used only to word an escalation message from facts. If it is off, slow or fails, the fixed template text is used, so it cannot block or change a decision.

## 8. The browser agents (Supervisor Companion)

They sit on top of the app, read only through the app's existing GET endpoints, and remember what was shown or snoozed in the browser only. From the code and the plan:
- Check-in offer after shift start (and not on leave or holiday): "Shall I check you in?" It presses the app's Check In button after a yes.
- After check-in with no task running: asks what you are working on, lists your tasks.
- Task overdue, due today, planned time used up, a timer running far too long (over about 10 hours), past shift end still checked in.
- Friday and end-of-day: week review and timesheet gaps; month end: attendance not yet submitted.
- Decisions on your own requests (leave, attendance, timesheet approved or rejected, with the reason).
- For approvers: a toast when a new request from the team arrives, which opens the assistant on "What's pending my approval?".
- Popup limits: one at a time, snooze, daily cap, nothing while on leave.
- The Time Tracker detector only finds situations and hands them to the Supervisor Companion; it never shows anything itself.

## 9. The HR assistant chatbot

### 9a. How a message is handled
1. Common phrases are recognised **in the browser with no AI call**.
2. If unsure, and the interpreter is on, the sentence goes to the agents service, which asks Gemini for only the intent, dates, type and reason. Gemini does not see balances, attendance or colleagues' names, and does not write the reply. The call needs the signed login token, is limited to 10 per minute per person, uses the lighter Gemini model, and is off unless switched on.
3. The role check decides whether the intent is allowed for this person.
4. The answer is built from the app's own records, by templates, so replies are exact.
5. If nothing matched, the old chat answers exactly as before.
6. Switch-backs: `l1_assistant_off` and `mgr_assistant_off` in the browser turn the new layer off.

### 9b. What each role may ask (from `roleCapabilities.js`)
| Role | Scope | Can use |
|---|---|---|
| L1 User | Own records only | Own leave balance and status, holidays, running task, due or overdue tasks, hours and check-in times, late days, attendance summary by month, timesheet status, own projects; check in or out; apply leave, comp-off or permission; cancel a leave; start, pause or stop a task timer; submit timesheet; submit attendance; wrap up the day; "what needs my attention"; request a new task or more time (opens an email draft to your manager) |
| L4 Team Lead | Direct reports | All of the above, plus team questions: who is absent today, who is on leave, overdue tasks on the team, one person's task load, and changing a task's phase. **No approvals** (the app's Inbox does not give L4 approvals; switchable in one line of code) |
| L2 Manager | Team | Everything above, plus approve or reject leave, permission, comp-off and attendance requests (by kind, or "approve" with no kind to search every queue) |
| L3 Admin | Whole organisation | Everything above, plus head-count and an organisation-wide pending summary |

Asking about someone else's data as an employee gets a polite refusal; "approve my own leave" is refused.

### 9c. What it does when you ask it to act
- **Confirm first, always.** It shows a card (for leave: type, date, days, paid or unpaid, balance) and waits for your yes.
- **It never calls a write API itself.** It presses the app's own button or fills the app's own form, so the same checks and messages apply. For leave, comp-off and permission it fills the form and you press the form's button.
- **Approvals (managers).** Before writing, it re-checks that the item is still pending and inside your team, calls the same helper the Inbox buttons call, sends the same employee notification, then re-reads the queue to confirm the item really left it.
- **Follow-ups.** "And last month?" after an hours, timesheet or attendance answer works without AI. Named months and "last month" are resolved correctly.
- **After acting** it re-reads the record and reports what is saved; if the save fails it shows the app's real error and claims no success.
- **Warnings.** The same checks as the browser agents (overdue, long timer, attention list) appear in the chat. Requests for a new task or more time are email drafts you send; the app has no such request type.

### 9d. Team scoping of the assistant
The assistant works out "your team" in the browser from the Team Management hierarchy. The app's own Inbox does not scope approvals this way, so the assistant is stricter than the Inbox for managers.

## 10. The older chat behind the assistant (`/api/ai/query`)

| Aspect | Detail |
|---|---|
| Answering | Keyword matching plus Gemini over HR data pulled from the database (model `gemini-2.0-flash`, temperature 0.7). The project's own plan notes that this sends HR data to Gemini and that older Gemini models get retired |
| Automations | 30 conversational flows with role gates enforced on the server from the login record: **L1** apply leave, start or stop a task timer, check in or out, submit attendance or timesheet, view projects, clients and inbox, internal chat (send, read, reply); **L2** create tasks, projects and clients, edit or delete projects and clients, assign assets, approve or reject attendance, timesheet and inbox items; **L3** create, edit and delete employees, create assets |
| Reaches data | Tables for employees, attendance, leave, leave balance, projects, contributors, boards, tasks, assets, clients, holidays, login activity, hierarchy and interns |
| Safety gap | In the route code I read I did not find a token check, and the project's own plans (the assistant plan and `05_SECURITY_FIX_PLAN.md`) say the employee identity comes from the request. I have not tried calling it to confirm. If that is right, someone who can reach the server could ask as another person |
| Difference from the new layer | The old chat writes directly through the backend after its own conversation steps; the new layer presses the app's own buttons after a confirm |

## 10a. New since the 16 plan (2026-12-15)

- **The agents can make a change, after your click.** An alert or a sentence leads to a card with the old and the new value. Nothing is saved before Confirm. A manager's request goes to an admin when the change is protected.
- **The prompt box** on the agents page answers questions with a table and turns instructions into such a card. For managers, admins and super admins; a manager only sees their own team and projects.
- **Admins add their own scenarios** with "+ Add scenario". A new one starts switched off and stops itself when it would send more than 25 alerts at once.
- **20 critical alerts** are sent at once: locked accounts, new admins, failed jobs, missing shifts and so on (catalogue, section 23).
- Details: [17_REVIEW_CLOSURE_REPORT.md](17_REVIEW_CLOSURE_REPORT.md).

## 11. What none of this does

- The agents never change a record by themselves: a person confirms each change. They never delete anything and never touch a password. They cannot send email while email is off.
- Sentences typed into the assistant are not stored. Sentences typed into the prompt box are kept for 180 days, except those about passwords.
- The assistant has no HR policy documents to answer from ("what is our notice period" is not answered from a policy; catalogue item Y4 needs the documents first).
- Onboarding, offboarding and the employee module are out of scope for the agents.

## 12. What I did not verify

- I read the code, not live behaviour; I did not run the service, the chat or any flow in this pass.
- The exact wording and layout of the chat cards and popups.
- Which Gemini model and flags are switched on in your live environment (they default to off).
- Whether each catalogue check fires correctly on live events for every row; earlier test runs covered the scenario logic.
