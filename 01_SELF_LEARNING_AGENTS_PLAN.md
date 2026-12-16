# 01 — OfficeHub360 Agents: Self-Learning & Full-Coverage Enhancement Plan

*Document 1 of 2. Document 2, [`02_LEARNING_MECHANISM_IMPLEMENTATION.md`](02_LEARNING_MECHANISM_IMPLEMENTATION.md), is the detailed implementation of the "self-learning" piece this plan introduces in §5–§7 — read this one first.*

*Extends the existing multi-agent layer described in [`agents/README.md`](agents/README.md) and [`MULTI_AGENT_LAYER_PLAN.md`](MULTI_AGENT_LAYER_PLAN.md). Based on the codebase as of 2026-12-08 (`agents/core`, `agents/specialists`, `agents/scenarios/catalog.py`, `agents/db`, `pages/agentOps.js`).*

---

## 0. The rule that does not change

> **The agent layer watches and talks to people. It never changes the app's code paths or writes to the app's tables. A rule, once learned, is only ever *proposed* — a human with the right access level makes it live.**

Everything below is additive to the existing `agents/` service:

| Existing guarantee | Still true after this plan |
|---|---|
| Separate process, `officehub_agent` is `SELECT`-only on app tables | Unchanged. Learning reads more history, writes nothing outside schema `agents`. |
| New data lives only in schema `agents` | Learning output (suggestions, learned parameters, outcomes) lives in new tables in that same schema — see Document 2. |
| Shadow mode: decide + log, deliver nothing until reviewed | Extended with a second shadow gate: a *learned threshold* is proposed, logged and visible, but never applied to a live scenario until an L3 approves it — same pattern as promoting a scenario from shadow to live today. |
| Decisions are rule-based and auditable; the LLM only words messages | Unchanged. Learning computes *numbers* (thresholds, baselines) from history with plain statistics, not an LLM. The LLM still never decides. |

---

## 1. What exists today (the base this plan builds on)

| Piece | File | Role |
|---|---|---|
| Tick loop, scenario registry | [`agents/core/runtime.py`](agents/core/runtime.py) | Runs every `tick_seconds`, holds a DB advisory lock, feeds `supervisor.tick(now)` |
| Supervisor / workflow state machine | [`agents/core/supervisor.py`](agents/core/supervisor.py) | Opens a workflow per detected situation, drives it through states, logs every step |
| Specialists | [`agents/specialists/*.py`](agents/specialists) | `attendance`, `leave`, `permission`, `employee`, `policy`, `work` (Timesheet/Project/Analytics), `communication` |
| Scenario catalog | [`agents/scenarios/catalog.py`](agents/scenarios/catalog.py) | `ATT-01`, `ATT-02`, `PRM-01`, `LEV-01`, `EOD-01` — detect → ask → notify → transition |
| Rule engine | [`agents/specialists/policy.py`](agents/specialists/policy.py) | `evaluate(scenario_id, facts)` — deterministic, one `if/elif` ladder per scenario today |
| Read-only data | [`agents/db/readonly_repo.py`](agents/db/readonly_repo.py) | `employees`, `access_levels`, `shift_book`, `attendance_on`, `leaves_overlapping`, `permissions_on`, `managers`, `open_tasks`, `hours_logged` |
| Config store | `agents.policies`, `agents.scenarios` tables (migration [`001_agents_schema.sql`](agents/db/migrations/001_agents_schema.sql)) | `agents.policies` is already a generic `key → jsonb value` store |
| Operations Room UI | [`pages/agentOps.js`](pages/agentOps.js) | Live comms/decisions feed, workflow table, scenario on/off + shadow/live toggle |

Role → escalation mapping already encoded in the app (`backend/unified_server.py:18212-18229`, `ROLE_LEVELS` at `:17050`) and used by the agents (`employee.py: get_escalation_chain`):

| Level | What they are | What the agent should ever do with them |
|---|---|---|
| **L1** | Individual employee | Give them the chance to self-correct (reminder, nudge). Never escalate *to* an L1 about someone else. |
| **L2** | Team lead / manager (`first_line`) | First human escalation, with actionable context — not a raw alert. |
| **L3** | HR/admin — has `manage_*` functions, including policy/settings | Only level that can approve a learned threshold or resolve a policy conflict. Final escalation. |
| **L4** | Cross-team/senior viewer — `view_*` only, no `manage_*`, but same urgency tier as L3 (`ROLE_LEVELS["L4"] = 3`) | Read-only digests and trend views only. Never a live escalation target, never a reviewer. |

