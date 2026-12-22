// dailyMeetings.js - daily recurring meetings (22 plan, B1): the panel on Internal Works, the small widget on
// My Tasks, and the set-up window. The server keeps the time; this file only shows it and asks for start/stop.
import { renderModal, closeModal } from "../components/modal.js";
import { showToast } from "../components/toast.js";
import { apiBase } from "../config.js";
import { state } from "../state.js";
import { isEnabled } from "./featureFlags.js";
import { api, activePeople, peoplePicker } from "./bulkAssign.js";
import { escapeHtml as esc } from "./projectsVtab.js";
import { createTaskTimer, pauseLocalTimer } from "./taskTimer.js";
import "./dailyMeetings.css";

const POLL_MS = 30000;
export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]; // the server counts Monday as 1
const empId = () => String(state.user?.id || "").trim().toUpperCase();
const pad = (n) => String(n).padStart(2, "0");
export const clock12 = (hhmm) => { const [h, m] = String(hhmm || "0:0").split(":").map(Number); return `${h % 12 || 12}:${pad(m)} ${h < 12 ? "AM" : "PM"}`; };
export const hms = (s) => `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(Math.floor(s % 60))}`;
export const minutesText = (seconds) => {
  if (seconds > 0 && seconds < 60) return "under 1 min";
  const m = Math.floor(seconds / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)}h ${m % 60}m`;
};
export const daysText = (days) => (days.length === 7 ? "Every day" : days.join() === "1,2,3,4,5" ? "Mon to Fri" : days.join() === "1,2,3,4,5,6" ? "Mon to Sat" : days.map((d) => WEEKDAYS[d - 1]).join(", "));
export const shiftDay = (iso, n) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
export const dayTitle = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", timeZone: "UTC" });

// ---------------------------------------------------------------- today's meetings, shared by every screen
let data = null;      // the last good answer for today
let problem = null;   // the last error
let fetchedAt = 0;
let skew = 0;         // server clock minus this computer's clock
let loading = null;
let changes = 0;      // goes up with every start/stop, so an older answer never overwrites a newer one
const listeners = new Set();
const tell = () => listeners.forEach((fn) => { try { fn(); } catch (err) { console.warn("[MEETINGS]", err); } });

export const serverNow = () => Date.now() + skew;
export const meetingsToday = () => data;
export const meetingsAge = () => Date.now() - fetchedAt;
export const runningMeeting = () => (isEnabled("DAILY_MEETINGS") ? data?.running || null : null);
export const meetingSeconds = (running = runningMeeting()) => (running ? Math.max(0, Math.floor((serverNow() - Date.parse(running.started_at)) / 1000)) : 0);

// the task a meeting paused, remembered until it is resumed or the day ends
const RESUME = () => `mt_resume_${empId()}`;
const localTimer = () => { try { return JSON.parse(localStorage.getItem(`tt_active_${empId()}`) || "null"); } catch { return null; } };
const remember = (task) => { try { localStorage.setItem(RESUME(), JSON.stringify({ day: data?.today, task })); } catch { /* private mode */ } };
const forget = () => { try { localStorage.removeItem(RESUME()); } catch { /* private mode */ } };
export function taskToResume() {
  if (runningMeeting()) return null;
  try {
    const saved = JSON.parse(localStorage.getItem(RESUME()) || "null");
    const timer = localTimer();
    if (!saved?.task?.task_guid || saved.day !== data?.today || (timer && !timer.paused)) return null;
    return saved.task;
  } catch {
    return null;
  }
}

/** A meeting is running, so the server has stopped and saved the task. Show it as paused here too. */
function pauseTaskFor(running, task = null) {
  const paused = pauseLocalTimer(empId(), null, Date.parse(running.started_at) - skew);
  const known = task || (paused && { task_guid: paused.task_guid, task_id: paused.task_id, task_name: paused.task_name, project_id: paused.project_id });
  if (known) remember(known);
  if (paused) window.dispatchEvent(new CustomEvent("taskTimerStopped", { detail: { employee_id: empId(), task_guid: paused.task_guid, reason: "meeting" } }));
}

export function refreshMeetings() {
  if (!isEnabled("DAILY_MEETINGS") || !empId()) return Promise.resolve(null);
  if (loading) return loading;
  const seen = changes;
  loading = (async () => {
    try {
      const fresh = await api("/meetings");
      if (seen !== changes) return data; // someone pressed Start or Stop meanwhile
      data = fresh;
      problem = null;
      skew = Date.parse(fresh.server_now) - Date.now();
      if (fresh.running) pauseTaskFor(fresh.running);
    } catch (err) {
      problem = err;
      if (err.code === "NEEDS_019") data = null;
    } finally {
      fetchedAt = Date.now();
      loading = null;
    }
    tell();
    return data;
  })();
  return loading;
}

async function change(path, body) {
  changes += 1;
  try {
    return await api(path, body || {});
  } finally {
    changes += 1;
    if (loading) await loading;
    await refreshMeetings();
  }
}

window.addEventListener("meetingChanged", () => refreshMeetings()); // sent by the server through the socket

export async function startMeeting(dayId) {
  const res = await change(`/meetings/${dayId}/start`);
  pauseTaskFor(res.running, res.paused_task);
  tell();
  return res;
}
export const extendMeeting = (sessionId, minutes) => change(`/meetings/${sessionId}/extend`, { minutes });
export const dismissExtend = (sessionId) => change(`/meetings/${sessionId}/extend`, { dismiss: true });
export const stopMeeting = (sessionId) => change(`/meetings/${sessionId}/stop`);

/** Starts the paused task again with the same timer My Tasks uses. Says whether the server recorded it. */
export async function resumeTask(task = taskToResume()) {
  if (!task) return false;
  const timer = createTaskTimer({ API: `${apiBase.replace(/\/$/, "")}/api`, empId: empId() });
  const now = timer.getActive();
  if (!(now?.task_guid === task.task_guid && !now.paused)) {
    await timer.toggleTimer({ guid: task.task_guid, task_id: task.task_id, task_name: task.task_name, project_id: task.project_id });
    await timer.syncActiveTimerFromBackend(); // clears the local timer when the server didn't start it
  }
  const running = timer.getActive();
  const ok = running?.task_guid === task.task_guid && !running.paused;
  if (ok) forget();
  await refreshMeetings();
  window.dispatchEvent(new CustomEvent("taskTimerStopped", { detail: { employee_id: empId(), reason: "resume" } })); // repaints My Tasks
  return ok;
}

/** My Tasks asks before it drops a task the server says is no longer running: was it a meeting that paused it? */
export async function pausedByMeeting() {
  if (!isEnabled("DAILY_MEETINGS")) return false;
  if (loading) await loading;
  await refreshMeetings();
  return !!runningMeeting() && !!localTimer()?.paused;
}

// ---------------------------------------------------------------- the panel
const problemText = (err) => (err?.code === "NEEDS_019" ? "Needs the 019 database update. Please ask your admin." : err?.message || "The meetings couldn’t be loaded.");

function rowHtml(m, { today, tracked }) {
  const live = today ? m.running : null;
  const state_ = live ? `<span class="dm-live"><i></i><b data-since="${esc(live.started_at)}">${hms(meetingSeconds(live))}</b> running</span>`
    : m.total_seconds ? `<span class="dm-done"><i class="fa-solid fa-check"></i> ${minutesText(m.total_seconds)}${today ? " today" : ""}</span>`
      : `<span class="v-sub">${today ? "Not started" : "No time logged"}</span>`;
  const earlier = live && m.total_seconds ? `<small>+ ${minutesText(m.total_seconds)} earlier today</small>` : "";
  const end = live?.planned_end_at ? ` · until ${new Date(live.planned_end_at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" })}` : "";
  const buttons = !today || !tracked ? "" : live ? `
      <button type="button" class="dm-btn" data-extend="5" data-session="${esc(live.session_id)}" title="Extend by 5 minutes">+5m</button>
      <button type="button" class="dm-btn" data-extend="10" data-session="${esc(live.session_id)}" title="Extend by 10 minutes">+10m</button>
      <button type="button" class="dm-btn stop" data-stop="${esc(live.session_id)}"><i class="fa-solid fa-stop"></i> Stop</button>`
    : m.is_active ? `<button type="button" class="dm-btn start" data-start="${esc(m.day_id)}" aria-label="Start ${esc(m.name)}"><i class="fa-solid fa-play"></i> Start</button>` : '<span class="v-sub">Paused</span>';
  return `<li class="dm-row ${live ? "is-live" : ""}">
    <span class="dm-time">${clock12(m.start_time)}</span>
    <span class="dm-name"><strong title="${esc(m.name)}">${esc(m.name)}</strong><small>${m.planned_minutes} min planned${end}${m.unsaved ? " · saving to your timesheet…" : ""}</small></span>
    <span class="dm-state">${state_}${earlier}</span>
    <span class="dm-actions">${buttons}</span>
  </li>`;
}

/** Shows the meetings in host. compact: the My Tasks widget. history: allow looking at earlier days.
 *  projectId: only the meetings of that Internal Works category. */
export function mountDailyMeetings(host, { compact = false, history = false, projectId = "" } = {}) {
  if (!host || !isEnabled("DAILY_MEETINGS")) return;
  let past = null; // { date, meetings } when an earlier day is shown
  let pastError = "";
  let busy = false;

  const draw = () => {
    if (!host.isConnected) return stop();
    const tracked = !!data?.tracked;
    if (!data) {
      if (!problem) host.innerHTML = compact ? "" : '<section class="v12 dm"><div class="v-empty">Loading meetings…</div></section>';
      else host.innerHTML = `<section class="v12 dm"><p class="dm-note">Daily meetings: ${esc(problemText(problem))}</p></section>`;
      return;
    }
    const date = past?.date || data.today;
    const today = date === data.today;
    const all = past ? past.meetings : data.meetings;
    const list = (all || []).filter((m) => !projectId || m.project_id === projectId);
    const resume = today && tracked ? taskToResume() : null;
    if (compact && ((!list.length && !resume) || !tracked)) { host.innerHTML = ""; return; }
    const focus = host.contains(document.activeElement) ? document.activeElement.dataset.key : "";
    // a meeting left running that isn't in this list (another category, or since yesterday) can still be stopped
    const other = today && tracked && data.running && !list.some((m) => m.running) ? data.running : null;
    host.innerHTML = `<section class="v12 dm ${compact ? "is-compact" : ""}" aria-label="Daily meetings">
      <header class="dm-head">
        <h3><i class="fa-solid fa-people-group"></i> ${today ? "Today’s meetings" : `Meetings on ${dayTitle(date)}`}</h3>
        <span class="dm-tools">
          ${history ? `<button type="button" class="dm-btn" data-day="-1" data-key="prev"><i class="fa-solid fa-chevron-left"></i> Previous day</button>` : ""}
          ${history && !today ? `<button type="button" class="dm-btn" data-day="1" data-key="next">Next day <i class="fa-solid fa-chevron-right"></i></button><button type="button" class="dm-btn" data-day="0" data-key="today">Today</button>` : ""}
          ${!compact && data.can_manage ? '<button type="button" class="dm-btn" data-manage data-key="manage"><i class="fa-solid fa-gear"></i> Manage meetings</button>' : ""}
        </span>
      </header>
      ${other ? `<div class="dm-resume"><span><b>${esc(other.name)}</b> is running: <b data-since="${esc(other.started_at)}">${hms(meetingSeconds(other))}</b></span><button type="button" class="dm-btn stop" data-stop="${esc(other.session_id)}"><i class="fa-solid fa-stop"></i> Stop</button></div>` : ""}
      ${resume ? `<div class="dm-resume"><span>Your meeting is over. Go back to your task?</span><button type="button" class="dm-btn start" data-resume><i class="fa-solid fa-play"></i> <span>Resume ${esc(resume.task_name || resume.task_id || "your task")}</span></button><button type="button" class="dm-btn" data-forget>Not now</button></div>` : ""}
      ${pastError ? `<p class="dm-note">${esc(pastError)}</p>` : ""}
      ${list.length ? `<ul class="dm-list">${list.map((m) => rowHtml(m, { today, tracked })).join("")}</ul>` : `<div class="v-empty">${today ? "No meetings today." : "No meetings on this day."}</div>`}
      ${problem && !compact ? `<p class="dm-note">This may be out of date: ${esc(problemText(problem))}</p>` : ""}
    </section>`;
    if (busy) host.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    if (focus) host.querySelector(`[data-key="${focus}"]`)?.focus();
  };

  const act = async (work) => {
    if (busy) return;
    busy = true;
    draw();
    try {
      await work();
    } catch (err) {
      showToast(esc(problemText(err)), "error");
    } finally {
      busy = false;
      draw();
    }
  };
  const showDay = (date) => act(async () => {
    pastError = "";
    if (date >= data.today) { past = null; return; }
    try {
      past = { date, meetings: (await api(`/meetings?date=${date}`)).meetings };
    } catch (err) {
      pastError = problemText(err);
    }
  });

  host.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b || !host.contains(b)) return;
    const d = b.dataset;
    if (d.start) act(async () => { await startMeeting(d.start); });
    else if (d.extend) act(async () => { await extendMeeting(d.session, Number(d.extend)); showToast(`Extended by ${d.extend} minutes.`, "success"); });
    else if (d.stop) {
      act(async () => {
        const res = await stopMeeting(d.stop);
        if (res.timesheet_saved) showToast(`Meeting stopped. ${esc(minutesText(res.seconds || 0))} added to your timesheet.`, "success");
        else if (!res.already_stopped) showToast("Meeting stopped. Your time is kept and will reach your timesheet shortly.", "info");
      });
    } else if (d.resume !== undefined) {
      act(async () => { if (!await resumeTask()) showToast("The task couldn’t be started. Please check that you are checked in, then press play on My Tasks.", "error"); });
    } else if (d.forget !== undefined) { forget(); tell(); }
    else if (d.manage !== undefined) openManageMeetings({ projectId });
    else if (d.day !== undefined) showDay(d.day === "0" ? data.today : shiftDay(past?.date || data.today, Number(d.day)));
  };

  const tick = setInterval(() => {
    if (!host.isConnected) { stop(); return; }
    host.querySelectorAll("[data-since]").forEach((el) => { el.textContent = hms(Math.max(0, (serverNow() - Date.parse(el.dataset.since)) / 1000)); });
    if (!document.hidden && !busy && meetingsAge() > POLL_MS) refreshMeetings();
  }, 1000);
  function stop() { clearInterval(tick); listeners.delete(draw); }
  if (host.dmStop) host.dmStop(); // mounted again in the same place
  host.dmStop = stop;
  listeners.add(draw);
  draw();
  if (meetingsAge() > 5000) refreshMeetings();
}

