// supervisorCompanion.js - the Supervisor Agent's personal assistant layer.
//
// It sits ON TOP of the app:
//   * reads only through the app's existing GET endpoints / helpers
//   * never writes to the database and changes no app logic
//   * it checks the person in, and starts the task they pick, by pressing the app's own
//     buttons, and only after they say so
// What was already shown/snoozed is remembered in this browser (localStorage) only.

import { state } from '../state.js';
import { API_BASE_URL } from '../config.js';
import { fetchAttendanceStatus, isCheckedIn, getTotalSecondsToday } from './attendanceRenderer.js';
import { detect, rankTasks, weekSummary, activeTaskSeconds, mondayOf as weekStartDate, isEndOfDay, END_OF_DAY, hm } from './timeTrackerAgent.js';
import { agentApi } from './agentApi.js';
import { showDialog, showToast, showPlainToast, mountDock, isDialogOpen } from './supervisorUI.js';
import { taskLabel } from './taskLabel.js';
import { isEnabled } from './featureFlags.js';
import * as meetings from './dailyMeetings.js';
import { isSuperAdminUser } from '../utils/accessControl.js';

const BASE = API_BASE_URL.replace(/\/$/, '');
const TICK_MS = 60 * 1000;
const INBOX_MS = 3 * 60 * 1000;
const SNOOZE_CHECKIN_MIN = 15;
const SNOOZE_TASK_MIN = 30;
const TASK_GRACE_MIN = 5;          // time to pick a task after checking in
const DATA_MS = 5 * 60 * 1000;     // how often tasks and time logs are re-read

let started = false;
let emp = '';
let dock = null;
let wasCheckedIn = null;
let checkedInSince = 0;
let lastInboxAt = 0;
let busy = false;
const summary = { checkedIn: null, taskRunning: null, pending: 0, timesheetDue: false };

// Optional add-ons (the L1 assistant registers some; the manager shell registers
// inbox + dockItems for approvers). Empty for everyone else.
const addOns = { findings: () => [], handlers: {}, dockItems: () => [], inbox: async () => {} };
export const extendSupervisor = (extra) => Object.assign(addOns, extra);

