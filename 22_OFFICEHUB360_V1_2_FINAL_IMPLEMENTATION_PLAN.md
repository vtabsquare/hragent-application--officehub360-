# 22 · OfficeHub360 Version 1.2 — Final Implementation Plan

> **Status:** Ready for implementation · **Base branch:** `main` (`5a4b595`) · **Date:** 22 Dec 2026
> **Previous reports:** `20_OFFICEHUB360_FIX_PLAN.md`, `21_OFFICEHUB360_FIX_CLOSURE_REPORT.md`
> **Live deployment:** `/var/www/hr-agent-officetool` (`http://168.144.65.178:8090`) · `systemd` `hr-agent-backend.service` (`--workers 1 --threads 6`)
> **Database prerequisite:** `sql/018_officehub360_enhancements.sql` is **already applied** in Supabase.

This document is the complete, final specification for **OfficeHub360 v1.2**. It merges Plan 22 with all confirmed manager and product requirements. Follow the execution order strictly so **no existing functionality, timer logic, timesheet approval, attendance calculation, or project workflow is broken**.

---

## 1. Scope Overview

| # | Item | Where Users See It | Feature Flag |
|---|---|---|---|
| **0** | Security fixes & foundations | Backend APIs (no UI disruption) | Always on |
| **1** | Remove **"Work item type"** field from task creation | Projects & Internal Works → **+ New Task** | — |
| **2 (A)** | Bulk add contributors & bulk assign tasks (**both Projects & Internal Works**) | Projects / Internal Works → **Contributors** | `BULK_ASSIGN` |
| **3** | Extract shared task timer module (refactor with zero behaviour change) | My Tasks (internal refactor) | — |
| **4 (B1)** | Internal Works **Recurring Tasks** (daily meetings: 11 AM, 3 PM, 6 PM; auto-start timer; agent +5/+10 min extend alert; keep running if ignored) | Internal Works (top panel) & My Tasks | `DAILY_MEETINGS` |
| **4 (B2)** | Internal Works **Day-to-Day Checklists** (no due date/time, no timer, hidden from My Tasks, daily tick refresh, agent alert if unchecked) | Internal Works only | `DAILY_CHECKLISTS` |
| **5 (C)** | **Tasks vs. Meetings** time differentiation (1) inside **My Timesheet** weekly view AND (2) new **Time Summary** page | My Timesheet + Time Tracker → **Time Summary** | `TIME_SUMMARY` |

---

## 2. Locked Product Decisions

| # | Decision | Rule |
|---|---|---|
| 1 | Who sees daily recurring meetings? | All **active** employees by default. Managers/admins can optionally limit a meeting to selected employees when creating/editing it. |
| 2 | Which days do recurring meetings & checklists appear? | **Monday–Saturday, skipping company holidays** by default. Each recurring meeting/checklist can configure its own active weekdays. |
| 3 | What counts as **"Meetings"** vs. **"Tasks"**? | **Only** time logged via the daily **Recurring Meetings** feature counts as **Meetings**. All regular project tasks and normal Internal Works categories (even ones named *"Python Meetings"* or *"Client Meetings"*) count as **Tasks**. |
| 4 | Bulk assign on a task that already has assignees | Default mode is **Keep and add** (keeps existing assignees and appends new ones). **Replace** is an explicit opt-in with a confirmation dialog showing the task count. |
| 5 | Who can bulk assign tasks? | **Team leads (L4), managers, and admins.** Adding contributors remains with **managers and admins** only. |
| 6 | Internal Works assignee rule | Keep the live rule in `backend/project_rules.py`: **Real-Time Projects** require active project contributors; **Internal Works** allow assigning **any active employee directly** (no prerequisite to add contributors first). Inactive employees remain blocked everywhere. |
| 7 | What is **"Total time worked"** in Tasks vs. Meetings? | Time recorded via **timers and timesheets** (`Tasks + Meetings = 100%`). Attendance check-in/out hours are **not** mixed in (they include breaks and untracked time). |
| 8 | What timezone defines "today" and scheduled times? | Always **India Standard Time (`Asia/Kolkata`)** on the server for daily rollovers, scheduled auto-starts, and end-of-day alerts. |
| 9 | Full-access admins (super admins) | Cannot start/stop meetings or receive personal timer/checklist prompts (consistent with `PERSONAL_PAGES` in `router.js`). |

---

## 3. Non-Negotiable Safety Rules (Do Not Break Existing Logic)

