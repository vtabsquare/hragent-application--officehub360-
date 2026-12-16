# 06 — Plan: Agents That Learn From Corrections, Across Every Module

**This is a plan. Nothing in it has been built, and no database or existing screen has been changed.**

Companion to [01](01_SELF_LEARNING_AGENTS_PLAN.md) (architecture), [02](02_LEARNING_MECHANISM_IMPLEMENTATION.md) (learning mechanism), [03](03_IMPLEMENTATION_STATUS.md) (what exists), [04](04_SCENARIO_CATALOG.md) (scenarios) and [05](05_SECURITY_FIX_PLAN.md) (backend security). Written 2026-12-09.

---

## 1. The goal in one paragraph

When an agent spots a mistake and helps a person fix it, the agents should **remember what happened**: what the problem was, what help was offered, whether the person used it, and how it was fixed. After enough of these, the agents should know the usual fix, offer it sooner, pick the help that works best, and warn before the mistake happens. This must work the same way in **every module** (time tracker, attendance, projects, leave, permission, approvals and so on), not only the time tracker. A person must always make the change themselves, and a named human must approve any change to how the agents behave.

### The example this plan is built around

EMP015 has a 10-hour shift. A timer is left running and a day shows 12.5 hours logged.

1. The agent notices: "Your shift is 10 hours, but 3 days this week show more. Please check and correct."
2. EMP015 opens the timesheet, finds a timer that ran past shift end, trims it, and submits.
3. The agents see the problem is gone and record: **issue** = hours over shift, **fix** = long timer trimmed, **time to fix** = 40 minutes.
4. Next time EMP015 has this, the message starts with "Last time a timer left running was the cause."
5. After enough people have fixed the same kind of problem, the agents propose to the L3: "70% of these start with a timer running past shift end. Warn people when that happens, before they submit." Once an L3 approves, everyone gets the warning.

Steps 1 and 2 partly exist today. Steps 3 to 5 are what this plan adds.

---

## 2. What exists today, and what is missing

| Piece | Today | Gap |
|---|---|---|
| Spot problems | 84 scenarios across modules, run on real data in shadow mode | The "logged more than your own shift length" check does not exist. Today only over 14 hours is flagged |
| Ask a person for a reason | 7 checks ask, with a reason list and an optional note | The answer sits on the case and is not used for learning |
| Remember what happened | Cases, steps, messages and outcomes are recorded (`agents/db/store.py`) | In the real-data trial this memory is in RAM only and lost on restart. Outcomes only note "closed", not "fixed, and how" |
| Learn | Two thresholds (late grace, late check-out reminder), with statistical gates and L3 approval (`agents/specialists/learning.py`) | Cannot learn which help works, when to remind, or what the usual fix is |
| Coordinate | The Supervisor opens cases and delegates to specialist agents, and every message is logged | Nothing checks later whether the problem was fixed |
| Instructions / knowledge | Rules and wording are in code and a settings table | No searchable knowledge base |
| Offer help | Popup with text, facts and a link to a page | No "fixed it", "not applicable" or "remind me later" buttons. No ready-made fix suggestions |

**Reused as they are:** the `Store` interface, workflows and steps, `workflow_outcomes`, the Learning Agent's statistical gates, the suggestion-and-approve flow, the Operations Room, the popup, and the ask-and-answer flow.

---

## 3. The design in one picture

```
 Detect          Help            Observe            Verify            Record           Learn            Apply
 ──────         ──────          ────────           ──────            ──────           ─────            ─────
 existing  ->  assist from  ->  did the person ->  re-run the   ->  one "experience" -> compare many -> L3 approves,
 checks        a fixed list     open it, use it,    same check:       per case: issue,   experiences,      then the
 (the          (authored by     say "fixed it" or   is the problem    help, response,    propose           Supervisor
 Supervisor    people, never    "not applicable"?   gone?             fix, time          changes           uses it
 opens a case) invented by AI)                                                                              next time
```