// ------------------------------------------------------------------ helpers
const pad = (n) => String(n).padStart(2, '0');
const ymd = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const firstName = () => String(state.user?.name || '').trim().split(/\s+/)[0] || 'there';
const greeting = () => { const h = new Date().getHours(); return h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening'; };
const go = (hash) => { window.location.hash = hash; };
const niceDate = (s) => { const d = new Date(`${String(s).slice(0, 10)}T00:00:00`); return isNaN(d) ? String(s) : d.toLocaleDateString([], { day: 'numeric', month: 'short' }); };

const storeKey = (k) => `sv_${emp}_${k}`;
const load = (k, dflt = null) => { try { const v = localStorage.getItem(storeKey(k)); return v === null ? dflt : JSON.parse(v); } catch { return dflt; } };
const save = (k, v) => { try { localStorage.setItem(storeKey(k), JSON.stringify(v)); } catch { /* private mode */ } };
const snoozed = (k) => Date.now() < (load(`snooze_${k}`, 0) || 0);
const snooze = (k, minutes) => save(`snooze_${k}`, Date.now() + minutes * 60000);
const doneToday = (k) => load(`day_${k}`) === ymd();
const markToday = (k) => save(`day_${k}`, ymd());

async function getJSON(path) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 15000);
  try {
    const token = localStorage.getItem('authToken') || sessionStorage.getItem('authToken') || '';
    const res = await fetch(`${BASE}${path}`, { signal: ctrl.signal, headers: token ? { Authorization: `Bearer ${token}` } : {} });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

// Tell the Operations Room what happened. Optional: silent if the agent service is off.
const report = (agent, text) => { agentApi.event(agent, text).catch(() => {}); };

// --------------------------------------------------- facts (module agents)
async function attendanceNow() {
  const data = await fetchAttendanceStatus(emp);
  if (!data) return null;
  const active = !!data.is_active_session;
  const workedToday = !active && (!!data.timing?.checkin_utc || (data.timing?.total_seconds_today || 0) > 0);
  return { active, workedToday };
}

async function dayOffReason() {
  const today = new Date();
  if (today.getDay() === 0) return 'Sunday';
  const holidays = await getJSON('/api/holidays');
  const list = Array.isArray(holidays) ? holidays : holidays?.value || holidays?.holidays || [];
  if (list.some((h) => String(h.crc6f_date || h.date || '').slice(0, 10) === ymd())) return 'Holiday';
  const leaves = await getJSON(`/api/leaves/${encodeURIComponent(emp)}`);
  const onLeave = (leaves?.leaves || []).some((l) => String(l.status).toLowerCase() === 'approved'
    && !String(l.day_duration || '').toLowerCase().startsWith('half')
    && String(l.start_date).slice(0, 10) <= ymd() && String(l.end_date || l.start_date).slice(0, 10) >= ymd());
  if (onLeave) return 'Approved leave';
  if (today.getDay() === 6) {
    const m = await getJSON(`/api/attendance/${encodeURIComponent(emp)}/${today.getFullYear()}/${today.getMonth() + 1}`);
    if ((m?.records || m?.attendance || []).some((r) => r.workWeek === 'mon-fri')) return 'Weekend';
  }
  return '';
}

async function taskRunning() {
  try {
    const local = JSON.parse(localStorage.getItem(`tt_active_${state.user?.id}`) || 'null');
    if (local && !local.paused) return true;
  } catch { /* ignore */ }
  const res = await getJSON(`/api/time-entries/active/${encodeURIComponent(state.user?.id)}`);
  if (!res?.success) return null; // unknown: do not nag
  if (res.active_timer) return true;
  await meetings.refreshMeetings(); // 22 plan: a running meeting is work too
  return !!meetings.runningMeeting();
}

async function openTasksOrNull() {
  const params = new URLSearchParams({ user_id: state.user?.id || '', user_name: state.user?.name || '', user_email: state.user?.email || '', role: 'l1' });
  const res = await getJSON(`/api/my-tasks?${params}`);
  if (!res?.success) return null;
  return (res.tasks || []).filter((t) => !/^(done|completed|closed|cancelled|canceled|inactive|deleted)$/i.test(String(t.task_status || '').trim()));
}

// ----------------------------------------------------------------- check-in
async function pressCheckIn() {
  const fresh = await attendanceNow();
  if (!fresh || fresh.active) return; // never press when already checked in: the button would check out
  const btn = document.getElementById('timer-btn');
  if (!btn) throw new Error('Check-in button not found');
  btn.click(); // the app's own flow: location, overtime confirmation, errors
  // the button is disabled while the app works; enabled again without a check-in means it failed
  let worked = false;
  for (let i = 0; i < 180 && !isCheckedIn(); i += 1) {
    const busy = !!document.getElementById('timer-btn')?.disabled;
    if (worked && !busy) return;
    worked = worked || busy;
    await new Promise((r) => setTimeout(r, 250));
  }
}

const clock = () => new Date().toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/** Presses the app's button and says honestly whether the person is checked in now. */
async function checkInNow() {
  await pressCheckIn();
  if (isCheckedIn()) return { title: 'You’re checked in', text: `It’s ${clock()}. Let’s pick your first task.` };
  snooze('checkin', 5);
  return { title: 'You’re not checked in yet', text: 'The check-in didn’t finish. Please use the Check In button at the top.', bad: true };
}

/** Open the assistant on a question; the page is the fallback when the assistant is switched off. */
async function askChat(question, fallback) {
  const { askAssistant } = await import('./assistant/assistant.js');
  if (!askAssistant(question)) go(fallback);
}

async function offerCheckIn({ force = false } = {}) {
  if (isDialogOpen() || (!force && (snoozed('checkin') || doneToday('away')))) return;
  const result = await showDialog({
    icon: 'fa-fingerprint',
    eyebrow: 'Supervisor · Attendance Agent',
    topic: force ? '' : 'starting your day',
    still: () => !isCheckedIn(),
    hello: `${greeting()}, ${firstName()}!`,
    nudge: 'You haven’t checked in yet. Shall I check you in?',
    quick: [
      { id: 'primary', label: 'Yes, check me in', main: true, busy: 'Checking you in…', run: checkInNow },
      { id: 'secondary', label: `In ${SNOOZE_CHECKIN_MIN} minutes` },
      { id: 'away', label: 'I’m away today' },
    ],
    title: `${greeting()}, ${firstName()}. You haven’t checked in yet`,
    message: 'Shall I check you in now? I’ll use the same Check In button you would, then help you pick your first task.',
    facts: [
      { label: 'Time now', value: clock() },
      { label: 'Today', value: new Date().toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' }) },
      { label: 'Status', value: 'Not in' },
    ],
    primary: 'Yes, check me in',
    secondary: `Remind me in ${SNOOZE_CHECKIN_MIN} minutes`,
    busyLabel: 'Checking you in…',
    footnote: 'Nothing happens unless you say yes.',
    onPrimary: async () => {
      const done = await checkInNow();
      if (done.bad) showToast({ tone: 'warn', icon: 'fa-triangle-exclamation', kicker: 'Attendance Agent', title: done.title, message: done.text, duration: 12000 });
    },
  });
  if (result === 'away') {
    markToday('away');
    report('attendance', `${emp} said they are away today`);
    await askChat('I’m away today', '#/leave-my');
    return;
  }
  if (result !== 'primary') {
    snooze('checkin', SNOOZE_CHECKIN_MIN);
    if (result === 'secondary') report('attendance', `${emp} postponed check-in`);
    return;
  }
  if (isCheckedIn()) {
    report('attendance', `${emp} checked in via Supervisor (user confirmed)`);
    wasCheckedIn = true;
    checkedInSince = Date.now();
    await askTask(true, true);
  }
}

/** Starts the picked task with My Tasks' own play button, and says whether the server recorded it. */
async function startTask(task) {
  snooze('task', TASK_GRACE_MIN);
  const name = taskLabel(task, 'your task');
  let done;
  try {
    const { pressTimer } = await import('./assistant/actions.js');
    done = await pressTimer(task.guid, name, true);
  } catch (err) {
    console.warn('[SUPERVISOR] start task failed', err);
    done = { text: 'I couldn’t start it. Please press play on My Tasks.' };
  }
  if (done.ok) report('timesheet', `${emp} started a task via Supervisor`);
  return { name, ...done };
}

async function askTask(justCheckedIn, direct = false) {
  if (isDialogOpen()) return;
  const [tasks, { logs }] = await Promise.all([openTasksOrNull(), trackerData()]);
  const ranked = rankTasks((tasks || []).filter((t) => t.guid), logs);
  const paused = activeTimer()?.paused ? activeTimer().task_guid : '';
  const when = (r) => (r.late ? (r.daysLate ? `${r.daysLate} day${r.daysLate > 1 ? 's' : ''} overdue` : 'overdue today')
    : r.group === 1 ? 'due today' : r.day ? `due ${niceDate(r.day)}` : '');
  const none = !!tasks && !ranked.length;
  let started = null;
  const result = await showDialog({
    tone: justCheckedIn ? 'good' : 'warn',
    icon: justCheckedIn ? 'fa-check' : 'fa-stopwatch',
    eyebrow: 'Supervisor · Time Tracker Agent',
    topic: direct ? '' : justCheckedIn ? 'your first task today' : 'your task timer',
    still: () => isCheckedIn() && !(activeTimer() && !activeTimer().paused) && !meetings.runningMeeting(),
    nudge: none ? 'You’re checked in, but you have no open task.'
      : justCheckedIn ? 'You’re checked in. Which task shall I start for you?' : 'You’re checked in, but no task is running. Which one shall I start?',
    openLabel: none ? 'Open' : 'Choose a task',
    title: justCheckedIn ? 'You’re checked in. Which task shall I start?' : 'No task is running. Which one shall I start?',
    message: !tasks ? 'I couldn’t load your tasks just now. You can start one from My Tasks.'
      : none ? 'I couldn’t find an open task for you. Shall I draft a request to your manager for a new one?'
        : 'Pick one and I’ll start its timer for you.',
    choices: ranked.map((r) => ({
      id: `task:${r.task.guid}`,
      icon: r.late ? 'fa-triangle-exclamation' : r.task.guid === paused ? 'fa-pause' : 'fa-play',
      title: taskLabel(r.task, 'Task'),
      subtitle: [when(r), r.task.guid === paused ? 'paused' : r.group === 2 ? `last worked on ${niceDate(r.worked)}` : '', r.task.project_id, r.task.task_priority].filter(Boolean).join(' · '),
    })),
    search: ranked.length > 5 ? 'Search your tasks' : '',
    busyLabel: 'Starting its timer…',
    onChoice: async (id) => { started = await startTask(ranked.find((r) => `task:${r.task.guid}` === id).task); },
    primary: none ? 'Yes, draft the request' : ranked.length ? '' : 'Open My Tasks',
    secondary: 'Not now',
  });
  if (started) {
    showToast(started.ok
      ? { tone: 'good', icon: 'fa-play', kicker: 'Time Tracker Agent', title: `“${started.name}” is running`, message: 'I started its timer. Pause it on My Tasks when you stop.', duration: 9000 }
      : { tone: 'warn', icon: 'fa-triangle-exclamation', kicker: 'Time Tracker Agent', title: `“${started.name}” may not be running`, message: started.text, duration: 0 });
  } else if (result === 'primary') {
    snooze('task', none ? SNOOZE_TASK_MIN : TASK_GRACE_MIN);
    if (none) await askChat('Request a new task', '#/time-my-tasks');
    else go('#/time-my-tasks');
  } else snooze('task', SNOOZE_TASK_MIN);
}

// ----------------------------------------------------- attendance: recap
function recapCard(rec, dateStr) {
  const status = String(rec?.status || '').toUpperCase();
  const map = {
    P: ['good', 'fa-circle-check', 'marked Present'],
    H: ['warn', 'fa-circle-half-stroke', 'marked Half Day'],
    HL: ['warn', 'fa-circle-half-stroke', 'marked Half Day'],
    A: ['bad', 'fa-circle-xmark', 'marked Absent'],
    CL: ['info', 'fa-umbrella-beach', 'recorded as Casual Leave'],
    SL: ['info', 'fa-house-medical', 'recorded as Sick Leave'],
    CO: ['info', 'fa-umbrella-beach', 'recorded as Comp Off'],
  };
  const [tone, icon, phrase] = map[status] || ['info', 'fa-calendar-day', 'not marked yet'];
  const hrs = Number(rec?.duration || 0);
  const hm = (h) => { const m = Math.round(h * 60); return `${Math.floor(m / 60)}h ${pad(m % 60)}m`; };
  const worked = hrs ? hm(hrs) : '—';
  const clock = (v) => (v ? String(v).replace(/^.*T/, '').slice(0, 5) : '—');
  const mins = (v) => { const [h, m] = clock(v).split(':').map(Number); return h * 60 + m; };
  const issues = [];
  const span = rec?.checkIn && rec?.checkOut ? (mins(rec.checkOut) - mins(rec.checkIn)) / 60 : 0;
  if (span > 0 && hrs > span + 0.1) issues.push(`Recorded hours (${hm(hrs)}) exceed the time from check-in to check-out (${hm(span)}).`);
  if (rec?.checkIn && !rec?.checkOut) issues.push('No check-out was recorded.');
  if (rec?.isLate) issues.push('The check-in was after your grace time.');
  if (status === 'P' && hrs > 0 && hrs < 4) issues.push('The hours look low for a Present day.');
  if (status === 'A' && hrs >= 4) issues.push('Hours were recorded but the day shows Absent.');
  const label = new Date(`${dateStr}T00:00:00`).toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'short' });
  const isYesterday = dateStr === ymd(new Date(Date.now() - 86400000));
  showToast({
    tone: issues.length && tone === 'good' ? 'warn' : tone,
    icon,
    kicker: 'Attendance Agent',
    title: `${isYesterday ? 'Yesterday' : label} was ${phrase}`,
    message: issues.length ? `${issues.join(' ')} Please check your attendance.` : `${label}: everything looks in order.`,
    facts: [{ label: 'Check in', value: clock(rec?.checkIn) }, { label: 'Check out', value: clock(rec?.checkOut) }, { label: 'Worked', value: worked }],
    action: 'View attendance',
    onAction: () => go('#/attendance-my'),
    duration: issues.length ? 0 : 20000,
    key: 'recap',
    topic: isYesterday ? 'yesterday’s attendance' : `your attendance on ${label}`,
  });
}

