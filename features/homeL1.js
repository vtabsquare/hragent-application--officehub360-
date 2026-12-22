// homeL1.js - the greeting and the two time tracker cards on the L1 Home page.
// Read-only: it only sends GET requests and never changes tasks, timers or logs.
import { apiBase } from '../config.js';
import { state } from '../state.js';
import { fetchEmployeeLeaves } from './leaveApi.js';
import { ymd, mondayOf, runningSegment } from './timeTrackerAgent.js';
import { meetingSeconds, meetingsAge, refreshMeetings, runningMeeting } from './dailyMeetings.js';
import './homeL1.css';

const TARGET_HOURS = 8;
const TASK_ROWS = 5;
const COLORS = ['#8b6cf6', '#3b93f3', '#5fd6d6', '#dfe2ee'];
const RANGES = { week: 'This Week', lastweek: 'Last Week', month: 'This Month' };

let selectedDay = '';
let selectedRange = 'week';
let workSeq = 0;
let projectSeq = 0;
const memo = new Map();

const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const lower = (v) => String(v || '').trim().toLowerCase();
const hours = (secs) => `${(secs / 3600).toFixed(1)} h`;
export const empId = () => {
    const raw = String(state.user?.id || state.user?.employee_id || '').trim().toUpperCase();
    return /^\d+$/.test(raw) ? `EMP${raw.padStart(3, '0')}` : raw;
};

async function getJSON(path, ttl = 60000) {
    const key = `${empId()}|${path}`;
    const hit = memo.get(key);
    if (hit && Date.now() - hit.at < ttl) return hit.promise;
    const promise = (async () => {
        const res = await fetch(`${apiBase.replace(/\/$/, '')}${path}`);
        const json = await res.json().catch(() => null);
        if (!res.ok || !json || json.success === false) throw new Error(`Request failed: ${path}`);
        return json;
    })();
    memo.set(key, { at: Date.now(), promise });
    promise.catch(() => memo.delete(key));
    return promise;
}

export const fetchLogs = async (start, end) =>
    (await getJSON(`/api/time-tracker/logs?employee_id=${encodeURIComponent(empId())}&start_date=${start}&end_date=${end}`, 20000)).logs || [];

const fetchOpenTasks = async () => {
    const q = new URLSearchParams({ user_id: empId() });
    if (state.user?.name) q.set('user_name', state.user.name);
    if (state.user?.email) q.set('user_email', state.user.email);
    return (await getJSON(`/api/my-tasks?${q}`)).tasks || [];
};

// Includes completed tasks, which /api/my-tasks leaves out.
const fetchMyProjects = async () => (await getJSON(`/api/employees/${encodeURIComponent(empId())}/projects`)).projects || [];
const fetchProjectDirectory = async () => (await getJSON('/api/projects', 300000)).projects || [];

export const activeTimer = () => {
    try {
        const active = JSON.parse(localStorage.getItem(`tt_active_${state.user?.id}`) || 'null');
        if (!active || !active.started_at || ymd(new Date(Number(active.started_at))) !== ymd()) return null;
        return active;
    } catch {
        return null;
    }
};

const taskKey = (t) => lower(t.task_id) || lower(t.task_guid || t.guid) || lower(t.task_name);

const isMeeting = (log) => log.entry_kind === 'meeting' || log.project_id === 'INT-MEETINGS'; // 22 plan

/** Tasks worked on that day, plus open tasks due that day (and overdue ones for today). */
export function dayTasks(day, logs, openTasks, projects, active, now = new Date()) {
    const isToday = day === ymd(now);
    const statuses = new Map();
    projects.forEach((p) => (p.tasks || []).forEach((t) => statuses.set(taskKey(t), lower(t.task_status))));

    const rows = new Map();
    const add = (source, seconds, rank) => {
        const key = taskKey(source);
        if (!key) return;
        const row = rows.get(key) || { key, name: source.task_name || source.task_id || 'Task', seconds: 0, rank, due: '' };
        row.seconds += seconds;
        row.rank = Math.min(row.rank, rank);
        row.meeting = isMeeting(source);
        row.done = statuses.get(key) === 'completed' || lower(source.task_status) === 'completed';
        rows.set(key, row);
        return row;
    };

    logs.filter((l) => String(l.work_date).slice(0, 10) === day).forEach((l) => add(l, Number(l.seconds || 0), 0));
    if (isToday && active) {
        // an open task row may carry the guid but not the same id, so match on it first
        const match = openTasks.find((t) => t.guid === active.task_guid);
        add({ ...active, ...(match || {}) }, runningSegment(active, now), 0);
    }
    openTasks.forEach((t) => {
        const due = String(t.due_date || '').slice(0, 10);
        const dueNow = !!due && (due === day || (isToday && due < day));
        // today also lists what is marked in progress, even without a due date
        if (!dueNow && !(isToday && lower(t.task_status) === 'in progress')) return;
        const row = add(t, 0, due && due < day ? 2 : 1);
        if (row) row.due = due;
    });

    return [...rows.values()].sort((a, b) => a.rank - b.rank || b.seconds - a.seconds || b.due.localeCompare(a.due));
}

