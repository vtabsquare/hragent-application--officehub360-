// agentGuides.js - what each agent alert is about and how the agent helps with it.
// One line per scenario: [agent, what it is about, page that fixes it, the offer, steps shown on that page].
// Wording and navigation only. The facts always come from the alert itself, and nothing here changes any record.
import { canViewApplication } from '../utils/roleSettings.js';
import { isEnabled } from './featureFlags.js';

export const AGENT_LOOK = {
  supervisor: ['Supervisor', 'fa-brain', '#6366f1', '#a855f7'],
  attendance: ['Attendance agent', 'fa-clock', '#0ea5e9', '#6366f1'],
  leave: ['Leave agent', 'fa-umbrella-beach', '#10b981', '#0ea5e9'],
  permission: ['Permission agent', 'fa-hourglass-half', '#14b8a6', '#6366f1'],
  employee: ['Employee agent', 'fa-sitemap', '#8b5cf6', '#ec4899'],
  policy: ['Policy agent', 'fa-scale-balanced', '#6366f1', '#0ea5e9'],
  timesheet: ['Timesheet agent', 'fa-business-time', '#7c3aed', '#f43f5e'],
  project: ['Project agent', 'fa-diagram-project', '#2563eb', '#8b5cf6'],
  analytics: ['Analytics agent', 'fa-chart-pie', '#0891b2', '#8b5cf6'],
  communication: ['Communication agent', 'fa-paper-plane', '#6366f1', '#06b6d4'],
  learning: ['Learning agent', 'fa-graduation-cap', '#a855f7', '#f59e0b'],
};

// page: [what to call it in "Take me to ...", permission that opens it]
const PAGES = {
  '#/time-my-timesheet': ['my timesheet', 'time_my_timesheet'], '#/time-my-tasks': ['my tasks', 'time_my_tasks'],
  '#/time-team-timesheet': ['the team timesheet', 'time_team_timesheet'], '#/time-projects': ['projects', 'time_projects'],
  '#/time-clients': ['clients', 'time_clients'], '#/attendance-my': ['my attendance', ''], '#/attendance-team': ['team attendance', 'attendance_team'],
  '#/attendance-holidays': ['the holiday list', ''], '#/leave-my': ['my leave', ''], '#/leave-team': ['team leave', 'leave_team'],
  '#/leave-settings': ['leave settings', 'leave_settings'], '#/permission': ['permissions', ''], '#/compoff': ['comp-off', ''],
  '#/inbox': ['the inbox', ''], '#/employees': ['employees', 'employees'], '#/team-management': ['team management', 'team_management'],
  '#/interns': ['interns', 'interns'], '#/onboarding': ['onboarding', 'onboarding'], '#/assets': ['assets', ''], '#/chat': ['chat', ''],
  '#/shift-settings': ['shift settings', 'shift_settings'], '#/login-settings': ['login settings', 'login_settings'],
  '#/role-settings': ['role settings', 'role_settings'], '#/agent-ops': ['VTAB Agents', ''],
};
if (!isEnabled('CLIENTS_SECTION')) delete PAGES['#/time-clients']; // 18 plan P2: no "take me to clients"
// The same problem seen by a manager or administrator is fixed on the team's page, not on their own.
const TEAM_PAGE = { '#/time-my-timesheet': '#/time-team-timesheet', '#/time-my-tasks': '#/time-projects', '#/attendance-my': '#/attendance-team', '#/leave-my': '#/leave-team', '#/permission': '#/inbox', '#/compoff': '#/inbox' };

const MT = '#/time-my-timesheet', TT = '#/time-team-timesheet', TASKS = '#/time-my-tasks', PRJ = '#/time-projects', ATT = '#/attendance-my', ATEAM = '#/attendance-team',
  LV = '#/leave-my', LTEAM = '#/leave-team', IN = '#/inbox', EMP = '#/employees', TEAM = '#/team-management', INT = '#/interns', AST = '#/assets', CL = isEnabled('CLIENTS_SECTION') ? '#/time-clients' : '#/time-projects', // 18 plan P2
  LOG = '#/login-settings', SH = '#/shift-settings', HOL = '#/attendance-holidays', OPS = '#/agent-ops', CHAT = '#/chat', ROLE = '#/role-settings', LSET = '#/leave-settings', PER = '#/permission', CO = '#/compoff';

