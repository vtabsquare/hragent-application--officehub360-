# 08. OfficeHub360 Application Functionality Inventory

Date: 2026-12-09. Scope: Employees, Team Management, Interns, Inbox, Time Tracker (My Tasks, My Timesheet, Team Timesheet), Clients, Projects, Attendance (My, Team, Monitor), Holidays, Leave Tracker (My, Team), Comp-off, Permissions, Assets, all Settings, FaceAuth Admin. Onboarding is left out on purpose.

Purpose: a plain list of what the application does today, so we can see what the autonomous agents do not yet know about. This is a list only. It does not say what the agents should do (that is the next step).

How it was built: by reading the screens (`pages/`), the API clients (`features/`) and the server code (`backend/`). Every row describes what the code does. Rows marked "Not found in the code" are things I looked for and did not find; they are not guesses about what the business wants. Things I could not confirm are listed at the end.

Nothing was changed in the application, the database or the agents to produce this list.

## Roles used in the tables
L1 User, L2 Manager, L3 Admin, L4 Team Lead. Screens and buttons are switched on and off per role in Role Settings (section 21). "Admin" in the tables means L3 unless it says otherwise.

## Contents
1 Employees, 2 Team management, 3 Interns, 4 Inbox, 5 My Tasks, 6 My Timesheet, 7 Team Timesheet, 8 Clients, 9 Projects, 10 Attendance, 11 Holidays, 12 Leave tracker, 13 Comp-off, 14 Permissions, 15 Assets, 16 Settings landing, 17 Leave Settings, 18 Shift Settings, 19 Login Settings, 20 FaceAuth, 21 Role Settings, Admin Dashboard and backup, 22 Background jobs, 23 Emails and notifications, 24 Links between modules, 25 What the code does not do, 26 Not confirmed.

## 1. Employees

Screen: `#/employees` (pages/employees.js). API: `/api/employees*`, `/api/deleted-employees*` (backend/unified_server.py).

### Screens and actions
| # | Functionality | Detail |
|---|---|---|
| 1.1 | List employees | Card view or table view (toggle). Cards show avatar, name, ID, designation, department, status. Table columns: Employee ID, Name, Address, Contact, Designation, Department, Status, Actions |
| 1.2 | Search | By name or employee ID (case-insensitive). While searching, paging is off |
| 1.3 | Paging | Prev / Next, fixed page size, "Page x of y" |
| 1.4 | Active / inactive | Status is Active or Inactive. List can include inactive on request |
| 1.5 | Open an employee | "Back to Employees" detail view with the full profile form |
| 1.6 | Add employee | "ADD NEW". Fields: first name, last name, email, contact number, address, designation, department, DOJ (date of joining), status, employee flag (Employee or Intern), profile photo |
| 1.7 | Employee ID | Generated automatically as the next EMP### (sequential) if none is given |
| 1.8 | Profile photo | Upload (image files only, asks to confirm if over 1 MB), remove, preview; stored as base64 |
| 1.9 | Edit employee | Same form; only changed valid fields are saved; photo can be replaced or cleared |
| 1.10 | Delete employee | Confirm "Are you sure you want to delete this employee?". The record is first copied to the deleted-employees file, then removed |
| 1.11 | Bulk upload | "BULK ACTIONS, Bulk Upload": choose a CSV file, parsed in the browser, preview, upload. Missing IDs are auto-generated. Duplicate IDs in the file or already in the system are refused with a list. Partial success reports the first 3 errors |
| 1.12 | Bulk delete | "Bulk Delete": table of active employees with Select All, "Delete Selected"; each is archived then removed |
| 1.13 | Deleted employees | "View Deleted Records": table of archived employees (ID, name, email, contact, address, department, designation, DOJ, status). Export to CSV |
| 1.14 | Restore | Restore selected, or "Restore All" (confirm). Restored employees always come back Active. Failed rows stay in the archive for retry. Duplicate rows for the same ID are restored once |
| 1.15 | Clear archive | Endpoint to empty the deleted-employees file |
| 1.16 | Access | Only admins and managers can add, edit, delete or bulk-act. Others see "View-only access". L4 team leads do not see interns in this list. "Intern" is recognised by the employee flag or an "intern" designation |

### Rules and side effects when an employee is created (single or bulk)
| # | Rule | Detail |
|---|---|---|
| 1.20 | Duplicate email or contact number | Refused: "Employee with email/contact ... already exists" |
| 1.21 | Name | First and last name are combined into the full name |
| 1.22 | Experience | Years from DOJ to today are stored |
| 1.23 | Quota hours | Set to 9 for every employee |
| 1.24 | Login account is created automatically | If an email is present and no login with that username exists: username = email, default password from settings (hashed), status Active, login attempts 0, and a user ID. Access level comes from the designation: contains "admin" = L3, contains "manager" = L2, otherwise L1 |
| 1.25 | Credentials email | Sent for uploaded and onboarding employees (or when asked) with the temporary password |
| 1.26 | Leave balance is created automatically | By experience: 3+ years = Type 1 (6 CL + 6 SL = 12), 2+ = Type 2 (4+4 = 8), 1+ = Type 3 (3+3 = 6), under 1 year = 3 CL + 3 SL = 6. Comp-off starts at 0 |
| 1.27 | Failures in 1.24 or 1.26 | Do not stop the employee from being created |
| 1.28 | Cache | The employee list cache is cleared after every create, update, delete, restore |
| 1.29 | Employee flag Intern | An employee flagged Intern appears in the Interns module (see section 3) |
| 1.30 | Not done on delete | Deleting an employee removes the employee record only. The code does not remove the login account, attendance, leave or other history |

## 2. Team management

Screen: `#/team-management` (pages/teamManagement.js). API: `/api/team-management/hierarchy*`. Permission switch: `manage_team_hierarchy` (Role settings).