1. **Branch from `main` (`5a4b595`)** — e.g. `git checkout -b feature/officehub360-v1-2`.
2. **Additive SQL only:** `sql/019_officehub360_v1_2.sql` must be safe to re-run (`IF NOT EXISTS`, `ON CONFLICT DO NOTHING`), wrapped in `BEGIN; ... COMMIT;`, with **no `DROP TABLE`, `DROP COLUMN`, or `DELETE`**.
3. **Graceful degradation:** If `sql/019` hasn't been run yet, new screens must show a readable message (*"Needs the 019 database update"*) while the rest of the application keeps working normally.
4. **Feature flags:** Add `BULK_ASSIGN`, `DAILY_MEETINGS`, `DAILY_CHECKLISTS`, and `TIME_SUMMARY` to `features/featureFlags.js`. Turning any flag `false` hides that feature without deleting code or data.
5. **Single timer per person:** Never allow both a task timer and a meeting timer to run simultaneously for the same employee, so minutes are **never double-counted**.
6. **Hide internal system project `INT-MEETINGS`:** It stores meeting timesheet logs for reporting and must **never** appear as a visible category in the Internal Works sidebar (`categoryProjects('internal')` in `pages/projects.js`) or as a bar in **My Attendance** (`GET /api/my-projects/calendar` in `backend/projects_extra.py`).
7. **Do not touch Team Attendance, attendance calculation, holiday upload, leave balances, or existing timesheet approval flows.**
8. **Production server note:** The live droplet runs via `systemd` (`hr-agent-backend.service`) with `--workers 1 --threads 6` (not `deploy/ecosystem.config.cjs`). Do **not** increase gunicorn `--workers` above `1` because APScheduler jobs run in-process.

---

## 4. Detailed Implementation Specification

### Step 0 · Security Fixes & Foundations *(Do First)*

1. **Lock down `GET /api/time-tracker/logs`** (`backend/time_tracking.py:1779`)
   * Currently has **no authentication check** — anyone can call `?employee_id=ALL` without signing in.
   * Fix:
     * Call `who = callers.require_caller()`.
     * If `employee_id.upper() == "ALL"`: allow **admin** (all employees) or **manager** (filtered server-side to their own team + self); return `403` for regular employees and team leads.
     * If a specific `employee_id` is passed: enforce `callers.act_for(employee_id)`.
   * **Verify after change:** My Timesheet, My Team Timesheet, Home, and Admin Dashboard all still load cleanly for each role.

2. **Restrict task reassignment/renaming in `PATCH /api/tasks/<guid>`** (`backend/project_tasks.py:290`)
   * Currently inside the `signed_in` group in `security_guard.py`, allowing **any signed-in employee** to reassign or rename any task.
   * Fix:
     * If `"assigned_to"` (or `"task_name"`) is in the request body and changes the stored value, require `who["is_admin"] or who["is_manager"] or who.get("level") == roles.TEAM_LEAD` (otherwise return `403`).
     * Employees can **still** update `task_status` (and phase/own task progress) on tasks assigned to them.

3. **Add `security_guard.py` rules** (`backend/security_guard.py`, placed **above** the catch-all `manage` rule at line 74):
   ```python
   # Bulk task assignment (Feature A): team leads, managers, admins
   ("lead", {"POST"}, r"^/api/projects/<[^>]+>/tasks/assign$"),

   # Daily recurring meetings (Feature B1):
   # - starting/stopping own meeting is self-service
   ("self", {"POST"}, r"^/api/meetings/<[^>]+>/(start|stop|extend)$"),
   # - listing today's meetings/checklists is signed-in read (GET)
   # - creating/editing/pausing meetings requires manager or admin
   ("manage", {"POST", "PATCH"}, r"^/api/meetings(/|$)"),

   # Day-to-day checklists (Feature B2):
   # - ticking/unticking own checklist item is self-service
   ("self", {"POST"}, r"^/api/checklists/<[^>]+>/toggle$"),
   # - creating/editing/pausing checklist templates requires manager or admin
   ("manage", {"POST", "PATCH"}, r"^/api/checklists(/|$)"),
   ```

4. **Feature flags** (`features/featureFlags.js`):
   ```js
   export const FEATURES = {
     CLIENTS_SECTION: false,
     PROJECT_CATEGORIES: true,
     HOLIDAY_BULK_UPLOAD: true,
     CALENDAR_TASK_INDICATORS: true,
     BULK_ASSIGN: true,
     DAILY_MEETINGS: true,
     DAILY_CHECKLISTS: true,
     TIME_SUMMARY: true,
   };
   ```

**Done when:**
* Unauthenticated `GET /api/time-tracker/logs?employee_id=ALL` returns `401`.
* Regular employee calling `PATCH /api/tasks/<guid>` with `assigned_to` returns `403`, while updating status on their own task succeeds.

---

### Step 1 · Remove "Work item type" from Task Creation

* In `pages/projects.js` inside `openWorkspaceTaskForm` (around lines 5559–5560 and 5665):
  * Remove the `<select id="pw-task-type">` (`Task` / `Bug`) form field from the **New Task** modal UI.
  * Keep sending `task_type: "Task"` in the `POST` payload so the backend column and any downstream reports continue working unchanged.
* Do **not** drop `crc6f_tasktype` from the database or break existing `Bug` records.