const G = {
  // attendance
  ATT01: ['attendance', 'today’s check-in', ATT, 'Check in now, or tell us you’re away today.', ['Press Check In at the top of the page', 'Away today? Apply for leave or permission instead']],
  ATT02: ['attendance', 'today’s check-out', ATT, 'You still look checked in. Let’s close your day.', ['Press Check Out at the top of the page', 'Still working? Tell me to remind you later']],
  ATT03: ['attendance', 'repeated late arrivals', ATEAM, 'A quiet chat often works better than another reminder.', ['Look at the late days', 'Ask what is getting in the way', 'Consider a different shift if it keeps happening']],
  ATT04: ['attendance', 'a whole team missing check-in', ATEAM, 'This is probably a system problem, not the people.', ['Confirm with one person in the team', 'Check whether check-in is working']],
  A5: ['attendance', 'your check-in today', ATT, 'A quick reason is all I need.', []],
  A6: ['attendance', 'your check-out today', ATT, 'A quick reason is all I need.', []],
  A7: ['attendance', 'your check-out time', ATT, 'Your day was closed automatically. When did you really finish?', []],
  A8: ['attendance', 'a day off you worked', CO, 'You may be owed time off. Let’s claim it.', ['Raise a comp-off request for the day you worked']],
  A9: ['attendance', 'a check-in on a leave day', LV, 'One of the two records is wrong. Let’s put it right.', ['If you worked, ask to cancel that day’s leave', 'If you were away, tell HR about the check-in']],
  A10: ['attendance', 'a check-in from an unusual place', ATEAM, 'It may be a client visit. Worth a quick question.', ['Check the day’s record', 'Ask the person before deciding anything']],
  A11: ['attendance', 'a day with no leave request', LV, 'I can take you to the leave form.', ['Apply for leave for the day shown']],
  A12: ['attendance', 'incomplete days this month', ATT, 'Let’s sort these out before the month closes.', ['Open each day listed', 'Fix the missing check-in or check-out, or apply for leave']],
  A13: ['attendance', 'this month’s attendance', ATT, 'It only needs a last look and a submit.', ['Check the month', 'Submit it']],
  A13B: ['attendance', 'an attendance report', IN, 'It is waiting for your decision.', ['Open the report', 'Approve or reject it']],
  A15: ['attendance', 'attendance corrected by hand', ATEAM, 'There may be a cause worth fixing once.', ['Look at who was corrected and why']],
  A16: ['attendance', 'long working weeks', ATEAM, 'They may need some relief.', ['Look at the recent weeks', 'Move or delay some work']],
  S1: ['attendance', 'people with no shift', SH, 'I can take you to shift settings.', ['Give each person listed a shift']],
  S2: ['attendance', 'arrival times and shifts', SH, 'The shift may not match how they really work.', ['Compare arrivals with the shift', 'Change the shift if it suits both sides']],
  S3: ['attendance', 'your shift', ATT, 'Please check that the new times suit you.', ['See your shift and recent days']],
  S4: ['attendance', 'shift cover', LTEAM, 'Too few people may be left on a shift.', ['See who is away', 'Arrange cover or move a leave date']],
  FACEAUTH01: ['attendance', 'face verification', ATEAM, 'A new photo often solves this.', ['Ask them to verify again in good light', 'Re-register their face if it keeps failing']],
  // leave
  LEV01: ['leave', 'a leave starting tomorrow', LTEAM, 'It starts tomorrow, so it needs a decision today.', ['Open the pending request', 'Approve or reject it']],
  LEV02: ['leave', 'team cover', LTEAM, 'Several people are away at once. Let’s check the cover.', ['See who overlaps', 'Arrange cover, or ask someone to move dates']],
  LEV03: ['leave', 'a leave over the balance', LTEAM, 'The request is bigger than what they have left.', ['Check the balance', 'Approve part of it, or reject with a reason']],
  LEV04: ['leave', 'repeated leave rejections', LTEAM, 'A conversation may help more than another rejection.', ['Look at the rejected requests', 'Talk about what would work']],
  V5: ['leave', 'overlapping leave', LTEAM, 'These requests clash. You can decide them together.', ['Compare the dates', 'Decide who goes when']],
  V6: ['leave', 'cover while you’re away', TASKS, 'Some work is due while you’re on leave. Who covers it?', []],
  V7: ['leave', 'a leave request', LTEAM, 'Here is the background before you decide.', ['Open the request', 'Approve or reject it']],
  V8: ['leave', 'leave you may lose', LV, 'Let’s book it before it resets.', ['Pick your dates', 'Apply for leave']],
  V9: ['leave', 'your leave dates', LV, 'These dates are easier on the team. It’s your choice.', ['Compare the dates', 'Change the request if it suits you']],
  V10: ['leave', 'a leave pattern', LTEAM, 'It may be nothing. Please look before asking.', ['See the dates']],
  V11: ['leave', 'coming back from leave', TASKS, 'Welcome back! Here is what is waiting.', ['Look through your open tasks', 'Start with the one due first']],
  V13: ['leave', 'missing leave allocations', LSET, 'Without one, leave limits can’t be checked.', ['Set up leave for each person listed']],
  V14: ['leave', 'the yearly leave reset', LSET, 'The reset doesn’t seem to have run.', ['Check the balances', 'Run the reset if it is missing']],
  Q3: ['leave', 'a request waiting for you', IN, 'Someone is waiting for your answer.', ['Open the request', 'Approve or reject it']],
  Q4: ['leave', 'a request to decide', IN, 'Here is the background before you decide.', ['Open the request', 'Approve or reject it']],
  Q5: ['leave', 'a request you rejected', IN, 'A short reason helps them plan.', []],
  // permission, comp-off, holidays
  PRM01: ['permission', 'your permission time', ATT, 'Your permission has ended. Are you back?', ['Check in if you’re back', 'Need longer? Ask for more time']],
  PRM02: ['permission', 'permissions running over', ATEAM, 'It keeps happening, so it’s worth a chat.', ['Look at the dates', 'Ask whether longer permissions would help']],
  M3: ['permission', 'time to make up', PER, 'Let’s plan when you’ll make it up.', ['Find the permission shown', 'Mark it done once you have made up the time']],
  M4: ['permission', 'a permission starting soon', IN, 'It starts soon, so please decide now.', ['Open the request', 'Approve or reject it']],
  M5: ['permission', 'a permission in your name', PER, 'Someone raised this for you. Is it right?', ['Check the date and time', 'Tell your manager if it is wrong']],
  M6: ['permission', 'a permission on a leave day', IN, 'Both can’t be right for the same day.', ['Compare the two requests', 'Cancel the one that isn’t needed']],
  O1: ['permission', 'comp-off about to expire', LV, 'Use it before it goes.', ['Pick a day', 'Apply using comp-off']],
  COMPOFF01: ['permission', 'comp-off about to expire', LV, 'Use it before it goes.', ['Pick a day', 'Apply using comp-off']],
  O2: ['permission', 'a comp-off claim', IN, 'I couldn’t find attendance for that day.', ['Ask what they worked on', 'Approve or reject the claim']],
  O4: ['permission', 'a missing comp-off credit', LSET, 'It was approved but never added.', ['Check the balance', 'Add the missing credit']],
  O5: ['permission', 'next year’s holidays', HOL, 'Until they’re in, those days count as working days.', ['Add next year’s holidays']],
  O7: ['permission', 'the holiday list', HOL, 'A few entries need a look.', ['Fix the entries listed']],
  // timesheets
  H3: ['timesheet', 'hours you haven’t logged', MT, 'What were you working on?', []],
  H4: ['timesheet', 'missing hours', TT, 'They may be in meetings or support work with no task.', ['Look at the days listed', 'Ask what the time went on', 'Add a task for that kind of work']],
  H6: ['timesheet', 'a very long day', TT, 'A timer was probably left running.', ['Open that day', 'Ask them to correct it']],
  H7: ['timesheet', 'identical hours every day', TT, 'It may be fine, or entries may be copied forward.', ['Look at the entries', 'Ask, if they look copied']],
  H8: ['timesheet', 'hours on a leave day', MT, 'You can’t be on leave and working, so one needs fixing.', ['Find the day shown', 'Move the hours, or ask to cancel the leave']],
  H9: ['timesheet', 'a timesheet waiting for you', IN, 'It is waiting for your decision.', ['Open the timesheet', 'Approve or reject it']],
  H10: ['timesheet', 'your rejected timesheet', MT, 'A small fix and it can go back in.', ['Read the reason', 'Correct the hours', 'Submit it again']],
  H11: ['timesheet', 'hours you may have missed', MT, 'I found timer records you can use.', ['Compare them with your timesheet', 'Add what is missing']],
  H12: ['timesheet', 'your team’s week', TT, 'Here is the week in short.', ['Check anything that looks off', 'Approve the rest']],
  H13: ['timesheet', 'your timesheet', MT, 'Can I take you to your timesheet? I’ll show you the exact day.', ['Double-click each highlighted day', 'Type the right time and save', 'Tell me when you’re done. I’ll check it myself']],
  K8: ['timesheet', 'finished work with no hours', MT, 'Let’s add the time while you still remember.', ['Find the task', 'Add the time you spent']],
  K14: ['timesheet', 'your daily update', '', 'I wrote a draft for you. Copy it wherever you need it.', []],
  K15: ['timesheet', 'a timer still running', TASKS, 'Your shift is over but the timer isn’t.', ['Stop the running timer', 'Correct the time if it ran too long']],
  TS05: ['timesheet', 'missing timesheets', TT, 'A nudge now saves chasing later.', ['See who is missing', 'Send them a message']],
  TS06: ['timesheet', 'hours that don’t match attendance', TT, 'The two should be close.', ['Compare the days', 'Ask about the biggest gaps']],
  // projects and tasks
  PRJ01: ['project', 'a project deadline', PRJ, 'Overdue tasks are putting the end date at risk.', ['Open the overdue tasks', 'Reassign or re-date them', 'Move the end date if it can’t be met']],
  PRJ02: ['project', 'work piling on one person', PRJ, 'Sharing a few tasks would lower the risk.', ['Open the project', 'Give some tasks to someone else']],
  PRJ03: ['project', 'a task changing hands', PRJ, 'It keeps moving. It may be unclear.', ['Open the task', 'Agree one owner']],
  K6: ['project', 'your overdue tasks', TASKS, 'What is holding them up? Your manager can help once they know.', []],
  K7: ['project', 'someone waiting on you', TASKS, 'A colleague can’t move on without you.', ['See what they need', 'Reply, or agree a date']],
  K9: ['project', 'time on a finished task', MT, 'Was it reopened, or is the time on the wrong task?', []],
  K10: ['project', 'tasks that have gone quiet', TASKS, 'A quick status update is all it takes.', ['Open each task listed', 'Mark it finished, paused or blocked']],
  K11: ['project', 'tasks with no due date', PRJ, 'Without a date, nobody is warned in time.', ['Open the project', 'Give each task a due date']],
  K12: ['project', 'too many tasks on one day', PRJ, 'Spreading them out makes the day possible.', ['Look at that day', 'Move the less urgent ones']],
  K13: ['project', 'your plan for today', TASKS, 'I put your tasks in a sensible order. Only a suggestion.', ['Start with the first one']],
  P2: ['project', 'a project past its end date', PRJ, 'What is the reason for the delay?', []],
  P4: ['project', 'a project likely to run late', PRJ, 'There is still time to change that.', ['See what is still open', 'Add help, drop scope or move the date']],
  P7: ['project', 'a stuck phase', PRJ, 'Something may be blocking it.', ['Open the task', 'Ask the owner what they need']],
  P8: ['project', 'phases out of order', PRJ, 'A later phase started before an earlier one finished.', ['Check the phases', 'Correct the status that is wrong']],
  P9: ['project', 'projects missing basics', PRJ, 'Fill these in and I can warn you about deadlines.', ['Open each project listed', 'Add the manager, end date, people or tasks']],
  P10: ['project', 'a quiet project', PRJ, 'Is it still active?', ['Check with the team', 'Update the status if it has stopped']],
  P11: ['project', 'people who are away', PRJ, 'Let’s make sure their work is covered.', ['See what they hold', 'Reassign what can’t wait']],
  P12: ['project', 'time from outside the team', PRJ, 'Either add them, or correct the entries.', ['Open the project', 'Add them as contributors, or ask them to fix the time']],
  P13: ['project', 'a stuck task', PRJ, 'I found people who may have room for it.', ['Compare the suggestions', 'Reassign the task if you agree']],
  P14: ['project', 'a weekly project status', PRJ, 'Here is where it stands.', ['Look at anything overdue']],
  P15: ['project', 'a new project’s task list', PRJ, 'I drafted tasks from the description. Keep the ones you want.', ['Copy the draft', 'Create the tasks you want']],
  P16: ['project', 'an end date that keeps moving', PRJ, 'It may need a fresh plan.', ['Look at the changes', 'Agree a date everyone believes']],
  O6: ['project', 'a holiday near a deadline', PRJ, 'There is less time than it looks.', ['Check what is due that week', 'Bring work forward or move the date']],
  T1: ['project', 'open tasks on a closed project', PRJ, 'Either the tasks or the project status is wrong.', ['Close the tasks, or reopen the project']],
  T2: ['project', 'a task outside the team', PRJ, 'The person isn’t on that project.', ['Add them to the project, or reassign the task']],
  Z1: ['project', 'an overdue task', PRJ, 'Its owner is on leave, so it won’t move by itself.', ['Open the task', 'Reassign it or move the date']],
  Z2: ['project', 'a deadline with people away', PRJ, 'Half the team is away before the end date.', ['Plan around who is left', 'Move the date if you need to']],
  C1: ['project', 'a project’s cost', PRJ, 'It is getting close to the estimate.', ['Compare what is left with the budget', 'Talk to the client early']],
  C2: ['project', 'missing hourly rates', PRJ, 'Costs can’t be worked out without them.', ['Open each project listed', 'Fill in the rates']],
  C3: ['project', 'clients with no project', CL, 'Follow up, or tidy them away.', ['Look at each client listed']],
  C4: ['project', 'client records', CL, 'Some are duplicated or missing contact details.', ['Fix the records listed']],
  C5: ['project', 'a monthly client summary', PRJ, 'I drafted it. Please check it before you send it.', ['Copy the draft', 'Edit and send it yourself']],
  C6: ['project', 'one client’s share of time', CL, 'They are taking much more time than planned.', ['Compare the hours', 'Decide whether to re-plan or re-price']],
  C7: ['project', 'a project with no client', PRJ, 'Its client record no longer exists.', ['Link the project to the right client']],
  // people and access
  EMP01: ['employee', 'people with no reachable manager', TEAM, 'Their requests have nowhere to go.', ['Give each person a manager']],
  EMP02: ['employee', 'a new joiner with no manager', TEAM, 'Let’s give them someone to turn to.', ['Assign them to a manager']],
  EMP03: ['employee', 'an access level', LOG, 'It doesn’t match their role.', ['Check what they really need', 'Change the level if it is wrong']],
  ASSET01: ['employee', 'equipment to collect', AST, 'It is still assigned to someone who has left.', ['Collect it', 'Reassign it or mark it returned']],
  ONB01: ['employee', 'an unfinished onboarding', '#/onboarding', 'They have started, but some steps are still open.', ['See what is missing', 'Finish the open steps']],
  F3: ['employee', 'missed face checks', ATEAM, 'Their camera or photo may need attention.', ['Ask whether something is not working']],
  F4: ['employee', 'failed sign-ins', LOG, 'Someone may be trying to get into this account.', ['Ask the person whether it was them', 'If not, lock the account and reset the password']],
  F5: ['employee', 'people who left but can sign in', LOG, 'Please close these accounts today.', ['Disable each account listed']],
  F6: ['employee', 'unused accounts', LOG, 'Fewer open accounts means less risk.', ['Disable the ones nobody needs']],
  F7: ['employee', 'a sign-in at an odd hour', LOG, 'It may be normal. Worth a quick question.', ['Ask the person whether it was them']],
  F8: ['employee', 'forced sign-outs', LOG, 'This many is unusual.', ['Check who is affected and why']],
  R3: ['employee', 'approvals with nobody to decide', IN, 'The manager is away and requests are waiting.', ['Decide the urgent ones', 'Name someone to stand in']],
  R4: ['employee', 'a very large team', TEAM, 'One person can’t look after everyone well.', ['Consider moving some people']],
  R5: ['employee', 'a reporting loop', TEAM, 'Two people report to each other.', ['Correct one of the managers']],
  R6: ['employee', 'changed permissions', ROLE, 'Please confirm you expected this.', ['Compare the change', 'Undo it if it wasn’t planned']],
  R7: ['employee', 'who has admin access', LOG, 'A quick yes or no for each person.', ['Confirm each person still needs it']],
  R9: ['employee', 'people with no manager', TEAM, 'Until then, their alerts come to administrators.', ['Give each person listed a manager']],
  S5: ['employee', 'asset records', AST, 'Some records disagree.', ['Correct the assets listed']],
  S7: ['employee', 'your equipment', AST, 'Do you still have everything on the list?', []],
  S9: ['employee', 'a faulty asset', AST, 'Someone can’t work properly without it.', ['Open the asset', 'Arrange a repair or a replacement']],
  E4: ['employee', 'records left behind', EMP, 'They belong to people who were deleted.', ['Decide what to keep for each one']],
  E5: ['employee', 'a work anniversary', CHAT, 'A few kind words go a long way.', ['Say congratulations']],
  I1: ['employee', 'an internship ending soon', INT, 'Let’s decide the next step before it ends.', ['Open the intern', 'Press Edit Phases', 'Add the next phase, or agree the last day']],
  I2: ['employee', 'an internship that has ended', INT, 'What was decided?', []],
  I3: ['employee', 'an intern’s salary', INT, 'The phase is paid, but no amount is entered.', ['Open the intern', 'Press Edit Phases', 'Enter the salary']],
  I4: ['employee', 'a probation review', INT, 'I gathered the facts. The decision is yours.', ['Read the draft', 'Plan the review meeting']],
  I5: ['employee', 'intern records', INT, 'A few records disagree with each other.', ['Fix each one listed']],
  // policy
  POL01: ['policy', 'two rules that clash', OPS, 'Both can’t apply. Which one should win?', ['Read both rules', 'Change the one that is wrong']],
  POL02: ['policy', 'a repeated exception', OPS, 'It is used so often it may need its own rule.', ['Look at the cases', 'Decide whether to change the rule']],
  Q6: ['policy', 'a self-approved request', IN, 'The same person asked and approved.', ['Look at the request', 'Have someone else confirm it']],
  L1: ['policy', 'who approved a request', IN, 'It wasn’t their reporting manager.', ['Confirm it was agreed']],
  L2: ['policy', 'leave charged on a holiday', LTEAM, 'They may have lost a day they shouldn’t have.', ['Check the dates', 'Give the day back']],
  L3: ['policy', 'a wrong absent day', ATEAM, 'That day was a holiday or leave.', ['Correct the day shown']],
  // analytics, supervisor, learning
  EOD01: ['analytics', 'how today went', OPS, 'Here is the day in short.', []],
  ANL02: ['analytics', 'this week’s trends', OPS, 'Here is what changed.', []],
  ANL03: ['analytics', 'how the organisation is doing', OPS, 'Here is the overall picture.', []],
  D3: ['analytics', 'what changed this week', OPS, 'Here is the likely reason.', []],
  D4: ['analytics', 'thin staffing ahead', LTEAM, 'Let’s plan before it happens.', ['See who is away', 'Arrange cover']],
  D6: ['analytics', 'alerts people ignore', OPS, 'Fewer, better alerts work best.', ['Switch off the ones nobody uses']],
  G2: ['analytics', 'the backup', '', 'Please ask your technical team to check this today.', []],
  G3: ['analytics', 'sessions left open', ATEAM, 'Some days never closed.', ['Correct the check-out for each one']],
  G4: ['analytics', 'a sudden drop in records', '', 'Please check that this deletion was planned.', []],
  G5: ['analytics', 'changed settings', ROLE, 'Please confirm you expected this.', ['Undo it if it wasn’t planned']],
  Z3: ['supervisor', 'a private check-in', CHAT, 'This is a nudge to help, not a rating.', ['Ask how things are going', 'Listen before suggesting anything']],
  DIG01: ['supervisor', 'your daily summary', '#/agent-ops?tab=digest', 'Want to go through it together?', ['Start with the urgent ones', 'Give each case an owner']],
  LRN02: ['learning', 'what the agents learned', OPS, 'Here is the week in short.', []],
};
const DEFAULT = ['supervisor', 'something that needs you', '', 'Here is what I found.', []];