| # | Functionality | Detail |
|---|---|---|
| 2.1 | Reporting hierarchy | One row per employee with their manager: Employee ID, Employee Name, Manager ID, Manager Name |
| 2.2 | Views | List, Group by Manager (switch "Enable grouping"), Tree |
| 2.3 | Filters | Search, All Managers, All Departments; Refresh; paging |
| 2.4 | Assign employee | "Assign Employee": choose employee and manager. Managers offered are employees whose designation contains "manager" |
| 2.5 | Update manager | Edit a row and pick a new manager ("Update manager") |
| 2.6 | Remove relationship | Confirm "Are you sure you want to remove this relationship?" then removed |
| 2.7 | Drag and drop in tree | Drag an employee node onto another manager to re-assign ("Team updated") |
| 2.8 | Validation | Employee and manager are both required; they cannot be the same person. Nothing stops a reporting loop, a manager with a very large team, or a person with no manager |
| 2.9 | Access | Without `manage_team_hierarchy` the page is "View-only access" |
| 2.10 | Storage | Saved in the hierarchy table; if the main save fails a local copy is still written so the screen keeps working |
| 2.11 | Where it is used | Only the Team Management screen and the in-app AI assistant (team and warnings helpers) read the hierarchy. Leave, timesheet, attendance and permission approvals do not follow it: any admin or manager role can decide them, and Team Leaves uses same-department teammates |

## 3. Interns

Screens: `#/interns` list (pages/interns.js) and `#/interns/<id>` detail (pages/internDetail.js). API: `/api/interns*`. Only admins and managers may open them (others are sent back to Employees).

| # | Functionality | Detail |
|---|---|---|
| 3.1 | Who is an intern | An employee whose employee flag is "Intern" (set in the Employees module). Flagged employees appear automatically, even before an intern record exists (a record is created on first edit) |
| 3.2 | Intern list | Cards: employee name, employee ID, created on, "View Details", "Onboarding progress" link to the onboarding record. Search and paging |
| 3.3 | Create intern record | Needs an Intern ID and an Employee ID ("Intern ID and Employee ID are required") |
| 3.4 | Four phases (stages) | 1 Unpaid Internship, 2 Paid Internship, 3 Probation, 4 Post Probation. Each has duration (months), start date, end date, and a salary (all except Unpaid) |
| 3.5 | Phase status | Calculated from dates: "Yet to Start", "In Progress", "Completed", with a progress bar (days done / total days) |
| 3.6 | Edit phases | "Edit Phases" then Save. End date is auto-calculated from start date plus duration in months. "Please enter at least one value to update" if empty |
| 3.7 | Edit intern info | Pencil on the info card (date of joining, designation, department, email, contact) saves to the employee record |
| 3.8 | Intern tasks | List of the intern's project tasks (task name, ID, project, due date, status), read from Projects |
| 3.9 | **Auto-convert to Employee** | When the Post Probation end date has passed (checked when a phase is saved, and when the detail page is opened), the employee flag is changed from Intern to Employee automatically. No question is asked and nobody is notified |
| 3.10 | Not covered by the app | No reminder when a phase is about to end or has ended, no stage-completed message, no approval step before conversion, no salary change check when a paid phase starts, no record of who decided |
| 3.11 | Link to onboarding | The intern card links to that person's onboarding progress |

## 4. Inbox

Screen: `#/inbox` (pages/shared.js renderInboxPage). One place where requests wait for approval. Badge counts on the sidebar come from `features/notificationApi.js`.

| # | Functionality | Detail |
|---|---|---|
| 4.1 | Four categories | Leaves (leave and comp-off requests together), Timesheet, Attendance Report, Permission |
| 4.2 | Three tabs | "Awaiting approval" (managers and admins only), "My requests", "Completed" |
| 4.3 | Sort | Latest to Old or Old to Latest, remembered per tab |
| 4.4 | Mode badge | Admins see "Action mode" (can approve and reject); managers see "View only" |
| 4.5 | Leave approve / reject | Approve (confirm) or reject with a reason; message "Leave LV-x approved/rejected successfully". Rejection reason is shown to the requester |
| 4.6 | Comp-off approve / reject | Shown inside the Leaves category as a "Comp Off" row (id CO-x). "Grant this Comp Off request?" or reject with reason |
| 4.7 | Timesheet approve / reject | One request per employee per week. "Are you sure you want to APPROVE this timesheet entry?"; reject with comment (optional approval comment too). Day, task and hours are shown |
| 4.8 | Attendance report approve / reject | Monthly attendance submitted by the employee. Approve (confirm) or reject, rejection reason is required ("Enter rejection reason for this attendance report") |
| 4.9 | Permission approve / reject | "Approve this Permission request? (attendance already auto-pauses regardless of approval)". Reject with reason |
| 4.10 | Counts | Pending items for leave, comp-off, timesheet and attendance feed the notification badge |
| 4.11 | Emails | Timesheet submit/approve/reject, leave and attendance decisions send emails from the backend when email is on |
| 4.12 | Gaps in the screen | Approvers see requests assigned by role, not an SLA, reminder or "waiting X days" signal; nobody is told when a request has been waiting long |

## 5. Time tracker: My Tasks

Screen: `#/time-my-tasks`. API: `/api/my-tasks`, `/api/tasks/<guid>`, `/api/time-entries/*`, `/api/time-tracker/task-log`.