**Done when:**
* Creating a new task in both **Projects** and **Internal Works** shows no **Work item type** field and still saves cleanly.

---

### Step 2 · Feature A — Bulk Add Contributors & Bulk Assign Tasks *(Projects + Internal Works)*

#### Backend
1. **`backend/project_contributors.py`** — New `POST /api/projects/<project_code>/contributors/bulk`
   * Auth: `manage` group (managers & admins only).
   * Payload: `{ "employees": ["EMP001", "EMP002"], "billingType": "Billable|Non-billable", "assignedDate": "YYYY-MM-DD" }`.
   * Rules:
     * Validate each employee via `employee_scope.is_inactive(eid)` — skip/reject inactive employees with reason.
     * Skip employees already in `crc6f_hr_projectcontributorses` for this project (idempotent — no duplicates).
     * Return per-employee result: `{ "success": true, "added": [...], "skipped": [...], "errors": [...] }`.

2. **`backend/project_tasks.py`** — New `POST /api/projects/<project_code>/tasks/assign`
   * Auth: `lead` group (team leads, managers, admins).
   * Payload: `{ "task_guids": [...], "employee_ids": [...], "mode": "add" | "replace" }`.
   * Limit: **200 tasks per request** (frontend batches larger selections automatically).
   * Rules:
     * Load the project's tasks and contributors **once** (avoid N+1 queries).
     * Verify every `task_guid` belongs to `<project_code>`.
     * **Always merge against the `crc6f_assignedto` currently stored in the DB**, not what the browser loaded earlier.
     * Run `project_rules.check_assignees(project_code, next_assigned_to, previous=current_assigned_to)`:
       * Rejects inactive employees everywhere.
       * For **Real-Time Projects**, requires active contributors of the project.
       * For **Internal Works**, allows assigning **any active employee directly**.
     * Return per-task results: `{ "success": true, "updated": [...], "skipped": [...], "errors": [...] }` so partial failures are clearly surfaced while valid updates succeed.

#### Frontend (`pages/projects.js` + new `features/bulkAssign.js`)
1. **Bulk Add Contributors modal:**
   * Searchable employee checklist with checkboxes.
   * Already-added contributors appear disabled with an *"Added"* pill.
   * Single shared **Billing Type** and **Assigned Date** control.
   * Hide the **Add Contributors** button from roles that cannot manage contributors (currently everyone sees it and gets an error).
   * After saving, show a summary toast + **"Assign tasks now"** button.
2. **Bulk Assign Tasks modal** *(opened from header button above Contributors list, or **Assign** button on a contributor row which pre-ticks that person)*:
   * **Assign to:** multi-select chips/checkboxes of eligible people (contributors for Real-Time Projects; any active employee for Internal Works).
   * **Existing assignees:** radio buttons — **`Keep and add`** *(default)* | **`Replace`** *(shows confirmation prompt with exact task count)*.
   * **Filter bar:** `Show: [All open | Unassigned only | Completed]`, `Version` (for Real-Time Projects), `Search`.
   * **Select all shown** checkbox selects **only** tasks matching the current filter. Completed tasks are hidden by default so they are never overwritten by accident.
   * Action button shows exact count: **`Assign N tasks`**.
   * After saving, displays a clear list of any skipped/failed tasks and why.
   * Works identically on **Projects** (`#/time-projects`) and **Internal Works** (`#/time-internal-works`).

**Done when:**
* Multiple contributors added in one save; repeating creates zero duplicates.
* **Select all** assigns shown tasks to Asha; adding Ravi to one task leaves Asha on it and leaves all other tasks untouched.
* Tasks immediately appear in each person's **My Tasks** and **My Attendance**.
* Team lead can bulk assign; regular employee gets `403` even via direct API call.

---

### Step 3 · Extract Shared Task Timer (`features/taskTimer.js`)

* Currently, task timer logic lives tightly inside `pages/shared.js` (My Tasks).
* Extract start/pause/stop/state/resume helpers into **`features/taskTimer.js`** with **zero behaviour change**.
* Write focused unit tests **before/with** the move so My Tasks continues behaving identically.
* This allows both **My Tasks** and **Internal Works** (and the **Time Tracker Agent** extend alert) to safely pause/resume task timers when a meeting starts/stops.

**Done when:**
* My Tasks timer start, pause, stop, refresh-persistence, and checkout behaviour remain 100% identical.

---

### Step 4 · Feature B — Internal Works Category Types (Recurring Tasks & Day-to-Day Checklists)

#### Category Creation Chooser (Internal Works → `+ New`)
When creating a new category inside **Internal Works** (`#/time-internal-works`), add a **Category Type** choice:
1. **`Standard internal tasks`** *(existing behaviour — one-off tasks like today)*
2. **`Recurring tasks (daily meetings)`** *(auto-start timer + extend alert + real duration logging)*
3. **`Day-to-day checklist`** *(daily tick-mark list, no due date/time, no timer, hidden from My Tasks)*

