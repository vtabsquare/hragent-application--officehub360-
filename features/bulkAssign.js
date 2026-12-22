// bulkAssign.js - add several contributors at once, and assign many tasks at once (22 plan, feature A).
// Works for Projects and for Internal Works. The server checks every person and every task again.
import { renderModal, closeModal } from "../components/modal.js";
import { showToast } from "../components/toast.js";
import { apiBase } from "../config.js";
import { listAllEmployees, isActiveEmployee } from "./employeeApi.js";
import { escapeHtml, statusBucket } from "./projectsVtab.js";
import { fetchWithTimeout, readJson } from "../utils/fetchWithTimeout.js";
import "./bulkAssign.css";

const API = `${apiBase.replace(/\/$/, "")}/api`;
const MAX_TASKS = 200; // the server's limit for one request
const $ = (id) => document.getElementById(id);
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const todayIso = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());

export async function api(path, body, method = body ? "POST" : "GET") {
  const res = await fetchWithTimeout(`${API}${path}`, body
    ? { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { method }, 60000);
  const data = await readJson(res);
  if (!res.ok || data.success === false) {
    throw Object.assign(new Error(data.error || `The request failed (${res.status}).`), { status: res.status, code: data.code });
  }
  return data;
}

/** Active employees as { id, name }, sorted by name. */
export async function activePeople() {
  const res = await listAllEmployees();
  const list = Array.isArray(res) ? res : res?.items || res?.employees || [];
  return list.filter((e) => isActiveEmployee(e)).map((e) => {
    const id = String(e.employee_id || e.id || e.employeeId || e.crc6f_employeeid || "").trim().toUpperCase();
    const name = e.name || e.fullName || e.full_name
      || `${e.first_name || e.firstName || e.crc6f_firstname || ""} ${e.last_name || e.lastName || e.crc6f_lastname || ""}`.trim();
    return { id, name: name || id };
  }).filter((p) => p.id).sort((a, b) => a.name.localeCompare(b.name));
}

const contributorsOf = async (projectId) => ((await api(`/projects/${encodeURIComponent(projectId)}/contributors`)).contributors || [])
  .map((c) => ({ id: String(c.employee_id || c.employeeId || "").trim().toUpperCase(), name: c.employee_name || c.employeeName || c.employee_id || "" }))
  .filter((p) => p.id);

const matches = (text, query) => text.toLowerCase().includes(query.trim().toLowerCase());

function showError(message) {
  const box = $("v-error");
  if (box) {
    box.textContent = message;
    box.hidden = !message;
  }
}

/** A searchable list of people with tick boxes. picked is a Set of IDs that this keeps up to date. */
export function peoplePicker(host, { people, picked, locked = new Set(), lockedLabel = "Added", onChange = () => {} }) {
  host.innerHTML = `<input type="search" class="v-find" placeholder="Search people" aria-label="Search people" style="width:100%" /><div class="v-list v-people"></div>`;
  const list = host.querySelector(".v-list");
  const draw = () => {
    const query = host.querySelector(".v-find").value;
    const shown = people.filter((p) => matches(`${p.name} ${p.id}`, query));
    list.innerHTML = shown.length ? shown.map((p) => `
      <label class="v-item ${locked.has(p.id) ? "is-off" : ""}">
        <input type="checkbox" value="${escapeHtml(p.id)}" ${locked.has(p.id) ? "disabled checked" : picked.has(p.id) ? "checked" : ""} />
        <span class="v-item-main"><strong>${escapeHtml(p.name)}</strong><span>${escapeHtml(p.id)}</span></span>
        ${locked.has(p.id) ? `<span class="v-pill">${escapeHtml(lockedLabel)}</span>` : ""}
      </label>`).join("") : '<div class="v-empty">Nobody matches.</div>';
  };
  host.querySelector(".v-find").addEventListener("input", draw);
  list.addEventListener("change", (e) => {
    if (e.target.checked) picked.add(e.target.value);
    else picked.delete(e.target.value);
    onChange();
  });
  draw();
}

// ---------------------------------------------------------------- add contributors
export async function openBulkAdd({ projectId, projectName = "", internal = false, onDone = () => {} }) {
  renderModal("Add contributors", '<div class="v12" id="v-body"><div class="v-empty">Loading…</div></div>', [
    { id: "v-cancel", text: "Cancel", className: "btn-secondary" }, { id: "v-save", text: "Add", className: "btn-primary" },
  ], "large", "", null, { closeOnOutside: false });
  $("v-cancel").onclick = closeModal;
  const save = $("v-save");
  save.disabled = true;
  let people, already;
  try {
    [people, already] = await Promise.all([activePeople(), contributorsOf(projectId)]);
  } catch (err) {
    if ($("v-body")) $("v-body").innerHTML = `<div class="v-error">${escapeHtml(err.message)}</div>`;
    return;
  }
  if (!$("v-body")) return; // closed while it loaded
  const picked = new Set();
  $("v-body").innerHTML = `
    <h4>People for ${escapeHtml(projectName || projectId)}</h4>
    <div id="v-people"></div>
    <h4>For everyone you add</h4>
    <div class="v-row">
      <label>Billing type <select id="v-billing"><option>Billable</option><option ${internal ? "selected" : ""}>Non-billable</option></select></label>
      <label>Assigned date <input type="date" id="v-date" value="${todayIso()}" /></label>
    </div>
    <div class="v-error" id="v-error" role="alert" hidden></div>`;
  const count = () => {
    save.disabled = !picked.size;
    save.textContent = picked.size ? `Add ${plural(picked.size, "person", "people")}` : "Add";
  };
  peoplePicker($("v-people"), { people, picked, locked: new Set(already.map((c) => c.id)), onChange: count });
  count();
  save.onclick = async () => {
    save.disabled = true;
    save.textContent = "Adding…";
    showError("");
    try {
      const out = await api(`/projects/${encodeURIComponent(projectId)}/contributors/bulk`, {
        employees: [...picked], billingType: $("v-billing").value, assignedDate: $("v-date").value || todayIso(),
      });
      const added = out.added.map((a) => a.employee_id);
      showToast([`${plural(added.length, "contributor")} added`, out.skipped.length && `${out.skipped.length} already there`,
        out.errors.length && `${out.errors.length} not added`].filter(Boolean).join(", ") + ".", out.errors.length ? "warning" : "success");
      onDone();
      showAddResult(out, added, { projectId, projectName, internal, onDone });
    } catch (err) {
      showError(err.message);
      count();
    }
  };
}

function showAddResult(out, added, context) {
  const names = new Map(out.added.map((a) => [a.employee_id, a.name]));
  const line = (r) => `<li><strong>${escapeHtml(names.get(r.employee_id) || r.employee_id)}</strong> · ${escapeHtml(r.reason || "Added")}</li>`;
  renderModal("Contributors added", `<div class="v12"><ul class="v-result">${[...out.added, ...out.skipped, ...out.errors].map(line).join("")}</ul></div>`, [
    { id: "v-close", text: "Close", className: "btn-secondary" },
    ...(added.length ? [{ id: "v-assign", text: "Assign tasks now", className: "btn-primary" }] : []),
  ]);
  $("v-close").onclick = closeModal;
  if ($("v-assign")) $("v-assign").onclick = () => openBulkAssign({ ...context, preselect: added });
}

// ---------------------------------------------------------------- assign tasks
/** The tasks that match the filter bar. Completed work only shows when it is asked for. */
export function filterTasks(tasks, { show = "open", version = "", query = "" }) {
  return tasks.filter((t) => {
    const done = statusBucket(t.task_status) === "done";
    if (show === "done" ? !done : done) return false;
    if (show === "unassigned" && String(t.assigned_to || "").trim()) return false;
    if (version && String(t.board_id || t.version_id || "") !== version) return false;
    return !query.trim() || matches(`${t.task_name || ""} ${t.task_id || ""} ${t.assigned_to || ""}`, query);
  });
}

export async function openBulkAssign({ projectId, projectName = "", internal = false, preselect = [], onDone = () => {} }) {
  renderModal("Assign tasks", '<div class="v12" id="v-body"><div class="v-empty">Loading…</div></div>', [
    { id: "v-cancel", text: "Cancel", className: "btn-secondary" }, { id: "v-save", text: "Assign tasks", className: "btn-primary" },
  ], "large", "", null, { closeOnOutside: false });
  $("v-cancel").onclick = closeModal;
  const save = $("v-save");
  save.disabled = true;
  let people, tasks, boards;
  try {
    const code = encodeURIComponent(projectId);
    [people, tasks, boards] = await Promise.all([
      internal ? activePeople() : contributorsOf(projectId),
      api(`/projects/${code}/tasks`).then((d) => d.tasks || []),
      internal ? [] : api(`/projects/${code}/boards`).then((d) => d.boards || []).catch(() => []),
    ]);
  } catch (err) {
    if ($("v-body")) $("v-body").innerHTML = `<div class="v-error">${escapeHtml(err.message)}</div>`;
    return;
  }
  if (!$("v-body")) return;

  const pickedPeople = new Set(preselect.filter((id) => people.some((p) => p.id === id)));
  const pickedTasks = new Set();
  const names = new Map(boards.map((b) => [b.board_id, b.board_name || b.board_id]));
  $("v-body").innerHTML = `
    <h4>Assign to</h4>
    <div id="v-people"></div>
    ${people.length ? "" : `<small>${internal ? "No active employees found." : "This project has no contributors yet. Add them first."}</small>`}
    <h4>People already on a task</h4>
    <div class="v-row">
      <label><input type="radio" name="v-mode" value="add" checked /> Keep and add</label>
      <label><input type="radio" name="v-mode" value="replace" /> Replace</label>
    </div>
    <h4>Tasks in ${escapeHtml(projectName || projectId)}</h4>
    <div class="v-row">
      <select id="v-show" aria-label="Show"><option value="open">All open</option><option value="unassigned">Unassigned only</option><option value="done">Completed</option></select>
      ${internal ? "" : `<select id="v-version" aria-label="Version"><option value="">All versions</option>${boards.map((b) => `<option value="${escapeHtml(b.board_id)}">${escapeHtml(b.board_name || b.board_id)}</option>`).join("")}</select>`}
      <input type="search" id="v-query" class="v-grow" placeholder="Search tasks" aria-label="Search tasks" />
    </div>
    <div class="v-row" style="margin-top:10px"><label><input type="checkbox" id="v-all" /> Select all shown</label><small id="v-count"></small></div>
    <div class="v-list" id="v-tasks"></div>
    <div class="v-error" id="v-error" role="alert" hidden></div>`;

  const shown = () => filterTasks(tasks, { show: $("v-show").value, version: $("v-version")?.value || "", query: $("v-query").value });
  const mode = () => document.querySelector('input[name="v-mode"]:checked').value;
  const count = () => {
    const visible = shown();
    const on = visible.filter((t) => pickedTasks.has(t.guid)).length;
    const hidden = pickedTasks.size - on;
    $("v-all").checked = visible.length > 0 && on === visible.length;
    $("v-all").indeterminate = on > 0 && on < visible.length;
    $("v-all").disabled = !visible.length;
    $("v-count").textContent = `${pickedTasks.size} selected of ${plural(visible.length, "task")} shown${hidden ? ` (${hidden} selected but hidden by the filter)` : ""}`;
    save.textContent = pickedTasks.size ? `Assign ${plural(pickedTasks.size, "task")}` : "Assign tasks";
    save.disabled = !pickedTasks.size || !pickedPeople.size;
  };
  const owners = (t) => String(t.assigned_to || "").split(",").map((p) => p.split(":").slice(1).join(":").trim() || p.trim()).filter(Boolean).join(", ");
  const draw = () => {
    const visible = shown();
    $("v-tasks").innerHTML = visible.length ? visible.map((t) => `
      <label class="v-item"><input type="checkbox" value="${escapeHtml(t.guid)}" ${pickedTasks.has(t.guid) ? "checked" : ""} />
        <span class="v-item-main"><strong title="${escapeHtml(t.task_name)}">${escapeHtml(t.task_name)}</strong>
        <span>${escapeHtml([t.task_id, names.get(t.board_id), t.task_status].filter(Boolean).join(" · "))}</span></span>
        <small>${escapeHtml(owners(t)) || "Unassigned"}</small></label>`).join("") : '<div class="v-empty">No tasks match.</div>';
    count();
  };
  peoplePicker($("v-people"), { people, picked: pickedPeople, onChange: count });
  $("v-show").onchange = draw;
  if ($("v-version")) $("v-version").onchange = draw;
  $("v-query").oninput = draw;
  $("v-tasks").onchange = (e) => {
    if (e.target.checked) pickedTasks.add(e.target.value);
    else pickedTasks.delete(e.target.value);
    count();
  };
  $("v-all").onchange = (e) => {
    shown().forEach((t) => (e.target.checked ? pickedTasks.add(t.guid) : pickedTasks.delete(t.guid)));
    draw();
  };
  draw();

  save.onclick = async () => {
    const guids = [...pickedTasks];
    if (mode() === "replace" && !window.confirm(`Replace everyone on ${plural(guids.length, "task")} with the ${plural(pickedPeople.size, "person", "people")} you picked? The people on ${guids.length === 1 ? "it" : "them"} now will be taken off.`)) return;
    const body = { employee_ids: [...pickedPeople], mode: mode() };
    save.disabled = true;
    showError("");
    const total = { updated: [], skipped: [], errors: [] };
    try {
      for (let i = 0; i < guids.length; i += MAX_TASKS) {
        save.textContent = `Assigning ${Math.min(i + MAX_TASKS, guids.length)} of ${guids.length}…`;
        const out = await api(`/projects/${encodeURIComponent(projectId)}/tasks/assign`, { ...body, task_guids: guids.slice(i, i + MAX_TASKS) });
        for (const key of Object.keys(total)) total[key].push(...out[key]);
      }
    } catch (err) {
      total.updated.forEach((t) => pickedTasks.delete(t.guid)); // so a second try only sends what is left
      if (total.updated.length) onDone();
      draw();
      showError(total.updated.length ? `${plural(total.updated.length, "task")} assigned, then it stopped: ${err.message}` : err.message);
      return;
    }
    onDone();
    showAssignResult(total);
  };
}

function showAssignResult({ updated, skipped, errors }) {
  const summary = `${plural(updated.length, "task")} assigned.`;
  if (!skipped.length && !errors.length) {
    closeModal();
    showToast(summary, "success");
    return;
  }
  const line = (t) => `<li><strong>${escapeHtml(t.task_name || t.task_id || "Task")}</strong> · ${escapeHtml(t.reason)}</li>`;
  const block = (title, rows) => (rows.length ? `<h4>${title} (${rows.length})</h4><ul class="v-result">${rows.map(line).join("")}</ul>` : "");
  renderModal("Assign tasks", `<div class="v12"><p style="margin:0">${summary}</p>${block("Not assigned", errors)}${block("Nothing to change", skipped)}</div>`,
    [{ id: "v-close", text: "Close", className: "btn-primary" }]);
  $("v-close").onclick = closeModal;
}
