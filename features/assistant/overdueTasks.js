// overdueTasks.js - "Task TASK042 is 3 days overdue" (16 plan, phase E): ask for more time, say it's done, say what
// is in the way, or ask for a new task. More time goes to the manager; nothing is moved until they approve.
import { apiBase } from '../../config.js';
import { agentApi } from '../agentApi.js';
import { formDialog } from '../formDialog.js';
import { showDialog, showToast, isDialogOpen } from '../supervisorUI.js';
import { taskLabel, lateWords } from '../taskLabel.js';
import { askAssistant } from './assistant.js';
import { listEmployees } from '../employeeApi.js';
import { state } from '../../state.js';

const BASE = apiBase.replace(/\/$/, '');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const nice = (v) => { const d = new Date(`${String(v || '').slice(0, 10)}T00:00:00`); return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }); };
const toast = (tone, title, message = '') => showToast({ tone, icon: tone === 'good' ? 'fa-circle-check' : tone === 'bad' ? 'fa-triangle-exclamation' : 'fa-circle-info', kicker: 'Time Tracker Agent', title, message, duration: 11000 });

/** A popup with one line per task: tick it, choose a date; one reason for all of them. */
export async function askMoreTime(tasks) {
    let options;
    try { options = (await agentApi.requestOptions()).data; } catch (err) {
        toast('bad', 'I couldn’t reach the request desk', err.message);
        return false;
    }
    const dates = options.more_dates || [];
    const first = dates[1] || dates[0] || '';
    const many = tasks.length > 1;
    const dialog = document.createElement('dialog');
    dialog.className = 'ap-dialog';
    dialog.setAttribute('aria-labelledby', 'ot-title');
    dialog.innerHTML = `<form novalidate><h2 id="ot-title">${many ? 'Ask for more time' : `More time for ${esc(taskLabel(tasks[0]))}`}</h2>
        <p>${esc(options.approvers?.length ? `This goes to ${options.approvers.join(', ')}. ` : '')}The date only changes when it is approved.</p>
        <ul class="ot-list">${tasks.map((t, i) => `<li><label class="ot-task"><input type="checkbox" data-pick="${i}" checked ${many ? '' : 'hidden'}><span><b>${esc(taskLabel(t))}</b><small>was due ${esc(nice(t.day))}</small></span></label>
            <label class="ot-date"><span>New date</span><input type="date" class="input-control" data-date="${i}" value="${esc(first)}" min="${esc(dates[0] || '')}"></label></li>`).join('')}</ul>
        ${dates.length ? `<div class="ot-quick" role="group" aria-label="Suggested dates">${dates.map((d) => `<button type="button" class="btn btn-outline btn-sm" data-all="${esc(d)}">${esc(nice(d))}</button>`).join('')}</div><small>Suggested from your working days and leave.</small>` : ''}
        <div class="ap-field"><label for="ot-reason">Reason</label><textarea id="ot-reason" class="input-control" rows="3" maxlength="500" placeholder="For example: the client sent the files late"></textarea></div>
        <p class="ap-error" role="alert" hidden></p>
        <div class="ap-actions"><button type="button" class="btn btn-secondary" data-no>Cancel</button><button type="submit" class="btn btn-primary">Send for approval</button></div></form>`;
    document.body.appendChild(dialog);
    dialog.addEventListener('click', (e) => e.stopPropagation());
    dialog.showModal();
    return new Promise((resolve) => {
        let sent = false;
        const fail = (text) => { const el = dialog.querySelector('.ap-error'); el.textContent = text; el.hidden = !text; };
        dialog.querySelector('[data-no]').onclick = () => dialog.close();
        dialog.querySelectorAll('[data-all]').forEach((b) => { b.onclick = () => dialog.querySelectorAll('[data-date]').forEach((i) => { i.value = b.dataset.all; }); });
        dialog.querySelector('form').addEventListener('submit', async (e) => {
            e.preventDefault();
            const items = tasks.map((t, i) => ({ t, on: dialog.querySelector(`[data-pick="${i}"]`).checked, due_date: dialog.querySelector(`[data-date="${i}"]`).value }))
                .filter((x) => x.on).map((x) => ({ task_guid: x.t.guid, due_date: x.due_date }));
            const reason = dialog.querySelector('#ot-reason').value.trim();
            if (!items.length) return fail('Choose at least one task.');
            if (items.some((x) => !x.due_date)) return fail('Choose a new date for each task.');
            if (!reason) { dialog.querySelector('#ot-reason').focus(); return fail('Please say why you need more time.'); }
            const button = dialog.querySelector('[type="submit"]');
            button.disabled = true; fail('');
            try {
                const { sent: ok, failed } = (await agentApi.createRequest({ kind: 'time', items, reason })).data;
                if (!ok.length) { button.disabled = false; return fail(failed[0]?.error || 'Nothing was sent.'); }
                sent = true;
                dialog.close();
                toast('good', ok.length === 1 ? 'Your request was sent' : `${ok.length} requests were sent`, `${(ok[0].approvers || []).join(', ') || 'Your manager'} will decide. I’ll tell you as soon as there is an answer.`);
                if (failed.length) toast('warn', `${failed.length} could not be sent`, failed.map((f) => `${f.name || 'Task'}: ${f.error}`).join(' '));
            } catch (err) { button.disabled = false; fail(err.message || 'It could not be sent. Please try again.'); }
            return undefined;
        });
        dialog.addEventListener('close', () => { dialog.remove(); resolve(sent); });
    });
}

