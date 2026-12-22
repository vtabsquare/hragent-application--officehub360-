// 18 plan P9 - My Attendance calendar: task marks per date and the date side panel.
// Tasks come from GET /api/my-tasks/calendar (one request per visible month, cached per month).
// Marks: green check = completed that day, red dot = overdue (due date passed, not done; shown on the
// due date and today), blue dot = due that day, thin bar = days the task is running.
import { API_BASE_URL } from '../config.js';
import { holidayIconHTML } from '../utils/holidayIcons.js';
import './attendanceCalendar.css';
import { fetchWithTimeout, readJson } from '../utils/fetchWithTimeout.js';

const BASE = (typeof window !== 'undefined' && /^300\d$/.test(window.location.port))
  ? ''
  : String(API_BASE_URL || '').replace(/\/$/, '');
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

export function fetchProjectCalendar(employeeId, year, month) {
  const key = `proj:${String(employeeId || '').toUpperCase()}:${year}-${pad(month + 1)}`;
  if (!cache.has(key)) {
    const from = isoOf(year, month, 1);
    const to = isoOf(year, month, new Date(year, month + 1, 0).getDate());
    const qs = new URLSearchParams({ from, to });
    if (employeeId) qs.set('employee_id', String(employeeId).toUpperCase());
    const p = fetchWithTimeout(`${BASE}/api/my-projects/calendar?${qs}`)
      .then(async (res) => {
        if (res.status === 404) throw new Error('the server does not know this page yet (404). Restart the backend.');
        if (res.status === 401 || res.status === 403) {
          const body = await readJson(res).catch(() => ({}));
          throw new Error(body.error || 'please sign out and sign in again.');
        }
        const data = await readJson(res);
        if (!res.ok || data.success === false) throw new Error(data.error || `Projects could not be loaded (${res.status}).`);
        return { projects: data.projects || [] };
      })
      .catch((err) => {
        cache.delete(key); // try again next time
        throw err;
      });
    cache.set(key, p);
  }
  return cache.get(key);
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

const PILL_LABEL = { P: 'Present', A: 'Absent', HL: 'Half leave', INL: 'Indian national holiday' };

export function attendancePillHTML(code) {
  if (!code) return '';
  return `<span class="att-pill att-pill-${code.toLowerCase()}" role="img" aria-label="${PILL_LABEL[code]}" title="${PILL_LABEL[code]}">${code}</span>`;
}

const MAX_LANES = 3;

const TASK_BAR_PALETTE = [
  '#3b82f6', // blue
  '#0d9488', // teal
  '#9333ea', // purple
  '#f97316', // coral/orange
  '#4f46e5', // indigo
  '#059669', // emerald
  '#e11d48', // rose
  '#d97706', // amber
];

export function formatHoursShort(hours) {
  if (typeof hours !== 'number' || !Number.isFinite(hours) || hours <= 0) return '';
  const totalMin = Math.round(hours * 60);
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  return `${h}h ${pad(m)}m`;
}

function shortDateLabel(iso) {
  if (!iso) return '';
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

function daysBetweenIso(a, b) {
  const d1 = new Date(`${a}T00:00:00`);
  const d2 = new Date(`${b}T00:00:00`);
  if (Number.isNaN(d1.getTime()) || Number.isNaN(d2.getTime())) return 0;
  return Math.round((d2 - d1) / 86400000);
}

/** Computes the visible display range for a project inside the calendar grid.
 *  Ongoing active projects (no end_date) span through the end of the visible month. */
function projectRangeForGrid(project, monthEndIso) {
  if (!project?.start_date) return null;
  const start = String(project.start_date).slice(0, 10);
  const status = String(project.status || 'Active').toLowerCase();
  const isDone = ['completed', 'complete', 'closed', 'done'].includes(status);
  const isOngoing = Boolean(project.is_ongoing || (!project.end_date && status === 'active'));
  const end = project.end_date
    ? String(project.end_date).slice(0, 10)
    : (isOngoing ? monthEndIso : start);
  if (end < start) return null;
  const kind = isDone ? 'done' : isOngoing ? 'ongoing' : 'due';
  return { start, end, kind, isDone, isOngoing };
}

/** Greedy interval packing of project bar segments for a single 7-day week row. */
function packWeekSegments(segments) {
  const sorted = [...segments].sort((a, b) => a.startCol - b.startCol || b.span - a.span || String(a.projectId).localeCompare(String(b.projectId)));
  const laneEnds = [];
  const placed = [];
  for (const seg of sorted) {
    let lane = laneEnds.findIndex((lastCol) => seg.startCol > lastCol);
    if (lane === -1) {
      lane = laneEnds.length;
      laneEnds.push(seg.endCol);
    } else {
      laneEnds[lane] = seg.endCol;
    }
    placed.push({ ...seg, lane });
  }
  return { placed, totalLanes: laneEnds.length };
}

function updateTimelineSummaryAndLegend(grid, projects, colorById, monthStartIso, monthEndIso) {
  const root = grid.closest('.att-timeline-shell') || grid.parentElement;
  if (!root) return;

  const visibleProjects = projects.filter((p) => {
    const r = projectRangeForGrid(p, monthEndIso);
    return r && r.end >= monthStartIso && r.start <= monthEndIso;
  });
  const doneCount = visibleProjects.filter((p) => projectRangeForGrid(p, monthEndIso)?.isDone).length;
  const activeCount = visibleProjects.length - doneCount;

  const kpiVal = root.querySelector('#att-kpi-tasks-value');
  const kpiSub = root.querySelector('#att-kpi-tasks-sub');
  if (kpiVal) kpiVal.textContent = `${visibleProjects.length} Project${visibleProjects.length === 1 ? '' : 's'}`;
  if (kpiSub) kpiSub.textContent = visibleProjects.length ? `${activeCount} Active${doneCount ? ` · ${doneCount} Done` : ''}` : 'No dated projects';

  const legendList = root.querySelector('.att-task-legend-list');
  if (!legendList) return;
  if (!visibleProjects.length) {
    legendList.innerHTML = '<span class="att-legend-empty">No projects with start/end dates in this month.</span>';
    return;
  }
  const shown = visibleProjects.slice(0, 6);
  const rest = visibleProjects.length - shown.length;
  legendList.innerHTML =
    shown
      .map((p) => {
        const r = projectRangeForGrid(p, monthEndIso);
        const color = colorById.get(p.item_key || p.project_id) || TASK_BAR_PALETTE[0];
        const label = p.version_name
          ? `${p.project_name || p.project_id} · ${p.version_name}`
          : (p.name ? `${p.project_id}: ${p.name}` : p.project_id);
        const suffix = r?.isOngoing
          ? `Started ${shortDateLabel(r.start)} · Ongoing`
          : `${shortDateLabel(r.start)} → ${shortDateLabel(r.end)}`;
        return `<span class="att-task-legend-item" title="${esc(`${label} (${suffix})`)}">
          <span class="att-task-swatch" style="background:${color}"></span>
          <span class="att-task-legend-text">${esc(label)}</span>
          <span class="att-task-legend-date">(${esc(suffix)})</span>
        </span>`;
      })
      .join('') + (rest > 0 ? `<span class="att-legend-empty">+${rest} more item${rest === 1 ? '' : 's'}</span>` : '');
}

function renderWeekBars(grid, projects, colorById, attendance, holidaysByIso, monthEndIso) {
  const weekRows = grid.querySelectorAll('.att-week-row');
  weekRows.forEach((row) => {
    const barLayer = row.querySelector('.att-week-bars');
    if (!barLayer) return;
    barLayer.innerHTML = '';

    const cells = Array.from(row.querySelectorAll('.calendar-day'));
    const weekDates = cells.map((c) => c.dataset.iso || '');
    const firstIso = weekDates.find(Boolean);
    const lastIso = [...weekDates].reverse().find(Boolean);
    if (!firstIso || !lastIso) return;

    const segments = [];
    for (const proj of projects) {
      const r = projectRangeForGrid(proj, monthEndIso);
      if (!r || r.end < firstIso || r.start > lastIso) continue;
      // Split into contiguous working-day runs so bars skip DO weekends, full-day leaves, and holidays
      const workingIdxs = [];
      for (let i = 0; i < cells.length; i++) {
        const iso = weekDates[i];
        if (!iso || iso < r.start || iso > r.end) continue;
        const cl = cells[i].classList;
        if (cl.contains('day-off') || cl.contains('day-leave') || cl.contains('has-holiday')) continue;
        workingIdxs.push(i);
      }
      if (!workingIdxs.length) continue;

      const runs = [];
      let runStart = workingIdxs[0];
      let runEnd = workingIdxs[0];
      for (let k = 1; k < workingIdxs.length; k++) {
        if (workingIdxs[k] === runEnd + 1) {
          runEnd = workingIdxs[k];
        } else {
          runs.push([runStart, runEnd]);
          runStart = workingIdxs[k];
          runEnd = workingIdxs[k];
        }
      }
      runs.push([runStart, runEnd]);

      for (const [startIdx, endIdx] of runs) {
        const startCol = startIdx + 1;
        const endCol = endIdx + 1;
        segments.push({
          projectId: proj.item_key || proj.project_id,
          project: proj,
          kind: r.kind,
          isDone: r.isDone,
          isOngoing: r.isOngoing,
          fullStart: r.start,
          fullEnd: proj.end_date ? String(proj.end_date).slice(0, 10) : '',
          continuesLeft: r.start < weekDates[startIdx],
          continuesRight: r.end > weekDates[endIdx],
          startCol,
          endCol,
          span: endCol - startCol + 1,
          color: colorById.get(proj.item_key || proj.project_id) || TASK_BAR_PALETTE[0],
          anchorIso: weekDates[startIdx],
          anchorDay: Number(cells[startIdx]?.dataset?.day || 0),
        });
      }
    }

    if (!segments.length) return;
    const { placed, totalLanes } = packWeekSegments(segments);
    const visible = placed.filter((s) => s.lane < MAX_LANES);
    const hidden = placed.filter((s) => s.lane >= MAX_LANES);

    const lanesShown = Math.min(totalLanes, MAX_LANES) + (hidden.length ? 1 : 0);
    row.style.setProperty('--att-week-lanes', String(lanesShown));

    visible.forEach((seg) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      const dateRange = seg.fullEnd
        ? `${shortDateLabel(seg.fullStart)} → ${shortDateLabel(seg.fullEnd)}`
        : `Started ${shortDateLabel(seg.fullStart)} · Ongoing`;
      const title = `${seg.project.project_id} · ${seg.project.name} (${seg.project.status} · ${dateRange})`;
      const endBadge = seg.isDone && !seg.continuesRight
        ? '<i class="fa-solid fa-circle-check att-bar-end-icon" aria-hidden="true"></i>'
        : '';
      const suffix = seg.fullEnd ? ` (${shortDateLabel(seg.fullStart)}–${shortDateLabel(seg.fullEnd)})` : ' (Ongoing)';
      const labelText = seg.span >= 3
        ? `${seg.project.name}${suffix}`
        : seg.span === 2
          ? `${seg.project.name}`
          : `${seg.project.version_name || seg.project.project_id}`;

      btn.className = `att-task-bar is-${seg.kind}${seg.continuesLeft ? ' cont-left' : ''}${seg.continuesRight ? ' cont-right' : ''}`;
      btn.style.gridColumn = `${seg.startCol} / span ${seg.span}`;
      btn.style.gridRow = String(seg.lane + 1);
      btn.style.setProperty('--task-bar-color', seg.color);
      btn.title = title;
      btn.innerHTML = `<span class="att-bar-label">${esc(labelText)}</span>${endBadge}`;
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const dayProjects = projects.filter((p) => {
          const pr = projectRangeForGrid(p, monthEndIso);
          return pr && pr.start <= seg.anchorIso && pr.end >= seg.anchorIso;
        });
        openDayPanel({
          iso: seg.anchorIso,
          dayData: attendance[seg.anchorDay],
          holiday: holidaysByIso.get(seg.anchorIso),
          projects: dayProjects,
          colorById,
          loading: false,
          error: '',
        });
      });
      barLayer.appendChild(btn);
    });

    if (hidden.length) {
      const more = document.createElement('button');
      more.type = 'button';
      more.className = 'att-week-more';
      const firstHidden = hidden[0];
      more.style.gridColumn = `${firstHidden.startCol} / span 1`;
      more.style.gridRow = String(MAX_LANES + 1);
      more.textContent = `+${hidden.length} more`;
      more.title = `${hidden.length} more project${hidden.length === 1 ? '' : 's'} this week — click to view`;
      more.addEventListener('click', (e) => {
        e.stopPropagation();
        const dayProjects = projects.filter((p) => {
          const pr = projectRangeForGrid(p, monthEndIso);
          return pr && pr.start <= firstHidden.anchorIso && pr.end >= firstHidden.anchorIso;
        });
        openDayPanel({
          iso: firstHidden.anchorIso,
          dayData: attendance[firstHidden.anchorDay],
          holiday: holidaysByIso.get(firstHidden.anchorIso),
          projects: dayProjects,
          colorById,
          loading: false,
          error: '',
        });
      });
      barLayer.appendChild(more);
    }
  });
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

