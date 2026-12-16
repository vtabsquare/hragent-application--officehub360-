// waitingRequests.js - how many requests of each kind wait for a decision, for the super admin's home page.
// Reads through the same endpoints the Inbox uses, so both always show the same.
import { apiBase } from '../config.js';
import { agentApi } from './agentApi.js';
import { pendingFor, normId, myId } from './assistant/team.js';

const BASE = apiBase.replace(/\/$/, '');

export const WAITING_KINDS = [
    ['leaves', 'Leave', 'fa-umbrella-beach'],
    ['timesheet', 'Timesheet', 'fa-clock'],
    ['attendance', 'Attendance report', 'fa-calendar-check'],
    ['permission', 'Permission', 'fa-door-open'],
    ['compoff', 'Comp-off', 'fa-business-time'],
    ['tasks', 'Task requests', 'fa-list-check'],
];
const FROM_TEAM = { leave: 'leaves', compoff: 'compoff', permission: 'permission', attendance: 'attendance' };

const mondayOf = (value) => {
    const d = new Date(`${String(value).slice(0, 10)}T00:00:00`);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return d.toDateString();
};

async function timesheetWeeks() {
    const res = await fetch(`${BASE}/api/time-tracker/timesheet/submissions?status=pending`, { cache: 'no-store' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.success) throw new Error(data.error || 'Timesheets could not be read');
    // one person's week is one thing to decide, however many rows it has
    return new Set((data.items || []).filter((i) => i.date && normId(i.employee_id) !== myId())
        .map((i) => `${normId(i.employee_id)}|${mondayOf(i.date)}`)).size;
}

/** { counts: {leaves: 2, ...}, failed: ['timesheet'] }. A kind that could not be read is never shown as zero. */
export async function waitingCounts() {
    const counts = Object.fromEntries(WAITING_KINDS.map(([k]) => [k, 0]));
    const failed = [];
    const [team, weeks, tasks] = await Promise.allSettled([
        pendingFor({ scope: 'org' }, new Map()), timesheetWeeks(), agentApi.requests(),
    ]);
    if (team.status === 'fulfilled') {
        team.value.items.forEach((i) => { counts[FROM_TEAM[i.kind]] += 1; });
        team.value.failed.forEach((k) => failed.push(FROM_TEAM[k]));
    } else failed.push(...Object.values(FROM_TEAM));
    if (weeks.status === 'fulfilled') counts.timesheet = weeks.value; else failed.push('timesheet');
    if (tasks.status === 'fulfilled') counts.tasks = (tasks.value.data?.to_decide || []).length; else failed.push('tasks');
    return { counts, failed };
}
