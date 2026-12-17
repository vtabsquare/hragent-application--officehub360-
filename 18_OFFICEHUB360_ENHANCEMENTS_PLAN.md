# 18 — OfficeHub360: UI Enhancements, Module Improvements & Bug Fixes
### Phase-by-phase implementation plan

> **Status:** Plan, not yet implemented · **Date:** 17 Dec 2026
> **Primary DB:** Supabase (Postgres). `backend/dataverse_helper.py` is a shim that delegates to `backend/supabase_helper.py`, so every `crc6f_*` "entity" is a Supabase table.
> **Rule for every phase:** add things, don't remove them. No existing column is dropped or renamed. Every SQL statement is idempotent (`IF NOT EXISTS`) and is collected in **Appendix A** so it can be run once in the Supabase SQL editor **before** deploying the code.

---

## 0. Decisions already taken (from the requirement review)

| # | Topic | Decision |
|---|---|---|
| D1 | Database | Supabase is primary. New tables/columns are allowed; SQL is handed over to be run in the Supabase SQL editor. |
| D2 | Project split | New column `crc6f_projectcategory` on `crc6f_hr_projectheaders`, values **`realtime`** (default, all existing projects) and **`internal`** ("Admin Works & Other Tasks"). |
| D3 | Holiday bulk upload | **No image storage.** An uploaded holiday-list *image* or Excel/CSV file is only **parsed** (images through Gemini vision, which is already wired in `backend/ai_gemini.py`). The extracted rows are previewed and saved as holiday records, then the file is thrown away. |
| D4 | Permission compensation | Compensation = time worked **after the expected checkout** on the makeup day (today, or the chosen day). When the employee checks out and the extra time covers the owed hours → permission is marked **compensated** and the original day is upgraded **HL → P** at once (no waiting for the scheduler). |
| D5 | Inactive employees | Inactive employees (`crc6f_activeflag = false`) are hidden **everywhere** in the app (pickers, lists, dashboards, chats, timesheets, assignments, agents), **except the Login Activity monitor in the Admin Dashboard**. The Employees page gets an Active / Inactive / All filter so admins can still manage them. |

### Spec vs. reality (resolved discrepancy)
* **Clients — "remove Comments".** The Clients page (`renderTTClientsPage`, `pages/shared.js:2838`) **has no comments feature**; its columns are ID, Name, Company, Email, Phone, Country, Actions. The VTAB tracker item says *"Clients: Remove the Client section until further updates."* → **Phase 2 hides the whole Clients section behind a feature flag** (nav item, route and project-form client picker). No data or code is deleted. *If a comments feature lives somewhere else, the same flag mechanism covers it.*

---

## Phase overview

| Phase | Module | Type | Depends on |
|---|---|---|---|
| **P0** | Preparation: branch, SQL, flags, helpers | Setup | — |
| **P1** | Admin Dashboard: Permission compensation and overdue fix + admin correction tool | 🐞 Bug fix (P1) | P0 |
| **P2** | Clients section hidden (feature flag) | Change request | P0 |
| **P3** | Employees: Active/Inactive/All filter + app-wide inactive exclusion | Change request | P0 |
| **P4** | Remove the "Superadmin" label from the UI | Change request | — |
| **P5** | My Team Timesheet: centred month navigation, Excel icon, universal search | UI | P3 |
| **P6** | Projects: Real-Time vs Internal, assignment and My Tasks sync (backend) | Feature + validation | P0, P3 |
| **P7** | Projects: VTAB Tracker UI (collapsible sidebar, date rail, version cards, ellipsis) | UI | P6 |
| **P8** | Holidays: bulk upload (CSV/Excel/Image → preview → save) + type/location/icon | Feature | P0 |
| **P9** | My Attendance calendar: P/A/HL badges, task indicators, festival icons | Feature | P6, P8 |
| **P10** | Regression, validation checklist, implementation report | QA | all |

Order of work: P0 → P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8 → P9 → P10. Each phase is committed separately so it can be rolled back on its own.

---

## P0 — Preparation

1. Branch `feature/officehub360-dec-enhancements` from `main`.
2. Run **Appendix A** SQL in Supabase (staging first, then production). It only adds things.
3. **Feature flags.** Add `features/featureFlags.js`:
   ```js
   export const FEATURES = {
     CLIENTS_SECTION: false,      // P2 – hidden until further notice
     PROJECT_CATEGORIES: true,    // P6
     HOLIDAY_BULK_UPLOAD: true,   // P8
     CALENDAR_TASK_INDICATORS: true, // P9
   };
   export const isEnabled = (k) => FEATURES[k] !== false;
   ```
   Backend mirror: `FEATURE_CLIENTS_SECTION=false` in `id.env` / `deploy/id.env.template`, read with `os.getenv(...) == "true"`.
4. **Shared "active employee" helper** (used by P3, P5, P6):
   * Backend: `backend/employee_scope.py`
     ```python
     def active_employee_ids() -> set[str]:   # cached 60 s
         rows = query_records("crc6f_table12s", select="crc6f_employeeid",
                              filters={"crc6f_activeflag": True})
         return {normalize(r["crc6f_employeeid"]) for r in rows}
     def is_active(emp_id) -> bool: ...
     def filter_active(rows, key="crc6f_employeeid"): ...
     ```
   * Frontend: `utils/activeEmployees.js` → `isActiveEmployee(e)` reads `e.active === true || 'true' || 1 || 'Active'`. This is the same logic that already appears twice in `pages/employees.js:244` and `:595`, so it moves into one place and those two lines reuse it.
5. Record a **baseline**: run `backend/tests` and `agents/tests` (`pytest -q`) and save the pass count. Every later phase must keep it.

---

## P1 — Permission Monitor overdue bug + admin correction (🐞 highest priority)

### 1.1 Root cause (found in code)
| Where | Problem |
|---|---|
| `backend/permission.py` → `list_compensation_due()` (line ~368) | `overdue = makeup_date < today` for **every** row with `crc6f_compensated = False`. Nothing else is checked. |
| `backend/permission.py` → `_process_compensation_fulfillment()` (line ~573) | This is the **only** code that sets `compensated = True`. It runs only on a scheduler tick and requires `worked_seconds >= full shift + owed hours` on the makeup day. If the scheduler was down/restarted, or the employee checked out a few minutes short, or the time was spread out, the row stays uncompensated **forever**, so it is shown as Overdue forever. |
| `backend/unified_server.py` → `checkout()` (line 6066) | Checkout **never looks at permissions**. Nothing reacts to "I stayed back after the expected checkout to compensate". |
| Data model | No `compensated_hours`, so **partial** compensation can't be shown; no `cancelled` state; no audit trail. |
| `pages/adminDashboard.js:1883` | Badge has two states only: `Overdue` / `Due`. |

