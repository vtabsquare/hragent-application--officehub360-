// loginActivity.js - "Login activity" and "Sign-in problems" in the Admin Dashboard (16 plan, C2).
// The list and its edit window came from Settings > Login Settings, which keeps accounts and sessions.
import { renderModal, closeModal } from '../components/modal.js';
import { fetchLoginEvents, listLoginAccounts, unlockLoginAccount, updateLoginActivity } from './loginSettingsApi.js';
import { isAdminUser } from '../utils/accessControl.js';
import { esc } from './attendanceToday.js';
import './adminPanels.css';

const PAGE = 50;
const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const S = { from: '', to: '', search: '', rows: null, error: '', shown: PAGE, accounts: null, accountsError: '', note: '' };

/** A stored check-in time: a full date-time, or already "09:30:00". */
export const timeOf = (value) => {
    if (!value) return '--';
    const d = new Date(value);
    return Number.isNaN(d.getTime()) ? String(value).slice(0, 8) : d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
};
const dayOf = (day) => { const d = new Date(`${day}T00:00:00`); return Number.isNaN(d.getTime()) ? day : d.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }); };
const stateOf = (r) => (!r.check_in_time ? ['not_yet', 'No check-in'] : r.check_out_time ? ['out', 'Checked out'] : ['in', 'Checked in']);

// ------------------------------------------------------------- place names
const places = {};
const coordinates = (loc) => {
    if (loc && typeof loc === 'object') return loc.lat && loc.lng ? [Number(loc.lat), Number(loc.lng)] : null;
    const m = String(loc || '').match(/^(-?\d+\.?\d*),\s*(-?\d+\.?\d*)$/);
    return m ? [Number(m[1]), Number(m[2])] : null;
};
// the same public map service the old screen asked; it gets the coordinates only, never who it is about
async function nameOf(key) {
    places[key] = places[key] || (async () => {
        const [lat, lon] = key.split(',');
        const res = await fetch(`https://nominatim.openstreetmap.org/reverse?lat=${lat}&lon=${lon}&format=json&zoom=16&addressdetails=1&accept-language=en-IN`);
        const a = (res.ok && (await res.json()).address) || {};
        return a.city || a.town || a.village || a.suburb || a.municipality || a.county || a.state_district || a.state || '';
    })().catch(() => '');
    return places[key];
}
export const placeText = (loc) => {
    if (!loc) return '';
    if (typeof loc === 'object' && loc.city) return String(loc.city);
    const at = coordinates(loc);
    return at ? at.map((n) => n.toFixed(4)).join(', ') : typeof loc === 'string' ? loc : '';
};
const place = (loc) => {
    const at = !(typeof loc === 'object' && loc?.city) && coordinates(loc);
    return `<span${at ? ` data-place="${at.join(',')}"` : ''}>${esc(placeText(loc) || 'Not shared')}</span>`;
};
function fillPlaces(el) {
    el.querySelectorAll('[data-place]').forEach((s) => nameOf(s.dataset.place).then((n) => { if (n) s.textContent = n; }));
}

// ------------------------------------------------------------------- list
export const visibleRows = (rows, search) => {
    const q = String(search || '').trim().toLowerCase();
    const text = (v) => String(v || '');
    return (rows || []).filter((r) => !q || `${r.employee_name} ${r.employee_id}`.toLowerCase().includes(q))
        .sort((a, b) => b.date.localeCompare(a.date) || text(b.check_in_time).localeCompare(text(a.check_in_time)) || text(a.employee_name).localeCompare(text(b.employee_name)));
};

