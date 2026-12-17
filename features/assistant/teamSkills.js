// teamSkills.js - read-only answers for team leads (L4), managers (L2) and admins (L3).
// Same shape as skills.js: each returns { text, rows, note, buttons }.
// Data comes from the same GET helpers the dashboard pages use, then is
// limited to the user's roster (team) or left whole (org).
import { state } from '../../state.js';
import { apiBase } from '../../config.js';
import { fetchAttendanceMonitoringToday } from '../attendanceMonitorApi.js';
import { fetchOnLeaveToday, fetchUpcomingLeaves } from '../leaveApi.js';
import { listEmployees } from '../employeeApi.js';
import { computeIsLateForShift, formatAttendanceDisplayTime } from '../shiftLate.js';
import { detect, mondayOf, ymd } from '../timeTrackerAgent.js';
import { personAsked } from './intents.js';
import { resolveEmployeeInTeam } from './details.js';
import { refusalFor } from './roleCapabilities.js';
import { KINDS, assigneesOf, loadRoster, nameOf, nice, normId, pendingFor, plural, teamTasks } from './team.js';
import { confirmDecision, teamActions } from './teamActions.js';
import { taskLabel } from '../taskLabel.js';

const BASE = apiBase.replace(/\/$/, '');
const CLOSED = /^(done|completed|closed|cancelled|canceled|inactive|deleted)$/i;
const link = (label, go) => ({ label, go });
const ask = (label, question = label) => ({ label, ask: question });
const addDays = (date, n) => { const d = new Date(date); d.setDate(d.getDate() + n); return d; };
const whose = (caps) => (caps.scope === 'org' ? 'the company' : 'your team');

const noTeam = () => ({
    text: 'No one reports to you in Team Management yet, so I have no team to show.',
    note: 'An admin can set reporting lines on the Team Management page.',
});
const inScope = (caps, roster) => (id) => caps.scope === 'org' || roster.has(normId(id));
async function rosterOr(caps) {
    const roster = await loadRoster(caps);
    return caps.scope === 'team' && !roster.size ? null : roster;
}

// ------------------------------------------------------ pending approvals
async function teamPendingApprovals(caps) {
    const roster = await rosterOr(caps);
    if (!roster) return noTeam();
    const { items, failed } = await pendingFor(caps, roster);
    const failNote = failed.length ? `I couldn’t read: ${failed.map((k) => KINDS[k].plural).join(', ')}.` : '';
    if (!items.length) return { text: `Nothing from ${whose(caps)} is waiting for approval.`, note: failNote };
    const count = (k) => items.filter((i) => i.kind === k).length;
    const parts = Object.keys(KINDS).filter(count).map((k) => plural(count(k), KINDS[k].noun));
    const buttons = [];
    if (caps.canApprove) {
        items.slice(0, 3).forEach((i) => {
            buttons.push({ label: `Approve ${i.name.split(' ')[0]} · ${KINDS[i.kind].label}`, do: async () => confirmDecision(caps, i, 'approve') });
            buttons.push({ label: `Reject ${i.name.split(' ')[0]} · ${KINDS[i.kind].label}`, do: async () => confirmDecision(caps, i, 'reject') });
        });
    }
    buttons.push(link('Open Inbox', '#/inbox'));
    return {
        text: `${items.length === 1 ? '1 request is' : `${items.length} requests are`} waiting: ${parts.join(', ')}.`,
        rows: items.slice(0, 8).map((i) => [i.name, KINDS[i.kind].label, i.what]),
        note: [
            !caps.canApprove ? 'Your manager approves these in the Inbox.' : items.length > 3 ? 'For the others, say e.g. “approve Priya’s leave” or “reject Arun’s comp off because …”.' : '',
            failNote,
        ].filter(Boolean).join(' '),
        buttons,
    };
}

// ------------------------------------------------------- attendance today
async function teamAttendanceToday(caps, { period }) {
    const roster = await rosterOr(caps);
    if (!roster) return noTeam();
    let data;
    try {
        data = await fetchAttendanceMonitoringToday(); // the call the Attendance Monitor page makes
    } catch (err) {
        if (/admin access/i.test(err.message)) return { text: 'Today’s attendance snapshot needs admin-dashboard access, which your role doesn’t have.', buttons: [link('Team attendance', '#/attendance-team')] };
        throw err;
    }
    const ok = inScope(caps, roster);
    const checkedIn = (data.checked_in_employees || []).filter((e) => ok(e.employee_id));
    const notIn = (data.not_checked_in_employees || []).filter((e) => ok(e.employee_id));
    const ids = caps.scope === 'org' ? [] : [...roster.keys()];
    const leaves = await fetchOnLeaveToday(ids).catch(() => []);
    const onLeave = new Map(leaves.filter((l) => ok(l.employee_id) && !/reject|cancel/i.test(String(l.status || '')))
        .map((l) => [normId(l.employee_id), l]));
    const absent = notIn.filter((e) => e.status !== 'Checked Out' && !onLeave.has(normId(e.employee_id)));
    const late = checkedIn.filter((e) => { try { return computeIsLateForShift(e.checkin_local || e.check_in, e.shift_start, 15); } catch { return false; } });
    const total = checkedIn.length + notIn.length;
    const label = (e) => nameOf(roster, e.employee_id, e.employee_name);
    return {
        text: `Today, ${checkedIn.length} of ${plural(total, 'person')} ${checkedIn.length === 1 ? 'is' : 'are'} checked in. ${absent.length} not in yet, ${onLeave.size} on leave, ${late.length} late.`,
        rows: [
            ...absent.slice(0, 8).map((e) => [label(e), 'Not checked in']),
            ...late.slice(0, 5).map((e) => [label(e), 'Late', `in at ${formatAttendanceDisplayTime(e.checkin_local || e.check_in)}`]),
            ...[...onLeave.values()].slice(0, 5).map((l) => [nameOf(roster, l.employee_id), 'On leave', l.leave_type || '']),
        ],
        note: [period && period !== 'today' ? 'I can only show today’s attendance.' : '', 'Late uses a 15-minute grace on each person’s shift start.'].filter(Boolean).join(' '),
        buttons: [link('Team attendance', '#/attendance-team')],
    };
}

