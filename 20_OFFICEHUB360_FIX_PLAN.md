# 20 · OfficeHub360 December enhancements: fix plan

Follows: `19_OFFICEHUB360_ENHANCEMENTS_CLOSURE_REPORT.md` · Branch: `feature/officehub360-dec-enhancements` · Date: 17 Dec 2026

This plan covers the problems found when the branch was opened on `localhost:3000` with real data:

1. The website gets stuck (pages stop loading).
2. My Attendance: a Present day only gets a small green "P" pill. The whole box should be green.
3. My Attendance: the task marks (✔, red/blue dots, progress bar) never appear.
4. Projects → Real-Time Projects: you can't create a version.
5. Internal Works: move Internal Works out of Projects into its own navigation section below Projects (keeping internal work project creation and task creation unchanged).

Each item says what was checked in the code, the likely cause, the fix, and how to check it. **Confirmed** means it was read in the code. **Suspected** means it still has to be proven on the running app.

---

## 0. Do these first (they explain several symptoms at once)

| # | Step | Why |
|---|---|---|
| 0.1 | **Restart the backend** (`backend/unified_server.py`) from this branch. | The new routes (`/api/my-tasks/calendar`, `/api/projects/<id>/versions`, holiday bulk) are only registered at start-up (`unified_server.py:174-177`). A backend started before the checkout returns 404 for all of them, so there are no task marks, no version sections and an empty workspace. |
| 0.2 | **Run `sql/018_officehub360_enhancements.sql` in Supabase** (staging first). | Without it, `crc6f_hr_projectversions` doesn't exist, so choosing Current or Closed for a version fails. Category, completed-on and the holiday columns are also missing. |
| 0.3 | `pip install openpyxl` in the backend environment. | Needed for Excel holiday upload (`backend/requirements.txt`). |
| 0.4 | Hard-reload the browser (Ctrl+Shift+R) and stop/start `npm run dev`. | The new CSS files (`features/attendanceCalendar.css`, `features/projectsVtab.css`) are imported by JS modules, so a stale Vite cache can serve old styles. Also check that `localhost:3000` is the Vite dev server and not an old `dist/` build. |

After 0.1–0.4, open DevTools → **Network** and **Console** and keep them open for the checks below.

---

## 1. The website gets stuck

**Status: suspected. Needs the Network tab to confirm.**

### What was checked
* `GET /api/my-tasks/calendar` (`backend/projects_extra.py:209`) reads **every project and every task** (`_q(project_rules.PROJECTS)` and `_q(project_rules.TASKS)`) on each call, then filters in Python. My Attendance calls it once for each month you open.
* The VTAB workspace (`pages/projects.js:4800`, `loadWorkspaceDates`) loads versions, then `GET /projects/<id>/versions`, which calls `project_rules.project_tasks()` and goes through all of the project's tasks once per board.
* Board create (`backend/project_boards.py:443`) posts with `timeout=15` and can retry, so it can take up to about 30 s before an error appears.
* Fetches in the new code have no timeout or abort. If the backend hangs, the page shows "Loading…" with no way out.

### Likely causes, most likely first
1. The backend was not restarted (step 0.1). The new calls get 404 or HTML. `res.json()` then fails and some screens stay on their loading state.
2. Full-table reads of tasks and projects on large data (calendar and versions) block the single-threaded Flask dev server, so **every other request waits behind them**. This is what makes the whole site feel stuck, not just one page.
3. The socket/agents services are not running and the top bar keeps retrying (less likely; check the console for repeated `ws://` errors).

### Fix
1. **Backend: filter tasks in the database, not in Python.**
   * `my_tasks_calendar`: query tasks with `crc6f_assignedto ILIKE '%<employee>%'` (then keep the exact-ID check in Python), and limit by date: `due_date >= from OR completed_on >= from OR start_date <= to`.
   * Read only the hidden project IDs (`statecode != 0`), not all project columns.
   * `list_versions`: read tasks once with `crc6f_projectid = <code>` and group them by board in one pass (a dict), instead of filtering the full list once per board.
2. **Backend: allow parallel requests.** Run Flask with `threaded=True`, or run it under gunicorn/waitress with more than one worker, so one slow call can't block the rest.
3. **Front end: never wait forever.** Add a fetch helper with `AbortController` and a 20 s timeout, used by `fetchTaskCalendar`, `loadWorkspaceDates` and the version modal. On timeout, show "Could not load. Retry" instead of a spinner.
4. **Front end: task marks must not hold up the calendar.** `decorateAttendanceCalendar` already runs after the grid is drawn. Keep it that way, and make sure a failure only logs a warning.

