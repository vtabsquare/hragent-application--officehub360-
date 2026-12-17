# 19 · OfficeHub360 December enhancements: closure report

Plan: `18_OFFICEHUB360_ENHANCEMENTS_PLAN.md` · Branch: `feature/officehub360-dec-enhancements` (from `b5456ab`) · Date: 17 Dec 2026

**Status:** P0–P10 are built, committed on the branch, and tested with made-up data. Nothing has been run against a real database. **Before you deploy, run `sql/018_officehub360_enhancements.sql` (Appendix A) in Supabase, on staging first.** Until then, the code falls back to the old columns wherever a new one is missing. The branch is not pushed.

---

## 1. What was built, phase by phase

| Phase | Result | Commit |
|---|---|---|
| P0 Preparation | Feature flags (`features/featureFlags.js`), active-employee helpers (front and back), `sql/018_…sql`, env switches `FEATURE_CLIENTS_SECTION`, `PERMISSION_COMP_TOLERANCE_MIN` | `2eafc17` |
| P1 Permission Monitor bug + admin correction | One status function, credit at checkout, admin review/correct/recalculate with an audit log, new badges | `845a6b2` |
| P2 Clients hidden | Nav, route and project form hide Clients behind `CLIENTS_SECTION=false`. Data, API and each project's saved client are kept | `96fb5b5` |
| P3 Active/Inactive | Employees page has an Active / Inactive / All filter. Inactive employees are left out of dashboards, lists, schedulers and chat search, but still show in the Admin Login Activity monitor | `7b7bee6` |
| P4 "Superadmin" label | Users now see "Admin (full access)". Role codes (`L5`) and identifiers are unchanged | `65ddc38` |
| P5 My Team Timesheet | Centred month bar, Excel icon button, search by name/ID/email/department that keeps working across months | `3406fbd` |
| P6 Projects backend | Real-Time / Internal category, assignment rules, completed-on date, exact-ID My Tasks matching, soft delete, version sections, starter internal categories, task calendar API, read-only assignment check | `a1dfe46`, `ca4222b` (some P6 server edits landed in `7b7bee6`) |
| P7 VTAB Tracker UI | Projects workspace restyled as the tracker (details in §2) | `0a3105a`, `5c00b33` |
| P8 Holidays | Bulk upload from CSV, Excel, picture or PDF with a preview; richer holiday records; keyword icons | `e67ea2d` |
| P9 My Attendance calendar | P/A/HL pills, "HL – Half Leave" legend, holiday icons, task marks, date side panel | `7ceb965` |
| P10 Regression + report | Tests below, browser check with a mocked API, this report | — |

70 files changed (+6,002 / −444).

## 2. UI changes

* **Admin Dashboard → Permission Compensation:** status chips (Pending, Partial, Completed, Overdue, Cancelled), columns for owed, compensated and remaining, and filter chips. A **Review** modal shows the record and its history and offers **Recalculate** and **Save correction** (a reason is required). The employee's own permission page shows the same badge and the remaining time. Checkout shows a toast such as "2h permission compensated, today marked Present".
* **Employees:** Active / Inactive / All segment with counts (kept in `?status=`).
* **My Team Timesheet:** search with a clear (×) button, result count and "Jump to employee". The rows redraw without a refetch when the month changes. The month bar is centred, there is a green Excel icon button, and the header stacks below 900 px.
* **Projects (VTAB Tracker):**
  * Top bar: search, Table | Board, Export PDF, Refresh.
  * Category tabs Real-Time Projects | Internal Works. Each tab remembers its last project.
  * The projects and dates rails collapse to a 56 px strip with the chevron or the `[` key, and the choice is saved. Below 1180 px they start collapsed and open as a drawer.
  * Date rail: "All dates", each date with weekday and ISO date, a Today pill and a "+N new" chip. Clicking a date filters the tasks.
  * Header card: release ring, pipeline velocity per phase (Real-Time) or a status mix (Internal), and a priority split with the next-release queue.
  * Version cards in Current / Upcoming / Closed, with Promote to Current, Close, + Task and Edit. Rows get Promote → and Edit on hover. The Current card has phase columns, Upcoming shows Status/Plan, and Closed is read-only.
  * Internal view has the columns # · Task · Owner · Due · Priority · Status.
  * The project form has a Category field. The version modal has a Current / Upcoming / Closed picker.
  * "Create default categories" button for Internal.
  * Board opens the existing Kanban.