Store this in `crc6f_hr_projectheaders.crc6f_internalmode` (`'standard' | 'recurring' | 'checklist'`, default `'standard'`). Existing internal categories remain `'standard'` with zero breaking changes.

---

#### B1 · Recurring Tasks (Daily Meetings)

> **Critical Design Choice:** Recurring meetings are **NOT** inserted into `crc6f_hr_taskdetailses`.
> Putting 3 tasks/day into the task table creates ~900 rows/year, triggers false overdue emails/badges, and breaks if a midnight cron is missed. Keeping meetings in dedicated tables (`crc6f_meetings`, `crc6f_meeting_days`, `crc6f_meeting_sessions`) guarantees **zero overdue bugs and zero clutter**.

**Backend (`backend/meetings.py` + `backend/time_tracking.py`)**
* **Lazy daily refresh (no brittle midnight cron):**
  * On `GET /api/meetings?date=YYYY-MM-DD`, the backend uses IST (`Asia/Kolkata`) for "today".
  * For every active meeting matching that weekday (and not a company holiday if `skip_holidays = true`), it ensures a row exists in `crc6f_meeting_days` using `UNIQUE (meeting_id, meeting_date)`.
  * The daily record **copies** `name`, `start_time`, and `planned_minutes` from the template so future edits (e.g., moving `11:00 AM` to `11:30 AM`) **never rewrite past days**.
  * Default seeded meetings (editable/pausable in Manage UI):
    * `MTG001`: `11:00 AM meeting` · `11:00` · `30` min
    * `MTG002`: `3:00 PM meeting` · `15:00` · `30` min
    * `MTG003`: `6:00 PM meeting` · `18:00` · `30` min
* **Endpoints:**
  * `GET /api/meetings?date=YYYY-MM-DD` — lists that day's meetings for the signed-in user + their active/completed session totals for that date.
  * `POST /api/meetings` — manager/admin creates a recurring meeting (`name`, `project_id`, `start_time`, `planned_minutes`, `weekdays`, `skip_holidays`, `attendees[]`, `auto_start`).
  * `PATCH /api/meetings/<id>` — manager/admin edits, pauses (`is_active: false`), or resumes (`is_active: true`). **No delete** — pausing preserves history.
  * `POST /api/meetings/<day_id>/start` — starts a session for `who["employee_id"]` (from token only; never request body):
    * Rejects super admins and employees who are not checked in.
    * **If a task timer is running for this user:** stops & saves the task timer first, returning `paused_task` so the UI can offer **"Resume *task name*"** after the meeting ends.
    * Creates a row in `crc6f_meeting_sessions` with `started_at = now()`, `planned_end_at = now() + planned_minutes`.
    * Enforced by partial unique index `uq_meeting_running` (`WHERE ended_at IS NULL`).
  * `POST /api/meetings/<session_id>/extend` — body `{ "minutes": 5 | 10 }`:
    * Adds `minutes` to `planned_end_at` and resets the extend prompt marker for that session.
  * `POST /api/meetings/<session_id>/stop` — sets `ended_at = now()` and writes a **Non-billable** timesheet entry into `crc6f_hr_timesheetlogs` with:
    * `crc6f_entrykind = 'meeting'`
    * `crc6f_meetingid = meeting_id`
    * `crc6f_projectid = 'INT-MEETINGS'` (hidden internal project)
    * `crc6f_hoursworked = actual_elapsed_hours` (up to 4 decimals via `NUMERIC(8,4)`)
    * Sets `timesheet_saved = TRUE` (if the write fails, leaves `FALSE` so it can be retried safely without losing time).
* **Auto-start timer at scheduled time (11:00 AM, 3:00 PM, 6:00 PM):**
  * Add an **idempotent client + server-checked trigger** (using `auto_started_at` on `crc6f_meeting_sessions` so a meeting never auto-starts twice on the same day or across multiple open tabs):
    * When an active, **checked-in** employee is within the scheduled start window (e.g. `start_time` to `start_time + 5 min` IST) and the meeting has `auto_start = true` and no session has been started for them today, the backend/poller automatically starts the meeting timer (pausing any running task timer first) and pushes a live notification/banner so the running timer appears immediately in **My Tasks** and **Internal Works**.
    * If the employee is **not checked in** at that time, it does **not** auto-start (they can still click **Start** manually after checking in).
* **Time Tracker Agent extend alert (5 min before planned end):**
  * When a running meeting reaches **`planned_end_at - 5 min`** (e.g. **25th minute** of a **30-minute** meeting) and the user hasn't been prompted for this cycle:
    * The **Time Tracker Agent** triggers an interactive alert/card asking:
      *"Your 11:00 AM meeting ends in 5 minutes. Extend it?"*
      Buttons: **`+5 min`** | **`+10 min`** | **`Stop now`** | **`Dismiss`**
    * **If `+5 min` or `+10 min` is clicked:** calls `POST /api/meetings/<session_id>/extend` and reschedules the next alert 5 min before the new `planned_end_at`.
    * **If ignored or dismissed:** **DO NOT stop the timer.** The meeting **keeps running** after 30 min and records the exact real elapsed time when the user eventually clicks **Stop** or checks out.
