// homeSuper.js - Home for a super admin (16 plan, B2): what waits for a decision, critical alerts and how the team
// is doing today, instead of the personal cards (timer, own leave, own tasks) that don't apply to them.
import { state } from '../state.js';
import { agentApi } from './agentApi.js';
import { fetchAttendanceMonitoringToday } from './attendanceMonitorApi.js';
import { countOf, esc } from './attendanceToday.js';
import { WAITING_KINDS, waitingCounts } from './waitingRequests.js';

const TEAM = [['in', 'Checked in'], ['not_yet', 'Not yet'], ['late', 'Late'], ['leave', 'On leave'], ['out', 'Checked out']];
const REFRESH_MS = 60 * 1000;
let timer = null;

const part = (id, title, link, label) => `<section class="ap-panel" aria-labelledby="${id}-h">
    <header><h3 id="${id}-h">${title}</h3><a href="${link}">${label}</a></header>
    <div id="${id}" aria-live="polite"><div class="ap-skeleton"></div></div></section>`;

const put = (id, html) => { const el = document.getElementById(id); if (el) el.innerHTML = html; };

async function loadWaiting() {
    const { counts, failed } = await waitingCounts();
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    put('sh-waiting', `${total || failed.length ? `<ul class="sh-kinds">${WAITING_KINDS.map(([key, label, icon]) => `<li><a href="#/inbox?category=${key}" class="${counts[key] ? 'some' : ''}">
        <i class="fa-solid ${icon}" aria-hidden="true"></i><span>${label}</span><b>${failed.includes(key) ? '<small>couldn’t be read</small>' : counts[key]}</b></a></li>`).join('')}</ul>`
        : '<p class="ap-quiet">Nothing is waiting for a decision.</p>'}`);
}

async function loadAlerts() {
    try {
        const rows = ((await agentApi.myNotifications(true)).data || []).filter((n) => n.severity === 'critical').slice(0, 6);
        put('sh-alerts', rows.length ? `<ul class="ap-problems">${rows.map((n) => `<li><div><b>${esc(n.title)}</b><small>${esc(n.body)}</small></div></li>`).join('')}</ul>`
            : '<p class="ap-quiet">No critical alerts.</p>');
    } catch {
        put('sh-alerts', '<p class="ap-error">The agents can’t be reached right now, so alerts aren’t shown here.</p>');
    }
}

async function loadTeam() {
    try {
        const people = (await fetchAttendanceMonitoringToday()).people || [];
        put('sh-team', `<div class="ap-tiles">${TEAM.map(([key, label]) => `<a class="ap-tile sh-tile ap-${key}" href="#/admin-dashboard?tab=today"><strong>${countOf(people, key)}</strong><span>${label}</span></a>`).join('')}</div>
            <small>${people.length} people</small>`);
    } catch (err) {
        put('sh-team', `<p class="ap-error">${esc(err.message || 'Today’s attendance couldn’t be loaded.')}</p>`);
    }
}

const refresh = () => Promise.allSettled([loadWaiting(), loadAlerts(), loadTeam()]);

export async function renderSuperHome(root) {
    const name = String(state.user?.name || '').trim().split(/\s+/)[0] || 'there';
    root.innerHTML = `<div class="sh-home"><h1>Hello, ${esc(name)}</h1><p class="ap-quiet">${new Date().toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</p>
        ${part('sh-waiting', 'Waiting for a decision', '#/inbox', 'Open inbox')}
        ${part('sh-alerts', 'Critical alerts', '#/agent-ops', 'Open VTAB Agents')}
        ${part('sh-team', 'The team today', '#/admin-dashboard', 'Open dashboard')}</div>`;
    clearInterval(timer);
    timer = setInterval(() => {
        if (!document.getElementById('sh-waiting')) { clearInterval(timer); return; }
        if (!document.hidden) refresh();
    }, REFRESH_MS);
    await refresh();
}
