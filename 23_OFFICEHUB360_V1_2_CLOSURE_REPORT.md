# 23 · OfficeHub360 v1.2: closure report

Plan: `22_OFFICEHUB360_V1_2_FINAL_IMPLEMENTATION_PLAN.md` · Branch: `feature/officehub360-v1-2` (from `main` at `5a4b595`) · Date: 22 Dec 2026

**Status:** Everything in plan 22 is built, except the steps only you can do: running the SQL, the staging test, merge and deploy. Tests and browser checks used the real portal server with **made-up data held in memory**. **Nothing has been run against your Supabase database, the staging site or the live site.**

---

## 1. What was built

| Part | What you get | Main files |
|---|---|---|
| **A. Bulk contributors and tasks** | Contributors tab: **Bulk add** (several people at once; anyone already there is skipped) and **Assign tasks**. Pick one or more people, select all tasks or only some, then choose **keep and add** or **replace**. Replace asks for confirmation first. Each task reports its own result. Managers and admins add people; team leads can also assign tasks. | `backend/project_contributors.py`, `backend/project_tasks.py`, `features/bulkAssign.js` |
| **B. Daily meetings** | 11:00 AM, 3:00 PM and 6:00 PM meetings that start by themselves for people who are checked in. Start, Stop, +5m, +10m. The agent asks before the planned end; if ignored, the timer keeps running. Managers can add, edit and pause meetings. Earlier days never change. | `backend/meetings.py`, `features/dailyMeetings.js` |
| **B. Day-to-day checklists** | A new category type in Internal Works. Items refresh every day, have no due date or timer, and never appear in My Tasks. Managers see the team's status. One reminder a day. | `backend/checklists.py`, `features/dailyChecklists.js` |
| **C. Tasks vs. Meetings** | A split bar on My Timesheet and a new **Time Summary** page (Today, This Week, This Month). Employees and team leads see their own time, managers their team, admins everyone. | `backend/time_summary.py`, `features/timeSplit.js`, `pages/timeSummary.js` |
| **One timer at a time** | Starting a meeting saves and pauses the running task; starting a task or checking out stops the meeting. After a meeting you are offered **Resume** for the paused task. | `backend/time_tracking.py`, `features/taskTimer.js` |
| **Database** | `sql/019_officehub360_v1_2.sql`: only adds or widens, safe to run again. | `sql/019…` |

Every part has a switch in `features/featureFlags.js` (`BULK_ASSIGN`, `DAILY_MEETINGS`, `DAILY_CHECKLISTS`, `TIME_SUMMARY`). When switching meetings off, also set `DAILY_MEETINGS=off` on the server, otherwise the server keeps starting them.

## 2. Tests

| Check | Result |
|---|---|
| `pytest backend/tests` | **512 passed, 2 failed.** The same 2 (`test_prompt_box::test_holiday`, `test_gemini_gets_names_of_tables_and_actions_only`) also fail on the code you sent. 23 tests are new (`test_v12.py`). |
| Task timer (`node --test features/taskTimer.test.mjs`) | 7 passed. |
| `npm run build` | Builds. |
| SQL 018, then 019 twice, on a throwaway local Postgres | Ran without errors. The 3 meetings are created once, and the database refuses a second running timer for the same person. `crc6f_permissions` is not in `supabase_schema.sql`, so a stand-in table was used for 018. |
| Browser, as employee, team lead, manager and super admin | Meeting auto-start, pause and resume of the task, extend, agent prompt, checklist, bulk add, bulk assign (add and replace), Time Summary, editing a meeting's time in My Timesheet (both totals stay equal), dark mode, phone width, the "Needs the 019 database update" message, and all four switches off. |

**Not tested:** live push between open browsers (the socket server was not running; the pages also check by themselves every few seconds), real Supabase speed and data, and the agents service (its code was not changed, so its tests were not rerun).

## 3. What you need to do, in this order

1. **Back up**, then run the two read-only checks at the top of `sql/019_officehub360_v1_2.sql` on staging. If `fk_task_assignee` is listed, a task cannot hold two people until that constraint is dropped by hand.
2. Run `sql/018` if staging does not have it yet, then `sql/019`. **Run 019 before deploying the code.**
3. Deploy this branch to staging, restart the backend and hard-refresh the browser.
4. Use it on staging for **two working days**. Check that meetings start on time, and that the My Timesheet total equals the Time Summary total for the same week.
5. Repeat 1 to 3 on live: back up, 019, merge to `main`, deploy.

## 4. Good to know

1. **Meetings start for everyone who is checked in**, as planned. Someone who does not join must press Stop, or the time counts as meeting time. To limit this, choose the people under Manage meetings.
2. **Default days are Monday to Saturday**, skipping holidays. This can be changed per meeting.
3. **Keep one backend worker.** `hr-agent-backend.service` already uses `--workers 1`. `deploy/ecosystem.config.cjs` says `--workers 2`; it was already like that and was not changed. Do not use that file for the live backend.
4. **Rare case:** if a meeting's time is saved but the connection drops before it is marked as saved, the retry could add that meeting twice. It can be corrected in My Timesheet.