---

## 2. What "self-learning" means here — four tiers, and which ones we build

| Tier | Description | Ship it? |
|---|---|---|
| 1. Reactive rules | Fixed threshold → fixed action (what exists today) | ✅ already shipped |
| 2. **Adaptive parameters** | Thresholds computed from each employee/team/scenario's own history instead of one global constant | ✅ this plan, §5–6 (mechanism detailed in Document 2) |
| 3. **Cross-signal correlation & prediction** | Supervisor reasons across open workflows for the same person/team before escalating, and flags risk *before* a single hard threshold is crossed | ✅ this plan, §7 |
| 4. Autonomous judgment | An LLM (or any model) decides the outcome, not just the wording | ❌ explicitly out of scope — kept as "L3 reviews a suggestion", never "the agent just did it" |

Tier 2 and 3 are what let the layer feel genuinely intelligent (personalized, predictive, cross-module) while keeping the same explainability guarantee you already rely on for `ATT-01`.

---

## 3. New data the read-only layer needs

Add to `ReadOnlyRepo` (abstract in `agents/db/readonly_repo.py:48`), with a `Postgres...`, `Demo...` and `Cached...` implementation each, exactly like the existing methods:

| New method | Backs | Used by |
|---|---|---|
| `attendance_history(employee_id, days) -> List[Dict]` | learned grace/lateness baseline | Learning agent, ATT-03 |
| `leave_decisions_history(manager_id, days) -> List[Dict]` | approver response-time baseline | Learning agent, LEV-04 |
| `permission_history(employee_id, days) -> List[Dict]` | pattern detection (frequency, not single instance) | PRM-02, Learning agent |
| `task_velocity(team_id_or_manager_id, weeks) -> Dict` | tasks closed/week, for milestone-risk prediction | PRJ-01/02, Learning agent |
| `leave_balance(employee_id) -> Dict` | LEV-03 | Leave specialist |
| `compoff_balance(employee_id) -> Dict` | COMPOFF-01 | new Compoff capability |
| `assets_for(employee_id) -> List[Dict]` | ASSET-01 | new Asset capability |
| `onboarding_status(employee_id) -> Dict` | ONB-01 | new Onboarding capability |
| `faceauth_failures(day) -> List[Dict]` | FACEAUTH-01 | new capability on `attendance.py` |

All read-only, `SELECT`-only, same as every existing method — no change to the safety model.

---

## 4. New schema — migration `003_learning_schema.sql`

Everything stays inside schema `agents`. `agents.policies` already exists as a generic `key → jsonb` store (see `001_agents_schema.sql`) — we add dedicated tables instead of overloading it, because learning output needs its own lifecycle/audit columns. (Document 2 extends this same migration with the validation and outcome columns/tables — this section defines the base shape only.)

```sql
-- agents/db/migrations/003_learning_schema.sql
-- Adds the self-learning layer's own tables. Nothing here is writable by the
-- app; only the agent service (role officehub_agent) touches it, and only
-- this schema. DROP SCHEMA agents CASCADE still removes everything.

CREATE TABLE IF NOT EXISTS agents.learned_parameters (
    id            BIGSERIAL PRIMARY KEY,
    scenario_id   TEXT NOT NULL,
    param         TEXT NOT NULL,              -- e.g. "grace_minutes"
    scope_type    TEXT NOT NULL,              -- 'employee' | 'team' | 'global'
    scope_id      TEXT,                       -- employee_id / manager_id / NULL
    value         JSONB NOT NULL,
    sample_size   INTEGER NOT NULL,
    confidence     NUMERIC,                    -- superseded by Document 2's CI columns
    computed_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scenario_id, param, scope_type, scope_id)
);

CREATE TABLE IF NOT EXISTS agents.suggestions (
    id            BIGSERIAL PRIMARY KEY,
    scenario_id   TEXT NOT NULL,
    param         TEXT NOT NULL,
    scope_type    TEXT NOT NULL,
    scope_id      TEXT,
    current_value JSONB,
    suggested_value JSONB NOT NULL,
    reason        TEXT NOT NULL,               -- human-readable, built from the evidence
    evidence      JSONB NOT NULL DEFAULT '{}'::jsonb,  -- the numbers behind the suggestion
    status        TEXT NOT NULL DEFAULT 'pending',     -- pending | approved | rejected | expired
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by    TEXT,
    decided_at    TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_agents_sugg_status ON agents.suggestions (status, created_at);
```

