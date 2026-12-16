# OfficeHub360 / Vtab Square: one assistant that answers, acts and warns

Status: phases 1 to 5 are built for L1 (features/assistant/). "Ask for a new task" and "more time" are email drafts.
Phase 6 (accuracy + real actions): month/attendance questions now resolve a specific named month or "last month" instead of always answering for the current month (features/assistant/intents.js, skills.js, agents/llm/intent.py). Apply leave/comp off/permission now ask for what's missing, check the real leave balance to decide Paid vs Unpaid automatically, show one final yes/no summary, and — on yes — fill and press the app's own Save/Submit button themselves (features/assistant/actions.js), instead of only opening a pre-filled form. The existing Supervisor inbox poll (features/supervisorCompanion.js: checkInbox) already shows a popup when a leave's status changes, so it covers "tell me when it's approved/rejected" with no extra code.

## 1. Goal

One assistant for the logged-in L1 user that:

1. **Answers** questions about their own data, in plain sentences.
2. **Does** things for them after they confirm.
3. **Warns** them before they have to ask.

Rules: existing functionality and logic stay as they are, and the database structure does not change. When the assistant applies a leave or checks you in, it writes the same record the screen would, because it uses the same path.

## 2. What exists today

| Piece | State |
|---|---|
| Chat window (`components/AiAssistant.js`) | Sends the question to `/api/ai/query` |
| Chat backend (`unified_server.py`, `ai_automation.py`, `ai_gemini.py`) | Keyword flows plus Gemini over a JSON dump of HR data |
| Supervisor popups (`features/supervisor*.js`, `timeTrackerAgent.js`) | Check-in offer, task prompt, overdue and due-today cards, week review, request decisions |
| Agent service (`agents/`, port 5100) | Separate process with its own LLM folder; not running locally |

The chat and the popups do not know about each other.

### Why replies read like raw data
- Gemini receives large JSON blocks and is asked to answer from them.
- Several built-in answers contain `\\n`, which shows as a literal `\n` instead of a new line.
- Temperature is 0.7, high for factual HR answers.
- Matching is by keyword, so "hours" or "time" picks the attendance path even when the question is about tasks.

### Problems to fix before the assistant is allowed to do more
1. **No sign-in check on `/api/ai/query`.** The chat sends no token, and the server takes the employee ID from the request. Anyone who can reach the server could ask or act as someone else.
2. **Chat timesheet submit** builds entries from typed text, with a placeholder task ID `AI-TASK` dated today. It is not your real week.
3. **Chat leave application** has its own copy of the leave logic, separate from the Apply Leave form (no half day, and the two can drift apart).
4. **Model name** is `gemini-2.0-flash`. Google retires old models, so confirm it is still served.
5. **Privacy:** HR data goes to Gemini. Under Google's free-tier terms, prompts may be used to improve their products.

## 3. Design

```
 You type or speak
        |
 1. Understand   common phrases matched in the browser (no AI call)
        |        otherwise Gemini returns ONLY {intent, dates, type, reason}
 2. Check        allowed for your role? anything missing? ask one question
        |
 3. Read         existing GET endpoints, your own ID only
        |
 4. Act          confirm card -> the app's own form or button
        |
 5. Reply        short sentence + small card + next-step buttons
```

Key decisions:

- **Gemini understands; code answers.** Gemini never sees balances, attendance or names of colleagues. Replies are built from templates, so they are exact and consistent. This also saves free-tier quota.
- **One brain, two mouths.** The chat and the Supervisor popups share the same list of skills, so a popup button and a typed sentence do the same thing.
- **Writes go through the existing screens.** The assistant fills the real form or presses the real button.
- **Every write needs a confirm.** No silent submits. After acting, it re-reads the record and reports what is actually saved.
- **Gemini key stays on a server.** A new `interpret` endpoint goes in the separate `agents/` service and checks the login token. `backend/` is untouched.
- **New for L1 only.** The old chat stays for other roles and as a switch-back.
- **Works without Gemini.** If the quota runs out, common questions and all buttons still work.

Note: items 1 to 3 in "Problems to fix" are in the existing chat. The new L1 path avoids them, but the old endpoint stays open until someone approves a backend fix.

## 4. Scenarios

### A. Ask (read only)

