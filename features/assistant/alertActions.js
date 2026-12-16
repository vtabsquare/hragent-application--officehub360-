// alertActions.js - shared action registry for all 145 scenarios (Plan 15, Section 6).
// Used by agentNotifications.js so popups can perform real portal actions (after Yes)
// via the same assistant flows and portal buttons as the chat assistant.
import { askAssistant } from './assistant.js';
import { agentApi } from '../agentApi.js';
import { checkRequestDesk } from './requestDesk.js';
import { openActionCard } from '../actionCard.js';

const norm = (code) => String(code || '').toUpperCase().replace(/[^A-Z0-9]/g, '');
const codeOf = (n) => norm(
  n?.scenario_id
  || n?.scenario
  || (String(n?.workflow_id || '').match(/^WF-([A-Z0-9]+)-/i) || [])[1]
  || ''
);

const askOpt = (icon, label, sub, question, main = true) => ({
  icon, label, sub, main,
  run: async (ui) => {
    ui.close();
    if (!askAssistant(question)) window.location.hash = '#/home';
  },
});

const goOpt = (icon, label, sub, hash, main = false) => ({
  icon, label, sub, main,
  run: async (ui) => {
    ui.close();
    window.location.hash = hash;
  },
});

// Action definitions by normalized scenario ID.
// Kinds:
//   does_it       -> executes user's own action after confirmation
//   gets_approval -> drafts request for manager approval
//   one_tap       -> manager decision / approval queue
//   prepared_form -> opens the exact portal form/page for review (never auto-saves)
const REGISTRY = {
  // --- Does it (22) ---
  ATT01: (n) => (!n.audience || n.audience === 'employee'
    ? [
        askOpt('fa-fingerprint', 'Check me in now', 'Uses the portal Check In button after your Yes', 'Check me in'),
        askOpt('fa-umbrella-beach', 'I’m away today', 'Draft leave or permission instead', 'I’m away today', false),
      ]
    : [goOpt('fa-users', 'Open Team Attendance', 'Check their attendance status', '#/attendance-team', true)]),
  ATT02: () => [
    askOpt('fa-right-from-bracket', 'Wrap up and check out', 'Pauses any running timer, then checks you out', 'Wrap up my day'),
  ],
  A8: () => [askOpt('fa-calendar-plus', 'Claim comp-off', 'Drafts the comp-off request for your Yes', 'Apply comp off')],
  A11: () => [askOpt('fa-umbrella-beach', 'Apply leave for this day', 'Drafts the leave request for your Yes', 'Apply leave')],
  A13: () => [askOpt('fa-calendar-check', 'Review and submit attendance', 'Checks the month and submits on your Yes', 'Submit my attendance')],
  H3: () => [askOpt('fa-clock', 'Log hours on a task', 'Adds the time to your chosen task on Yes', 'Log 1 hour on my task')],
  H8: () => [
    askOpt('fa-ban', 'Cancel the leave instead', 'Opens your pending leave to cancel if you worked', 'Cancel my leave'),
    goOpt('fa-table', 'Fix on My Timesheet', 'Move the hours to another day', '#/time-my-timesheet'),
  ],
  H10: () => [askOpt('fa-paper-plane', 'Resubmit timesheet', 'Checks the week and submits on your Yes', 'Submit my timesheet')],
  H11: () => [goOpt('fa-table', 'Review & fill on My Timesheet', 'Compare timer records with your timesheet', '#/time-my-timesheet', true)],
  H13: () => [goOpt('fa-table', 'Correct hours on My Timesheet', 'Double-click the highlighted day to fix', '#/time-my-timesheet', true)],
  K8: () => [askOpt('fa-clock', 'Log time on this task', 'Adds the time you spent on Yes', 'Log 1 hour on my task')],
  K9: () => [askOpt('fa-check', 'Mark task status', 'Update task status or log time', 'Mark my task as done')],
  K10: () => [askOpt('fa-check', 'Update task status', 'Mark it finished, paused or blocked', 'Mark my task as done')],
  K13: () => [askOpt('fa-play', 'Start a task timer', 'Pick a task and start its timer', 'Start a task timer')],
  K15: () => [askOpt('fa-pause', 'Pause running timer', 'Pauses the running timer and confirms', 'Pause my task timer')],
  PRM01: () => [
    askOpt('fa-fingerprint', 'I’m back — check me in', 'Checks you in on Yes', 'Check me in'),
    askOpt('fa-hourglass-half', 'Need more permission time', 'Drafts a permission extension', 'Apply permission', false),
  ],
  V8: () => [askOpt('fa-umbrella-beach', 'Draft leave before reset', 'Picks dates and drafts leave on Yes', 'Apply leave')],
  V9: () => [askOpt('fa-umbrella-beach', 'Review leave dates', 'Draft or update your leave request', 'Apply leave')],
  V11: () => [askOpt('fa-play', 'Start your first task', 'Lists open tasks and starts the timer', 'Start a task timer')],
  O1: () => [askOpt('fa-umbrella-beach', 'Use expiring comp-off', 'Drafts a comp-off leave request', 'Apply leave')],
  COMPOFF01: () => [askOpt('fa-umbrella-beach', 'Use expiring comp-off', 'Drafts a comp-off leave request', 'Apply leave')],
  M3: () => [goOpt('fa-hourglass-half', 'Open Permissions', 'Review and mark make-up time done', '#/permission', true)],

  // --- Gets approval (11) ---
  K6: () => [
    askOpt('fa-calendar-plus', 'Ask for more time', 'Sends a due-date request to your manager', 'Extend due date'),
    askOpt('fa-plus-circle', 'Request a new task', 'Drafts a new task for manager approval', 'Create a new task', false),
    askOpt('fa-hand', 'I’m blocked', 'Send a blocker note to your manager', 'I am blocked', false),
  ],
  K7: () => [askOpt('fa-hand', 'Send blocker update', 'Reply or notify your manager/colleague', 'I am blocked')],
  A5: () => [askOpt('fa-hourglass-half', 'Draft permission request', 'Sends a late-arrival permission if needed', 'I will be late today')],
  A6: () => [askOpt('fa-hourglass-half', 'Draft permission request', 'Sends an early-leave permission if needed', 'Apply permission')],
  A7: () => [goOpt('fa-calendar-check', 'Check & correct attendance', 'Open My Attendance for that day', '#/attendance-my', true)],
  A9: () => [
    askOpt('fa-ban', 'Cancel that leave', 'If you worked that day', 'Cancel my leave'),
    goOpt('fa-calendar-check', 'Open My Attendance', 'If you were away', '#/attendance-my'),
  ],
  A12: () => [goOpt('fa-calendar-check', 'Fix incomplete days', 'Open My Attendance to review', '#/attendance-my', true)],
  V6: () => [goOpt('fa-list-check', 'Review tasks due during leave', 'Check tasks to reassign before leave', '#/time-my-tasks', true)],
  S2: () => [goOpt('fa-clock', 'Review shift & arrivals', 'Open My Attendance', '#/attendance-my', true)],
  M5: () => [goOpt('fa-hourglass-half', 'Check permission request', 'Review or cancel in Permissions', '#/permission', true)],
  S9: () => [askOpt('fa-laptop', 'Report asset fault', 'Sends the repair/replacement request', 'My laptop is not working')],

  // --- Phase 2 Request Desk notification ---
  REQ01: (n) => [{
    icon: 'fa-list-check',
    label: n.tag === 'asked' ? 'Review & decide request' : 'Check request status',
    sub: n.tag === 'asked' ? 'Approve, change, or reject with a reason' : 'View the decision on your request',
    main: true,
    run: async (ui) => {
      ui.close();
      if (!(await checkRequestDesk({ open: true }))) window.location.hash = '#/inbox?category=tasks';
    },
  }],

  // --- One-tap decision (33) ---
  ...Object.fromEntries(['LEV01', 'LEV03', 'V5', 'V7', 'Q3', 'Q4', 'M4', 'M6', 'O2', 'A13B', 'H9', 'H12', 'R3']
    .map((k) => [k, () => [
      askOpt('fa-user-check', 'Review & decide in chat', '1-tap Approve or Reject from your team queue', 'What’s pending my approval?'),
      goOpt('fa-inbox', 'Open Inbox', 'View full details in the Inbox', '#/inbox'),
    ]])),
  ...Object.fromEntries(['P13', 'PRJ01', 'PRJ02', 'PRJ03', 'K11', 'K12', 'Z1', 'P11', 'P7', 'P8', 'P12', 'T1', 'T2', 'P15']
    .map((k) => [k, () => [
      goOpt('fa-diagram-project', 'Open Projects', 'Reassign, update dates or phases', '#/time-projects', true),
    ]])),
  ...Object.fromEntries(['TS05', 'TS06', 'H4', 'H6']
    .map((k) => [k, () => [
      goOpt('fa-business-time', 'Open Team Timesheet', 'Review entries and follow up', '#/time-team-timesheet', true),
    ]])),
  Q5: () => [goOpt('fa-inbox', 'Open Inbox', 'Add the missing rejection reason', '#/inbox', true)],
  E5: () => [goOpt('fa-comments', 'Send congratulations in Chat', 'Open team chat', '#/chat', true)],
};

