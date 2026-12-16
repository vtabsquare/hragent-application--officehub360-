// timeTrackerAgent.js - the Time Tracker sub-agent of the in-app Supervisor.
//
// It only DETECTS situations in the data it is given and hands them to the
// Supervisor as "findings". It never shows anything, never calls the network
// and never changes a timer. The Supervisor decides what the user sees.

const pad = (n) => String(n).padStart(2, '0');
export const ymd = (d = new Date()) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const hm = (secs) => { const m = Math.round(Math.max(0, secs) / 60); return `${Math.floor(m / 60)}h ${pad(m % 60)}m`; };

export const END_OF_DAY = { h: 17, m: 0 };
const GAP_MIN_ATTENDANCE = 4 * 3600; // only look for a logging gap after this much attendance
const GAP_MIN_SECONDS = 2 * 3600;

export const isEndOfDay = (now) => now.getHours() > END_OF_DAY.h || (now.getHours() === END_OF_DAY.h && now.getMinutes() >= END_OF_DAY.m);

export function mondayOf(date) {
  const d = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
  return d;
}

const dueDay = (task) => {
  const raw = String(task.due_date || '').trim();
  if (!raw) return '';
  if (/^\d{4}-\d{2}-\d{2}/.test(raw)) return raw.slice(0, 10);
  const d = new Date(raw);
  return Number.isNaN(d.getTime()) ? '' : ymd(d);
};

const dueAt = (task, day) => {
  const match = /^(\d{1,2}):(\d{2})/.exec(String(task.due_time || ''));
  return match ? new Date(`${day}T${pad(match[1])}:${match[2]}:00`) : null;
};

const daysBetween = (from, to) => Math.round((new Date(`${to}T00:00:00`) - new Date(`${from}T00:00:00`)) / 86400000);

/** Open tasks in the order they should be offered: overdue, due today, last worked on, then the rest by due date. */
export function rankTasks(tasks, logs, now = new Date()) {
  const today = ymd(now);
  const last = new Map();
  (logs || []).forEach((l) => {
    const day = String(l.work_date || '').slice(0, 10);
    [l.task_guid, l.task_id].filter(Boolean).forEach((k) => { if (day > (last.get(k) || '')) last.set(k, day); });
  });
  return (tasks || []).map((task) => {
    const day = dueDay(task);
    const worked = last.get(task.guid) || last.get(task.task_id) || '';
    const at = day === today ? dueAt(task, day) : null;
    const late = !!day && (day < today || (!!at && at < now));
    return { task, worked, day, late, daysLate: late ? daysBetween(day, today) : 0, group: late ? 0 : day === today ? 1 : worked ? 2 : 3 };
  }).sort((a, b) => a.group - b.group
    || (a.group === 2 ? b.worked.localeCompare(a.worked) : (a.day || '9999').localeCompare(b.day || '9999')));
}

/** Seconds in the current run (not yet written to the timesheet). */
export function runningSegment(active, now) {
  if (!active || active.paused || !active.started_at) return 0;
  return Math.max(0, Math.floor((now.getTime() - Number(active.started_at)) / 1000));
}

/** Seconds spent today on the active task, as My Tasks shows it. */
export const activeTaskSeconds = (active, now) => (active ? Number(active.accumulated || 0) + runningSegment(active, now) : 0);

export function loggedSecondsOn(logs, day, active, now) {
  const logged = (logs || []).filter((l) => String(l.work_date).slice(0, 10) === day).reduce((s, l) => s + Number(l.seconds || 0), 0);
  return logged + (day === ymd(now) ? runningSegment(active, now) : 0);
}