The one idea that makes this work across all modules: **each module only has to declare five things** (an "adapter", section 7). The loop itself is written once.

### Three kinds of memory

| Memory | Holds | Who can see it | How it changes behaviour |
|---|---|---|---|
| **Experience** | One row per case: what happened and how it ended. Numbers and categories only, no typed text | HR and L3 in aggregate. A person's own history is used only for hints to that person | Nothing directly. It is the raw evidence |
| **Personal hint** | "Last time, trimming a long timer fixed it" for one person and one issue type | The person | Applied immediately as a gentle hint. Low risk, since the person still decides |
| **Playbook** | A learned recommendation for everyone, with its evidence | L3 reviews it | Applied only after an L3 approves. Can be rolled back |

This is how the example works literally: EMP015's first fix creates a personal hint at once. A rule for everyone needs several people's evidence and an approval.

---

## 4. Where the memory is stored (decision needed)

The memory has to survive restarts, and this needs to be decided before anything else. The data layer is already behind an interface, so the choice is a setting, not a rewrite.

| Option | What it is | Database change | Good | Weak |
|---|---|---|---|---|
| **A. Local file (recommended to start)** | A new `SqliteStore` saves agent memory in one file on the agent server | **None.** The app's database is not touched | Starts immediately. Stays within the "no database changes" rule | One server. Needs a backup of the file |
| **B. Agents schema in Supabase** | The existing `PostgresStore` and migrations 001 to 004, plus a new 005 | Yes: new tables in a separate `agents` schema only. Needs your approval and a database connection string | Central, backed up, already designed | Needs the approval and a connection string, which are not in place today |

Plan: build A first, behind the same interface. Move to B later by changing one setting and copying the file's contents. The app's own tables are never written in either option.

---

## 5. Data model

Shown in Postgres form. The SQLite version has the same columns, with JSON stored as text. Nothing here stores free text typed by a person.

```sql
-- One row per case once it has been followed up. This is "the corrected event".
CREATE TABLE agents.experiences (
  id               BIGSERIAL PRIMARY KEY,
  workflow_id      TEXT UNIQUE NOT NULL,
  scenario_id      TEXT NOT NULL,            -- e.g. H13
  module           TEXT NOT NULL,            -- time_tracker | attendance | projects | leave ...
  issue_type       TEXT NOT NULL,            -- stable name, e.g. logged_over_shift
  employee_id      TEXT,
  team_id          TEXT,                     -- manager id, for team-level learning
  level            TEXT,
  features         JSONB NOT NULL,           -- numbers and categories only: {"shift_hours":10,"max_logged":12.5,"days_over":3,"weekday":"Fri"}
  assist_id        TEXT,                     -- which authored help was shown
  assist_variant   TEXT,                     -- A, B ...
  playbook_version INTEGER,                  -- which learned rules were active
  raised_at        TIMESTAMPTZ NOT NULL,
  delivered_at     TIMESTAMPTZ,
  opened_at        TIMESTAMPTZ,
  acted_at         TIMESTAMPTZ,
  response         TEXT,                     -- used_assist | fixed_it | not_applicable | later | none
  resolution       TEXT,                     -- fixed_by_user | fixed_by_other | resolved_itself | not_fixed | escalated | unknown
  fix_type         TEXT,                     -- category, e.g. timer_trimmed | duplicate_removed | moved_to_right_day | approved_overtime
  minutes_to_fix   INTEGER,
  recurred_within_days INTEGER,              -- filled after the follow-up window
  verified_at      TIMESTAMPTZ
);

-- Button presses on a popup.
CREATE TABLE agents.assist_feedback (
  id BIGSERIAL PRIMARY KEY, notification_id BIGINT, workflow_id TEXT,
  employee_id TEXT, action TEXT NOT NULL,    -- opened | used_assist | fixed_it | not_applicable | later
  at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Learned recommendations. Every row is evidence plus a decision. Never deleted.
CREATE TABLE agents.playbook (
  id BIGSERIAL PRIMARY KEY,
  kind            TEXT NOT NULL,             -- assist | timing | audience | escalation_wait | threshold | prevention | retire
  issue_type      TEXT NOT NULL,
  scope_type      TEXT NOT NULL,             -- global | team | employee
  scope_id        TEXT NOT NULL DEFAULT '',
  recommendation  JSONB NOT NULL,
  evidence        JSONB NOT NULL,            -- counts, rates, intervals, windows
  reason          TEXT NOT NULL,             -- plain-language "why", built from the evidence
  status          TEXT NOT NULL DEFAULT 'proposed',   -- proposed | approved | rejected | retired | superseded
  version         INTEGER,
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  decided_by TEXT, decided_at TIMESTAMPTZ, retired_at TIMESTAMPTZ
);
```

