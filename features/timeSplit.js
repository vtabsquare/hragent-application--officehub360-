// timeSplit.js - tasks vs. meetings (22 plan, feature C): the stacked bar, and the weekly line in My Timesheet.
import { isEnabled } from "./featureFlags.js";
import { api } from "./bulkAssign.js";
import { escapeHtml as esc } from "./projectsVtab.js";
import "./timeSplit.css";

// whole minutes, cut off like My Timesheet's own "Total logged", so both always show the same total
export const minutes = (seconds) => Math.floor(Number(seconds || 0) / 60);
export const hoursText = (mins) => `${Math.floor(mins / 60)}h ${String(mins % 60).padStart(2, "0")}m`;

/** The three figures as minutes that always add up: meetings are what is left of the rounded total. */
export function splitOf(t) {
  const total = minutes(t.total_seconds);
  const tasks = Math.min(total, minutes(t.task_seconds));
  return { total, tasks, meetings: total - tasks, taskPct: t.task_pct, meetingPct: t.meeting_pct };
}

export function splitBar({ total, tasks, meetings, taskPct, meetingPct }) {
  if (!total) return '<div class="tsp-bar is-empty" role="img" aria-label="No time logged"></div>';
  const part = (cls, name, mins, pct) => (mins ? `<span class="${cls}" style="flex-grow:${mins}" title="${name}: ${hoursText(mins)} (${pct}%)"></span>` : "");
  return `<div class="tsp-bar" role="img" aria-label="Tasks ${taskPct}%, meetings ${meetingPct}%">${part("is-tasks", "Tasks", tasks, taskPct)}${part("is-meetings", "Meetings", meetings, meetingPct)}</div>`;
}

export const rejectedNote = (seconds) => (seconds ? `<p class="tsp-note">${hoursText(minutes(seconds))} of rejected time is not counted.</p>` : "");

// the page draws itself again after every change; keep the last answer on screen until the new one is here
const last = new Map();

export async function mountWeekStrip(host, { employeeId, weekStart }) {
  if (!host || !employeeId || !isEnabled("TIME_SUMMARY")) return;
  const key = `${employeeId}|${weekStart}`;
  const show = (html) => { if (host.isConnected) host.innerHTML = `<div class="v12 tsp">${html}</div>`; };
  show(last.get(key) || '<span class="tsp-note">Adding up this week…</span>');
  let html;
  try {
    const res = await api(`/time-summary?range=week&date=${weekStart}&employee_id=${encodeURIComponent(employeeId)}`);
    const s = splitOf(res.totals);
    html = s.total ? `<div class="tsp-line">
        <span>Total: <b>${hoursText(s.total)}</b></span>
        <span><i class="is-tasks"></i>Tasks: <b>${hoursText(s.tasks)}</b> (${s.taskPct}%)</span>
        <span><i class="is-meetings"></i>Meetings: <b>${hoursText(s.meetings)}</b> (${s.meetingPct}%)</span>
      </div>${splitBar(s)}${rejectedNote(res.rejected_seconds)}`
      : `<span>No time logged this week</span>${rejectedNote(res.rejected_seconds)}`;
    last.set(key, html);
  } catch (err) {
    html = `<span class="tsp-note">Tasks and meetings: ${esc(err.code === "NEEDS_019" ? "Needs the 019 database update. Please ask your admin." : err.message)}</span>`;
  }
  show(html);
}