// ----------------------------------------------------------------- on leave
function rangeFor(period) {
    const today = new Date(new Date().toDateString());
    if (period === 'week') return [mondayOf(today), addDays(mondayOf(today), 6), 'this week'];
    if (period === 'month') return [new Date(today.getFullYear(), today.getMonth(), 1), new Date(today.getFullYear(), today.getMonth() + 1, 0), 'this month'];
    return [today, today, 'today'];
}

async function teamOnLeave(caps, { period, text }) {
    const roster = await rosterOr(caps);
    if (!roster) return noTeam();
    const wanted = /\bweek\b/i.test(text || '') ? 'week' : /\bmonth\b/i.test(text || '') ? 'month' : period === 'week' || period === 'month' ? period : 'today';
    const [from, to, label] = rangeFor(wanted);
    const ok = inScope(caps, roster);
    const ids = caps.scope === 'org' ? [] : [...roster.keys()];
    const [now, upcoming] = await Promise.all([
        fetchOnLeaveToday(ids, { includeUpcoming: wanted !== 'today' }),
        wanted === 'today' ? Promise.resolve([]) : fetchUpcomingLeaves().catch(() => []),
    ]);
    const all = Array.isArray(now) ? now : [...(now.leaves || []), ...(now.upcoming_leaves || [])];
    const seen = new Set();
    const list = [...all, ...upcoming]
        .filter((l) => ok(l.employee_id) && !/reject|cancel/i.test(String(l.status || '')))
        .filter((l) => String(l.start_date).slice(0, 10) <= ymd(to) && String(l.end_date || l.start_date).slice(0, 10) >= ymd(from))
        .filter((l) => { const k = `${normId(l.employee_id)}|${String(l.start_date).slice(0, 10)}|${l.leave_type}`; if (seen.has(k)) return false; seen.add(k); return true; })
        .sort((a, b) => String(a.start_date).localeCompare(String(b.start_date)));
    if (!list.length) return { text: `No one in ${whose(caps)} is on leave ${label}.` };
    return {
        text: `${plural(new Set(list.map((l) => normId(l.employee_id))).size, 'person')} on leave ${label}.`,
        rows: list.slice(0, 10).map((l) => {
            const start = String(l.start_date).slice(0, 10);
            const end = String(l.end_date || l.start_date).slice(0, 10);
            const status = /approv/i.test(String(l.status || '')) || !l.status ? '' : ` (${l.status})`;
            return [nameOf(roster, l.employee_id), `${nice(start)}${end !== start ? ` – ${nice(end)}` : ''}`, `${l.leave_type || 'Leave'}${status}`];
        }),
        buttons: [link('Team leaves', '#/leave-team')],
    };
}

// ------------------------------------------------------------ overdue tasks
async function teamOverdueTasks(caps) {
    const roster = await rosterOr(caps);
    if (!roster) return noTeam();
    const tasks = await teamTasks(caps, roster);
    const byKey = new Map(tasks.map((t) => [t.guid || t.task_id, t]));
    const found = detect({ now: new Date(), tasks }).find((f) => f.code === 'DEADLINES');
    const overdue = found?.overdue || [];
    if (!overdue.length) return { text: `Nothing is overdue in ${whose(caps)}.`, buttons: [link('Open Projects', '#/time-projects')] };
    const who = (item) => {
        const t = byKey.get(item.key) || {};
        const names = assigneesOf(t, roster).map((p) => p.name);
        return names.length ? names.join(', ') : String(t.assigned_to || 'Unassigned');
    };
    const people = new Set(overdue.map(who));
    return {
        text: `${plural(overdue.length, 'task')} overdue across ${plural(people.size, 'person')}.`,
        rows: overdue.slice(0, 8).map((o) => [o.name, o.daysLate ? `${plural(o.daysLate, 'day')} late` : 'overdue today', `${who(o)} · ${byKey.get(o.key)?.project_name || ''}`]),
        note: overdue.length > 8 ? `Showing the 8 most overdue of ${overdue.length}.` : '',
        buttons: [link('Open Projects', '#/time-projects')],
    };
}

