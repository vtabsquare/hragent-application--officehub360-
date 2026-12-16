// team.js - who a manager's assistant may talk about, and the four approval
// queues, read through the app's own GET helpers. Nothing here writes.
// Team scoping is done here, client-side, against /api/team-management/hierarchy:
// the endpoints themselves return org-wide lists.
import { state } from '../../state.js';
import { apiBase } from '../../config.js';
import { listHierarchy } from '../hierarchyApi.js';
import { listEmployees } from '../employeeApi.js';
import { fetchPendingLeaves } from '../leaveApi.js';
import { fetchCompOffRequests } from '../compOffApi.js';
import { fetchPermissionRequests } from '../permissionApi.js';

const BASE = apiBase.replace(/\/$/, '');
const ROSTER_TTL = 30 * 60 * 1000; // the hierarchy doesn't change mid-conversation

export const normId = (value) => {
    const raw = String(value || '').trim().toUpperCase();
    return /^\d+$/.test(raw) ? `EMP${raw.padStart(3, '0')}` : raw;
};
export const myId = () => normId(state.user?.id || state.user?.employee_id);

const asDate = (value) => new Date(`${String(value).slice(0, 10)}T00:00:00`);
export const nice = (value) => (value ? asDate(value).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }) : '');
export const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

// ------------------------------------------------------------------ roster
let rosterCache = { key: '', at: 0, promise: null };

async function allHierarchyRows() {
    const rows = [];
    for (let page = 1; page <= 100; page += 1) {
        const res = await listHierarchy({ page, pageSize: 100 });
        rows.push(...(res.items || []));
        if (rows.length >= (res.total || 0) || !(res.items || []).length) break;
    }
    return rows;
}

async function buildRoster(caps) {
    const me = myId();
    const people = new Map();
    if (caps.scope === 'org') {
        const { items = [] } = await listEmployees(1, 5000);
        items.forEach((e) => {
            const id = normId(e.employee_id);
            if (!id || id === me) return;
            const name = `${e.first_name || ''} ${e.last_name || ''}`.trim() || e.name || id;
            people.set(id, { id, name, email: e.email || '' });
        });
        return people;
    }
    const rows = await allHierarchyRows();
    const reportsOf = new Map();
    rows.forEach((r) => {
        const manager = normId(r.managerId);
        const id = normId(r.employeeId);
        if (!manager || !id) return;
        if (!reportsOf.has(manager)) reportsOf.set(manager, []);
        reportsOf.get(manager).push({ id, name: r.employeeName || id });
    });
    // team leads: direct reports; managers: everyone below them
    const queue = [me];
    const visited = new Set([me]);
    while (queue.length) {
        const boss = queue.shift();
        (reportsOf.get(boss) || []).forEach((p) => {
            if (visited.has(p.id)) return;
            visited.add(p.id);
            people.set(p.id, { id: p.id, name: p.name, email: '' });
            if (!caps.directOnly) queue.push(p.id);
        });
    }
    return people;
}

/** Map(id -> { id, name, email }) of the people this user may ask about, never themself. */
export function loadRoster(caps, force = false) {
    const key = `${myId()}|${caps.scope}|${caps.directOnly}`;
    if (force || rosterCache.key !== key || Date.now() - rosterCache.at > ROSTER_TTL) {
        const promise = buildRoster(caps);
        rosterCache = { key, at: Date.now(), promise };
        promise.catch(() => { if (rosterCache.promise === promise) rosterCache = { key: '', at: 0, promise: null }; });
    }
    return rosterCache.promise;
}

export const nameOf = (roster, id, fallback = '') => roster.get(normId(id))?.name || fallback || normId(id);

// ------------------------------------------------------------------ queues
export const KINDS = {
    leave: { noun: 'leave request', plural: 'leave requests', label: 'Leave' },
    compoff: { noun: 'comp off request', plural: 'comp off requests', label: 'Comp off' },
    permission: { noun: 'permission request', plural: 'permission requests', label: 'Permission' },
    attendance: { noun: 'attendance report', plural: 'attendance reports', label: 'Attendance' },
};

const monthLabel = (y, m) => (y && m ? new Date(y, m - 1, 1).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }) : 'monthly report');