Nothing here needs a new Postgres role or grant — `002_agent_role.sql` already grants the agent role full rights inside schema `agents`.

---

## 5. New / changed code

### 5.1 New specialist: `agents/specialists/learning.py`

```
class LearningAgent(BaseAgent):
    key = "learning"
    role = "Computes thresholds from history and proposes policy changes — never applies them"
    watches = ["agents.learned_parameters", "agents.suggestions", "agents.workflow_outcomes"]

    @capability("Recompute learned parameters for one or all scenarios")
    def recompute(self, scenario_id: str | None = None, workflow_id=None) -> Dict[str, Any]: ...

    @capability("Pending suggestions an L3 has not reviewed yet")
    def pending(self, workflow_id=None) -> List[Dict[str, Any]]: ...

    @capability("Approve or reject a suggestion; approving writes into agents.scenarios.settings")
    def decide(self, suggestion_id: int, approve: bool, by: str, workflow_id=None) -> Dict[str, Any]: ...
```

The full `recompute()` algorithm — the train/validation split, the confidence gate, and the outcome-derivation job that also lives on this agent — is specified in **Document 2**, since that is where the actual learning mechanism is designed. This section only fixes the agent's place in the architecture: a specialist like any other, registered in `runtime.py` alongside `AttendanceAgent`, `PolicyAgent`, etc.

- `decide(..., approve=True)` is the **only** code path that changes a live scenario setting as a result of learning, and it only runs when called by an L3 action from the Operations Room (§5.4) — never automatically. It calls the same `self.rt.store.upsert_scenario(...)` the admin toggle already uses, so a learned change and a manual admin edit are indistinguishable in the audit trail.
- `decide(..., approve=False)` just marks the suggestion `rejected`; nothing changes. Either way the suggestion row is permanent history — this *is* the audit log for "why did this threshold change".

### 5.4 Operations Room UI — `pages/agentOps.js`

Follows the existing tab pattern (`S.tab`, `.ops-tabs`, `data-tab`, see `pages/agentOps.js:273-285`):
- New top-level tab **"Suggestions"** next to "Agent comms" / "Decisions", listing pending rows from `agents.suggestions` with the `reason` text and a diff (current → suggested), and **Approve** / **Reject** buttons — visible only to L3 (reuse whatever access check already gates `#/agent-ops` for admin vs L2/L3, see `router.js`).
- A new, separate, **read-only** panel for L4: the existing EOD-01 digest already renders somewhere for L3 — add an L4-scoped variant (exceptions/trends only, no buttons, no raw names where not needed) rather than reusing the L3 approval view.
- New endpoints on `agents/api/app.py`: `GET /agents-api/learning/suggestions`, `POST /agents-api/learning/suggestions/<id>/decide` (JWT-gated, L3 only — same auth pattern as the existing scenario-toggle endpoints).

### 5.5 Supervisor-level correlation (Tier 3) — `agents/core/supervisor.py`

Today each scenario detects and escalates independently. Add one step **before** a workflow is allowed to escalate past L2:

```
def correlate(self, employee_id, day) -> Dict[str, Any]:
    """Open/recent workflows for this person this week, across all scenarios."""
    ...
```

Used by scenario handlers (e.g. `ATT-01`, `LEV-01`) to attach "also true this week: 2 permission overruns, 1 pending leave" to the notification context, instead of sending three unrelated pings. This is additive to the existing `sup.transition(...)` / `sup.ask(...)` calls already in `catalog.py` — no change to the state machine itself, just richer `ctx` passed into `communication.notify`.

### 5.6 New scenario classes — `agents/scenarios/catalog.py`