/** Time per project for the range, plus completion of each project's tasks. */
export function projectBreakdown(logs, myProjects, directory, active, now = new Date()) {
    const seconds = new Map();
    const taskNames = new Map();
    const addTime = (pid, secs, name) => {
        const key = String(pid || '').trim() || 'none';
        seconds.set(key, (seconds.get(key) || 0) + secs);
        if (name) taskNames.set(key, (taskNames.get(key) || new Set()).add(name));
    };
    logs.forEach((l) => addTime(l.project_id, Number(l.seconds || 0), l.task_name));
    if (active) addTime(active.project_id, runningSegment(active, now), active.task_name);

    const info = (pid) => {
        const dir = directory.find((d) => String(d.crc6f_projectid) === pid) || {};
        const mine = myProjects.find((p) => String(p.project_id) === pid) || {};
        const tasks = mine.tasks || [];
        const done = tasks.filter((t) => lower(t.task_status) === 'completed').length;
        return {
            id: pid,
            name: (pid === 'INT-MEETINGS' && 'Daily Meetings') || dir.crc6f_projectname || mine.project_name || (pid === 'none' ? 'No project' : pid),
            note: dir.crc6f_projectdescription || [...(taskNames.get(pid) || [])].slice(0, 2).join(', ') || mine.project_status || '',
            status: lower(mine.project_status),
            completion: tasks.length ? Math.round((done / tasks.length) * 100) : null,
        };
    };

    const worked = [...seconds.entries()]
        .filter(([, secs]) => secs > 0)
        .sort((a, b) => b[1] - a[1])
        .map(([pid, secs]) => ({ ...info(pid), seconds: secs }));
    const total = worked.reduce((sum, p) => sum + p.seconds, 0);

    const slices = worked.slice(0, 3).map((p, i) => ({ name: p.name, seconds: p.seconds, color: COLORS[i] }));
    const rest = worked.slice(3).reduce((sum, p) => sum + p.seconds, 0);
    if (rest) slices.push({ name: 'Others', seconds: rest, color: COLORS[3] });
    slices.forEach((s) => { s.share = Math.round((s.seconds / total) * 100); });

    // fill the list up to three with other projects the user is on
    const contribution = worked.filter((p) => p.id !== 'none').slice(0, 3);
    myProjects.forEach((p) => {
        const pid = String(p.project_id);
        if (contribution.length >= 3 || contribution.some((c) => c.id === pid)) return;
        const entry = info(pid);
        // skip leftover assignments that have no tasks (they would show as a bare code)
        if (entry.completion === null || ['completed', 'cancelled', 'canceled'].includes(entry.status)) return;
        contribution.push({ ...entry, seconds: 0 });
    });

    return { total, slices, contribution };
}

const ring = (segments, value, caption) => {
    let from = 0;
    const stops = segments.map(({ share, color }) => {
        const to = from + share;
        const stop = `${color} ${from}% ${to}%`;
        from = to;
        return stop;
    });
    stops.push(`var(--hl-track) ${Math.min(from, 100)}% 100%`);
    return `<div class="hl-ring" style="background:conic-gradient(${stops.join(',')})"><div><strong>${value}</strong><span>${caption}</span></div></div>`;
};

const dayLabel = (day) => {
    const text = new Date(`${day}T00:00:00`).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
    return day === ymd() ? `Today, ${text}` : text;
};

