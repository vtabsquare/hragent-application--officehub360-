// teamActions.js - approve / reject and project phase changes for managers.
// Every write asks first, re-checks that the item is still pending and inside
// the user's team, then calls the same API helper the Inbox buttons call
// (pages/shared.js), sends the same employee notification, and finally reads
// the queue again to confirm the item really left it.
import { apiBase } from '../../config.js';
import { approveLeave, rejectLeave } from '../leaveApi.js';
import { approveCompOffRequest, rejectCompOffRequest } from '../compOffApi.js';
import { approvePermissionRequest, rejectPermissionRequest } from '../permissionApi.js';
import {
    notifyEmployeeLeaveApproval, notifyEmployeeLeaveRejection,
    notifyEmployeeCompOffGranted, notifyEmployeeCompOffRejected,
} from '../notificationApi.js';
import { phaseFieldIn, phaseValueIn, reasonIn, resolveEmployeeInTeam } from './details.js';
import { KINDS, forgetTasks, loadRoster, myId, pendingFor, plural, stillPending, teamTasks } from './team.js';
import { taskLabel } from '../taskLabel.js';

const BASE = apiBase.replace(/\/$/, '');
const cancel = { label: 'Cancel', do: async () => ({ text: 'Okay, nothing was changed.' }) };
const NOT_A_NAME = new Set(['my', 'your', 'his', 'her', 'their', 'this', 'that', 'the', 'team', 'all', 'every', 'any', 'each', 'today', 'tomorrow', 'pending']);