Each new scenario is a class following the exact shape of `ATT01`/`LEV01` already there (`id`, `name`, `description`, `defaults`, `detect(sup, now, day, cfg)`), registered in `ALL_SCENARIOS`. No change to `core/bus.py` or `core/supervisor.py`'s state machine is required for most of them — they reuse `DETECTED → REMINDED/NUDGED → ESCALATED_L1 → ESCALATED_ADMIN` exactly as `ATT-01` does today.

---

## 6. Full scenario catalog (current + proposed)

**Tier** = intelligence tier from §2. **Data** = ✅ already in `readonly_repo.py` / ⚠️ needs a §3 addition.

| ID | Module | Trigger | L1 | L2 | L3 | L4 | Tier | Data |
|---|---|---|---|---|---|---|---|---|
| ATT-01 | Attendance | No check-in after grace | reminded, recheck | escalated if unresolved | escalated if L2 silent | EOD digest only | 1 | ✅ shipped |
| ATT-02 | Attendance | Still checked in after shift end | — | informed | backstop is app's own midnight auto-checkout | — | 1 | ✅ shipped |
| ATT-03 | Attendance | 3+ late check-ins in 2 weeks | — | gets pattern, not a daily nag | — | trend only | 2 | ✅ |
| ATT-04 | Attendance | Whole-team anomaly one day (likely data issue, not individual fault) | — | investigates | — | sees it in digest | 3 | ✅ |
| PRM-01 | Permission | Overrun, not returned | reminded | informed | — | — | 1 | ✅ shipped |
| PRM-02 | Permission | 4+ overruns/unreturned in 30 days | — | coaching conversation, with the pattern attached | only if it recurs after | — | 2 | ✅ |
| LEV-01 | Leave | Starts tomorrow, still pending | — | nudged + tasks due during leave | escalated if still pending | — | 1 | ✅ shipped |
| LEV-02 | Leave | 2+ overlapping approved leaves same week (team) | — | capacity-risk note | — | — | 2 | ✅ |
| LEV-03 | Leave | Approving this request takes balance negative | — | blocked with the number | — | — | 1 | ✅ |
| LEV-04 | Leave | Same employee rejected 2x this quarter | — | — | review the *policy*, not the employee | — | 2 | ✅ |
| TS-01..04 | Time Tracker | Plan overrun / not checked in / deadlines / logging gap (client-side today) | self-serve prompts | — | — | — | 1 | ✅ shipped |
| TS-05 | Timesheet | N of L2's team unsubmitted by Fri 17:00 | — | one rollup, not N pings | if still open at payroll cutoff | compliance % trend | 2 | ✅ |
| TS-06 | Timesheet | Logged hours vs attendance hours mismatch | — | flagged | — | — | 2 | ✅ |
| PRJ-01 | Project | Overdue tasks threaten a milestone date | — | owns the fix | only if milestone itself now at risk | cross-project risk digest | 3 | ✅ |
| PRJ-02 | Project | One person holds 70%+ of a project's open tasks | — | overload/bus-factor flag | — | — | 2 | ✅ |
| PRJ-03 | Project | Task reassigned 3+ times, still open | — | process flag | — | — | 2 | ✅ |
| EMP-01 | Employee/Hierarchy | Manager on leave/inactive → chain empty | — | — | "orphaned reports" alert (today it silently falls back to admins) | org-health digest | 2 | ✅ |
| EMP-02 | Employee/Hierarchy | New hire has no manager after N days | — | — | alerted | — | 1 | ✅ |
| EMP-03 | Employee/Hierarchy | Access level mismatch (doing L2 work as L1) | — | — | reviewed | — | 2 | ✅ |
| POL-01 | Policy | Two scenario rules conflict for same person/day | — | — | decides (becomes the human-in-the-loop for the rulebook) | — | 2 | ✅ |
| POL-02 | Policy | An L3 exception gets reused 3+ times | — | — | prompted: promote to a rule? | — | 2 | ✅ |
| EOD-01 | Analytics | End-of-day digest | — | — | receives | — | 1 | ✅ shipped |
| ANL-02 | Analytics | Weekly trend digest | — | — | — | receives | 2 | ✅ |
| ANL-03 | Analytics | Org-health: % resolvable chains, % on-time submission | — | — | — | receives | 2 | ✅ |
| COMPOFF-01 | Comp-off | Earned comp-off expiring unused | notified | aware | — | — | 1 | ⚠️ |
| ASSET-01 | Assets | Asset still assigned after owner left/moved teams | — | flagged | — | — | 1 | ⚠️ |
| ONB-01 | Onboarding | Checklist item overdue for a new hire | — | flagged | — | — | 1 | ⚠️ |
| FACEAUTH-01 | Attendance/Auth | Repeated face-auth failures (device/lighting, not absenteeism) | reassured, told to use fallback | informed if it persists | — | — | 2 | ⚠️ |

