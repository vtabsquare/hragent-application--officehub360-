// dailyChecklists.js - day-to-day checklists inside an Internal Works category (22 plan, B2).
// Tick or untick today's items; earlier days can only be looked at. No due date, no timer, never in My Tasks.
import { renderModal, closeModal } from "../components/modal.js";
import { showToast } from "../components/toast.js";
import { isEnabled } from "./featureFlags.js";
import { api, activePeople } from "./bulkAssign.js";
import { escapeHtml as esc } from "./projectsVtab.js";
import { audience, clock12, daysText, dayTitle, pickedDays, shiftDay, weekdayBoxes } from "./dailyMeetings.js";
import "./dailyChecklists.css";

const problemText = (err) => (err?.code === "NEEDS_019" ? "Needs the 019 database update. Please ask your admin." : err?.message || "The checklist couldn’t be loaded.");

export function mountChecklist(host, { projectId }) {
  if (!host || !isEnabled("DAILY_CHECKLISTS")) return;
  let data = null, team = null, date = "", error = "", seq = 0;
  const saving = new Set();
  const query = (extra = "") => `/checklists?project_id=${encodeURIComponent(projectId)}${date ? `&date=${date}` : ""}${extra}`;

  const draw = () => {
    if (!host.isConnected) return;
    if (!data) {
      host.innerHTML = `<section class="v12 dm">${error ? `<p class="dm-note">Checklist: ${esc(error)}</p>` : '<div class="v-empty">Loading the checklist…</div>'}</section>`;
      return;
    }
    const today = data.date === data.today;
    const done = data.items.filter((i) => i.done).length;
    const focus = host.contains(document.activeElement) ? document.activeElement.dataset.key : "";
    const mine = data.items.length ? data.items.map((i) => `
      <div class="dc-item ${i.done ? "is-done" : ""} ${today ? "" : "is-fixed"}"><label>
        <input type="checkbox" data-key="i${esc(i.id)}" data-item="${esc(i.id)}" ${i.done ? "checked" : ""} ${today && data.tracked && !saving.has(String(i.id)) ? "" : "disabled"} />
        <span>${esc(i.title)}</span></label>${i.done && i.completed_at ? `<small>${new Date(i.completed_at).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" })}</small>` : ""}</div>`).join("")
      : `<div class="v-empty">${today ? (data.can_manage ? "Nothing on this checklist for you today. Use Manage items to add some." : "Nothing on this checklist for you today.") : "Nothing was on your checklist on this day."}</div>`;
    const teamHtml = team && (team.length ? team.map((i) => `
      <div class="dc-team"><strong>${esc(i.title)} <span class="v-pill">${i.done.length} of ${i.total} done</span></strong>
        ${i.done.length ? `<p>Done: ${esc(i.done.join(", "))}</p>` : ""}${i.open.length ? `<p>Open: ${esc(i.open.join(", "))}</p>` : ""}</div>`).join("") : '<div class="v-empty">Nothing on the checklist for this day.</div>');
    host.innerHTML = `<section class="v12 dm" aria-label="Checklist">
      <header class="dm-head">
        <h3><i class="fa-solid fa-list-check"></i> ${today ? "Today’s checklist" : `Checklist on ${dayTitle(data.date)}`} ${data.items.length && !team ? `<span class="dc-count">${done} of ${data.items.length} done</span>` : ""}</h3>
        <span class="dm-tools">
          <button type="button" class="dm-btn" data-day="-1" data-key="prev"><i class="fa-solid fa-chevron-left"></i> Previous day</button>
          ${today ? "" : '<button type="button" class="dm-btn" data-day="1" data-key="next">Next day <i class="fa-solid fa-chevron-right"></i></button><button type="button" class="dm-btn" data-day="0" data-key="today">Today</button>'}
          ${data.can_manage ? `<button type="button" class="dm-btn" data-team data-key="team"><i class="fa-solid fa-users"></i> ${team ? "My items" : "Team status"}</button><button type="button" class="dm-btn" data-manage data-key="manage"><i class="fa-solid fa-gear"></i> Manage items</button>` : ""}
        </span>
      </header>
      ${error ? `<p class="dm-note">${esc(error)}</p>` : ""}
      ${team ? teamHtml : mine}
    </section>`;
    if (focus) host.querySelector(`[data-key="${CSS.escape(focus)}"]`)?.focus();
  };

  const load = async (withTeam = !!team) => {
    const mine = ++seq;
    try {
      const [own, others] = await Promise.all([api(query()), withTeam ? api(query("&team=1")) : null]);
      if (mine !== seq) return;
      data = own;
      team = others?.items || null;
      error = "";
    } catch (err) {
      if (mine !== seq) return;
      error = problemText(err);
      if (data) date = data.date === data.today ? "" : data.date; // stay on the day that is shown
    }
    draw();
  };

  host.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b || !data) return;
    if (b.dataset.day !== undefined) {
      const next = b.dataset.day === "0" ? data.today : shiftDay(data.date, Number(b.dataset.day));
      date = next >= data.today ? "" : next;
      load();
    } else if (b.dataset.team !== undefined) load(!team);
    else if (b.dataset.manage !== undefined) openManageItems({ projectId, onDone: () => load() });
  };
  host.onchange = async (e) => {
    const id = e.target.dataset?.item;
    const item = id && data?.items.find((i) => String(i.id) === id);
    if (!item) return;
    const was = { done: item.done, completed_at: item.completed_at };
    Object.assign(item, { done: e.target.checked, completed_at: null });
    saving.add(id);
    draw();
    try {
      await api(`/checklists/${id}/toggle`, { done: item.done });
    } catch (err) {
      Object.assign(item, was);
      showToast(esc(problemText(err)), "error");
    } finally {
      saving.delete(id);
      draw();
    }
    if (!saving.size) load(); // also picks up a new day after midnight
  };
  draw();
  load();
}