### How to check
* Network tab: no request stays "pending" for more than 20 s. `/api/my-tasks/calendar` returns in under 1 s for one month.
* While My Attendance loads, open another page: it loads without waiting.

---

## 2. My Attendance: the whole box should be green for P

**Status: confirmed. This was never built.** P9 added only a corner pill (`attendancePillHTML`, `features/attendanceCalendar.js`). The cell itself is unchanged: `.status-p` in `index.css:6770` colours only the text green.

### Fix
1. In `pages/attendance.js` (My Attendance loop, around the `calendarCells.push(...)` added in P9), add a status class to the cell:
   ```js
   const code = attendancePillCode(dayData);           // 'P' | 'A' | 'HL' | ''
   const statusCls = code ? `day-${code.toLowerCase()}` : '';
   // <div class="calendar-day ${statusCls} ...">
   ```
   Also add `day-leave` when `dayData.leaveType` is set (CL/SL/CO) and `day-off` for DO, so every kind of day has its own colour.
2. In `features/attendanceCalendar.css`, add the fills (use CSS variables so dark mode works):
   ```css
   .my-attendance-grid .calendar-day.day-p  { background: var(--att-p-bg, #e8f8ee); border-color: var(--att-p-border, #86efac); }
   .my-attendance-grid .calendar-day.day-a  { background: var(--att-a-bg, #fdecec); border-color: #fca5a5; }
   .my-attendance-grid .calendar-day.day-hl { background: var(--att-hl-bg, #fff6e0); border-color: #fcd34d; }
   .my-attendance-grid .calendar-day.day-leave { background: #eef4ff; }
   body.dark-theme .my-attendance-grid .calendar-day.day-p  { --att-p-bg: rgba(34,197,94,.14); --att-p-border: rgba(34,197,94,.45); }
   /* same for a / hl */
   ```
   Add a 3 px coloured left border so the status still shows when the cell is selected or hovered.
3. Keep the holiday tint (`has-holiday`) stronger than the status fill: a holiday on a weekday stays orange.
4. Update the legend chips under the calendar so their backgrounds match the cell fills.

### How to check
1–16 Dec in the screenshot: every P day is a green box, 17 Dec (HL) is amber, 10 Dec (CL/LOP) uses the leave colour, and DO days stay grey. Check light and dark mode, and a 375 px width.

---

## 3. My Attendance: task marks don't appear

**Status: code is present. Cause suspected; check in this order.**

The code is there: `decorateAttendanceCalendar` → `fetchTaskCalendar` → `GET /api/my-tasks/calendar?from&to&employee_id`. The global fetch wrapper (`index.js:322`) adds the `Authorization` header, so sign-in is not the problem.

### Check in this order
1. **Network tab** on My Attendance: is there a request to `/api/my-tasks/calendar`?
   * **No request:** the decorator didn't run. `myCalendarContext` is only set in the `mode === 'my'` branch. Check that `.my-attendance-grid` exists in the drawn page (the selector in `pages/attendance.js` must match the grid's class name exactly).
   * **404:** the backend wasn't restarted (step 0.1).
   * **401/403:** the token in storage is old. Sign out and sign in again.
   * **500:** read the `error` text. The usual one before 018 is a missing column (`crc6f_completedon` / `crc6f_startdate`). Run step 0.2, or make `build_task_calendar` fall back to `crc6f_duedate` / `modifiedon` when a column is missing.
   * **200 with `"days": {}`:** there are no tasks for you this month. Go to step 2.
2. **Data:** the endpoint only shows tasks where `crc6f_assignedto` contains **exactly** your employee ID (P6 exact match: `EMP01` ≠ `EMP010`). If tasks are assigned by **name or email**, or the IDs have different spacing or case, nothing matches. Run `python backend/verify_project_assignments.py --json report.json` (read-only) to list tasks whose assignee doesn't match an employee ID.
3. **Dates:** a task needs a due date, a start date or a completed-on date inside the month. Tasks with none of these are skipped.
4. **Hidden by status:** tasks in projects with `statecode != 0` (deleted or inactive) are dropped on purpose.

