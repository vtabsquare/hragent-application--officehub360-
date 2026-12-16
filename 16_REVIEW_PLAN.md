# 16. Plan: the manager's review changes

Date: 14 December 2026. Status: **plan only. No code, setting or data has been changed for it.**

How it was checked: by reading the code. Nothing was tried against a running server for this plan. Line numbers are as of today and will move.

**Contents:** [1 Summary](#1-summary) · [2 Every point and answer](#2-every-point-and-every-answer) · [3 What must be fixed first](#3-what-must-be-fixed-first) · [4 Rules for every agent action](#4-rules-for-every-agent-action) · [Phases A to H](#5-phase-a-safety-base) · [13 Database changes](#13-database-changes) · [14 Files](#14-files) · [15 Tests](#15-final-test-list) · [16 Risks](#16-risks) · [17 What I need from you](#17-what-i-need-from-you)

---

## 1. Summary

| Phase | What you get | Your points | Size |
|---|---|---|---|
| **A. Safety base** | The portal checks who is asking before it changes anything | Needed by 1, 3, 5, 6 | Large |
| **B. Super admin** | New role: approves and manages, never tracked | 1 | Medium |
| **C. New screens** | VTAB Agents reordered; attendance monitor and login activity in a redesigned admin dashboard | 2, 8 | Medium |
| **D. Agents that act** | One action engine, the new Settings Agent, the Unlock popup | 3, 4, 6, 7 | Large |
| **E. Overdue tasks** | Extend with reason, task number and approval, from start to finish | 3, 7 | Medium |
| **F. Prompt box** | Type a question or a change; the agent answers or prepares it | 5, 6 | Large |
| **G. Add scenarios** | "+ Add scenario" button, plus 20 critical scenarios | 4 | Large |
| **H. Final check** | Full test with every role, then switch on | All | Medium |

Each phase ends with its own test. The next phase starts only when that test passes.

---

## 2. Every point and every answer

### 2.1 The manager's 8 points

| # | Point | Where it is built | Finished when |
|---|---|---|---|
| 1 | Super admin: no tracking, admin work and approvals | Phase B | A super admin sees every listed page, can decide every request, and has no check-in, timer, "my" page or personal alert |
| 2 | Experience and suggestion approvals at the top of VTAB Agents | Phase C1 | They are the first thing on the page, and Approve works from there |
| 3 | Agents finish the job: overdue, failed login, settings | Phases D, E | Each example runs from alert to saved result without leaving the popup |
| 4 | Add scenarios from the page; more critical ones | Phase G | An admin adds a scenario in plain words, previews it, switches it on, and it raises a real alert |
| 5 | Prompt area | Phase F | All the example prompts in F6 work for the right roles and are refused for the wrong ones |
| 6 | Write access to some tables, main tables protected | Section 4, Phase D1 | A change to a protected table without an admin's click is refused, and a test proves it |
| 7 | Act on the person's behalf, with extend, reason, task number | Phase E | The due date changes in the project after approval |
| 8 | Attendance monitor and login activity in the admin dashboard, new design | Phase C2 | Both are there, redesigned, and gone from Settings |

### 2.2 Your answers, as they will be built

| Question | Decision |
|---|---|
| Super admin's pages | Inbox (approve or reject everything), admin dashboard, employees, interns, team management, team attendance, team leaves, team timesheet, projects, clients, assets, all settings, VTAB Agents, onboarding, holidays, chat, meet |
| Hidden from the super admin | My attendance, my tasks, my timesheet, time tracker, my leaves, permission, comp-off, the check-in button |
| "My team" for a super admin | The whole company |
| Super admin alerts | Approvals and critical company alerts only, never personal ones |
| Who can create a super admin | An admin creates the first. After that, only a super admin |
| Unlocking | The agent asks in a popup, an admin clicks **Unlock**, the portal does it. The manager is informed |
| Cooldown and proxy check | Dropped. The person sees "Contact HR or your admin to get your account back" |
| Who approves an extension | Reporting manager, admin or super admin |
| Who gets the prompt box | Manager, admin, super admin. Not team leads or employees |
| Changes by prompt | Shows old and new values, saves only after **Confirm** |
| Role changes by prompt | Allowed, prepared by the agent, confirmed by an admin or super admin |
| Gemini | Understands the sentence and writes the read query. It gets the sentence and the table and column names, never records |
| Agents | Run the query, check permissions and carry out changes |
| New scenarios | "+ Add scenario" button; saved to the agents' knowledge; the agents learn from the results |
| Tables agents may change | All except employee, login settings, interns and team management. Those four need an admin's Confirm |
| Deleting | Agents never delete anything |
| New database tables | Allowed; you see the exact SQL first (section 13) |
| Dashboard | Attendance monitor and login activity **move**; nothing stays in Settings |

---

## 3. What must be fixed first

I found these while checking. They matter more once agents can change things.

| # | Problem | Where | Effect |
|---|---|---|---|
| 1 | **Anyone who can reach the server can set anyone's password.** Reset password accepts just a username and a new password, with no link, old password or sign-in | `unified_server.py:5373` | An admin account can be taken over |
| 2 | Changing login accounts, roles and shift settings doesn't check who is asking | `:5681`, `:18110`, `:17740` | Anyone can make themselves admin |
| 3 | Anyone can unlock any account without signing in | `/api/reset-attempts`, `:5522` | The lock can be bypassed |
| 4 | Approving uses the name sent by the browser, and falls back to `EMP001` when none is sent | `:8909`, `permission.py:319` | Someone can approve as another person, or approve their own request |
| 5 | The older AI chat trusts the role sent by the browser, and it can edit and delete employees | `/api/ai/query`, `:16751` | The role rules can be bypassed |
| 6 | The older AI chat sends company records to Gemini | `:17311`, `ai_gemini.py:98` | Goes against your decision that records stay inside |
| 7 | Any role the portal doesn't know becomes "employee" | `:4325`, `accessControl.js:6` | A new super admin would lose all access until this is changed |
| 8 | Team lead counts as admin in some places | `:9678`, `:16802`, `:17064` | Team leads can see or do more than they should |
| 9 | One employee ID and one email address are written into the code as permanent admins | `accessControl.js:3`, `:9640` | Removing their role doesn't remove their access |

All nine are fixed in Phase A, except 7, which is Phase B. **If this server can be reached from the internet, problem 1 should be fixed now, before anything else.**

---

## 4. Rules for every agent action

These apply to popups, the prompt box and scenarios alike. They are written once and used everywhere.

### 4.1 The six steps

1. **Understand** what is being asked.
2. **Check** that this person may do it, for this employee.
3. **Show** the old value and the new value.
4. **Confirm.** Nothing is saved without a click. A preview expires after 10 minutes.
5. **Save** through the portal's own function, using the sign-in of the person who clicked.
6. **Read back** the record. The agent says "Done" only if it really changed, and the history is saved.

If the record changed between steps 3 and 4, the agent stops and shows the new values.

### 4.2 What agents may change

| Group | Tables | Agent may prepare | Who confirms |
|---|---|---|---|
| **Protected** | Employees (`crc6f_table12s`), login accounts (`crc6f_hr_login_detailses`), interns (`crc6f_hr_interndetailses`, `crc6f_internshiprecords`), team management (`crc6f_hierarchies`), role permissions (`role_permissions`) | Yes | Admin or super admin only |
| **Work** | Tasks, boards, projects, contributors, clients | Yes | Manager for their own team's work; admin; super admin |
| **Time and leave** | Attendance, check-in records, timesheets, leave, leave balances, permission, comp-off | Yes | Manager for their own team; admin; super admin. Never your own record as approver |
| **Settings** | Shift settings, shift presets, holidays, leave types, face verification | Yes | Shift of a team member: manager, admin, super admin. Company-wide settings: admin, super admin |
| **Assets and onboarding** | Assets, onboarding | Yes | Admin, super admin |
| **Never** | Passwords, audit history, deleting any record, private chat messages | No | Nobody, through an agent |

`role_permissions` is in the protected group because changing it gives people access, which is the same as changing their role.

### 4.3 How this is enforced, in three layers

1. **Action list.** Agents can only run actions from a fixed list. An action that isn't in the list doesn't exist for them. AI never writes a change.
2. **The portal checks again** who is asking (Phase A), so going around the agent doesn't help.
3. **The agents' database access stays read-only** for portal tables, as it is today (`agents/db/readonly_guard.py`).

### 4.4 What each role may do

| | Employee | Team lead | Manager | Admin | Super admin |
|---|---|---|---|---|---|
| Ask for things about themselves (chat assistant) | Yes | Yes | Yes | Yes | Not tracked |
| Prompt box | No | No | Own team | Everyone | Everyone |
| Approve requests | No | No | Own team | Everyone | Everyone |
| Change protected tables | No | No | Can ask; goes to an admin | Yes | Yes |
| Unlock an account | No | No | Informed only | Yes | Yes |
| Add scenarios | No | No | No | Yes | Yes |
| Make someone admin | No | No | No | Yes | Yes |
| Make someone super admin | No | No | No | First one only | Yes |

Nobody can approve their own request or raise their own role. The last active super admin cannot be removed, locked out by a role change, or lowered.

---

## 5. Phase A: safety base

**A1. Password reset** (`unified_server.py:5373`, `login.js:1853`)
- Forgot password keeps its emailed link.
- First login: the reset needs a short-lived, single-use token that the portal hands out only after the correct temporary password was entered.
- A username alone is refused.

**A2. Switch on the caller check** (`backend/security_guard.py`)
- The rule table already exists and only records today. Build the `enforce` setting, switched on group by group: login accounts and roles first, then approvals, settings, employees, projects, and people's own records.
- Add the super admin to the rules.
- Fix the callers that send no sign-in today: socket server, chat file upload, the logout notice (listed in `05_SECURITY_FIX_PLAN.md`).
- Reset links are signed with the same key as sign-ins. Only a token with an employee ID counts as a sign-in.

**A3. Approvals know the real approver**
- Leave, permission, comp-off, attendance and timesheet approvals take the approver from the sign-in, not from the request. The `EMP001` fallback is removed.
- Own requests are refused. A manager may decide only for their own team. The same function is used for all five.

**A4. Older AI chat** (`/api/ai/query`)
- Role and identity come from the sign-in.
- Employee delete, project delete and client delete are removed from it.
- It stops sending records to Gemini. Managers and above are sent to the new prompt box when Phase F is ready; employees keep the current assistant.

**A5. Role clean-up**
- Team lead is no longer treated as admin.
- The permanent admins in the code are removed, **after** checking that those people have the admin role in login settings.

**A6. Server start-up:** debug mode off on any shared or public server.

**A7. Agents' own storage.** The live agents database still holds the made-up cases from my tests on 14 December (about 63 cases and 75 notifications). Take a backup, show you the list, and clean it only with your yes. Until then the agents stay on the local file.

**Finished when:** for each rule group, the right role succeeds, and a request with no sign-in, an expired sign-in or the wrong role is refused. Every screen still works for employee, team lead, manager and admin.

---

## 6. Phase B: super admin

**B1. The role.** New level `L5`, shown as **Super Admin**. The order is by rank, not by number: employee (L1), team lead (L4), manager (L2), admin (L3), super admin (L5).

| Where the role is recognised today | Change |
|---|---|
| `unified_server.py:4325` `_normalize_access_level` | Accept L5 |
| `unified_server.py:4454`, `:4598`, `:4894` | L5 is admin, manager and `is_super_admin` |
| `accessControl.js`, `accessHelpers.js` | Accept L5; add `isSuperAdmin()` |
| `utils/roleSettings.js` | Default pages for L5; load its saved permissions |
| `roleSettings.js:15`, `loginSettings.js:21` | Show Super Admin in both lists |
| `agents/api/app.py` (sign-in check) | L5 counts as admin |
| `agents/db/supabase_repo.py:251` and `:515` | Keep L5 instead of turning it into L1 |
| `agents/specialists/employee.py:43-67`, `requests_desk.py:119` | Include L5 as an approver and for critical alerts |
| `unified_server.py:7650`, `:13365`, `:16374`, `overdue_tasks_notifier.py` | Approval emails include L5 |
| `assistant/roleCapabilities.js`, `managerShell.js`, `l1Shell.js`, `pages/agentOps.js:939` | L5 uses the admin view |

One shared helper will hold this, so the next role needs a change in one place on each side.

**B2. Menu and pages**
- The menu shows exactly the pages in 2.2. Empty groups such as Leave Tracker show only "My Team Leaves".
- Typing the address of a hidden page shows "not available for your role". Today some pages, such as permission, comp-off and my tasks, need this check added in `router.js`.
- The header has no check-in button or timer.
- Home shows approvals waiting, critical alerts and team status instead of personal cards.

**B3. No tracking, on the server too**
- Check-in, check-out, timers, timesheet, leave, permission and comp-off requests are refused for a super admin, with a clear message.
- Left out of: missing check-in, late, leave balance, shift and timesheet checks, headcount, the attendance monitor, auto check-out and the yearly leave reset.
- Personal popups and the assistant's personal offers are off.
- Old records stay as they are. Nothing is deleted.

**B4. Approvals.** The inbox shows every waiting request in the company: leave, timesheet, attendance, permission, comp-off, plus task requests from the agents. Comp-off and agent requests get their own inbox category, because the inbox has only four today. Approve, or reject with a reason.

**B5. Giving the role**
- In Login Settings, choosing Super Admin shows a clear confirmation and lists what stops for that person, including open tasks to hand over and requests still waiting.
- The person signs in again for it to take effect.

**Finished when:** an admin can create the first super admin, a second admin can't create another, the super admin can decide one request of each kind, and no check, count or popup treats them as tracked.

---

## 7. Phase C: new screens

### C1. VTAB Agents page (`pages/agentOps.js`)

| Order today | New order |
|---|---|
| Agents, agents talking, what they did, then tabs with experience and suggestions, scenarios, notifications | 1. **Prompt box** (Phase F) |
| | 2. **Needs your approval:** suggestions and prepared actions, with Approve and Reject |
| | 3. **Experience:** cases handled, fixed, still open, what was learned |
| | 4. The agents |
| | 5. What the agents did, with history of changes |
| | 6. Scenarios, with **+ Add scenario** (Phase G) |
| | 7. Agents talking to each other |
| | 8. Policies, learning settings, notifications |

- Until the prompt box is ready, its place is left out, not shown as "coming soon".
- Managers see the prompt box and experience, not the suggestion approvals, as today.
- Nothing waiting: one quiet line, so the top doesn't look empty.

### C2. Admin dashboard (`pages/adminDashboard.js`)

**Move**
- Attendance Monitor leaves the Settings menu (`settingsLayout.js:9`). The old address opens the new place.
- Login Activity leaves Login Settings (`loginSettings.js:329`), together with its edit window (`:198`). Login Settings keeps accounts and sessions.
- Links in `layout.js:109` and both role permission names keep working.

**Design: Attendance today**
- Top row: five tiles for Checked in, Not yet, Late, On leave, Checked out. Clicking one filters the list.
- A person card or row: photo or initials, name, ID, shift, a thin bar showing progress through the shift, check-in time, expected check-out, and a coloured status with a word, never colour alone.
- Search, department and status filters. Switch between cards and table.
- "Updated 12 seconds ago", refreshed every 30 seconds as today, without the page jumping.
- Today's "Today's Overview" card shows the same data in a small table. The new section replaces it, so nothing appears twice.

**Design: Login activity**
- Timeline list: who, check-in and check-out time, place, status.
- Date range, person search and an export button.
- A small "Sign-in problems" panel: locked accounts and failed attempts, with **Unlock** (Phase D).

**Design rules:** the portal's own colours and fonts, light and dark theme, phone to desktop, keyboard use, skeletons while loading, clear empty and error messages. I'll show you the design with real data before replacing the old one.

**Access:** admin and super admin. Anyone else who has the attendance monitor permission today is listed for you first, so nobody loses it by surprise.

**Finished when:** both sections show the same numbers as the old screens for the same day, nothing is left in Settings, and both work in both themes and on a phone.

---

## 8. Phase D: agents that act

### D1. The action engine (new `agents/core/actions.py`)

It builds on the request desk from Phase 2 of plan 15 (`agents/core/requests_desk.py`), which already saves through the portal and prevents double saving.

Each action in the list has: a name, the agent that owns it, the fields it needs, the table group from 4.2, who may confirm, how to read the old value, which portal function saves it, and how to check the result.

States: `prepared → confirmed → saving → done`, or `expired`, `cancelled`, `refused`, `failed`. A failed save says what failed and can be tried again without saving twice.

### D2. The Settings Agent (new `agents/specialists/settings.py`)

There are 10 specialist agents and a supervisor today, and none looks after settings. The new agent owns login, role, shift, holiday, leave type and face verification settings.

### D3. The actions

| Agent | Action | Portal function used |
|---|---|---|
| Settings | Unlock an account | New: `POST /api/login-accounts/<id>/unlock` |
| Settings | Change role, one or many people | `PUT /api/login-accounts/<id>` |
| Settings | Disable or enable an account | `PUT /api/login-accounts/<id>` |
| Settings | Sign someone out everywhere | `POST /api/auth/force-logout` |
| Settings | Change a person's shift | `PUT /api/shift-settings` |
| Settings | Add or change a shift preset | `POST`, `PUT /api/shift-presets` |
| Settings | Switch face verification for a person | `PUT /api/faceauth-settings/<id>` |
| Settings | Add or change a holiday | `POST`, `PATCH /api/holidays` |
| Settings | Add or change a leave type | `POST`, `PUT /api/leave-allocation-types` |
| Settings | Change a page permission of a role | `PUT /api/role-permissions` |
| Employee | Change employee details | `PUT /api/employees/<id>` |
| Employee | Set or change the reporting manager | `POST`, `PUT /api/team-management/hierarchy` |
| Employee | Change an intern's phase dates or pay | `PATCH /api/interns/<id>` |
| Employee | Update onboarding | `PUT /api/onboarding/<id>` |
| Employee | Assign or return an asset | `PATCH /api/assets/update/<id>` |
| Attendance | Correct a day | `POST /api/attendance/manual-edit` |
| Attendance | Approve or reject a month | `/api/attendance/submissions/<id>/approve`, `reject` |
| Leave | Apply for a team member | `POST /api/apply-leave` |
| Leave | Approve, reject, change or cancel | `/api/leaves/approve`, `reject`, `update`, `cancel` |
| Leave | Change a leave balance | `PUT /api/employee-leave-allocation/<id>` |
| Permission | Approve or reject permission and comp-off | `/api/permissions/<id>/approve`, `reject`, `/api/comp-off/requests/<id>/approve`, `reject` |
| Timesheet | Add or correct logged time | `POST /api/time-tracker/task-log`, `PUT /api/time-tracker/logs/exact` |
| Timesheet | Approve or reject | `/api/time-tracker/timesheet/<id>/approve`, `reject` |
| Project & Task | New task | `POST /api/projects/<code>/tasks` |
| Project & Task | Extend, reassign, change status or priority | `PATCH /api/tasks/<id>` |
| Project & Task | Change a project or client | `PATCH /api/projects/<id>`, `/api/clients/<id>` |
| Project & Task | Add someone to a project | `POST /api/projects/<code>/contributors` |
| Communication | Send a message or reminder to a person | The agents' own notifications |

Limits that already exist in the database and stay: the grace time is always 15 minutes, a shift is at least 2 hours and ends the same day it starts, and the working week is Monday to Friday or Monday to Saturday. The agent explains these instead of failing.

### D4. Locked account, step by step

1. The 3rd wrong password locks the account, as today.
2. The person sees: **"Your account is locked. Contact HR or your admin to get your account back."** After the 2nd wrong password they see "1 attempt left".
3. Within about a minute the Settings Agent sends a popup to admins and super admins: name, employee ID, time, number of attempts, reporting manager. **Unlock** · **Keep locked** · **Open login settings**.
4. The reporting manager gets an information popup without an Unlock button: "Priya's account is locked. Admins have been asked to unlock it."
5. **Unlock** asks once more: "Locked → Active, failed attempts 3 → 0. Unlock Priya's account?"
6. The portal changes only those two values. It never touches the password.
7. Everyone informed sees "Unlocked by …", the other admins' buttons disappear, and the case closes.
8. If an admin unlocks it in Login Settings instead, the case closes by itself. If the account is locked again later, a new alert is raised.
9. If the **only** admin is locked, the super admin gets the popup. Use at least two people with admin rights.

Today's check F4 runs once an hour and tells admins only, so it is replaced by this.

### D5. Existing alerts get real buttons

Plan 15, section 6, lists the right action for all 145 alerts, and many popups now only open a page (`features/assistant/alertActions.js`). Each is connected to the action engine:

| Kind | Alerts | What changes |
|---|---|---|
| Does it | 22 | Yes saves it, and the agent confirms the result |
| Gets approval | 11 | Goes to the manager, with the result reported back |
| One-tap decision | 33 | Approve, Change and Reject directly in the popup |
| Prepared form | 40 | Filled-in change with old and new values, then Confirm |
| Tells or asks only | 39 | Stay as they are, because a person should decide |

A table with all 145 codes and their action goes into the test file, so a missing one fails the test.

**Finished when:** every action in D3 is proven for the right role, refused for the wrong role, saved once on a double click, and stopped when the record changed in between.

---

## 9. Phase E: overdue tasks

Most of the server part exists from Phase 2 of plan 15. The screens were never fully tested, and four faults are known.

**The popup for the employee**

> **Task TASK042 is 3 days overdue**
> Payroll export · HRMS · was due Fri 11 Dec
> **Ask for more time** · **It's done** · **I'm blocked** · **Ask for a new task**

(Example values.)

1. **More time:** new date, with three suggestions based on workload and leave, and a reason. A reason is required.
2. It goes to the reporting manager. If they are away, to the person above them. Admins and super admins can also decide.
3. The approver sees: task number, name, project, employee, old date, new date, how many times it was already extended, the reason, and the person's other open tasks. **Approve** · **Change date** · **Reject** with a reason.
4. Approved: the due date changes in the project, and the employee is told. Rejected: the employee gets the reason.
5. No answer within one working day: one reminder, then it goes to the admins.
6. Several overdue tasks: a list with task numbers, so the employee can ask for more than one at a time with one reason. The approver can decide them separately.
7. **I'm blocked:** choose the colleague or type the reason; the manager is told.

**Faults to fix** in `features/assistant/requestDesk.js` and its callers:
- Change and Reject use the browser's plain input box. They become proper popups.
- It says "done" even when the save wasn't confirmed.
- It pops up for people who weren't asked to decide.
- A result counts as read as soon as it appears.

**The task number** is shown in every task popup, chat answer, approval and history line. A task without one shows its name only.

**Finished when:** one task is extended, one changed and one rejected, with the right due date in the project each time and no double saving.

---

## 10. Phase F: the prompt box

### F1. What it looks like
A box at the top of VTAB Agents: **"Ask or tell the agents…"**, with examples that suit the role, the last prompts, and the answer below: a table for questions, or a change card for actions. It also shows which agent is working.

### F2. What happens to a sentence

1. The portal checks the sign-in: manager, admin or super admin. Limit: 20 prompts a minute per person.
2. Gemini gets the sentence, today's date, the table and column names, and the list of actions. **No records, results or passwords.** Names and IDs typed in the sentence go along with it, as you agreed.
3. Gemini answers with one of: a **read query**, an **action with its fields**, or **"unclear, ask this"**.
4. The agents check the answer. Anything unknown is refused.
5. Names and IDs are matched on our side: `emp14` becomes `EMP014`. If two people share a name, it asks which one.
6. Question: the query runs and the table is shown. Action: the change card with old and new values, then Confirm (section 4).

### F3. Text to SQL, safely

The query never runs on your live database. For each question, the agents load the rows **this person is allowed to see** into a temporary in-memory copy, run the query there, and throw the copy away.

| Protection | How |
|---|---|
| Can't change data | The copy is separate and opened for reading only; one SELECT, nothing else |
| Can't see another team | A manager's copy only contains their own team's rows |
| Can't see passwords | Password and token columns are never loaded or named to Gemini |
| Pay details | Intern pay and hourly rates are loaded for admins and super admins only |
| Private chat | Never loaded |
| Can't slow the portal | 3-second limit, 500 rows shown, with "showing the first 500" |

Tables get plain names for Gemini, such as `employees`, `attendance`, `leaves`, `tasks`, which makes the queries more reliable. Covered: employees, login accounts (no secrets), interns, team structure, attendance, check-ins, leave, balances, permission, comp-off, timesheets, tasks, projects, contributors, clients, assets, onboarding, holidays, shifts, presets, role permissions. Five smaller tables aren't readable by the agents today and need read access added: project details, task boards, project columns, intern records and the onboarding log.

Each answer has "How I got this", with the query in plain words, so a wrong reading can be spotted.

### F4. If Gemini is down or unsure
The common requests in F6 also work with fixed sentence patterns. Anything else says "I couldn't understand that. Try…". It never guesses a change.

### F5. Changes for several people
One card with one line per person, each of which can be removed. At most 25 people at a time. If one fails, the others still save and the result shows which failed.

### F6. Prompts that must work

| Prompt | Agent | Result |
|---|---|---|
| "Show Priya's attendance for last month" | Attendance | Table |
| "Who was late more than 3 times this month?" | Attendance | Table |
| "EMP015's leave balance and leaves this year" | Leave | Table |
| "Timesheet of my team for last week" | Timesheet | Table |
| "Which tasks are overdue in HRMS?" | Project & Task | Table with task numbers |
| "Who has no reporting manager?" | Employee | Table |
| "Which laptops are with inactive employees?" | Employee | Table |
| "Change EMP014's shift to 10 to 7 from Monday to Friday" | Settings | Old and new shift, Confirm |
| "Make EMP015, EMP014 and EMP017 admin" | Settings | Three lines. Manager: becomes a request to the admins |
| "Unlock Priya's account" | Settings | Confirm. Manager: becomes a request to the admins |
| "Extend TASK042 to Friday, client delayed the files" | Project & Task | Old and new date, Confirm |
| "Approve all leaves waiting for my team" | Leave | List with each leave, Confirm |
| "Mark EMP012 present yesterday, 9:30 to 6:30" | Attendance | Old and new times, Confirm |
| "Assign Rahul to Priya's team" | Employee | Admin Confirm |
| "Move EMP021's internship end date to 31 December" | Employee | Admin Confirm |
| "Add 2 January as a holiday" | Settings | Admin Confirm |
| "Create a task for EMP011: fix login page, due Friday" | Project & Task | Task card, Confirm |
| "Remind everyone who hasn't submitted a timesheet" | Communication | List of people, Confirm |
| "Delete EMP020" | None | Refused, with the page where an admin can do it |
| "Reset Priya's password to…" | None | Refused; points to Forgot password |

Changes take effect when confirmed. "From next Monday" isn't possible for shifts, because the portal stores only the current shift; the agent says so. Timed changes would be a separate piece of work.

### F7. History
Who asked, the sentence, what was shown or changed, old and new values, who confirmed, when, and the result. Visible to admins in "What the agents did". Kept 180 days, then removed. Sentences can contain health details, so managers see only their own.

**Finished when:** all 20 prompts behave as listed for a manager, an admin and a super admin, and a manager can't get one row of another team by any wording in the test list.

---

## 11. Phase G: adding scenarios

### G1. The "+ Add scenario" button
In the Scenarios section, for admins and super admins.

1. **Describe it:** "When someone has 3 or more overdue tasks, tell their manager and offer to extend."
2. The agent turns it into a filled form:

| Field | Example |
|---|---|
| Name | Too many overdue tasks |
| Agent | Project & Task Agent |
| What to look for | 3 or more overdue tasks per person |
| How often | Every day at 10:00 |
| Who is told | The reporting manager |
| Importance | Warning |
| Message | "{name} has {count} overdue tasks" |
| What the agent offers | Extend, Reassign, Remind |
| Don't repeat for | 3 days |

3. Every field can be changed. Only actions from D3 can be offered.
4. **Preview:** "Today this would have found 4 people", with the list, and the exact popup. Nothing is sent.
5. **Save** keeps it switched off. **Switch on** starts it.
6. It can be edited, switched off or retired. Old versions stay in the history.

The detector is a saved read query with the same protection as F3. A new scenario that would alert more than 25 people in one run is stopped with a warning. It runs at most every 5 minutes.

### G2. Knowledge and learning
- The description, the rule and what to do are saved in the agents' knowledge, so the prompt box can answer "What do you do when an account is locked?"
- The existing learning records what people did after each alert: fixed, ignored, "not useful".
- With enough cases, the agents **suggest** a better limit, time or audience. An admin approves it in "Needs your approval". Agents never change a scenario by themselves.

### G3. Critical scenarios built for you

| Code | When | Told | Offered action |
|---|---|---|---|
| SEC-01 | Account locked (D4) | Admins; manager informed | Unlock, Keep locked |
| SEC-02 | 3 or more accounts locked within 30 minutes | Admins, super admin | Review together |
| SEC-03 | Someone's role raised to admin or super admin | All super admins and admins | Keep, Change back |
| SEC-04 | Inactive employee can still sign in (extends F5) | Admins | Disable account |
| SEC-05 | Password of an admin changed | That admin, super admin | "It was me", Sign out everywhere |
| SEC-06 | Many refused requests from one person (Phase A log) | Admins | Review |
| SYS-01 | Database can't be reached | Admins | Try again, with time of last contact |
| SYS-02 | Portal server doesn't answer | Admins | Status |
| SYS-03 | The same server error 5 times in 15 minutes | Admins | Which page and since when |
| SYS-04 | A nightly job didn't run: auto check-out, backup, leave reset (extends G2, V14) | Admins | Show last run, what to do |
| SYS-05 | Emails are failing | Admins | Who was affected |
| SYS-06 | An agent action failed to save | The person who confirmed it, admins | Try again |
| SET-01 | Active employee without a shift or with a faulty one (extends S1) | Admins | Set shift |
| SET-02 | Shift preset changed while people use it | Admins | See who is affected |
| SET-03 | A role lost a page it needs, such as admin without Login Settings | Admins, super admin | Restore |
| DATA-01 | Active employee without a login, or two logins for one person | Admins | Open login settings |
| DATA-02 | Attendance that can't be right: check-out before check-in, two records for one day | Manager, admins | Correct the day |
| DATA-03 | Leave balance below zero | Admins | Correct the balance |
| DATA-04 | Open task given to someone who left | Project manager | Reassign |
| APR-01 | Request with nobody available to approve | Admins, super admin | Decide |

- SYS-01 and SYS-02 can't rely on the database for delivery. The popup comes from the agents service directly; email is the second way and is switched off today (17.5).
- SYS-03 and SYS-05 need the portal to keep a small error log. It contains page, time and error type, no personal data, in a file rather than a table.
- "Extends" means the existing check is upgraded, so nobody gets the same alert twice.

**Finished when:** an admin adds a scenario without help, sees the right preview and gets the alert; each of the 20 is triggered once with test data and closes by itself when solved.

---

## 12. Phase H: final check and switching on

1. The test list in section 15, with one test account for each role.
2. A security review of Phases A, D and F.
3. Update `00_DOCS_INDEX.md`, `04_SCENARIO_CATALOG.md`, `10_WHAT_THE_AGENTS_AND_ASSISTANT_DO.md` and `agents/README.md`.
4. Switch on in this order: admins first, then one manager and team for a few days, then everyone.
5. Each part has its own off switch: caller check, actions, prompt box, own scenarios. Switching off actions leaves the alerts working.

---

## 13. Database changes

Nothing here runs without your yes, and you run the SQL yourself in Supabase. While building, the same data is kept in the agents' local file, so no database change is needed until Phase H.

**New tables, in the agents' own area only**

```sql
CREATE TABLE agents.actions (              -- every prepared and confirmed change
  id             text PRIMARY KEY,
  action         text NOT NULL,            -- for example settings.shift
  agent          text NOT NULL,
  source         text NOT NULL,            -- popup | prompt | scenario
  workflow_id    text,
  target         text NOT NULL,            -- employee, task or record
  old_value      jsonb NOT NULL DEFAULT '{}',
  new_value      jsonb NOT NULL DEFAULT '{}',
  reason         text,
  state          text NOT NULL,
  requested_by   text NOT NULL,
  confirmed_by   text,
  error          text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  expires_at     timestamptz,
  finished_at    timestamptz
);

CREATE TABLE agents.custom_scenarios (     -- scenarios added from the page
  id             text NOT NULL,            -- for example USR-001
  version        int  NOT NULL DEFAULT 1,
  name           text NOT NULL,
  description    text NOT NULL,            -- the admin's own words
  rule           jsonb NOT NULL,           -- query, schedule, audience, message, actions
  state          text NOT NULL DEFAULT 'draft',   -- draft | on | off | retired
  created_by     text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (id, version)
);

CREATE TABLE agents.prompts (              -- prompt box history, kept 180 days
  id             bigserial PRIMARY KEY,
  employee_id    text NOT NULL,
  prompt         text NOT NULL,
  kind           text NOT NULL,            -- question | action | unclear | refused
  query          text,
  row_count      int,
  action_id      text,
  ms             int,
  created_at     timestamptz NOT NULL DEFAULT now()
);
```

**Existing tables**

| Table | Change |
|---|---|
| `role_permissions` | New rows for role `L5`. No row of another role is changed |
| `crc6f_hr_login_detailses` | No new column. The person's access level becomes `L5` when you assign the role |
| Five tables in F3 | Read access for the agents' read-only key |
| All others | No change |

---

## 14. Files

| Area | New | Changed |
|---|---|---|
| Portal server | `backend/roles.py` (one place for roles), error log helper | `unified_server.py`, `security_guard.py`, `permission.py`, `time_tracking.py`, `attendance_service_v2.py`, `attendance_scheduler.py`, `leave_reset_scheduler.py`, `overdue_tasks_notifier.py`, `agents_feed.py`, `ai_automation.py`, `ai_gemini.py` |
| Agents | `core/actions.py`, `core/action_list.py`, `core/prompts.py`, `core/safe_query.py`, `specialists/settings.py`, `scenarios/custom.py`, `scenarios/critical.py`, `llm/planner.py`, `db/migrations/008_actions_prompts.sql` | `api/app.py`, `core/requests_desk.py`, `core/runtime.py`, `specialists/employee.py`, `specialists/attendance.py`, `db/store.py`, `db/sqlite_store.py`, `db/supabase_repo.py`, `scenarios/extended.py`, `knowledge/policy_kb.py` |
| Screens | `features/agentPrompt.js`, `features/actionCard.js`, `features/scenarioBuilder.js`, `features/attendanceToday.js`, `features/loginActivity.js` | `pages/agentOps.js`, `adminDashboard.js`, `attendanceMonitor.js`, `loginSettings.js`, `roleSettings.js`, `login.js`, `shared.js`, `home.js`, `router.js`, `components/layout.js`, `settingsLayout.js`, `utils/accessControl.js`, `accessHelpers.js`, `roleSettings.js`, `features/assistant/*` |

New agent service addresses: `/me/prompt`, `/me/actions`, `/me/actions/<id>/confirm`, `/cancel`, `/ops/actions`, `/ops/custom-scenarios`, `/preview`.

**Working safely:** the project isn't under Git. A dated copy of every file is kept before each phase. Only one tool should edit the project at a time; today Antigravity and I both changed it.

---

## 15. Final test list

Automatic tests use made-up data in memory only, never your database. Tests with real accounts use only the test accounts in 17.

| # | Test | Point |
|---|---|---|
| 1 | Each of the five roles sees exactly its pages, by menu and by typed address | 1 |
| 2 | Super admin is refused check-in, timer, leave, permission, comp-off, and is missing from every tracking list | 1 |
| 3 | Super admin approves and rejects one of each request kind | 1 |
| 4 | Only a super admin can create a second super admin; the last one can't be removed | 1 |
| 5 | Suggestions and experience are at the top; Approve works | 2 |
| 6 | Three wrong passwords: message, popup, manager information, Unlock, sign-in works again | 3, 4 |
| 7 | Two admins press Unlock together: saved once | 3 |
| 8 | Extension approved, changed and rejected; right due date and task number | 3, 7 |
| 9 | Shift changed by prompt; right values in Shift Settings | 3, 5 |
| 10 | Each of the 145 alerts has its action or is marked "tells only" | 3, 7 |
| 11 | Own scenario: describe, preview, switch on, alert, retire | 4 |
| 12 | Each critical scenario raised once and closed once | 4 |
| 13 | The 20 prompts in F6, for three roles | 5 |
| 14 | A manager can't read or change another team by prompt, popup or direct call | 5, 6 |
| 15 | A change to each protected table without an admin is refused | 6 |
| 16 | No agent can delete anything or change a password | 6 |
| 17 | What is sent to Gemini contains no record, result or password | 5, 6 |
| 18 | Username alone can't reset a password; approval under another name is refused | Safety |
| 19 | Dashboard numbers equal the old screens for the same day | 8 |
| 20 | Both new sections: light, dark, phone, keyboard, empty, error | 8 |
| 21 | Gemini off, database off, portal off: clear messages, no wrong save | All |
| 22 | All existing agent tests (325 today) still pass, except for failures already known before the work | All |

---

## 16. Risks

| Risk | What is done about it |
|---|---|
| Switching on the caller check blocks a real screen | Record first, then one group at a time, with an off switch |
| Gemini misreads a sentence | Old and new values shown; nothing saved without Confirm; "How I got this" for questions |
| Anyone who knows a username can lock that account with 3 wrong passwords | Accepted with the simple version you chose. SEC-02 shows if it happens to several people |
| Changes to attendance and leave affect pay | Old value, new value, who and when are always kept |
| Too many alerts | Repeat limits, at most 25 people per run, learning from "not useful" |
| Sentences with health details go to Google | Staff are told next to the prompt box; only managers and above use it |
| Gemini costs or limits | Per-person limit, and the fixed patterns for common requests |
| The configured Gemini version (`gemini-2.0-flash`) may be outdated | Checked at the start of Phase F |

---

## 17. What I need from you

| # | Needed | By phase |
|---|---|---|
| 1 | Is this server, or the live one, reachable from the internet? If yes, the password reset is fixed immediately | A |
| 2 | Test accounts: employee, team lead, manager, admin, super admin, and one test project | A |
| 3 | Yes or no to the list of made-up cases to clean up in the live agents database | A |
| 4 | Your look at the dashboard design before it replaces the old one | C |
| 5 | Whether agents may send emails for critical alerts; it's switched off today | G |
| 6 | Your yes to the SQL in section 13 | H |

## 18. Left out on purpose

- Automatic unlock after a waiting time, and the proxy or location check: dropped by you.
- Deleting by agents.
- Changes planned for a later date, such as a shift from next month.
- Prompts by voice, and the prompt box for employees and team leads.