* **Holidays:** Type and Location columns with icons. The add/edit form adds type, location, description and an icon override. **Bulk upload** has a drop zone, a "Year for this list" field, a template download (`public/holiday_template.csv`) and an editable preview with a Create / Update / Skip choice per row, "Select all valid", a past-date tick, and red rows that block saving.
* **My Attendance:**
  * P/A/HL corner pills, with colours from CSS variables so dark mode matches.
  * Holiday cells get a tint, an icon and the name.
  * Task marks: ✔ completed, red overdue, blue due, a progress bar, at most 3 dots + "+N".
  * Clicking a date (or Enter on it) opens a side panel with attendance, the holiday and the tasks grouped. The holiday list under the calendar uses the same icons.

## 3. Bugs fixed (with root cause)

1. **Permissions stayed "Overdue" forever (P1).**
   * Cause: overdue was simply `makeup_date < today` for every row not marked compensated. The only code that set "compensated" was a scheduler that needed a full shift plus all owed hours on the makeup day, and checkout never looked at permissions.
   * Fix: `compute_compensation_status()` is now the single source of truth. Overdue only applies when the deadline has passed and time is still owed, and cancelled/rejected permissions are never overdue.
   * Checkout (both `/api/checkout` and v2) credits the time worked after the base shift end, oldest permission first. It never credits the same session twice and never breaks checkout. On completion it upgrades the original day from HL to P.
   * The scheduler is now a safety net that never lowers a credit.
2. **Version modal reloaded the page.** Already there before this work. Save was a click handler on a submit button with no `preventDefault`, and the app has no global guard for that form, so the browser submitted the form and reloaded. It now handles `submit`.
3. **My Tasks matched assignees loosely.** IDs are now matched exactly, so `EMP01` no longer matches `EMP010`. Completed tasks and tasks of deleted projects are left out.
4. **Legend "HL – Half day / Holiday" meant two things.** It now reads "HL – Half Leave", and holidays stay INL.
5. **The calendar grid could run past a phone screen.** It used `repeat(7, 1fr)`, so long cell content widened columns. It now uses `minmax(0, 1fr)`.
6. **"Large" modals were only 640 px.** No style exists for `modal-large`. The bulk-upload modal is widened on its own.

## 4. Database changes

All additive and idempotent: `sql/018_officehub360_enhancements.sql` (= Appendix A of the plan). No DROP or RENAME of existing data.

* **A1** `crc6f_permissions` gets compensated hours, compensation status, deadline and last check, plus a status check and a backfill that never stores "overdue". New `crc6f_permission_compensation_log`.
* **A2/A3** Projects and tasks get category, completed-on, start date and version id. New `crc6f_hr_projectversions` holds the section per board. Soft delete uses the existing `statecode` / `statuscode`.
* **A4** Holidays get type, location, icon key, source and upload batch id. New `crc6f_holiday_upload_batches` audit table. The *optional* `UNIQUE (date, location)` statement is left commented out (see §6).
* `backend/supabase_helper.py` knows the primary keys of the three new tables.

## 5. Tests and checks

| Check | Result |
|---|---|
| `pytest backend/tests` (made-up data, no network) | **483 passed, 2 failed**. Both failures (`test_prompt_box::test_holiday`, `test_gemini_gets_names_of_tables_and_actions_only`) fail the same way on the untouched original code. Before: 436 passed, 2 failed. |
| New test files | `test_permission_compensation.py` (15), `test_inactive_scope.py`, `test_project_assignment_flow.py` (9), `test_task_calendar.py` (7), `test_holiday_bulk.py` (12): all pass |
| `unittest discover agents/tests` | Original code: 351 tests OK (5 skipped). Branch: 350 OK + 1 failure (5 skipped). The failure was mine: the agents now read `crc6f_compensatedhours` and `crc6f_compensationstatus`, but the read-only role SQL (`agents/db/migrations/006_…`) didn't grant them. Fixed in 006 and in 018 (§A1b, applied only if the `agents_readonly` role exists); `test_production` then passes (32 OK). |
| `npm run build` (Vite) | Builds with no errors |
| Browser check | Projects, Internal, Holidays + bulk preview and My Attendance, at 1440 px, 800 px and 375 px and in dark mode, against an **in-page mocked API**. No console errors from these pages. Checked by hand: date filter, search, Promote to Current (the old current version is closed), version create with section, collapse plus `[` key, the bulk-upload blocking rules, and the date side panel. The harness is kept outside the repo at `D:\Claude\portal_enh18\ui_harness_18` (copy it into the project root and open `/_harness/index.html` on the dev server). |

