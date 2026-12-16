# 02 — Learning Mechanism: Validation-Gated, Outcome-Based Learning

*Document 2 of 2. Implements Phase 3 of [`01_SELF_LEARNING_AGENTS_PLAN.md`](01_SELF_LEARNING_AGENTS_PLAN.md) — the `LearningAgent` and the `agents.learned_parameters` / `agents.suggestions` tables that document only sketched. This document is the full, reviewed design: the first draft used a single confidence formula with no validation step; this version replaces it after review. Read Document 1 first for the overall architecture and scenario catalog — this document only covers how a learned threshold earns the right to be shown to an L3.*

---

## 0. What stays unchanged

This document only changes **how a suggestion is computed and validated**. It does not touch any of the following — carried forward unchanged from Document 1 §0 and §8:

| Component | Status |
|---|---|
| Deterministic policy engine (`agents/specialists/policy.py`) | Unchanged — still a plain rule ladder, no ML, no LLM |
| LLM role | Unchanged — wording only, never decisions |
| Multi-agent Router (`agents/core/bus.py`) | Unchanged |
| Existing organizational memory (`agents.workflows` / `workflow_steps` / `agent_messages`) | **Reused as the source data** for everything in this document — nothing about how it's written changes |
| Read-only HRMS access | Unchanged |
| Shadow mode | Unchanged |
| L3 approval before a learned value goes live | Still mandatory — still the only write path (`LearningAgent.decide(approve=True, ...)`) |
| Existing HRMS business logic | Untouched |

---

## 1. Why this needed a second pass

The first version of this mechanism (in Document 1's original draft) gated a suggestion on one formula: `confidence = 1 − stddev/mean`, with `sample_size >= 10`. Reviewed, that has three real problems:

1. **The formula itself is unreliable.** It collapses for small means (a 5-minute grace period with 2 minutes of spread looks "unconfident" even with 50 observations) and makes no sense for skewed or categorical data.
2. **It never checks the candidate against data it wasn't computed from.** A value can look statistically solid on the data used to build it and still be wrong on the next few weeks.
3. **It only measures statistical drift, not whether anything would actually improve.** A threshold can be "confidently" different from today's value and still not reduce how often people get escalated to a manager.

This document fixes all three: **(§2) a proper train/validation split with a real confidence interval, instead of a ratio; (§3) an outcome-tracking layer built from history you already log, so "would this have helped" is a real, checkable question, not a guess.**

These two pieces are interdependent — the validation step in §2 needs the outcome data in §3 once it's available — so they're specified together here rather than as two separate documents.

---

## 2. Part A — Validation-gated thresholds

### 2.1 Two windows, not one

For each `(scenario_id, param, scope_type, scope_id)` being learned:

```
lookback_days = cfg.get("lookback_days", 42)      # per-scenario, in agents.scenarios.settings
validation_days = cfg.get("validation_days", 14)  # held out, never used to compute the candidate

training_window   = [now - lookback_days, now - validation_days)
validation_window = [now - validation_days, now)
```

The candidate value is computed **only** from `training_window`. `validation_window` is held out and only ever used to check the candidate.

### 2.2 Minimum samples, per window

```
min_training_samples   = cfg.get("min_training_samples", 20)
min_validation_samples = cfg.get("min_validation_samples", 10)
```

Both must be met or nothing is computed — no suggestion, no row, nothing shown to anyone.

### 2.3 A confidence interval, not a ratio

Replace `1 − stddev/mean` with a **bootstrap confidence interval** on the training window's statistic (median, 90th percentile, or whichever the scenario's candidate computation already uses):

```python
def bootstrap_ci(values, statistic_fn, n_resamples=1000, alpha=0.10):
    """Returns (low, high) for a (1 - alpha) CI, by resampling `values` with replacement."""
    import random
    stats = []
    for _ in range(n_resamples):
        sample = [random.choice(values) for _ in values]
        stats.append(statistic_fn(sample))
    stats.sort()
    lo = stats[int(n_resamples * alpha / 2)]
    hi = stats[int(n_resamples * (1 - alpha / 2))]
    return lo, hi
```