async function attendanceRecap() {
  if (doneToday('recap')) return;
  const months = {};
  for (let back = 1; back <= 5; back += 1) {
    const d = new Date();
    d.setDate(d.getDate() - back);
    if (d.getDay() === 0) continue;
    const key = `${d.getFullYear()}/${d.getMonth() + 1}`;
    if (!months[key]) months[key] = await getJSON(`/api/attendance/${encodeURIComponent(emp)}/${key}`);
    if (!months[key]) return; // service unavailable: try again later
    const rec = (months[key].records || months[key].attendance || []).find((r) => Number(r.day) === d.getDate());
    if (rec && (rec.status || rec.checkIn)) {
      recapCard(rec, ymd(d));
      markToday('recap');
      report('attendance', `Recap of ${ymd(d)} shown to ${emp}`);
      return;
    }
  }
}

// ------------------------------------------------------------------- inbox
const normStatus = (s) => {
  const v = String(s || '').toLowerCase();
  if (v.startsWith('approv') || v === 'accepted') return 'approved';
  if (v.startsWith('reject')) return 'rejected';
  if (v.startsWith('pending') || v === 'submitted') return 'pending';
  return '';
};

const KINDS = {
  leave: { noun: 'leave request', icon: 'fa-umbrella-beach', agent: 'leave' },
  attendance: { noun: 'attendance report', icon: 'fa-calendar-check', agent: 'attendance' },
  timesheet: { noun: 'timesheet', icon: 'fa-business-time', agent: 'timesheet' },
};