| # | Functionality | Detail |
|---|---|---|
| 5.1 | Task list | Work item id and name, project, client, status, due date, due time, priority, time spent. Search by id, name, status or project |
| 5.2 | Who sees which tasks | Every role only sees tasks assigned to them (matched by employee ID, name or email). This is where contributors added to a project see that project's tasks |
| 5.3 | Hidden tasks | Completed tasks, tasks of cancelled or completed projects and tasks of deleted projects are hidden. Inactive projects keep the task visible with the project status shown |
| 5.4 | Manual tasks | A person can keep local "MAN-" tasks (browser only, not on the server); they can be started, timed and deleted |
| 5.5 | Start / pause / resume | Start a timer on a task; starting another task automatically pauses the running one (single active timer). Blocked with "Please check in first before starting a task timer" if the person is not checked in |
| 5.6 | Status change | Starting a task moves it to "In Progress". Status can be changed on the row |
| 5.7 | Stop | Stop logs the time to the timesheet through `/time-tracker/task-log`, split per day if the session crossed midnight |
| 5.8 | Backend is the truth | If the server has no running timer, a local running timer is force-stopped; a stale timer from a previous day is closed at 23:59:59 of its start day and logged |
| 5.9 | Auto stop on checkout | Checking out (manual or auto) stops active task timers and punches their time into the timesheet |
| 5.10 | Billing flag | Each log carries billable or non-billable, taken from the contributor setting of that employee on that project |
| 5.11 | Overdue notifier | A scheduler notifies assignees about overdue tasks |
| 5.12 | Admin view of running timers | `/admin/active-tasks` (L3/L4 only): who is working on what right now |

## 6. Time tracker: My Timesheet

Screen: `#/time-my-timesheet`. Weekly grid Monday to Sunday.

| # | Functionality | Detail |
|---|---|---|
| 6.1 | Week navigation | Previous and next week arrows |
| 6.2 | Grid | Rows are project and task with a billing badge, columns are days, totals per row and per day |
| 6.3 | Rules | Sundays are "Day off", future dates cannot be edited ("Cannot edit future dates") |
| 6.4 | Add row | Choose project and task, add a timesheet row ("This task row already exists" if duplicated) |
| 6.5 | Edit hours | Enter HH:MM ("Enter time as HH:MM"); saved as the exact value for that task and day. Edited cells show an icon "Manually edited". Employees (L1) cannot overwrite logged time through the exact-edit API (403) |
| 6.6 | Delete row | "Delete this row?" removes the task's logs in that week |
| 6.7 | Billing | Billable / Non-billable per row |
| 6.8 | Submit week | "SUBMIT" sends the whole week for approval. Refused if there is nothing to submit, if the week is already pending or already approved, or if entries span more than one week |
| 6.9 | After submit | Button shows PENDING or APPROVED and is locked; a rejected week can be edited and resubmitted |
| 6.10 | Notification | Approvers (L2/L3) are emailed on submit; the employee is emailed on approve or reject |

## 7. Time tracker: Team Timesheet

Screen: `#/time-team-timesheet`.

| # | Functionality | Detail |
|---|---|---|
| 7.1 | Month grid | One row per employee, one column per day, monthly total, billing badges |
| 7.2 | Search | By employee name or ID; month navigation |
| 7.3 | Export | "Export Excel" of the visible month |
| 7.4 | Scope | Shows approved timesheet entries only ("Approved timesheet entries alone are recorded in My Team Timesheet") |
| 7.5 | Admin monitor | `/admin/timesheet-monitor`: for each employee and week of a month, whether a timesheet was submitted, accepted, rejected or is missing |
| 7.6 | Admin edit of logs | Exact-set and delete of a day's log (used by the grid for managers/admins) |

## 8. Clients

Screen: `#/time-clients`. API: `/api/clients*`.

| # | Functionality | Detail |
|---|---|---|
| 8.1 | List | Client ID, name, company, email, phone, country, actions; sort Recently Created / Name; search; Country filter; Company filter; Refresh |
| 8.2 | Add client | "Add Client": client ID (suggested by `/clients/next-id`), name, company, email, phone, address, country |
| 8.3 | Edit client | Same form |
| 8.4 | Delete client | Confirm "Delete client X?" |
| 8.5 | Details | "Client details" view with address |
| 8.6 | Validation | Client name required, phone required, email must look valid; server also refuses a duplicate Client ID (409) |
| 8.7 | Used elsewhere | The client name list (`/clients/names`) feeds the project form and the task list |
| 8.8 | Not enforced | Deleting a client does not check whether projects still use it |

## 9. Projects

Screen: `#/time-projects` (pages/projects.js). API: `/api/projects*`, `/api/contributors*`, `/api/boards*`, `/api/tasks*`, `/api/projects/<id>/columns`.
Access: admins and managers manage everything; L4 team leads can create boards and tasks; others view only.

### 9a. Project list and header
| # | Functionality | Detail |
|---|---|---|
| 9.1 | List | Name, Code, Client, Status, Number of contributors, Start date, End date. Sort, search, Active/Inactive filter, paging |
| 9.2 | Create project ("ADD NEW") | Project ID (blank = auto-generated, e.g. VTAB001, next free number), name, client (from Clients), manager (from managers), estimation cost, currency (INR / USD), status (Active, Inactive, Cancelled, Completed), start date, end date, description |
| 9.3 | Create rules | Project ID and name are required; duplicate typed ID refused (409); an auto ID that clashes is moved to the next free number |
| 9.4 | Date rule | "End date cannot be before Start date" (also when editing). Past start dates are allowed on a project; nothing forces an end date |
| 9.5 | Edit project | "EDIT" on the Details tab: all of the above; saved with "Project details updated successfully" |
| 9.6 | Delete project | "Delete this project?" |
| 9.7 | Bulk upload | CSV with columns name, code/id, client, status, start, end, contributors; preview of first 5 rows; per-row errors; "Uploaded N projects, M skipped" |
| 9.8 | Bulk delete | Delete many by project ID list |
| 9.9 | Status meaning | Cancelled and Completed projects hide their tasks from everyone's My Tasks; an Inactive project keeps tasks visible but flags the status; a deleted project removes its tasks from My Tasks |

