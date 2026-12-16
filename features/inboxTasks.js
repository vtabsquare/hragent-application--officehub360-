// inboxTasks.js - the "Task requests" part of the Inbox (16 plan, B4): new tasks and more time, asked through the
// agents. Deciding here uses the same request desk as the popup, so a request is only ever saved once.
import { agentApi } from './agentApi.js';
import { approveRequest, changeRequest, rejectRequest, requestLines } from './assistant/requestDesk.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const WORDS = { PENDING: 'Pending', SAVING: 'Saving', DONE: 'Approved', REJECTED: 'Rejected', CANCELLED: 'Withdrawn' };
const empty = (text, icon = 'fa-envelope-open') => `<div class="placeholder-text"><i class="fa-solid ${icon} fa-3x" style="color:#ddd; margin-bottom: 1rem;"></i><p>${esc(text)}</p></div>`;

const card = (r, actions) => `<div class="inbox-item" data-request="${esc(r.id)}">
    <div class="inbox-item-header"><div><h4 style="font-size: 1.25rem; margin-bottom: 4px;">${esc(r.employee_name)}</h4>
        <span class="inbox-item-meta" style="font-size: 0.875rem; color: #666;">${r.kind === 'new' ? 'New task' : 'More time'} • ${esc(r.employee_id)}</span></div>
        <span class="status-badge ${esc((WORDS[r.state] || '').toLowerCase())}">${esc(WORDS[r.state] || r.state)}</span></div>
    <div class="inbox-item-body">${requestLines(r).map(([label, value]) => `<p><strong>${esc(label)}:</strong> ${esc(value)}</p>`).join('')}
        ${r.note ? `<p><strong>${r.state === 'REJECTED' ? 'Rejection reason' : 'Comment'}:</strong> ${esc(r.note)}</p>` : ''}
        ${r.last_error ? `<p class="ap-error">Not saved last time: ${esc(r.last_error)}</p>` : ''}</div>
    ${actions ? `<div class="inbox-item-actions"><button class="btn btn-success btn-sm" data-do="approve"><i class="fa-solid fa-check"></i> Approve</button>
        <button class="btn btn-secondary btn-sm" data-do="change"><i class="fa-solid fa-pen"></i> ${r.kind === 'new' ? 'Change' : 'Change date'}</button>
        <button class="btn btn-danger btn-sm" data-do="reject"><i class="fa-solid fa-times"></i> Reject</button></div>` : ''}</div>`;

export async function loadInboxTasks({ list, tab, order = 'desc', stillHere = () => true, onDecided }) {
    list.innerHTML = empty('Loading task requests...', 'fa-spinner fa-spin');
    let data;
    try { data = (await agentApi.requests()).data; } catch (err) {
        if (stillHere()) list.innerHTML = empty(err.status === 401 ? 'Please sign in again.' : 'The agents can’t be reached right now. Try again in a minute.', 'fa-triangle-exclamation');
        return;
    }
    if (!stillHere()) return;
    const rows = (tab === 'awaiting' ? data.to_decide : tab === 'requests' ? data.mine.filter((r) => ['PENDING', 'SAVING'].includes(r.state))
        : [...(data.decided || []), ...data.mine.filter((r) => ['DONE', 'REJECTED', 'CANCELLED'].includes(r.state))])
        .slice().sort((a, b) => (order === 'asc' ? 1 : -1) * String(a.asked_at).localeCompare(String(b.asked_at)));
    list.innerHTML = rows.length ? rows.map((r) => card(r, tab === 'awaiting')).join('') : empty('No task requests found.');
    list.querySelectorAll('[data-do]').forEach((b) => {
        b.addEventListener('click', async () => {
            const r = rows.find((x) => x.id === b.closest('[data-request]').dataset.request);
            const run = { approve: approveRequest, change: changeRequest, reject: rejectRequest }[b.dataset.do];
            const buttons = [...b.parentElement.children];
            buttons.forEach((x) => { x.disabled = true; });
            const done = await run(r).catch(() => false);
            buttons.forEach((x) => { x.disabled = false; });
            if (done) onDecided?.();
        });
    });
}