~28 scenarios total; 5 shipped, 23 proposed. This is a realistic ceiling for distinct, non-redundant situations with the data this app has — further "scenarios" from here are mostly combinations of the above, which is exactly what §5.5's correlation step is for, rather than more catalog entries.

---

## 7. Rollout phases

| Phase | Scope | Exit criterion before moving on |
|---|---|---|
| 0 (done) | ATT-01/02, PRM-01, LEV-01, EOD-01 | Already live per `agents/README.md` |
| 1 | Add the ✅-data scenarios in §6 that don't need new repo methods (ATT-03/04, PRM-02, LEV-02/03/04, TS-05/06, PRJ-01/02/03, EMP-01/02/03, POL-01/02, ANL-02/03) | Each runs 1–2 weeks in shadow mode, reviewed, promoted one at a time — same discipline as today's scenarios |
| 2 | Wire the ⚠️ data sources (comp-off, assets, onboarding, face-auth) into `readonly_repo.py`; add COMPOFF-01/ASSET-01/ONB-01/FACEAUTH-01 | Read-only role check still passes; parity/shadow review as above |
| 3 | `LearningAgent`, the learning mechanism in full (**Document 2**), Operations Room "Suggestions" tab | First few suggestions reviewed manually against what an admin would've picked by hand, before trusting the gate |
| 4 | Supervisor-level correlation (§5.5) on top of the now-larger scenario set | Confirm correlated notifications are *less* noisy than today's per-scenario ones, not more |

Each phase is additive and independently reversible, consistent with the "one rule" in §0.

---

## 8. Safety & governance checklist

| Guarantee | How it's enforced |
|---|---|
| A learned value never goes live without a named human decision | `decide(approve=True, by=...)` is the only write path; `by` is required and stored |
| Every suggestion is explainable | `reason` + `evidence` columns are mandatory, not optional |
| No action on sparse or unvalidated data | Document 2's gate: minimum sample sizes in both a training and a held-out validation window, plus a minimum-improvement check |
| L4 never approves or configures anything | UI and API both check access level server-side on the decide endpoint, not just hide the button |
| Rollback is trivial | Rejecting restores nothing (nothing changed); reverting an approved change is just another manual scenario-setting edit, already supported today |
| Whole layer is removable | `DROP SCHEMA agents CASCADE` removes every table this plan adds, along with everything else |

---

## 9. Testing

- Extend `agents/tests/test_scenarios.py` with one test per new scenario class, same shape as the existing `ATT-01`/`LEV-01` tests (facts in, decision + state transition out).
- Keep `test_shift_parity.py`'s pattern for any new domain logic ported from `unified_server.py` (e.g. if comp-off/asset rules are also computed server-side today, add an equivalent parity test rather than trusting a reimplementation).
- Learning-specific tests (confidence gate, outcome derivation) are specified in Document 2 §7.
- No new scenario or learned parameter goes to **live** in production without first completing its shadow-mode soak period and a manual admin review, exactly as `agents/README.md` already prescribes for ATT-01 etc.

---

## 10. Open decisions for your manager

1. **Who exactly counts as L4** in your org today — the access-level table says "cross-team viewer," but worth confirming before building the L4 digest UI, since no scenario currently has a live L4 recipient.
2. **Order of Phase 1 scenarios** — the table in §6 is roughly priority-ordered by how much it reduces manual nagging vs. how much new risk-surface it adds; happy to re-rank based on what's actually painful day to day.
3. **Gate thresholds for the learning mechanism** (Document 2) — defaults are proposed there, but should be a conscious sign-off, not just an engineering default.