function panelProjectList(projects, colorById) {
  if (!projects.length) return '<p class="cal-panel-empty">No projects active on this date.</p>';
  return `
    <section class="cal-panel-group">
      <h5><i class="fa-solid fa-diagram-project" style="color:var(--cal-bar)"></i>Projects <small>${projects.length}</small></h5>
      <ul>${projects
        .map((p) => {
          const color = colorById?.get(p.item_key || p.project_id) || TASK_BAR_PALETTE[0];
          const route = p.category === 'internal' ? '#/time-internal-works' : '#/time-projects';
          const href = `${route}?id=${encodeURIComponent(p.project_id)}`;
          const dates = p.end_date
            ? `${shortDateLabel(p.start_date)} → ${shortDateLabel(p.end_date)}`
            : `Started ${shortDateLabel(p.start_date)} · Ongoing`;
          const metaId = p.version_id ? `${p.project_id} · ${p.version_id}` : p.project_id;
          return `<li><a href="${href}" title="${esc(p.name || p.project_id)}"><span class="cal-panel-task"><span class="att-task-swatch" style="background:${color};display:inline-block;margin-right:6px;vertical-align:middle"></span>${esc(p.name || p.project_id)}</span><span class="cal-panel-meta">${esc(metaId)} · ${esc(dates)}${p.status ? ` · ${esc(p.status)}` : ''}</span></a></li>`;
        })
        .join('')}</ul>
    </section>`;
}