const codeOf = (item) => (String(item.workflow_id || '').match(/^WF-([A-Z0-9]+)-/) || [])[1] || '';
const allowed = (route) => {
  const need = PAGES[route.split('?')[0]]?.[1];
  try { return !need || canViewApplication(need); } catch { return true; }
};

/** Everything the assistant needs to present one alert: who speaks, about what, where to go and how to fix it. */
export function guideFor(item) {
  const code = codeOf(item);
  const [agent, topic, home, offer, steps] = G[code] || DEFAULT;
  const mine = !item.audience || item.audience === 'employee';
  let route = home, how = steps, lead = offer, about = topic;
  if (!mine && TEAM_PAGE[home]) {
    route = TEAM_PAGE[home]; how = []; lead = 'Want to look at it together?';
    about = topic.replace(/^your /, 'a team member’s ').replace(/^today’s /, 'a team member’s ').replace(/\byou haven’t\b/, 'not');
  }
  if (route && !allowed(route)) route = '';
  const [name, icon, c1, c2] = AGENT_LOOK[agent];
  return { code, agent, name, icon, c1, c2, topic: about, lead, steps: how, route, place: PAGES[route.split('?')[0]]?.[0] || '', mine };
}

export const GUIDED = Object.keys(G);

// ------------------------------------------------------------ pointing at the problem on the page
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms) {
  for (const end = Date.now() + ms; Date.now() < end; await sleep(150)) { const v = fn(); if (v) return v; }
  return null;
}