async function pendingAttendance() {
    const res = await fetch(`${BASE}/api/attendance/submissions?status=pending`, { cache: 'no-store' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.success) throw new Error(data.error || 'Failed to fetch attendance submissions');
    return (data.items || []).filter((a) => String(a.status || '').toLowerCase().startsWith('pending') || String(a.status || '').toLowerCase() === 'submitted');
}

const READERS = {
    // /api/leaves/pending also lists comp offs; those come from their own queue below
    leave: async () => (await fetchPendingLeaves())
        .filter((l) => l.request_type !== 'compoff' && !/^(co|comp ?off|compensatory off)$/i.test(String(l.leave_type || '').trim()))
        .map((l) => ({
            kind: 'leave', id: l.leave_id, employeeId: normId(l.employee_id),
            what: `${l.leave_type || 'Leave'} · ${nice(l.start_date)}${l.end_date && String(l.end_date).slice(0, 10) !== String(l.start_date).slice(0, 10) ? ` – ${nice(l.end_date)}` : ''}`,
            days: Number(l.total_days || 0), raw: l,
        })),
    compoff: async () => (await fetchCompOffRequests({ status: 'Pending' }))
        .filter((r) => String(r.status || 'pending').toLowerCase() === 'pending')
        .map((r) => ({ kind: 'compoff', id: r.id, employeeId: normId(r.employeeId), what: `worked ${nice(r.dateWorked)}`, reason: r.reason, raw: r })),
    permission: async () => (await fetchPermissionRequests({ status: 'Pending' }))
        .filter((r) => String(r.status || 'pending').toLowerCase() === 'pending')
        .map((r) => ({ kind: 'permission', id: r.id, employeeId: normId(r.employeeId), what: `${nice(r.date)}, ${String(r.startTime).slice(0, 5)}–${String(r.endTime).slice(0, 5)}`, reason: r.reason, raw: r })),
    attendance: async () => (await pendingAttendance())
        .map((a) => ({ kind: 'attendance', id: a.marker_id, employeeId: normId(a.employee_id), what: monthLabel(a.year, a.month), raw: a })),
};

/**
 * Pending items of the given kinds, limited to the roster (or everyone when
 * scope is 'org'). failed lists the kinds that could not be read.
 */
export async function pendingFor(caps, roster, kinds = Object.keys(READERS)) {
    const results = await Promise.allSettled(kinds.map((k) => READERS[k]()));
    const items = [];
    const failed = [];
    results.forEach((r, i) => {
        if (r.status === 'rejected') { failed.push(kinds[i]); return; }
        r.value.forEach((item) => {
            if (!item.id || item.employeeId === myId()) return; // never your own request
            if (caps.scope !== 'org' && !roster.has(item.employeeId)) return;
            items.push({ ...item, name: nameOf(roster, item.employeeId, item.raw?.employee_name || item.raw?.employeeName) });
        });
    });
    return { items, failed };
}

/** Is this exact item still waiting? Used just before acting and to verify afterwards. */
export async function stillPending(item) {
    const list = await READERS[item.kind]();
    return list.some((i) => String(i.id) === String(item.id));
}

// ------------------------------------------------------------------- tasks
const CLOSED_TASK = /^(done|completed|closed|cancelled|canceled|inactive|deleted)$/i;
const CLOSED_PROJECT = /^(cancel|complet|closed|inactive|deleted)/i;
const TASK_TTL = 2 * 60 * 1000;
let taskCache = { at: 0, promise: null };

async function getJSON(path) {
    const res = await fetch(`${BASE}${path}`, { cache: 'no-store' });
    const json = await res.json().catch(() => null);
    if (!res.ok || !json || json.success === false) throw new Error(`Request failed: ${path}`);
    return json;
}

/** Every open task in every active project, via the same GETs the Projects page uses. */
async function scanTasks() {
    const projects = ((await getJSON('/api/projects')).projects || [])
        .filter((p) => p.crc6f_projectid && !CLOSED_PROJECT.test(String(p.crc6f_projectstatus || '').trim()));
    const tasks = [];
    const queue = [...projects];
    const worker = async () => {
        while (queue.length) {
            const p = queue.shift();
            try {
                const { tasks: list = [] } = await getJSON(`/api/projects/${encodeURIComponent(p.crc6f_projectid)}/tasks`);
                list.forEach((t) => {
                    if (!CLOSED_TASK.test(String(t.task_status || '').trim())) tasks.push({ ...t, project_id: p.crc6f_projectid, project_name: p.crc6f_projectname || p.crc6f_projectid });
                });
            } catch { /* one project failing doesn't hide the others */ }
        }
    };
    await Promise.all(Array.from({ length: Math.min(6, projects.length) }, worker));
    return tasks;
}

/** Who in the roster a task is assigned to (assigned_to is free text, matched the way /api/my-tasks does). */
export function assigneesOf(task, roster) {
    const assigned = String(task.assigned_to || '').toLowerCase();
    if (!assigned) return [];
    return [...roster.values()].filter((p) => assigned.includes(p.id.toLowerCase()) || (p.name && assigned.includes(p.name.toLowerCase())));
}

/** Open tasks this user may talk about: org scope = all; team scope = assigned to the roster or to the user. */
export async function teamTasks(caps, roster) {
    if (!taskCache.promise || Date.now() - taskCache.at > TASK_TTL) {
        const promise = scanTasks();
        taskCache = { at: Date.now(), promise };
        promise.catch(() => { if (taskCache.promise === promise) taskCache = { at: 0, promise: null }; });
    }
    const all = await taskCache.promise;
    if (caps.scope === 'org') return all;
    const me = myId().toLowerCase();
    const myName = String(state.user?.name || '').trim().toLowerCase();
    return all.filter((t) => {
        const assigned = String(t.assigned_to || '').toLowerCase();
        return assigneesOf(t, roster).length || (me && assigned.includes(me)) || (myName && assigned.includes(myName));
    });
}

export const forgetTasks = () => { taskCache = { at: 0, promise: null }; };