### 9b. Contributors tab
| # | Functionality | Detail |
|---|---|---|
| 9.10 | Add contributor | Choose an employee, billing type (Billable / Non-billable), assigned date. A record ID REC### is generated |
| 9.11 | Duplicate rule | The same employee cannot be added twice to one project |
| 9.12 | Edit / remove contributor | Change employee, billing type, assigned date; delete with confirmation |
| 9.13 | Counter | The "number of contributors" on the project is recounted after each add or delete |
| 9.14 | Effect on My Tasks | Only contributors can be chosen as the assignee of a task; tasks assigned to a person show up on that person's My Tasks page |
| 9.15 | Effect on timesheet | The contributor's billing type decides whether time logged on that project is billable |
| 9.16 | Per-employee project list | `/employees/<id>/projects` gives the projects and tasks of one person (used by the intern detail page) |
| 9.17 | Not enforced | Removing a contributor does not reassign or close their open tasks; no maximum contributors; no check that the person is Active |

### 9c. Versions (boards), dates and tasks (the workspace)
| # | Functionality | Detail |
|---|---|---|
| 9.20 | Three-pane workspace | Projects (Active / Inactive filter), then Dates, then Versions and tasks |
| 9.21 | Version (board) | "Version name", description, colour, update date. Duplicate version name in the same project refused. Edit and delete (with confirmation). Shows number of tasks and members |
| 9.22 | Date grouping | Versions are grouped by their date; "+N new" shows tasks assigned that day; "Unscheduled" group; "Today" tag |
| 9.23 | Task creation | Title, description, type (Task or Bug), priority (Low, Medium, High), version, assigned date, due date, due time, and one or more contributors |
| 9.24 | Task rules | Name required, at least one contributor required, due date cannot be before today, due date must be on or after start date, start date cannot be before today |
| 9.25 | Task IDs | TASK001 or BUG001 style, next number found by scanning existing IDs |
| 9.26 | Assignment format | Assignees are stored as "EMP001:Name, EMP002:Name" so one task can have several assignees |
| 9.27 | Four phase statuses | Phase Plan, Development, Testing, Deployment, each Open / In Progress / Pending / Done (needs a database migration to be saved) |
| 9.28 | Task status | New to In Progress to Completed (moved on the timer start, on the task row, or by dragging); statuses are the board columns |
| 9.29 | Task details page | Task information, edit, delete ("Delete this task?"; only project admins and managers can delete) |
| 9.30 | Edit task | Name, description, priority, status, assignees, assigned date, due date (past due date refused), due time, phases |
| 9.31 | Columns (kanban) | Older board view: add column, rename column (all tasks in it are renamed), delete column (refused if tasks still sit in it), drag a card between columns, background colour per column |
| 9.32 | Legacy views | The older Boards and CRM tabs are retired in favour of the workspace but the code remains |

## 10. Attendance (My Attendance and Team Attendance)

Screens: `#/attendance-my`, `#/attendance-team` (pages/attendance.js), live monitor `#/attendance-monitor` (settings area). Team view is open to admins, managers and team leads (L4); everyone else gets "Access Denied, Go to My Attendance".

### 10a. Check in and check out
| # | Functionality | Detail |
|---|---|---|
| 10.1 | Check in | Server time is the truth. A person can check in and out several times a day; the day's total is the sum of sessions. First In of the day is preserved when resuming |
| 10.2 | Check out | Closes the session, stops running task timers and punches their time into the timesheet, recalculates the day status |
| 10.3 | Status of the day | From total worked seconds against the person's shift: Half Day (HL) at 50% of shift, Present (P) at shift minus tolerance (e.g. 09:00-18:00 with 15 min tolerance gives HL at 4.5 h and P at 8 h 45 min), otherwise Absent (A) |
| 10.4 | Late flag | First check-in later than shift start plus grace minutes shows a "Late entry" clock icon (independent of P/A/HL) |
| 10.5 | Overtime check-in | If resuming would already be past expected checkout (shift plus owed permission-compensation hours), the user must confirm it is intended overtime; such sessions are marked overtime |
| 10.6 | Expected checkout auto-pause | A scheduler force-checks-out a person once worked time reaches shift duration plus owed compensation hours (not for overtime sessions); no auto-resume |
| 10.7 | Midnight auto-checkout | At local midnight any session left open is closed at the end of that day |
| 10.8 | Stale session self-heal | Open sessions from earlier days are closed when found |
| 10.9 | Force logout | When an admin force-logs a person out, their attendance session is checked out |
| 10.10 | Absent marking | A scheduler creates Absent records for people with no attendance on the previous working day (skipped on weekends) |
| 10.11 | Face verification | Check-in sessions can carry a face-auth verification (see section 20) |
| 10.12 | Live updates | Socket events refresh attendance screens when status changes |

### 10b. My Attendance screen
| # | Functionality | Detail |
|---|---|---|
| 10.20 | Month calendar | Each day shows a code: P Present, A Absent, HL Half day, CL Casual leave, SL Sick leave, CO Comp off, INL Indian national holiday, weekly day off |
| 10.21 | Summary | Present days, absent, half days, late count, leave days for the month |
| 10.22 | Current day login details | Date, first in, last out, total in-time |
| 10.23 | Week / Month login details | Switch week or month view; Refresh |
| 10.24 | Pending leave overlay | Days with a pending leave are shown as pending with a tooltip |
| 10.25 | Holidays this month | List under the calendar |
| 10.26 | Manual marker | Days edited by an admin show "Manually edited by admin" |
| 10.27 | Submit Attendance | Employee submits the month ("Are you sure you want to submit your attendance for <month>?") and it goes to the Inbox. A month can be submitted once ("Attendance report already submitted for this month") |
| 10.28 | After decision | Approved or rejected by an admin; the employee is emailed with the reason |

