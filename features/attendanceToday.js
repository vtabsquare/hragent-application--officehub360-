// attendanceToday.js - "Attendance today" in the Admin Dashboard (16 plan, C2). Takes the place of the Attendance
// Monitor that was under Settings and of the old "Today's Overview" card.
// Filters, search and the cards/table choice live in this module, so a refresh never loses what someone is looking at.
import { fetchAttendanceMonitoringToday } from './attendanceMonitorApi.js';
import { listAllEmployees } from './employeeApi.js';
import './adminPanels.css';

const TILES = [
    ['in', 'Checked in', 'fa-user-check'],
    ['not_yet', 'Not yet', 'fa-user-clock'],
    ['late', 'Late', 'fa-hourglass-half'],
    ['leave', 'On leave', 'fa-umbrella-beach'],
    ['out', 'Checked out', 'fa-person-walking-arrow-right'],
];
const WORDS = { in: 'Checked in', not_yet: 'Not yet', leave: 'On leave', out: 'Checked out' };
const PAGE = 60;

const S = { data: null, photos: {}, error: '', status: '', department: '', search: '', view: 'cards', shown: PAGE, at: 0, ticker: null };

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const initials = (name) => String(name || '?').trim().split(/\s+/).slice(0, 2).map((p) => p[0]).join('').toUpperCase();
const hours = (seconds) => `${Math.floor(seconds / 3600)}h ${String(Math.floor((seconds % 3600) / 60)).padStart(2, '0')}m`;

/** "09:30:00" -> "9:30 AM" */
export const clock = (hhmm) => {
    if (!hhmm) return '--';
    const [h, m] = String(hhmm).split(':').map(Number);
    if (!Number.isFinite(h)) return '--';
    return `${h % 12 || 12}:${String(m || 0).padStart(2, '0')} ${h >= 12 ? 'PM' : 'AM'}`;
};

const matches = (p, key) => (key === 'late' ? p.late : p.state === key);
export const countOf = (people, key) => people.filter((p) => matches(p, key)).length;

/** The people the filters leave, in the order they are shown. */
export function visiblePeople(people, { status = '', department = '', search = '' } = {}) {
    const q = search.trim().toLowerCase();
    return people.filter((p) => (!status || matches(p, status))
        && (!department || p.department === department)
        && (!q || `${p.name} ${p.employee_id}`.toLowerCase().includes(q)))
        .sort((a, b) => String(a.name).localeCompare(String(b.name)));
}

/** How much of the shift has been worked, 0 to 100, or null when there is nothing to show. */
export const shiftProgress = (p) => (p.shift_minutes && p.worked_seconds ? Math.min(100, Math.round(p.worked_seconds / 0.6 / p.shift_minutes)) : null);

const shiftText = (p) => (p.shift_start && p.shift_end ? `${clock(p.shift_start)} to ${clock(p.shift_end)}` : 'No shift set');
const badge = (key, word) => `<span class="ap-status ap-${key}"><i aria-hidden="true"></i>${esc(word)}</span>`;
const status = (p) => badge(p.state, p.state === 'leave' && p.leave_type ? p.leave_type : WORDS[p.state]) + (p.late ? badge('late', 'Late') : '');
const avatar = (p) => (S.photos[p.employee_id]
    ? `<img class="ap-avatar" src="${esc(S.photos[p.employee_id])}" alt="" loading="lazy">`
    : `<span class="ap-avatar" aria-hidden="true">${esc(initials(p.name))}</span>`);
const bar = (p) => {
    const pct = shiftProgress(p);
    return pct === null ? '' : `<div class="ap-bar" role="progressbar" aria-label="Shift worked" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span style="width:${pct}%"></span></div><small>${hours(p.worked_seconds)} of ${hours(p.shift_minutes * 60)}</small>`;
};
const last = (p) => (p.state === 'out' ? ['Checked out', clock(p.check_out)] : ['Expected out', p.state === 'in' ? clock(p.expected_checkout) : '--']);

const card = (p) => `<li class="ap-card">
    <div class="ap-who">${avatar(p)}<div><b>${esc(p.name)}</b><small>${esc(p.employee_id)}${p.department ? ` · ${esc(p.department)}` : ''}</small></div></div>
    <div class="ap-tags">${status(p)}</div>
    <small>${shiftText(p)}</small>${bar(p)}
    <dl><div><dt>Check-in</dt><dd>${clock(p.check_in)}</dd></div><div><dt>${last(p)[0]}</dt><dd>${last(p)[1]}</dd></div></dl></li>`;

const row = (p) => `<tr><td><div class="ap-who">${avatar(p)}<div><b>${esc(p.name)}</b><small>${esc(p.employee_id)}</small></div></div></td>
    <td>${esc(p.department || '--')}</td><td>${shiftText(p)}</td><td>${bar(p) || '--'}</td><td>${clock(p.check_in)}</td>
    <td>${last(p)[1]}${p.state === 'out' ? ' <small>(out)</small>' : ''}</td><td><div class="ap-tags">${status(p)}</div></td></tr>`;

function listHTML(people) {
    if (!people.length) {
        const filtered = S.status || S.department || S.search;
        return `<div class="ap-empty"><p>${filtered ? 'Nobody matches these filters.' : 'No employees to show yet.'}</p>${filtered ? '<button type="button" class="btn btn-outline" data-ap="clear">Clear filters</button>' : ''}</div>`;
    }
    const part = people.slice(0, S.shown);
    const list = S.view === 'cards' ? `<ul class="ap-cards">${part.map(card).join('')}</ul>`
        : `<div class="ap-scroll" tabindex="0" aria-label="Attendance table"><table class="ap-table"><thead><tr><th>Person</th><th>Department</th><th>Shift</th><th>Worked</th><th>Check-in</th><th>Expected out</th><th>Status</th></tr></thead><tbody>${part.map(row).join('')}</tbody></table></div>`;
    return list + (people.length > part.length ? `<button type="button" class="btn btn-outline ap-more" data-ap="more">Show ${Math.min(PAGE, people.length - part.length)} more of ${people.length}</button>` : '');
}