Personal hints need no table: they are a query over a person's own `experiences`.

**New `Store` methods** (added next to the existing ones, same style): `write_experience`, `update_experience`, `experiences(filters)`, `add_feedback`, `feedback_for`, `playbook_entries(status, kind, issue_type)`, `create_playbook_entry`, `decide_playbook_entry`, `retire_playbook_entry`, `active_playbook_version`.

---

## 6. How each step works

### 6.1 Detect (mostly exists)

Each check gets a stable `issue_type`. A new check, **H13 "Logged more than your own shift length"**, uses that person's shift hours (10 for EMP015) plus a tolerance, instead of the fixed 14 hours used by `H6`.

### 6.2 Help (new): the Assist Catalog

A list, written by people, of the concrete help for each issue type. The AI model never invents help. Each entry has an ID and one or more **variants**, so variants can be compared fairly.

| Part of an assist | Example for `logged_over_shift` |
|---|---|
| Message | "Your shift is 10 hours. 3 days show more. Most often a timer was left running." |
| Facts shown | The days and totals, and the entries involved (names only, no private text) |
| Action link | Opens the existing timesheet page (`#/time-my-timesheet`). Opening the exact day needs decision 7 |
| Buttons | **Fixed it** · **It is correct, approved overtime** · **Not applicable** · **Remind me later** |
| Personal hint | "Last time, trimming a long timer fixed this" (from this person's own history) |
| Variants | A: plain alert. B: lists the likely cause first |

Assists only ever explain, link and ask. **Nothing writes to the app's data.** The person makes the change in the app, as today.

### 6.3 Observe (new)

The popup gets the buttons above. A button press is written to `assist_feedback`. A page-open is recorded as `opened_at` if the existing read flag is set.

### 6.4 Verify (new, the key step): "is the problem gone?"

After the person is told, the case stays open in a new state, **WATCHING**. Each recheck, the Supervisor **re-runs the same check** against fresh data. This is a read of the same tables the check already reads, so it needs no change to the app and works in the read-only mode.

| Result at recheck | Recorded as |
|---|---|
| The case is no longer reported | `fixed_by_user` (if the person pressed a button or edited their own records) or `resolved_itself` |
| Still reported when the window ends (set per issue type, default 3 working days) | `not_fixed`, then escalation to the next level. The original scenarios already have an escalation ladder. The newer checks only inform today, so this step is added for them |
| Reported again within 14 days after it was fixed | `recurred_within_days` is set (existing recheck mechanism) |

**Finding out how it was fixed.** At detection, the case stores a snapshot of the row **IDs and numbers** involved (not text). At verification the agents compare before and after:

| Change seen | `fix_type` |
|---|---|
| One entry's hours shortened | `timer_trimmed` |
| An entry removed | `duplicate_removed` |
| Hours moved to another date | `moved_to_right_day` |
| Nothing changed, but the person chose "approved overtime" | `approved_overtime` |
| The reason list was answered | `reason_given` |

Each module declares its own list of fix types in its adapter.

**Who fixed it.** Two signals, used together:

1. The person's own button press (explicit).
2. Optional: the record-only backend log from [05](05_SECURITY_FIX_PLAN.md) extended to note **successful** write calls (route, employee ID and time, **never contents**). That shows who changed what and when, without any change to the app's database. It adds activity logging of staff, so it is a decision for HR and the manager, not a default.

Rollup checks (one case listing many items, for L3) are verified item by item, and the experience stores the share fixed.

### 6.5 Record (new)

When a case closes or its follow-up window ends, one `experience` row is written. This is the "corrected event" from your manager's example.

### 6.6 Learn (extends the Learning Agent)

All learning uses the existing gates: minimum samples, a confidence interval, held-out validation, a minimum meaningful change, and L3 approval with a cool-off after a rejection.

| Learned thing | How, in plain words | Example |
|---|---|---|
| **Usual fixes** | Count fix types per issue type | "60% of `logged_over_shift` is a timer left running" |
| **Which help works** | Compare fix rates of variants A and B. B is recommended only if its **lower** confidence bound beats A's **upper** bound, and it is no worse on recurrence | "Likely cause first" fixed 78% within 2 days, plain alert 41% |
| **When to remind** | Fix rate by hour bucket, inside working hours only | Reminders at 10:00 fixed more than at 17:30 |
| **How long before escalating** | The 75th percentile of time-to-fix for cases fixed without escalation | Wait 2 days, not 1, so fewer pointless escalations |
| **Thresholds, from labelled outcomes** | "Fixed" counts as a true alert. "Not applicable" counts as a false alarm. Pick the threshold that keeps at least 90% of true alerts and removes the most false ones | Raise the unlogged-hours gap for support staff, who often have meetings |
| **Prevention (prediction)** | Find the starting condition most fixed cases share, then propose a check that fires earlier | "70% began with a timer running past shift end. Warn 15 minutes after shift end" |
| **Retire** | An alert that is mostly "not applicable" or ignored is proposed for retiring or downgrading (this is scenario D6) | An alert dismissed 80% of the time over 30 cases |

**Not a trained black box.** Every learned item is a rule you can read, with its evidence. The AI model only helps word messages, as today.

**Guardrails**

- Nothing is learned for the whole organisation from fewer than **8 experiences from at least 5 different people** (adjustable per issue type). One person's fix never changes everyone's behaviour.
- A fix rate shows correlation, not cause. The clean test is comparing variants. For a variant test, a small share (default 20%) sees the alternative, only for low-risk assists, and only after an L3 enables the test.
- Learned values are bounded by the same lower and upper limits as today.
- With a small workforce, issue types are pooled into families (for example "time logged is wrong") so they gather evidence sooner. Personal hints work from the first fix.

### 6.7 Apply (new)

Before choosing what to say, the Supervisor asks the playbook for the **approved** recommendation for that issue type, scope and person, in this order: employee, then team, then global, then the built-in default. It stamps the playbook version on the case, so every behaviour change can be traced and replayed.

| Kill switches | Effect |
|---|---|
| `LEARNING_CAPTURE=off` | Stop recording experiences |
| `LEARNING_APPLY=off` | Ignore the playbook; use built-in defaults |
| Per module, in the scenario settings | `learning: {capture: true, apply: false}` |
| Roll back one entry | An L3 retires it, and the next case uses the previous rule |

---

## 7. The module adapter: what each module must declare

This is the only per-module work. Everything in section 6 is shared code.

```python
Adapter(
  module        = "time_tracker",
  issue_type    = "logged_over_shift",
  scenario_id   = "H13",
  features      = lambda case: {...},        # numbers and categories to remember (no text)
  assists       = ["review_entries_A", "review_entries_B"],   # from the Assist Catalog
  verify        = "rerun",                    # re-run the same check; or a custom function
  fix_types     = {"timer_trimmed": ..., "duplicate_removed": ..., ...},
  fix_window    = 3,                          # working days to watch
  learnable     = ["assist", "timing", "escalation_wait", "threshold:tolerance_hours"],
)
```

Each adapter is a small file, reviewed on its own, and enabled per module.

---

## 8. Module by module

Scenario IDs refer to [04_SCENARIO_CATALOG.md](04_SCENARIO_CATALOG.md). "New" means the check does not exist yet.

### 8.1 Time tracker and timesheets (first, the flagship)

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| Logged more than own shift | **H13 (new)**, H6 | Show the days and entries, likely cause first, link to the timesheet | Day totals back within shift plus tolerance | Usual cause, best wording, tolerance by shift length |
| Timer running past shift end | **K15 (new, unavailable on Supabase data)**, K4 | "Your timer is still running after shift end" before it becomes a bad row | Timer stopped | Whether early warning prevents H13 (prevention). Needs timers in a Supabase table |
| Under-logged | TS-06, H3, H4 | Ask why (meeting, support, training, waiting). Later: prefill from timer history (H11) | Gap closed, or a reason chosen | Typical reasons per team, so the unlogged-hours gap fits that team |
| Timesheet not submitted | TS-05, H5 | Link and the missing days | Submitted | Best reminder day and hour |
| Task finished, no time | K8 | Offer to add time | Time added | Time of day it gets fixed |
| Copied or odd hours | H7, H8 | Show the pattern | Entries changed | Which patterns are normal for which roles |

### 8.2 Attendance and shifts

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| Not checked in | ATT-01, A5 | Reminder, then reason | Check-in appears or leave or permission is raised | Grace per person (exists), best reminder time |
| Check-out missing or early | ATT-02, A6, A12 | Remind, or ask for the real time | Check-out recorded or a correction request raised | Reminder timing (exists, generalised) |
| Absent, no request | A11 | Offer a leave request for the day | Request raised | Share who raise leave versus explain |
| Shift never assigned or changed | S1, S3 | Tell HR or the person | Shift assigned | How quickly HR acts, so reminders match |
| Arrival differs from shift | S2 | Suggest HR review the shift | Shift edited | Which shifts are set wrongly |

### 8.3 Projects, boards and tasks

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| Overdue task | K6, K5 | Ask why, show workload, offer a new date | Done, due date moved or reassigned | Reasons that predict slips, and a real **estimate-versus-actual factor per team** that improves finish forecasts |
| Project past end date | P2, P3 | Ask the manager for reason and new date | End date changed or project closed | How early to warn (the window before the end date) |
| Likely to miss end date | P4, PRJ-01 | Forecast with its basis | Plan changed | Forecast accuracy over time, and the correction to apply |
| Stuck or idle work | K10, P10 | Ask for a status update | Status or time changes | Idle days that really mean "stuck" |
| Workload or reassignment problems | PRJ-02, PRJ-03, K12 | Show who is overloaded | Tasks moved | Team limits |

### 8.4 Leave

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| Pending leave near its start | LEV-01, Q3 | Summary card for the approver: balance, overlap, deadlines | Decided | Each approver's response pattern, so reminders go at the right time |
| Team overlap, balance | LEV-02, LEV-03 | Show clash | Approved with cover, or rejected | Overlap size that really matters |
| Deadlines during leave | V6 | Ask who covers | Cover named or tasks moved | Which kinds of tasks need cover |
| Unused balance | V8 | Reminder before the reset | Leave applied | Best reminder month and lead time |

### 8.5 Permission and comp-off

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| Not back, or overrun | PRM-01, PRM-02 | Nudge | Return recorded | Usual overrun, to separate real overruns from small ones |
| Make-up not done | M3 | Reminder and options | Marked made up | Best reminder timing |
| Worked a day off, no claim | A8, O3 | Offer a comp-off request | Claim raised | Share who claim after a nudge |
| Claim with no attendance, not credited | O2, O4 | Tell approver or HR | Corrected | Who acts, how fast |

### 8.6 Approvals and inbox

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| Request waiting | Q3, M4 | Reminder and context card | Decided | Approver delay profile, so the escalation wait fits |
| Rejection without a reason | Q5 | Ask for a reason | Reason given | Whether the nudge works |
| Self-approval | Q6 | Tell L3 | Reviewed | Nothing to learn. A governance record only |

### 8.7 Hierarchy, roles, assets and security (HR and L3 audiences)

| Issue | Checks | Help | "Fixed" means | What it learns |
|---|---|---|---|---|
| No manager, loops, large span | R4, R5, R7, R9, EMP-01/02/03 | List for HR | Data corrected | Which alerts HR acts on and which they ignore (retire the ignored) |
| Asset conflicts | S5 | List for admin | Register corrected | Same |
| Sign-in risks | F4, F5, F6 | List for HR | Account disabled or reset | How fast HR acts. Highest-priority items first |
| Face verification trouble | FACEAUTH-01 | Tips for camera and lighting | Next verification succeeds | Which tip works |

These have small volumes, so the main learning is **priority and retirement**, not thresholds.

### 8.8 Management analytics and system

| Issue | Checks | Help | Learns |
|---|---|---|---|
| Daily and weekly digests | EOD-01, ANL-02, ANL-03, D4 | The digest | Which sections get opened. Drop or reorder the rest |
| Jobs that did not run | G3 | Tell admin | Whether it recurs |

### 8.9 Left out for now

Onboarding, offboarding, employee records, and interns and probation. The framework is ready for them, and adding them later is one adapter each.

---

## 9. Showing it: Operations Room and popup changes

All new code in the agent screens. No existing page changes.

| Screen | Addition |
|---|---|
| Popup (`features/agentNotifications.js`) | Buttons: **Fixed it · Not applicable · Remind me later**, plus the action link and the personal hint. Calls a new `POST /me/notifications/<id>/feedback` |
| Operations Room, **Experience** tab | The funnel: raised → delivered → opened → helped → fixed → recurred, per module and issue type, with a filter by team |
| Operations Room, **Playbook** tab | Proposed, approved and retired entries. Each shows the evidence, the "why", the effect of replaying it on the last 30 days, and **Approve / Reject / Roll back** |
| Operations Room, **Quality** tab | Which alerts people dismiss as "not applicable", ignore, or find noisy |
| Weekly note to L3 | One digest: what was learned, what was applied, what was rolled back |

---

## 10. Phases, in order

Estimates are rough working days for one developer. Learning also depends on **calendar time to collect experiences**, which no amount of coding shortens.

| Phase | Work | Rough effort | Done when |
|---|---|---|---|
| **0. Foundations** | Decisions in section 13. `SqliteStore` behind the existing interface. New tables and `Store` methods. Test suite for them | 4 to 5 days | Memory survives a restart. Existing 91 tests pass. New tests pass. No behaviour change |
| **1. Capture, on the time tracker** | Assist Catalog. Adapter framework. WATCHING state and the re-run verifier. Fix-type detection. Experience recording. Popup buttons and feedback endpoint. **H13 and K15.** Operations Room "Experience" tab. Pilot group goes live, **in-app only, no email** (the existing test-recipient setting becomes a pilot list) | 8 to 10 days | One pilot person can complete the EMP015 flow end to end, and the experience row shows the right fix type |
| **2. Learn and propose** | Learning Agent additions: usual fixes, assist comparison, timing, escalation wait, labelled thresholds, prevention. Playbook table, "replay on the last 30 days", Playbook tab with approve and roll back | 8 to 10 days | On simulated data it proposes the planted pattern and proposes nothing on random data. On pilot data every proposal shows its evidence |
| **3. Apply** | Supervisor consults the approved playbook. Playbook version stamped on cases. Personal hints. Variant tests (off by default). Kill switches | 6 to 8 days | An approved entry changes the next case's message. Retiring it restores the old one. All switches tested |
| **4. Roll out by module** | One adapter group at a time, in this order: attendance and shifts, projects and tasks, leave, permission and comp-off, approvals, HR and security, analytics. Each is switched on for capture first, then apply | 2 to 3 days per group | Each group passes its own checklist (section 12) |
| **5. Knowledge base and AI drafting (optional)** | Store policies and how-tos as searchable documents. AI drafts text only from those documents, with the source shown. Covers catalog items such as Y4, Y6, H11, K14 | 10 or more days | Answers cite their source. A person approves every draft. Needs the decision on an AI model |
| **6. Backend security (in parallel)** | The staged plan in [05](05_SECURITY_FIX_PLAN.md) | See 05 | Needed for trustworthy "who changed what" and for the audit scenarios |

Rough total for phases 0 to 3: **about 5 to 6 weeks of development**, then **2 to 4 weeks of pilot** before the first useful playbook entries appear. Phase 4 then runs module by module.

---

## 11. Code layout (additive)

| New file | Purpose |
|---|---|
| `agents/db/sqlite_store.py` | The file-based `Store` (phase 0) |
| `agents/learning/experience.py` | Build, verify and record experiences |
| `agents/learning/assists.py` | The Assist Catalog and variant chooser |
| `agents/learning/playbook.py` | Read approved entries, scope order, versioning |
| `agents/learning/adapters/<module>.py` | One adapter per module group |
| `agents/db/migrations/005_experience_schema.sql` | Only for option B in section 4 |
| `agents/tests/test_experience.py`, `test_playbook.py`, `test_adapters.py`, `test_learning_sim.py` | Tests |

Small edits to existing files, each flagged and reviewed:

| File | Change |
|---|---|
| `agents/core/runtime.py` | Choose the store from a setting; load the playbook |
| `agents/scenarios/extended.py` | `CheckScenario` gains WATCHING and verification (this is the file written for the trial, not the original 28) |
| `agents/specialists/communication.py` | Pass assist buttons and the playbook version with a notification |
| `agents/specialists/learning.py` | New learners alongside the two existing targets |
| `agents/api/app.py` | Feedback, experience and playbook endpoints |
| `features/agentNotifications.js`, `pages/agentOps.js` | Buttons and tabs |

**Not touched:** `backend/` application logic, the app's own pages, and the app's database tables. The original 28 scenarios keep their behaviour. Their outcomes are read into experiences without changing them.

---

## 12. Testing and acceptance

| Test | What it proves |
|---|---|
| The EMP015 story as a golden test | Detect → assist → fix → verify → experience → personal hint, with exactly the expected fix type |
| Simulation with a planted pattern | The learner finds the pattern and proposes the right change |
| Simulation with pure noise | It proposes **nothing** (no false lessons) |
| One person's fix | Changes only that person's hint, never the global behaviour |
| Variant test | A worse variant is never recommended. Ties keep the default |
| Restart | Experiences, feedback and the playbook survive |
| Read-only | In real-data mode every request is still `GET` (the existing test stays) |
| Privacy | No typed text and no private note ever appears in an experience, a playbook entry or a log |
| Kill switches | Each one stops exactly what it says |
| Replay | A proposed entry is replayed on the last 30 days before an L3 sees it |
| Original scenarios | All 91 current tests still pass after every phase |

**Per-module checklist** before applying: adapter reviewed, fix types agreed with that module's owner, at least 2 weeks of capture, no false "fixed" found in 20 sampled cases, and an owner named for approving entries.

**Measures** (baseline taken in phase 1, targets agreed with your manager afterwards): share of cases fixed within the window, time to fix, repeat rate within 14 days, escalations per 100 cases, share dismissed as "not applicable", notifications per person per week.

---

## 13. Decisions needed

| # | Decision | Recommendation |
|---|---|---|
| 1 | Where memory is kept: local file or the `agents` schema in Supabase | Start with the local file (no database change); move later if wanted |
| 2 | The pilot group, and how long | 5 to 10 people for 2 to 4 weeks, in-app only |
| 3 | Who approves playbook entries (named L3 reviewers) | Two named people, so there is always a reviewer |
| 4 | Record who made successful edits (route, person, time, no contents) in the backend log | Yes, only if HR agrees. It is staff activity logging |
| 5 | How long experiences are kept | 12 months, then aggregates only |
| 6 | May low-risk entries (hint order, wording) apply after one approval for the whole class, or each one individually | Each one individually until trusted |
| 7 | Deep links that open the exact day in a page (needs a small change in existing pages, such as accepting `?date=`) | Optional. Without it the link opens the page only |
| 8 | An AI model for drafting and the knowledge base (phase 5) | Decide after phase 3 |
| 9 | When the backend security stages run | Start the record phase now (done), then plan enforcement |

---

## 14. Risks and how they are handled

| Risk | Handling |
|---|---|
| "Fixed" is wrongly credited to the help (people fix things anyway) | Compare variants. Report as correlation. Use the recurrence check |
| People press "Fixed it" just to silence the popup | Confirm with the re-run check. Count a press that the check disagrees with as a data-quality flag |
| Too little data in a small workforce | Pool issue types into families. Personal hints work from one fix. Say "not enough evidence yet" in the Playbook tab |
| Ranking or judging people | Learning is on issue types, teams and thresholds. No score per employee. Per-person data is visible only as the rules already allow (the person, their manager, L2 and L3) |
| Private information in typed notes | Experiences and playbooks contain categories and numbers only. Notes stay on the case with today's visibility rules |
| Alert fatigue | The existing daily cap stays. The learner is also allowed to propose **fewer** alerts |
| A bad learned rule | Needs approval, shows its evidence, replays on history, rolls back in one click, and is versioned |
| Re-running checks costs time | Results are cached per tick. Rechecks are scheduled, not continuous |
| The app's data format changes | Adapters use the existing reader, which already allows only listed tables and columns |
| Local file lost | Daily copy of the file (decision 1). Option B removes this risk |
| Learning cannot be proved to help | The measures in section 12 are tracked from the start, so before-and-after is visible |

---

## 15. What this does not do

- It does not edit or submit a person's timesheet, attendance, leave or any record. The person always acts.
- It does not let an AI model decide anything. Learned rules are statistics you can read.
- It does not apply a change to everyone without an L3 approval.
- It does not judge reasons for lateness, illness or performance, and it does not rank employees.
- It does not learn from one person's behaviour for the whole organisation.
- It does not cover onboarding, offboarding, employee records or interns until you ask.

---

## Status update, 2026-12-09: production real-data mode

Phases 0 to 4 are built (see [03_IMPLEMENTATION_STATUS.md](03_IMPLEMENTATION_STATUS.md), sections 11 and 12) and were then changed for production use. The requirement-by-requirement report is [07_PRODUCTION_REAL_DATA_REPORT.md](07_PRODUCTION_REAL_DATA_REPORT.md). What differs from the plan above:

| Plan said | Now |
|---|---|
| Phase 1 pilot of 5 to 10 people, in-app only (section 10, decision 2) | **No pilot mode.** The pilot and test-recipient settings were removed. Alerts go to the people each check is meant for, in the app only. Learning starts from the first real case |
| New scenarios start in shadow mode | New scenarios start live. Old `shadow_mode=true` rows were moved to live once. Global shadow (`AGENTS_SHADOW_MODE=true`) is the only way to watch without delivering |
| K15 reads the timers the app keeps | K15 is **unavailable**: the timers are in a local backend file, not in Supabase, and the agents read Supabase only. H13 no longer reads that file and has no prevention precursor for now. The prevention learner stays built and tested |
| Fix type is the single declared type when there is only one | A fix type is named only with evidence (rows before and after, or a check that is itself the fix). Otherwise it is `unknown`, and learners ignore `unknown` |
| Inform-only checks close as unknown | They close as `unverified`, and are never counted as fixed |
| Team scope = the manager's id | Team scope = `team:<manager id>` from the reporting hierarchy only |
| Verification re-runs the check on fresh data | Both read caches are dropped first, and the experience records `verified_fresh` |