This degrades gracefully for small means and skewed data (it makes no distributional assumption), unlike the original formula.

### 2.4 The promotion gate — all must pass

A suggestion is only created when **all** of the following hold:

1. `training_sample_size >= min_training_samples` **and** `validation_sample_size >= min_validation_samples`.
2. The candidate's bootstrap CI (`ci_low`, `ci_high`) does **not** contain the current live value — the candidate must be distinguishable from what's already set, not noise around it.
3. `|candidate − current| >= min_delta` (scenario-specific, e.g. 5 minutes for grace periods) — a real-world-meaningful difference, not just a statistically detectable one.
4. The **validation check** (§2.5) passes on the held-out window.

Failing any step means **no suggestion is written at all.** There is no "low confidence, shown anyway" tier.

### 2.5 Validation check — starts structural, upgrades to outcome-based

**Stage A — structural / split-half stability (ships first, needs no outcome data):** split `training_window` itself in half (oldest half / newest half), recompute the candidate statistic on each half independently, and require the two halves to agree within a tolerance (e.g. within each other's bootstrap CI). This catches a candidate that's really just drift mid-window (e.g. a shift-time change affecting half the period) rather than a stable pattern.

**Stage B — real outcome comparison (activates once §3's outcome table has enough rows for this scope):** replay `validation_window`'s workflows through `policy.evaluate` using the candidate value in place of the current one — `policy.evaluate` is pure and deterministic, so this replay is exact, not a simulation — and compare the resulting outcome rates (§3.4) against what the current value actually produced on the same window. Promote only if the candidate does not regress either metric (e.g. no higher escalation rate, no slower median resolution) beyond a small tolerance.

`LearningAgent` checks per scope whether Stage B's data is available (a config flag, `validation_stage: "structural" | "outcome"`, in `agents.scenarios.settings`) and uses it when it is — some scopes will qualify for Stage B before others, and that's expected, not a bug.

---

## 3. Part B — Outcome-based learning (the data Stage B needs)

### 3.1 Why statistics alone aren't enough

Part A can tell you a threshold drifted and is stable. It cannot tell you whether raising `grace_minutes` would actually reduce how often ATT-01 ends in manager escalation, or whether the same employee's lateness keeps recurring regardless of the threshold — in which case the real fix isn't a number change at all, it's routing to a different scenario (ATT-03/POL-01 in Document 1 §6). Outcome data is what tells the difference, and it comes from history you already log — no new instrumentation.

### 3.2 The six outcome facts, and what they're derived from

| Question | Derived from |
|---|---|
| Was the notification delivered? | `agents.agent_messages` rows where `to_agent='communication'`, `capability='notify'` — the `reply` jsonb already carries `sent`/`suppressed` |
| Did the employee respond? | Attendance scenarios: a later check-in after the reminder step. Leave/permission: the specialist's own state change off `pending` |
| Was the issue resolved without escalation? | `agents.workflows.outcome` / final `state` — resolved if it never reached an `ESCALATED_*` state before closing |
| How long did resolution take? | `closed_at − created_at` (both already columns on `agents.workflows`) |
| Was manager (L2) intervention required? | Workflow reached an `ESCALATED_L1`-equivalent state at any point (`agents.workflow_steps` has every `to_state`) |
| Did the same issue recur? | Another workflow for the same `(scenario_id, employee_id)` opened within `recur_window_days` after this one closed |

### 3.3 Schema

```sql
-- agents/db/migrations/003_learning_schema.sql (single migration covering Parts A and B)

CREATE TABLE IF NOT EXISTS agents.learned_parameters (
    id                  BIGSERIAL PRIMARY KEY,
    scenario_id         TEXT NOT NULL,
    param               TEXT NOT NULL,
    scope_type          TEXT NOT NULL,              -- 'employee' | 'team' | 'global'
    scope_id            TEXT,
    value               JSONB NOT NULL,
    training_window     DATERANGE,
    validation_window   DATERANGE,
    training_samples    INTEGER NOT NULL,
    validation_samples  INTEGER NOT NULL,
    ci_low              NUMERIC,
    ci_high             NUMERIC,
    computed_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (scenario_id, param, scope_type, scope_id)
);

CREATE TABLE IF NOT EXISTS agents.suggestions (
    id                BIGSERIAL PRIMARY KEY,
    scenario_id       TEXT NOT NULL,
    param             TEXT NOT NULL,
    scope_type        TEXT NOT NULL,
    scope_id          TEXT,
    current_value     JSONB,
    suggested_value   JSONB NOT NULL,
    reason            TEXT NOT NULL,                -- human-readable, includes outcome evidence once available
    evidence          JSONB NOT NULL DEFAULT '{}'::jsonb,
    validation_stage  TEXT NOT NULL DEFAULT 'structural',  -- 'structural' | 'outcome'
    validation_result JSONB NOT NULL DEFAULT '{}'::jsonb,
    status            TEXT NOT NULL DEFAULT 'pending',     -- pending | approved | rejected | expired
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_by        TEXT,
    decided_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_agents_sugg_status ON agents.suggestions (status, created_at);

CREATE TABLE IF NOT EXISTS agents.workflow_outcomes (
    workflow_id                  TEXT PRIMARY KEY REFERENCES agents.workflows(workflow_id) ON DELETE CASCADE,
    scenario_id                  TEXT NOT NULL,
    employee_id                  TEXT,
    delivered                    BOOLEAN,
    responded                    BOOLEAN,
    resolved_without_escalation  BOOLEAN,
    required_manager             BOOLEAN,
    required_admin               BOOLEAN,
    minutes_to_resolution        INTEGER,
    recurred_within_days         INTEGER,          -- NULL until the recur-window has passed; then a number or NULL (no recurrence)
    recur_window_days            INTEGER NOT NULL DEFAULT 14,
    computed_at                  TIMESTAMPTZ NOT NULL DEFAULT now(),
    recheck_after                TIMESTAMPTZ        -- set when recurrence can't be judged yet; re-derive after this
);
CREATE INDEX IF NOT EXISTS idx_agents_outcomes_scenario ON agents.workflow_outcomes (scenario_id, computed_at);
CREATE INDEX IF NOT EXISTS idx_agents_outcomes_recheck  ON agents.workflow_outcomes (recheck_after) WHERE recheck_after IS NOT NULL;
```

Everything stays inside schema `agents`. `DROP SCHEMA agents CASCADE` still removes it all — no new role or grant needed, `002_agent_role.sql` already covers this schema.

### 3.4 The derivation job

Runs nightly as part of the same job as the threshold recompute (§4) — one process, one schedule, no new scheduler:

```python
# agents/specialists/learning.py

@capability("Derive outcome facts for newly-closed workflows and recheck pending recurrence windows")
def derive_outcomes(self, workflow_id=None) -> Dict[str, Any]:
    done = 0
    for wf in self.rt.store.closed_workflows_without_outcome():
        self._write_outcome(wf)
        done += 1
    for row in self.rt.store.outcomes_due_for_recheck(self.rt.now()):
        self._recheck_recurrence(row)
        done += 1
    return {"derived": done}

def _write_outcome(self, wf):
    steps = self.rt.store.steps(wf["workflow_id"])
    delivered, responded = self._delivery_and_response(wf, steps)
    reached = {s["to_state"] for s in steps}
    required_manager = any("ESCALATED_L1" in s or "MANAGER" in s for s in reached)
    required_admin = any("ESCALATED_ADMIN" in s for s in reached)
    resolved_clean = wf["status"] == "closed" and not required_manager and not required_admin
    minutes = int((wf["closed_at"] - wf["created_at"]).total_seconds() // 60) if wf.get("closed_at") else None
    recur_window = self.rt.scenario_settings(wf["scenario_id"]).get("recur_window_days", 14)
    self.rt.store.write_outcome({
        "workflow_id": wf["workflow_id"], "scenario_id": wf["scenario_id"], "employee_id": wf.get("employee_id"),
        "delivered": delivered, "responded": responded, "resolved_without_escalation": resolved_clean,
        "required_manager": required_manager, "required_admin": required_admin,
        "minutes_to_resolution": minutes, "recur_window_days": recur_window, "recurred_within_days": None,
        "recheck_after": wf["closed_at"] + timedelta(days=recur_window) if wf.get("closed_at") else None,
    })

def _recheck_recurrence(self, row):
    later = self.rt.store.list_workflows(employee_id=row["employee_id"], scenario_id=row["scenario_id"],
                                         after=row["computed_at"], before=row["computed_at"] + timedelta(days=row["recur_window_days"]))
    self.rt.store.update_outcome(row["workflow_id"],
        recurred_within_days=(later[0]["business_date"] - row["business_date"]).days if later else None,
        recheck_after=None)
```

### 3.5 New `Store` methods (`agents/db/store.py`)

Same abstract / `MemoryStore` / `PostgresStore` triple as every existing method (`create_workflow`, `due_workflows`, `upsert_scenario`, etc. in the existing file):

```python
def closed_workflows_without_outcome(self, limit: int = 500) -> List[Dict[str, Any]]: ...
def write_outcome(self, row: Dict[str, Any]) -> None: ...
def outcomes_due_for_recheck(self, now: datetime, limit: int = 500) -> List[Dict[str, Any]]: ...
def update_outcome(self, workflow_id: str, **fields) -> None: ...
def write_learned_parameter(self, row: Dict[str, Any]) -> None: ...
def create_suggestion(self, row: Dict[str, Any]) -> int: ...
def pending_suggestions(self) -> List[Dict[str, Any]]: ...
def decide_suggestion(self, suggestion_id: int, approve: bool, by: str) -> Dict[str, Any]: ...
```

No existing method's signature changes.

---

## 4. Part C — How it fits together: `LearningAgent.recompute()`

```python
def recompute(self, scenario_id=None, workflow_id=None):
    for (sid, param, scope_type, scope_id), cfg in self._targets(scenario_id):
        train, valid = self._split_history(sid, param, scope_type, scope_id, cfg)
        if len(train) < cfg["min_training_samples"] or len(valid) < cfg["min_validation_samples"]:
            continue  # not enough data yet - nothing written
        candidate = self._compute_statistic(sid, param, train)
        ci_low, ci_high = bootstrap_ci(train, lambda s: self._compute_statistic(sid, param, s))
        current = self.rt.scenario_settings(sid).get(param)
        if current is not None and ci_low <= current <= ci_high:
            continue  # candidate not distinguishable from what's already live
        if abs(candidate - current) < cfg["min_delta"]:
            continue
        if not self._validate(sid, param, scope_type, scope_id, candidate, current, valid, cfg):
            continue  # fails Stage A or Stage B, whichever applies to this scope
        self._write_learned_parameter(sid, param, scope_type, scope_id, candidate, train, valid, ci_low, ci_high)
        self._write_suggestion(sid, param, scope_type, scope_id, current, candidate, train, valid, ci_low, ci_high)
```

`derive_outcomes()` (§3.4) runs in the same nightly cycle, before `recompute()`, so any scope that just crossed the outcome-data threshold is already eligible for Stage B validation in that same run.

### Per-scenario config

New keys in `agents.scenarios.settings` — the same jsonb blob scenarios already use for `window_minutes`, `recheck_minutes`, etc.:

```json
{ "lookback_days": 42, "validation_days": 14, "min_training_samples": 20,
  "min_validation_samples": 10, "min_delta": 5, "validation_stage": "structural",
  "recur_window_days": 14 }
```

Defaults ship in each scenario's existing `defaults` dict in `agents/scenarios/catalog.py`, exactly like `grace_minutes` does today.

---

## 5. Worked end-to-end example — ATT-01 `grace_minutes` for one employee

1. **Outcome history exists first.** Over the prior 8 weeks, 11 `ATT-01` workflows closed for this employee; `derive_outcomes()` has written a row for each. Two reached `ESCALATED_ADMIN` (22%), median `minutes_to_resolution` is 38, one recurred within 9 days.
2. **Training/validation split.** `training_window` = the 28 days before the last 14; `validation_window` = the last 14 days. 34 check-ins in training (≥20 ✓), 15 in validation (≥10 ✓).
3. **Candidate.** 90th-percentile actual check-in delay across training = 22 minutes. Bootstrap CI = [18, 26].
4. **Gate.** Current live `grace_minutes` = 15, which is outside [18, 26] ✓ (distinguishable). `|22 − 15| = 7 ≥ min_delta(5)` ✓.
5. **Validation — Stage B (enough outcome rows exist for this scope).** Replaying `validation_window`'s actual facts through `policy.evaluate` with `grace_minutes=22` instead of `15` shows the escalation rate would drop and no case gets worse. Passes.
6. **Suggestion written**, with both kinds of evidence in `reason`: *"Based on 34 check-ins over 4 weeks, actual arrival is consistently later than the current 15-minute grace period (90th percentile: 22 min, 95% CI 18–26). Under the current threshold, 22% of this employee's ATT-01 cases reached manager escalation over the last 8 weeks; replaying the same period with 22 minutes would have resolved the majority of those automatically."*
7. L3 sees this — the number **and** the consequence — in the Operations Room's Suggestions tab (Document 1 §5.4) and approves or rejects. Approving calls the same `store.upsert_scenario(...)` path a manual admin edit already uses.

---

## 6. How this feeds the rest of Document 1

- **Suggestion evidence** (§5 above) is what makes a suggestion a recommendation an L3 can actually evaluate, not just a number — directly addresses Document 1 §5.1/§8's explainability requirement.
- **Analytics (ANL-02/03, Document 1 §6).** The weekly/org-health digests gain real metrics for free: % resolved without escalation per scenario, median time-to-resolution, recurrence rate — straight queries over `agents.workflow_outcomes`, no new computation.
- **POL-02 (Document 1 §6, "an L3 exception reused 3+ times").** The same before/after outcome comparison used in §2.5 Stage B applies to a manual exception, not just a learned threshold: promote it to a rule only if workflows that got the exception had better outcomes than ones that didn't.

---

## 7. Tests

New `agents/tests/test_learning.py`:
- Synthetic training data with a clear, stable shift → suggestion is created with the expected candidate and CI.
- `training_samples` below `min_training_samples` → **no** suggestion, no row at all.
- Candidate's CI contains the current value → no suggestion.
- Split-half instability (a mid-window shift-time change) → Stage A blocks the suggestion even though raw counts pass.
- `|candidate - current| < min_delta` → no suggestion even with a tight, stable CI.
- A closed workflow with no escalation → `resolved_without_escalation=true`, both escalation flags `false`.
- A workflow that reaches `ESCALATED_ADMIN` → both escalation flags `true`.
- Recurrence inside the window → `recurred_within_days` set correctly; outside it → `null`.
- `closed_workflows_without_outcome` never returns a workflow twice once `write_outcome` has run for it.
- `outcomes_due_for_recheck` only returns rows whose `recheck_after` has passed, and `update_outcome` clears it afterward.

---

## 8. Rollout (fits inside Document 1's Phase 3)

| Step | What | Depends on |
|---|---|---|
| 1 | Run `003_learning_schema.sql` (all three tables at once — Parts A and B ship together, not staged separately) | Document 1 Phase 2 complete |
| 2 | `derive_outcomes()` running nightly for 2–3 weeks to build up history | Step 1 |
| 3 | `recompute()` live with Stage A (structural) validation only | Step 1 — does **not** need to wait for step 2 |
| 4 | Operations Room "Suggestions" tab goes live for L3 review | Step 3 |
| 5 | Scopes with enough outcome rows (from step 2) automatically upgrade to Stage B validation — no manual cutover, just a data threshold being crossed | Steps 2 and 3 both running |

No suggestion is ever shown to an L3 before step 4, and no learned value ever goes live before an L3 approves it in step 4 — identical discipline to how `ATT-01` itself went from shadow to live.