* **Checkout integration (`backend/time_tracking.py`):**
  * Refactor the timesheet-write logic out of `create_task_log` into a shared helper so tasks and meetings share one exact code path.
  * `start_timer` (task start) must stop & save any running meeting first.
  * `stop_active_task_entries_for_user` must also stop & save any running meeting (manual checkout and midnight auto-checkout already call this).
  * Always set billing type explicitly to **`Non-billable`** for meeting logs.

**Frontend (`features/dailyMeetings.js` + CSS + hooks in `pages/projects.js`, `pages/shared.js`, `features/homeL1.js`, `features/supervisorCompanion.js`)**
* Shown as a clean top panel inside **Internal Works** (`#/time-internal-works`) and as a compact widget on **My Tasks** (`#/time-my-tasks`).
* Displays each slot (`11:00 AM`, `3:00 PM`, `6:00 PM`), planned duration, live elapsed timer (`00:07:12 running`), today's accumulated minutes (`✓ 18 min today`), **`Start` / `Stop`**, **`+5m` / `+10m`** extend controls when running, and **`‹ Previous day`** (read-only history).
* Multiple starts on the same day accumulate cleanly.
* After stopping a meeting that paused a task, shows a one-click **`Resume <task name>`** toast/button.
* **`Manage meetings`** modal (managers/admins only): add, edit time/duration/days/auto-start/attendees, pause/resume.
* Update `features/homeL1.js` and `features/supervisorCompanion.js` to recognise an active meeting timer alongside active task timers.

---

#### B2 · Day-to-Day Checklists (Internal Works Only)

* Created inside **Internal Works** categories configured as **`Day-to-day checklist`**.
* **Rules:**
  * **No due date**, **no due time**, **no timer**.
  * **Never appears in My Tasks** (`#/time-my-tasks`) or **My Attendance** overdue marks.
  * Simple tick-mark completion (`☐` → `☑`).
  * **Automatic daily refresh:** each new IST day presents the same active checklist items unchecked, while previous days' completion records stay untouched in history (`crc6f_checklist_completions`).
  * **Previous day** selector lets managers/employees inspect past days read-only.
* **Backend (`backend/checklists.py`):**
  * `GET /api/checklists?project_id=&date=YYYY-MM-DD` — returns checklist items for the category + today's/date's completion state for the signed-in employee (managers/admins can inspect team status).
  * `POST /api/checklists` — manager/admin adds a checklist item (`project_id`, `title`, `weekdays`, `skip_holidays`, `assignees[]`, `reminder_time`).
  * `PATCH /api/checklists/<id>` — edit / pause / resume item (no delete — preserves history).
  * `POST /api/checklists/<id>/toggle` — ticks/unticks item for `who["employee_id"]` on today's IST date (`done: true | false`, recording `completed_at`).
* **Time Tracker Agent unchecked-checklist alert:**
  * Lightweight scheduler check (or check before checkout / at configured `reminder_time`, e.g., **5:30 PM IST** on active weekdays):
    * For each checked-in employee with active checklist items still unticked today, the **Time Tracker Agent** emits a single daily alert/notification listing the pending checklist items (*"You have X checklist item(s) still open today"* with a direct link to `#/time-internal-works`).
    * Skips super admins, inactive employees, employees on approved full-day leave, weekends (not in `weekdays`), and holidays.

---

### Step 5 · Feature C — Tasks vs. Meetings Time Differentiation

#### Backend (`backend/time_summary.py`)
* Endpoint: `GET /api/time-summary?range=today|week|month&date=YYYY-MM-DD&employee_id=`
* Auth & scoping:
  * **Employee / Team Lead:** own time only (`403` if requesting another employee).
  * **Manager:** self + direct team (or `ALL` scoped to their team).
  * **Admin:** everyone.
* Calculation rules:
  * Reads `crc6f_hr_timesheetlogs` **in pages** (Supabase caps a single request at 1,000 rows by default).
  * Excludes **Rejected** entries; includes **Pending** and **Approved** entries.
  * Excludes currently running timers until they stop.
  * Splits strictly by `crc6f_entrykind === 'meeting'` (**Meetings**) vs. everything else (**Tasks**).
  * Weeks run **Monday → Sunday**.
  * Percentages: `meetings_pct = total > 0 ? 100 - tasks_pct : 0` (always sums to exactly 100%).
  * Average meeting slot length: `total_slot_minutes / attendance_session_count` (people who did not attend never lower the average; always returns `entries_count` alongside the average).
  * Returns:
    * `totals`: `{ total_hours, task_hours, meeting_hours, task_pct, meeting_pct }`
    * `by_day`: `[{ date, task_hours, meeting_hours }]`
    * `by_person`: `[{ employee_id, name, task_hours, meeting_hours }]`
    * `meeting_slots`: `[{ code, name, start_time, avg_minutes, entries_count }]`