### 10c. Team Attendance screen
| # | Functionality | Detail |
|---|---|---|
| 10.30 | Team grid | Employees by rows, days by columns, same codes; Present / Absent / Late totals |
| 10.31 | Edit status | Admins and permitted roles can click a day and set the status (Full day P, Half day, Absent, leave codes) with "Edit status"; saved as a manual marker. Message "Failed to update attendance" on failure |
| 10.32 | Reload from database | Reset a manually edited day back to the calculated value |
| 10.33 | Export CSV | Monthly attendance export |
| 10.34 | Export Payroll | Working days and paid days per employee. Present, paid leave, national holidays and comp-off count; unpaid leave (LOP) does not; half day counts 0.5. Blocked if shift settings cannot be loaded ("Payroll export blocked") |
| 10.35 | Work week | Mon-Sat or Mon-Fri per employee from shift settings; Sunday is always off |

### 10d. Live Check-In Monitor (admin)
| # | Functionality | Detail |
|---|---|---|
| 10.40 | Table | Checked in now and not checked in: employee ID, name, assigned shift, checked in at, expected checkout, status (Checked In / Checked Out / not yet) |
| 10.41 | Refresh | Every 30 seconds; counts of checked in versus total |
| 10.42 | Access | Needs the `view_admin_dashboard` function or `attendance_monitor` application permission |
| 10.43 | Overtime insight | `/admin/overtime-insight/yesterday`: who worked past their shift and by how much |

## 11. Holidays

Screen: `#/attendance-holidays`. API: `/api/holidays*`.

| # | Functionality | Detail |
|---|---|---|
| 11.1 | List | Date and holiday name, sorted by date; everyone can view |
| 11.2 | Add holiday | "ADD HOLIDAY": date and name, both required, name up to 100 characters |
| 11.3 | Edit / delete | Edit in place; delete with confirmation. Only admins can change holidays ("Only admin can modify holidays") |
| 11.4 | Effect | Holidays are shown on attendance calendars as INL, count as paid days in payroll export, and are excluded from working days. The midnight absent-marking job does not look at holidays (it skips weekends only) |
| 11.5 | Not enforced | No duplicate-date check in the screen, no optional or restricted holiday type, no region or per-employee holiday |

## 12. Leave tracker (My Leaves, Team Leaves)

Screens: `#/leave-tracker`, `#/leave-my`, `#/leave-team` (pages/leaveTracker.js). Approvals happen in the Inbox (section 4). API: `/api/apply-leave`, `/api/leaves/*`, `/api/leave-balance*`.

### 12a. My Leaves
| # | Functionality | Detail |
|---|---|---|
| 12.1 | Balance cards | Casual Leave, Sick Leave, Comp Off, Total, Actual Total, with "Live sync" |
| 12.2 | Leave history | Leave ID, type, start, end, days, duration (Full / Half), paid or unpaid, status, rejection reason; newest first; paging |
| 12.3 | Apply leave | Leave type (Casual, Sick, Comp Off), start and end date, Day Duration (Full day or Half day 0.5), compensation type (Paid, Compensatory Off, Unpaid), reason |
| 12.4 | Half day | Must be a single date; end date is set to the start date |
| 12.5 | Day counting | Sundays are never charged. Saturdays are charged. Public holidays are not excluded. A range that has only Sundays is refused ("No leave will be deducted") |
| 12.6 | Balance check in the screen | "Insufficient <type> balance. Available X, Requested Y. Please choose Unpaid or adjust dates" and the same for Comp Off |
| 12.7 | Paid split | If a paid request is longer than the balance, the server creates two records: a paid part (up to the balance) and an unpaid part for the remaining days, in consecutive date ranges |
| 12.8 | Balance is deducted at apply time | Paid Casual/Sick days are subtracted when the request is created (not when approved) |
| 12.9 | Status | Starts as Pending (an admin applying for others can pass another status). Pending, Approved, Rejected, Cancelled |
| 12.10 | Cancel | Only a Pending leave can be cancelled by the employee ("Cancel this leave request"); the paid balance is restored |
| 12.11 | Update | Only a Pending leave can be edited (leave type, start and end date, total days, paid or unpaid) |
| 12.12 | Reject | Reason entered by approver; balance is restored for paid leave |
| 12.13 | Approve | Optional comment; employee is emailed. Approval does not touch the balance (already deducted) |
| 12.14 | Notifications | Applying emails all L2 and L3 admins and managers; decisions email the employee |
| 12.15 | Apply for others | "APPLY FOR OTHERS": admins only, choose an employee; "Only admins can apply leave for other employees" |
| 12.16 | Not found in the code | No check for overlapping leave dates, no check for a leave on a holiday, no notice period, no limit on consecutive days, no approval rule tied to the reporting manager (any L2/L3 can decide), no automatic escalation of unanswered requests |

### 12b. Team Leaves
| # | Functionality | Detail |
|---|---|---|
| 12.20 | Team member leave history | Employee, start date, end date filters, Clear Filters; table of the team's leaves |
| 12.21 | Team balances | Searchable employee dropdown with each person's balances |
| 12.22 | On leave today / upcoming | `/leaves/on-leave-today`, `/leaves/upcoming`, `/leaves/pending` feed the dashboard and badges |
| 12.23 | Who sees whom | The page lists teammates from the same department; the main admin (EMP001) and admins see everyone. It does not use the reporting hierarchy from Team Management |

### 12c. Leave balances and yearly reset
| # | Functionality | Detail |
|---|---|---|
| 12.30 | Balance record per employee | CL, SL, Comp Off, Total, Actual Total, allocation type, created automatically with the employee |
| 12.31 | Annual reset | Every 1 July, 00:00 IST the balances are reset to the allocation of each employee's type (Type 1: 6+6, Type 2: 4+4, Type 3: 3+3). If the server was off, the reset is caught up at the next start. Admin endpoints `/admin/leave-reset-status` and `/admin/leave-reset-now` show or run it. There is no carry-forward |
| 12.32 | Allocation sync | `/sync-leave-allocations` and `/backfill-leave-balances` repair missing balances |
| 12.33 | Per-employee allocation | An admin can change one employee's allocation (see Leave Settings, section 17) |

## 13. Comp-off