| You say | Assistant does |
|---|---|
| "What's my leave balance?" | CL / SL / Comp Off, with **Apply leave** |
| "Which task is running?" | Task, project, time so far, with **Pause** / **Stop** |
| "How many hours did I do today / this week?" | Checked-in hours and task hours, shown separately |
| "What's due today? Anything overdue?" | List with days late |
| "Was I late this month?" | Late dates |
| "Did my leave get approved?" | Latest request status and reject reason |
| "Is my timesheet submitted?" | Week status and missing days |
| "Next holiday?" | Date and name |
| "Which projects am I on?" | Projects with your hours |

### B. Do (confirm first)

| You say | Assistant does | Path used |
|---|---|---|
| "Check me in / out" | Confirm, then check in/out | The app's Check In button |
| "Apply sick leave tomorrow, fever" | Shows type, date, days, pay type, balance; asks for anything missing | Apply Leave form |
| "Half day this Friday" | Asks CL or SL | Apply Leave form |
| "Permission 4 to 5 pm, bank work" | Confirm card | Permission form |
| "Comp off for last Saturday" | Checks the 20-character reason rule | Comp Off form |
| "Cancel my pending leave" | Lists pending ones | Existing cancel dialog |
| "Start / pause / stop the Python task" | Picks the task, asks if two match | My Tasks timer buttons |
| "Submit my timesheet" | Shows the week and gaps first | My Timesheet **Submit** |
| "Submit my attendance for November" | Shows days, late, absent; checks if already sent | **Submit Attendance** |

Example:

> **You:** apply sick leave for Monday, I have a fever
> **Assistant:** Here's the request. Sick Leave, Mon 7 Dec, full day. You have 0 sick days left, so it will be **Unpaid**.
> [Submit] [Change] [Cancel]

### C. Warn (proactive)

| Trigger | Message and choices |
|---|---|
| Not checked in after shift start (and not on leave/holiday) | "Shall I check you in?" |
| Checked in, no task running | "What are you working on?" + your tasks |
| **Task overdue** | "*Python Meet* is 2 days overdue." [Request a new task] [Ask for more time] [It's done] [Remind me later] |
| Task due soon / planned time used up | Add time or stop |
| No tasks left | "Ask your manager for the next task?" |
| Running timer far too long (e.g. over 10 h) | "Still working on this?" (would have caught the 30 h entry on 13 Nov) |
| Past shift end, still checked in | "Check out?" |
| Friday afternoon | Week review, gaps, submit |
| Month end | Attendance not yet submitted |
| Request approved / rejected | Result and reason |

Limits so it does not nag: one popup at a time, snooze, a daily cap, nothing while on leave.

**Request a new task / more time:** the app has no such request type today. Without database changes, the assistant writes the message to your manager and opens it as an email draft for you to send. A tracked request with approve/reject in Inbox would need a new table.

### D. Mixed and difficult cases

| Case | Behaviour |
|---|---|
| "I'm not well, won't come tomorrow" | Suggests sick leave, asks before preparing it |
| "Wrap up my day" | Stop task, check gaps, check out: one confirm per step |
| Date already has a leave, or is a holiday / Sunday | Says so instead of submitting |
| "Next Friday" | Repeats the exact date before acting |
| Asks about a colleague's data | Politely refuses |
| "Approve my own leave", "change my attendance" | Refuses; not allowed for L1 |
| Save fails | Shows the app's real error, claims no success |
| Not supported | Says so and offers the nearest screen |
| Tamil-English mix | Gemini maps it to the same intents (needs testing) |

## 5. Reply style

- Answer in the first sentence; details in a small card.
- At most 3 short lines of text, then buttons.
- Real numbers only. No data means "I couldn't find that".
- No JSON, field names or record IDs.

## 6. Phases

| Phase | Delivers | Changes data? |
|---|---|---|
| 1 | New reply cards, all of section A, common phrases without AI | No |
| 2 | Gemini intent endpoint with login check, follow-up questions | No |
| 3 | Check in/out, task timer, leave, permission, comp off | Yes, via existing screens, with confirm |
| 4 | Timesheet and attendance submit, "wrap up my day" | Yes, same way |
| 5 | Chat and popups merged, new overdue and long-timer warnings | No new writes |

Each phase is testable on its own and sits behind an on/off switch.

**Testing:** a list of about 60 sample sentences with the expected intent; each write tried once on a test account, comparing the record with one made by hand.

**Honest limits:** free-tier Gemini has rate limits; popups work only while the app is open (email and offline alerts need the agent service running); it cannot do anything the user could not do on screen.

## 7. Decisions needed

1. Overdue task: email draft to the manager (no database change), or a tracked request (new table)?
2. Approve a separate backend fix for the open `/api/ai/query` endpoint?
3. Is free-tier Gemini acceptable for staff messages, or should a paid key be used?