// ---------------------------------------------------------------- set-up window (managers and admins)
export const weekdayBoxes = (days) => WEEKDAYS.map((d, i) => `<label><input type="checkbox" name="dm-day" value="${i + 1}" ${days.includes(i + 1) ? "checked" : ""} /> ${d}</label>`).join("");
export const pickedDays = (root) => [...root.querySelectorAll('[name="dm-day"]:checked')].map((b) => Number(b.value));

/** "Everyone / only these people" with the shared people list. Returns a function that reads the answer. */
export function audience(host, ids, people) {
  const picked = new Set(ids);
  host.innerHTML = `<div class="v-row"><label><input type="radio" name="dm-who" value="all" ${picked.size ? "" : "checked"} /> Everyone</label>
    <label><input type="radio" name="dm-who" value="some" ${picked.size ? "checked" : ""} /> Only these people</label></div><div class="dm-people"></div>`;
  const box = host.querySelector(".dm-people");
  peoplePicker(box, { people, picked });
  const show = () => { box.hidden = host.querySelector('[name="dm-who"]:checked').value === "all"; };
  host.addEventListener("change", show);
  show();
  return () => {
    if (host.querySelector('[name="dm-who"]:checked').value === "all") return [];
    if (!picked.size) throw new Error("Choose at least one person, or choose Everyone.");
    return [...picked];
  };
}

