# Manager / Admin / Team Lead assistant: implementation plan

Status: phases 1–8 built in code (2026-12-07); not yet tried against a live backend with L4/L2/L3 test accounts (section 6). What changed from this plan while building:
- **L4 does not approve (confirmed 2026-12-07: team leads stay read-only).** The app's own Inbox shows approval queues only to managers/admins (`isManagerOrAdmin()` in `pages/shared.js`), so giving team leads approve/reject in the assistant would be a new permission. L4 gets the team read questions only. One switch turns it on: `L4_CAN_APPROVE` in `features/assistant/roleCapabilities.js` and `agents/llm/intent.py`.
- **Role order fixed.** `getUserAccessContext()` marks L3 as `isManager` too, so `capabilitiesFor()` checks admin first (the sketch below would have given L3 team scope).
- **Open item resolved:** every reject endpoint (leave, comp off, permission, attendance) accepts a `reason`, so reasons said in chat are saved.
- **Comp off is read once.** `/api/leaves/pending` also returns comp offs; the assistant takes comp offs only from `/api/comp-off/requests`, so nothing is counted twice.
- **Approve/reject call the same helpers as the Inbox** (`leaveApi`, `compOffApi`, `permissionApi`, the attendance POST in `shared.js`) and send the same employee notifications; each item is re-checked as still pending and in the team before, and re-read after.
- **Team inbox toast diffs by request ID**, not count, so "one approved, one new" still pops.
- **Interpreter role comes from the signed token** (`g.user`), never from the browser; Gemini's intent list is limited to that role and replies outside it become `unknown`.
- **Old chat for L2/L3/L4 retired the same way as L1:** recognised sentences never reach it; unknown ones go to the interpreter first, and the old chat stays only as the "Ask the general chat" fallback. Switch back per browser with `localStorage.mgr_assistant_off = "1"`.
- **Not built:** overdue-task toast for managers (section 4, Warn row 2), and a team-wide "what is my team working on" answer.

Originally: extends [ASSISTANT_AGENT_PLAN.md](ASSISTANT_AGENT_PLAN.md) (L1, shipped) to L4 (Team Lead), L2 (Manager), L3 (Admin). Same rules apply: existing functionality and logic stay as they are, database structure does not change, every write goes through the app's own existing endpoint and is confirmed before and verified after.

Decisions already made (confirm or override before building):
1. The Supervisor inbox-toast pattern (pop a card when something changes) **does** extend to managers — a new pending approval shows up the same way a leave decision does for L1. **Confirmed: yes, add it.**
2. L3 (Admin) gets a few extra org-wide questions beyond L2 (Manager); L2 and L4 share the same capability, scoped to a smaller team. Assumed, not yet confirmed — flag if wrong.
3. The old generic chat (`/api/ai/query`) is retired for L2/L3/L4 once this ships, same as was done for L1. Assumed, not yet confirmed — flag if wrong.

## 1. Why this is mostly wiring, not new building

Everything an L2/L3/L4 assistant needs to *read* and *act on* already exists as a real endpoint in `backend/unified_server.py` / `backend/permission.py`. No new backend routes, no new tables. The work is: reuse the exact architecture already proven for L1 (`features/assistant/*.js`), add a role dimension to it, and point it at the manager-facing endpoints instead of (or in addition to) the self-service ones.

Confirmed existing building blocks:

| Need | Existing endpoint |
|---|---|
| Who is pending approval (leave) | `GET /api/leaves/pending` (org-wide; filter client-side to the manager's team) |
| Approve / reject leave | `POST /api/leaves/approve/<leave_id>`, `POST /api/leaves/reject/<leave_id>` |
| Who's on leave today / upcoming | `GET /api/leaves/on-leave-today`, `GET /api/leaves/upcoming` |
| Attendance regularization queue | `GET /api/attendance/submissions` |
| Approve / reject attendance submission | `POST /api/attendance/submissions/<marker_id>/approve`, `.../reject` |
| Comp-off requests | `GET /api/comp-off/requests` |
| Approve / reject comp-off | `POST /api/comp-off/requests/<request_id>/approve`, `.../reject` |
| Permission requests | `GET /api/permissions` (base route in `permission.py`) |
| Approve / reject permission | `POST /api/permissions/<request_id>/approve`, `.../reject` |
| Who reports to whom (team roster) | `GET /api/team-management/hierarchy` |
| Overdue tasks | existing `overdue_tasks_notifier` blueprint + `GET /api/projects/<code>/tasks` (filter by due_date/task_status client-side) |
| Project/task phase status (new) | `GET/PATCH` on `/api/tasks/<guid>` — phase_plan/development/testing/deployment, see [PROJECTS_REDESIGN plan in-flight] |

None of these need a manager/team query parameter server-side. The assistant does the team-scoping itself, client-side, against `/api/team-management/hierarchy` — exactly the same "read existing GET endpoints, filter to what this user is allowed to see" principle the L1 plan already established (there it filtered to "your own ID only"; here it's "your own team only").

## 2. Role scope

| Role | `getUserAccessContext()` shape | Data scope | Action scope |
|---|---|---|---|
| L4 Team Lead | `role === 'L4'` | Own team (per `team-management/hierarchy`) | Approve/reject own team's leave, permission, comp-off, attendance; manage own projects'/team's task phase status |
| L2 Manager | `isManager === true` | One or more teams under them | Same actions, wider roster |
| L3 Admin | `isAdmin === true` | Org-wide | Same actions org-wide, plus admin-only read questions (headcount, org-wide pending count, policy lookups) |

Reuse `getUserAccessContext()` (already imported everywhere) — no new role logic needed, just branch on its output.

## 3. Architecture: one codebase, role-aware

Keep the exact shape of `features/assistant/{intents.js, details.js, skills.js, actions.js, assistant.js, warnings.js}`. Add a role layer rather than a parallel set of files, so a bug fix or a phrasing improvement benefits every role at once.

### New file: `features/assistant/roleCapabilities.js`
Single source of truth for "what can this role ask / do". Shape:

```js
// roleCapabilities.js
export function capabilitiesFor(role, { isAdmin, isManager }) {
  if (role === 'L1') return { scope: 'self', intents: L1_INTENTS };
  if (role === 'L4') return { scope: 'team', intents: TEAM_INTENTS };
  if (isManager)     return { scope: 'team', intents: TEAM_INTENTS };
  if (isAdmin)        return { scope: 'org',  intents: [...TEAM_INTENTS, ...ADMIN_ONLY_INTENTS] };
  return { scope: 'self', intents: L1_INTENTS };
}
```

`detectIntent()` in `intents.js` already returns `{ name, period }`; it just needs to be told which intent set is legal for this session so an L1-only phrase doesn't leak capability to someone it shouldn't (defense in depth — the backend endpoints are already permission-checked, this is about not *offering* actions a role can't take).

### `features/assistant/intents.js` — new intents to add

| Intent | Meaning | Who |
|---|---|---|
| `team_pending_approvals` | "What's waiting for my approval?" / "Any pending leaves?" | L4/L2/L3 |
| `team_attendance_today` | "Who's absent/late today on my team?" | L4/L2/L3 |
| `team_on_leave` | "Who's on leave this week?" | L4/L2/L3 |
| `approve_leave` / `reject_leave` | "Approve [name]'s leave" | L4/L2/L3 |
| `approve_permission` / `reject_permission` | "Approve [name]'s permission request" | L4/L2/L3 |
| `approve_compoff` / `reject_compoff` | "Approve [name]'s comp off" | L4/L2/L3 |
| `approve_attendance` / `reject_attendance` | "Approve [name]'s attendance regularization" | L4/L2/L3 |
| `team_overdue_tasks` | "What's overdue across my team?" | L4/L2/L3 |
| `employee_task_load` | "What is [name] working on?" | L4/L2/L3 |
| `set_task_phase` | "Mark [task] as Done" / "Move [task] to in progress" | L4/L2/L3 (project access roles) |
| `org_headcount` | "How many people do we have?" | L3 only |
| `org_pending_summary` | "How many approvals are pending org-wide?" | L3 only |

Each needs a regex entry in the existing `QUESTIONS`/`actionOf()` pattern — same style as L1's, e.g.:

```js
if (/\b(approve|accept)\b.*\bleave\b/.test(q)) return 'approve_leave';
if (/\b(reject|deny)\b.*\bleave\b/.test(q)) return 'reject_leave';
if (/\b(pending|waiting)\b.*\b(approval|leaves?|requests?)\b/.test(q)) return 'team_pending_approvals';
```

### `features/assistant/details.js` — new parsing need: employee name resolution

L1 never had to resolve "who is Priya" — it only ever talked about the signed-in user. Managers will say a first name or a nickname. Add:

```js
export async function resolveEmployeeInTeam(name, teamRoster) {
  // fuzzy match against { employee_id, name } from team-management/hierarchy,
  // scoped to this manager's own reports. Ambiguous match -> ask which one.
}
```

Fetch the roster once per chat session (cache in-memory), not per message — `GET /api/team-management/hierarchy` doesn't change mid-conversation.

### `features/assistant/skills.js` — new read skills

Each mirrors the existing `month()`/`attendanceRows()` shape: fetch, compute, return `{ text, rows, buttons }`.

- `teamPendingApprovals()` — calls the 4 pending-list endpoints in parallel, filters each to the caller's roster, merges into one card grouped by type, each row with an **Approve** / **Reject** button that triggers the matching action skill.
- `teamAttendanceToday()` — reuses whatever endpoint today's attendance dashboard page already calls (check `pages/attendanceMonitor.js` for the exact call it makes — reuse it, don't re-derive).
- `teamOnLeave()` — thin wrapper over `/api/leaves/on-leave-today` and `/upcoming`, filtered to roster.
- `teamOverdueTasks()` — reuses `GET /api/projects/<code>/tasks` per project the manager/team owns, filters `due_date < today && task_status !== 'Completed'`.

### `features/assistant/actions.js` — new write skills (confirm-then-act, same pattern as L1's `confirmLeave`/`doApplyLeave`)

```js
async function confirmApproveLeave(leaveRecord) {
  return {
    text: `Approve ${leaveRecord.employee_name}'s ${leaveRecord.leave_type} (${leaveRecord.start_date} – ${leaveRecord.end_date})?`,
    buttons: [
      { label: 'Yes, approve', do: doApproveLeave(leaveRecord.leave_id) },
      cancel,
    ],
  };
}
function doApproveLeave(leaveId) {
  return async () => {
    const res = await fetch(`${apiBase}/api/leaves/approve/${leaveId}`, { method: 'POST' });
    const out = await res.json().catch(() => ({}));
    if (!res.ok || out.success === false) return `Couldn't approve it: ${out.error || res.statusText}`;
    return `Approved. ${leaveRecordSummary}`;
  };
}
```

Same shape for `doRejectLeave`, `doApprovePermission`/`doRejectPermission`, `doApproveCompOff`/`doRejectCompOff`, `doApproveAttendance`/`doRejectAttendance`, and `doSetTaskPhase(guid, field, value)` → `PATCH /api/tasks/<guid>` (the Projects-redesign endpoint already built and verified).

**No new fetch logic for the write itself** — every one of these already has a live button in the existing admin/manager screens (`pages/attendanceMonitor.js`, `pages/leaveTracker.js`, `permission.py`'s consumer page, comp-off page). The assistant must call the *same* endpoint those buttons call, not a parallel path — mirrors the "fill the real form, press the real button" discipline from the L1 leave-apply fix.

### `features/assistant/assistant.js` — generalize the entry point

Currently `initL1Assistant()` is hardcoded to L1. Change to:

```js
export function initAssistant(role, access) {
  const caps = capabilitiesFor(role, access);
  // same wiring as today, just parameterized by caps.intents / caps.scope
}
```

Keep a thin `initL1Assistant()` wrapper calling `initAssistant('L1', ...)` so nothing already shipped has to change its call site unnecessarily — only `features/l1Shell.js` needs a new sibling.

### New file: `features/managerShell.js` (mirrors `features/l1Shell.js`)

```js
import { getUserAccessContext } from '../utils/accessControl.js';
import { initAssistant } from './assistant/assistant.js';