function mondayOf(s) {
  const d = new Date(`${String(s).slice(0, 10)}T00:00:00`);
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return ymd(d);
}

async function inboxItems() {
  const q = `employee_id=${encodeURIComponent(emp)}`;
  const [lv, att, ts] = await Promise.all([
    getJSON(`/api/leaves/${encodeURIComponent(emp)}`),
    getJSON(`/api/attendance/submissions?${q}`),
    getJSON(`/api/time-tracker/timesheet/submissions?${q}`),
  ]);
  const items = [];
  (lv?.leaves || []).forEach((l) => items.push({
    kind: 'leave', id: `leave:${l.leave_id}`, status: normStatus(l.status),
    label: `${l.leave_type || 'Leave'} · ${niceDate(l.start_date)}${l.end_date && l.end_date !== l.start_date ? ` – ${niceDate(l.end_date)}` : ''}`,
    reason: l.rejection_reason || l.approval_comments || '',
  }));
  (att?.items || []).forEach((a) => items.push({
    kind: 'attendance', id: `att:${a.marker_id}`, status: normStatus(a.status),
    label: a.year && a.month ? new Date(a.year, a.month - 1, 1).toLocaleDateString([], { month: 'long', year: 'numeric' }) : 'Monthly report',
    reason: a.rejection_reason || '',
  }));
  const weeks = {};
  (ts?.items || []).forEach((e) => {
    if (!e.date) return;
    const wk = mondayOf(e.date);
    const st = normStatus(e.status);
    const rank = { approved: 3, pending: 2, rejected: 1 }[st] || 0;
    if (!weeks[wk] || rank > weeks[wk].rank) weeks[wk] = { rank, status: st, reason: e.reject_comment || e.comment || '' };
  });
  Object.entries(weeks).forEach(([wk, w]) => items.push({ kind: 'timesheet', id: `ts:${wk}`, status: w.status, label: `Week of ${niceDate(wk)}`, reason: w.reason }));
  return { items: items.filter((i) => i.status), weeks, complete: !!(lv && att && ts) };
}

function decisionCard(it) {
  const k = KINDS[it.kind];
  const ok = it.status === 'approved';
  showToast({
    tone: ok ? 'good' : 'bad',
    icon: ok ? 'fa-circle-check' : 'fa-circle-xmark',
    kicker: 'Inbox · Supervisor',
    title: `Your ${k.noun} was ${it.status}`,
    message: `${it.label}${!ok && it.reason ? ` — “${it.reason}”` : ok ? '. You’re all set.' : '. Check the inbox and resubmit if needed.'}`,
    action: 'Open inbox',
    onAction: () => go('#/inbox'),
    duration: ok ? 18000 : 0,
    key: `${it.id}:${it.status}`,
    topic: `your ${k.noun}`,
    lead: ok ? 'Good news. Want to see it?' : 'Let’s look at why, and send it again.',
  });
  if (!it.id.startsWith('preview')) report(k.agent, `${emp}: ${k.noun} ${it.status}`);
}

/** What others ask of this person: new requests from the team, and task requests to decide. */
async function checkApprovals() {
  lastInboxAt = Date.now();
  // approvers: new requests from their team (manager shell). Never blocks the rest.
  try { await addOns.inbox(); } catch (err) { console.warn('[SUPERVISOR] team inbox skipped:', err); }
  // 15 plan (phase 2): task & due-date requests (approvals + outcomes)
  try {
    const { checkRequestDesk } = await import('./assistant/requestDesk.js');
    await checkRequestDesk();
  } catch (err) { console.warn('[SUPERVISOR] request desk skipped:', err); }
}

async function checkInbox() {
  const { items, complete } = await inboxItems();
  lastInboxAt = Date.now();
  const seen = load('inbox', null);
  const nowMap = {};
  items.forEach((i) => { nowMap[i.id] = i.status; });
  if (seen) {
    items.filter((i) => i.status !== 'pending' && seen[i.id] !== i.status && (seen[i.id] === 'pending' || complete))
      .slice(0, 3).forEach(decisionCard);
  }
  // first run only records a baseline, so old decisions don't flood the screen
  if (complete || seen) save('inbox', { ...(seen || {}), ...nowMap });

  const pending = items.filter((i) => i.status === 'pending');
  summary.pending = pending.length;
  if (pending.length && !doneToday('pending')) {
    markToday('pending');
    const count = (kind) => pending.filter((p) => p.kind === kind).length;
    showToast({
      tone: 'info', icon: 'fa-inbox', kicker: 'Inbox · Supervisor',
      title: `${pending.length} request${pending.length > 1 ? 's' : ''} still awaiting approval`,
      message: pending.slice(0, 2).map((p) => `${KINDS[p.kind].noun}: ${p.label}`).join(' · '),
      facts: [{ label: 'Leave', value: count('leave') }, { label: 'Attendance', value: count('attendance') }, { label: 'Timesheet', value: count('timesheet') }],
      action: 'Open inbox', onAction: () => go('#/inbox'), duration: 18000, key: 'pending', topic: 'requests still waiting for approval', lead: 'Want to see where they are?',
    });
  }
  await checkApprovals();
}

// ------------------------------------------------ Time Tracker agent: data
let cache = { at: 0, tasks: null, logs: null };

async function trackerData(force = false) {
  if (!force && Date.now() - cache.at < DATA_MS) return cache;
  const params = new URLSearchParams({ employee_id: emp, start_date: ymd(weekStartDate(new Date())), end_date: ymd() });
  const [tasks, res] = await Promise.all([openTasksOrNull(), getJSON(`/api/time-tracker/logs?${params}`)]);
  cache = { at: Date.now(), tasks, logs: res?.success ? res.logs || [] : null };
  return cache;
}

/** The task timer My Tasks keeps in this browser; ignored if left over from another day. */
function activeTimer() {
  try {
    const a = JSON.parse(localStorage.getItem(`tt_active_${state.user?.id}`) || 'null');
    if (!a?.task_guid || (a.session_date && a.session_date !== ymd())) return null;
    return a;
  } catch {
    return null;
  }
}

