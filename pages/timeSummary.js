// timeSummary.js - Time Tracker > Time Summary: how much time went into tasks and how much into meetings (22 plan, C).
import { getPageContentHTML } from "../utils.js";
import { state } from "../state.js";
import { isSuperAdminUser } from "../utils/accessControl.js";
import { api } from "../features/bulkAssign.js";
import { escapeHtml as esc } from "../features/projectsVtab.js";
import { clock12, dayTitle } from "../features/dailyMeetings.js";
import { hoursText, rejectedNote, splitBar, splitOf } from "../features/timeSplit.js";

const RANGES = [["today", "Today"], ["week", "This Week"], ["month", "This Month"]];
let range = "week";
let person = "";
let personFor = ""; // whose choice this is, so another sign-in doesn't inherit it

export async function renderTimeSummaryPage() {
  const me = String(state.user?.id || "").trim().toUpperCase();
  if (personFor !== me) { personFor = me; person = isSuperAdminUser() ? "ALL" : me; }
  document.getElementById("app-content").innerHTML = getPageContentHTML("Time Summary", `
    <div class="v12 tsp tsm" id="tsm">
      <div class="tsm-filters">
        <div class="tsm-ranges" role="group" aria-label="Period">${RANGES.map(([v, l]) => `<button type="button" data-range="${v}" aria-pressed="${v === range}">${l}</button>`).join("")}</div>
        <span id="tsm-person"></span>
        <span class="tsm-period" id="tsm-period"></span>
      </div>
      <div id="tsm-body" aria-live="polite"><div class="v-empty">Loading…</div></div>
    </div>`);
  const root = document.getElementById("tsm");
  const body = document.getElementById("tsm-body");
  let seq = 0;

  const load = async () => {
    const mine = ++seq;
    body.classList.add("tsm-loading");
    try {
      const res = await api(`/time-summary?range=${range}&employee_id=${encodeURIComponent(person)}`);
      if (mine !== seq || !body.isConnected) return;
      people(res);
      document.getElementById("tsm-period").textContent = res.range.from === res.range.to ? dayTitle(res.range.from) : `${dayTitle(res.range.from)} to ${dayTitle(res.range.to)}`;
      body.innerHTML = markup(res);
    } catch (err) {
      if (mine !== seq || !body.isConnected) return;
      body.innerHTML = `<div class="tsm-card"><p style="margin:0 0 12px">${esc(err.code === "NEEDS_019" ? "Needs the 019 database update. Please ask your admin." : err.message)}</p><button type="button" class="btn btn-secondary" data-retry>Try again</button></div>`;
    } finally {
      if (mine === seq) body.classList.remove("tsm-loading");
    }
  };

  function people(res) {
    const host = document.getElementById("tsm-person");
    if (host.firstChild || !res.can_see_others) return;
    host.innerHTML = `<label class="v-row">Person <select id="tsm-who"><option value="ALL">Everyone</option>${res.people.map((p) => `<option value="${esc(p.employee_id)}">${esc(p.name)}${p.employee_id === me ? " (you)" : ""}</option>`).join("")}</select></label>`;
    const select = document.getElementById("tsm-who");
    select.value = person;
    select.onchange = () => { person = select.value; load(); };
  }

  root.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.retry !== undefined) load();
    if (!b.dataset.range || b.dataset.range === range) return;
    range = b.dataset.range;
    root.querySelectorAll("[data-range]").forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.range === range)));
    load();
  });
  await load();
}

function table(title, first, rows, empty) {
  return `<section class="tsm-card"><h4>${title}</h4>${rows.length ? `<div class="tsm-scroll"><table>
    <thead><tr><th scope="col">${first}</th><th scope="col">Tasks</th><th scope="col">Meetings</th><th scope="col">Total</th></tr></thead>
    <tbody>${rows.map(({ label, s }) => `<tr><td>${esc(label)}${splitBar(s)}</td><td>${hoursText(s.tasks)}</td><td>${hoursText(s.meetings)}</td><td><b>${hoursText(s.total)}</b></td></tr>`).join("")}</tbody></table></div>`
    : `<div class="v-empty">${empty}</div>`}</section>`;
}

const rowOf = (label, r) => {
  const total = r.task_seconds + r.meeting_seconds;
  const pct = total ? Math.round((r.task_seconds / total) * 100) : 0;
  return { label, s: splitOf({ total_seconds: total, task_seconds: r.task_seconds, task_pct: pct, meeting_pct: total ? 100 - pct : 0 }) };
};

function markup(res) {
  const s = splitOf(res.totals);
  const kpi = (label, value) => `<div class="tsm-card"><p>${label}</p><strong>${value}</strong></div>`;
  const days = res.by_day.map((d) => rowOf(dayTitle(d.date), d)).filter((r) => r.s.total);
  const persons = res.by_person.map((p) => rowOf(p.name || p.employee_id, p));
  const slots = res.meeting_slots.filter((m) => m.entries_count);
  return `
    <div class="tsm-kpis">${kpi("Total", hoursText(s.total))}${kpi(`Tasks (${s.taskPct}%)`, hoursText(s.tasks))}${kpi(`Meetings (${s.meetingPct}%)`, hoursText(s.meetings))}</div>
    <div class="tsm-card tsm-split">${s.total ? `${splitBar(s)}<div class="tsm-key"><span><i class="is-tasks"></i>Tasks</span><span><i class="is-meetings"></i>Meetings</span></div>` : '<div class="v-empty">No time logged in this period.</div>'}${rejectedNote(res.rejected_seconds)}
      <p class="tsp-note">A timer that is still running is added when it stops.</p></div>
    <div class="tsm-cols">${table("By day", "Day", days, "No time logged.")}${table("By person", "Person", persons, "No time logged.")}</div>
    <section class="tsm-card"><h4>Average meeting length (per person)</h4>
      ${slots.length ? `<div class="tsm-slots">${slots.map((m) => `<div><span>${esc(m.name)}${m.start_time ? ` · ${clock12(m.start_time)}` : ""}</span><strong>${Math.round(m.avg_minutes * 10) / 10} min</strong><span>${m.entries_count} ${m.entries_count === 1 ? "entry" : "entries"}</span></div>`).join("")}</div>` : '<div class="v-empty">No meetings in this period.</div>'}</section>`;
}