export async function openManageMeetings({ projectId = "" } = {}) {
  let meetings = [], categories = [], people = [];
  const open = (title, body, buttons) => renderModal(title, `<div class="v12" id="dm-modal">${body}<div class="v-error" id="dm-error" role="alert" hidden></div></div>`, buttons, "large", "", null, { closeOnOutside: false });
  const $ = (id) => document.getElementById(id);
  const fail = (err) => { const box = $("dm-error"); if (box) { box.textContent = problemText(err); box.hidden = false; } };
  const load = async () => { meetings = (await api("/meetings?manage=1")).meetings; };

  const list = () => {
    const shown = meetings.filter((m) => !projectId || m.project_id === projectId);
    open("Manage meetings", `
      <p class="v-sub">Changes apply from today. Earlier days stay as they were. Pausing a meeting keeps its history.</p>
      <div class="v-list dm-manage">${shown.length ? shown.map((m) => `
        <div class="v-item is-static">
          <span class="v-item-main"><strong>${esc(m.name)}</strong><span>${clock12(m.start_time)} · ${m.planned_minutes} min · ${daysText(m.weekdays || [])} · ${m.auto_start ? "starts by itself" : "started by hand"} · ${m.attendees?.length ? `${m.attendees.length} ${m.attendees.length === 1 ? "person" : "people"}` : "everyone"}</span></span>
          ${m.is_active ? "" : '<span class="v-pill">Paused</span>'}
          <button type="button" class="dm-btn" data-edit="${esc(m.id)}">Edit</button>
          <button type="button" class="dm-btn" data-active="${esc(m.id)}">${m.is_active ? "Pause" : "Resume"}</button>
        </div>`).join("") : '<div class="v-empty">No meetings yet. Add the first one.</div>'}</div>`,
    [{ id: "dm-close", text: "Close", className: "btn-secondary" }, { id: "dm-add", text: "Add meeting", className: "btn-primary" }]);
    $("dm-close").onclick = closeModal;
    $("dm-add").onclick = () => form(null);
    $("dm-modal").onclick = async (e) => {
      const b = e.target.closest("button");
      const m = b && meetings.find((x) => String(x.id) === (b.dataset.edit || b.dataset.active));
      if (!m) return;
      if (b.dataset.edit) { form(m); return; }
      b.disabled = true;
      try {
        await api(`/meetings/${m.id}`, { is_active: !m.is_active }, "PATCH");
        await load();
        refreshMeetings();
        if ($("dm-modal")) list();
      } catch (err) { b.disabled = false; fail(err); }
    };
  };

  const form = (m) => {
    const v = m || { name: "", start_time: "11:00", planned_minutes: 30, weekdays: [1, 2, 3, 4, 5, 6], skip_holidays: true, auto_start: true, attendees: [], project_id: projectId || "INT-MEETINGS" };
    open(m ? "Edit meeting" : "Add meeting", `
      <div class="dm-form">
        <label class="wide">Name <input type="text" id="dm-name" maxlength="120" value="${esc(v.name)}" placeholder="11:00 AM meeting" /></label>
        <label>Start time <input type="time" id="dm-start" value="${esc(String(v.start_time).slice(0, 5))}" /></label>
        <label>Length (minutes) <input type="number" id="dm-length" min="5" max="480" step="5" value="${v.planned_minutes}" /></label>
        <label class="wide">Category <select id="dm-project"><option value="INT-MEETINGS">Daily Meetings (default)</option>${categories.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("")}</select></label>
      </div>
      <h4>Days</h4><div class="v-row">${weekdayBoxes(v.weekdays || [])}</div>
      <div class="v-row dm-gap"><label><input type="checkbox" id="dm-skip" ${v.skip_holidays ? "checked" : ""} /> Skip company holidays</label>
        <label><input type="checkbox" id="dm-auto" ${v.auto_start ? "checked" : ""} /> Start the timer by itself for people who are checked in</label></div>
      <h4>Who attends</h4><div id="dm-who"></div>`,
    [{ id: "dm-back", text: "Back", className: "btn-secondary" }, { id: "dm-save", text: "Save", className: "btn-primary" }]);
    $("dm-project").value = v.project_id;
    if (!$("dm-project").value) $("dm-project").value = "INT-MEETINGS";
    const who = audience($("dm-who"), v.attendees || [], people);
    $("dm-back").onclick = list;
    $("dm-save").onclick = async () => {
      const save = $("dm-save");
      save.disabled = true;
      try {
        const body = { name: $("dm-name").value.trim(), start_time: $("dm-start").value, planned_minutes: Number($("dm-length").value), weekdays: pickedDays($("dm-modal")),
          skip_holidays: $("dm-skip").checked, auto_start: $("dm-auto").checked, attendees: who(), project_id: $("dm-project").value };
        if (!body.weekdays.length) throw new Error("Choose at least one day of the week.");
        if (!body.name) throw new Error("Enter a name for the meeting.");
        await api(m ? `/meetings/${m.id}` : "/meetings", body, m ? "PATCH" : "POST");
        await load();
        refreshMeetings();
        if ($("dm-modal")) list();
      } catch (err) {
        save.disabled = false;
        fail(err);
      }
    };
  };

  open("Manage meetings", '<div class="v-empty">Loading…</div>', [{ id: "dm-close", text: "Close", className: "btn-secondary" }]);
  $("dm-close").onclick = closeModal;
  try {
    const [, projects, active] = await Promise.all([load(), api("/projects?category=internal"), activePeople()]);
    categories = (projects.projects || []).filter((p) => p.crc6f_internalmode === "recurring").map((p) => ({ id: p.crc6f_projectid, name: p.crc6f_projectname || p.crc6f_projectid }));
    people = active;
    if ($("dm-modal")) list();
  } catch (err) { fail(err); }
}