/** Monday-to-today picture of the week (Sunday-start weekends included only if worked). */
export function weekSummary(logs, active, now) {
  const start = mondayOf(now);
  const days = [];
  for (let i = 0; i < 7; i += 1) {
    const d = new Date(start); d.setDate(start.getDate() + i);
    const key = ymd(d);
    const seconds = loggedSecondsOn(logs, key, active, now);
    if (i < 5 || seconds > 0) days.push({ date: key, seconds, today: key === ymd(now) });
  }
  const tasks = new Map();
  (logs || []).filter((l) => String(l.work_date).slice(0, 10) >= ymd(start)).forEach((l) => {
    const key = l.task_guid || l.task_id || l.task_name || 'other';
    const row = tasks.get(key) || { name: l.task_name || l.task_id || 'Other work', seconds: 0 };
    row.seconds += Number(l.seconds || 0);
    tasks.set(key, row);
  });
  const top = [...tasks.values()].sort((a, b) => b.seconds - a.seconds);
  return {
    weekStart: ymd(start),
    days,
    total: days.reduce((s, d) => s + d.seconds, 0),
    daysLogged: days.filter((d) => d.seconds > 0).length,
    taskCount: top.length,
    top: top.slice(0, 3),
  };
}

/**
 * @param ctx {now, checkedIn, tasks, logs, active, plan, attendanceSeconds}
 *   tasks = open tasks (or null if not loaded), logs = this week's logs (or null),
 *   active = local running/paused timer, plan = {seconds, base} for the active task today
 * @returns findings sorted by priority (1 = most urgent)
 */
export function detect({ now, checkedIn, tasks, logs, active, plan, attendanceSeconds }) {
  const findings = [];
  const today = ymd(now);
  const running = !!(active && !active.paused);

  // T8: a task timer is running although the user is not checked in
  if (running && checkedIn === false) {
    findings.push({ code: 'T8', priority: 1, taskName: active.task_name || active.task_id || 'a task' });
  }

  // T6: planned time for the running task is used up (or not asked yet)
  if (running && checkedIn) {
    const taskKey = active.task_guid;
    const taskName = active.task_name || active.task_id || 'your task';
    if (!plan) {
      findings.push({ code: 'T6_PLAN', priority: 4, taskKey, taskName, spent: activeTaskSeconds(active, now) });
    } else if (plan.seconds > 0) {
      const used = activeTaskSeconds(active, now) - Number(plan.base || 0);
      if (used >= plan.seconds) findings.push({ code: 'T6', priority: 2, taskKey, taskName, used, planned: plan.seconds });
    }
  }

  // T1 / T2: deadlines
  if (tasks) {
    const overdue = [];
    const dueToday = [];
    tasks.forEach((t) => {
      const day = dueDay(t);
      if (!day) return;
      const item = { key: t.guid || t.task_id, guid: t.guid, taskId: t.task_id || '', project: t.project_name || t.project_id || '', name: t.task_name || t.task_id || 'Task', day, priority: t.task_priority || '' };
      const at = dueAt(t, day);
      if (day < today) overdue.push({ ...item, daysLate: daysBetween(day, today) });
      else if (day === today) {
        if (at && at < now) overdue.push({ ...item, daysLate: 0 });
        else {
          dueToday.push({ ...item, at });
          const minutes = at ? Math.round((at - now) / 60000) : null;
          if (minutes !== null && minutes <= 60) findings.push({ code: 'T2_SOON', priority: 2, taskKey: item.key, taskName: item.name, minutes });
        }
      }
    });
    if (overdue.length || dueToday.length) {
      overdue.sort((a, b) => b.daysLate - a.daysLate);
      findings.push({ code: 'DEADLINES', priority: 3, overdue, dueToday });
    }
  }

  // T10: end of day and much of the attendance time has no task logged
  if (logs && isEndOfDay(now) && attendanceSeconds >= GAP_MIN_ATTENDANCE) {
    const logged = loggedSecondsOn(logs, today, active, now);
    if (attendanceSeconds - logged >= GAP_MIN_SECONDS) {
      findings.push({ code: 'T10', priority: 5, present: attendanceSeconds, logged, gap: attendanceSeconds - logged });
    }
  }

  return findings.sort((a, b) => a.priority - b.priority);
}