### Fix (whatever the cause above)
* If the call fails, show one small line under the calendar, "Task marks unavailable: <reason>", instead of failing silently. Today the error is only caught, so the user sees nothing.
* If tasks are stored by name or email, add a matching fallback in `project_rules.assigned_to_matches` (match the employee's email or full name too, exact and case-insensitive).
* Add a legend row for the marks: "✔ completed · ● due · ● overdue · ▬ in progress".

### How to check
Assign a test task to yourself, due tomorrow. A blue dot appears on that date. Mark it done: a green ✔ appears today. Click the date: the side panel lists the task.

---

## 4. Projects → Real-Time: can't create versions

**Status: partly confirmed. Need the exact error message the user sees.**

Flow: **Version** button (`pages/projects.js:4971`, shown only when `category === "realtime" && canCreateBoards`) → `showVersionModal` → `POST /api/projects/<id>/boards` (`backend/project_boards.py:443`) → if a section other than Upcoming was picked, `PUT /api/projects/<id>/versions/<vid>/section`.

### Problems found
| # | Problem | Type | Effect |
|---|---|---|---|
| 4.1 | The **Version** button only appears when `canCreateBoards` is true (`canManage || isTeamLead`). | Confirmed | An employee who is neither sees no button, which looks like "can't create". |
| 4.2 | The section call needs **manager or admin** (`_require_manager`, `projects_extra.py:34`). A team lead can create the board but gets "Only a manager or admin can do this" when they pick Current. | Confirmed | Version is created, a warning toast appears, and the version shows under Upcoming. |
| 4.3 | Before the 018 SQL, picking **Current** or **Closed** returns "Version sections need the 018 database update". | Confirmed | Same as 4.2. |
| 4.4 | `update_date_saved = F_UPDATE_DATE not in payload` (`project_boards.py`, `add_board`) is **backwards**. When a date is given it reports `false`, so the UI says "Version saved without its date. Run the migration…" even when the save worked. | Confirmed bug | Misleading warning that looks like a failure. |
| 4.5 | The board insert goes to `{DATAVERSE_BASE}…/{ENTITY_SET_BOARDS}` with `crc6f_status` / `crc6f_updatedate`. If those columns are missing in Supabase, the retry removes them. Any **other** error returns `400` with the raw response text. | Suspected | `alert("❌ <raw error>")`, the most likely "can't create". |
| 4.6 | A board name that already exists in the project returns `409 "Board 'X' already exists"`. | Confirmed by design | Fails when the same name is used twice (for example "v1.0"). |
| 4.7 | The app closes any modal on an outside click (`attachOutsideClickClose`), so clicking next to the modal loses the form. | Confirmed | Looks like nothing happened. |

### Fix
1. `project_boards.py`: change 4.4 to `update_date_saved = bool(body.get("update_date"))`, and set it to `False` only in the branch that removes `F_UPDATE_DATE`.
2. `project_boards.py`: return a readable error instead of the raw response text (parse `message` / `details` from the Supabase/Dataverse JSON). Log the full text on the server.
3. `projects_extra.py`: let the **project's team lead** set sections too. Replace `_require_manager()` in `set_version_section` with a check that allows admins, managers, and the project's lead or contributors with the lead role (the same rule as `canCreateBoards`).
4. `pages/projects.js`:
   * Keep the modal open on errors and show the error inside it, not as an `alert`.
   * Pass `closeOnOutside: false` (add the option to `renderModal`) for the version modal and the holiday bulk preview.
   * Disable the Save button while saving, so a double-click can't create two boards.
5. Run step 0.2 so sections are saved.

### How to check
As admin, team lead and manager: create "v1.0" as Current, then "v1.1" as Upcoming, then promote v1.1. v1.0 moves to Closed with no warning toast. Creating "v1.0" again shows the duplicate message inside the modal.

---

## 5. Internal Works: separate section below Projects

**Status: new layout change (no functionality change).** Today **Internal Works** sits inside **Time Tracker → Projects** (`#/time-projects`) as a category tab next to **Real-Time Projects** (`CATEGORIES` in `features/projectsVtab.js:4-7`, rendered via `vt-cat-tabs` in `pages/projects.js:5727-5729`). Move it to its own menu section directly below **Projects** while keeping all internal project/category creation and internal task creation behaviour identical.

### Scope and files
1. **Navigation (`components/layout.js`):**
   * Inside the **Time Tracker** submenu (`components/layout.js:62-68`), add **Internal Works** directly below **Projects** (`#/time-projects`):
     ```html
     ${canViewApplication('time_projects') ? '<li><a href="#/time-internal-works" class="nav-link" data-page="time-internal-works">Internal Works</a></li>' : ''}
     ```
   * Gate it with `canViewApplication('time_projects')` (same permission key as Projects) so existing role access stays unchanged.
2. **Router (`router.js`):**
   * Register `"/time-internal-works"` (`router.js:47`, right below `"/time-projects"`) pointing to `renderInternalWorksRoute` in `pages/projects.js` (and support optional `?id=<projectId>` deep links).
3. **Projects page (`pages/projects.js`):**
   * Add `renderInternalWorksRoute` alongside `renderProjectsRoute` (`pages/projects.js:5801`). Both call `renderProjectsWorkspace`, passing the forced mode (`"realtime"` for Projects, `"internal"` for Internal Works) instead of switching via `vt-cat-tabs`.
   * Remove the `Real-Time Projects | Internal Works` switcher (`vt-cat-tabs`) from the left rail when rendered in dedicated mode.
   * Update the page title / topbar title to `"Projects"` on `#/time-projects` and `"Internal Works"` on `#/time-internal-works`.
   * If a deep link `#/time-projects?id=...` points to a project whose `category === "internal"`, render it in Internal Works mode (or redirect to `#/time-internal-works?id=...`) so existing links keep working.
4. **Preserve internal work project & task creation unchanged:**
   * **Internal category / project creation:**
     * Keep `+ New` (`#pw-add-project` → `showProjectModal({ category: "internal" })`, defaulting `#pj-category` to `"internal"` and posting to `POST /api/projects`).
     * Keep **Create default categories** (`#vt-default-cats` → `createDefaultInternalCategories()` → `POST /api/projects/internal/default-categories` in `backend/projects_extra.py:125-152`).
     * Keep `Active` / `Inactive` filter tabs, left rail collapse, and `Dates` rail (`loadWorkspaceDates`).
   * **Internal task creation & management:**
     * Keep `+ New Task` (`#vt-add-task` → `openWorkspaceTaskForm(projectId, ...)`, posting to `POST /api/tasks`).
     * Keep `renderInternalBlock` (`pages/projects.js:5121-5155`), inline status dropdown (`patchTask`), task edit modal (`showWorkspaceTaskEdit`), Contributors & Insights links (`#/time-projects?id=...&tab=contributors|details`), search (`#vt-search`), Export PDF (`#vt-export`), and Refresh (`#vt-refresh`).
   * **Backend & database:** No backend API or schema changes beyond step 0.2 (`sql/018_officehub360_enhancements.sql`, which adds `crc6f_projectcategory`).

### How to check
* Under **Time Tracker**, **Internal Works** appears right below **Projects**.
* Clicking **Projects** (`#/time-projects`) shows only Real-Time Projects (no Internal Works tab inside it).
* Clicking **Internal Works** (`#/time-internal-works`) shows the Internal Works rail with `Active` / `Inactive`, **+ New**, and **Create default categories**.
* Creating an internal category via **Create default categories** or **+ New**, and creating/editing/updating tasks via **+ New Task** and the table status dropdown, work identically to before (after running step 0.2).

---

## 6. Order of work

| Step | Work | Size |
|---|---|---|
| 1 | Section 0 (restart, SQL on staging, openpyxl, clear cache) | 15 min |
| 2 | Item 4 fixes 4.1–4.7 (version create) | ½ day |
| 3 | Item 1 (query filtering, `threaded=True`, fetch timeouts) | ½ day |
| 4 | Item 3 checks + error line + legend | 2 h |
| 5 | Item 2 (green and coloured cells) | 2 h |
| 6 | Item 5 (separate Internal Works section below Projects) | ½ day |
| 7 | Retest: `pytest backend/tests`, `npm run build`, browser check with **real staging data** (not the mocked API used in report 19) | ½ day |

## 7. What report 19 missed
* The browser check used an **in-page mocked API**. That is why "stuck", empty task marks and failed version saves were never seen. The next check must run against the real backend with staging data.
* "Green box for P" was in the request but not in plan 18's scope (added here as item 2). Moving Internal Works into its own section below Projects is added as item 5.

## 8. Information still needed from you
1. The exact message shown when version creation fails, and your role (admin, manager or team lead).
2. The Network tab entries for `/api/my-tasks/calendar` and any request stuck on "pending" when the site hangs.
3. Whether the backend was restarted, and whether the 018 SQL was run, before testing.