// planned time per task, for today only, remembered in this browser
const plans = () => { const p = load('plans', null); return p?.day === ymd() ? p.tasks : {}; };
const setPlan = (key, plan) => save('plans', { day: ymd(), tasks: { ...plans(), [key]: plan } });

// ---------------------------------------------- Friday: week review + submit
async function weekReview({ force = false } = {}) {
  const now = new Date();
  if (!force && (now.getDay() !== 5 || !isEndOfDay(now) || snoozed('timesheet'))) return false;
  const { weeks } = await inboxItems();
  const status = weeks[mondayOf(ymd())]?.status;
  summary.timesheetDue = now.getDay() === 5 && (!status || status === 'rejected');
  if (!force && status && status !== 'rejected') return false;
  const { logs } = await trackerData(true);
  if (!logs || isDialogOpen()) return false;
  const week = weekSummary(logs, activeTimer(), now);
  const statusText = { approved: 'Approved', pending: 'Submitted', rejected: 'Rejected' }[status] || 'Not sent';
  const submitted = status === 'approved' || status === 'pending';
  const result = await showDialog({
    tone: 'brand', icon: 'fa-flag-checkered', eyebrow: 'Supervisor · Time Tracker Agent', topic: force ? '' : 'your week',
    title: now.getDay() === 5 ? `Happy Friday, ${firstName()}. Here’s your week` : `${firstName()}, here’s your week so far`,
    message: submitted ? 'This week’s timesheet has already been sent.'
      : week.total ? 'Would you like to view your whole week and submit the timesheet?'
        : 'No time is logged this week yet. You may want to add entries before submitting.',
    facts: [{ label: 'Logged', value: hm(week.total) }, { label: 'Days', value: week.daysLogged }, { label: 'Tasks', value: week.taskCount }, { label: 'Timesheet', value: statusText }],
    bars: week.days.map((d) => ({
      label: new Date(`${d.date}T00:00:00`).toLocaleDateString([], { weekday: 'short' }),
      value: d.seconds, text: d.seconds ? `${(d.seconds / 3600).toFixed(1)}h` : '–', highlight: d.today,
    })),
    lines: week.top.map((t) => ({ title: t.name, value: hm(t.seconds) })),
    primary: submitted ? 'View my week' : 'View week and submit',
    secondary: force ? 'Close' : 'Remind me in 30 minutes',
    footnote: submitted ? '' : 'You check the hours and press SUBMIT yourself.',
  });
  if (result === 'primary') {
    snooze('timesheet', 60);
    go('#/time-my-timesheet');
    if (!submitted) showToast({ tone: 'brand', icon: 'fa-paper-plane', kicker: 'Time Tracker Agent', title: 'Check your hours, then press SUBMIT', message: 'The button is at the top of your timesheet. It sends this week to your admin.', duration: 15000 });
  } else if (!force) snooze('timesheet', 30);
  report('timesheet', `Week review shown to ${emp} (${hm(week.total)}, ${statusText.toLowerCase()})`);
  return true;
}

// -------------------------------- Supervisor: decide what to do with findings
const toMyTasks = () => go('#/time-my-tasks');
const dueLine = (t) => (t.daysLate === undefined ? 'due today' : t.daysLate === 0 ? 'overdue today' : `${t.daysLate} day${t.daysLate > 1 ? 's' : ''} late`);

const HANDLERS = {
  async T8(f) {
    if (snoozed('T8')) return false;
    const r = await showDialog({
      tone: 'bad', icon: 'fa-circle-stop', eyebrow: 'Supervisor · Time Tracker Agent', topic: 'a timer still running', still: () => !isCheckedIn() && !!activeTimer() && !activeTimer().paused,
      title: 'A task timer is running, but you’re not checked in',
      message: `“${f.taskName}” is still counting time. Stop it from My Tasks if you’ve finished.`,
      primary: 'Open My Tasks', secondary: 'Remind me later',
    });
    snooze('T8', r === 'primary' ? 10 : 30);
    if (r === 'primary') toMyTasks();
    return true;
  },
  async T6(f) {
    const r = await showDialog({
      tone: 'warn', icon: 'fa-hourglass-end', eyebrow: 'Supervisor · Time Tracker Agent', topic: 'the time you planned',
      title: `Time’s up on “${f.taskName}”`,
      message: 'You’ve used the time you planned. Are you done, or do you need longer?',
      facts: [{ label: 'Planned', value: hm(f.planned) }, { label: 'Used', value: hm(f.used) }],
      choices: [
        { id: 'add:1800', icon: 'fa-plus', title: 'Give me 30 more minutes', subtitle: 'I’ll remind you again' },
        { id: 'add:3600', icon: 'fa-plus', title: 'Give me 1 more hour', subtitle: 'I’ll remind you again' },
      ],
      primary: 'I’m done, open My Tasks', secondary: 'Don’t remind me for this task',
    });
    const plan = plans()[f.taskKey] || { base: 0 };
    if (r.startsWith('add:')) setPlan(f.taskKey, { ...plan, seconds: f.used + Number(r.slice(4)) });
    else if (r === 'dismiss') setPlan(f.taskKey, { ...plan, seconds: f.used + 900 });
    else setPlan(f.taskKey, { ...plan, seconds: 0 });
    if (r === 'primary') toMyTasks();
    return true;
  },
  async T6_PLAN(f) {
    const r = await showDialog({
      icon: 'fa-hourglass-start', eyebrow: 'Supervisor · Time Tracker Agent', topic: 'planning your task',
      title: `How long will “${f.taskName}” take?`,
      message: 'I’ll tell you when that time is used up.',
      choices: [[1800, '30 minutes'], [3600, '1 hour'], [7200, '2 hours'], [14400, '4 hours']]
        .map(([secs, label]) => ({ id: `plan:${secs}`, icon: 'fa-clock', title: label, subtitle: 'from now' })),
      secondary: 'Don’t track this one',
    });
    const seconds = r.startsWith('plan:') ? Number(r.slice(5)) : 0;
    setPlan(f.taskKey, { seconds, base: activeTaskSeconds(activeTimer(), new Date()) });
    return true;
  },
  T2_SOON(f) {
    if (doneToday(`soon_${f.taskKey}`)) return false;
    markToday(`soon_${f.taskKey}`);
    showToast({ tone: 'warn', icon: 'fa-bell', kicker: 'Time Tracker Agent', title: f.minutes > 0 ? `Due in ${f.minutes} minutes` : 'Due now', message: f.taskName, action: 'Open My Tasks', onAction: toMyTasks, duration: 0, key: `soon-${f.taskKey}`, topic: 'a task that’s due soon', lead: 'Want to finish it, or update its status?' });
    return true;
  },
  async DEADLINES(f) {
    if (doneToday('deadlines')) return false;
    markToday('deadlines');
    if (f.overdue.some((t) => t.guid)) {
      const { showOverdue } = await import('./assistant/overdueTasks.js');
      showOverdue(f.overdue); // waits for the person, so the other checks go on
      return true;
    }
    deadlineCard(f);
    return true;
  },
  T10(f) {
    // on Fridays the week review already shows the hours
    if (doneToday('gap') || new Date().getDay() === 5) return false;
    markToday('gap');
    showToast({
      tone: 'warn', icon: 'fa-puzzle-piece', kicker: 'Time Tracker Agent', title: `${hm(f.gap)} of today has no task logged`,
      message: 'Add the missing work so your timesheet matches your attendance.',
      facts: [{ label: 'Present', value: hm(f.present) }, { label: 'Logged', value: hm(f.logged) }],
      action: 'Open timesheet', onAction: () => go('#/time-my-timesheet'), duration: 0, key: 'gap', topic: 'hours you haven’t logged', lead: 'Let’s fill them in while you still remember.',
    });
    return true;
  },
};