### 1.2 New data (Appendix A §A1)
`crc6f_permissions` gets:
* `crc6f_compensatedhours NUMERIC(5,2) DEFAULT 0`: hours actually made up so far.
* `crc6f_compensationstatus VARCHAR(30) DEFAULT 'pending'`: one of `not_required | pending | partial | completed | overdue | cancelled`.
* `crc6f_compensationdeadline DATE`: end of the makeup day (= `crc6f_makeupdate`; for mode `today` = `crc6f_date`).
* `crc6f_lastcompensationcheck TIMESTAMPTZ`.

New table `crc6f_permission_compensation_log` (every credit and every admin correction): `id, permission_id, employee_id, event_type ('auto_checkout'|'scheduler'|'admin_correction'|'recalculate'), hours_credited, before_json, after_json, reason, performed_by, created_at`.

Backfill (in the SQL): `compensated=true → 'completed'`, `mode='none' → 'not_required'`, `status ILIKE 'cancel%' OR 'rejected' → 'cancelled'`, rest → `'pending'`. **Overdue is never stored by the backfill.** It is calculated (see 1.3), so no row is wrongly frozen as overdue.

### 1.3 One status function: the single source of truth
Add to `backend/permission.py`:
```python
def compute_compensation_status(row, today) -> dict:
    owed   = float(row.crc6f_compensationhours or 0)
    done   = float(row.crc6f_compensatedhours or 0)
    remain = max(0.0, round(owed - done, 2))
    if row.status in ('Cancelled','Rejected') or row.compensationstatus == 'cancelled': st = 'cancelled'
    elif row.compensationmode == 'none' or owed <= 0:                                  st = 'not_required'
    elif remain <= 0.01:                                                                st = 'completed'
    elif deadline and deadline < today:                                                 st = 'overdue'
    elif done > 0:                                                                      st = 'partial'
    else:                                                                               st = 'pending'
    return {status, required: owed, compensated: done, remaining: remain, deadline}
```
* Used by `/compensation-due`, the admin panel, the employee's own permission page, and the agents (`agents/specialists/permission.py`, `agents/learning/adapters/permission.py` must read `status`, not recompute `makeup_date < today`).
* "Today" uses `_now_local()` (IST), never UTC, so the end-of-day boundary is right.
* A **compensation tolerance** of `PERMISSION_COMP_TOLERANCE_MIN` (default 5 min, env var) counts a few minutes short as complete.

### 1.4 Compensation at checkout (D4): the real fix
Flow the user described: a 2 h permission today → the auto-pause already makes today **HL** → the employee agreed to compensate today/tomorrow → they stay past expected checkout → at checkout the system must recognise it.

Implementation in `checkout()` (`backend/unified_server.py:6066`), **after** the attendance row is saved successfully:
```python
try:
    from permission import apply_checkout_compensation
    comp = apply_checkout_compensation(employee_id, checkout_dt_local)
    response["permission_compensation"] = comp   # for a toast in the UI
except Exception: log + continue   # must never break checkout
```
`apply_checkout_compensation(emp, checkout_dt)` in `permission.py`:
1. Load the employee's permissions with `compensationmode != 'none'`, status not cancelled/completed, and `makeupdate == today` (mode `today` → `crc6f_date == today`).
2. `expected_checkout` = shift end for today from `_resolve_employee_shift` (same source `expected_checkout_scheduler.py` uses). **Use the base shift end, not the already-extended one**, so the owed hours are not counted twice.
3. `extra_hours = max(0, (checkout_dt − expected_checkout).hours)`. If the employee checked out, checked in again and checked out again, the extra time is worked out from **all of today's sessions** (`_get_worked_seconds_for_date` − shift duration) so it adds up correctly.
4. Spread `extra_hours` over the open permissions, oldest first, up to each one's remaining hours. `compensatedhours += credit`, write a log row (`event_type='auto_checkout'`).
5. If remaining ≤ tolerance → `compensated=true`, `compensatedat=now`, `compensationstatus='completed'`, call `_upgrade_attendance_status_to_present(emp, permission_date)` (already exists). That turns the original day **HL → P**. If the makeup day *is* the permission day (mode `today`), the same day ends as **P**.
6. Otherwise `compensationstatus='partial'`.
7. Return `[{permission_code, credited, remaining, status}]`. The frontend check-out handler (`features/attendanceApiV2.js` / `features/timer.js`) shows a toast: *"2h permission compensated, today marked Present"* or *"1h 15m compensated, 45m remaining"*.
8. **Notify** the agent bus / inbox (`callers.py` / existing notification API) so the Permission agent stops sending "compensation due" alerts.

The scheduler `_process_compensation_fulfillment()` stays as a **safety net**: it calls the same `apply_…` logic with `event_type='scheduler'` for makeup days that are over, then saves `compensationstatus` from `compute_compensation_status`. It must also process rows where `makeupdate < today` (missed checkouts / forgotten checkout and later regularisation).

**Edge cases to handle and test**
* Checkout before expected checkout → credit 0, nothing changes.
* Expected checkout already pushed later by `expected_checkout_scheduler.py` → use the base shift end (step 2).
* Two permissions due the same day → oldest first.
* Admin "Apply for others" permissions (`crc6f_appliedforothers`) → same logic.
* Permission rejected after creation → `cancelled`, never overdue.
* Night/split shifts → use the resolved shift's real end time, crossing midnight if needed.
* Checkout regularised later by an admin (manual attendance edit) → the scheduler catches it on its next tick.

### 1.5 API changes (`permission_bp`)
| Endpoint | Change |
|---|---|
| `GET /api/permission/compensation-due` | Returns `status, required_hours, compensated_hours, remaining_hours, deadline` from §1.3. New query `?status=pending,partial,overdue` (default excludes `completed/cancelled/not_required`). Inactive employees excluded (P3). |
| `GET /api/permission/<id>/compensation` (**new**, admin) | Full record + computed status + attendance worked time on permission day & makeup day + log history. |
| `POST /api/permission/<id>/compensation/recalculate` (**new**, admin) | Re-reads attendance for the makeup day, recomputes credited hours from real data, saves the result, writes a `recalculate` log. |
| `PATCH /api/permission/<id>/compensation` (**new**, admin) | Body `{compensated_hours?, status?, makeup_date?, reason (required)}`. Checks values (0 ≤ hours ≤ owed, status in the enum). Writes a log row with before/after, `performed_by`. When the result is `completed` → `_upgrade_attendance_status_to_present`. Status `overdue` can't be set by hand. It can only come from the calculation. |