#### Frontend — Two Places
1. **Inside *My Timesheet* (`pages/shared.js`) — Weekly Summary Strip:**
   * Whenever a user views a week in **My Timesheet**, render a compact summary bar directly above/below the weekly table using `GET /api/time-summary?range=week&date=<weekStart>&employee_id=<self>`:
     * **`Total: Xh Ym`** · **`Tasks: Xh Ym (A%)`** · **`Meetings: Xh Ym (B%)`** + thin stacked progress bar.
     * Shows *"No time logged this week"* when total is 0.
     * Updates immediately whenever a timesheet entry is added, edited, or deleted.
2. **New *Time Summary* Page (`pages/timeSummary.js`, `router.js`, `components/layout.js`):**
   * Menu item: **Time Tracker → Time Summary** (`#/time-summary`).
   * Filter bar: **`[Today] [This Week] [This Month]`** + **Person** selector (scoped by role).
   * 3 KPI cards (`Total`, `Tasks (%)`, `Meetings (%)`) + stacked split bar.
   * Side-by-side **`By day`** and **`By person`** tables (stack neatly on mobile).
   * **`Average meeting length (per person)`** strip showing each slot (`11:00 AM`, `3:00 PM`, `6:00 PM`) with average minutes and entry count.

**Done when:**
* Weekly **Tasks + Meetings** in both **My Timesheet** and **Time Summary** match the existing **My Timesheet** total exactly.
* Editing/rejecting a timesheet entry updates both views immediately.
* An employee cannot read another employee's summary by editing query parameters (`403`).

---

## 5. Database Migration Draft (`sql/019_officehub360_v1_2.sql`)

> **Pre-run checks on Supabase before executing:**
> 1. Confirm current data types of `crc6f_hr_taskdetailses.crc6f_assignedto` and `crc6f_hr_timesheetlogs.crc6f_hoursworked`.
> 2. Confirm whether the old `fk_task_assignee` foreign key still exists on `crc6f_hr_taskdetailses` (if present, multi-person `EMP001:Asha, EMP004:Tara` values will fail to save — drop it only after backing up if still present).