function workMarkup(day, rows, logged) {
    const progress = Math.round((logged / (TARGET_HOURS * 3600)) * 100);
    const taskRows = rows.filter((r) => !r.meeting); // a meeting has time, but is nothing to complete
    const done = taskRows.filter((r) => r.done).length;
    const longest = Math.max(1, ...rows.map((r) => r.seconds));
    const stat = (icon, value, label) => `<div class="hl-stat"><i class="fa-regular ${icon}"></i><strong>${value}</strong><span>${label}</span></div>`;
    const list = rows.slice(0, TASK_ROWS).map((r) => `
        <li class="${r.done ? 'done' : ''}">
            <i class="hl-check ${r.meeting ? 'fa-solid fa-people-group' : r.done ? 'fa-solid fa-square-check' : 'fa-regular fa-square'}" title="${r.meeting ? 'Meeting' : r.done ? 'Completed' : 'Not completed'}"></i>
            <span class="hl-name" title="${esc(r.name)}">${esc(r.name)}</span>
            <span class="hl-bar"><b style="width:${Math.round((r.seconds / longest) * 100)}%"></b></span>
            <span class="hl-hours">${r.seconds ? hours(r.seconds) : '—'}</span>
        </li>`).join('');

    return `
        <div class="hl-summary">
            ${ring([{ share: Math.min(100, progress), color: '#6f63f5' }], hours(logged), `of ${TARGET_HOURS.toFixed(1)} h`)}
            ${stat('fa-clock', hours(logged), 'Time Logged')}
            ${stat('fa-square-check', `${done} / ${taskRows.length}`, 'Tasks Completed')}
            ${stat('fa-chart-bar', `${progress}%`, 'Daily Progress')}
        </div>
        <div class="hl-subhead">
            <h4><i class="fa-regular fa-square-plus"></i> ${day === ymd() ? 'Tasks for Today' : 'Tasks for the Day'} <em>(${rows.length})</em></h4>
            <a class="hl-viewall" href="#/time-my-tasks">View All <i class="fa-solid fa-arrow-right"></i></a>
        </div>
        ${rows.length ? `<ul class="hl-tasks">${list}</ul>` : '<p class="hl-empty">No tasks or time logs for this day.</p>'}`;
}

function projectsMarkup({ total, slices, contribution }) {
    const legend = slices.map((s) => `
        <li><i style="background:${s.color}"></i><span title="${esc(s.name)}">${esc(s.name)}</span><b>${hours(s.seconds)}</b><em>(${s.share}%)</em></li>`).join('');
    const icons = ['fa-cube', 'fa-layer-group', 'fa-cubes'];
    const rows = contribution.map((p, i) => `
        <li>
            <span class="hl-picon hl-tone${i}"><i class="fa-solid ${icons[i]}"></i></span>
            <span class="hl-ptext"><strong title="${esc(p.name)}">${esc(p.name)}</strong><small title="${esc(p.note)}">${esc(p.note)}</small></span>
            <span class="hl-pbar" title="Completed tasks in this project">
                <em>${p.completion === null ? '—' : `${p.completion}%`}</em>
                <span class="hl-bar"><b class="hl-tone${i}" style="width:${p.completion || 0}%"></b></span>
            </span>
        </li>`).join('');

    return `
        <div class="hl-summary hl-split">
            ${ring(slices, hours(total), 'Total Logged')}
            ${slices.length ? `<ul class="hl-legend">${legend}</ul>` : '<p class="hl-empty">No time logged in this period.</p>'}
        </div>
        <div class="hl-subhead"><h4><i class="fa-solid fa-arrow-trend-up"></i> Project Contribution</h4></div>
        ${contribution.length ? `<ul class="hl-projects">${rows}</ul>` : '<p class="hl-empty">No projects assigned yet.</p>'}`;
}

const errorMarkup = '<p class="hl-empty">Could not load this right now. <button type="button" class="hl-retry">Retry</button></p>';

const rangeDates = (range, now = new Date()) => {
    if (range === 'month') return [ymd(new Date(now.getFullYear(), now.getMonth(), 1)), ymd(now)];
    const monday = mondayOf(now);
    if (range === 'lastweek') {
        const start = new Date(monday); start.setDate(start.getDate() - 7);
        const end = new Date(monday); end.setDate(end.getDate() - 1);
        return [ymd(start), ymd(end)];
    }
    return [ymd(monday), ymd(now)];
};

/** The running meeting as a log line, so the cards count it like the running task. */
async function meetingNow() {
    if (meetingsAge() > 30000) await refreshMeetings();
    const running = runningMeeting();
    return running && { work_date: ymd(), project_id: 'INT-MEETINGS', entry_kind: 'meeting', task_id: running.code, task_name: `${running.name} (running)`, seconds: meetingSeconds(running) };
}