async function openManageItems({ projectId, onDone }) {
  let items = [], people = [];
  const $ = (id) => document.getElementById(id);
  const open = (title, body, buttons) => renderModal(title, `<div class="v12" id="dc-modal">${body}<div class="v-error" id="dc-error" role="alert" hidden></div></div>`, buttons, "large", "", null, { closeOnOutside: false });
  const fail = (err) => { const box = $("dc-error"); if (box) { box.textContent = problemText(err); box.hidden = false; } };
  const load = async () => { items = (await api(`/checklists?project_id=${encodeURIComponent(projectId)}&manage=1`)).items; };

  const list = () => {
    open("Manage checklist items", `
      <p class="v-sub">Every item starts unticked each day. Pausing an item keeps its history.</p>
      <div class="v-list dm-manage">${items.length ? items.map((i) => `
        <div class="v-item is-static">
          <span class="v-item-main"><strong>${esc(i.title)}</strong><span>${daysText(i.weekdays || [])} · reminder at ${clock12(i.reminder_time)} · ${i.assignees?.length ? `${i.assignees.length} ${i.assignees.length === 1 ? "person" : "people"}` : "everyone"}</span></span>
          ${i.is_active ? "" : '<span class="v-pill">Paused</span>'}
          <button type="button" class="dm-btn" data-edit="${esc(i.id)}">Edit</button>
          <button type="button" class="dm-btn" data-active="${esc(i.id)}">${i.is_active ? "Pause" : "Resume"}</button>
        </div>`).join("") : '<div class="v-empty">No items yet. Add the first one.</div>'}</div>`,
    [{ id: "dc-close", text: "Close", className: "btn-secondary" }, { id: "dc-add", text: "Add item", className: "btn-primary" }]);
    $("dc-close").onclick = closeModal;
    $("dc-add").onclick = () => form(null);
    $("dc-modal").onclick = async (e) => {
      const b = e.target.closest("button");
      const item = b && items.find((x) => String(x.id) === (b.dataset.edit || b.dataset.active));
      if (!item) return;
      if (b.dataset.edit) { form(item); return; }
      b.disabled = true;
      try {
        await api(`/checklists/${item.id}`, { is_active: !item.is_active }, "PATCH");
        await load();
        onDone();
        if ($("dc-modal")) list();
      } catch (err) { b.disabled = false; fail(err); }
    };
  };

  const form = (item) => {
    const v = item || { title: "", weekdays: [1, 2, 3, 4, 5, 6], skip_holidays: true, reminder_time: "17:30", assignees: [] };
    open(item ? "Edit checklist item" : "Add checklist item", `
      <div class="dm-form"><label class="wide">What needs doing <input type="text" id="dc-title" maxlength="250" value="${esc(v.title)}" placeholder="Update the daily status sheet" /></label>
        <label>Reminder time <input type="time" id="dc-time" value="${esc(String(v.reminder_time || "17:30").slice(0, 5))}" /></label></div>
      <h4>Days</h4><div class="v-row">${weekdayBoxes(v.weekdays || [])}</div>
      <div class="v-row dm-gap"><label><input type="checkbox" id="dc-skip" ${v.skip_holidays ? "checked" : ""} /> Skip company holidays</label></div>
      <h4>Who does this</h4><div id="dc-who"></div>`,
    [{ id: "dc-back", text: "Back", className: "btn-secondary" }, { id: "dc-save", text: "Save", className: "btn-primary" }]);
    const who = audience($("dc-who"), v.assignees || [], people);
    $("dc-back").onclick = list;
    $("dc-save").onclick = async () => {
      const save = $("dc-save");
      save.disabled = true;
      try {
        const body = { title: $("dc-title").value.trim(), reminder_time: $("dc-time").value, weekdays: pickedDays($("dc-modal")), skip_holidays: $("dc-skip").checked, assignees: who() };
        if (!body.title) throw new Error("Enter what needs doing.");
        if (!body.weekdays.length) throw new Error("Choose at least one day of the week.");
        await api(item ? `/checklists/${item.id}` : "/checklists", item ? body : { ...body, project_id: projectId }, item ? "PATCH" : "POST");
        await load();
        onDone();
        if ($("dc-modal")) list();
      } catch (err) {
        save.disabled = false;
        fail(err);
      }
    };
  };

  open("Manage checklist items", '<div class="v-empty">Loading…</div>', [{ id: "dc-close", text: "Close", className: "btn-secondary" }]);
  $("dc-close").onclick = closeModal;
  try {
    [, people] = await Promise.all([load(), activePeople()]);
    if ($("dc-modal")) list();
  } catch (err) { fail(err); }
}