Holiday upload tests cover:
* good, bad and duplicate CSV rows;
* a row left on Skip never overwriting the saved holiday;
* Update only when chosen;
* a second identical upload changing nothing;
* Excel, and a picture with Gemini mocked;
* files over 5 MB and wrong types refused;
* L1 refused.

Calendar tests cover:
* a task completed on the day it was created is green that day;
* overdue only after the due date (a task due tomorrow and unfinished today is not red);
* multi-day bars;
* cancelled tasks left out.

## 6. Known limitations and open items

1. **Inactive employees can still sign in** if their login row is Active. Login checks `crc6f_user_status`, not `crc6f_activeflag`. Not changed (would lock people out). Decide whether login should check both.
2. **Same-date holidays for different locations:** upload and the single form match holidays by **date** only, because the table is `UNIQUE (date)`. If you need location-specific holidays, run the optional A4 statement first. The upload code will then need to match on date + location.
3. **"Versions" are the existing boards.** A version's section (Current/Upcoming/Closed) is stored in `crc6f_hr_projectversions` keyed by board id. Until the 018 SQL runs, sections are guessed from dates and Promote returns a "run the 018 update" message.
4. **Soft delete:** deleted projects are hidden from lists and My Tasks unless `include_deleted=true` is passed. Nothing is removed.
5. **Gemini picture/PDF reading** is tested only with a mocked reply. It needs `GEMINI_API_KEY` on the server and sends the uploaded picture to Google's Gemini API. Old `.xls` files are refused with a "save as .xlsx or CSV" message.
6. **Export PDF** uses the browser's print dialog (Save as PDF) with print styles, not a server-side PDF.
7. **Project task-count badge** appears after a project has been opened, because the projects list API returns no task counts.
8. **The Board view** is the older Kanban page (`tab=crm`, made reachable again). It doesn't yet have the tracker look.
9. **"+ Date"** still creates a version with a date. There is no separate "daily notes" record.
10. The app closes any modal on an outside click, so a half-reviewed bulk-upload preview is lost if you click outside it.
11. **The expected-checkout scheduler** still caps the extension using the full owed hours for mode "today". The checkout credit itself is correct.
12. **Team timesheet:** the plan expected two renderers; the code had only one, which was updated.
13. **Commit grouping:** some P6 server edits (project category, soft delete) are inside the P3 commit `7b7bee6`.
14. **Agents read-only role:** if `agents_readonly` already exists in Supabase, the 018 SQL grants it the two new permission columns. Without that grant, the agents' permission reads would fail under the read-only key.
15. **Accidental read-only connection during testing:** one rerun of `agents.tests.test_production` was started in the project folder, which holds the zip's `agents/.env`. The agents engine started against the real Supabase with the SELECT-only (anon) key, so it may have made read-only requests for a few minutes. Nothing could be written. All other runs used a clean copy with no `.env` files.
16. **Not yet done:** the read-only `backend/verify_project_assignments.py` report on production, and the full manual checklist (plan §10.2) on staging with real data.

## 7. Deployment order (from plan §10.4)

1. Run `sql/018_officehub360_enhancements.sql` on **staging** → deploy the branch to staging → run the checklist in plan §10.2.
2. Run `python backend/verify_project_assignments.py --json report.json` against production (read-only) and review the report.
3. Run the SQL on **production** → deploy (`deploy/hr-agent-officetool/deploy.sh`) → restart the backend, agents and socket services → smoke test.
4. Add `openpyxl` to the server environment (now in `backend/requirements.txt`).
5. Rollback: revert the code. The added columns and tables are harmless if the old code runs against them.