async function loadWork() {
    const body = document.getElementById('hl-work-body');
    if (!body) return;
    const seq = ++workSeq;
    const day = selectedDay || ymd();
    try {
        const [logs, tasks, projects] = await Promise.all([fetchLogs(day, day), fetchOpenTasks(), fetchMyProjects().catch(() => [])]);
        if (seq !== workSeq || !body.isConnected) return;
        const active = day === ymd() ? activeTimer() : null;
        const meeting = day === ymd() ? await meetingNow() : null;
        if (seq !== workSeq || !body.isConnected) return;
        if (meeting) logs.push(meeting);
        const logged = logs.reduce((sum, l) => sum + Number(l.seconds || 0), 0) + runningSegment(active, new Date());
        body.innerHTML = workMarkup(day, dayTasks(day, logs, tasks, projects, active), logged);
    } catch (err) {
        console.warn('[home-l1] work card failed:', err);
        if (seq === workSeq && body.isConnected) body.innerHTML = errorMarkup;
    }
}

async function loadProjects() {
    const body = document.getElementById('hl-projects-body');
    if (!body) return;
    const seq = ++projectSeq;
    const [start, end] = rangeDates(selectedRange);
    try {
        const [logs, mine, directory] = await Promise.all([fetchLogs(start, end), fetchMyProjects().catch(() => []), fetchProjectDirectory().catch(() => [])]);
        if (seq !== projectSeq || !body.isConnected) return;
        const active = end === ymd() ? activeTimer() : null;
        const meeting = end === ymd() ? await meetingNow() : null;
        if (seq !== projectSeq || !body.isConnected) return;
        if (meeting) logs.push(meeting);
        body.innerHTML = projectsMarkup(projectBreakdown(logs, mine, directory, active));
    } catch (err) {
        console.warn('[home-l1] projects card failed:', err);
        if (seq === projectSeq && body.isConnected) body.innerHTML = errorMarkup;
    }
}

const LEAVE_ROWS = 20;
const LEAVE_TYPES = [['Casual Leave', 'CL'], ['Sick Leave', 'SL'], ['Comp off', 'CO']];

const shortDate = (value) => {
    const d = new Date(`${String(value || '').slice(0, 10)}T00:00:00`);
    return Number.isNaN(d.getTime()) ? '-' : d.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
};

function balancesMarkup(balances) {
    const tiles = LEAVE_TYPES.map(([type, code], i) => {
        const b = balances.find((x) => x.type === type);
        if (!b) return '';
        const quota = Number(b.annual_quota || 0);
        const used = Number(b.consumed || 0);
        const percent = quota > 0 ? Math.max(0, Math.min(100, (used / quota) * 100)) : 0;
        return `
        <li class="hl-balance">
            <span class="hl-picon hl-tone${i}">${code}</span>
            <div>
                <p><strong>${esc(type)}</strong><b>${esc(b.available)}</b></p>
                <span class="hl-bar"><b class="hl-tone${i}" style="width:${percent}%"></b></span>
                <small><span>Used ${used} of ${quota}</span><span>days available</span></small>
            </div>
        </li>`;
    }).join('');
    return tiles ? `<ul class="hl-balances">${tiles}</ul>` : '<p class="hl-empty">No leave balances found.</p>';
}

function historyMarkup(leaves) {
    const rows = [...leaves]
        .sort((a, b) => String(b.start_date || '').localeCompare(String(a.start_date || '')))
        .slice(0, LEAVE_ROWS)
        .map((l) => {
            const status = l.status || 'Pending';
            const range = l.end_date && l.end_date !== l.start_date ? `${shortDate(l.start_date)} – ${shortDate(l.end_date)}` : shortDate(l.start_date);
            const days = Number(l.total_days || 0);
            const meta = [`${days} day${days === 1 ? '' : 's'}`, l.paid_unpaid].filter(Boolean).join(' · ');
            return `
            <li>
                <div class="hl-ltext"><strong>${esc(l.leave_type)}</strong><small>${esc(range)}</small></div>
                <span class="hl-lmeta">${esc(meta)}</span>
                <span class="hl-status hl-status-${esc(lower(status).replace(/[^a-z]/g, ''))}">${esc(status)}</span>
            </li>`;
        }).join('');
    return rows ? `<ul class="hl-leaves">${rows}</ul>` : '<p class="hl-empty">No leave history yet.</p>';
}