Screen: `#/compoff`. API: `/api/comp-off*`.

| # | Functionality | Detail |
|---|---|---|
| 13.1 | Request comp-off (earned) | "REQUEST COMP OFF": date worked, reason (at least 20 characters), days (default 1) |
| 13.2 | My requests | Date worked, reason, status, applied date |
| 13.3 | Approve | Admin approves in the Inbox; the employee's comp-off balance is credited (once; a credited flag prevents double credit) |
| 13.4 | Reject | Reason is stored; employee emailed |
| 13.5 | Using comp-off | Applying leave of type Comp Off consumes the balance (a request using it does not credit on approval) |
| 13.6 | Balance table | "Compensatory Off Balance": employee, ID, available days. Only L3 can edit a balance ("Only L3 users can edit comp off balance"), must be a non-negative number |
| 13.7 | Not found in the code | No check that the date worked was really a weekend or holiday or that the person was checked in that day; no expiry of unused comp-off; no cap |

## 14. Permissions (short hours-based absence)

Screen: `#/permission`. API: `/api/permissions*`.

| # | Functionality | Detail |
|---|---|---|
| 14.1 | Request permission | Date (today only, "Cannot apply permission for a past date"), start time, end time (must be after start), reason |
| 14.2 | Compensation choice | Don't compensate, Compensate today, Compensate this week (pick a makeup day that is not in the past, not Sunday, inside the current work week) |
| 14.3 | Owed hours | Equal to the permission's length; stored as compensation hours when a compensation option is chosen |
| 14.4 | Auto-pause | When the start time arrives (scheduler tick) the employee's active attendance session is checked out automatically, whatever the approval status. No auto-resume; the person checks in again themselves |
| 14.5 | Approval is audit only | Pending / Approved / Rejected does not change the pause (approver is told in the prompt) |
| 14.6 | Compensation fulfilment | A scheduler checks the makeup day: when hours worked reach shift plus owed hours the permission is marked compensated and the original day's attendance is upgraded to Present. Otherwise it stays on the "compensation due" list |
| 14.7 | Expected checkout | Owed hours extend the expected checkout of the makeup day (see 10.6) |
| 14.8 | Apply for others | Admins can log a permission for another employee, including a start earlier today; the pause happens immediately; marked "Applied By Admin" |
| 14.9 | Lists | My Permission Requests (date, time, reason, status, compensation); admin list in the Inbox; `/permissions/compensation-due`; `/permissions/active/<id>` |
| 14.10 | Email | Admin is emailed when a request is created |
| 14.11 | Not found in the code | No limit on permissions per month or per week, no duration cap, no overlap check with leave |

## 15. Assets

Screen: `#/assets`. API: `/assets` (GET, POST), `/assets/update/<id>`, `/assets/delete/<id>`. Only admins can add, edit or delete ("Only admin can modify assets").

| # | Functionality | Detail |
|---|---|---|
| 15.1 | List | Asset ID, name, serial number, category, client, assigned to, employee ID, assigned on, location, status, actions |
| 15.2 | Add asset | Basic information (name, serial number, category: Laptop, Monitor, Charger, Keyboard, Headset, Accessory) and assignment information (assigned to, employee ID, assigned on, location, client) |
| 15.3 | Asset ID | Suggested per category (category prefix plus next number from the existing count) |
| 15.4 | Status | In Use, Not Use, Repair |
| 15.5 | Edit and delete | Update by asset ID; delete with confirmation |
| 15.6 | Server rules | Asset ID, "Assigned To" and Employee ID are required; a duplicate asset ID gives 409 |
| 15.8 | Not found in the code | No handover or return flow when an employee leaves, no warranty or purchase date, no history of who held an asset, no reminder |

## 16. Settings landing

Screen: `#/settings` (components/settingsLayout.js). A side menu with six pages, each shown only if the person's role has that application key: Leave Settings, Shift Settings, Attendance Monitor, Login Settings, FaceAuth Settings, Role Settings. (Admin Dashboard and its FaceAuth tab are covered in 21 and 20.)

## 17. Leave Settings

Screen: `#/leave-settings`. API: `/api/leave-allocation-types*`, `/api/employee-leave-allocation*`.

| # | Functionality | Detail |
|---|---|---|
| 17.1 | Leave allocation types | Table: allocation type, experience (years), Casual Leave, Sick Leave, total quota. Built-in Type 1 (6+6), Type 2 (4+4), Type 3 (3+3) |
| 17.2 | Add / edit type | "Add Leave Type" with a name; duplicate names refused ("An allocation type with this name already exists"); edit quotas |
| 17.3 | Employee leave allocations | Table of every employee: ID, name, date of joining, experience, allocation type; "Edit leave allocation" changes one employee's allocation type |
| 17.4 | Access | Needs `leave_settings` / `manage_leave_settings` |

## 18. Shift Settings

Screen: `#/shift-settings`. API: `/api/shift-settings`, `/api/shift-presets*`.

| # | Functionality | Detail |
|---|---|---|
| 18.1 | Shift presets | Name, shift start, shift end, work week (Mon-Fri or Mon-Sat), late grace, tolerance, duration. Add, edit, delete (confirmation) |
| 18.2 | Rules | Preset name required; start and end required; a work week must be chosen; shift must be at least 2 hours ("Shift timing should be minimum 2 hours"); late grace is fixed at 15 minutes (anything else is refused) |
| 18.3 | Tolerance (Present) | Minutes below full shift that still count as Present (default 15); must keep Present above the half-day line |
| 18.4 | Employee shift settings | Table: employee, assigned shift, shift duration. "Edit shift timing" or "Assign Shift Preset" per person |
| 18.5 | Effect | Shift decides Present/Half Day thresholds, late flag, expected checkout, work week for payroll and permission makeup days, and the monitor's "assigned shift" |
| 18.6 | Default | Anyone without a setting uses 09:00-18:00, 15 min tolerance, Mon-Sat |