async function attendanceDecision(markerId, decision, reason) {
    // same request as handleAttendanceApprove / handleAttendanceReject in pages/shared.js
    const res = await fetch(`${BASE}/api/attendance/submissions/${markerId}/${decision}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        ...(decision === 'reject' ? { body: JSON.stringify({ reason }) } : {}),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.success) throw new Error(data.error || `Failed to ${decision} attendance report`);
    return data;
}

const WRITERS = {
    leave: {
        approve: (item, me) => approveLeave(item.id, me, ''),
        reject: (item, me, reason) => rejectLeave(item.id, me, reason),
        notify: (item, decision, reason) => (decision === 'approve'
            ? notifyEmployeeLeaveApproval(item.id, item.employeeId, item.raw?.leave_type)
            : notifyEmployeeLeaveRejection(item.id, item.employeeId, item.raw?.leave_type, reason)),
    },
    compoff: {
        approve: (item, me) => approveCompOffRequest(item.id, me),
        reject: (item, me, reason) => rejectCompOffRequest(item.id, me, reason),
        notify: (item, decision, reason) => (decision === 'approve'
            ? notifyEmployeeCompOffGranted(item.id, item.employeeId)
            : notifyEmployeeCompOffRejected(item.id, item.employeeId, reason)),
    },
    permission: {
        approve: (item, me) => approvePermissionRequest(item.id, me),
        reject: (item, me, reason) => rejectPermissionRequest(item.id, me, reason),
        notify: null, // the Inbox sends no in-app notification for permissions either
    },
    attendance: {
        approve: (item) => attendanceDecision(item.id, 'approve'),
        reject: (item, me, reason) => attendanceDecision(item.id, 'reject', reason),
        notify: null,
    },
};

const past = (decision) => (decision === 'approve' ? 'approved' : 'rejected');

function doDecide(caps, item, decision, reason) {
    return async () => {
        if (!caps.canApprove) return { text: 'Your role can’t approve or reject requests.' };
        const roster = await loadRoster(caps);
        if (caps.scope !== 'org' && !roster.has(item.employeeId)) return { text: 'I can’t find that in your team.' };
        if (item.employeeId === myId()) return { text: 'You can’t decide your own request.' };
        let pending;
        try { pending = await stillPending(item); } catch { pending = null; }
        if (pending === false) return { text: `${item.name}’s ${KINDS[item.kind].noun} is no longer pending. Someone may have decided it already.` };
        if (pending === null) return { text: 'I couldn’t re-check that request just now, so I didn’t change anything. Please try again.' };
        const me = myId() || 'EMP001';
        try {
            await WRITERS[item.kind][decision](item, me, reason);
        } catch (err) {
            return { text: `Couldn’t ${decision} it: ${err.message || 'the server refused'}. Nothing was changed.` };
        }
        try { await WRITERS[item.kind].notify?.(item, decision, reason); } catch { /* notification is best effort, as in the Inbox */ }
        let gone = null;
        try { gone = !(await stillPending(item)); } catch { gone = null; }
        const what = `${item.name}’s ${KINDS[item.kind].noun} (${item.what})`;
        if (gone === false) return { text: `The server accepted it, but ${what} still shows as pending. Please check the Inbox.`, buttons: [{ label: 'Open Inbox', go: '#/inbox' }] };
        return {
            text: `Done. ${what} is ${past(decision)}.${gone === null ? ' I couldn’t re-read the queue to double-check.' : ''}`,
            note: decision === 'reject' && reason ? `Reason sent: ${reason}` : '',
            buttons: [{ label: 'What’s still pending?', ask: 'What’s pending my approval?' }],
        };
    };
}

/** The confirm card for one item. reason only matters for reject. */
export function confirmDecision(caps, item, decision, reason = '') {
    const rows = [['Who', item.name], ['What', `${KINDS[item.kind].label} · ${item.what}`]];
    if (item.days) rows.push(['Days', item.days]);
    if (item.reason) rows.push(['Their reason', item.reason]);
    if (decision === 'reject') rows.push(['Rejection reason', reason || '(none given)']);
    return {
        text: `${decision === 'approve' ? 'Approve' : 'Reject'} ${item.name}’s ${KINDS[item.kind].noun}?`,
        rows,
        note: decision === 'reject' && !reason ? 'To send a reason, say it in the request, e.g. “reject Priya’s leave because the release is that week”.' : '',
        buttons: [{ label: decision === 'approve' ? 'Yes, approve' : 'Yes, reject', do: doDecide(caps, item, decision, reason) }, cancel],
    };
}

/** A name the user typed ("Rahul's", "for Rahul") that may not be in the team. */
function namedSomeone(text) {
    // only the part before any reason: "because of fever" is not a person
    const head = String(text || '').toLowerCase().replace(/’/g, "'").split(/\b(?:because|due to|reason|since|as)\b|,/)[0];
    const m = head.match(/\b([a-z]{2,})'s\b/) || head.match(/\b(?:for|of|from) ([a-z]{2,})\b/);
    return m && !NOT_A_NAME.has(m[1]) ? m[1] : '';
}

/** approve_leave, reject_compoff, approve_request, ... */
export async function approvalIntent(caps, { name, text }) {
    const [decision, kind] = name.split('_');
    if (!caps.canApprove) return { text: 'Your role can’t approve or reject requests. Your manager does that in the Inbox.' };
    const roster = await loadRoster(caps);
    const kinds = kind === 'request' ? Object.keys(KINDS) : [kind];
    const { items, failed } = await pendingFor(caps, roster, kinds);
    const people = resolveEmployeeInTeam(text, roster);
    const reason = decision === 'reject' ? reasonIn(text) : '';
    const noun = kind === 'request' ? 'request' : KINDS[kind].noun;
    const failNote = failed.length ? `I couldn’t read: ${failed.map((k) => KINDS[k].plural).join(', ')}.` : '';

    if (!people.length && namedSomeone(text)) {
        const who = namedSomeone(text);
        return { text: caps.scope === 'org' ? `I can’t find anyone called “${who}”.` : `I can’t find “${who}” in your team.`, note: failNote };
    }
    const pool = people.length ? items.filter((i) => people.some((p) => p.id === i.employeeId)) : items;
    if (!pool.length) {
        return {
            text: people.length === 1 ? `${people[0].name} has no pending ${noun}.` : `Nothing ${kind === 'request' ? '' : `of that kind `}is waiting for your approval.`,
            note: failNote,
            buttons: [{ label: 'Show everything pending', ask: 'What’s pending my approval?' }],
        };
    }
    const who = new Set(pool.map((i) => i.employeeId));
    if (people.length > 1 && who.size > 1) {
        return {
            text: `More than one person matches. Which one?`,
            buttons: [...people.filter((p) => who.has(p.id)).slice(0, 5).map((p) => ({
                label: `${p.name} (${p.id})`,
                do: async () => approvalIntent(caps, { name, text: `${decision} ${p.id} ${reason ? `because ${reason}` : ''}` }),
            })), cancel],
        };
    }
    if (pool.length === 1) return { ...confirmDecision(caps, pool[0], decision, reason), ...(failNote ? { note: failNote } : {}) };
    return {
        text: `${plural(pool.length, 'request')} match. Which one should I ${decision}?`,
        buttons: [...pool.slice(0, 6).map((i) => ({ label: `${i.name} · ${KINDS[i.kind].label} · ${i.what}`, do: async () => confirmDecision(caps, i, decision, reason) })), cancel],
        note: failNote,
    };
}

// ----------------------------------------------------- project phase status
const PHASES = { phase_plan: 'Phase Plan', development: 'Development', testing: 'Testing', deployment: 'Deployment' };
const STATUS_OPTIONS = ['Open', 'In Progress', 'Pending', 'Done'];
const TASK_FILLER = new Set(['mark', 'move', 'set', 'change', 'update', 'put', 'the', 'as', 'to', 'task', 'please', 'can', 'you', 'could',
    'done', 'complete', 'completed', 'finished', 'in', 'progress', 'pending', 'open', 'todo', 'do', 'on', 'hold', 'phase', 'plan', 'planning',
    'dev', 'development', 'build', 'coding', 'test', 'testing', 'qa', 'deploy', 'deployment', 'release', 'go', 'live', 'of', 'for', 'status', 'started', 'ongoing', 'blocked', 'reopen', 'not']);

function tasksNamed(tasks, text) {
    const words = (String(text || '').toLowerCase().match(/[a-z0-9]+/g) || []).filter((w) => w.length > 1 && !TASK_FILLER.has(w));
    if (!words.length) return [];
    const scored = tasks.map((t) => ({ t, score: words.filter((w) => `${t.task_name || ''} ${t.task_id || ''}`.toLowerCase().includes(w)).length }));
    const best = Math.max(0, ...scored.map((s) => s.score));
    return best ? scored.filter((s) => s.score === best).map((s) => s.t) : [];
}

function doSetPhase(task, field, value) {
    return async () => {
        // same request as the phase dropdown on the Projects page; only the phase
        // field is sent, never task_status
        const res = await fetch(`${BASE}/api/tasks/${encodeURIComponent(task.guid)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ [field]: value }),
        });
        const out = await res.json().catch(() => ({}));
        if (res.status === 409) return { text: out.error || 'Phase status columns aren’t set up on the database yet, so nothing was saved.' };
        if (!res.ok || out.success === false) return { text: `Couldn’t update it: ${out.error || res.statusText}. Nothing was changed.` };
        forgetTasks();
        return { text: `Done. “${taskLabel(task)}” ${PHASES[field]} is now ${value}.`, buttons: [{ label: 'Open Projects', go: '#/time-projects' }] };
    };
}

