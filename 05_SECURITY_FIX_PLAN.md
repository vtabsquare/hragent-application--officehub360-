# 05 — Plan: protect the backend's write actions

**Status 2026-12-08: the record-only check is added. Nothing is blocked and no screen or database was changed.** It starts recording when the backend is next restarted.

## The problem

Most actions that change data do not check who is asking. Anyone who can reach the backend can call them without logging in.

| File | Write routes | Routes that look at the caller |
|---|---|---|
| `backend/unified_server.py` | 93 | 2 (`/api/admin/query`, `/api/auth/face-verified`) |
| `time_tracking.py`, `permission.py`, `project_*.py`, `attendance_service_v2.py`, `timesheet_routes.py` | 29 | 0 |
| `chats.py` | 25 | 8 |

Found by reading the code on 2026-12-08. **It has not been tested against a running server**, and other registered files may add to the count.

Examples with no check:

- delete or bulk-create employees, purge old data, trigger backups
- create or change login accounts and role permissions
- edit an attendance day, change shift settings, switch face verification off for someone
- approve or reject leave, attendance submissions and comp-off

Two related points:

- `_check_force_logout_policy` (runs before every request) simply returns when no token is sent.
- `admin_required` reads the designation of the first employee record returned, not the caller's, so it should not be reused as it is.
- The server starts with `debug=True` on all network interfaces, and `README_DEPLOY.md` deploys it that way. This exposes Flask's interactive debugger on errors. Turn it off on any shared or public server.

If this backend is reachable from the internet, treat this as urgent.

## What makes the fix safer than it looks

`index.js` already adds the login token to every backend call made with `fetch`. The token carries `employee_id`, `access_level` and `is_admin`, and lasts 12 hours. Most screens will keep working once checks are on.

## Callers that send no token today

These would break if checks were simply switched on:

| Caller | Fix |
|---|---|
| `socket-server/attendance_module.js` → `/api/attendance/auto-status` | Give the socket server its own secret to send |
| `features/chatapi.js` file upload (uses `XMLHttpRequest`) | Add the token header |
| `index.js` logout notice → `/api/auth-events` (uses `sendBeacon`, which cannot send the header) | Send it another way, or make it public with limits |
| Login, forgot/reset password, face-verification and Google sign-in callbacks | Keep public, listed by name |
| Links emailed to people without an account (for example candidates) | Find them in stage 1 and keep public with their own one-time token |
| Anything else (scripts, schedulers, mobile or desktop clients) | Found by the log-only stage |

**One trap:** password-reset links are signed with the same secret as logins and contain only an email. The check must require `employee_id` in the token, or a reset link would count as a login.

## The approach

One file, [`backend/security_guard.py`](backend/security_guard.py), holds a single rule table and is hooked in once. A setting controls it:

| `AUTH_MODE` | Behaviour |
|---|---|
| `log` (default) | Everything still works; requests that *would* be refused are written to a log file |
| `off` | Nothing is recorded |
| `enforce` | Not built yet. Setting it only records |

Undoing it at any point means setting `AUTH_MODE=off`. No database change is needed.

## Rules

| Group | Who may call |
|---|---|
| Purge, backup, bulk delete, role permissions, login accounts | L3 only |
| Employees, interns, onboarding, assets, shift settings, face-verification settings, holidays | L3 (and L2 where HR already does it today) |
| Approve or reject leave, permission, attendance, comp-off | The person's manager, or L3; never one's own request |
| Projects, boards, tasks, clients | Managers and L3; contributors for their own tasks |
| Check-in, check-out, timers, own leave and permission requests | Logged-in user, and only for their own `employee_id` |

The exact role for each route should be confirmed with whoever owns HR process before enforcing, because the screens may currently let more people do some of these than intended.

## Stages

| Stage | Work | Done when |
|---|---|---|
| 1 | List every write route with its rule and its callers | Rules assigned to all 148 write actions; callers still to be confirmed from the log |
| 2 | Run `log` for one to two weeks | **Added; waiting for a backend restart.** Done when the log shows only genuine refusals |
| 3 | Fix the callers found | The log stays quiet for a few days |
| 4 | `enforce` group by group, top of the rules table first | Each group tested with an L1, L2 and L3 login |
| 5 | Apply the same to sensitive **reads** (accounts, salaries, personal details) | Same test |

Test each group for both directions: the right person still can, and a request with no token, an expired token or the wrong level cannot.

## Reading the record

```powershell
python backend\security_guard.py
```

This counts the requests that would have been refused, by action and reason. The full lines are in `backend/logs/security_guard.log`: time, action, response code, reason, employee ID, level, address and client. No request contents, tokens or email addresses are recorded.

The record does **not** yet catch:

- someone approving their own request
- changing another team's project or another person's task
- sending a chat message under someone else's ID
- reading data (stage 5)

## Until it is fixed

- Do not expose the backend port directly; allow access only through the web server.
- If admins work from known addresses, restrict `/api/admin/*` to them in Nginx.
- Check that nightly backups run and that one can be restored.

## Effect on the agents

Until callers are checked, the application cannot say reliably who changed something, so the audit-type scenarios (A14, A15, G4, G5 in `04_SCENARIO_CATALOG.md`) stay unbuilt.