/** The days named in the facts, like "Wed 09 Dec: 13.99h" or "09 Dec 2026", oldest first. */
export function daysIn(item) {
  const text = (item.facts || []).filter((f) => /^(days?|date|latest)$/i.test(f.label)).map((f) => f.value).join('; ');
  const now = new Date();
  return [...String(text).matchAll(/(\d{1,2}) ([A-Z][a-z]{2})(?: (\d{4}))?/g)].map(([, d, m, y]) => {
    const day = new Date(`${d} ${m} ${y || now.getFullYear()}`);
    if (!y && day - now > 60 * 86400000) day.setFullYear(day.getFullYear() - 1);
    return day;
  }).filter((d) => !Number.isNaN(d.getTime())).sort((x, y) => x - y);
}

/** On My Timesheet: turn to the latest week with a problem, using the page's own arrows, then return those days' cells. */
async function timesheetDay(item, move) {
  const days = daysIn(item);
  if (!days.length) return [];
  const monday = (d) => { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; };
  const label = () => document.getElementById('ts-week-label')?.textContent.trim() || '';
  const shown = () => { const d = new Date(label().split(' - ')[0]); return Number.isNaN(d.getTime()) ? null : monday(d); };
  const want = monday(days[days.length - 1]).getTime();
  for (let i = 0; move && i < 12; i += 1) {
    const at = await until(shown, 12000);
    if (!at || !onPage(MT)) return [];
    if (at.getTime() === want) break;
    const before = label();
    document.getElementById(at.getTime() > want ? 'ts-prev-week' : 'ts-next-week')?.click();
    await until(() => label() && label() !== before, 15000);
  }
  if (!onPage(MT) || shown()?.getTime() !== want) return [];
  const cols = days.filter((d) => monday(d).getTime() === want).map((d) => (d.getDay() + 6) % 7);
  const cells = await until(() => { const c = [...document.querySelectorAll('.ts-hour-input')].filter((x) => cols.includes(Number(x.dataset.day))); return c.length ? c : null; }, move ? 6000 : 10) || [];
  const filled = cells.filter((c) => c.value && c.value !== '00:00');
  return filled.length ? filled : cells;
}

export const onPage = (route) => window.location.hash.split('?')[0] === route.split('?')[0];

/** The elements to highlight once the page is open. Empty when there is nothing exact to point at. */
export async function spotFor(item, guide, move = true) {
  if (guide.route === MT) return timesheetDay(item, move);
  if (guide.code === 'ATT01' || guide.code === 'ATT02') { const b = await until(() => document.getElementById('timer-btn'), 4000); return b ? [b] : []; }
  return [];
}