/** CSV text. A value that a spreadsheet would run as a formula is written as plain text. */
export function toCsv(rows) {
    const cell = (v) => { const t = String(v ?? ''); return `"${(/^[=+\-@\t\r]/.test(t) ? `'${t}` : t).replace(/"/g, '""')}"`; };
    const time = (v) => (v ? timeOf(v) : '');
    const head = ['Date', 'Employee ID', 'Name', 'Check-in', 'Check-in place', 'Check-out', 'Check-out place', 'Status'];
    return [head, ...rows.map((r) => [r.date, r.employee_id, r.employee_name, time(r.check_in_time), placeText(r.check_in_location), time(r.check_out_time), placeText(r.check_out_location), stateOf(r)[1]])]
        .map((line) => line.map(cell).join(',')).join('\r\n');
}

function listHTML(rows) {
    if (S.error) return '';
    if (S.rows === null) return `<ul class="ap-timeline" aria-hidden="true">${'<li class="ap-skeleton"></li>'.repeat(5)}</ul>`;
    if (!rows.length) return `<div class="ap-empty"><p>${S.search ? 'Nobody matches this search.' : 'No check-ins in these days.'}</p></div>`;
    const admin = isAdminUser();
    const name = (r) => esc(r.employee_name || r.employee_id);
    return `<ul class="ap-timeline">${rows.slice(0, S.shown).map((r) => {
        const [key, word] = stateOf(r);
        return `<li><div class="ap-when">${esc(dayOf(r.date))}</div>
            <div class="ap-who"><div><b>${name(r)}</b><small>${esc(r.employee_id)}</small></div></div>
            <div><small>In</small> <b>${esc(timeOf(r.check_in_time))}</b> ${r.check_in_time ? `<small>${place(r.check_in_location)}</small>` : ''}</div>
            <div><small>Out</small> <b>${esc(timeOf(r.check_out_time))}</b> ${r.check_out_time ? `<small>${place(r.check_out_location)}</small>` : ''}</div>
            <div class="ap-tags"><span class="ap-status ap-${key}"><i aria-hidden="true"></i>${word}</span></div>
            ${admin ? `<button type="button" class="icon-btn" data-la="edit" data-key="${esc(r.employee_id)}|${esc(r.date)}" aria-label="Edit ${name(r)}, ${esc(r.date)}"><i class="fa-solid fa-pen-to-square" aria-hidden="true"></i></button>` : '<span></span>'}</li>`;
    }).join('')}</ul>${rows.length > S.shown ? `<button type="button" class="btn btn-outline ap-more" data-la="more">Show ${Math.min(PAGE, rows.length - S.shown)} more of ${rows.length}</button>` : ''}`;
}

// -------------------------------------------------------- sign-in problems
export const signInProblems = (accounts) => (accounts || [])
    .map((a) => ({ ...a, locked: String(a.userStatus).toLowerCase() === 'locked' }))
    .filter((a) => a.locked || a.loginAttempts > 0)
    .sort((a, b) => b.locked - a.locked || b.loginAttempts - a.loginAttempts);

function problemsHTML() {
    if (S.accountsError) return `<p class="ap-error" role="alert">${esc(S.accountsError)}</p>`;
    if (!S.accounts) return '<ul class="ap-timeline" aria-hidden="true"><li class="ap-skeleton"></li></ul>';
    const list = signInProblems(S.accounts);
    if (!list.length) return '<p class="ap-quiet">No locked accounts and no failed attempts.</p>';
    return `<ul class="ap-problems">${list.map((a) => `<li><div><b>${esc(a.employeeName || a.username)}</b><small>${esc(a.username)}</small></div>
        <span class="ap-status ap-${a.locked ? 'locked' : 'late'}"><i aria-hidden="true"></i>${a.locked ? 'Locked' : `${a.loginAttempts} failed attempt${a.loginAttempts === 1 ? '' : 's'}`}</span>
        ${a.locked ? `<button type="button" class="btn btn-primary" data-la="unlock" data-id="${esc(a.id)}">Unlock</button>` : ''}</li>`).join('')}</ul>`;
}

const host = () => document.getElementById('login-activity');

function paint() {
    const el = host();
    if (!el?.firstElementChild) return;
    const list = el.querySelector('.ap-list');
    list.innerHTML = listHTML(visibleRows(S.rows, S.search));
    const err = el.querySelector('.ap-error');
    err.hidden = !S.error;
    err.textContent = S.error;
    const box = el.querySelector('.ap-signin');
    if (box) box.innerHTML = problemsHTML();
    el.querySelector('.ap-note').textContent = S.note;
    el.querySelector('[data-la="export"]').disabled = !S.rows?.length;
    fillPlaces(list);
}

async function loadRows() {
    S.rows = null; S.error = ''; S.shown = PAGE;
    paint();
    const { from, to } = S;
    try {
        if (!from || !to || from > to) throw new Error('Choose a start date that is not after the end date.');
        if ((new Date(to) - new Date(from)) / 864e5 > 92) throw new Error('Choose at most three months at a time.');
        const rows = (await fetchLoginEvents({ from, to })).daily_summary || [];
        if (from !== S.from || to !== S.to) return; // the dates changed while this was loading
        // one day shows everyone; a longer range only the days someone worked
        S.rows = from === to ? rows : rows.filter((r) => r.check_in_time || r.check_out_time);
    } catch (e) {
        if (from !== S.from || to !== S.to) return;
        S.error = e.message || "Couldn't load the login activity.";
    }
    paint();
}

async function loadAccounts() {
    if (!isAdminUser()) return;
    try { S.accounts = await listLoginAccounts(); S.accountsError = ''; } catch (e) { S.accountsError = `Couldn't load the sign-in problems. (${e.message})`; }
    paint();
}

// ------------------------------------------------------------ edit window
const timeInput = (value) => {
    if (/^\d{2}:\d{2}(:\d{2})?$/.test(value || '')) return value;
    const d = new Date(value || '');
    return Number.isNaN(d.getTime()) ? '' : d.toTimeString().slice(0, 8);
};
const toISO = (day, time) => { const d = new Date(`${day}T${time}`); return time && !Number.isNaN(d.getTime()) ? d.toISOString() : null; };

function openEdit(r) {
    const field = (id, label, value, extra = 'type="text"') => `<div class="form-field"><label class="form-label" for="${id}">${label}</label><input id="${id}" class="input-control" ${extra} value="${esc(value)}"></div>`;
    renderModal('Edit login activity', `<div class="modal-form modern-form"><p class="helper-text">${esc(r.employee_name || r.employee_id)} · ${esc(dayOf(r.date))}</p>
        <div class="form-grid two-col">${field('la-in', 'Check-in time', timeInput(r.check_in_time), 'type="time" step="1"')}${field('la-in-place', 'Check-in place', placeText(r.check_in_location))}
        ${field('la-out', 'Check-out time', timeInput(r.check_out_time), 'type="time" step="1"')}${field('la-out-place', 'Check-out place', placeText(r.check_out_location))}</div></div>`, 'update-login-activity-btn');
    const form = document.getElementById('modal-form');
    const val = (id) => document.getElementById(id).value.trim();
    if (form) form.onsubmit = async (e) => {
        e.preventDefault();
        const button = document.getElementById('update-login-activity-btn');
        if (button) button.disabled = true;
        try {
            await updateLoginActivity({
                employee_id: r.employee_id, date: r.date,
                check_in_time: toISO(r.date, val('la-in')), check_in_location: val('la-in-place') || null,
                check_out_time: toISO(r.date, val('la-out')), check_out_location: val('la-out-place') || null,
            });
            closeModal();
            S.note = 'Saved.';
            await loadRows();
        } catch (err) {
            if (button) button.disabled = false;
            alert(err.message || "The change couldn't be saved.");
        }
    };
}

async function unlock(button) {
    button.disabled = true;
    button.textContent = 'Unlocking…';
    const who = S.accounts.find((a) => String(a.id) === button.dataset.id);
    const name = who?.employeeName || who?.username || 'This person';
    try {
        const done = await unlockLoginAccount(button.dataset.id);
        S.note = done.already ? `${name} was already unlocked.` : `${name} can sign in again.`;
    } catch (err) { S.note = err.message; }
    await loadAccounts();
}

/** focus: scroll here after drawing. */
export function mountLoginActivity(el, { focus } = {}) {
    if (!el) return;
    S.from = S.from || localDay(); S.to = S.to || localDay(); S.note = '';
    el.innerHTML = `<div class="ap-two"><section class="ap-panel" aria-labelledby="ap-activity-title">
        <header><div><h3 id="ap-activity-title">Login activity</h3><small>Check-in and check-out times and places</small></div><button type="button" class="btn btn-outline" data-la="export"><i class="fa-solid fa-download" aria-hidden="true"></i> Export</button></header>
        <div class="ap-tools"><input type="search" data-la="search" placeholder="Search by name or ID" aria-label="Search by name or ID" value="${esc(S.search)}">
            <label>From <input type="date" data-la="from" value="${S.from}"></label><label>To <input type="date" data-la="to" value="${S.to}"></label></div>
        <p class="ap-note" role="status"></p><p class="ap-error" role="alert" hidden></p><div class="ap-list"></div></section>
        ${isAdminUser() ? '<section class="ap-panel" aria-labelledby="ap-signin-title"><header><div><h3 id="ap-signin-title">Sign-in problems</h3><small>Locked accounts and failed attempts</small></div></header><div class="ap-signin"></div></section>' : ''}</div>`;

    el.oninput = (e) => {
        if (e.target.dataset.la === 'search') { S.search = e.target.value; S.shown = PAGE; paint(); }
    };
    el.onchange = (e) => {
        const key = e.target.dataset.la;
        if (key === 'from' || key === 'to') { S[key] = e.target.value; loadRows(); }
    };
    el.onclick = (e) => {
        const b = e.target.closest('button');
        const what = b?.dataset.la;
        if (what === 'more') { S.shown += PAGE; paint(); }
        else if (what === 'edit') openEdit(S.rows.find((r) => `${r.employee_id}|${r.date}` === b.dataset.key));
        else if (what === 'unlock') unlock(b);
        else if (what === 'export') {
            const url = URL.createObjectURL(new Blob([`﻿${toCsv(visibleRows(S.rows, S.search))}`], { type: 'text/csv;charset=utf-8' }));
            Object.assign(document.createElement('a'), { href: url, download: `login-activity-${S.from}-to-${S.to}.csv` }).click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
        }
    };
    loadRows();
    loadAccounts();
    if (focus) el.scrollIntoView({ block: 'start' });
}