```sql
BEGIN;

-- ---------- A: Multi-assignee tasks ----------
ALTER TABLE crc6f_hr_taskdetailses
  ALTER COLUMN crc6f_assignedto TYPE TEXT;

-- ---------- Internal Works category mode (standard | recurring | checklist) ----------
ALTER TABLE crc6f_hr_projectheaders
  ADD COLUMN IF NOT EXISTS crc6f_internalmode VARCHAR(20) NOT NULL DEFAULT 'standard';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_project_internalmode') THEN
    ALTER TABLE crc6f_hr_projectheaders ADD CONSTRAINT chk_project_internalmode
      CHECK (crc6f_internalmode IN ('standard', 'recurring', 'checklist'));
  END IF;
END $$;

-- ---------- C: Differentiate meetings vs tasks & store precise short durations ----------
ALTER TABLE crc6f_hr_timesheetlogs
  ALTER COLUMN crc6f_hoursworked TYPE NUMERIC(8,4),
  ADD COLUMN IF NOT EXISTS crc6f_entrykind VARCHAR(20) NOT NULL DEFAULT 'task',
  ADD COLUMN IF NOT EXISTS crc6f_meetingid UUID;

CREATE INDEX IF NOT EXISTS idx_timesheetlogs_kind_date
  ON crc6f_hr_timesheetlogs(crc6f_entrykind, crc6f_workdate);

-- ---------- B1: Daily recurring meetings (separate from tasks) ----------
CREATE TABLE IF NOT EXISTS crc6f_meetings (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  code VARCHAR(20) UNIQUE NOT NULL,                   -- MTG001, stored as timesheet task ID
  project_id VARCHAR(50) REFERENCES crc6f_hr_projectheaders(crc6f_projectid),
  name VARCHAR(200) NOT NULL,
  start_time TIME NOT NULL,
  planned_minutes INTEGER NOT NULL DEFAULT 30,
  auto_start BOOLEAN NOT NULL DEFAULT TRUE,
  weekdays SMALLINT[] NOT NULL DEFAULT '{1,2,3,4,5,6}', -- 1 = Monday .. 7 = Sunday
  skip_holidays BOOLEAN NOT NULL DEFAULT TRUE,
  attendees TEXT[],                                    -- NULL/empty = all active employees
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_by VARCHAR(50),
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crc6f_meeting_days (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  meeting_id UUID NOT NULL REFERENCES crc6f_meetings(id),
  meeting_date DATE NOT NULL,
  name VARCHAR(200) NOT NULL,                          -- snapshot so history never changes
  start_time TIME NOT NULL,                            -- snapshot
  planned_minutes INTEGER NOT NULL DEFAULT 30,         -- snapshot
  UNIQUE (meeting_id, meeting_date)
);

CREATE TABLE IF NOT EXISTS crc6f_meeting_sessions (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  meeting_day_id UUID NOT NULL REFERENCES crc6f_meeting_days(id),
  employee_id VARCHAR(50) NOT NULL,
  started_at TIMESTAMPTZ NOT NULL,
  planned_end_at TIMESTAMPTZ,                          -- updated when user extends (+5 / +10 min)
  ended_at TIMESTAMPTZ,
  extend_prompted_for TIMESTAMPTZ,                     -- prevents duplicate agent alerts per cycle
  auto_started BOOLEAN NOT NULL DEFAULT FALSE,
  timesheet_saved BOOLEAN NOT NULL DEFAULT FALSE       -- supports safe retry if log write fails
);

-- At most one running meeting per employee at a time
CREATE UNIQUE INDEX IF NOT EXISTS uq_meeting_running
  ON crc6f_meeting_sessions(employee_id) WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_meeting_sessions_day
  ON crc6f_meeting_sessions(meeting_day_id);
CREATE INDEX IF NOT EXISTS idx_meeting_sessions_emp
  ON crc6f_meeting_sessions(employee_id, started_at);

ALTER TABLE crc6f_meetings         ENABLE ROW LEVEL SECURITY;
ALTER TABLE crc6f_meeting_days     ENABLE ROW LEVEL SECURITY;
ALTER TABLE crc6f_meeting_sessions ENABLE ROW LEVEL SECURITY;

-- ---------- B2: Day-to-day checklists (no timer, hidden from My Tasks) ----------
CREATE TABLE IF NOT EXISTS crc6f_checklist_items (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  project_id VARCHAR(50) NOT NULL REFERENCES crc6f_hr_projectheaders(crc6f_projectid) ON DELETE CASCADE,
  title VARCHAR(250) NOT NULL,
  weekdays SMALLINT[] NOT NULL DEFAULT '{1,2,3,4,5,6}',
  skip_holidays BOOLEAN NOT NULL DEFAULT TRUE,
  assignees TEXT[],                                    -- NULL/empty = all active employees
  reminder_time TIME DEFAULT '17:30',                  -- IST alert if unchecked
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_by VARCHAR(50),
  created_at TIMESTAMPTZ DEFAULT now(),
  updated_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS crc6f_checklist_completions (
  id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  item_id UUID NOT NULL REFERENCES crc6f_checklist_items(id) ON DELETE CASCADE,
  employee_id VARCHAR(50) NOT NULL,
  check_date DATE NOT NULL,
  completed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (item_id, employee_id, check_date)
);

CREATE INDEX IF NOT EXISTS idx_checklist_items_project
  ON crc6f_checklist_items(project_id);
CREATE INDEX IF NOT EXISTS idx_checklist_completions_date
  ON crc6f_checklist_completions(check_date, employee_id);

ALTER TABLE crc6f_checklist_items       ENABLE ROW LEVEL SECURITY;
ALTER TABLE crc6f_checklist_completions ENABLE ROW LEVEL SECURITY;

-- ---------- Hidden internal project for meeting timesheet entries ----------
INSERT INTO crc6f_hr_projectheaders
  (crc6f_projectid, crc6f_projectname, crc6f_projectstatus, crc6f_projectcategory, crc6f_internalmode)
SELECT 'INT-MEETINGS', 'Daily Meetings', 'Active', 'internal', 'recurring'
WHERE NOT EXISTS (SELECT 1 FROM crc6f_hr_projectheaders WHERE crc6f_projectid = 'INT-MEETINGS');

-- ---------- Seed the 3 daily meetings ----------
INSERT INTO crc6f_meetings (code, project_id, name, start_time, planned_minutes, auto_start) VALUES
  ('MTG001', 'INT-MEETINGS', '11:00 AM meeting', '11:00', 30, TRUE),
  ('MTG002', 'INT-MEETINGS', '3:00 PM meeting',  '15:00', 30, TRUE),
  ('MTG003', 'INT-MEETINGS', '6:00 PM meeting',  '18:00', 30, TRUE)
ON CONFLICT (code) DO NOTHING;

COMMIT;
```

---

## 6. File-by-File Change Matrix