function deadlineCard(f) {
  const all = [...f.overdue, ...f.dueToday];
  const n = f.overdue.length;
  showToast({
    tone: n ? 'bad' : 'warn', icon: n ? 'fa-triangle-exclamation' : 'fa-calendar-day', kicker: 'Time Tracker Agent',
    title: n ? `${n} task${n > 1 ? 's are' : ' is'} overdue` : `${all.length} task${all.length > 1 ? 's are' : ' is'} due today`,
    message: all.slice(0, 3).map((t) => `${taskLabel(t).length > 48 ? `${taskLabel(t).slice(0, 46)}…` : taskLabel(t)} (${dueLine(t)})`).join(' · '),
    facts: [{ label: 'Overdue', value: n }, { label: 'Due today', value: f.dueToday.length }],
    action: 'Open My Tasks', onAction: toMyTasks, duration: 0, key: 'deadlines', topic: 'your task deadlines', lead: 'Let’s go through them, starting with the latest.',
  });
}

/** Take the Time Tracker agent's findings and deliver them: urgent first, one popup at a time. */
async function runTimeTracker(checkedIn) {
  if (isDialogOpen()) return;
  const data = await trackerData();
  const active = activeTimer();
  const findings = [...addOns.findings(), ...detect({
    now: new Date(), checkedIn, tasks: data.tasks, logs: data.logs, active,
    plan: active ? plans()[active.task_guid] : null,
    attendanceSeconds: getTotalSecondsToday(),
  })];
  let cards = 0;
  for (const f of findings) {
    const isCard = ['T2_SOON', 'DEADLINES', 'T10'].includes(f.code);
    if (isCard && cards >= 2) continue;
    if (isDialogOpen()) return;
    const usual = async () => HANDLERS[f.code]?.(f);
    const shown = addOns.handlers[f.code] ? await addOns.handlers[f.code](f, usual) : await usual();
    if (!shown) continue;
    report('timesheet', `${f.code.replace('_', ' ')} raised for ${emp}`);
    if (!isCard) return; // one question per round
    cards += 1;
  }
}

// ------------------------------------------------------- expected checkout
// The server's Attendance Monitor figure (shift + owed permission make-up - time already worked), not the shift end.
let expectedCache = { at: 0, data: null };
async function expectedCheckout(force = false) {
  if (!force && Date.now() - expectedCache.at < 5 * 60000) return expectedCache.data;
  const res = await getJSON(`/api/attendance/expected-checkout/${encodeURIComponent(emp)}`);
  expectedCache = { at: Date.now(), data: res?.success && res.active && res.expected_checkout_ts ? res : null };
  return expectedCache.data;
}