async function getTask(guid) {
    const res = await fetch(`${BASE}/api/tasks/${encodeURIComponent(guid)}`, { cache: 'no-store' });
    const json = await res.json().catch(() => ({}));
    if (!res.ok || json.success === false) throw new Error(json.error || 'The portal didn’t answer.');
    return json.task || {};
}

async function markDone(t) {
    const answer = await showDialog({ tone: 'good', icon: 'fa-check', eyebrow: 'Time Tracker Agent', title: `Mark ${taskLabel(t)} as completed?`, message: 'Its status changes in the project.', primary: 'Yes, it’s done', secondary: 'Not yet',
        busyLabel: 'Saving…', onPrimary: async () => {
            try {
                const res = await fetch(`${BASE}/api/tasks/${encodeURIComponent(t.guid)}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ task_status: 'Completed' }) });
                const json = await res.json().catch(() => ({}));
                if (!res.ok || json.success === false) throw new Error(json.error || 'The portal didn’t save it.');
                const now = String((await getTask(t.guid)).task_status || '').toLowerCase(); // "done" only when it really changed
                if (['completed', 'done'].includes(now)) toast('good', `${taskLabel(t)} is completed`);
                else toast('warn', 'Please check this one', `${taskLabel(t)} still shows “${now || 'open'}”.`);
            } catch (err) { toast('bad', 'It wasn’t saved', err.message); }
        } });
    return answer === 'primary';
}

async function blocked(t) {
    const me = String(state.user?.id || '').toUpperCase();
    let people = [];
    try { people = ((await listEmployees(1, 5000)).items || []).filter((p) => p.employee_id && String(p.employee_id).toUpperCase() !== me); } catch { /* the reason is enough */ }
    return formDialog({
        title: `What is in the way of ${taskLabel(t)}?`, message: 'Your manager is told, so they can help.', submit: 'Tell my manager',
        fields: [
            { name: 'colleague', label: 'Waiting for a colleague', type: 'select', value: '', options: [['', 'Nobody in particular'], ...people.map((p) => [p.employee_id, `${p.first_name || ''} ${p.last_name || ''}`.trim() || p.employee_id])] },
            { name: 'reason', label: 'What is needed', type: 'textarea', placeholder: 'For example: the API password from the client' },
        ],
        onSubmit: async (v) => {
            if (!v.colleague && !v.reason) throw new Error('Choose a colleague or write what is needed.');
            const res = (await agentApi.createRequest({ kind: 'blocked', task_guid: t.guid, colleague: v.colleague, reason: v.reason })).data;
            toast('good', 'Your manager has been told', (res.approvers || []).join(', '));
        },
    });
}

/** tasks: [{ guid, taskId, name, project, day, daysLate }], the longest overdue first. */
export async function showOverdue(tasks) {
    const open = tasks.filter((t) => t.guid);
    if (!open.length || isDialogOpen()) return false;
    let t = open[0];
    if (open.length > 1) {
        const pick = await showDialog({
            tone: 'bad', icon: 'fa-triangle-exclamation', eyebrow: 'Time Tracker Agent', topic: 'your overdue tasks', title: `${open.length} tasks are overdue`,
            message: 'Choose one, or ask for more time for several at once.', search: open.length > 6 ? 'Search your tasks' : '',
            choices: [{ id: 'many', icon: 'fa-calendar-plus', title: 'Ask for more time for several', subtitle: 'One reason, a date for each' },
                ...open.map((x) => ({ id: x.guid, icon: 'fa-list-check', title: taskLabel(x), subtitle: [x.project, lateWords(x.daysLate), `was due ${nice(x.day)}`].filter(Boolean).join(' · ') }))],
            secondary: 'Not now',
        });
        if (pick === 'many') return askMoreTime(open);
        t = open.find((x) => x.guid === pick);
        if (!t) return false;
    }
    const answer = await showDialog({
        tone: 'bad', icon: 'fa-triangle-exclamation', eyebrow: 'Time Tracker Agent', ...(open.length === 1 ? { topic: 'an overdue task' } : {}),
        title: `Task ${t.taskId || t.name} is ${lateWords(t.daysLate)}`, message: [t.name, t.project, `was due ${nice(t.day)}`].filter(Boolean).join(' · '),
        choices: [
            { id: 'time', icon: 'fa-calendar-plus', title: 'Ask for more time', subtitle: 'Your manager decides' },
            { id: 'done', icon: 'fa-check', title: 'It’s done', subtitle: 'Mark it as completed' },
            { id: 'blocked', icon: 'fa-hand', title: 'I’m blocked', subtitle: 'Say what is in the way' },
            { id: 'new', icon: 'fa-plus', title: 'Ask for a new task', subtitle: 'Draft it for your manager' },
        ],
        secondary: 'Not now',
    });
    if (answer === 'time') return askMoreTime([t]);
    if (answer === 'done') return markDone(t);
    if (answer === 'blocked') return blocked(t);
    if (answer === 'new') { askAssistant('Request a new task'); return true; }
    return false;
}