export const isManagerRoleUser = () => {
  const { role, isAdmin, isManager } = getUserAccessContext();
  return role === 'L4' || isManager || isAdmin;
};

export function applyManagerShell() {
  if (!isManagerRoleUser()) return false;
  // reuse l1Shell's chat-bubble UI plumbing (extract the shared bits into
  // a small shared helper rather than copy-pasting the whole file) and call
  // initAssistant(role, access) instead of initL1Assistant().
}
```

Wire it into `index.js` next to the existing `applyL1Shell()` call:

```js
applyL1Shell();
applyManagerShell(); // each no-ops if the signed-in role doesn't match
```

Before writing this, open `features/l1Shell.js` in full and factor out whatever is genuinely shared (the chat bubble markup/CSS, the mount point) into a small shared module, so L1 and manager shells aren't two independent copies of the same UI plumbing drifting apart.

### `features/supervisorCompanion.js` — extend `checkInbox()`

Decision #1 said yes. `checkInbox()` already polls several `/api/.../submissions` endpoints and diffs against a `localStorage`-persisted `seen` map per employee. For managers, add one more poll target: the 4 pending-approval lists, scoped to the manager's roster, diffed by *count* (not per-item status, since a new pending item is the signal, not a status flip). When the count goes up, show a toast: "2 new leave requests need your approval" with a button that opens the assistant with `team_pending_approvals` pre-run.

### `agents/llm/intent.py` — extend for role awareness

Add the new intents from the table above to the `INTENTS` dict. Add a `role` field to `build_request()`'s system prompt so Gemini knows which intents are legal for this caller (same reasoning as the frontend allowlist — belt and suspenders, since Gemini never sees real data anyway, only classifies).

## 4. Scenarios (Ask / Do / Warn) — manager-specific additions

### Ask
| You say | Assistant does |
|---|---|
| "What's pending my approval?" | Grouped card: N leaves, N comp-offs, N permissions, N attendance regularizations, each with Approve/Reject buttons |
| "Who's absent today?" | List, scoped to team |
| "Who's on leave this week?" | List with dates |
| "What's overdue on my team?" | List of tasks past due_date, grouped by assignee |
| "What is Priya working on?" | Her open tasks across projects she's assigned to |
| "How many people do we have?" (L3 only) | Org headcount |

### Do (confirm first, same discipline as L1)
| You say | Assistant does | Path used |
|---|---|---|
| "Approve Priya's leave" | Resolves Priya in roster → shows the actual pending request → confirm → calls real approve endpoint | `POST /api/leaves/approve/<id>` |
| "Reject that comp-off, not enough notice" | Confirm with reason → calls real reject endpoint, passing reason if the endpoint accepts one | `POST /api/comp-off/requests/<id>/reject` |
| "Mark the login bug as done" | Resolves task by name within the manager's projects → confirm → PATCH | `PATCH /api/tasks/<guid>` (deployment/development/etc.) |

### Warn (proactive, via the extended `checkInbox()`)
| Trigger | Message |
|---|---|
| New pending approval appears | "New leave request from Priya needs your approval." [Review] |
| Task on the team goes overdue | Same escalation ladder `pages/agentOps.js` already visualizes (ATT-01-style), surfaced as a chat-adjacent toast rather than only in the Ops Room |

## 5. Build order (each phase independently testable, same spirit as L1's phases)

1. **`roleCapabilities.js` + generalize `assistant.js`/`intents.js`** — no new UI yet, just make the existing L1 code role-parametric without changing L1 behavior. Regression-check: L1 must behave identically after this refactor.
2. **Team-scoped read skills** (`team_pending_approvals`, `team_attendance_today`, `team_on_leave`, `team_overdue_tasks`, `employee_task_load`) for L4 only first (smallest, most contained roster).
3. **Approval actions** (approve/reject × leave/permission/comp-off/attendance) for L4.
4. **`managerShell.js`**, wire into `index.js`, ship to L4.
5. **Extend to L2/L3** — same code, `capabilitiesFor()` already handles the wider scope; add the 2 admin-only org intents for L3.
6. **`set_task_phase` intent**, once the Projects redesign's phase-status PATCH endpoint is confirmed stable in production use.
7. **Supervisor inbox extension** (decision #1) — new-pending-approval toast.
8. **Retire old chat for L2/L3/L4** (decision #3) — flip the same kind of switch used for L1, once phases 1–7 are verified.

## 6. Testing

Same method as L1: a written list of sample sentences per new intent (aim for ~10 per intent, including a few deliberately ambiguous ones — "approve leave" with two pending requests, "approve Priya's leave" with two Priyas in the roster — to verify the assistant asks rather than guesses), each write tried once against a test account, comparing the resulting record/approval state with doing it by hand on the real screen.

Specifically verify:
- An L4 team lead cannot approve/see a request belonging to someone outside their roster (the assistant must say "I can't find that in your team" rather than silently succeeding or failing with a raw API error).
- `set_task_phase` never touches `crc6f_taskstatus` (same non-negotiable constraint as the Projects redesign).
- Retiring the old chat doesn't remove anyone's access to data they could see before — every read question a manager used to get from the old chat has a new-assistant equivalent before the switch flips.

## 7. Open items to confirm before/while building

- Decision #2 (L3 extra org-only questions) and #3 (retire old chat for L2/L3/L4) — proceeding on the stated assumptions; flag if either should change.
- Whether comp-off/permission reject endpoints accept a rejection reason in the request body (check `permission.py` lines ~338 and the comp-off reject handler before wiring `doRejectPermission`/`doRejectCompOff` — if they don't, the assistant should still ask for a reason conversationally but just won't be able to persist it, and should say so rather than silently dropping it).
- `pages/attendanceMonitor.js`'s exact team-attendance-today call should be read and reused verbatim rather than re-derived, to guarantee the chat answer and the dashboard page never disagree.