Authorisation: use the existing admin/permission-role check (`backend/add_permission_role_access.py` / `security_guard.py`), the same one that guards the Permission Monitor now.

### 1.6 Admin Dashboard UI (`pages/adminDashboard.js` ~1856–1900)
* Badge map: Pending compensation (amber) · Partially compensated (blue, shows `1h 15m / 2h`) · Completed (green) · Overdue (red) · Cancelled (grey).
* Columns: Employee · Permission date · Hours owed · Compensated · Remaining · Makeup date · Status · **Review**.
* Filter chips: All open / Pending / Partial / Overdue / Completed / Cancelled.
* **Review drawer** (reuse `components/modal.js`): numbers from §1.5 GET, the attendance timeline for both days, a history (log) list, and actions **Recalculate**, **Correct** (hours / status / makeup date + required reason), **Save**. After saving: refresh the row, show a toast.
* `features/permissionApi.js`: add `getCompensationDetail`, `recalculateCompensation`, `correctCompensation`.
* Employee side (`pages/permission.js`): show the same status badge + remaining hours on the employee's own permission list.

### 1.7 Tests (`backend/tests/test_permission_compensation.py`, uses `fake_supabase.py`)
1. 2 h permission, mode today, checkout +2h05 after shift end → completed, day = P.
2. Checkout +1h → partial, remaining 1h; next day makeup… stays partial until the deadline, then overdue.
3. Checkout before shift end → pending.
4. Deadline passed, 0 credited → overdue; deadline today → still pending (not overdue).
5. Cancelled/rejected → cancelled, never overdue.
6. Admin correction writes a log with before/after and the reason; `overdue` can't be set by hand.
7. Scheduler + checkout both run → no double credit (only up to the remaining hours, and the work is done once).
8. Checkout fails inside compensation → checkout still succeeds.

---

## P2 — Clients section hidden (feature flag)