## 19. Login Settings

Screen: `#/login-settings`. API: `/api/login-accounts*`, `/api/login-activity`, `/api/auth-events`, `/api/auth/*`.

| # | Functionality | Detail |
|---|---|---|
| 19.1 | Login accounts | Username (email), employee name, access level (L1 User, L2 Manager, L3 Admin, L4 Team Lead), last login, status (Active, Locked, Inactive), login attempts |
| 19.2 | Add / edit / delete account | "ADD LOGIN ACCOUNT" (username required, defaults to L1 and Active, password set to the default temp password, hashed); edit access level, status; delete with confirmation |
| 19.3 | Lockout | Three wrong passwords lock the account (status Locked) and email the admin address; locked accounts are refused (also for SSO). Unlocking is done here by editing the status; attempts can be reset (`/reset-attempts`) |
| 19.4 | Login activity | Employee, date, check-in time, check-out time, presence, check-in and check-out location; "Edit login activity" |
| 19.5 | Currently logged-in users | List with ACTIVE badges |
| 19.6 | Force logout one user | Confirm; also checks out their open attendance timer |
| 19.7 | Force logout all users | Confirm; also checks out everyone with an open attendance timer |
| 19.8 | Auth session log | Name, event, time, reason (login, logout, forced logout, session end) |
| 19.9 | Session policy | `/auth/session-policy` holds the global and per-user force-logout times that every client checks |
| 19.10 | Sign-in methods | Username and password, SSO from the Vtab portal (`/auth/vtab-sso`), face-verified sign-in (`/auth/face-verified`) |
| 19.11 | Password reset | Forgot password by email, reset password, reset attempts |
| 19.12 | Not found in the code | No password expiry, no password complexity check, no "inactive for N days" disable, no alert on logins from a new place |

## 20. FaceAuth Settings and FaceAuth Admin

Screens: `#/faceauth-settings`, the FaceAuth tab of `#/admin-dashboard?tab=faceauth`, and `#/faceauth-reverify`. API: `/api/faceauth-settings*`, `/api/faceauth/admin-sso-token`, `/api/auth/faceauth-reverify-token`.

| # | Functionality | Detail |
|---|---|---|
| 20.1 | Per-employee switch | Table: employee, Face Auth status, Enable/Disable; filter All Users / Enabled Only / Disabled Only; message "Face verification enabled/disabled" |
| 20.2 | Who is affected | Only people with the switch on must verify their face |
| 20.3 | Two-hour re-verification | A verified person must re-verify every 2 hours. States: verified, due soon (15 minutes before), overdue, missed (30 minutes after). A blocking overlay stops the app until verified; "missed" auto-hides after 15 minutes; tab title flashes |
| 20.4 | Re-verify flow | `#/faceauth-reverify` ("Redirecting to Face Verification...") sends the person to the biometrics site with a short-lived token, then back |
| 20.5 | Server-side alerts | A scheduler checks people with an open attendance session using the stored last-verified time and pushes due-soon, overdue, missed alerts to the external Monitoring Tool so a desktop notification shows even if the tab is closed. Each state change is alerted once |
| 20.6 | FaceAuth Admin | Inside the Admin Dashboard, a "FaceAuth" tab embeds the external biometrics admin dashboard (camera and microphone allowed). OfficeHub creates a short-lived admin token for it; only admins or people with the `faceauth_admin` permission get one |
| 20.7 | Stored data | Last verified time and verification details per employee (extra columns on the login table) |
| 20.8 | Not found in OfficeHub | Enrolling or deleting faces, face match scores and failed-match history live in the external biometrics tool, not in this code |

## 21. Role Settings, Admin Dashboard and backup

Screens: `#/role-settings`, `#/admin-dashboard`. API: `/api/role-permissions*`, `/api/custom-roles*`, `/api/admin/*`.

### 21a. Role Settings
| # | Functionality | Detail |
|---|---|---|
| 21.1 | Four built-in roles | User (L1), Manager (L2), Team Lead (L4), Admin (L3) |
| 21.2 | Permission switches | Per role, each application on or off, grouped: Core Applications, Employee Directory, Time and Projects, Attendance and Leaves, System and Settings (including FaceAuth Admin, Attendance Monitor, Role Settings) plus function keys such as view admin dashboard, manage team hierarchy, inbox action mode |
| 21.3 | Rules | Admin permissions cannot be changed; each switch saves at once ("Permission updated successfully") |
| 21.4 | Custom roles | "New Role": name, creates a role you can switch on and off; delete a custom role (confirmation) |
| 21.5 | Restore defaults | "Restore Defaults" re-seeds the built-in permissions (confirmation) |
| 21.6 | Defaults | L3: everything. L2: employees, interns, inbox, time tracker, projects, attendance and leave (team), comp-off, permission, assets, team hierarchy. L4: like L2 without interns, inbox, clients, settings. L1: personal pages only |
| 21.7 | Effect | Menu items, page access (router guard "Access Denied") and button visibility all read from these switches |

### 21b. Admin Dashboard (L3)
| # | Functionality | Detail |
|---|---|---|
| 21.10 | Today's overview | Who is checked in, check-in and check-out time, status, with a donut chart |
| 21.11 | Live work | Active tasks across the organisation: employee, project, task and status, with running timers |
| 21.12 | Leaves snapshot | Who is on leave today or soon (type, dates) |
| 21.13 | Yesterday's overtime | Overtime hours and tasks worked on |
| 21.14 | Timesheet submissions monitor | Weekly timesheet status for everyone |
| 21.15 | Permission compensation due | Employee, hours due, makeup day |
| 21.16 | Export WSR report | Weekly status report for a date range |
| 21.17 | Backup schedule | Frequency (daily, weekly, fortnightly, monthly, quarterly) and day of month; Save Schedule; "Run Now"; "Backup local" download; execution log with timestamp, details, OneDrive file. Changes apply without a restart |
| 21.18 | Backup and purge | Three-month backup zip uploaded to OneDrive, then old transactional rows (inbox, login activity, attendance, timesheet logs, comp-off requests, leave requests, session events) older than three months are deleted from the database |
| 21.19 | Auto backup check | The dashboard checks if a backup is due and runs it |
| 21.20 | Tabs | OfficeHub and FaceAuth |