const expectedClock = (ts) => new Date(ts * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

/** On check-in: say when the person can check out. Near and at that time: say it again. Each once per expected time. */
async function expectedCheckoutNotices(justCheckedIn) {
  if (isDialogOpen()) return;
  const info = await expectedCheckout(justCheckedIn);
  if (!info) return;
  const ts = Number(info.expected_checkout_ts);
  const at = expectedClock(ts);
  const left = Math.round((ts * 1000 - Date.now()) / 60000);
  const once = (kind) => {
    const key = `exp_${kind}`;
    if (load(key) === `${ymd()}_${ts}`) return false;
    save(key, `${ymd()}_${ts}`);
    return true;
  };
  const owed = Number(info.owed_hours || 0);
  const facts = [{ label: 'Expected checkout', value: at }, ...(owed > 0 ? [{ label: 'Includes make-up', value: `${owed}h` }] : [])];
  if (justCheckedIn && left > 5 && once('in')) {
    showToast({ tone: 'good', icon: 'fa-right-from-bracket', kicker: 'Attendance Agent', title: `You can check out at ${at}`,
      message: owed > 0 ? 'This includes the permission time you chose to make up today.' : 'That completes your shift hours for today.',
      facts, duration: 12000, key: 'expected-in' });
  } else if (left <= 5 && left > 0 && once('soon')) {
    showToast({ tone: 'warn', icon: 'fa-hourglass-end', kicker: 'Attendance Agent', title: `Your expected checkout is in ${left} min`,
      message: 'Wrap up your tasks and stop your timer before you check out.', facts, duration: 0, key: 'expected-soon' });
  } else if (left <= 0 && once('now')) {
    showToast({ tone: 'warn', icon: 'fa-right-from-bracket', kicker: 'Attendance Agent', title: 'You have reached your expected checkout',
      message: 'Please check out if you are done for the day.', facts, duration: 0, key: 'expected-now' });
  }
}

// ------------------------------------------------- daily meetings (22 plan, B1)
const WARN_MS = 5 * 60000;
let watching = false;

/** A scheduled meeting that should have started by itself since the last look. */
const startedSinceLastLook = () => {
  const lastLook = meetings.serverNow() - meetings.meetingsAge();
  const today = meetings.meetingsToday();
  return !!today && today.meetings.some((m) => {
    if (!m.auto_start || !m.is_active) return false;
    const at = Date.parse(`${today.today}T${m.start_time}:00+05:30`) + 25000; // the server looks every 20 seconds
    return at > lastLook && at <= meetings.serverNow();
  });
};

/** Says that a meeting started by itself, and asks five minutes before its planned end. Ignored, the meeting runs on. */
async function watchMeetings() {
  if (watching || document.hidden || !state.authenticated || !isEnabled('DAILY_MEETINGS') || isSuperAdminUser()) return;
  watching = true;
  try {
    if (meetings.meetingsAge() > TICK_MS || startedSinceLastLook()) await meetings.refreshMeetings();
    const run = meetings.runningMeeting();
    if (!run) return;
    if (run.auto_started && load('meeting_started') !== run.session_id) {
      save('meeting_started', run.session_id);
      const task = activeTimer()?.paused ? ` “${taskLabel(activeTimer(), 'Your task')}” is paused until it ends.` : '';
      // the slide-in card: seen at once, also when other agent messages are waiting
      showPlainToast({ tone: 'good', icon: 'fa-people-group', kicker: 'Time Tracker Agent', title: `${run.name} has started`,
        message: `Its timer is running.${task} Stop it if you are not joining.`, action: 'Show my meetings', onAction: toMyTasks, duration: 20000, key: 'meeting-started' });
    }
    const end = Date.parse(run.planned_end_at || '');
    const cycle = `${run.session_id}|${run.planned_end_at}`;
    if (!end || run.prompt_answered || meetings.serverNow() < end - WARN_MS || load('meeting_asked') === cycle) return;
    save('meeting_asked', cycle);
    askExtend(run, end);
  } catch (err) {
    console.warn('[SUPERVISOR] meeting check skipped:', err);
  } finally {
    watching = false;
  }
}

async function askExtend(run, end) {
  const left = Math.ceil((end - meetings.serverNow()) / 60000);
  const same = () => meetings.runningMeeting()?.session_id === run.session_id;
  const extend = (minutes) => async () => {
    await meetings.extendMeeting(run.session_id, minutes);
    return { title: `${minutes} more minutes`, text: 'I’ll ask again five minutes before the new end.' };
  };
  await showDialog({
    tone: 'warn', icon: 'fa-hourglass-end', eyebrow: 'Supervisor · Time Tracker Agent', topic: `the end of ${run.name}`, still: same,
    nudge: left > 0 ? `Your ${run.name} ends in ${left} minute${left === 1 ? '' : 's'}. Extend it?` : `Your ${run.name} has reached its planned end and is still running. Extend it?`,
    title: run.name, message: 'The timer keeps running until you stop it.',
    quick: [
      { id: 'add5', main: true, label: '+5 min', busy: 'Extending…', run: extend(5) },
      { id: 'add10', main: true, label: '+10 min', busy: 'Extending…', run: extend(10) },
      { id: 'stop', label: 'Stop now', busy: 'Stopping…', run: async () => {
        const res = await meetings.stopMeeting(run.session_id);
        return { title: 'Meeting stopped', text: res.timesheet_saved === false && !res.already_stopped ? 'Your time is kept and will reach your timesheet shortly.' : 'The time is on your timesheet.' };
      } },
      { id: 'dismiss', label: 'Dismiss', run: async () => { await meetings.dismissExtend(run.session_id); } },
    ],
  });
}

// ------------------------------------------------ daily checklists (22 plan, B2)
/** Once a day, after the reminder time: what is still unticked. The server decides who and what. */
async function checklistReminder() {
  if (!isEnabled('DAILY_CHECKLISTS') || doneToday('checklist') || isDialogOpen()) return;
  const open = (await getJSON('/api/checklists/pending'))?.items || [];
  if (!open.length) return;
  markToday('checklist');
  const n = open.length;
  showToast({ tone: 'warn', icon: 'fa-list-check', kicker: 'Time Tracker Agent', title: `You have ${n} checklist item${n > 1 ? 's' : ''} still open today`,
    message: `${open.slice(0, 3).map((i) => i.title).join(' · ')}${n > 3 ? ` · and ${n - 3} more` : ''}`,
    action: 'Open the checklist', onAction: () => go(`#/time-internal-works?id=${encodeURIComponent(open[0].project_id)}`), duration: 0, key: 'checklist', topic: 'your daily checklist', lead: 'Shall we tick them off?' });
}

// -------------------------------------------------------------------- loop
async function tick() {
  if (busy || document.hidden || !state.authenticated) return;
  if (String(window.location.hash).startsWith('#/faceauth')) return;
  busy = true;
  try {
    if (isSuperAdminUser()) { // no check-in, timer, week or recap for a super admin: only what others ask of them
      if (Date.now() - lastInboxAt > INBOX_MS) await checkApprovals();
      return;
    }
    const att = await attendanceNow();
    if (att) {
      summary.checkedIn = att.active;
      // a timer left running while checked out comes before the check-in question
      if (!att.active && activeTimer() && !activeTimer().paused) await runTimeTracker(false);
      if (att.active) {
        let running = await taskRunning();
        if (wasCheckedIn === false) {
          checkedInSince = Date.now();
          if (!running) { await askTask(true); running = await taskRunning(); }
        }
        summary.taskRunning = running;
        await expectedCheckoutNotices(wasCheckedIn === false);
        if (running === false && !snoozed('task') && Date.now() - checkedInSince > TASK_GRACE_MIN * 60000) await askTask(false);
      } else {
        summary.taskRunning = null;
        if (!att.workedToday && !snoozed('checkin') && !(await dayOffReason())) await offerCheckIn();
      }
      wasCheckedIn = att.active || isCheckedIn(); // the person may have checked in through the question above
    }
    if (!isDialogOpen()) await weekReview();
    if (att?.active) await runTimeTracker(true);
    if (att?.active) await checklistReminder();
    if (Date.now() - lastInboxAt > INBOX_MS) await checkInbox();
    await attendanceRecap();
    updateBadge();
  } catch (err) {
    console.warn('[SUPERVISOR] check skipped:', err);
  } finally {
    busy = false;
  }
}

function updateBadge() {
  dock?.setBadge((summary.checkedIn === false ? 1 : 0) + (summary.checkedIn && summary.taskRunning === false ? 1 : 0)
    + (summary.pending ? 1 : 0) + (summary.timesheetDue ? 1 : 0));
}

function dockItems() {
  if (isSuperAdminUser()) {
    return [...addOns.dockItems(), { icon: 'fa-inbox', title: 'Inbox', subtitle: 'Everything waiting for a decision', run: () => go('#/inbox') }];
  }
  return [
    ...addOns.dockItems(),
    {
      icon: 'fa-fingerprint', title: summary.checkedIn ? 'Checked in' : 'Check in',
      subtitle: summary.checkedIn ? 'Your day is running' : 'Let me do it for you',
      run: () => (summary.checkedIn ? go('#/attendance-my') : offerCheckIn({ force: true })),
    },
    { icon: 'fa-stopwatch', title: 'My Tasks', subtitle: meetings.runningMeeting() ? `${meetings.runningMeeting().name} is running` : summary.taskRunning ? 'A task timer is running' : 'No task running', run: () => go('#/time-my-tasks') },
    { icon: 'fa-flag-checkered', title: 'My week', subtitle: 'Review hours and submit', run: () => weekReview({ force: true }) },
    { icon: 'fa-inbox', title: 'Inbox', subtitle: summary.pending ? `${summary.pending} awaiting approval` : 'Nothing pending', run: () => go('#/inbox') },
    { icon: 'fa-calendar-check', title: 'Yesterday’s attendance', subtitle: 'Show the recap again', run: () => { save('day_recap', ''); attendanceRecap(); } },
    { icon: 'fa-flask', title: 'Preview the popups', subtitle: 'Sample content, changes nothing', run: previewAll },
  ];
}

/** Sample versions of every popup. Performs no check-in and no navigation by itself. */
export async function previewAll() {
  await showDialog({
    icon: 'fa-fingerprint', eyebrow: 'Preview · Attendance Agent', title: `${greeting()}, ${firstName()}. You haven’t checked in yet`,
    message: 'Shall I check you in now?', facts: [{ label: 'Time now', value: '10:16' }, { label: 'Shift', value: '10:00' }, { label: 'Status', value: 'Not in' }],
    primary: 'Yes, check me in', secondary: 'Remind me later', footnote: 'Preview only. No check-in happens.',
  });
  await showDialog({
    tone: 'good', icon: 'fa-check', eyebrow: 'Preview · Time Tracker Agent', title: 'You’re checked in. What will you work on?',
    message: 'Pick one and I’ll start its timer for you.',
    choices: [{ id: 'a', title: 'Payroll export API', subtitle: 'HRMS · High · due today' }, { id: 'b', title: 'Leave calendar fixes', subtitle: 'HRMS · Medium' }],
    secondary: 'Not now',
  });
  await showDialog({
    icon: 'fa-flag-checkered', eyebrow: 'Preview · Time Tracker Agent', title: `Happy Friday, ${firstName()}. Here’s your week`,
    message: 'Would you like to view your whole week and submit the timesheet?',
    facts: [{ label: 'Logged', value: '36h 20m' }, { label: 'Days', value: 5 }, { label: 'Tasks', value: 4 }, { label: 'Timesheet', value: 'Not sent' }],
    bars: [['Mon', 8.2], ['Tue', 7.5], ['Wed', 8.0], ['Thu', 6.4], ['Fri', 6.2]].map(([label, h]) => ({ label, value: h * 3600, text: `${h}h`, highlight: label === 'Fri' })),
    lines: [{ title: 'Payroll export API', value: '18h 05m' }, { title: 'Leave calendar fixes', value: '11h 40m' }],
    primary: 'View week and submit', secondary: 'Remind me later', footnote: 'Preview only.',
  });
  deadlineCard({ overdue: [{ name: 'Payroll export API', daysLate: 3 }], dueToday: [{ name: 'Leave calendar fixes' }] });
  recapCard({ status: 'P', checkIn: '09:58', checkOut: '19:04', duration: 9.1 }, ymd(new Date(Date.now() - 86400000)));
  decisionCard({ kind: 'leave', id: 'preview-a', status: 'approved', label: 'Casual Leave · 18 Dec' });
  decisionCard({ kind: 'timesheet', id: 'preview-r', status: 'rejected', label: 'Week of 23 Nov', reason: 'Friday hours are missing' });
}

export function initSupervisorCompanion() {
  emp = String(state.user?.id || '').trim().toUpperCase();
  if (started || !emp.startsWith('EMP')) return;
  started = true;
  dock = mountDock(dockItems);
  window.vtabSupervisor = { preview: previewAll };
  checkedInSince = Date.now() - TASK_GRACE_MIN * 60000 + 90000; // already checked in on load: ask after ~90s
  setTimeout(tick, 3500);
  setInterval(tick, TICK_MS);
  setTimeout(watchMeetings, 5000);
  setInterval(watchMeetings, 15000);
  window.addEventListener('meetingChanged', () => setTimeout(watchMeetings, 1500));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) setTimeout(tick, 1500); });
  // pressing the app's own button: react within seconds, not at the next minute
  document.addEventListener('click', (e) => { if (e.target.closest?.('#timer-btn, .toggle-timer')) setTimeout(tick, 6000); }, true);
}