export async function setTaskPhase(caps, intent) {
    const { text } = intent;
    const value = phaseValueIn(text);
    if (!value) {
        return { text: 'Which status?', buttons: [...STATUS_OPTIONS.map((v) => ({ label: v, do: async () => setTaskPhase(caps, { ...intent, text: `${text} ${v}` }) })), cancel] };
    }
    const roster = await loadRoster(caps);
    const tasks = (await teamTasks(caps, roster)).filter((t) => t.guid);
    const found = intent.picked ? [intent.picked] : tasksNamed(tasks, text);
    if (!found.length) return { text: caps.scope === 'org' ? 'I couldn’t find an open task with that name.' : 'I couldn’t find an open task with that name in your team’s projects.' };
    if (found.length > 1) {
        return {
            text: 'Which task?',
            buttons: [...found.slice(0, 5).map((t) => ({ label: `${taskLabel(t)} · ${t.project_name}`, do: async () => setTaskPhase(caps, { ...intent, picked: t }) })), cancel],
        };
    }
    const task = intent.picked || found[0];
    const field = phaseFieldIn(text);
    if (!field) {
        return {
            text: `Which phase of “${taskLabel(task)}” should be ${value}?`,
            buttons: [...Object.entries(PHASES).map(([key, label]) => ({ label, do: async () => confirmPhase(task, key, value) })), cancel],
        };
    }
    return confirmPhase(task, field, value);
}

function confirmPhase(task, field, value) {
    return {
        text: `Set ${PHASES[field]} of “${taskLabel(task)}” to ${value}?`,
        rows: [['Task', taskLabel(task)], ['Project', task.project_name || task.project_id], ['Phase', PHASES[field]], ['New status', value]],
        note: 'This changes only the phase column on the Projects page. The task’s own status, timers and timesheets are untouched.',
        buttons: [{ label: 'Yes, update it', do: doSetPhase(task, field, value) }, cancel],
    };
}

export const teamActions = (caps) => ({
    ...Object.fromEntries(['approve', 'reject'].flatMap((d) => ['leave', 'permission', 'compoff', 'attendance', 'request']
        .map((k) => [`${d}_${k}`, (intent) => approvalIntent(caps, intent)]))),
    set_task_phase: (intent) => setTaskPhase(caps, intent),
});