const host = () => document.getElementById('attendance-today');

/** Counts, list and message only: the search box and the filters are never drawn again, so typing isn't interrupted. */
function paint() {
    const el = host();
    if (!el?.firstElementChild) return;
    const people = S.data?.people || [];
    el.querySelectorAll('[data-tile]').forEach((b) => {
        b.setAttribute('aria-pressed', String(S.status === b.dataset.tile));
        b.querySelector('strong').textContent = S.data ? countOf(people, b.dataset.tile) : '–';
    });
    el.querySelectorAll('[data-view]').forEach((b) => b.setAttribute('aria-pressed', String(S.view === b.dataset.view)));
    el.querySelector('[data-ap="status"]').value = S.status;
    const dept = el.querySelector('[data-ap="department"]');
    const names = [...new Set(people.map((p) => p.department).filter(Boolean))].sort();
    if (dept.dataset.names !== names.join('|')) {
        dept.dataset.names = names.join('|');
        dept.innerHTML = `<option value="">All departments</option>${names.map((n) => `<option>${esc(n)}</option>`).join('')}`;
    }
    dept.value = S.department;
    const list = el.querySelector('.ap-list');
    const at = list.querySelector('.ap-scroll')?.scrollTop || 0;
    if (S.data) list.innerHTML = listHTML(visiblePeople(people, S));
    if (at && list.querySelector('.ap-scroll')) list.querySelector('.ap-scroll').scrollTop = at;
    const err = el.querySelector('.ap-error');
    err.hidden = !S.error;
    err.querySelector('span').textContent = S.error;
    if (S.error && !S.data) list.innerHTML = '';
    tick();
}

function tick() {
    const el = host()?.querySelector('.ap-updated');
    if (!el) { clearInterval(S.ticker); S.ticker = null; return; }
    const s = Math.round((Date.now() - S.at) / 1000);
    el.textContent = S.at ? `Updated ${s < 60 ? `${s} second${s === 1 ? '' : 's'}` : `${Math.floor(s / 60)} min`} ago` : S.error ? '' : 'Loading…';
}

export async function refreshAttendanceToday() {
    if (!host()) return;
    try {
        S.data = await fetchAttendanceMonitoringToday();
        S.at = Date.now();
        S.error = '';
    } catch (e) {
        S.error = S.data ? `Couldn't refresh. Showing the last numbers. (${e.message})` : `Couldn't load today's attendance. (${e.message})`;
    }
    paint();
}

/** data: today's answer when the dashboard has just fetched it. focus: scroll here (the old Attendance Monitor address). */
export async function mountAttendanceToday(el, { data, focus } = {}) {
    if (!el) return;
    if (data?.people) { S.data = data; S.at = Date.now(); S.error = ''; }
    el.innerHTML = `<section class="ap-panel" aria-labelledby="ap-today-title">
        <header><div><h3 id="ap-today-title">Attendance today</h3><small class="ap-updated"></small></div>
            <div class="ap-switch" role="group" aria-label="View"><button type="button" data-view="cards">Cards</button><button type="button" data-view="table">Table</button></div></header>
        <div class="ap-tiles" role="group" aria-label="Filter by status">${TILES.map(([k, label, icon]) => `<button type="button" class="ap-tile ap-${k}" data-tile="${k}"><i class="fa-solid ${icon}" aria-hidden="true"></i><strong></strong><span>${label}</span></button>`).join('')}</div>
        <div class="ap-tools"><input type="search" data-ap="search" placeholder="Search by name or ID" aria-label="Search by name or ID" value="${esc(S.search)}">
            <select data-ap="department" aria-label="Department"><option value="">All departments</option></select>
            <select data-ap="status" aria-label="Status"><option value="">All statuses</option>${TILES.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></div>
        <p class="ap-error" role="alert" hidden><span></span> <button type="button" class="btn btn-outline" data-ap="retry">Try again</button></p>
        <div class="ap-list"><ul class="ap-cards" aria-hidden="true">${'<li class="ap-card ap-skeleton"></li>'.repeat(6)}</ul></div></section>`;

    el.onclick = (e) => {
        const b = e.target.closest('button');
        if (!b) return;
        if (b.dataset.tile) { S.status = S.status === b.dataset.tile ? '' : b.dataset.tile; S.shown = PAGE; }
        else if (b.dataset.view) S.view = b.dataset.view;
        else if (b.dataset.ap === 'more') S.shown += PAGE;
        else if (b.dataset.ap === 'clear') { Object.assign(S, { status: '', department: '', search: '' }); el.querySelector('[data-ap="search"]').value = ''; }
        else if (b.dataset.ap === 'retry') { refreshAttendanceToday(); return; }
        paint();
    };
    el.oninput = (e) => {
        const key = e.target.dataset.ap;
        if (!['search', 'department', 'status'].includes(key)) return;
        S[key] = e.target.value;
        S.shown = PAGE;
        paint();
    };
    clearInterval(S.ticker);
    S.ticker = setInterval(tick, 1000);
    if (S.data) paint(); else await refreshAttendanceToday();
    if (focus) el.scrollIntoView({ block: 'start' });
    // photos come from the employee list and may take longer; names and numbers don't wait for them
    listAllEmployees().then((all) => {
        S.photos = Object.fromEntries(all.filter((e) => e.photo).map((e) => [String(e.employee_id || '').toUpperCase(), e.photo]));
        paint();
    }).catch(() => {});
}