// ------------------------------------------------------- one person's work
async function taskLoadFor(person) {
    const q = new URLSearchParams({ user_id: person.id, user_name: person.name || '', user_email: person.email || '', role: 'l1' });
    const res = await fetch(`${BASE}/api/my-tasks?${q}`, { cache: 'no-store' });
    const json = await res.json().catch(() => null);
    if (!res.ok || !json || json.success === false) throw new Error('Request failed: /api/my-tasks');
    const open = (json.tasks || []).filter((t) => !CLOSED.test(String(t.task_status || '').trim()));
    if (!open.length) return { text: `${person.name} has no open tasks assigned.` };
    const late = detect({ now: new Date(), tasks: open }).find((f) => f.code === 'DEADLINES')?.overdue || [];
    const lateKeys = new Set(late.map((t) => t.key));
    return {
        text: `${person.name} has ${plural(open.length, 'open task')}${late.length ? `, ${late.length} overdue` : ''}.`,
        rows: open.slice(0, 8).map((t) => [taskLabel(t), lateKeys.has(t.guid || t.task_id) ? 'Overdue' : t.task_status || 'Open', [t.project_id, t.due_date ? `due ${nice(t.due_date)}` : ''].filter(Boolean).join(' · ')]),
    };
}

async function employeeTaskLoad(caps, { text }) {
    const roster = await rosterOr(caps);
    if (!roster) return noTeam();
    const asked = personAsked(text);
    const people = resolveEmployeeInTeam(asked || text, roster);
    if (!people.length) return { text: asked ? `I can’t find “${asked}” in ${whose(caps)}.` : 'Whose tasks should I show? Say e.g. “What is Priya working on?”' };
    if (people.length > 1) return { text: 'Which person?', buttons: people.slice(0, 5).map((p) => ({ label: `${p.name} (${p.id})`, do: () => taskLoadFor(p) })) };
    return taskLoadFor(people[0]);
}

// --------------------------------------------------------------- org (L3)
async function orgHeadcount() {
    const { items = [], total } = await listEmployees(1, 5000);
    const byDept = new Map();
    items.forEach((e) => { const d = String(e.department || '').trim(); if (d) byDept.set(d, (byDept.get(d) || 0) + 1); });
    return {
        text: `${plural(total ?? items.length, 'active employee')} in the company.`,
        rows: [...byDept.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([d, n]) => [d, n]),
        buttons: [link('Employees', '#/employees')],
    };
}

async function orgPendingSummary(caps) {
    const roster = await loadRoster(caps);
    const { items, failed } = await pendingFor(caps, roster);
    return {
        text: items.length ? `${plural(items.length, 'request')} waiting for approval across the company.` : 'Nothing is waiting for approval across the company.',
        rows: Object.keys(KINDS).map((k) => [KINDS[k].label, items.filter((i) => i.kind === k).length]),
        note: failed.length ? `I couldn’t read: ${failed.map((k) => KINDS[k].plural).join(', ')}.` : '',
        buttons: items.length ? [ask('Show them', 'What’s pending my approval?'), link('Open Inbox', '#/inbox')] : [],
    };
}

// ------------------------------------------------------------ refusals etc.
const REFUSALS = {
    org_only: 'That’s an organisation-wide question, which only admins can ask.',
    no_personal: 'Full-access admins don’t check in, log hours or request leave, so there is nothing of your own to show. Ask me about the team instead.',
    cannot_approve: 'Your role can’t approve or reject requests. Your manager does that in the Inbox.',
};

/** What to say when an intent was found but this role may not use it; null when it may. */
export function refusalReply(name, caps) {
    const why = refusalFor(name, caps);
    if (!why || why === 'others') return null;
    return { text: REFUSALS[why], buttons: caps.suggested.slice(0, 3).map((q) => ask(q)) };
}

/** Skills added on top of skills.js for team and org scope. */
export const teamSkills = (caps) => ({
    team_pending_approvals: () => teamPendingApprovals(caps),
    team_attendance_today: (intent) => teamAttendanceToday(caps, intent),
    team_on_leave: (intent) => teamOnLeave(caps, intent),
    team_overdue_tasks: () => teamOverdueTasks(caps),
    employee_task_load: (intent) => employeeTaskLoad(caps, intent),
    org_headcount: () => orgHeadcount(),
    org_pending_summary: () => orgPendingSummary(caps),
    ...teamActions(caps),
    others: async () => ({
        text: 'I can’t answer that about someone else yet. For your team I can show these.',
        buttons: caps.suggested.slice(0, 4).map((q) => ask(q)),
    }),
    greet: async () => ({
        text: `Hi ${String(state.user?.name || '').trim().split(/\s+/)[0] || 'there'}. What would you like to know about ${whose(caps)} or your own work?`,
        buttons: caps.suggested.slice(0, 3).map((q) => ask(q)),
    }),
    help: async () => ({
        text: `I can answer questions about ${whose(caps)} and your own work${caps.canApprove ? ', and approve or reject requests after you confirm' : ''}. Try one of these.`,
        buttons: caps.suggested.map((q) => ask(q)),
    }),
});