function openDayPanel({ iso, dayData, holiday, projects = [], colorById = new Map(), loading, error }) {
  document.getElementById('cal-day-panel')?.remove();
  const d = new Date(`${iso}T00:00:00`);
  const pill = attendancePillCode(dayData);
  const hours = typeof dayData?.duration === 'number' && Number.isFinite(dayData.duration) ? `${Math.floor(dayData.duration)}h ${pad(Math.round((dayData.duration % 1) * 60))}m` : '--';
  const projectBody = loading
    ? '<p class="cal-panel-empty">Loading projects…</p>'
    : error
      ? `<p class="cal-panel-empty">${esc(error)}</p>`
      : panelProjectList(projects, colorById);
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
    <div class="cal-panel-tasks">${projectBody}</div>`;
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
 * Paints project timeline bars on a rendered .my-attendance-grid and makes each date open the side panel.
 * holidaysByIso: Map(iso -> {row, tint}); attendance: the month map keyed by day number.
 */
export async function decorateAttendanceCalendar({ grid, employeeId, year, month, attendance = {}, holidaysByIso = new Map() }) {
  if (!grid) return;
  let projects = [];
  let loaded = false;
  let error = '';
  const monthStartIso = isoOf(year, month, 1);
  const monthEndIso = isoOf(year, month, new Date(year, month + 1, 0).getDate());
  const colorById = new Map();

  grid.querySelectorAll('.calendar-day[data-iso]').forEach((cell) => {
    cell.setAttribute('tabindex', '0');
    cell.setAttribute('role', 'button');
    const open = () => {
      const iso = cell.dataset.iso;
      const dayProjects = projects.filter((p) => {
        const r = projectRangeForGrid(p, monthEndIso);
        return r && r.start <= iso && r.end >= iso;
      });
      openDayPanel({
        iso,
        dayData: attendance[Number(cell.dataset.day)],
        holiday: holidaysByIso.get(iso),
        projects: dayProjects,
        colorById,
        loading: !loaded && !error,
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

  setTaskStatus(grid, '');
  try {
    const res = await fetchProjectCalendar(employeeId, year, month);
    projects = res.projects || [];
    loaded = true;
  } catch (err) {
    error = err.message || 'Projects could not be loaded.';
    console.warn('[attendance-calendar] project timelines unavailable:', err);
    if (grid.isConnected) setTaskStatus(grid, `Project timelines unavailable: ${error}`, true);
    return;
  }
  if (!grid.isConnected) return;

  let colorIdx = 0;
  projects.forEach((p) => {
    const key = p.item_key || p.project_id;
    if (!colorById.has(key)) {
      colorById.set(key, TASK_BAR_PALETTE[colorIdx % TASK_BAR_PALETTE.length]);
      colorIdx++;
    }
  });

  updateTimelineSummaryAndLegend(grid, projects, colorById, monthStartIso, monthEndIso);
  renderWeekBars(grid, projects, colorById, attendance, holidaysByIso, monthEndIso);
  if (!projects.length) setTaskStatus(grid, 'No projects assigned to you with start/end dates in this month.');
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