| File | Action | Purpose |
|---|---|---|
| `sql/019_officehub360_v1_2.sql` | **New** | Schema migration + `INT-MEETINGS` + `MTG001–MTG003` seeds |
| `features/featureFlags.js` | Edit | Add `BULK_ASSIGN`, `DAILY_MEETINGS`, `DAILY_CHECKLISTS`, `TIME_SUMMARY` |
| `backend/security_guard.py` | Edit | Add `lead` rule for `/tasks/assign`, `self` rules for meeting start/stop/extend & checklist toggle, `manage` rules for meeting/checklist CRUD |
| `backend/time_tracking.py` | Edit | Lock down `GET /api/time-tracker/logs`; extract shared timesheet-write helper; stop active meeting on task start & checkout |
| `backend/project_contributors.py` | Edit | Add `POST /api/projects/<id>/contributors/bulk` |
| `backend/project_tasks.py` | Edit | Add `POST /api/projects/<id>/tasks/assign`; restrict `assigned_to`/`task_name` changes in `PATCH /api/tasks/<guid>` to lead+ |
| `backend/projects_extra.py` | Edit | Exclude `INT-MEETINGS` from `GET /api/my-projects/calendar` |
| `backend/meetings.py` | **New** | Daily meetings CRUD, lazy daily snapshot creation, start/extend/stop, auto-start check, 5-min-before-end agent alert |
| `backend/checklists.py` | **New** | Checklist items CRUD, daily toggle, end-of-day unchecked agent alert |
| `backend/time_summary.py` | **New** | Paginated `GET /api/time-summary` with role scoping & slot averages |
| `backend/unified_server.py` | Edit | Register blueprints (`meetings`, `checklists`, `time_summary`); accept `crc6f_internalmode` on `POST /api/projects` |
| `features/taskTimer.js` | **New** | Extracted shared task timer module (with tests) |
| `features/bulkAssign.js` | **New** | Bulk Add Contributors + Bulk Assign Tasks modals |
| `features/dailyMeetings.js` + `.css` | **New** | Daily meetings panel, Manage modal, `+5m / +10m` extend prompt, Resume task prompt |
| `features/dailyChecklists.js` + `.css` | **New** | Day-to-day checklist panel & item manager inside Internal Works |
| `pages/projects.js` | Edit | Remove `pw-task-type` dropdown; add category type chooser (`standard` / `recurring` / `checklist`); hide `INT-MEETINGS`; wire bulk buttons, meetings panel & checklist panel |
| `pages/shared.js` | Edit | Use `features/taskTimer.js`; show Daily Meetings widget on My Tasks (never checklists); add **weekly Tasks vs. Meetings summary strip** inside **My Timesheet** |
| `pages/timeSummary.js` | **New** | New **Time Summary** page |
| `features/homeL1.js`, `features/supervisorCompanion.js` | Edit | Recognise active meeting timer alongside active task timer |
| `router.js`, `components/layout.js` | Edit | Register `#/time-summary` under **Time Tracker** |

---

## 7. Execution Order & Verification Checklist

| Step | Deliverable | Verification Required |
|---|---|---|
| **1** | Branch from `main` (`5a4b595`) + run pre-checks & `sql/019_officehub360_v1_2.sql` on Supabase | Re-run SQL once to prove idempotency; verify `INT-MEETINGS` & `MTG001–MTG003` exist |
| **2** | Step 0 (security fixes + feature flags) | `401` on unauthenticated `/logs`; `403` on employee task reassignment; My Timesheet / Team Timesheet / Home / Admin Dashboard still work |
| **3** | Step 1 (remove `pw-task-type`) | New task creation works cleanly in both Projects & Internal Works |
| **4** | Step 2 (Feature A: Bulk Contributors + Bulk Assign) | Bulk add idempotency; Select all + Keep/Add + Replace confirm; lead allowed / employee `403`; works on both Projects & Internal Works |
| **5** | Step 3 (Extract `features/taskTimer.js`) | Unit tests pass; My Tasks timer unchanged |
| **6** | Step 4 (B1 Recurring Meetings + B2 Checklists) | Auto-start at scheduled time when checked in (skipped when not checked in); agent `+5 / +10 min` alert at 25th min of 30 min; timer keeps running if ignored; task pauses on meeting start & offers Resume after; manual & auto-checkout stop meeting and save `Non-billable` log; checklists hidden from My Tasks, refresh next IST day, agent alerts if unchecked |
| **7** | Step 5 (Feature C: My Timesheet weekly strip + Time Summary page) | Totals match My Timesheet exactly; role isolation (`403` on other employee); editing/rejecting log updates both views; pagination tested with >1,000 rows |
| **8** | Full `pytest backend/tests`, `npm run build`, and **2-working-day live test** (real day rollover + real midnight auto-checkout) | Zero open regressions |
| **9** | Merge to `main`, push, and run `bash /var/www/hr-agent-officetool/app/deploy/hr-agent-officetool/deploy.sh` | All 3 `systemd` services active + `/api/health` and `/agents-api/health` OK |

---

## 8. Out of Scope for v1.2

* Google Meet / Calendar invite auto-creation
* One shared "Start" button controlling every employee's timer at once
* Meeting attendance lists or meeting minutes
* Excel export of the **Time Summary** page
* Migrating existing task timers from `backend/_data/time_entries.json` into Supabase (good follow-up plan)