* `components/layout.js`: hide the **Clients** nav item when `!isEnabled('CLIENTS_SECTION')`.
* `router.js:45` (`/time-clients`): if the flag is off, redirect to `/time-projects` (or home) with an info toast *"Clients section is temporarily unavailable."*
* `pages/projects.js` project form: hide the Client dropdown when the flag is off. **Keep the existing `crc6f_client` value** on edit (send it back unchanged so it isn't set to null).
* Backend `/api/clients*` routes: **leave them working** (other code, agents and the project form's saved value depend on them). Only the UI is hidden.
* `features/assistant/*` / role capabilities: remove "open clients" suggestions while the flag is off.
* **No** table, row or code is deleted. To bring it back, set the flag to true.
* Test: the nav item is gone, a direct URL redirects, editing a project that has a client keeps it, and `GET /api/clients` still returns 200.

---

## P3 — Employees Active/Inactive filter + app-wide inactive exclusion (D5)

### 3.1 Employees page (`pages/employees.js`)
* Segment control above the table: **Active (n) · Inactive (n) · All (n)**, default **Active**, styled like the VTAB "Active 6 / Inactive 6" toggle.
* Works together with the existing search / department / other filters (filter → search → sort → paginate). Stored in the URL query (`?status=inactive`) so a refresh keeps it.
* Bulk actions and export work on the filtered set.
* Status comes from `crc6f_activeflag` (through `isActiveEmployee`).

### 3.2 Backend: exclude inactive by default
Add `include_inactive=false` (default) handling with `employee_scope.filter_active()` in every endpoint that returns employees or employee-linked lists:

| Area | File(s) | Behaviour |
|---|---|---|
| Employee list / picker APIs | `unified_server.py` employee routes, `features/employeeApi.js` | default active only; `?include_inactive=true` only for the Employees page "Inactive/All" and admin tools |
| Project contributors (add/edit) | `backend/project_contributors.py` | **reject** adding an inactive employee (400 "Employee is inactive"); existing rows are kept but marked "inactive" in the UI |
| Task assignment | `backend/project_tasks.py` | reject `assignedto` = inactive on create/reassign |
| Team / hierarchy / My Team views | `pages/teamManagement.js`, hierarchy routes (`crc6f_hierarchies`) | active only |
| Timesheets (My Team Timesheet, time tracker) | `timesheet_routes.py`, `time_tracking.py`, `pages/shared.js` | active only |
| Attendance monitor / Admin dashboard counts & panels | `pages/adminDashboard.js`, attendance routes | active only, **except the Login Activity monitor** (`features/loginActivity.js`, `crc6f_hr_loginactivitytbs`) which keeps everyone |
| Leave / permission / comp-off admin lists, approvals pickers | `leaveTracker.js`, `permission.js`, `comp_off.js` | active only |
| Chats (new chat / group member pickers) | `pages/chats.js`, `backend/chats.py` | active only for new conversations; old messages stay |
| Meet invitees, Assets assign-to, Onboarding, Interns | respective pages | active only in pickers |
| Agents / assistant / schedulers | `agents/db/*_repo.py`, `overdue_scheduler.py`, `attendance_scheduler.py`, `face_auth_alert_scheduler.py`, `expected_checkout_scheduler.py`, `leave_reset_scheduler.py` | skip inactive employees (no alerts, no auto-absent marking for them) |
| Login | `auth.py` | **check what happens now**; if inactive users can still log in, record it in the report as a known item (changing login behaviour is out of scope unless asked) |

Search the code for every employee fetch: `grep -rn "crc6f_table12s\|EMPLOYEE_ENTITY\|getEmployees\|fetchEmployees"`. Every hit must be either filtered or listed as allowed (Employees page, Login Activity).

### 3.3 Tests
* API: active-only default; `include_inactive=true` returns everyone; adding an inactive contributor or assignee → 400.
* UI: an inactive employee doesn't appear in project contributor, task assignee, chat, team timesheet or admin dashboard lists, and **does** appear in Login Activity and in Employees → Inactive/All.

---

## P4 — Remove "Superadmin" label (display only)

Files that mention it (from search): `components/layout.js, features/actionCard.js, features/assistant/roleCapabilities.js, features/assistant/teamSkills.js, features/homeSuper.js, features/loginSettingsApi.js, features/managerShell.js, features/superAdminConfirm.js, features/supervisorCompanion.js, features/waitingRequests.js, index.js, pages/agentOps.js, pages/home.js, pages/loginSettings.js, pages/roleSettings.js, pages/shared.js, router.js, utils/accessControl.js, utils/accessHelpers.js, utils/roleSettings.js`.

Approach:
1. Add `utils/roleLabel.js` → `displayRole(role)`: maps `superadmin / super_admin / Super Admin / L4…` → **"Admin"**; other roles unchanged.
2. Replace **only user-visible strings** (template literals, `textContent`, titles, toasts, option labels, assistant replies, agent messages in `agents/delivery/templates.py` and `agents/core/prompts.py` output text) with `displayRole()` or "Admin".
3. **Do not touch** role identifiers, comparisons (`role === 'superadmin'`), localStorage keys, API fields, DB values, CSS class names or function names (e.g. `superAdminConfirm.js` keeps its name).
4. Role Settings page: if the role is listed in a dropdown, show it as "Admin (full access)" but keep the option value.
5. Check: `grep -rniE "super ?admin" --include=*.js --include=*.html --include=*.py .` → every remaining hit must be an identifier or comment, never rendered text. Then log in as the super-admin user and click through the nav, the profile menu, home, Role Settings, Agent Ops and the assistant chat.

---

## P5 — My Team Timesheet (`pages/shared.js` ~300–520 and ~2700–2830)

1. **Centred month navigation:** wrap prev / month label / next in `.tt-month-nav { display:flex; justify-content:center; align-items:center; gap:12px; margin:0 auto; }`. Use a 3-column grid header: `[title] [month-nav centred] [search + export]`. It stacks on screens < 900 px.
2. **Excel icon export:** replace the `Export Excel` text button (line ~2713) with a square icon button (`fa-file-excel`, green `#1D6F42`, 36×36, `title="Export to Excel"`, `aria-label`). The handler stays `exportTeamTimesheetToExcel()` (line 303). The export respects the current search filter and month.
3. **Universal employee search:**
   * There are currently **two renderers** (≈ line 404 and ≈ line 2707) each with its own `#tt-search`. Pull them into one `teamTimesheetState = { month, year, search, view }` held in the module.
   * The search box sits in the shared header shown in **every** view (monthly grid, daily/weekly, approvals tab, the employee-detail drill-down). Changing the view keeps the search text.
   * Matches employee **name, ID, email, department**, case- and accent-insensitive, debounced 250 ms, with a "Clear" (×) button and a result count.
   * If the search matches exactly one employee, a "Jump to employee" action scrolls to and highlights that row.
   * Filtering happens on the data, not by hiding DOM rows, so the export and totals match.
   * Inactive employees are excluded (P3).
4. Tests: change month with a search active → the search is kept; the export contains only the filtered employees; all views filter the same way; the layout works at 1366 px, 1920 px and on mobile.

---

## P6 — Projects backend: Real-Time vs Internal + assignment and My Tasks sync

### 6.1 Data (Appendix A §A3)
* `crc6f_hr_projectheaders.crc6f_projectcategory VARCHAR(20) NOT NULL DEFAULT 'realtime' CHECK IN ('realtime','internal')`, plus an index. All existing rows → `realtime`.
* `crc6f_hr_taskdetailses` additions (nullable, harmless for existing rows):
  `crc6f_startdate DATE`, `crc6f_completedon TIMESTAMPTZ`, `crc6f_projectcategory VARCHAR(20)` (copied from the project for fast My Tasks / calendar queries), `crc6f_versionid VARCHAR(50)`.
* New table `crc6f_hr_projectversions` (VTAB "Version" cards, Real-Time only): `crc6f_versionid, crc6f_projectid, crc6f_versionname, crc6f_sectiontype ('current'|'next'|'closed'), crc6f_sortorder, created_by, timestamps`.
* Phase columns already exist (`backend/add_project_phase_columns.sql`). They are used **only** when `category='realtime'`.
* `crc6f_completedon` is filled by a DB trigger when the status changes to done/completed, and cleared when it is reopened (so P9 has a reliable completion date). Backfill: done tasks → `updated_at`.

### 6.2 Backend rules
| Rule | Where |
|---|---|
| Create project requires `category`; default `realtime`. `internal` projects ignore/reject phase fields. | `unified_server.py` project create/update routes |
| Category can't be changed once the project has tasks (prevents phase data from becoming meaningless). | update route |
| Saving contributors: compare the new list with the existing rows in `crc6f_hr_projectcontributorses` → insert the new ones, delete the removed ones **only if they have no open tasks** (otherwise 409 with the list of tasks to reassign). The unique constraint `(employee, project)` prevents duplicates; use `upsert_record`. Keep `crc6f_noofcontributors` in step. | `project_contributors.py` |
| Task create/update: `assignedto` **must be a contributor of that project** and active; otherwise 400. Copy `projectcategory` onto the task. | `project_tasks.py` |
| Task ID generation: the current `generate_task_id` (`project_tasks.py:64`) must be collision-safe (retry on unique violation) so there are no duplicate tasks. | `project_tasks.py` |
| Status change from any place (board drag, My Tasks, timer stop) goes through **one** function `set_task_status(task_id, status, actor)` that sets `completedon`, phase progress, and broadcasts over the socket. | `project_tasks.py`, `project_boards.py`, `time_tracking.py` |
| **My Tasks** endpoint returns tasks where `assignedto = me` from **both** categories, each with `category`, `project_name`, `start/due/completed dates`, `is_overdue` (due < today AND not done). | My Tasks route (`unified_server.py` / `project_tasks.py`) |
| Project list endpoint supports `?category=realtime|internal`. | projects route |
| Deleting a project: soft delete (`statecode=1`) only; tasks are hidden from My Tasks while it is inactive. | projects route |

### 6.3 Internal ("Admin Works & Other Tasks") module
* The same tables, but `category='internal'`. UI: **Work categories** (e.g., Python Meetings, Client Meetings, Internal Team Meetings, Administrative, Documentation, Follow-ups, Ad-hoc) are internal projects; tasks inside have owner, contributors, due date, priority (P1/P2/P3), status (To do / In progress / Done / Blocked). **No** Phase Planning / Development / Testing / Deployment columns anywhere.
* Optional starter categories: a "Create default categories" button (admin) that creates the 7 example categories. It is safe to run more than once (skips names that already exist).
* Permissions: create/edit categories = admin/manager roles (same check as project create now); employees can update the status of their own tasks.

### 6.4 Critical validation (spec §3.4): an automated script
`backend/tests/test_project_assignment_flow.py` (fake Supabase) **and** `backend/verify_project_assignments.py` (read-only check against real Supabase, prints a report, writes nothing):
1. Project created with contributors A, B → two contributor rows, count = 2.
2. Task assigned to A → appears in A's My Tasks, not in B's.
3. Assigning to C (not a contributor) → 400. Assigning to an inactive employee → 400.
4. Status changed from the board → My Tasks shows the new status; changed from My Tasks → the board shows it; `completedon` set/cleared.
5. Edit project: remove B with no tasks → ok; remove A with open tasks → 409.
6. Internal project tasks show in My Tasks with category "Internal" and never show phase columns; a Real-Time project's phase stats do not count internal tasks.
7. The read-only check lists data problems that already exist: tasks whose assignee is not a contributor, contributor rows pointing to missing or inactive employees, duplicate task IDs, tasks without a project. These are **reported, not changed automatically**. A fix-up script is offered separately after you review the report.

---

## P7 — Projects UI: VTAB Tracker design (`pages/projects.js` + new `features/projectsVtab.css`)

Reference: the three VTAB screenshots. The page keeps the app theme variables (`theme.css`, `modern-ui.css`) so light and dark both work.

### Layout
```
┌ Top bar: Project name · search (tasks, versions, notes) · Export PDF · Refresh ┐
├──────────────┬────────────┬──────────────────────────────────────────────────┤
│ PROJECTS     │ DATES      │ Header card: title · subtitle · date pill ·      │
│ [Real-Time | │ 17 Dec ●   │ Insights · +Version · +New Task                 │
│  Internal]   │ Today      │ KPI row: Active release ring · Pipeline velocity│
│ [Active|Inac]│ 16 Dec +9  │   bars (phases, realtime only) · Priority pulse │
│ ▌Project A 12│ ...        │ Version cards (Current / Next / Closed)          │
│  ‹ collapse  │            │   task table                                     │
└──────────────┴────────────┴──────────────────────────────────────────────────┘
```
* **Category tabs** at the top of the projects rail: `Real-Time Projects` | `Internal Works`. Each remembers its last selected project (localStorage).
* **Collapsible sidebar:** the projects rail and dates rail collapse to a 56 px icon strip (chevron button + `[` keyboard shortcut). The state is saved in localStorage; the change animates (200 ms width transition). On < 1024 px they start collapsed and open as an overlay drawer.
* **Projects rail:** coloured left border per project, task count badge, Active/Inactive toggle with counts, "+ New", edit/pause icons on hover. Long names cut with ellipsis + `title` tooltip.
* **Date rail:** each entry = date (`17 Dec 2026`), weekday + ISO (`Thu • 2026-12-17`), a "Today" pill, a green `+N new` chip (tasks created that day). Clicking a date filters the task tables to items created/updated that day. Consistent 12 px vertical rhythm, 8 px radius cards, selected = accent background + left accent bar. "+ Date" adds a daily-notes date.
* **Header card + KPI row:** "Active release" progress ring (done/total of the current version); Pipeline velocity (% per phase; **Real-Time only**; Internal shows a "Status mix" bar instead: To do / In progress / Done / Blocked); Priority & Pulse (P1/P2/P3 split bar + "Next release queue N planned").
* **Version cards** (Real-Time): header strip with name, `CURRENT / UPCOMING / CLOSED` pill, actions `Promote to Current`, `+ Task`, `Edit`. Current → columns `# · Task · Priority · Phase Plan · Development · Testing · Deployment` with status pills (Done ✔ green, In progress amber, Not started grey). Next/Upcoming → `# · Task · Priority · Status/Plan (Planned)`. Closed → read-only. The "New Version" modal has the 3 section types shown in screenshot 3.
* **Internal view:** groups by category, no version or phase columns. Columns `# · Task · Owner · Due · Priority · Status`.
* **Task name display:** one line, max ~6–8 words, `text-overflow: ellipsis`, full name in a tooltip and in the task drawer. Applies to tables, board cards, My Tasks and the date rail. Done with CSS (`-webkit-line-clamp: 1`) plus a JS word-trim helper `shortTitle(name, 8)` where CSS can't be used (PDF export, notifications).
* **Row hover actions:** `Promote →`, `Edit` appear on hover (screenshot 2). Priority chips P1 red / P2 amber / P3 blue.
* **Export PDF:** reuse the existing PDF approach in the app (`generate_pdf*.py` / client print CSS). It prints the selected project's version tables.
* **Consistency:** spacing scale 4/8/12/16/24, radius 8/12, one font stack, 14 px table text / 12 px meta, buttons follow `modern-ui.css`. No overlap at 1366 px, 1440 px, 1920 px; tables scroll sideways inside their card on small screens.
* The existing Kanban **board view stays** as a view toggle (`Table | Board`), so current workflows are not removed.

---

## P8 — Holidays: bulk upload + richer holiday records

### 8.1 Data (Appendix A §A4)
`crc6f_hr_holidayses` already has `crc6f_date (UNIQUE)`, `crc6f_holidayname`, `crc6f_description`, `crc6f_year`, `metadata`. Add:
`crc6f_holidaytype VARCHAR(30) DEFAULT 'public'` (public / national / festival / optional / company), `crc6f_location VARCHAR(100) DEFAULT 'All'`, `crc6f_iconkey VARCHAR(40)` (optional manual override), `crc6f_source VARCHAR(20) DEFAULT 'manual'` (manual / csv / excel / image), `crc6f_uploadbatchid VARCHAR(50)`.
New table `crc6f_holiday_upload_batches` (audit): `batch_id, uploaded_by, source_type, file_name, rows_total, rows_created, rows_updated, rows_skipped, created_at`. **The file itself is not stored.**

> ⚠️ `UNIQUE (crc6f_date)` means one holiday per date. If different locations need different holidays on the same date, Appendix A §A4 has an **optional** statement that changes it to `UNIQUE (crc6f_date, crc6f_location)`. Run it only if needed.

Also `backend/holidays_backend.py` and `unified_server.py:12500` still say "Dataverse" and only select date/name. Update both to return the new fields (one implementation; `holidays_backend.py` becomes a thin re-export or is marked unused).

### 8.2 Upload flow
1. **Holidays page** (`pages/holidays.js`, admin only): a "Bulk upload" button opens a modal with a drop zone that accepts `.csv, .xlsx, .xls, .png, .jpg, .jpeg, .pdf` (≤ 5 MB) and a "Download template" link (`public/holiday_template.csv` with headers `Holiday Name, Holiday Date, Holiday Type, Applicable Location, Description`).
2. `POST /api/holidays/bulk/parse` (multipart) → **parses only, saves nothing**:
   * CSV/Excel: `openpyxl` / `csv`, flexible header matching (`name|holiday|holiday name`, `date|holiday date`…).
   * Image/PDF: send to **Gemini vision** (`ai_gemini.py`, new `extract_holidays_from_image(bytes, mime)`), with a strict JSON-only prompt: `[{name, date (YYYY-MM-DD), type, location, description}]`, and the year taken from the image or asked for in the modal ("Year for this list"). The file stays in memory only and is never written to disk.
   * Dates accepted: `YYYY-MM-DD`, `DD-MM-YYYY`, `DD/MM/YYYY`, `DD Mon YYYY`, Excel serial numbers. Output is always ISO.
   * Each row gets `validation`: `ok | error` with messages: missing name, missing/invalid date, past date (warning, allowed with a tick), duplicate inside the file, **already exists on that date** → action `update` (shows old vs new), otherwise `create`.
   * Response: `{rows:[{…, action:'create'|'update'|'skip', errors:[]}], summary}`.
3. **Preview table** in the modal: editable cells (name, date, type, location, description), an action column (Create / Update / Skip), red rows can't be submitted until fixed, "Select all valid". Existing records default to **Skip**, so the admin must choose **Update** on purpose. Nothing is overwritten by accident (spec requirement).
4. `POST /api/holidays/bulk/commit` with the confirmed rows → validated again on the server → upsert by date (and location if §A4 optional is applied) inside one batch; writes the batch audit row; returns created/updated/skipped counts. **Never deletes.**
5. A toast + refresh. The My Attendance calendar reads `/api/holidays` on load, so the new data shows there straight away (P9). Clear any holiday cache (`_fetch_holidays_in_range`, frontend `holidaysApi.js`).
6. The single-holiday add/edit form gets the new fields too (type, location, description, optional icon override).

### 8.3 Tests
CSV with good, bad and duplicate rows → correct preview; image upload (mocked Gemini) → rows parsed; commit doesn't overwrite a row left as "Skip"; a second identical upload → everything is Skip/no changes; the attendance calendar shows the new holiday.

---

## P9 — My Attendance calendar (`pages/attendance.js`, `features/attendanceRenderer.js`)

### 9.1 Attendance status badges
* A small pill in the top-right corner of each day cell: **P** green `#16a34a`, **A** red `#dc2626`, **HL** amber `#f59e0b`. Other existing codes (L, WO, INL, CO, etc.) keep their current styles.
* Fix the legend: line 355 currently says "HL – Half day / Holiday". Change it to "HL – Half Leave" and keep INL for holidays, so HL means only one thing.
* Badge colours come from CSS variables, so light and dark modes match. `aria-label="Present"` etc.

### 9.2 Task indicators
* **New API** `GET /api/my-tasks/calendar?from=YYYY-MM-DD&to=YYYY-MM-DD` (and `employee_id` for managers viewing a report). It returns per date: `{completed:[ids], overdue:[ids], due:[ids], active:[ids]}`, built from **real task rows** (`assignedto = employee`, both categories):
  * **Green ✔** on the `completedon` date (covers "created and completed the same day").
  * **Red ●** on dates **after `duedate`** while not done (shown on today and on the due date cell with a red outline). Rule: **overdue only if `duedate < today` and status ≠ done.** A task is never overdue just because it was created and not finished that day.
  * **Blue ●** on the due date for open, not-yet-overdue tasks.
  * Multi-day tasks: a thin bar from `startdate` (or `assigneddate`/`created_at`) to `duedate`/`completedon`, at most 3 dots + "+N" per cell.
* **Clicking a date** opens a side panel: that date's attendance (check-in/out, hours, status), the holiday (if any) and the task list grouped by Completed / Due / Overdue / In progress, each linking to the task drawer in Projects.
* Data is loaded once per visible month (one request) and cached per month.

### 9.3 Festival icons (dynamic, not hardcoded per festival)
* `utils/holidayIcons.js`: an ordered **keyword → icon** table, plus a fallback per `holidaytype`:
  `diwali|deepavali → 🪔 / fa-fire-flame-curved` · `pongal|sankranti → pot/sugarcane (inline SVG)` · `christmas → fa-tree` · `new year → fa-champagne-glasses` · `independence|republic → 🇮🇳 flag SVG` · `holi → fa-palette` · `eid|ramzan|bakrid → fa-moon` · `good friday|easter → fa-cross` · `gandhi → fa-dove` · `ganesh|vinayak → fa-om` · `ayudha|vijaya|dussehra|navratri → fa-om` · `labour|may day → fa-helmet-safety` · fallback by type: national → flag, festival → fa-star, default → fa-calendar-day.
  `crc6f_iconkey` (P8) overrides the match.
* Cell look: a subtle tinted background (6–8 % opacity), a 14 px icon + holiday name (1 line, ellipsis, tooltip). No animations or big images, so the calendar stays readable. Uses inline SVG / Font Awesome (already loaded). No image files are stored.
* The holiday section under the calendar (`#holiday-section`) shows the same icons.

### 9.4 Tests
A month with P/A/HL days, a holiday, a task completed the day it was created, an overdue task, a multi-day task → the expected marks; a task due tomorrow that is unfinished today is **not** red; clicking a date lists the right tasks; dark and light modes; mobile cell layout.

---

## P10 — Regression, validation and report

### 10.1 Automated
* `pytest backend/tests agents/tests`: the baseline count + new tests, all passing.
* New test files: `test_permission_compensation.py`, `test_project_assignment_flow.py`, `test_holiday_bulk.py`, `test_inactive_scope.py`, `test_task_calendar.py`.
* `npm run build` (Vite) with no errors; check the browser console on every touched page.

### 10.2 Manual checklist (spec §9)
**UI/UX:** VTAB look followed · spacing/typography consistent · responsive at 375 / 768 / 1366 / 1920 · the collapsible sidebar works and is remembered · no overlapping or clipped UI (except the intended ellipsis).
**Functional:** Team Timesheet search across views + Excel export · Clients hidden, data intact · Real-Time workflow · Internal workflow · contributor assignments · My Tasks sync both ways · calendar P/A/HL · task-date mapping · dynamic holiday icons · bulk holiday upload (CSV, Excel, image) with preview & no unintended overwrite · Active/Inactive filter + inactive hidden app-wide (except Login Activity) · Permission Monitor statuses correct · checkout compensation → Present · admin correction + audit log · no "Superadmin" text anywhere.
**Backend/DB:** relationships/FKs intact · no duplicate projects/tasks/contributors/holidays · existing assignments kept · role-based access checked per new endpoint · CRUD for projects, tasks, versions, holidays, permissions · production data unaffected (all SQL additive, verified on staging first) · audit rows written for admin corrections and holiday batches.

### 10.3 Deliverable: `19_OFFICEHUB360_ENHANCEMENTS_CLOSURE_REPORT.md`
Features implemented · UI changes · bugs fixed (with root cause) · DB changes (link to Appendix A) · tests run + results · known limitations / pending items (e.g. login of inactive users, the optional location-unique holiday constraint, anything found by the read-only assignment check).

### 10.4 Deployment order
1. Run Appendix A on **staging** Supabase → deploy the branch to staging → full checklist.
2. Run the `verify_project_assignments.py` report on production (read-only) and review it.
3. Run Appendix A on **production** → deploy (`deploy/hr-agent-officetool/deploy.sh`) → restart the backend, agents and socket services → smoke test.
4. Rollback: revert the code. The added columns/tables are harmless if the old code runs against them.

---

## Appendix A — Supabase SQL (run once in the SQL editor; idempotent, additive only)

```sql
-- =====================================================================
-- OfficeHub360 Dec-2026 enhancements  ·  run BEFORE deploying the code
-- Safe to re-run. Adds things only: no DROP / RENAME of existing data.
-- =====================================================================
BEGIN;

-- ---------- A1. Permission compensation tracking (P1) ----------
ALTER TABLE crc6f_permissions
  ADD COLUMN IF NOT EXISTS crc6f_compensatedhours     NUMERIC(5,2) DEFAULT 0,
  ADD COLUMN IF NOT EXISTS crc6f_compensationstatus   VARCHAR(30)  DEFAULT 'pending',
  ADD COLUMN IF NOT EXISTS crc6f_compensationdeadline DATE,
  ADD COLUMN IF NOT EXISTS crc6f_lastcompensationcheck TIMESTAMPTZ;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_perm_comp_status') THEN
    ALTER TABLE crc6f_permissions ADD CONSTRAINT chk_perm_comp_status
      CHECK (crc6f_compensationstatus IN ('not_required','pending','partial','completed','overdue','cancelled'));
  END IF;
END $$;

-- Backfill (never stores 'overdue'; that is computed at read time)
UPDATE crc6f_permissions SET
  crc6f_compensationdeadline = COALESCE(crc6f_compensationdeadline,
        CASE WHEN crc6f_compensationmode = 'today' THEN crc6f_date ELSE crc6f_makeupdate END),
  crc6f_compensatedhours = CASE WHEN crc6f_compensated THEN crc6f_compensationhours
                                ELSE COALESCE(crc6f_compensatedhours,0) END,
  crc6f_compensationstatus = CASE
        WHEN crc6f_status ILIKE 'cancel%' OR crc6f_status ILIKE 'reject%' THEN 'cancelled'
        WHEN COALESCE(crc6f_compensationmode,'none') = 'none'
             OR COALESCE(crc6f_compensationhours,0) <= 0                 THEN 'not_required'
        WHEN crc6f_compensated                                            THEN 'completed'
        ELSE 'pending' END
WHERE crc6f_lastcompensationcheck IS NULL;

CREATE INDEX IF NOT EXISTS idx_crc6f_permissions_compstatus   ON crc6f_permissions(crc6f_compensationstatus);
CREATE INDEX IF NOT EXISTS idx_crc6f_permissions_compdeadline ON crc6f_permissions(crc6f_compensationdeadline);

CREATE TABLE IF NOT EXISTS crc6f_permission_compensation_log (
  id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  permission_id   UUID NOT NULL REFERENCES crc6f_permissions(crc6f_permissionid) ON DELETE CASCADE,
  employee_id     VARCHAR(50) NOT NULL,
  event_type      VARCHAR(30) NOT NULL
                  CHECK (event_type IN ('auto_checkout','scheduler','admin_correction','recalculate')),
  hours_credited  NUMERIC(5,2) DEFAULT 0,
  before_json     JSONB,
  after_json      JSONB,
  reason          TEXT,
  performed_by    VARCHAR(50),
  created_at      TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_perm_comp_log_perm ON crc6f_permission_compensation_log(permission_id);
CREATE INDEX IF NOT EXISTS idx_perm_comp_log_emp  ON crc6f_permission_compensation_log(employee_id);
ALTER TABLE crc6f_permission_compensation_log ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename='crc6f_permission_compensation_log'
                 AND policyname='Allow full access to crc6f_permission_compensation_log') THEN
    CREATE POLICY "Allow full access to crc6f_permission_compensation_log"
      ON crc6f_permission_compensation_log FOR ALL USING (true);
  END IF;
END $$;

-- ---------- A2. Inactive employees (P3) ----------
-- crc6f_table12s.crc6f_activeflag already exists (+ index). Normalise NULLs to active.
UPDATE crc6f_table12s SET crc6f_activeflag = TRUE WHERE crc6f_activeflag IS NULL;

-- ---------- A3. Projects: category, task dates, versions (P6/P7) ----------
ALTER TABLE crc6f_hr_projectheaders
  ADD COLUMN IF NOT EXISTS crc6f_projectcategory VARCHAR(20) NOT NULL DEFAULT 'realtime';
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_project_category') THEN
    ALTER TABLE crc6f_hr_projectheaders ADD CONSTRAINT chk_project_category
      CHECK (crc6f_projectcategory IN ('realtime','internal'));
  END IF;
END $$;
CREATE INDEX IF NOT EXISTS idx_projectheaders_category ON crc6f_hr_projectheaders(crc6f_projectcategory);

ALTER TABLE crc6f_hr_taskdetailses
  ADD COLUMN IF NOT EXISTS crc6f_startdate       DATE,
  ADD COLUMN IF NOT EXISTS crc6f_completedon     TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS crc6f_projectcategory VARCHAR(20),
  ADD COLUMN IF NOT EXISTS crc6f_versionid       VARCHAR(50);

UPDATE crc6f_hr_taskdetailses t SET crc6f_projectcategory = p.crc6f_projectcategory
FROM crc6f_hr_projectheaders p
WHERE t.crc6f_projectid = p.crc6f_projectid AND t.crc6f_projectcategory IS NULL;

UPDATE crc6f_hr_taskdetailses
SET crc6f_completedon = COALESCE(updated_at, created_at)
WHERE crc6f_completedon IS NULL
  AND lower(crc6f_taskstatus) IN ('done','completed','complete','closed');

CREATE OR REPLACE FUNCTION trg_task_completedon() RETURNS trigger AS $$
BEGIN
  IF lower(COALESCE(NEW.crc6f_taskstatus,'')) IN ('done','completed','complete','closed') THEN
    IF NEW.crc6f_completedon IS NULL THEN NEW.crc6f_completedon := CURRENT_TIMESTAMP; END IF;
  ELSE
    NEW.crc6f_completedon := NULL;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS task_completedon ON crc6f_hr_taskdetailses;
CREATE TRIGGER task_completedon BEFORE INSERT OR UPDATE OF crc6f_taskstatus
  ON crc6f_hr_taskdetailses FOR EACH ROW EXECUTE FUNCTION trg_task_completedon();

CREATE INDEX IF NOT EXISTS idx_tasks_assignee_due   ON crc6f_hr_taskdetailses(crc6f_assignedto, crc6f_duedate);
CREATE INDEX IF NOT EXISTS idx_tasks_completedon    ON crc6f_hr_taskdetailses(crc6f_completedon);
CREATE INDEX IF NOT EXISTS idx_tasks_category       ON crc6f_hr_taskdetailses(crc6f_projectcategory);

CREATE TABLE IF NOT EXISTS crc6f_hr_projectversions (
  crc6f_hr_projectversionid UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  crc6f_versionid   VARCHAR(50) UNIQUE NOT NULL,
  crc6f_projectid   VARCHAR(50) NOT NULL REFERENCES crc6f_hr_projectheaders(crc6f_projectid) ON DELETE CASCADE,
  crc6f_versionname VARCHAR(200) NOT NULL,
  crc6f_sectiontype VARCHAR(20) NOT NULL DEFAULT 'next'
                    CHECK (crc6f_sectiontype IN ('current','next','closed')),
  crc6f_sortorder   INTEGER DEFAULT 0,
  created_by        VARCHAR(50),
  metadata          JSONB,
  created_at        TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
  updated_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_projectversions_project ON crc6f_hr_projectversions(crc6f_projectid);
ALTER TABLE crc6f_hr_projectversions ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename='crc6f_hr_projectversions'
                 AND policyname='Allow full access to crc6f_hr_projectversions') THEN
    CREATE POLICY "Allow full access to crc6f_hr_projectversions"
      ON crc6f_hr_projectversions FOR ALL USING (true);
  END IF;
END $$;
DROP TRIGGER IF EXISTS update_crc6f_hr_projectversions_updated_at ON crc6f_hr_projectversions;
CREATE TRIGGER update_crc6f_hr_projectversions_updated_at
  BEFORE UPDATE ON crc6f_hr_projectversions FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- ---------- A4. Holidays (P8) ----------
ALTER TABLE crc6f_hr_holidayses
  ADD COLUMN IF NOT EXISTS crc6f_holidaytype   VARCHAR(30) DEFAULT 'public',
  ADD COLUMN IF NOT EXISTS crc6f_location      VARCHAR(100) DEFAULT 'All',
  ADD COLUMN IF NOT EXISTS crc6f_iconkey       VARCHAR(40),
  ADD COLUMN IF NOT EXISTS crc6f_source        VARCHAR(20) DEFAULT 'manual',
  ADD COLUMN IF NOT EXISTS crc6f_uploadbatchid VARCHAR(50);
UPDATE crc6f_hr_holidayses SET crc6f_year = EXTRACT(YEAR FROM crc6f_date)::int WHERE crc6f_year IS NULL;

CREATE TABLE IF NOT EXISTS crc6f_holiday_upload_batches (
  batch_id      VARCHAR(50) PRIMARY KEY,
  uploaded_by   VARCHAR(50),
  source_type   VARCHAR(20) CHECK (source_type IN ('csv','excel','image','pdf')),
  file_name     VARCHAR(255),
  rows_total    INTEGER DEFAULT 0,
  rows_created  INTEGER DEFAULT 0,
  rows_updated  INTEGER DEFAULT 0,
  rows_skipped  INTEGER DEFAULT 0,
  created_at    TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
ALTER TABLE crc6f_holiday_upload_batches ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename='crc6f_holiday_upload_batches'
                 AND policyname='Allow full access to crc6f_holiday_upload_batches') THEN
    CREATE POLICY "Allow full access to crc6f_holiday_upload_batches"
      ON crc6f_holiday_upload_batches FOR ALL USING (true);
  END IF;
END $$;

COMMIT;

-- ---------- A4 (OPTIONAL) location-specific holidays on the same date ----------
-- Run ONLY if different locations need different holidays on the same day.
-- ALTER TABLE crc6f_hr_holidayses DROP CONSTRAINT IF EXISTS uq_holiday_date;
-- ALTER TABLE crc6f_hr_holidayses ADD CONSTRAINT uq_holiday_date_location UNIQUE (crc6f_date, crc6f_location);

-- ---------- Verification queries ----------
-- SELECT crc6f_compensationstatus, count(*) FROM crc6f_permissions GROUP BY 1;
-- SELECT crc6f_projectcategory, count(*) FROM crc6f_hr_projectheaders GROUP BY 1;
-- SELECT count(*) FILTER (WHERE crc6f_completedon IS NOT NULL) AS completed_tasks FROM crc6f_hr_taskdetailses;
-- SELECT crc6f_holidaytype, crc6f_location, count(*) FROM crc6f_hr_holidayses GROUP BY 1,2;
```

> Before running: check that `uuid_generate_v4()` and `update_updated_at_column()` exist (both are used in `supabase_schema.sql`, so they should). The `crc6f_permissions` FK target `crc6f_permissionid` is the table's UUID PK.

---

## Appendix B — Files touched (by phase)

| Phase | Backend | Frontend |
|---|---|---|
| P0 | `backend/employee_scope.py` (new), `deploy/id.env.template` | `features/featureFlags.js` (new), `utils/activeEmployees.js` (new) |
| P1 | `backend/permission.py`, `backend/unified_server.py` (checkout), `agents/specialists/permission.py`, `agents/learning/adapters/permission.py`, `backend/tests/test_permission_compensation.py` | `pages/adminDashboard.js`, `features/permissionApi.js`, `pages/permission.js`, `features/timer.js` / `features/attendanceApiV2.js` (toast) |
| P2 | env flag only | `components/layout.js`, `router.js`, `pages/projects.js`, `features/assistant/*` |
| P3 | `unified_server.py` employee routes, `project_contributors.py`, `project_tasks.py`, `timesheet_routes.py`, `time_tracking.py`, `chats.py`, schedulers, `agents/db/*_repo.py` | `pages/employees.js`, `features/employeeApi.js`, all pickers (projects, chats, meet, assets, team, leave, permission) |
| P4 | `agents/delivery/templates.py`, `agents/core/prompts.py` (text only) | `utils/roleLabel.js` (new) + the 20 files listed in P4 |
| P5 | — | `pages/shared.js` (team timesheet) |
| P6 | `project_tasks.py`, `project_contributors.py`, `project_boards.py`, `unified_server.py` (projects, My Tasks), `verify_project_assignments.py` (new), tests | `features/*projects api*` |
| P7 | PDF export endpoint (if server side) | `pages/projects.js`, `features/projectsVtab.css` (new) |
| P8 | `unified_server.py` holidays routes, `holidays_backend.py`, `ai_gemini.py` (`extract_holidays_from_image`), `requirements.txt` (`openpyxl` if missing) | `pages/holidays.js`, `features/holidaysApi.js`, `public/holiday_template.csv` |
| P9 | `/api/my-tasks/calendar` route | `pages/attendance.js`, `features/attendanceRenderer.js`, `utils/holidayIcons.js` (new) |
| P10 | — | `19_OFFICEHUB360_ENHANCEMENTS_CLOSURE_REPORT.md` |