async function loadLeave() {
    const balanceBox = document.getElementById('hl-balance-body');
    const historyBox = document.getElementById('hl-history-body');
    if (!balanceBox || !historyBox) return;
    const id = empId();
    getJSON(`/api/leave-balance/all/${encodeURIComponent(id)}`, 20000)
        .then((json) => { balanceBox.innerHTML = balancesMarkup(json.balances || []); })
        .catch((err) => { console.warn('[home-l1] leave balance failed:', err); balanceBox.innerHTML = errorMarkup; });
    fetchEmployeeLeaves(id, true)
        .then((leaves) => { historyBox.innerHTML = historyMarkup(leaves || []); })
        .catch((err) => { console.warn('[home-l1] leave history failed:', err); historyBox.innerHTML = errorMarkup; });
}

const greeting = () => {
    const h = new Date().getHours();
    if (h >= 5 && h < 12) return 'Good morning';
    if (h >= 12 && h < 17) return 'Good afternoon';
    return 'Good evening';
};

export function homeTopMarkup(firstName) {
    const day = selectedDay || ymd();
    const loading = '<div class="hl-loading"><span></span><span></span><span></span></div>';
    return `
        <div class="hl-top">
            <div class="hl-hero">
                <p class="hl-eyebrow">${greeting()}, ${esc(firstName)} 👋</p>
                <h1>Here’s your <span>work at a glance.</span></h1>
                <p>Track your tasks, time, and project contributions in real time.</p>
            </div>
            <div class="hl-cards">
                <section class="hl-card">
                    <header>
                        <span class="hl-icon"><i class="fa-solid fa-bullseye"></i></span>
                        <div><h3>My Work &amp; Progress</h3><p>Your tasks, time logs and progress for today.</p></div>
                        <label class="hl-select">
                            <i class="fa-regular fa-calendar"></i>
                            <span id="hl-day-label">${dayLabel(day)}</span>
                            <i class="fa-solid fa-chevron-down"></i>
                            <input type="date" id="hl-day" value="${day}" max="${ymd()}" aria-label="Choose a day">
                        </label>
                    </header>
                    <div class="hl-body" id="hl-work-body">${loading}</div>
                </section>
                <section class="hl-card">
                    <header>
                        <span class="hl-icon"><i class="fa-solid fa-layer-group"></i></span>
                        <div><h3>My Projects</h3><p>Projects you have contributed to and your time allocation.</p></div>
                        <select class="hl-select" id="hl-range" aria-label="Choose a period">
                            ${Object.entries(RANGES).map(([v, l]) => `<option value="${v}" ${v === selectedRange ? 'selected' : ''}>${l}</option>`).join('')}
                        </select>
                    </header>
                    <div class="hl-body" id="hl-projects-body">${loading}</div>
                </section>
            </div>
            <section class="hl-card hl-leave">
                <header>
                    <span class="hl-icon"><i class="fa-solid fa-plane-departure"></i></span>
                    <div><h3>My Leave</h3><p>Your leave balance and request history.</p></div>
                    <a class="hl-viewall" href="#/leave-my">View All <i class="fa-solid fa-arrow-right"></i></a>
                    <button type="button" class="hl-apply" data-l1-leave="leave"><i class="fa-solid fa-plus"></i> Apply</button>
                </header>
                <div class="hl-leave-grid">
                    <div class="hl-body"><div class="hl-subhead"><h4>Leave Balance</h4></div><div id="hl-balance-body">${loading}</div></div>
                    <div class="hl-body"><div class="hl-subhead"><h4>Leave History</h4></div><div id="hl-history-body">${loading}</div></div>
                </div>
            </section>
        </div>`;
}

/** Call after every Home render; safe to call when the cards are not on the page. */
export function hydrateHomeTop() {
    const root = document.querySelector('.hl-top');
    if (!root) return;
    const dayInput = root.querySelector('#hl-day');
    // the markup may come from the page cache, so re-apply the current choices
    dayInput.value = selectedDay || ymd();
    root.querySelector('#hl-day-label').textContent = dayLabel(dayInput.value);
    root.querySelector('#hl-range').value = selectedRange;
    dayInput.addEventListener('click', () => { try { dayInput.showPicker(); } catch { /* native behaviour */ } });
    dayInput.addEventListener('change', () => {
        const day = dayInput.value || ymd();
        selectedDay = day === ymd() ? '' : day;
        root.querySelector('#hl-day-label').textContent = dayLabel(day);
        loadWork();
    });
    root.querySelector('#hl-range').addEventListener('change', (e) => {
        selectedRange = e.target.value;
        loadProjects();
    });
    root.addEventListener('click', (e) => {
        if (!e.target.closest('.hl-retry')) return;
        loadWork();
        loadProjects();
        loadLeave();
    });
    loadWork();
    loadProjects();
    loadLeave();
}