## 22. Background jobs (run by the server on their own)

| # | Job | What it does | Source |
|---|---|---|---|
| 22.1 | Midnight auto-checkout | Closes any attendance session still open from a previous day | attendance_scheduler.py |
| 22.2 | Absent marking | Creates Absent records for people with no attendance the previous day (skips weekends only) | attendance_scheduler.py |
| 22.3 | Expected-checkout auto-pause | Checks out a person when worked time reaches shift plus owed compensation hours (not for overtime sessions) | expected_checkout_scheduler.py |
| 22.4 | Permission auto-pause | Checks out the person when a permission window starts; also runs the compensation fulfilment check | permission.py |
| 22.5 | Annual leave reset | 1 July 00:00 IST resets everyone's leave balances to their allocation; catches up at start-up if missed | leave_reset_scheduler.py |
| 22.6 | Overdue task notifier | Notifies assignees of overdue tasks | overdue_scheduler.py |
| 22.7 | Face-auth alerts | Pushes due-soon, overdue, missed alerts to the Monitoring Tool for people checked in | face_auth_alert_scheduler.py |
| 22.8 | Backup and purge | Backup zip to OneDrive on the saved schedule, then deletes data older than three months | backup_scheduler.py |
| 22.9 | Intern conversion | Not a scheduler: the intern-to-employee change happens only when someone saves intern phases or opens the intern page | unified_server.py, internDetail.js |

## 23. Emails and notifications the application sends today

| # | When | To whom |
|---|---|---|
| 23.1 | New employee created by upload or onboarding, or when asked | The employee: login credentials |
| 23.2 | Leave applied | All L2 and L3 admins and managers |
| 23.3 | Leave approved or rejected | The employee |
| 23.4 | Comp-off requested, approved, rejected | Admins on request; the employee on decision |
| 23.5 | Timesheet submitted, approved, rejected | Approvers on submit; the employee on decision |
| 23.6 | Attendance report submitted, approved, rejected | Approvers on submit; the employee on decision |
| 23.7 | Permission created | Admin |
| 23.8 | Account locked after 3 wrong passwords | The admin address |
| 23.9 | Overdue task | The assignee |
| 23.10 | Face-auth due soon, overdue, missed | The person (in the tab) and the Monitoring Tool (desktop) |
| 23.11 | Sidebar badge | Pending leaves, comp-off, timesheets and attendance reports for approvers |

## 24. How modules depend on each other

- Employee created: creates the login account and the leave balance; flag Intern puts the person in Interns.
- Contributor added to a project: allows that person to be assigned its tasks; the person sees them in My Tasks; billing type flows into timesheet logs.
- Project set to Completed or Cancelled, or deleted: its tasks disappear from My Tasks.
- Check-in: needed before a task timer can start. Check-out: stops timers and writes timesheet rows.
- Shift settings: change attendance status thresholds, late flag, expected checkout, payroll working days, permission makeup week.
- Permission: pauses attendance at start time; compensation extends the expected checkout on the makeup day and can upgrade the permission day to Present.
- Leave: paid days leave the balance when applied and come back on cancel or reject; Comp Off leave consumes comp-off balance; approved comp-off adds to it.
- Holidays: show on attendance calendars and count in payroll export; not used by leave day counting or absent marking.
- Role Settings: control every menu item, page and button.
- Force logout: also checks out the attendance session.
- Intern phase dates: when Post Probation has ended, the flag changes to Employee.

## 25. Things the code does not do (found while reading)

These are facts about the application today, collected so the next step (agent gaps) has a starting list. Each is marked "Not found in the code" in its section.

1. Employees: deleting an employee does not touch their login account, leave, attendance or open tasks.
2. Interns: nothing reminds, approves or records the stage changes or the final conversion; conversion is silent.
3. Team management: no check for loops, an employee without a manager, or manager overload; hierarchy is not used by approvals.
4. Inbox: no waiting-time signal, reminder or escalation for requests nobody has answered.
5. Projects: end date is optional and nothing watches it; removing a contributor leaves their tasks open; tasks can be created with no due date.
6. Clients: deleting a client does not check projects that use it.
7. Time tracker: nobody is told about a missing timesheet (the admin monitor shows it only when opened), a very long timer, or time logged against a closed project.
8. Attendance: the absent-marking job looks at the previous day only, and its code does not mention holidays or leave (the calendar screens overlay leave separately). Nobody is told during the day that someone has not checked in.
9. Leave: no overlap check, no holiday check, no consecutive-days or notice rule, approval is not tied to the reporting manager, no escalation when pending.
10. Comp-off: no check that the date worked was a weekend or holiday; no expiry or cap.
11. Permissions: no monthly limit, no overlap with leave.
12. Assets: no return flow when someone leaves, no history.
13. Login: no password expiry, no complexity rule, no dormant account check.
14. Settings changes (roles, shifts, allocation types): no record of who changed what.

## 26. Not confirmed

- The exact database table that holds some settings (shift settings, role permissions) was not opened; the screens and APIs were.
- The AI assistant, Chat and Meet pages are outside this list.
- Whether the live system has Dataverse or Supabase as the active store for each module differs by code path; this list does not depend on it.
- Behaviour of the external FaceAuth biometrics site and the Monitoring Tool is outside this code.
- Some rules are enforced only in the browser (for example the past-date limits on tasks and the 20-character comp-off reason). A direct call to the API may not enforce them.
- Intern list and detail were read for the UI and the conversion rule; every intern field and salary calculation was not traced.
