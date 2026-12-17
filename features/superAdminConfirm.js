// superAdminConfirm.js - the question before someone becomes super admin: what stops for them and what is still
// open (16 plan, B5). Resolves true only on the confirm button; the caller then saves.
import { fetchHandover } from './loginSettingsApi.js';
import './adminPanels.css';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export async function confirmSuperAdmin({ name, loginId }) {
    let open = null;
    let problem = '';
    if (loginId) {
        try { open = await fetchHandover(loginId); } catch (e) { problem = e.message; }
    }
    const tasks = open?.open_tasks || [];
    const waiting = open?.waiting_requests || [];
    const pending = [
        tasks.length ? `<li><b>${count(tasks.length, 'open task')}</b> to hand over: ${tasks.slice(0, 5).map((t) => esc(t.name || t.id)).join(', ')}${tasks.length > 5 ? ` and ${tasks.length - 5} more` : ''}</li>` : '',
        ...waiting.map((w) => `<li><b>${count(w.count, `${esc(w.kind)} request`)}</b> still waiting for an answer</li>`),
    ].filter(Boolean).join('');

    const dialog = document.createElement('dialog');
    dialog.className = 'ap-dialog';
    dialog.setAttribute('aria-labelledby', 'sa-title');
    dialog.innerHTML = `
        <h2 id="sa-title">Make ${esc(name || 'this person')} a full-access admin?</h2>
        <p>They can see and decide everything in the company, and change who has which role.</p>
        <h3>What stops for them</h3>
        <ul>
            <li>Check-in, check-out and timers</li>
            <li>Timesheets, leave, permission and comp-off requests</li>
            <li>Reminders about lateness, missing check-ins and overdue tasks</li>
            <li>Being counted in attendance and headcount</li>
        </ul>
        ${pending ? `<h3>Still open</h3><ul class="ap-warn">${pending}</ul>` : ''}
        ${problem ? `<p class="ap-warn">${esc(problem)} Check their tasks and requests yourself first.</p>` : ''}
        <p>Old records stay as they are. They sign in again for the new role to start.</p>
        <div class="ap-actions"><button type="button" class="btn btn-secondary" value="no">Cancel</button><button type="button" class="btn btn-primary" value="yes">Give full access</button></div>`;
    document.body.appendChild(dialog);
    dialog.showModal();
    return new Promise((resolve) => {
        let answer = false;
        dialog.querySelectorAll('button').forEach((b) => { b.onclick = () => { answer = b.value === 'yes'; dialog.close(); }; });
        dialog.addEventListener('close', () => { dialog.remove(); resolve(answer); });
    });
}
