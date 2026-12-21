// 18 plan P9 - My Attendance calendar: task marks per date and the date side panel.
// Tasks come from GET /api/my-tasks/calendar (one request per visible month, cached per month).
// Marks: green check = completed that day, red dot = overdue (due date passed, not done; shown on the
// due date and today), blue dot = due that day, thin bar = days the task is running.
import { API_BASE_URL } from '../config.js';
import { holidayIconHTML } from '../utils/holidayIcons.js';
import './attendanceCalendar.css';
import { fetchWithTimeout, readJson } from '../utils/fetchWithTimeout.js';

const BASE = String(API_BASE_URL || '').replace(/\/$/, '');
const cache = new Map(); // `${employee}:${yyyy-mm}` -> Promise<{days, tasks}>
const MAX_DOTS = 3;

const pad = (n) => String(n).padStart(2, '0');
const isoOf = (y, m, d) => `${y}-${pad(m + 1)}-${pad(d)}`;
const esc = (v) =>
  String(v ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

export function clearTaskCalendarCache() {
  cache.clear();
}

export function fetchTaskCalendar(employeeId, year, month) {
  const key = `${String(employeeId || '').toUpperCase()}:${year}-${pad(month + 1)}`;
  if (!cache.has(key)) {
    const from = isoOf(year, month, 1);
    const to = isoOf(year, month, new Date(year, month + 1, 0).getDate());
    const qs = new URLSearchParams({ from, to });
    if (employeeId) qs.set('employee_id', String(employeeId).toUpperCase());
    const p = fetchWithTimeout(`${BASE}/api/my-tasks/calendar?${qs}`)
      .then(async (res) => {
        if (res.status === 404) throw new Error('the server does not know this page yet (404). Restart the backend.');
        if (res.status === 401 || res.status === 403) {
          const body = await readJson(res).catch(() => ({}));
          throw new Error(body.error || 'please sign out and sign in again.');
        }
        const data = await readJson(res);
        if (!res.ok || data.success === false) throw new Error(data.error || `Tasks could not be loaded (${res.status}).`);
        if (!data.days) throw new Error('Unexpected reply from the server. Restart the backend.');
        return { days: data.days || {}, tasks: data.tasks || [] };
      })
      .catch((err) => {
        cache.delete(key); // try again next time
        throw err;
      });
    cache.set(key, p);
  }
  return cache.get(key);
}

/** P / A / HL code for the corner pill, or '' (leave codes, day offs and holidays keep their own look). */
export function attendancePillCode(dayData) {
  if (!dayData) return '';
  const status = String(dayData.status || '').toUpperCase();
  const half = String(dayData.dayDuration || '').toLowerCase().includes('half');
  if (status === 'HL' || status === 'H' || (half && dayData.leaveType)) return 'HL';
  if (dayData.leaveType) return '';
  if (status === 'P') return 'P';
  if (status === 'A') return 'A';
  return '';
}

/**
 * Plan 20 (2): class that colours the whole calendar box. day-p / day-a / day-hl from the pill code,
 * day-leave for a full-day CL/SL/CO, day-off for a weekly day off shown as DO.
 */
export function attendanceCellClass(dayData, { isDayOff = false } = {}) {
  if (isDayOff) return 'day-off';
  const code = attendancePillCode(dayData);
  if (code) return `day-${code.toLowerCase()}`;
  if (dayData?.leaveType) return 'day-leave';
  return '';
}

const PILL_LABEL = { P: 'Present', A: 'Absent', HL: 'Half leave' };

export function attendancePillHTML(code) {
  if (!code) return '';
  return `<span class="att-pill att-pill-${code.toLowerCase()}" role="img" aria-label="${PILL_LABEL[code]}" title="${PILL_LABEL[code]}">${code}</span>`;
}

function marksHTML(day, byId) {
  if (!day) return '';
  const dots = [
    ...day.completed.map((id) => ['done', id]),
    ...day.overdue.map((id) => ['overdue', id]),
    ...day.due.map((id) => ['due', id]),
  ];
  const label = (kind, id) => `${{ done: 'Completed', overdue: 'Overdue', due: 'Due' }[kind]}: ${byId.get(id)?.name || id}`;
  const shown = dots
    .slice(0, MAX_DOTS)
    .map(([kind, id]) =>
      kind === 'done'
        ? `<i class="fa-solid fa-check cal-task cal-task-done" title="${esc(label(kind, id))}"></i>`
        : `<span class="cal-task cal-task-${kind}" title="${esc(label(kind, id))}"></span>`
    )
    .join('');
  const more = dots.length > MAX_DOTS ? `<span class="cal-task-more" title="${dots.length - MAX_DOTS} more">+${dots.length - MAX_DOTS}</span>` : '';
  const bar = day.active.length ? `<span class="cal-task-bar" title="${day.active.length} task${day.active.length === 1 ? '' : 's'} in progress"></span>` : '';
  if (!shown && !bar) return '';
  return `<div class="cal-tasks" aria-label="${dots.length} task marks">${shown}${more}</div>${bar}`;
}

function panelTaskList(title, cls, ids, byId) {
  if (!ids.length) return '';
  return `
    <section class="cal-panel-group">
      <h5><span class="cal-task cal-task-${cls}"></span>${title} <small>${ids.length}</small></h5>
      <ul>${ids
        .map((id) => {
          const t = byId.get(id) || { task_id: id };
          const href = t.project_id ? `#/time-projects?id=${encodeURIComponent(t.project_id)}` : '#/time-my-tasks';
          return `<li><a href="${href}" title="${esc(t.name || id)}"><span class="cal-panel-task">${esc(t.name || id)}</span><span class="cal-panel-meta">${esc(t.task_id || id)}${t.due_date ? ` · due ${esc(t.due_date)}` : ''}${t.status ? ` · ${esc(t.status)}` : ''}</span></a></li>`;
        })
        .join('')}</ul>
    </section>`;
}

function fmtTime(value) {
  if (!value) return '--:--';
  const s = String(value);
  const m = s.match(/(\d{1,2}):(\d{2})/);
  if (!m) return esc(s);
  const d = /T/.test(s) ? new Date(s) : null;
  if (d && !Number.isNaN(d.getTime())) return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  return `${pad(m[1])}:${m[2]}`;
}

function openDayPanel({ iso, dayData, holiday, day, byId, loading, error }) {
  document.getElementById('cal-day-panel')?.remove();
  const d = new Date(`${iso}T00:00:00`);
  const pill = attendancePillCode(dayData);
  const hours = typeof dayData?.duration === 'number' && Number.isFinite(dayData.duration) ? `${Math.floor(dayData.duration)}h ${pad(Math.round((dayData.duration % 1) * 60))}m` : '--';
  const taskBody = loading
    ? '<p class="cal-panel-empty">Loading tasks…</p>'
    : error
      ? `<p class="cal-panel-empty">${esc(error)}</p>`
      : [
          panelTaskList('Completed', 'done', day?.completed || [], byId),
          panelTaskList('Overdue', 'overdue', day?.overdue || [], byId),
          panelTaskList('Due', 'due', day?.due || [], byId),
          panelTaskList('In progress', 'bar', (day?.active || []).filter((id) => !(day.completed || []).includes(id) && !(day.overdue || []).includes(id) && !(day.due || []).includes(id)), byId),
        ].join('') || '<p class="cal-panel-empty">No tasks on this date.</p>';
  const panel = document.createElement('aside');
  panel.id = 'cal-day-panel';
  panel.className = 'cal-day-panel';
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', `Details for ${d.toDateString()}`);
  panel.innerHTML = `
    <header>
      <div><strong>${d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}</strong></div>
      <button type="button" class="cal-panel-close" aria-label="Close"><i class="fa-solid fa-xmark"></i></button>
    </header>
    <section class="cal-panel-group">
      <h5>Attendance ${attendancePillHTML(pill)}</h5>
      <div class="cal-panel-att">
        <span>In <strong>${fmtTime(dayData?.checkIn)}</strong></span>
        <span>Out <strong>${fmtTime(dayData?.checkOut)}</strong></span>
        <span>Hours <strong>${hours}</strong></span>
      </div>
      ${dayData?.leaveType ? `<p class="cal-panel-note">${esc(dayData.leaveType)}${dayData.dayDuration ? ` (${esc(dayData.dayDuration)})` : ''}</p>` : ''}
      ${!dayData && !holiday ? '<p class="cal-panel-note">No attendance recorded.</p>' : ''}
    </section>
    ${holiday ? `<section class="cal-panel-group cal-panel-holiday" style="--hol-tint:${holiday.tint}">${holidayIconHTML(holiday.row, 'cal-holiday-icon')}<div><strong>${esc(holiday.row.crc6f_holidayname)}</strong>${holiday.row.crc6f_description ? `<p>${esc(holiday.row.crc6f_description)}</p>` : ''}</div></section>` : ''}
    <div class="cal-panel-tasks">${taskBody}</div>`;
  document.body.appendChild(panel);
  const close = () => {
    panel.remove();
    document.removeEventListener('keydown', onKey);
  };
  const onKey = (e) => {
    if (e.key === 'Escape') close();
  };
  panel.querySelector('.cal-panel-close').addEventListener('click', close);
  panel.querySelectorAll('a').forEach((a) => a.addEventListener('click', close));
  document.addEventListener('keydown', onKey);
  panel.querySelector('.cal-panel-close').focus();
  return panel;
}

/**
 * Paints task marks on a rendered .my-attendance-grid and makes each date open the side panel.
 * holidaysByIso: Map(iso -> {row, tint}); attendance: the month map keyed by day number.
 */
export async function decorateAttendanceCalendar({ grid, employeeId, year, month, attendance = {}, holidaysByIso = new Map() }) {
  if (!grid) return;
  let data = null;
  let error = '';
  const byId = new Map();

  grid.querySelectorAll('.calendar-day[data-iso]').forEach((cell) => {
    cell.setAttribute('tabindex', '0');
    cell.setAttribute('role', 'button');
    const open = () => {
      const iso = cell.dataset.iso;
      openDayPanel({
        iso,
        dayData: attendance[Number(cell.dataset.day)],
        holiday: holidaysByIso.get(iso),
        day: data?.days?.[iso],
        byId,
        loading: !data && !error,
        error,
      });
    };
    cell.addEventListener('click', open);
    cell.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        open();
      }
    });
  });

  addTaskLegend(grid);
  setTaskStatus(grid, '');
  try {
    data = await fetchTaskCalendar(employeeId, year, month);
  } catch (err) {
    error = err.message || 'Tasks could not be loaded.';
    console.warn('[attendance-calendar] task marks unavailable:', err);
    // plan 20 (3): say so under the calendar instead of failing silently
    if (grid.isConnected) setTaskStatus(grid, `Task marks unavailable: ${error}`, true);
    return;
  }
  data.tasks.forEach((t) => byId.set(t.task_id, t));
  if (!grid.isConnected) return;
  grid.querySelectorAll('.calendar-day[data-iso]').forEach((cell) => {
    cell.querySelector('.cal-task-wrap')?.remove();
    const html = marksHTML(data.days[cell.dataset.iso], byId);
    if (!html) return;
    const wrap = document.createElement('div');
    wrap.className = 'cal-task-wrap';
    wrap.innerHTML = html;
    cell.appendChild(wrap);
    if ((data.days[cell.dataset.iso]?.overdue || []).length) cell.classList.add('has-overdue');
  });
  if (!data.tasks.length) setTaskStatus(grid, 'No tasks assigned to you with a start, due or completed date in this month.');
}

function setTaskStatus(grid, text, isError = false) {
  const host = grid.parentElement;
  if (!host) return;
  let line = host.querySelector('.cal-task-status');
  if (!text) {
    line?.remove();
    return;
  }
  if (!line) {
    line = document.createElement('p');
    line.className = 'cal-task-status';
    line.setAttribute('role', 'status');
    grid.insertAdjacentElement('afterend', line);
  }
  line.classList.toggle('is-error', isError);
  line.innerHTML = `${isError ? '<i class="fa-solid fa-circle-exclamation"></i> ' : ''}${esc(text)}${
    isError ? ' <button type="button" class="cal-task-retry">Retry</button>' : ''
  }`;
  line.querySelector('.cal-task-retry')?.addEventListener('click', () => {
    document.getElementById('refresh-attendance-btn')?.click();
  });
}

function addTaskLegend(grid) {
  const legend = grid.parentElement?.querySelector('.attendance-legend');
  if (!legend || legend.querySelector('.cal-task-legend')) return;
  legend.insertAdjacentHTML(
    'beforeend',
    `<div class="legend-item cal-task-legend"><i class="fa-solid fa-check cal-task cal-task-done"></i><span>Task completed</span></div>
     <div class="legend-item cal-task-legend"><span class="cal-task cal-task-due"></span><span>Task due</span></div>
     <div class="legend-item cal-task-legend"><span class="cal-task cal-task-overdue"></span><span>Task overdue</span></div>
     <div class="legend-item cal-task-legend"><span class="cal-task-bar cal-task-bar-legend"></span><span>Task in progress</span></div>`
  );
}
