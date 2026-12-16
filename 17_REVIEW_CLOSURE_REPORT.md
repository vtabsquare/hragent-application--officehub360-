# 17. Closure report for the 16 review plan

What was built from [16_REVIEW_PLAN.md](16_REVIEW_PLAN.md), where it is, and what is still yours to do. Written 2026-12-15.

## 1. The updates

| Point in the plan | What changed | Where |
|---|---|---|
| A. Safety base | Sign-in is checked on the portal's write routes. Password reset needs the emailed link; a username alone no longer works. Admin rights come from the access level only, never from a title, ID or email. Nobody decides their own request | `backend/roles.py`, `callers.py`, `security_guard.py`, `unified_server.py` and the route files |
| B. Super admin (L5) | New role with its own home page. Decides every kind of request, is not tracked, has no personal pages. Only a super admin can add another one; the last one can't be removed | `roles.py`, `features/homeSuper.js`, `superAdminConfirm.js`, `utils/accessHelpers.js`, `accessControl.js`, `roleSettings.js` |
| C1. Agents page | New order: prompt box, Needs your approval, Experience, the agents, what they did with all changes and questions, Scenarios, talks, learning, policies and messages | `pages/agentOps.js` |
| C2. Dashboard | Attendance today, Login activity and Sign-in problems on the admin dashboard. The separate attendance monitor page is gone | `pages/adminDashboard.js`, `features/attendanceToday.js`, `loginActivity.js` |
| D. Agents that act | 36 changes behind one card: old value, new value, Confirm. Each is checked again before it is saved, saved once, and kept in a history. Managers ask, admins confirm. 145 alerts have their buttons or are marked "tells only" | `agents/core/actions.py`, `action_list.py`, `alert_actions.py`, `features/actionCard.js` |
| D4, G3. Critical alerts | 20 alerts sent at once, with buttons; each closes by itself when the problem is solved | `agents/scenarios/critical.py`, `core/watch.py` |
| E. Overdue tasks | One question per person about late tasks; ask for a new date or hand the task over; the manager decides in the inbox | `features/assistant/overdueTasks.js`, `features/inboxTasks.js` |
| F. Prompt box | Ask a question (table, with "How I got this") or tell the agents a change (card). Built-in patterns first, Gemini only for other sentences | `agents/core/prompts.py`, `safe_query.py`, `llm/planner.py`, `features/agentPrompt.js` |
| G. Own scenarios | "+ Add scenario": describe, check the form, preview, save switched off, switch on. Versions, retire, and suggestions after many "not useful" answers | `agents/scenarios/custom.py`, `llm/scenario_draft.py`, `features/scenarioBuilder.js` |
| H. Final check | Tests on made-up data, the catalogue, the documents, the off switches | `backend/tests/`, `agents/tests/`, this file |

## 2. Before you deploy

1. Run `python check_admin_access.py` in `backend/`. It only reads. It lists who would lose admin rights; give them the right level first.
2. Give one person the super admin role in Login Settings.
3. `JWT_SECRET` must be the same for the portal, the agents and the socket server.
4. In both `.env` files replace `gemini-2.0-flash` and `gemini-2.0-flash-lite`: Google has switched those models off. The code already replaces these two names by itself.
5. Run `agents/db/migrations/008_actions_prompts.sql` in Supabase. Part 1 is only needed with `AGENTS_STORE=postgres`. Part 2 lets the agents' read-only key read a few columns of three tables. Without it those questions say that they can't read the table.
6. Optional: `AGENTS_FEED_TOKEN` in `backend/.env` and `AGENTS_APP_FEED_URL` + `AGENTS_APP_FEED_TOKEN` in `agents/.env`. Without them SEC-05, SEC-06, SYS-03 and SYS-05 stay off and say why.
7. Switch on for admins first, then one manager and team, then everyone.

## 3. Off switches

| Part | Setting |
|---|---|
| Caller check | `AUTH_MODE=log` in `backend/.env` only writes down what would be refused |
| Changes by the agents | `AGENTS_ACTIONS=false` (alerts keep working) |
| Prompt box | `AGENTS_PROMPT_BOX=false` |
| Sending sentences to Google | `AGENTS_PROMPT_LLM=false` |
| Own scenarios | `AGENTS_CUSTOM_SCENARIOS=false` |

## 4. Good to know

- Most read addresses of the portal (GET) still don't check who asks. The write addresses do.
- Managers can still change employees, interns, onboarding and assets directly on those pages. Through the agents such a change needs an admin.
- Someone who loses admin rights keeps them until their sign-in ends, at most 12 hours, unless they are signed out.
- Place names in Login activity come from the public OpenStreetMap service.
- Attendance questions cover the last 400 days. Questions are kept for 180 days; sentences about passwords are not kept and never leave the server.
- A project manager sees the tasks of their own projects, also of people outside their team.
- "Locked since" is when the agents first saw the lock.

## 5. Not verified

- Nothing was run against your real database, mail or Gemini. The tests use made-up data in memory.
- The SQL file was not executed.
- Chat and live updates over the socket server were not tried.