/** Buttons the agents worked out from the data as it is now (agents/core/alert_actions.py). A change opens the card. */
function offerOption(n, o, main) {
  const base = { icon: o.icon, label: o.label, sub: o.needs_admin ? 'An admin has to confirm it' : o.sub || '', main };
  if (o.page) return { ...base, run: async (ui) => { ui.close(); window.location.hash = o.page; } };
  if (o.answer) return { ...base, run: async (ui) => { await agentApi.answerAlert(o.workflow_id, o.answer); await ui.say('Noted', 'The others can see your answer.', { hold: 1500 }); } };
  return { ...base, run: async (ui) => {
    ui.close();
    const card = await openActionCard(o);
    if (card && card.lines.some((x) => ['done', 'requested'].includes(x.state))) agentApi.markRead(n.id).catch(() => {});
  } };
}

const keepsOpen = (opts) => opts.map((o) => ({ ...o, own: true }));

/** Returns extra action options for a server notification `n` (from agentNotifications.js). */
export function actionsForNotification(n) {
  if ((n.offers || []).length) return keepsOpen(n.offers.map((o, i) => offerOption(n, o, i === 0)));
  const code = codeOf(n);
  const fn = REGISTRY[code];
  if (!fn) return [];
  try {
    const opts = fn(n) || [];
    // Mark notification as read/used when user acts
    return opts.map((o) => ({
      ...o,
      run: async (ui) => {
        agentApi.markRead(n.id).catch(() => {});
        await o.run(ui);
      },
    }));
  } catch {
    return [];
  }
}
