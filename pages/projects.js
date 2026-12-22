import { getPageContentHTML } from "../utils.js";
import { renderModal, closeModal } from "../components/modal.js";
import { showToast } from "../components/toast.js";
import { state as appState } from "../state.js";
import { apiBase } from "../config.js";
import { getUserAccessContext } from "../utils/accessControl.js";
import { listAllEmployees, isActiveEmployee } from "../features/employeeApi.js";
import { isEnabled } from "../features/featureFlags.js";
import {
  SECTION_LABELS,
  STATUS_BUCKET_LABELS,
  buildDateRail,
  computeKpis,
  dateRailLabels,
  isTaskDone,
  matchesSearch,
  priorityInfo,
  projectCategory,
  projectColor,
  readPref,
  shortTitle,
  statusBucket,
  taskTouchedOn,
  writePref,
} from "../features/projectsVtab.js";
import "../features/projectsVtab.css";
import "../features/projectModals.css";
import { fetchWithTimeout, readJson } from "../utils/fetchWithTimeout.js";
import { openBulkAdd, openBulkAssign } from "../features/bulkAssign.js";
import { mountDailyMeetings } from "../features/dailyMeetings.js";
import { mountChecklist } from "../features/dailyChecklists.js";

// // ROLE CHECKER
// function getUserRole() {
//   return localStorage.getItem("role") || "L1";
// }

// function isEmployee() {
//   return getUserRole() === "L1";
// }

// function isManagerOrAdmin() {
//   const role = getUserRole();
//   return role === "L2" || role === "L3";
// }

const LS_KEY = "tt_projects_v1";
const API_ROOT = apiBase.replace(/\/$/, "");
const API_BASE = API_ROOT; // backward compatibility for existing calls below
const PROJECTS_API = `${API_ROOT}/api/projects`;
let projectsCache = [];
let projectsViewMode = "table";
const listState = {
  page: 1,
  pageSize: 10,
  sort: { by: "name", dir: "asc" },
};

const PROJECT_STATUS_OPTIONS = ["Active", "Inactive", "Cancelled", "Completed"];

const normalizeProjectStatus = (value) => {
  const raw = String(value || "").trim();
  if (!raw) return "Active";
  const low = raw.toLowerCase();
  if (low === "active") return "Active";
  if (low === "inactive") return "Inactive";
  if (low === "cancelled" || low === "canceled") return "Cancelled";
  if (low === "completed") return "Completed";
  return raw;
};

const projectStatusClass = (value) =>
  normalizeProjectStatus(value).toLowerCase().replace(/\s+/g, "-");

// ---------------------- Bulk Upload (CSV) ----------------------
const parseProjectsCSV = (text) => {
  const rows = (text || "")
    .split(/\r?\n/)
    .map((r) => r.trim())
    .filter(Boolean)
    .map((line) =>
      line
        .split(",")
        .map((c) => c.replace(/^\ufeff/, "").replace(/^"|"$/g, "").trim())
    );
  if (!rows.length) return [];
  const header = rows[0].map((h) => h.toLowerCase());
  const idx = {
    name: header.findIndex((h) => ["name", "project name", "project_name"].includes(h)),
    code: header.findIndex((h) => ["code", "project code", "project_code", "id", "projectid"].includes(h)),
    client: header.findIndex((h) => ["client", "client name", "client_name"].includes(h)),
    status: header.findIndex((h) => ["status"].includes(h)),
    start: header.findIndex((h) => ["start", "start_date", "start date"].includes(h)),
    end: header.findIndex((h) => ["end", "end_date", "end date"].includes(h)),
    contributors: header.findIndex((h) =>
      ["contributors", "number of contributors", "num_contributors", "noofcontributors"].includes(h)
    ),
  };
  const data = [];
  for (let i = 1; i < rows.length; i++) {
    const row = rows[i];
    if (!row.length) continue;
    const get = (j) => (j >= 0 ? row[j] || "" : "");
    data.push({
      name: get(idx.name),
      code: get(idx.code),
      client: get(idx.client),
      status: get(idx.status) || "Active",
      start_date: get(idx.start),
      end_date: get(idx.end),
      contributors: get(idx.contributors),
    });
  }
  return data.filter((r) => r.name || r.code || r.client);
};

const showProjectBulkUploadModal = () => {
  const formHTML = `
    <div class="form-group" style="display:flex; flex-direction:column; gap:10px;">
      <div style="display:flex; flex-direction:column; gap:6px;">
        <label for="proj-csv-file" style="font-weight:600;">Upload CSV</label>
        <input type="file" id="proj-csv-file" accept=".csv" style="padding:10px; border-radius:10px; border:1px solid var(--border-color);" />
        <small style="color:#64748b;">Columns: name, code, client, status, start_date, end_date, contributors</small>
      </div>
      <div id="proj-upload-preview" style="max-height:220px; overflow:auto; padding:12px; border:1px dashed var(--border-color); border-radius:12px; background:#f8fafc;"></div>
    </div>
  `;
  renderModal("Bulk Upload Projects", formHTML, "proj-upload-submit", "normal", "Upload");
  const form = document.getElementById("modal-form");
  if (form) {
    form.addEventListener("submit", handleProjectBulkUpload);
  }
  const fileInput = document.getElementById("proj-csv-file");
  if (fileInput) {
    fileInput.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const text = await file.text();
      const rows = parseProjectsCSV(text);
      const preview = document.getElementById("proj-upload-preview");
      if (preview) {
        if (!rows || !rows.length) {
          preview.innerHTML = "<div style='color:#475569;'>No rows detected.</div>";
        } else {
          const header = `<div style="font-weight:600; margin-bottom:6px; color:#0f172a;">Preview (first 5 rows)</div>`;
          const table = `
            <table style="width:100%; border-collapse:collapse; font-size:12px; color:#0f172a;">
              <thead>
                <tr style="background:#e2e8f0;">
                  <th style="text-align:left; padding:6px; border:1px solid #cbd5e1;">#</th>
                  <th style="text-align:left; padding:6px; border:1px solid #cbd5e1;">Name</th>
                  <th style="text-align:left; padding:6px; border:1px solid #cbd5e1;">Code</th>
                  <th style="text-align:left; padding:6px; border:1px solid #cbd5e1;">Client</th>
                  <th style="text-align:left; padding:6px; border:1px solid #cbd5e1;">Status</th>
                </tr>
              </thead>
              <tbody>
                ${rows
                  .slice(0, 5)
                  .map(
                    (r, idx) => `
                      <tr>
                        <td style="padding:6px; border:1px solid #e2e8f0;">${idx + 1}</td>
                        <td style="padding:6px; border:1px solid #e2e8f0;">${r.name || ""}</td>
                        <td style="padding:6px; border:1px solid #e2e8f0;">${r.code || ""}</td>
                        <td style="padding:6px; border:1px solid #e2e8f0;">${r.client || ""}</td>
                        <td style="padding:6px; border:1px solid #e2e8f0;">${r.status || ""}</td>
                      </tr>
                    `
                  )
                  .join("")}
              </tbody>
            </table>
            ${rows.length > 5 ? `<div style="margin-top:8px; color:#64748b;">…and ${rows.length - 5} more</div>` : ""}
          `;
          preview.innerHTML = header + table;
        }
      }
    });
  }
};

const handleProjectBulkUpload = async (e) => {
  e.preventDefault();
  const fileInput = document.getElementById("proj-csv-file");
  const file = fileInput?.files?.[0];
  if (!file) {
    alert("Please select a CSV file");
    return;
  }
  let rows = [];
  try {
    const text = await file.text();
    rows = parseProjectsCSV(text);
  } catch (err) {
    console.error("Failed to read CSV", err);
    alert("Could not read the CSV file.");
    return;
  }
  if (!rows.length) {
    alert("No valid project rows found in CSV.");
    return;
  }
  try {
    // Map CSV rows to backend field names
    const payloadProjects = rows.map((r) => {
      const code = (r.code || "").trim();
      const name = (r.name || "").trim();
      const client = (r.client || "").trim();
      const status = normalizeProjectStatus((r.status || "Active").trim() || "Active");
      const start = (r.start_date || "").trim();
      const end = (r.end_date || "").trim();
      const contrib = Number(r.contributors || 0) || 0;
      return {
        crc6f_projectid: code,
        crc6f_projectname: name,
        crc6f_client: client,
        crc6f_projectstatus: status,
        crc6f_startdate: start,
        crc6f_enddate: end,
        crc6f_noofcontributors: contrib,
      };
    });

    const resp = await fetch(`${PROJECTS_API}/bulk`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ projects: payloadProjects }),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || !data.success) {
      const errText = data.error || data.message || `Bulk upload failed with status ${resp.status}`;
      throw new Error(errText);
    }
    const created = data.created ?? rows.length;
    const errors = Array.isArray(data.errors) ? data.errors : [];
    await fetchProjects(); // refresh list
    closeModal();
    if (errors.length) {
      const detail = errors
        .map((e) => `Row ${e.index || "?"}: ${e.projectid || ""} - ${e.error || "error"}`)
        .join("\n");
      alert(`Uploaded ${created} projects. ${errors.length} skipped:\n${detail}`);
    } else {
      alert(`Uploaded ${created} projects`);
    }
  } catch (err) {
    console.error("Bulk upload failed", err);
    alert(`Bulk upload failed: ${err.message || err}`);
  }
};

const getProjectAccess = () => {
  try {
    const { role, isAdmin, isManager } = getUserAccessContext();
    const isTeamLead = role === "L4";
    const canManage = isAdmin || isManager;
    const canManageTasks = canManage || isTeamLead;
    const canCreateBoards = canManage || isTeamLead;
    return { role, canManage, canManageTasks, canCreateBoards, isTeamLead };
  } catch {
    return { role: "L1", canManage: false, canManageTasks: false, canCreateBoards: false, isTeamLead: false };
  }
};

const wireCrmTaskControls = (projectId) => {
  const { canManage, canManageTasks } = getProjectAccess();
  if (canManage) {
    attachCRMEventHandlers(projectId);
  } else if (canManageTasks) {
    document.getElementById("crm-add-task")?.addEventListener("click", () => showTaskModal(projectId, "New"));
  }
};

const seedIfEmpty = () => {
  const raw = localStorage.getItem(LS_KEY);
  if (raw) return JSON.parse(raw);
  const demo = [
    {
      id: "VTAB001",
      name: "Amber - West Coast",
      code: "VTAB 001",
      client: "Amber Group",
      contributors: 9,
      status: "Active",
      start: "11 Jun 2025",
      end: "",
    },
    {
      id: "VTAB003",
      name: "Vtab Internal Tasks",
      code: "VTAB 003",
      client: "Vtab Internal",
      contributors: 21,
      status: "Active",
      start: "",
      end: "",
    },
    {
      id: "VTAB004",
      name: "Amber - Fidelity",
      code: "VTAB 004",
      client: "Amber Group",
      contributors: 8,
      status: "Active",
      start: "",
      end: "",
    },
    {
      id: "VTAB003X",
      name: "Projects From Nagesal Iyer",
      code: "VTAB003",
      client: "Vtab Internal",
      contributors: 1,
      status: "Inactive",
      start: "",
      end: "",
    },
    {
      id: "VTAB005",
      name: "Amber - Canopy",
      code: "VTAB 005",
      client: "Amber Group",
      contributors: 7,
      status: "Active",
      start: "7 Aug 2025",
      end: "",
    },
    {
      id: "VTAB006",
      name: "Amber - Proven",
      code: "VTAB 006",
      client: "Amber Group",
      contributors: 5,
      status: "Active",
      start: "8 Aug 2025",
      end: "",
    },
    {
      id: "VTAB007",
      name: "Project Python Development",
      code: "VTAB 007",
      client: "Vtab Internal",
      contributors: 12,
      status: "Active",
      start: "25 Sept 2025",
      end: "",
    },
  ];
  localStorage.setItem(LS_KEY, JSON.stringify(demo));
  return demo;
};

const load = () => {
  try {
    return JSON.parse(localStorage.getItem(LS_KEY) || "[]");
  } catch {
    return [];
  }
};

const compare = (a, b, by) => {
  const va = (a?.[by] ?? "").toString().toLowerCase();
  const vb = (b?.[by] ?? "").toString().toLowerCase();
  if (va < vb) return -1;
  if (va > vb) return 1;
  return 0;
};

const renderList = () => {
  const { canManage } = getProjectAccess();
  const items = projectsCache.slice();
  const sorted = items.slice().sort((a, b) => {
    const s = compare(a, b, listState.sort.by);
    return listState.sort.dir === "asc" ? s : -s;
  });

  const activeItems = sorted.filter((p) => normalizeProjectStatus(p.status) === "Active");
  const inactiveItems = sorted.filter((p) => {
    const st = normalizeProjectStatus(p.status);
    return st === "Inactive" || st === "Cancelled";
  });
  const completedItems = sorted.filter((p) => normalizeProjectStatus(p.status) === "Completed");
  const maxPage = Math.max(1, Math.ceil(activeItems.length / listState.pageSize || 1));
  if (listState.page > maxPage) listState.page = maxPage;

  const start = (listState.page - 1) * listState.pageSize;
  const pageItems = activeItems.slice(start, start + listState.pageSize);
  const total = activeItems.length;

  const isTableMode = projectsViewMode === "table";

  const statusControl = (p) => {
    const status = normalizeProjectStatus(p.status);
    if (!canManage || !p._recordId) {
      return `<span class="status-badge ${projectStatusClass(status)}">${status}</span>`;
    }

    const hasCustomStatus = !PROJECT_STATUS_OPTIONS.includes(status);
    const customOpt = hasCustomStatus
      ? `<option value="${status}" selected>${status}</option>`
      : "";
    const options = PROJECT_STATUS_OPTIONS.map(
      (opt) => `<option value="${opt}" ${status === opt ? "selected" : ""}>${opt}</option>`
    ).join("");

    return `
      <select class="project-status-select ${projectStatusClass(status)}"
              data-record-id="${p._recordId}"
              data-current-status="${status}"
              title="Change project status">
        ${customOpt}${options}
      </select>
    `;
  };

  const th = (k, label) =>
    `<th><button class="link like-th" data-sort="${k}">${label} ${listState.sort.by === k
      ? listState.sort.dir === "asc"
        ? "\u2191"
        : "\u2193"
      : ""
    }</button></th>`;

  const rows = pageItems
    .map(
      (p) => `
    <tr data-project-id="${p.id}">
      <td class="project-link" data-id="${p.id}">${p.name || ""}</td>
      <td>${p.code || ""}</td>
      <td>${p.client || ""}</td>
      <td>${p.contributors || 0}</td>
      <td>${statusControl(p)}</td>
      <td>${p.start || "."}</td>
      <td>${p.end || "."}</td>
      <td class="actions-cell">
        <button class="icon-btn action-btn delete proj-del" data-id="${p._recordId
        }"><i class="fa-solid fa-trash"></i></button>
      </td>
    </tr>
  `
    )
    .join("");

  const cards = pageItems
    .map(
      (p) => `
      <div class="project-card">
        <div class="project-card-header">
          <div class="project-card-main">
            <button class="project-link as-text" data-id="${p.id}">
              ${p.name || ""}
            </button>
            <div class="project-card-meta">
              <span class="project-code">${p.code || ""}</span>
              <span class="dot-separator">•</span>
              <span class="project-client">${p.client || ""}</span>
            </div>
          </div>
          ${statusControl(p)}
        </div>
        <div class="project-card-body">
          <div class="project-card-stat">
            <span class="label">Contributors</span>
            <span class="value">${p.contributors || 0}</span>
          </div>
          <div class="project-card-stat">
            <span class="label">Start date</span>
            <span class="value">${p.start || "."}</span>
          </div>
          <div class="project-card-stat">
            <span class="label">End date</span>
            <span class="value">${p.end || "."}</span>
          </div>
        </div>
        <div class="project-card-footer">
          <button class="icon-btn action-btn delete proj-del" data-id="${p._recordId
        }"><i class="fa-solid fa-trash"></i></button>
        </div>
      </div>
    `
    )
    .join("");

  const inactiveRows = inactiveItems
    .map(
      (p) => `
    <tr data-project-id="${p.id}">
      <td class="project-link" data-id="${p.id}">${p.name || ""}</td>
      <td>${p.code || ""}</td>
      <td>${p.client || ""}</td>
      <td>${p.contributors || 0}</td>
      <td>${statusControl(p)}</td>
      <td>${p.start || "."}</td>
      <td>${p.end || "."}</td>
      <td class="actions-cell">
        <button class="icon-btn action-btn delete proj-del" data-id="${p._recordId
        }"><i class="fa-solid fa-trash"></i></button>
      </td>
    </tr>
  `
    )
    .join("");

  const completedRows = completedItems
    .map(
      (p) => `
    <tr data-project-id="${p.id}">
      <td class="project-link" data-id="${p.id}">${p.name || ""}</td>
      <td>${p.code || ""}</td>
      <td>${p.client || ""}</td>
      <td>${p.contributors || 0}</td>
      <td>${statusControl(p)}</td>
      <td>${p.start || "."}</td>
      <td>${p.end || "."}</td>
      <td class="actions-cell">
        <button class="icon-btn action-btn delete proj-del" data-id="${p._recordId
        }"><i class="fa-solid fa-trash"></i></button>
      </td>
    </tr>
  `
    )
    .join("");

  const inactiveCards = inactiveItems
    .map(
      (p) => `
      <div class="project-card">
        <div class="project-card-header">
          <div class="project-card-main">
            <button class="project-link as-text" data-id="${p.id}">
              ${p.name || ""}
            </button>
            <div class="project-card-meta">
              <span class="project-code">${p.code || ""}</span>
              <span class="dot-separator">•</span>
              <span class="project-client">${p.client || ""}</span>
            </div>
          </div>
          ${statusControl(p)}
        </div>
        <div class="project-card-body">
          <div class="project-card-stat">
            <span class="label">Contributors</span>
            <span class="value">${p.contributors || 0}</span>
          </div>
          <div class="project-card-stat">
            <span class="label">Start date</span>
            <span class="value">${p.start || "."}</span>
          </div>
          <div class="project-card-stat">
            <span class="label">End date</span>
            <span class="value">${p.end || "."}</span>
          </div>
        </div>
        <div class="project-card-footer">
          <button class="icon-btn action-btn delete proj-del" data-id="${p._recordId
        }"><i class="fa-solid fa-trash"></i></button>
        </div>
      </div>
    `
    )
    .join("");

  const completedCards = completedItems
    .map(
      (p) => `
      <div class="project-card">
        <div class="project-card-header">
          <div class="project-card-main">
            <button class="project-link as-text" data-id="${p.id}">
              ${p.name || ""}
            </button>
            <div class="project-card-meta">
              <span class="project-code">${p.code || ""}</span>
              <span class="dot-separator">•</span>
              <span class="project-client">${p.client || ""}</span>
            </div>
          </div>
          ${statusControl(p)}
        </div>
        <div class="project-card-body">
          <div class="project-card-stat">
            <span class="label">Contributors</span>
            <span class="value">${p.contributors || 0}</span>
          </div>
          <div class="project-card-stat">
            <span class="label">Start date</span>
            <span class="value">${p.start || "."}</span>
          </div>
          <div class="project-card-stat">
            <span class="label">End date</span>
            <span class="value">${p.end || "."}</span>
          </div>
        </div>
        <div class="project-card-footer">
          <button class="icon-btn action-btn delete proj-del" data-id="${p._recordId
        }"><i class="fa-solid fa-trash"></i></button>
        </div>
      </div>
    `
    )
    .join("");

  const cardsMarkup =
    cards ||
    `<div class="placeholder-text">No active projects found.</div>`;
  const inactiveCardsMarkup =
    inactiveCards ||
    `<div class="placeholder-text">No inactive/cancelled projects.</div>`;
  const completedCardsMarkup =
    completedCards ||
    `<div class="placeholder-text">No completed projects.</div>`;
  //       <button id="proj-add" class="btn btn-primary">ADD NEW</button>
  //       <button id="proj-filter" class="btn btn-secondary" title="Filter"><i class="fa-solid fa-filter"></i></button>
  //       <button id="proj-more" class="btn btn-secondary" title="More"><i class="fa-solid fa-ellipsis-vertical"></i></button>
  //     </div>
  //   </div>`;

  const content = `
    <style>
      .projects-page{ max-width:1400px; min-width:800px; width:100%; margin:0 auto; }
      .subheader{ background: var(--primary-color); color:#fff; padding:14px 16px; border-radius:10px; display:flex; align-items:center; justify-content:space-between; box-shadow:0 1px 0 rgba(0,0,0,.05) inset; }
      .subheader .crumb{ font-weight:600; font-size:16px; }
      .card.projects-table{ margin-top:12px; width: 100%; }
      .table thead th{ text-transform:uppercase; font-size:12px; color: var(--text-secondary); letter-spacing:.4px; }
      .table thead th{ vertical-align: middle; }
      .table thead th .like-th{
        background:none; border:none; padding:0; margin:0; color:inherit; font:inherit; text-transform:inherit;
        cursor:pointer; display:inline-flex; align-items:center; gap:6px;
      }
      .table thead th .like-th:focus{ outline:none; box-shadow:none; }
      .table td, .table th{ padding:16px 20px; }
      .table tr:hover{ background:#f9f9f9; }
      .projects-table tbody tr[data-project-id]{ cursor:pointer; }
      .actions-cell{
        text-align:center;
        width:120px;
        white-space:nowrap;
      }
      .actions-cell .icon-btn{
        display:inline-flex;
        align-items:center;
        justify-content:center;
        margin:0 4px;
      }
      .status-badge{ padding:4px 8px; border-radius:999px; font-size:12px; font-weight:600; }
      .status-badge.active{ background:#dcfce7; color:#15803d; }
      .status-badge.inactive{ background:#e2e8f0; color:#475569; }
      .status-badge.cancelled{ background:#fee2e2; color:#b91c1c; }
      .status-badge.completed{ background:#dbeafe; color:#1d4ed8; }
      .project-status-select{
        min-width:120px;
        padding:5px 24px 5px 10px;
        border-radius:999px;
        border:1px solid #cbd5e1;
        font-size:12px;
        font-weight:600;
        outline:none;
        cursor:pointer;
      }
      .project-status-select.active{ background:#dcfce7; color:#15803d; border-color:#86efac; }
      .project-status-select.inactive{ background:#e2e8f0; color:#475569; border-color:#cbd5e1; }
      .project-status-select.cancelled{ background:#fee2e2; color:#b91c1c; border-color:#fecaca; }
      .project-status-select.completed{ background:#dbeafe; color:#1d4ed8; border-color:#bfdbfe; }
      .projects-toolbar{ display:flex; justify-content:space-between; align-items:center; margin-bottom:12px; gap:12px; }
      .projects-toolbar-left{ display:flex; align-items:center; gap:12px; }
      .projects-toolbar-actions{ display:inline-flex; align-items:center; gap:10px; }
      .projects-view-toggle{ display:inline-flex; gap:4px; }
      .project-section{ margin-top:10px; }
      .project-section-title{
        display:flex;
        align-items:center;
        justify-content:space-between;
        margin:0 0 8px;
        color:#334155;
        font-size:13px;
        font-weight:700;
      }
      .project-section-title .count{
        font-size:12px;
        font-weight:600;
        color:#64748b;
      }
      .pagination-bar{ 
        display:flex; 
        flex-direction:column; 
        align-items:center; 
        gap:8px; 
        padding:12px 16px; 
        border-top:1px solid var(--border-color); 
      }
      .pagination-bar-top{
        width:100%;
        display:flex;
        justify-content:space-between;
        align-items:center;
        flex-wrap:wrap;
        gap:8px;
        color:#6b7280;
        font-size:0.8rem;
      }
      .pagination-items-per-page{
        display:flex;
        align-items:center;
        gap:8px;
        font-size:0.75rem;
      }
      .pagination-items-per-page span{
        white-space:nowrap;
      }
      .pagination-summary{
        text-align:right;
      }
      .pagination-bar select{ padding:6px 10px; border:1px solid var(--border-color); border-radius:6px; }
      /* Fixed-height outer Projects card; inner content scrolls */
      .projects-table{ display:flex; flex-direction:column; height: 720px; box-sizing: border-box; }
      .projects-table:hover{ transform: none !important; scale: none !important; }
      .projects-view-wrapper{ margin-top:8px; flex:1; overflow-y:auto; }
      /* Keep outer projects card static; only inner view containers switch */
      .projects-view-wrapper .view-mode{ display:none; opacity:1; transform:none; transition:none; width: 100%; }
      .projects-view-wrapper .view-mode.view-mode-visible{ display:block; width: 100%; }
      /* Projects cards grid – 2-3 cards per row */
      .projects-card-grid{ display:block; width:100%; }
      .projects-card-grid-inner{ 
        display:grid; 
        grid-template-columns: repeat(auto-fit, minmax(380px, 1fr)); 
        gap:20px; 
        width: 100%; 
      }
      @media (max-width: 900px){ .projects-card-grid-inner{ grid-template-columns:1fr; } }
      .projects-card-grid.view-mode.view-mode-visible{ display:block; width: 100%; }
      /* Project cards styled like onboarding/employee cards */
      .project-card{
        background: var(--surface-color);
        border: 1px solid rgba(148, 163, 184, 0.25);
        border-radius: 16px;
        padding: 1.5rem;
        box-shadow: 0 12px 30px rgba(15, 23, 42, 0.06);
        display: flex;
        flex-direction: column;
        gap: 0.75rem;
        min-height: 180px;
        transition: transform 0.25s ease, box-shadow 0.25s ease;
      }

      .project-card:hover{
        transform: translateY(-2px);
        box-shadow: 0 16px 35px rgba(15, 23, 42, 0.1);
      }
      .project-card-header{ display:flex; justify-content:space-between; align-items:flex-start; gap:12px; }
      .project-card-main{ display:flex; flex-direction:column; gap:2px; }
      .project-card-title{ font-weight:600; font-size:0.95rem; color:var(--text-primary); }
      .project-card-meta{ font-size:0.8rem; color:var(--text-muted); }
      .project-card-body{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; font-size:0.8rem; }
      .project-card-stat .label{ display:block; color:var(--text-muted); }
      .project-card-stat .value{ font-weight:500; color:var(--text-primary); }
      .project-card-footer{ margin-top:4px; display:flex; justify-content:flex-end; gap:6px; }
      .project-link.as-text{ background:none; border:none; padding:0; margin:0; cursor:pointer; color:inherit; font:inherit; text-align:left; }
    </style>
    <div class="projects-page">
      <div class="card projects-table highlighted">
      <div class="projects-toolbar">
        <div class="projects-toolbar-left">
          <h2 style="font-size: 20px; font-weight: 600;">Projects</h2>
          <div class="projects-view-toggle" aria-label="Toggle projects view">
            <button id="projects-card-view-btn" class="view-toggle-btn ${isTableMode ? "" : "active"
    }" title="Card view">
              <i class="fa-solid fa-grip"></i>
            </button>
            <button id="projects-table-view-btn" class="view-toggle-btn ${isTableMode ? "active" : ""
    }" title="Table view">
              <i class="fa-solid fa-table"></i>
            </button>
          </div>
        </div>
        <div class="projects-toolbar-actions">
          <button id="proj-add" class="btn btn-light" style="background: white; color: var(--primary-color); font-weight: 600; border-radius: 8px;">ADD NEW</button>
          <button id="proj-bulk-upload" class="btn btn-secondary" title="Bulk upload CSV"><i class="fa-solid fa-upload"></i></button>
        </div>
      </div>
        <div class="projects-view-wrapper">
          <div id="projects-card-view" class="projects-card-grid view-mode ${isTableMode ? "" : "view-mode-visible"
    }">
            <div class="project-section">
              <div class="project-section-title">Active Projects <span class="count">${activeItems.length}</span></div>
              <div class="projects-card-grid-inner">${cardsMarkup}</div>
            </div>
            <div class="project-section">
              <div class="project-section-title">Inactive / Cancelled <span class="count">${inactiveItems.length}</span></div>
              <div class="projects-card-grid-inner">${inactiveCardsMarkup}</div>
            </div>
            <div class="project-section">
              <div class="project-section-title">Completed <span class="count">${completedItems.length}</span></div>
              <div class="projects-card-grid-inner">${completedCardsMarkup}</div>
            </div>
          </div>
          <div id="projects-table-view" class="view-mode ${isTableMode ? "view-mode-visible" : ""
    }">
            <div class="project-section">
              <div class="project-section-title">Active Projects <span class="count">${activeItems.length}</span></div>
              <div class="table-container">
                <table class="table">
                  <thead>
                    <tr>
                      ${th("name", "Project name")}
                      ${th("code", "Project code")}
                      ${th("client", "Client name")}
                      <th>Number of contributors</th>
                      ${th("status", "Status")}
                      ${th("start", "Start date")}
                      ${th("end", "End date")}
                      <th class="actions-col"></th>
                    </tr>
                  </thead>
                  <tbody>
                    ${rows ||
    `<tr><td colspan="8" class="placeholder-text">No active projects found.</td></tr>`
    }
                  </tbody>
                </table>
              </div>
            </div>
            <div class="project-section">
              <div class="project-section-title">Inactive / Cancelled <span class="count">${inactiveItems.length}</span></div>
              <div class="table-container">
                <table class="table">
                  <thead>
                    <tr>
                      <th>Project name</th>
                      <th>Project code</th>
                      <th>Client name</th>
                      <th>Number of contributors</th>
                      <th>Status</th>
                      <th>Start date</th>
                      <th>End date</th>
                      <th class="actions-col"></th>
                    </tr>
                  </thead>
                  <tbody>
                    ${inactiveRows ||
    `<tr><td colspan="8" class="placeholder-text">No inactive/cancelled projects.</td></tr>`
    }
                  </tbody>
                </table>
              </div>
            </div>
            <div class="project-section">
              <div class="project-section-title">Completed <span class="count">${completedItems.length}</span></div>
              <div class="table-container">
                <table class="table">
                  <thead>
                    <tr>
                      <th>Project name</th>
                      <th>Project code</th>
                      <th>Client name</th>
                      <th>Number of contributors</th>
                      <th>Status</th>
                      <th>Start date</th>
                      <th>End date</th>
                      <th class="actions-col"></th>
                    </tr>
                  </thead>
                  <tbody>
                    ${completedRows ||
    `<tr><td colspan="8" class="placeholder-text">No completed projects.</td></tr>`
    }
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
        <div class="pagination-bar">
          <div class="pagination-bar-top">
            <div class="pagination-summary">
              Showing <strong>${Math.min(total, start + 1)}-${Math.min(
      total,
      start + pageItems.length
    )}</strong> of <strong>${total}</strong> active projects
            </div>
          </div>
          <div class="pagination">
            <button id="proj-prev" class="btn btn-light" ${listState.page <= 1 ? "disabled" : ""
    }><i class="fa-solid fa-chevron-left"></i> Prev</button>
            <span class="page-indicator">Page ${listState.page} of ${total === 0
      ? 1
      : Math.max(1, Math.ceil(total / listState.pageSize || 10))
    }</span>
            <button id="proj-next" class="btn btn-light" ${start + pageItems.length >= total ? "disabled" : ""
    }>Next <i class="fa-solid fa-chevron-right"></i></button>
          </div>
          <div class="pagination-items-per-page" style="margin-top:8px; justify-content:center;">
            <span>Items per page</span>
            <select id="proj-ipp">
              <option ${listState.pageSize === 10 ? "selected" : ""}>10</option>
              <option ${listState.pageSize === 20 ? "selected" : ""}>20</option>
              <option ${listState.pageSize === 50 ? "selected" : ""}>50</option>
            </select>
          </div>
        </div>
      </div>
    </div>`;

  document.getElementById("app-content").innerHTML = getPageContentHTML(
    "Projects",
    content,
    ""
  );

  // view toggle events
  const projCardBtn = document.getElementById("projects-card-view-btn");
  const projTableBtn = document.getElementById("projects-table-view-btn");
  const projCardView = document.getElementById("projects-card-view");
  const projTableView = document.getElementById("projects-table-view");
  if (projCardBtn && projTableBtn && projCardView && projTableView) {
    const applyProjViewState = (target) => {
      const showTable = target === "table";
      projectsViewMode = showTable ? "table" : "card";
      projCardBtn.classList.toggle("active", !showTable);
      projTableBtn.classList.toggle("active", showTable);
      projCardView.classList.toggle("view-mode-visible", !showTable);
      projTableView.classList.toggle("view-mode-visible", showTable);
    };
    projCardBtn.addEventListener("click", () => applyProjViewState("card"));
    projTableBtn.addEventListener("click", () => applyProjViewState("table"));
    applyProjViewState(projectsViewMode);
  }

  // events
  const ipp = document.getElementById("proj-ipp");
  if (ipp)
    ipp.onchange = (e) => {
      listState.pageSize = parseInt(e.target.value, 10) || 10;
      listState.page = 1;
      renderList();
    };
  const prev = document.getElementById("proj-prev");
  if (prev)
    prev.onclick = () => {
      if (listState.page > 1) {
        listState.page--;
        renderList();
      }
    };
  const next = document.getElementById("proj-next");
  if (next)
    next.onclick = () => {
      if (start + pageItems.length < total) {
        listState.page++;
        renderList();
      }
    };
  document.querySelectorAll(".like-th").forEach((el) => {
    el.addEventListener("click", (e) => {
      const k = e.currentTarget.getAttribute("data-sort");
      if (listState.sort.by === k)
        listState.sort.dir = listState.sort.dir === "asc" ? "desc" : "asc";
      listState.sort.by = k;
      renderList();
    });
  });
  const addBtn = document.getElementById("proj-add");
  if (addBtn) {
    if (!canManage) {
      addBtn.style.display = "none";
    } else {
      addBtn.addEventListener("click", () => showProjectModal());
    }
  }
  const bulkUploadBtn = document.getElementById("proj-bulk-upload");
  if (bulkUploadBtn) {
    bulkUploadBtn.addEventListener("click", () => showProjectBulkUploadModal());
  }

  document.querySelectorAll(".project-status-select").forEach((select) => {
    if (!canManage) {
      select.setAttribute("disabled", "disabled");
      return;
    }

    select.addEventListener("click", (e) => e.stopPropagation());
    select.addEventListener("change", async (e) => {
      e.stopPropagation();
      const el = e.currentTarget;
      const recordId = (el.getAttribute("data-record-id") || "").trim();
      const previous = normalizeProjectStatus(el.getAttribute("data-current-status") || "Active");
      const nextStatus = normalizeProjectStatus(el.value);

      if (!recordId || !nextStatus || nextStatus === previous) {
        el.value = previous;
        return;
      }

      el.setAttribute("disabled", "disabled");
      try {
        const res = await fetch(`${PROJECTS_API}/${encodeURIComponent(recordId)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ crc6f_projectstatus: nextStatus }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.success === false) {
          throw new Error(out.error || "Failed to update project status");
        }
        await fetchProjects();
        renderList();
      } catch (err) {
        alert(err?.message || "Failed to update project status");
        el.value = previous;
        el.removeAttribute("disabled");
      }
    });
  });

  document.querySelectorAll(".proj-edit").forEach((btn) => {
    if (!canManage) {
      btn.style.display = "none";
      return;
    }
    btn.addEventListener("click", () => {
      const recId = btn.getAttribute("data-id");
      const proj = projectsCache.find((x) => x._recordId === recId);
      showProjectModal(proj);
    });
  });

  document.querySelectorAll(".proj-del").forEach((btn) => {
    if (!canManage) {
      btn.style.display = "none";
      return;
    }
    btn.addEventListener("click", async () => {
      const recId = btn.getAttribute("data-id");
      console.log("Delete button clicked, recordId:", recId);
      console.log("Button element:", btn);
      console.log("Project data for this record:", projectsCache.find(p => p._recordId === recId));
      await handleDeleteProject(recId);
    });
  });

  document.querySelectorAll(".actions-col").forEach((header) => {
    header.style.display = canManage ? "" : "none";
  });
  document.querySelectorAll(".actions-cell").forEach((cell) => {
    cell.style.display = canManage ? "" : "none";
  });
  const navigateToProjectDetails = (projectId) => {
    if (!projectId) return;
    window.location.hash = `#/time-projects?id=${encodeURIComponent(
      projectId
    )}&tab=details`;
  };

  // Make entire table row clickable (except action controls)
  document
    .querySelectorAll('#projects-table-view tbody tr[data-project-id]')
    .forEach((row) => {
      row.addEventListener('click', (e) => {
        if (e.target.closest('.actions-cell, .proj-del, .proj-edit, .project-status-select, button')) {
          return;
        }
        navigateToProjectDetails(row.getAttribute('data-project-id'));
      });
    });

  document.querySelectorAll(".project-card").forEach((card) => {
    card.addEventListener("click", (e) => {
      if (e.target.closest(".proj-edit, .proj-del, .project-status-select")) return;
      const link = card.querySelector(".project-link");
      if (!link) return;
      const projectId = link.getAttribute("data-id");
      navigateToProjectDetails(projectId);
    });
  });
};

// expose bulk upload helpers globally (for click handlers)
window.showProjectBulkUploadModal = showProjectBulkUploadModal;
window.handleProjectBulkUpload = handleProjectBulkUpload;

const getQuery = () => {
  const h = window.location.hash || "#/time-projects";
  const q = {};
  const i = h.indexOf("?");
  if (i >= 0)
    h.slice(i + 1)
      .split("&")
      .forEach((kv) => {
        const [k, v] = kv.split("=");
        q[decodeURIComponent(k)] = decodeURIComponent(v || "");
      });
  return q;
};

// Remove legacy demo seeding to avoid stale project lists; rely on backend fetch instead.

// ---------- Backend integration ----------
async function fetchProjects() {
  try {
    const res = await fetch(PROJECTS_API);
    const data = await res.json();
    const list = (data && data.projects) || [];
    // map to UI shape
    projectsCache = list.map((r) => ({
      _recordId: r.crc6f_hr_projectheaderid,
      id: r.crc6f_projectid,
      name: r.crc6f_projectname,
      code: r.crc6f_projectid,
      client: r.crc6f_client,
      contributors: Number(r.crc6f_noofcontributors || 0),
      status: normalizeProjectStatus(r.crc6f_projectstatus),
      start: r.crc6f_startdate || ".",
      end: r.crc6f_enddate || ".",
      description: r.crc6f_projectdescription || "",
      manager: r.crc6f_manager || "",
      category: String(r.crc6f_projectcategory || "realtime").toLowerCase() === "internal" ? "internal" : "realtime",
      mode: r.crc6f_internalmode || "standard",
    }));
    // persist to localStorage so details page can read it
    const lsItems = projectsCache.map((p) => ({
      id: p.id,
      name: p.name,
      code: p.code,
      client: p.client,
      contributors: p.contributors,
      status: p.status,
      start: p.start,
      end: p.end,
      description: p.description,
      manager: p.manager,
      estimatedCost: 0,
      currency: "INR",
      billing: "Fixed",
      contributorsList: [],
      boards: [],
      tasks: [],
    }));
    localStorage.setItem(LS_KEY, JSON.stringify(lsItems));
  } catch (e) {
    console.error("Failed to fetch projects", e);
    projectsCache = [];
  }
}

function projectFormHTML(p = {}) {
  const currentStatus = normalizeProjectStatus(p.status);
  return `
  <div class="modal-form modern-form leave-form project-form-v2">
    <div class="form-section">
      <div class="form-section-header">
        <div>
          <p class="form-eyebrow">Project</p>
          <h3>Project Details</h3>
        </div>
        <p class="form-section-copy">Capture project ownership, timeline, and delivery details.</p>
      </div>
      <div class="form-grid two-col">
        <div class="form-field with-icon">
          <label class="form-label" for="pj-name">Project Name</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-diagram-project"></i>
            <input class="input-control" id="pj-name" type="text" value="${p.name || ""}">
          </div>
        </div>

        <div class="form-field with-icon">
          <label class="form-label" for="pj-category">Category</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-shapes"></i>
            <select class="input-control" id="pj-category" data-initial="${p.category || "realtime"}">
              <option value="realtime" ${p.category !== "internal" ? "selected" : ""}>Real-Time project (versions &amp; phases)</option>
              <option value="internal" ${p.category === "internal" ? "selected" : ""}>Internal work (category, no versions)</option>
            </select>
          </div>
          ${p._recordId ? '<small class="form-section-copy">The category can only change while the project has no tasks.</small>' : ""}
        </div>
        ${p._recordId || !(isEnabled("DAILY_MEETINGS") || isEnabled("DAILY_CHECKLISTS")) ? "" : `
        <div class="form-field with-icon" id="pj-mode-field" ${p.category === "internal" ? "" : "hidden"}>
          <label class="form-label" for="pj-mode">Category type</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-list-check"></i>
            <select class="input-control" id="pj-mode">
              <option value="standard">Standard internal tasks</option>
              ${isEnabled("DAILY_MEETINGS") ? '<option value="recurring">Recurring tasks (daily meetings)</option>' : ""}
              ${isEnabled("DAILY_CHECKLISTS") ? '<option value="checklist">Day-to-day checklist</option>' : ""}
            </select>
          </div>
          <small class="form-section-copy" id="pj-mode-hint"></small>
        </div>`}

        <div class="form-field with-icon" ${isEnabled("CLIENTS_SECTION") ? "" : 'style="display:none" data-hidden-by-flag="CLIENTS_SECTION"'}>
          <label class="form-label" for="pj-client">Client</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-building"></i>
            <select class="input-control" id="pj-client">
              <option value="">Select Client</option>
            </select>
          </div>
        </div>

        <div class="form-field with-icon">
          <label class="form-label" for="pj-manager">Manager</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-user-gear"></i>
            <select class="input-control" id="pj-manager">
              <option value="">Select Manager</option>
            </select>
          </div>
        </div>

        <div class="form-field with-icon">
          <label class="form-label" for="pj-cost">Estimation Cost</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-sack-dollar"></i>
            <input class="input-control" id="pj-cost" type="number" value="${p.estimatedCost || ""}">
          </div>
        </div>

        <div class="form-field with-icon">
          <label class="form-label" for="pj-status">Project Status</label>
          <div class="input-wrapper">
            <i class="fa-solid fa-signal"></i>
            <select class="input-control" id="pj-status">
              <option ${currentStatus === "Active" ? "selected" : ""}>Active</option>
              <option ${currentStatus === "Inactive" ? "selected" : ""}>Inactive</option>
              <option ${currentStatus === "Cancelled" ? "selected" : ""}>Cancelled</option>
              <option ${currentStatus === "Completed" ? "selected" : ""}>Completed</option>
            </select>
          </div>
        </div>

        <div class="form-field with-icon">
          <label class="form-label" for="pj-start">Start date</label>
          <div class="input-wrapper">
            <i class="fa-regular fa-calendar"></i>
            <input class="input-control" id="pj-start" type="date" onkeydown="return false;" value="${toISO(p.start)}">
          </div>
        </div>

        <div class="form-field with-icon">
          <label class="form-label" for="pj-end">End date</label>
          <div class="input-wrapper">
            <i class="fa-regular fa-calendar-check"></i>
            <input class="input-control" id="pj-end" type="date" onkeydown="return false;" value="${toISO(p.end)}">
          </div>
        </div>

        <div class="form-field" style="grid-column:1 / -1;">
          <label class="form-label" for="pj-desc">Project Description</label>
          <textarea class="input-control" id="pj-desc" rows="3">${p.description || ""
    }</textarea>
        </div>
      </div>
    </div>
  </div>`;
}

export function showProjectModal(p) {
  const isEdit = !!(p && p._recordId);

  renderModal(
    isEdit ? "Edit Project" : "Add Project",
    projectFormHTML(p || {}),
    "pj-save",
    "large"
  );

  const modeSelect = document.getElementById("pj-mode");
  if (modeSelect) {
    const hints = {
      standard: "One-off tasks, as today.",
      recurring: "Meetings that come back every day, with a timer.",
      checklist: "Items to tick off every day. No due date, no timer, not in My Tasks.",
    };
    const showHint = () => { document.getElementById("pj-mode-hint").textContent = hints[modeSelect.value]; };
    modeSelect.addEventListener("change", showHint);
    showHint();
    document.getElementById("pj-category")?.addEventListener("change", (e) => {
      document.getElementById("pj-mode-field").hidden = e.target.value !== "internal";
    });
  }

  // ✅ Enforce Start-End date validation inside Add/Edit modal
  const startInput = document.getElementById("pj-start");
  const endInput = document.getElementById("pj-end");
  if (startInput && endInput) {
    startInput.addEventListener("change", () => {
      endInput.min = startInput.value;
      if (endInput.value && endInput.value < startInput.value) {
        endInput.value = "";
        alert("⚠️ End date cannot be before Start date.");
      }
    });
  }

  // ✅ Populate Client Dropdown
  (async () => {
    const clientSelect = document.getElementById("pj-client");
    if (!clientSelect) return;
    if (!isEnabled("CLIENTS_SECTION")) {
      // 18 plan P2: Clients hidden. Keep the saved client so an edit never clears it.
      clientSelect.innerHTML = "";
      const keep = document.createElement("option");
      keep.value = p?.client || "";
      keep.textContent = p?.client || "";
      keep.selected = true;
      clientSelect.appendChild(keep);
      return;
    }

    clientSelect.innerHTML = `<option value="">Loading...</option>`;

    const res = await fetch(`${API_ROOT}/api/clients/names`);
    const data = await res.json();

    if (!res.ok || !data.clients) {
      clientSelect.innerHTML = `<option value="">Failed to load clients</option>`;
      return;
    }

    clientSelect.innerHTML = `<option value="">Select Client</option>`;
    data.clients.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.crc6f_clientname;
      opt.textContent = c.crc6f_clientname;

      // ✅ Pre-select existing client when editing
      if (
        p?.client &&
        p.client.trim().toLowerCase() ===
        c.crc6f_clientname.trim().toLowerCase()
      ) {
        opt.selected = true;
      }

      clientSelect.appendChild(opt);
    });

    // If not editing but you want a default (optional)
    if (!p?.client) clientSelect.value = "";
  })();

  // ✅ Populate Manager Dropdown
  (async () => {
    const mgrSelect = document.getElementById("pj-manager");
    if (!mgrSelect) return;

    mgrSelect.innerHTML = `<option value="">Loading...</option>`;

    const res = await fetch(`${API_ROOT}/api/managers/all`);
    const data = await res.json();

    if (!res.ok || !data.managers) {
      mgrSelect.innerHTML = `<option value="">Failed to load managers</option>`;
      return;
    }

    mgrSelect.innerHTML = `<option value="">Select Manager</option>`;
    data.managers.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m.name;
      opt.textContent = m.name;

      // ✅ Pre-select existing manager when editing
      if (
        p?.manager &&
        p.manager.trim().toLowerCase() === m.name.trim().toLowerCase()
      ) {
        opt.selected = true;
      }

      // ✅ Default to EMP002 Vignesh Raja S for new projects
      if (!p?.manager && m.name.trim().toLowerCase() === "vignesh raja s") {
        opt.selected = true;
      }

      mgrSelect.appendChild(opt);
    });

    // Optional: handle empty manager
    if (!p?.manager) mgrSelect.value = "";
  })();

  // ✅ Save Button Handler
  const form = document.getElementById("modal-form");
  if (form) {
    form.onsubmit = async (e) => {
      e.preventDefault();
      await handleSaveProject(p);
    };
  }

  // ✅ Close modal
  document
    .querySelectorAll(".modal-close-btn")
    .forEach((b) => (b.onclick = closeModal));
}

async function handleSaveProject(p) {
  const projectIdVal = (document.getElementById("pj-id")?.value || "").trim();
  const payload = {
    ...(projectIdVal ? { crc6f_projectid: projectIdVal } : {}),
    crc6f_projectname: (document.getElementById("pj-name")?.value || "").trim(),
    crc6f_client: (document.getElementById("pj-client")?.value || "").trim(),
    crc6f_manager: (document.getElementById("pj-manager")?.value || "").trim(),
    crc6f_noofcontributors: String(
      parseInt(document.getElementById("pj-contrib")?.value || "0", 10) || 0
    ),
    crc6f_estimationcost: String(
      parseFloat(document.getElementById("pj-cost")?.value || "0") || 0
    ),
    crc6f_projectstatus: (
      document.getElementById("pj-status")?.value || ""
    ).trim(),
    crc6f_startdate: (document.getElementById("pj-start")?.value || "").trim(),
    crc6f_enddate: (document.getElementById("pj-end")?.value || "").trim(),
    crc6f_projectdescription: (
      document.getElementById("pj-desc")?.value || ""
    ).trim(),
  };
  const start = document.getElementById("pj-start")?.value;
  const end = document.getElementById("pj-end")?.value;

  if (start && end && end < start) {
    alert("❌ End date cannot be before start date.");
    return;
  }

  payload.crc6f_projectstatus = normalizeProjectStatus(payload.crc6f_projectstatus);
  const categoryEl = document.getElementById("pj-category");
  const category = categoryEl?.value === "internal" ? "internal" : "realtime";
  if (!p || !p._recordId || category !== (categoryEl?.dataset.initial || "realtime")) {
    payload.crc6f_projectcategory = category;
  }

  if (!p || !p._recordId) {
    // create
    const mode = document.getElementById("pj-mode")?.value;
    if (category === "internal" && mode && mode !== "standard") payload.crc6f_internalmode = mode;
    const res = await fetch(PROJECTS_API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const out = await res.json();
    if (!res.ok) return alert(out.error || "Failed to create");
  } else {
    // update
    const res = await fetch(`${PROJECTS_API}/${encodeURIComponent(p._recordId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const out = await res.json();
    if (!res.ok) return alert(out.error || "Failed to update");
  }
  closeModal();
  await fetchProjects();
  workspaceState.projectFilter = payload.crc6f_projectstatus === "Active" ? "Active" : "Inactive";
  workspaceState.category = category;
  writePref("category", category);
  workspaceState.projectId = payload.crc6f_projectid || p?.id || workspaceState.projectId;
  // plan 20 (5): a project saved as the other kind opens on its own page (Projects or Internal Works)
  const route = workspaceRouteFor(category);
  if (!String(window.location.hash || "").startsWith(route)) {
    window.location.hash = `${route}?id=${encodeURIComponent(workspaceState.projectId || "")}`;
    return;
  }
  await renderProjectsWorkspace(workspaceState.projectId, category);
}

async function handleDeleteProject(recordId) {
  if (!confirm("Delete this project?")) return;
  
  console.log("Deleting project with recordId:", recordId);
  console.log("Delete URL:", `${PROJECTS_API}/${encodeURIComponent(recordId)}`);
  
  try {
    const res = await fetch(`${PROJECTS_API}/${encodeURIComponent(recordId)}`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
    });
    
    console.log("Delete response status:", res.status);
    const out = await res.json();
    console.log("Delete response:", out);
    
    if (!res.ok) {
      console.error("Delete failed:", out);
      return alert(out.error || "Failed to delete");
    }
    
    alert("Project deleted successfully!");
    await fetchProjects();
    await renderProjectsWorkspace();
  } catch (error) {
    console.error("Delete error:", error);
    alert("Delete failed: " + error.message);
  }
}


// ---------- Details Page (Tabs) ----------

const TAB_ICONS = {
  details: "fa-clipboard-list",
  contributors: "fa-users",
  boards: "fa-table-columns",
  crm: "fa-layer-group",
};

const renderProjectDetails = (id, tab) => {
  const all = load();
  const p = all.find((x) => x.id === id);
  if (!p) {
    window.location.hash = "#/time-projects";
    return;
  }
  const { canManage, canManageTasks, canCreateBoards } = getProjectAccess();

  // "boards" and "crm" are retired in favor of the Projects workspace
  // (see renderProjectsWorkspace below). Left unlinked, not deleted, so the
  // old Kanban code paths stay available for a quick rollback if needed.
  const tabs = ["details", "contributors"];

  const crmControls = tab === "crm"
    ? (canManage
        ? `
        <div class="dropdown">
          <button id="crm-add-dd" class="btn btn-light" style="background:white; color:var(--primary-color); font-weight:600; border-radius:8px;">
            ADD NEW <i class="fa-solid fa-caret-down"></i>
          </button>
          <div id="crm-add-menu" class="dropdown-menu" style="display:none;">
            <button class="dropdown-item" data-type="Task">Task</button>
            <button class="dropdown-item" data-type="Bug">Bug</button>
          </div>
        </div>
        <button class="btn btn-secondary" title="Board"><i class="fa-solid fa-table-columns"></i></button>
        <button class="btn btn-secondary" title="List"><i class="fa-solid fa-list"></i></button>
        <button class="btn btn-secondary" title="Filter"><i class="fa-solid fa-filter"></i></button>
        `
        : canManageTasks
          ? '<button id="crm-add-task" class="btn btn-light" style="background:white; color:var(--primary-color); font-weight:600; border-radius:8px;"><i class="fa-solid fa-plus"></i> ADD TASK</button>'
          : "")
    : "";

  const tabsHtml = `
  <div class="tabs">
    ${tabs
      .filter((t) => !(t === "crm" && tab !== "crm")) // 👈 hide CRM unless active
      .map(
        (t) =>
          `<button class="tab ${t === tab ? "active" : ""}" data-tab="${t}">
             <i class="fa-solid ${TAB_ICONS[t]}"></i> ${labelFor(t)}
           </button>`
      )
      .join("")}
  </div>`;

  const subHeader = `
  <div class="subheader" 
       style="background: var(--primary-color); color: #fff; padding: 14px 20px; 
              border-radius: 10px; display: flex; align-items: center; 
              justify-content: space-between; box-shadow: 0 1px 0 rgba(0,0,0,.05) inset;">
    <div class="crumb" style="font-weight: 600; font-size: 16px;">
      ${p.name} <span style="opacity:.85; font-weight:500;">› ${labelFor(
    tab
  )}</span>
    </div>

    <div class="crm-toolbar" style="display: flex; gap: 10px; align-items: center;">
      <button id="projects-back" class="btn btn-light" style="background:white; color:var(--primary-color); font-weight:600; border-radius:8px;">
        <i class="fa-solid fa-arrow-left"></i> BACK
      </button>
      ${tab === "details" && canManage
      ? '<button id="pd-edit" class="btn btn-light" style="background:white; color:var(--primary-color); font-weight:600; border-radius:8px;">EDIT</button>'
      : ""
    }
      ${tab === "boards" && canCreateBoards
      ? '<button id="board-add" class="btn btn-light" style="background:white; color:var(--primary-color); font-weight:600; border-radius:8px;">ADD NEW</button>'
      : ""
    }
      ${crmControls}
    </div>
  </div>`;

  const styles = `
    <style>
      .tabs{ display:flex; gap:8px; padding:12px 12px 0; border-bottom:1px solid var(--border-color); }
      .tab{ background:transparent; border:none; padding:10px 12px; border-bottom:3px solid transparent; cursor:pointer; color:var(--text-secondary); font-weight:600; }
      .tab.active{ border-bottom-color: var(--primary-color); color: var(--primary-color); }
      .tab-body{ padding:16px; }
      .form-grid{ display:grid; grid-template-columns:1fr 1fr; gap:14px; }
      @media (max-width: 900px){ .form-grid{ grid-template-columns:1fr; } }
      .table td,.table th{ padding:14px 16px; }
      .kan-wrap{ display:flex; gap:16px; align-items:flex-start; overflow:auto; padding:8px 4px; }
      .kan-list{ min-width:260px; padding:12px; border-radius:12px; box-shadow:0 1px 3px rgba(0,0,0,.06); border:1px solid #e2e8f0; }
      .kan-head{ display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; color:#0f172a; font-weight:700; }
      .kan-head .badge{ background:#e5edff; color:#1d4ed8; }
      .kan-card{ background:var(--surface-color); border:1px solid var(--border-color); border-radius:12px; padding:10px 12px; margin-bottom:10px; box-shadow:0 2px 4px rgba(0,0,0,.08); transition:transform 120ms ease, box-shadow 120ms ease; }
      .kan-card:hover{ transform:translateY(-2px); box-shadow:0 4px 10px rgba(0,0,0,.08); }
      .badge{ padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; display:inline-block; }
      .badge.low{ background:#e8f0fe; color:#1a73e8; }
      .badge.medium{ background:#fff4e5; color:#c07400; }
      .badge.high{ background:#fde7e9; color:#c62828; }
      .priority{ padding:2px 8px; border-radius:999px; font-size:11px; font-weight:700; text-transform:capitalize; }
      .priority.low{ background:#e8f0fe; color:#1a73e8; }
      .priority.medium{ background:#fff4e5; color:#c07400; }
      .priority.high{ background:#fde7e9; color:#c62828; }
      .card-meta{ display:flex; justify-content:space-between; gap:8px; font-size:12px; color:#475467; margin-top:6px; }
      .card-meta .label{ color:#6b7280; font-weight:600; }
      .avatar{ width:28px; height:28px; border-radius:50%; background:var(--primary-color); color:#fff; display:flex; align-items:center; justify-content:center; font-size:12px; font-weight:700; }
      .due-pill{ padding:4px 8px; border-radius:999px; background:var(--surface-alt); color:var(--text-secondary); font-size:11px; }
      .due-pill.overdue{ background:#fdecea; color:#d93025; }
    </style>`;

  const smallHeader = `
    <div style="padding:8px 0 6px 0; font-weight:700; color:#0f172a;">
      ${p.name} <span style="opacity:.7; font-weight:600;">› ${labelFor(
    tab
  )}</span>
    </div>
  `;

  const body = `
  ${subHeader}
  <div class="card">
    ${tabsHtml}
    <div class="tab-body">
      ${tab === "details" ? detailsTab(p) : ""}
      ${tab === "contributors" ? contributorsTab(p) : ""}
      ${tab === "boards" ? '<div id="project-tab-content"></div>' : ""}
      ${tab === "crm" ? '<div id="crm-container">Loading CRM...</div>' : ""}
    </div>
  </div>
`;

  document.getElementById("app-content").innerHTML = getPageContentHTML(
    "",
    styles + body,
    ""
  );

  const backBtn = document.getElementById("projects-back");
  if (backBtn) {
    backBtn.addEventListener("click", () => {
      // plan 20 (5): back to Internal Works for an internal category, otherwise to Projects
      window.location.hash = workspaceRouteFor(projectCategory(p));
    });
  }

  // Tab switching
  document.querySelectorAll(".tab").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      const t = e.currentTarget.getAttribute("data-tab");
      window.location.hash = `#/time-projects?id=${encodeURIComponent(
        id
      )}&tab=${t}`;
    })
  );

  // Actions
  if (tab === "details") {
    const editBtn = document.getElementById("pd-edit");
    if (!canManage) {
      if (editBtn) editBtn.style.display = "none";
    }
    if (canManage && editBtn) {
      editBtn.addEventListener("click", async function handleEditClick() {
        const isEditing = editBtn.textContent === "EDIT";

        //       if (isEditing) {
        //         // Enable all fields except Project Code
        //         const inputs = document.querySelectorAll(
        //           "#project-details-form input:not(#pd-code), #project-details-form select, #project-details-form textarea"
        //         );

        //         inputs.forEach((el) => {
        //           el.removeAttribute("readonly");
        //           el.removeAttribute("disabled");
        //           el.classList.remove("readonly-input");
        //         });

        //         // Keep Project Code disabled
        //         const codeField = document.getElementById("pd-code");
        //         if (codeField) codeField.setAttribute("disabled", true);

        //         // ✅ ADD THIS: Enforce Start-End Date Validation
        //         const startInput = document.getElementById("pd-start");
        //         const endInput = document.getElementById("pd-end");

        //         if (startInput && endInput) {
        //           // Set min date dynamically
        //           startInput.addEventListener("change", () => {
        //             endInput.min = startInput.value;
        //             if (endInput.value && endInput.value < startInput.value) {
        //               endInput.value = "";
        //               alert("⚠️ End date cannot be before Start date.");
        //             }
        //           });
        //         }

        //         // Switch to SAVE mode
        //         editBtn.textContent = "SAVE";
        //         // ✅ Populate client dropdown dynamically
        //         // ✅ Convert Manager field to dropdown with preselected value
        //         (async () => {
        //           const mgrSelect = document.getElementById("pd-manager");
        //           mgrSelect.innerHTML = `<option value="">Loading...</option>`;

        //           const res = await fetch("http://localhost:5000/api/managers/all");
        //           const data = await res.json();

        //           if (!res.ok || !data.managers) {
        //             mgrSelect.innerHTML = `<option value="">Failed to load managers</option>`;
        //             return;
        //           }

        //           mgrSelect.innerHTML = `<option value="">Select Manager</option>`;
        //           data.managers.forEach((m) => {
        //             const opt = document.createElement("option");
        //             opt.value = m.name;
        //             opt.textContent = m.name;

        //             // ✅ Pre-select existing manager when editing
        //             if (
        //               p.manager &&
        //               p.manager.trim().toLowerCase() === m.name.trim().toLowerCase()
        //             ) {
        //               opt.selected = true;
        //             }

        //             mgrSelect.appendChild(opt);
        //           });
        //         })();

        //         // ✅ Convert Client field to dropdown with preselected value
        //         (async () => {
        //           const clientSelect = document.getElementById("pd-client");
        //           clientSelect.innerHTML = `<option value="">Loading...</option>`;

        //           const res = await fetch(`${API_BASE}/api/clients/names`);
        //           const data = await res.json();

        //           if (!res.ok || !data.clients) {
        //             clientSelect.innerHTML = `<option value="">Failed to load clients</option>`;
        //             return;
        //           }

        //           clientSelect.innerHTML = `<option value="">Select Client</option>`;
        //           data.clients.forEach((c) => {
        //             const opt = document.createElement("option");
        //             opt.value = c.crc6f_clientname;
        //             opt.textContent = c.crc6f_clientname;

        //             // ✅ Pre-select existing client when editing
        //             if (
        //               p.client &&
        //               p.client.trim().toLowerCase() ===
        //                 c.crc6f_clientname.trim().toLowerCase()
        //             ) {
        //               opt.selected = true;
        //             }

        //             clientSelect.appendChild(opt);
        //           });
        //         })();
        //       } else {
        //         // Save mode → update backend
        //         await saveDetails(id);
        //         alert("✅ Project details updated successfully!");

        //         // Lock all fields again after saving
        //         const inputs = document.querySelectorAll(
        //           "#project-details-form input, #project-details-form select, #project-details-form textarea"
        //         );
        //         inputs.forEach((el) => {
        //           el.setAttribute("readonly", true);
        //           el.classList.add("readonly-input");
        //         });

        //         // Ensure Project Code is still disabled
        //         const codeField = document.getElementById("pd-code");
        //         if (codeField) codeField.setAttribute("disabled", true);
        //         // ✅ Disable client dropdown again
        //         const clientSelect = document.getElementById("pd-client");
        //         if (clientSelect) {
        //           const selectedClient =
        //             clientSelect.value || clientSelect.getAttribute("data-current");
        //           clientSelect.innerHTML = `<option value="${selectedClient}">${
        //             selectedClient || "Select Client"
        //           }</option>`;
        //           clientSelect.setAttribute("disabled", true);
        //         }

        //         // Change button text back to EDIT
        //         editBtn.textContent = "EDIT";
        //       }
        //     });
        //   }
        // }

        // if (tab==='contributors') {
        //   const add = document.getElementById('ctr-add');
        //   if (add) add.addEventListener('click', ()=> addContributor(id));
        //   document.querySelectorAll('.ctr-del').forEach(b=>b.addEventListener('click',e=>{ const i = +e.currentTarget.dataset.i; removeContributor(id,i); renderProjectDetails(id,'contributors'); }));
        // }
        if (isEditing) {
          // Enable all fields except Project Code
          const inputs = document.querySelectorAll(
            "#project-details-form input:not(#pd-code), #project-details-form select, #project-details-form textarea"
          );

          inputs.forEach((el) => {
            el.removeAttribute("readonly");
            el.removeAttribute("disabled");
            el.classList.remove("readonly-input");
          });

          // Keep Project Code disabled
          const codeField = document.getElementById("pd-code");
          if (codeField) codeField.setAttribute("disabled", true);

          // ✅ ADD THIS: Enforce Start-End Date Validation
          const startInput = document.getElementById("pd-start");
          const endInput = document.getElementById("pd-end");

          if (startInput && endInput) {
            // Set min date dynamically
            startInput.addEventListener("change", () => {
              endInput.min = startInput.value;
              if (endInput.value && endInput.value < startInput.value) {
                endInput.value = "";
                alert("⚠️ End date cannot be before Start date.");
              }
            });
          }

          // Switch to SAVE mode
          editBtn.textContent = "SAVE";
          // ✅ Populate client dropdown dynamically
          // ✅ Convert Manager field to dropdown with preselected value
          (async () => {
            const mgrSelect = document.getElementById("pd-manager");
            mgrSelect.innerHTML = `<option value="">Loading...</option>`;

            const res = await fetch(`${API_ROOT}/api/managers/all`);
            const data = await res.json();

            if (!res.ok || !data.managers) {
              mgrSelect.innerHTML = `<option value="">Failed to load managers</option>`;
              return;
            }

            mgrSelect.innerHTML = `<option value="">Select Manager</option>`;
            data.managers.forEach((m) => {
              const opt = document.createElement("option");
              opt.value = m.name;
              opt.textContent = m.name;
              if (
                p.manager &&
                p.manager.trim().toLowerCase() === m.name.trim().toLowerCase()
              ) {
                opt.selected = true;
              }
              mgrSelect.appendChild(opt);
            });
          })();

          // ✅ Convert Client field to dropdown with preselected value
          (async () => {
            const clientSelect = document.getElementById("pd-client");
            if (!isEnabled("CLIENTS_SECTION")) return; // 18 plan P2: keep the saved client as it is
            clientSelect.innerHTML = `<option value="">Loading...</option>`;

            const res = await fetch(`${API_ROOT}/api/clients/names`);
            const data = await res.json();

            if (!res.ok || !data.clients) {
              clientSelect.innerHTML = `<option value="">Failed to load clients</option>`;
              return;
            }

            clientSelect.innerHTML = `<option value="">Select Client</option>`;
            data.clients.forEach((c) => {
              const opt = document.createElement("option");
              opt.value = c.crc6f_clientname;
              opt.textContent = c.crc6f_clientname;
              if (
                p.client &&
                p.client.trim().toLowerCase() ===
                c.crc6f_clientname.trim().toLowerCase()
              ) {
                opt.selected = true;
              }
              clientSelect.appendChild(opt);
            });
          })();
        } else {
          // Save mode → update backend
          await saveDetails(id);
          alert("✅ Project details updated successfully!");

          // Lock all fields again after saving
          const inputs = document.querySelectorAll(
            "#project-details-form input, #project-details-form select, #project-details-form textarea"
          );
          inputs.forEach((el) => {
            el.setAttribute("readonly", true);
            el.classList.add("readonly-input");
          });

          // Ensure Project Code is still disabled
          const codeField = document.getElementById("pd-code");
          if (codeField) codeField.setAttribute("disabled", true);
          // ✅ Disable client dropdown again
          const clientSelect = document.getElementById("pd-client");
          if (clientSelect) {
            const selectedClient =
              clientSelect.value || clientSelect.getAttribute("data-current");
            clientSelect.innerHTML = `<option value="${selectedClient}">${selectedClient || "Select Client"
              }</option>`;
            clientSelect.setAttribute("disabled", true);
          }

          // Change button text back to EDIT
          editBtn.textContent = "EDIT";
        }
      });
    }
  }
  if (tab === "contributors") {
    const add = document.getElementById("ctr-add");
    if (add) {
      add.hidden = !canManage;
      if (canManage) add.addEventListener("click", () => showContributorModal(id, null));
    }
    const bulk = document.getElementById("ctr-bulk");
    if (bulk && canManage && isEnabled("BULK_ASSIGN")) {
      bulk.hidden = false;
      bulk.addEventListener("click", () => openBulkAdd(bulkContext(id)));
    }
    const assign = document.getElementById("ctr-assign");
    if (assign && canBulkAssign(id)) {
      assign.hidden = false;
      assign.addEventListener("click", () => openBulkAssign(bulkContext(id)));
    }
    fetchContributors(id);
  }
  // if (tab === "contributors") {
  //   const role = localStorage.getItem("role") || "L1";

  //   if (role === "L1") {
  //     // Hide the ADD button
  //     const addBtn = document.getElementById("ctr-add");
  //     if (addBtn) addBtn.style.display = "none";

  //     // Disable action buttons (edit/delete)
  //     setTimeout(() => {
  //       document.querySelectorAll(".ctr-edit, .ctr-del").forEach((btn) => {
  //         btn.style.display = "none";
  //       });
  //     }, 300);
  //   }
  //   const add = document.getElementById("ctr-add");
  //   if (add)
  //     add.addEventListener("click", () => showContributorModal(id, null));
  //   fetchContributors(id); // refresh list
  // }

  // if (tab==='boards') {
  //   const add = document.getElementById('board-add');
  //   if (add) add.addEventListener('click', ()=> addBoard(id));
  //   document.querySelectorAll('.board-fav').forEach(b=>b.addEventListener('click',e=>{ const i=+e.currentTarget.dataset.i; toggleBoardFav(id,i); renderProjectDetails(id,'boards'); }));
  //   document.querySelectorAll('.board-row').forEach(r=>r.addEventListener('click',()=>{ window.location.hash = `#/time-projects?id=${encodeURIComponent(id)}&tab=crm`; }));
  // }

  //   if (tab === "boards") {
  //     const role = localStorage.getItem("role") || "L1";
  //     if (role === "L1") {
  //       const addBtn = document.getElementById("board-add");
  //       if (addBtn) addBtn.style.display = "none";

  //       setTimeout(() => {
  //         document
  //           .querySelectorAll(".board-edit, .board-delete")
  //           .forEach((btn) => {
  //             btn.style.display = "none";
  //           });
  //       }, 300);
  //     }
  //     renderBoardsTab(id);
  //   }

  //   if (tab === "crm") {
  //     const crmContainer = document.getElementById("crm-container");
  //     crmContainer.innerHTML = `<div class="placeholder-text">Loading CRM...</div>`;
  //     // 🔐 L1 cannot add tasks
  //     const role = localStorage.getItem("role") || "L1";
  //     if (role === "L1") {
  //       document.getElementById("crm-add-dd")?.remove();
  //     }

  //     // ✅ Get the latest board from URL
  //     const urlParams = new URLSearchParams(window.location.hash.split("?")[1]);
  //     const selectedBoard = urlParams.get("board") || "";

  //     // ✅ Load CRM content dynamically
  //     crmTab(p).then((html) => {
  //       crmContainer.innerHTML = html;
  //       enableDragDrop(id);

  //       // reattach dropdown & buttons
  //       const dd = document.getElementById("crm-add-dd");
  //       const menu = document.getElementById("crm-add-menu");
  //       if (dd && menu) {
  //         dd.addEventListener("click", () => {
  //           menu.style.display = menu.style.display === "none" ? "block" : "none";
  //         });
  //         document.addEventListener("click", (ev) => {
  //           if (!dd.contains(ev.target) && !menu.contains(ev.target))
  //             menu.style.display = "none";
  //         });
  //         menu.querySelectorAll(".dropdown-item").forEach((i) =>
  //           i.addEventListener("click", (e) => {
  //             const type = e.currentTarget.dataset.type;
  //             showTaskModal(id, "New", type);
  //             menu.style.display = "none";
  //           })
  //         );
  //       }
  //     });
  //   }
  // };
  if (tab === "boards") {
    renderBoardsTab(id, canManage, canCreateBoards);
  }

  if (tab === "crm") {
    const crmContainer = document.getElementById("crm-container");
    crmContainer.innerHTML = `<div class="placeholder-text">Loading CRM...</div>`;

    // ✅ Get the latest board from URL
    const urlParams = new URLSearchParams(window.location.hash.split("?")[1]);
    const selectedBoard = urlParams.get("board") || "";

    // ✅ Load CRM content dynamically
    crmTab(p, canManage).then((html) => {
      crmContainer.innerHTML = html;
      enableDragDrop(id);
      wireCrmTaskControls(id);
    });
  }
};

const labelFor = (t) => {
  if (t === "details") return "Project Details";
  if (t === "contributors") return "Project Contributors";
  if (t === "boards") return "Boards";
  if (t === "crm") {
    try {
      const hash = window.location.hash || "";
      const qs = hash.split("?")[1] || "";
      const params = new URLSearchParams(qs);
      const boardName = (params.get("boardName") || params.get("board") || "").trim();
      return boardName || "CRM";
    } catch {
      return "CRM";
    }
  }
  return "CRM";
};
async function fetchClientsList() {
  try {
    const res = await fetch(`${API_ROOT}/api/clients/names`);

    const data = await res.json();

    if (!res.ok || !data.clients) {
      console.error("❌ Failed to load clients:", data);
      return [];
    }

    // Return only names (crc6f_clientname)
    return data.clients.map((c) => ({
      id: c.crc6f_hr_clientsid,
      name: c.crc6f_clientname,
    }));
  } catch (err) {
    console.error("🔥 Error fetching clients:", err);
    return [];
  }
}

// ----- Details Tab -----
// ----- Details Tab (replace existing contributorsTab) -----
// ----- Details Tab (FINAL FIXED VERSION) -----
const detailsTab = (p) => {
  let isEditMode = false; // 👈 ADD THIS LINE HERE

  return `
  <style>
    .readonly-input, select[disabled], textarea[readonly] {
      background: #f9f9f9;
      border-color: #ddd;
      color: #555;
      cursor: not-allowed;
    }
  </style>

  <div class="modal-form modern-form project-details-form">
    <div class="form-section">
      <div class="form-section-header">
        <div>
          <p class="form-eyebrow">Project</p>
          <h3>Project details</h3>
        </div>
      </div>
      <div class="form-grid two-col" id="project-details-form">
        <div class="form-field">
          <label class="form-label" for="pd-name">Project name</label>
          <input class="input-control readonly-input" id="pd-name" type="text" value="${p.name || ""
    }" readonly>
        </div>

        <div class="form-field">
          <label class="form-label" for="pd-code">Project code</label>
          <input class="input-control readonly-input" id="pd-code" type="text" value="${p.code || ""
    }" disabled>
        </div>

        <div class="form-field">
          <label class="form-label" for="pd-manager">Manager name</label>
          <select class="input-control readonly-input" id="pd-manager" disabled data-current="${p.manager || ""
    }">
            <option value="">${p.manager || "Select Manager"}</option>
          </select>
        </div>

        <div class="form-field" ${isEnabled("CLIENTS_SECTION") ? "" : 'style="display:none"'}>
          <label class="form-label" for="pd-client">Client name</label>
          <select class="input-control readonly-input" id="pd-client" disabled data-current="${p.client || ""
    }">
            <option value="${p.client || ""}">${p.client ? p.client : "Select Client"}</option>
          </select>
        </div>

        <div class="form-field" style="grid-column:1 / -1;">
          <label class="form-label" for="pd-desc">Description</label>
          <textarea class="input-control readonly-input" id="pd-desc" rows="3" readonly>${p.description || ""
    }</textarea>
        </div>

        <div class="form-field">
          <label class="form-label" for="pd-est">Estimated cost</label>
          <input class="input-control readonly-input" id="pd-est" type="number" value="${p.estimatedCost || ""
    }" readonly>
        </div>

        <div class="form-field">
          <label class="form-label" for="pd-curr">Currency</label>
          <select class="input-control readonly-input" id="pd-curr" disabled>
            <option ${p.currency === "INR" ? "selected" : ""}>INR</option>
            <option ${p.currency === "USD" ? "selected" : ""}>USD</option>
          </select>
        </div>

        <div class="form-field">
          <label class="form-label" for="pd-start">Start date</label>
          <input class="input-control readonly-input" id="pd-start" type="date" onkeydown="return false;" value="${toISO(
      p.start
    )}" readonly>
        </div>

        <div class="form-field">
          <label class="form-label" for="pd-end">End date</label>
          <input class="input-control readonly-input" id="pd-end" type="date" onkeydown="return false;" value="${toISO(
      p.end
    )}" readonly>
        </div>
      </div>
    </div>
  </div>
`;
};

const toISO = (s) => {
  if (!s || s === ".") return "";
  try {
    const d = new Date(s);
    if (!isNaN(d)) return d.toISOString().slice(0, 10);
  } catch { }
  return "";
};
const saveDetails = async (id) => {
  try {
    const project = projectsCache.find((p) => p.id === id);
    if (!project) {
      alert("⚠️ Project not found!");
      return;
    }

    const payload = {
      crc6f_projectname: document.getElementById("pd-name")?.value.trim() || "",
      crc6f_client: document.getElementById("pd-client")?.value.trim() || "",
      crc6f_manager: document.getElementById("pd-manager")?.value.trim() || "",
      crc6f_projectdescription:
        document.getElementById("pd-desc")?.value.trim() || "",
      crc6f_estimationcost:
        document.getElementById("pd-est")?.value.trim() || "",
      crc6f_projectstatus: project.status || "Active",
      crc6f_startdate: document.getElementById("pd-start")?.value.trim() || "",
      crc6f_enddate: document.getElementById("pd-end")?.value.trim() || "",
    };

    const res = await fetch(
      `${PROJECTS_API}/${encodeURIComponent(project._recordId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );

    const data = await res.json();

    if (res.ok) {
      console.log("✅ Project updated:", data);
      alert("✅ Project details updated successfully!");
      await fetchProjects();
      renderProjectDetails(id, "details");
    } else {
      console.error("❌ Update failed:", data);
      alert("❌ Failed to update project: " + (data.error || "Unknown error"));
    }
  } catch (err) {
    console.error("🔥 saveDetails error:", err);
    alert("Server or network error while updating project details.");
  }
};

// const saveDetails = (id) => {
//   const list = load(); const i = list.findIndex(x=>x.id===id); if (i<0) return;
//   list[i] = { ...list[i], name: val('pd-name'), manager: val('pd-manager'), client: val('pd-client'), description: val('pd-desc'), estimatedCost: parseFloat(val('pd-est')||'0')||0, currency: val('pd-curr'), billing: val('pd-bill'), start: fromISO(val('pd-start')), end: fromISO(val('pd-end')) };
//   localStorage.setItem(LS_KEY, JSON.stringify(list));
// };
const val = (id) => (document.getElementById(id)?.value || "").trim();
const fromISO = (s) => {
  if (!s) return "";
  try {
    const d = new Date(s);
    return d.toISOString().slice(0, 10);
  } catch {
    return "";
  }
};

// ----- Contributors Tab (replace existing contributorsTab) -----
// ----- Contributors Tab (FINAL FIXED VERSION) -----
const contributorsTab = (p) => {
  return `
    <div class="contributors-section" style="padding:10px;">
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
        <h4 style="margin:0; font-size:16px; color:#333;">Project Contributors</h4>
        <div style="display:flex; gap:8px; flex-wrap:wrap;">
          <button id="ctr-assign" class="btn btn-secondary" hidden>ASSIGN TASKS</button>
          <button id="ctr-bulk" class="btn btn-secondary" hidden>ADD SEVERAL</button>
          <button id="ctr-add" class="btn btn-primary" hidden>ADD CONTRIBUTOR</button>
        </div>
      </div>
      <div id="contributors-container" class="table-container">
        <div class="placeholder-text">Loading contributors...</div>
      </div>
    </div>
  `;
};

// 22 plan (feature A): what the bulk pop-ups need to know about a project
const bulkContext = (projectId) => {
  const project = projectsCache.find((p) => p.id === projectId) || {};
  return {
    projectId,
    projectName: project.name || projectId,
    internal: projectCategory(project) === "internal",
    onDone: () => {
      if (document.getElementById("contributors-container")) fetchContributors(projectId);
      else if (workspaceData?.projectId === projectId) reloadWorkspace();
    },
  };
};
/** Meeting and checklist categories have no tasks to assign. */
const canBulkAssign = (projectId) =>
  isEnabled("BULK_ASSIGN") && getProjectAccess().canManageTasks &&
  (projectsCache.find((p) => p.id === projectId)?.mode || "standard") === "standard";

// ---------------------- Contributors backend helpers ----------------------
async function fetchContributors(projectId) {
  try {
    const res = await fetch(`${PROJECTS_API}/${projectId}/contributors`);
    const data = await res.json();

    if (!res.ok || !data.contributors) {
      console.error("Failed to load contributors", data);
      document.getElementById(
        "contributors-container"
      ).innerHTML = `<div class="placeholder-text">Failed to load contributors</div>`;
      return;
    }

    const list = data.contributors || [];
    renderContributorsList(projectId, list);
  } catch (err) {
    console.error("Error fetching contributors", err);
    const c = document.getElementById("contributors-container");
    if (c)
      c.innerHTML = `<div class="placeholder-text">Error loading contributors</div>`;
  }
}

function renderContributorsList(projectId, list) {
  const container = document.getElementById("contributors-container");
  const countEl = document.getElementById("contributors-count");
  if (countEl) countEl.textContent = String(list.length);

  if (!container) return;

  const { canManage } = getProjectAccess();
  const canAssign = canBulkAssign(projectId);

  if (!list || list.length === 0) {
    container.innerHTML = `<table class="table"><tbody><tr><td colspan="5" class="placeholder-text">No contributors added</td></tr></tbody></table>`;
    return;
  }

  const rows = list
    .map((c) => {
      const assignBtn = canAssign
        ? `<button class="btn btn-secondary btn-sm ctr-assign" data-emp="${escapeHtml(c.employee_id || c.employeeId || "")}">Assign</button>`
        : "";
      const actionsCell = !canManage && canAssign ? `<td style="text-align:right;">${assignBtn}</td>` : canManage
        ? `<td style="text-align:right;">
        ${assignBtn}
        <button class="icon-btn ctr-edit" data-record="${encodeURIComponent(
          c.record_id || c.contributor_id || ""
        )}" title="Edit"><i class="fa-solid fa-pen-to-square"></i></button>
        <button class="icon-btn ctr-del" data-record="${encodeURIComponent(
          c.record_id || c.contributor_id || ""
        )}" title="Remove"><i class="fa-solid fa-trash" style="color:#d93025;"></i></button>
      </td>`
        : "";
      return `
    <tr>
      <td>${escapeHtml(c.employee_id || c.employeeId || "")}</td>
      <td>${escapeHtml(c.employee_name || c.employeeName || "")}</td>
     <td>${escapeHtml(c.designation || "N/A")}</td>

     <td>${escapeHtml(c.billing_type || c.billingType || "Billable")}</td>

      ${actionsCell}
    </tr>
  `;
    })
    .join("");

  container.innerHTML = `
    <table class="table">
  <thead>
    <tr>
      <th>Employee ID</th>
      <th>Employee Name</th>
      <th>Designation</th>
      <th>Billing</th>
      ${canManage || canAssign ? '<th style="text-align:right;">Actions</th>' : ""}
    </tr>
  </thead>

    <tbody>${rows}</tbody></table>
  `;

  container.querySelectorAll(".ctr-assign").forEach((b) =>
    b.addEventListener("click", () =>
      openBulkAssign({ ...bulkContext(projectId), preselect: [String(b.dataset.emp).trim().toUpperCase()] })
    )
  );

  if (!canManage) return;

  document.querySelectorAll(".ctr-edit").forEach((b) => {
    b.addEventListener("click", (e) => {
      const record = decodeURIComponent(
        e.currentTarget.getAttribute("data-record") || ""
      );

      const rec = list.find(
        (x) =>
          x.guid === record ||
          x.crc6f_hr_projectcontributorsid === record ||
          x.record_id === record
      );

      if (!rec) return alert("No record found");

      showEditContributorModal(
        projectId,
        rec.guid || rec.crc6f_hr_projectcontributorsid || record,
        rec
      );
    });
  });

  document.querySelectorAll(".ctr-del").forEach((b) => {
    b.addEventListener("click", async (e) => {
      const record = decodeURIComponent(
        e.currentTarget.getAttribute("data-record") || ""
      );

      const rec = list.find(
        (x) =>
          x.guid === record ||
          x.crc6f_hr_projectcontributorsid === record ||
          x.record_id === record
      );
      const guid = rec?.guid || rec?.crc6f_hr_projectcontributorsid || record;

      if (!guid) return alert("❌ GUID missing — cannot delete this record.");
      if (!confirm("🗑️ Delete this contributor?")) return;

      try {
        await deleteContributorFromBackend(guid);
        alert("✅ Contributor deleted successfully!");
        await fetchContributors(projectId);
      } catch (err) {
        console.error("🔥 Delete failed:", err);
        alert("❌ Failed to delete contributor — check backend logs.");
      }
    });
  });
}

function showEditContributorModal(projectId, recordId, contributor) {
  const formHtml = `
    <div class="modal-form modern-form contributor-form">
      <div class="form-section">
        <div class="form-section-header">
          <div>
            <p class="form-eyebrow">Contributor</p>
            <h3>Edit contributor</h3>
          </div>
        </div>
        <div class="form-grid two-col">
          <div class="form-field">
            <label class="form-label" for="ct-empname-edit">Employee Name</label>
            <select class="input-control" id="ct-empname-edit">
              <option value="">-- Select Employee --</option>
            </select>
            <small id="emp-error-edit" class="helper-text" style="margin-top:2px;"></small>
          </div>

          <div class="form-field">
            <label class="form-label" for="ct-empid-edit">Employee ID</label>
            <input class="input-control readonly-input" type="text" id="ct-empid-edit" readonly />
          </div>

          <div class="form-field">
            <label class="form-label" for="ct-billing-edit">Billing Type</label>
            <select class="input-control" id="ct-billing-edit">
              <option value="Billable">Billable</option>
              <option value="Non-billable">Non-billable</option>
            </select>
          </div>

          <div class="form-field">
            <label class="form-label" for="ct-date-edit">Assigned Date</label>
            <input class="input-control" type="date" id="ct-date-edit" />
          </div>
        </div>
      </div>
    </div>
  `;

  renderModal("Edit Contributor", formHtml, "ct-save-edit");

  // ✅ Populate Employee Dropdown
  async function populateEmployeeDropdown() {
    try {
      const allEmployees = await listAllEmployees();

      const empSelect = document.getElementById("ct-empname-edit");
      empSelect.innerHTML = '<option value="">-- Select Employee --</option>';

      if (Array.isArray(allEmployees)) {
        allEmployees.forEach((emp) => {
          const currentEmpId = contributor.employee_id || contributor.employeeId;
          const isAssigned = emp.employee_id === currentEmpId || emp.employee_id === contributor.record_id; // some legacy fields
          if (!isActiveEmployee(emp) && !isAssigned) return;

          const fullName = `${emp.first_name || ""} ${emp.last_name || ""}`.trim();
          const labelSuffix = !isActiveEmployee(emp) ? " (Inactive)" : "";
          const option = document.createElement("option");
          option.value = fullName;
          option.setAttribute("data-id", emp.employee_id);
          option.textContent = `${fullName} (${emp.employee_id || ""})${labelSuffix}`;
          empSelect.appendChild(option);
        });

        // Preselect existing employee in dropdown
        setTimeout(() => {
          for (let option of empSelect.options) {
            if (
              option.getAttribute("data-id") ===
              (contributor.employee_id || contributor.employeeId)
            ) {
              option.selected = true;
              break;
            }
          }
        }, 300);
      } else {
        console.warn("⚠️ No employees found for dropdown");
      }
    } catch (err) {
      console.error("❌ Error loading employees for edit:", err);
    }
  }

  // ✅ Auto-fill employee ID when changing dropdown
  const empSelect = document.getElementById("ct-empname-edit");
  const empIdInput = document.getElementById("ct-empid-edit");
  const empError = document.getElementById("emp-error-edit");

  empSelect.addEventListener("change", () => {
    const selectedOption = empSelect.options[empSelect.selectedIndex];
    const empId = selectedOption.getAttribute("data-id");

    if (empId) {
      empIdInput.value = empId;
      empError.textContent = "✅ Valid employee selected";
      empError.style.color = "#188038";
    } else {
      empIdInput.value = "";
      empError.textContent = "⚠️ Please select an employee";
      empError.style.color = "#d93025";
    }
  });

  // ✅ Prefill billing & date
  document.getElementById("ct-empid-edit").value =
    contributor.employee_id || contributor.employeeId || "";
  document.getElementById("ct-billing-edit").value =
    contributor.billing_type || contributor.billingType || "Billable";
  document.getElementById("ct-date-edit").value =
    contributor.assigned_date || contributor.assignedDate || "";

  // ✅ Load employee list
  populateEmployeeDropdown();

  // ✅ Save Button Handler
  const saveBtn = document.getElementById("ct-save-edit");
  saveBtn.onclick = async () => {
    const payload = {
      employeeId: document.getElementById("ct-empid-edit").value.trim(),
      employeeName: document.getElementById("ct-empname-edit").value.trim(),
      billingType: document.getElementById("ct-billing-edit").value,
      assignedDate: document.getElementById("ct-date-edit").value,
    };

    if (!payload.employeeId || !payload.employeeName) {
      alert("⚠️ Please select a valid employee!");
      return;
    }

    console.log("✏️ Updating contributor:", payload);

    try {
      const res = await fetch(
        `${API_ROOT}/api/contributors/${encodeURIComponent(
          recordId
        )}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      );

      const data = await res.json().catch(() => ({}));

      if (res.ok) {
        alert("✅ Contributor updated successfully!");
        closeModal();
        fetchContributors(projectId);
      } else {
        console.error("❌ Update failed:", data);
        alert("❌ Update failed: " + (data.error || "Unknown error"));
      }
    } catch (err) {
      console.error("🔥 Error updating contributor:", err);
      alert("Server or network error during update.");
    }
  };
}
function showContributorModal(projectId, contributor = null) {
  const isEdit = !!contributor;

  const formHtml = `
    <div class="modal-form modern-form leave-form contributor-form-v2">
      <div class="form-section">
        <div class="form-section-header">
          <div>
            <p class="form-eyebrow">Contributor</p>
            <h3>${isEdit ? "Edit contributor" : "Add contributor"}</h3>
          </div>
          <p class="form-section-copy">Assign employees to this project and set billing details.</p>
        </div>
        <div class="form-grid two-col">
          <div class="form-field with-icon">
            <label class="form-label" for="ct-empname">Employee Name</label>
            <div class="input-wrapper">
              <i class="fa-solid fa-user"></i>
              <select class="input-control" id="ct-empname">
                <option value="">-- Select Employee --</option>
              </select>
            </div>
            <small id="emp-error" class="helper-text" style="margin-top:2px;"></small>
          </div>

          <div class="form-field with-icon">
            <label class="form-label" for="ct-empid">Employee ID</label>
            <div class="input-wrapper">
              <i class="fa-solid fa-id-badge"></i>
              <input class="input-control readonly-input" type="text" id="ct-empid" readonly />
            </div>
          </div>

          <div class="form-field with-icon">
            <label class="form-label" for="ct-billing">Billing Type</label>
            <div class="input-wrapper">
              <i class="fa-solid fa-file-invoice-dollar"></i>
              <select class="input-control" id="ct-billing">
                <option value="Billable">Billable</option>
                <option value="Non-billable">Non-billable</option>
              </select>
            </div>
          </div>

          <div class="form-field with-icon">
            <label class="form-label" for="ct-date">Assigned Date</label>
            <div class="input-wrapper">
              <i class="fa-regular fa-calendar"></i>
              <input class="input-control" type="date" id="ct-date" />
            </div>
          </div>
        </div>
      </div>
    </div>
  `;

  renderModal(
    isEdit ? "Edit Contributor" : "Add Contributor",
    formHtml,
    "ct-save"
  );

  // ✅ Populate Employee Dropdown from Backend (/api/employees/all)
  async function populateEmployeeDropdown() {
    try {
      const allEmployees = await listAllEmployees();

      const empSelect = document.getElementById("ct-empname");
      empSelect.innerHTML = '<option value="">-- Select Employee --</option>';

      if (Array.isArray(allEmployees)) {
        allEmployees.forEach((emp) => {
          const currentEmpId = contributor ? (contributor.employee_id || contributor.employeeId) : null;
          const isAssigned = contributor && emp.employee_id === currentEmpId;
          if (!isActiveEmployee(emp) && !isAssigned) return;

          const fullName = `${emp.first_name || ""} ${emp.last_name || ""}`.trim();
          const labelSuffix = !isActiveEmployee(emp) ? " (Inactive)" : "";
          const label = `${fullName} (${emp.employee_id || ""})${labelSuffix}`;
          const option = document.createElement("option");
          option.value = fullName;
          option.setAttribute("data-id", emp.employee_id);
          option.textContent = label;
          empSelect.appendChild(option);
        });

        // Preselect existing employee in dropdown
        setTimeout(() => {
          for (let option of empSelect.options) {
            if (
              option.getAttribute("data-id") ===
              (contributor.employee_id || contributor.employeeId)
            ) {
              option.selected = true;
              break;
            }
          }
        }, 300);
      } else {
        console.warn("⚠️ No employees found to populate dropdown");
      }
    } catch (err) {
      console.error("❌ Error fetching employee list:", err);
    }
  }

  // ✅ Auto-fill Employee ID when selecting a name
  const empSelect = document.getElementById("ct-empname");
  const empIdInput = document.getElementById("ct-empid");
  const empError = document.getElementById("emp-error");

  empSelect.addEventListener("change", async () => {
    const selectedOption = empSelect.options[empSelect.selectedIndex];
    const empId = selectedOption.getAttribute("data-id");
    const empName = selectedOption.value;
    const desigInput = document.getElementById("ct-desig");

    if (empId) {
      empIdInput.value = empId;
      empError.textContent = "✅ Valid employee selected";
      empError.style.color = "#188038";
    } else {
      empIdInput.value = "";
      empError.textContent = "⚠️ Please select an employee";
      empError.style.color = "#d93025";
      desigInput.value = "";
    }
  });

  // ✅ Pre-fill fields if Editing an Existing Contributor
  if (isEdit && contributor) {
    document.getElementById("ct-empid").value = contributor.employeeId || "";
    document.getElementById("ct-desig").value =
      contributor.designation || "N/A";

    document.getElementById("ct-billing").value =
      contributor.billing_type || contributor.billingType || "Billable";
    document.getElementById("ct-date").value = contributor.assignedDate || "";

    // Wait for dropdown to load, then set employee name
    setTimeout(() => {
      const empSelect = document.getElementById("ct-empname");
      for (let option of empSelect.options) {
        if (option.getAttribute("data-id") === contributor.employeeId) {
          option.selected = true;
          break;
        }
      }
    }, 600);
  }

  // ✅ Call the dropdown loader (after modal render)
  populateEmployeeDropdown();

  // ✅ Save Button Handler
  const saveBtn = document.getElementById("ct-save");
  if (saveBtn) {
    saveBtn.onclick = async () => {
      const payload = {
        employeeId: document.getElementById("ct-empid").value.trim(),
        employeeName: document.getElementById("ct-empname").value.trim(),
        billingType: document.getElementById("ct-billing").value,
        assignedDate: document.getElementById("ct-date").value,
      };

      if (!payload.employeeId || !payload.employeeName) {
        alert("⚠️ Please select a valid employee!");
        return;
      }

      try {
        const res = await fetch(
          `${API_ROOT}/api/projects/${projectId}/contributors`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          }
        );

        const data = await res.json();
        if (res.ok) {
          alert("✅ Contributor saved successfully!");
          closeModal();
          fetchContributors(projectId); // refresh table
        } else {
          alert("❌ Failed: " + (data.error || "Unknown error"));
        }
      } catch (err) {
        console.error("🔥 Error saving contributor:", err);
        alert("Server or network error. Check console/terminal.");
      }
    };
  }

  // ✅ Close modal on cancel buttons
  document.querySelectorAll(".modal-close-btn").forEach((btn) => {
    btn.addEventListener("click", closeModal);
  });
}

async function saveContributorToBackend(projectId, payload, inline = false) {
  // if payload contains record_id => PATCH, else POST
  if (payload.record_id) {
    const rid = payload.record_id;
    const url = `/api/contributors/${encodeURIComponent(rid)}`;
    // build minimal update body: map our friendly keys to backend expectation
    const body = {};
    if ("employeeId" in payload) body.employeeId = payload.employeeId;
    if ("employeeName" in payload) body.employeeName = payload.employeeName;
    if ("billingType" in payload) body.billingType = payload.billingType;
    if ("assignedDate" in payload) body.assignedDate = payload.assignedDate;
    if ("hourlyRate" in payload) body.hourlyRate = payload.hourlyRate;
    const res = await fetch(url, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error("Update failed: " + txt);
    }
    return true;
  } else {
    // create
    const url = `${CONTRIBUTORS_API_BASE}/${encodeURIComponent(
      projectId
    )}/contributors`;
    // map fields the backend expects (it accepts employeeId, employeeName, billingType, assignedDate)
    const body = {
      employeeId: payload.employeeId,
      employeeName: payload.employeeName,
      billingType: payload.billingType,
      assignedDate: payload.assignedDate,
      hourlyRate: payload.hourlyRate,
    };
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error("Create failed: " + txt);
    }
    return true;
  }
}

async function deleteContributorFromBackend(recordId) {
  const url = `${API_ROOT}/api/contributors/${encodeURIComponent(recordId)}`;
  console.log("🗑 Sending DELETE request to:", url);

  const res = await fetch(url, { method: "DELETE" });

  if (!res.ok) {
    const txt = await res.text();
    console.error("❌ Delete failed:", txt);
    throw new Error("Delete failed: " + txt);
  }

  console.log("✅ Contributor deleted successfully on backend!");
  return true;
}

function escapeHtml(s) {
  if (s == null) return "";
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

// =====================
// 🔷 RENDER BOARDS TAB
// =====================
function renderBoardsTab(projectId, canManageOverride = null, canCreateBoardsOverride = null) {
  const canManage =
    typeof canManageOverride === "boolean"
      ? canManageOverride
      : getProjectAccess().canManage;
  const canCreateBoards =
    typeof canCreateBoardsOverride === "boolean"
      ? canCreateBoardsOverride
      : getProjectAccess().canCreateBoards;
  const html = `
    <div id="boards-view-wrapper">
      <div class="placeholder-text">Loading boards...</div>
    </div>
  `;

  const container = document.getElementById("project-tab-content");
  if (container) container.innerHTML = html;

  // Load data + handle events
  fetchBoards(projectId, canManage);

  if (canCreateBoards) {
    document
      .getElementById("board-add")
      ?.addEventListener("click", () => showBoardModal(projectId));
  }
}
async function fetchBoards(projectId, canManageOverride = null) {
  const canManage =
    typeof canManageOverride === "boolean"
      ? canManageOverride
      : getProjectAccess().canManage;
  try {
    const res = await fetch(`${API_ROOT}/api/projects/${projectId}/boards`);
    const data = await res.json();

    if (!res.ok || !data.success) {
      console.error("Failed to load boards:", data.error);
      const errContainer = document.getElementById("boards-view-wrapper");
      if (errContainer) errContainer.innerHTML = `<div class="placeholder-text">Error loading boards</div>`;
      return;
    }

    const boards = data.boards || [];
    renderBoardsTable(boards, projectId, canManage);
  } catch (err) {
    console.error("Error fetching boards:", err);
  }
}
function renderBoardsTable(boards, projectId, canManage) {
  const container = document.getElementById("boards-view-wrapper");
  if (!container) return;

  const activeBoards = [];
  const inactiveBoards = [];
  const completedBoards = [];

  (boards || []).forEach(b => {
    const s = normalizeProjectStatus(b.status);
    if (s === "Inactive" || s === "Cancelled") {
      inactiveBoards.push(b);
    } else if (s === "Completed") {
      completedBoards.push(b);
    } else {
      activeBoards.push(b);
    }
  });

  const boardStatusDropdown = (b, canManage) => {
    const status = b.status || "Active";
    const options = PROJECT_STATUS_OPTIONS.map(
      (opt) => `<option value="${opt}" ${status === opt ? "selected" : ""}>${opt}</option>`
    ).join("");
    return `
      <select class="project-status-select board-status-select ${projectStatusClass(status)}"
              data-guid="${b.guid}"
              data-current-status="${status}"
              ${!canManage ? 'disabled="disabled"' : ''}
              title="Change board status">
        ${options}
      </select>
    `;
  };

  const generateRows = (list) => {
    if (!list.length) return `<tr><td colspan="${canManage ? 5 : 4}" class="placeholder-text">No boards found in this category.</td></tr>`;
    return list.map(
      (b, i) => `
        <tr data-guid="${b.guid}">
          <td class="board-name" style="color:#007bff; cursor:pointer; font-weight:500;">
            ${b.board_name || ""}
            <div style="color:#6b7280;font-size:12px;">${b.board_description || ""}</div>
          </td>
          <td>${b.no_of_tasks || 0}</td>
          <td>${b.no_of_members || 0}</td>
          <td>${boardStatusDropdown(b, canManage)}</td>
          ${canManage
          ? `<td style="text-align:right;">
            <button class="icon-btn board-edit" data-guid="${b.guid}" title="Edit">
              <i class="fa-solid fa-pen-to-square"></i>
            </button>
            <button class="icon-btn board-delete" data-guid="${b.guid}" title="Delete">
              <i class="fa-solid fa-trash" style="color:#d9534f;"></i>
            </button>
          </td>`
          : ""
        }
        </tr>`
    ).join("");
  };

  const tableHeader = `
    <thead>
      <tr>
        <th>Board Name</th>
        <th>No. of Tasks</th>
        <th>No. of Members</th>
        <th>Status</th>
        ${canManage ? '<th style="text-align:right;">Actions</th>' : ""}
      </tr>
    </thead>
  `;

  container.innerHTML = `
    <div class="project-section">
      <div class="project-section-title">Active Boards <span class="count">${activeBoards.length}</span></div>
      <div class="table-container" style="margin-bottom: 20px;">
        <table class="table boards-data-table">
          ${tableHeader}
          <tbody>${generateRows(activeBoards)}</tbody>
        </table>
      </div>
    </div>
    <div class="project-section">
      <div class="project-section-title">Inactive / Cancelled <span class="count">${inactiveBoards.length}</span></div>
      <div class="table-container" style="margin-bottom: 20px;">
        <table class="table boards-data-table">
          ${tableHeader}
          <tbody>${generateRows(inactiveBoards)}</tbody>
        </table>
      </div>
    </div>
    <div class="project-section">
      <div class="project-section-title">Completed <span class="count">${completedBoards.length}</span></div>
      <div class="table-container">
        <table class="table boards-data-table">
          ${tableHeader}
          <tbody>${generateRows(completedBoards)}</tbody>
        </table>
      </div>
    </div>
  `;

  // ✅ Attach click event to open CRM tab when clicking a board name
  document.querySelectorAll(".board-name").forEach((cell) => {
    cell.addEventListener("click", (e) => {
      const row = e.currentTarget.closest("tr");
      const boardId = row.getAttribute("data-guid") || ""; // use GUID or ID
      const board = boards.find((b) => b.guid === boardId) || {};
      const boardCode = board.board_id || boardId;
      const boardName = board.board_name || "";

      window.location.hash = `#/time-projects?id=${encodeURIComponent(
        projectId
      )}&tab=crm&board=${encodeURIComponent(
        boardCode
      )}&boardName=${encodeURIComponent(boardName)}`;
    });
  });

  // Attach status change events
  document.querySelectorAll(".board-status-select").forEach((select) => {
    select.addEventListener("click", (e) => e.stopPropagation());
    select.addEventListener("change", async (e) => {
      e.stopPropagation();
      const el = e.currentTarget;
      const guid = (el.getAttribute("data-guid") || "").trim();
      const previous = el.getAttribute("data-current-status") || "Active";
      const nextStatus = el.value;

      if (!guid || !nextStatus || nextStatus === previous) {
        el.value = previous;
        return;
      }

      el.setAttribute("disabled", "disabled");
      try {
        const res = await fetch(`${API_ROOT}/api/boards/${encodeURIComponent(guid)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: nextStatus }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.success === false) {
          throw new Error(out.error || "Failed to update board status");
        }
        await fetchBoards(projectId, canManage);
      } catch (err) {
        alert(err?.message || "Failed to update board status");
        el.value = previous;
        el.removeAttribute("disabled");
      }
    });
  });

  if (canManage) {
    document.querySelectorAll(".board-edit").forEach((btn) =>
      btn.addEventListener("click", (e) => {
        e.stopPropagation(); // prevent triggering CRM navigation
        const guid = e.currentTarget.dataset.guid;
        const board = boards.find((b) => b.guid === guid);
        showBoardModal(projectId, board);
      })
    );

    document.querySelectorAll(".board-delete").forEach((btn) =>
      btn.addEventListener("click", async (e) => {
        e.stopPropagation();
        const guid = e.currentTarget.dataset.guid;
        if (!confirm("Delete this board?")) return;
        try {
          const res = await fetch(
            `${API_ROOT}/api/boards/${guid}`,
            { method: "DELETE" }
          );
          const data = await res.json();

          if (res.ok && data.success) {
            alert("✅ Board deleted");
            fetchBoards(projectId, canManage);
          } else {
            alert("❌ " + (data.error || "Delete failed"));
          }
        } catch (err) {
          console.error("Error deleting board:", err);
        }
      })
    );
  }
  //   });
  // }
}

function showBoardModal(projectId, board = null) {
  const isEdit = !!board;

  const formHtml = `
    <div class="modal-form modern-form leave-form board-form-v2">
      <div class="form-section">
        <div class="form-section-header">
          <div>
            <p class="form-eyebrow">Board</p>
            <h3>${isEdit ? "Edit board" : "Add board"}</h3>
          </div>
          <p class="form-section-copy">Create and organize boards within the project for task tracking.</p>
        </div>
        <div class="form-grid two-col">
          <div class="form-field with-icon" style="grid-column:1 / -1;">
            <label class="form-label" for="bd-name">Board Name</label>
            <div class="input-wrapper">
              <i class="fa-solid fa-chalkboard"></i>
              <input class="input-control" type="text" id="bd-name" placeholder="Enter board name" />
            </div>
          </div>

          <div class="form-field" style="grid-column:1 / -1;">
            <label class="form-label" for="bd-desc">Board Description</label>
            <textarea class="input-control" id="bd-desc" rows="3"></textarea>
          </div>
        </div>
      </div>
    </div>
  `;

  renderModal(isEdit ? "Edit Board" : "Add Board", formHtml, "bd-save");

  // Prefill if editing
  if (isEdit) {
    document.getElementById("bd-name").value = board.board_name || "";
    document.getElementById("bd-desc").value = board.board_description || "";
  }

  // Save logic
  document.getElementById("bd-save").onclick = async () => {
    const payload = {
      board_name: document.getElementById("bd-name").value.trim(),
      board_description: document.getElementById("bd-desc").value.trim(),
    };

    if (!payload.board_name) {
      alert("⚠️ Please enter a board name");
      return;
    }

    try {
      let url, method;

      if (isEdit) {
        url = `${API_ROOT}/api/boards/${board.guid}`;
        method = "PATCH";
      } else {
        url = `${API_ROOT}/api/projects/${projectId}/boards`;
        method = "POST";
      }

      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json();

      if (res.ok && data.success) {
        alert(isEdit ? "✅ Board updated!" : "✅ Board added!");
        closeModal();
        fetchBoards(projectId);
      } else {
        alert("❌ " + (data.error || "Failed to save board"));
      }
    } catch (err) {
      console.error("Error saving board:", err);
      alert("⚠️ Server error. Check console.");
    }
  };
}
async function deleteBoard(guid, projectId) {
  if (!confirm("🗑️ Are you sure you want to delete this board?")) return;

  try {
    const res = await fetch(`${API_ROOT}/api/boards/${guid}`, {
      method: "DELETE",
    });
    const data = await res.json();

    if (res.ok && data.success) {
      alert("✅ Board deleted");
      fetchBoards(projectId);
    } else {
      alert("❌ " + (data.error || "Delete failed"));
    }
  } catch (err) {
    console.error("Error deleting board:", err);
    alert("⚠️ Server or network issue");
  }
}

// ---------- CRM: dynamic columns (replace the old CRM_COLS + crmTab block) ----------
// -----------------------------------------------
// DEFAULT COLUMNS (never disappear)
// -----------------------------------------------
const DEFAULT_COLS = ["New", "In Progress", "Hold", "Completed"];
// make columns available globally for task details/status selects
if (typeof window !== "undefined") {
  window.GLOBAL_CRM_COLS = DEFAULT_COLS;
}

function getDefaultColor(name) {
  switch (name.trim().toLowerCase()) {
    case "new":
      return "linear-gradient(180deg, #4a5568 0%, #718096 100%)"; // dark to medium grey gradient
    case "in progress":
      return "linear-gradient(180deg, #d69e2e 0%, #f6e05e 100%)"; // dark yellow to light yellow gradient
    case "hold":
      return "linear-gradient(180deg, #c53030 0%, #fc8181 100%)"; // dark red to light red gradient
    case "completed":
      return "linear-gradient(180deg, #38a169 0%, #68d391 100%)"; // dark green to light green gradient
    default:
      return "linear-gradient(180deg, #4a5568 0%, #718096 100%)"; // default grey gradient
  }
}

async function fetchProjectTasks(projectId, boardId = "") {
  try {
    const qs = boardId ? `?board_id=${encodeURIComponent(boardId)}` : "";
    const res = await fetchWithTimeout(`${API_BASE}/api/projects/${projectId}/tasks${qs}`);
    const data = await readJson(res);
    if (!res.ok || !data.success) {
      throw new Error(data.error || "Failed to load tasks");
    }
    return data.tasks || [];
  } catch (err) {
    console.error("fetchProjectTasks error:", err);
    return { error: err.message || "Failed to load tasks" };
  }
}

// -----------------------------------------------
// CRM TAB (Kanban)
// -----------------------------------------------
const crmTab = async (project) => {
  const boardParam =
    new URLSearchParams(window.location.hash.split("?")[1] || "").get(
      "board"
    ) || "General";

  const tasksResult = await fetchProjectTasks(project.id, boardParam);
  if (tasksResult.error) {
    return `<div class="placeholder-text">Failed to load tasks: ${tasksResult.error}</div>`;
  }
  const tasks = (Array.isArray(tasksResult) ? tasksResult : []).filter((t) => {
    const pid = String(t.project_id || t.projectId || t.project || '').trim().toUpperCase();
    return pid === String(project.id || '').trim().toUpperCase();
  });

  // Resolve board name for display and matching
  const boardName =
    new URLSearchParams(window.location.hash.split("?")[1] || "").get(
      "boardName"
    ) || boardParam;
  const resolvedBoardName = boardName;

  // Fetch columns from database
  let cols = [];
  let colColors = {};
  
  try {
    const res = await fetch(`${API_BASE}/api/projects/${project.id}/columns?board=${encodeURIComponent(boardParam || "")}`);
    if (res.ok) {
      const data = await res.json();
      if (data.success && data.columns) {
        // Extract column names and colors from database
        cols = data.columns.map(col => col.name);
        colColors = {};
        data.columns.forEach(col => {
          colColors[col.name] = col.color || "#e5e7eb";
        });
      }
    }
  } catch (error) {
    console.error("Failed to fetch columns from database:", error);
  }
  
  // Always keep base workflow columns visible; append any custom DB columns.
  const mergedCols = [...DEFAULT_COLS];
  cols.forEach((col) => {
    const exists = mergedCols.some((baseCol) => baseCol.toLowerCase() === String(col || "").toLowerCase());
    if (!exists) {
      mergedCols.push(col);
    }
  });
  cols = mergedCols;

  cols.forEach((col) => {
    if (!colColors[col]) {
      colColors[col] = getDefaultColor(col);
    }
  });
  
  // Update global columns reference
  if (typeof window !== "undefined") {
    window.GLOBAL_CRM_COLS = cols;
  }
  const grouped = cols.map((col) => ({
    name: col,
    color: colColors[col] || getDefaultColor(col),
    items: tasks.filter((t) => {
      const statusMatches = (t.task_status || "").toLowerCase() === col.toLowerCase();
      const boardId = (t.board_id || "").trim();
      const boardNameField = (t.board_name || "").trim();
      const boardDisplayName = boardNameField || boardId;

      // Accept tasks that explicitly match the current board id or name.
      // Fallback: tasks without a board assignment only appear on the default "General" board.
      const boardMatches =
        (boardId && boardId === boardParam) ||
        (boardNameField && (boardNameField === boardParam || boardNameField === boardName)) ||
        (!boardId && !boardNameField && boardParam.toLowerCase() === "general");

      // Extra guard: ensure task project matches the current project even if upstream data is noisy
      const projectMatches = String(t.project_id || t.projectId || t.project || "").toUpperCase() === String(project.id || "").toUpperCase();

      // Preserve board name for rendering in cards if available
      if (!t.board_name && boardDisplayName) {
        t.board_name = boardDisplayName;
      }

      return statusMatches && boardMatches && projectMatches;
    }),
  }));

  const listsHtml = grouped
    .map((col) => {
      const bg = col.color;
      const itemsHtml = col.items.length
        ? col.items.map((t, idx) => taskCardHtml(t, idx, project.id)).join("")
        : `<div class="placeholder-text" style="color:rgba(255,255,255,0.7);">No tasks</div>`;

      return `
      <div class="kan-list" data-col="${col.name}" style="background:${bg}; border:none; position:relative; box-shadow:0 2px 8px rgba(0,0,0,0.1);">
        <div class="kan-head" style="display:flex; justify-content:space-between; align-items:center; color:white; padding:12px 16px;">
          <strong style="font-size:14px; font-weight:600;">${col.name}</strong>
          <div style="display:flex; align-items:center; gap:8px;">
            <span class="badge" style="background:rgba(255,255,255,0.2); color:white;">${col.items.length}</span>
            <button class="delete-col-btn" onclick="deleteColumn('${project.id}', '${col.name}', ${col.items.length})" ${col.items.length ? 'disabled' : ''} style="background:none; border:none; color:${col.items.length ? 'rgba(255,255,255,0.4)' : 'rgba(255,255,255,0.8)'}; cursor:${col.items.length ? 'not-allowed' : 'pointer'}; padding:2px; font-size:14px;" title="${col.items.length ? 'Move tasks out before deleting' : 'Delete column'}">
              <i class="fa-solid fa-trash"></i>
            </button>
          </div>
        </div>
        <div class="kan-list-body" style="padding:0 16px 16px;">
          ${itemsHtml}
        </div>
      </div>
    `;
    })
    .join("");

  // Add Plus button for creating new column
  const addColumnButton = `
    <div class="kan-list add-column-btn" onclick="showAddColumnModal('${project.id}', '${boardParam}')" style="background:transparent; border:2px dashed #cbd5e1; display:flex; align-items:center; justify-content:center; cursor:pointer; transition:all 0.3s ease;">
      <div style="text-align:center; color:#64748b;">
        <i class="fa-solid fa-plus" style="font-size:24px; margin-bottom:8px; display:block;"></i>
        <span style="font-size:14px; font-weight:500;">Add Column</span>
      </div>
    </div>
  `;

  return `
    <div class="board-header" style="margin-bottom:10px; font-weight:700; color:#0f172a;">
      Board: ${resolvedBoardName}
    </div>
    <div class="kan-wrap">
      ${listsHtml}
      ${addColumnButton}
    </div>
    <style>
      .add-column-btn:hover {
        background: #f8fafc !important;
        border-color: #94a3b8 !important;
        transform: scale(1.02);
      }
      .add-column-btn:hover i,
      .add-column-btn:hover span {
        color: #475569 !important;
      }
      .delete-col-btn:hover {
        background: rgba(220, 38, 38, 0.1) !important;
        border-radius: 4px;
      }
      .kan-head {
        padding-right: 8px;
      }
      .kan-list {
        min-width: 260px;
        width: 260px;
        max-height: calc(100vh - 240px);
        min-height: 460px;
        display: flex;
        flex-direction: column;
      }
      .kan-list-body {
        flex: 1;
        min-height: 0;
        overflow-y: auto;
        overflow-x: hidden;
        scrollbar-width: thin;
      }
      .add-column-btn {
        min-height: 460px;
        max-height: calc(100vh - 240px);
      }
    </style>
  `;
};

// ==========================
// Add Column Modal
// ==========================
function showAddColumnModal(projectId, boardParam) {
  const formHTML = `
    <style>
      #add-column-form-fields { display:flex; flex-direction:column; gap:18px; }
      #add-column-form-fields .ac-field { display:flex; flex-direction:column; gap:6px; }
      #add-column-form-fields .ac-field label { font-weight:600; font-size:0.9rem; color: var(--text-primary, #0f172a); }
      #add-column-form-fields .ac-field input[type="text"] {
        padding:10px 14px;
        border-radius:10px;
        border:1px solid var(--border-color, #d1d5db);
        background: var(--surface-color, #fff);
        color: var(--text-primary, #0f172a);
        font-size:0.95rem;
        width:100%;
        box-sizing:border-box;
      }
      #add-column-form-fields .ac-field input[type="text"]:focus {
        outline:none;
        border-color:#2563eb;
        box-shadow:0 0 0 3px rgba(37,99,235,0.15);
      }
      #add-column-form-fields .ac-color-row { display:flex; align-items:center; gap:10px; }
      #add-column-form-fields .ac-color-row input[type="color"] {
        width:48px;
        height:40px;
        padding:2px;
        border-radius:8px;
        border:1px solid var(--border-color, #d1d5db);
        cursor:pointer;
        background: var(--surface-color, #fff);
        flex-shrink:0;
      }
      #add-column-form-fields .ac-color-row input[type="text"] { flex:1; }
      #add-column-form-fields small { color:#64748b; font-size:0.8rem; }
    </style>
    <div id="add-column-form-fields">
      <div class="ac-field">
        <label for="col-name">Column Name</label>
        <input type="text" id="col-name" placeholder="Enter column name (e.g., 'In Review')" maxlength="50" />
        <small>Choose a name for your new status column</small>
      </div>
      <div class="ac-field">
        <label for="col-color">Background Color</label>
        <div class="ac-color-row">
          <input type="color" id="col-color" value="#e5e7eb" />
          <input type="text" id="col-color-text" value="#e5e7eb" placeholder="#e5e7eb" />
        </div>
        <small>Choose a background color for this column</small>
      </div>
    </div>
  `;
  
  renderModal("Add New Column", formHTML, "col-add-submit", "normal", "Add Column");
  
  const form = document.getElementById("modal-form");
  if (form) {
    form.addEventListener("submit", handleAddColumn);
  }
  
  // Sync color inputs
  const colorPicker = document.getElementById("col-color");
  const colorText = document.getElementById("col-color-text");
  
  colorPicker.addEventListener("input", (e) => {
    colorText.value = e.target.value;
  });
  
  colorText.addEventListener("input", (e) => {
    if (/^#[0-9A-F]{6}$/i.test(e.target.value)) {
      colorPicker.value = e.target.value;
    }
  });
  
  // Focus on the input field
  setTimeout(() => {
    const input = document.getElementById("col-name");
    if (input) {
      input.focus();
      input.select();
    }
  }, 100);
}

async function handleAddColumn(e) {
  e.preventDefault();
  const columnName = document.getElementById("col-name").value.trim();
  const columnColor = document.getElementById("col-color").value;
  
  if (!columnName) {
    alert("Please enter a column name");
    return;
  }
  
  // Check if column already exists
  const currentHash = window.location.hash;
  const params = new URLSearchParams(currentHash.split("?")[1]);
  const projectId = params.get("id");
  const boardId = params.get("board") || "";
  
  try {
    // Save to database
    const res = await fetch(`${API_BASE}/api/projects/${projectId}/columns`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        column_name: columnName,
        column_color: columnColor,
        board_id: boardId
      })
    });
    
    const data = await res.json();
    
    if (!res.ok || !data.success) {
      throw new Error(data.error || "Failed to add column");
    }
    
    closeModal();
    
    // Refresh the CRM tab
    const project = { id: projectId };
    crmTab(project).then(html => {
      const crmContainer = document.getElementById("crm-container");
      if (crmContainer) {
        crmContainer.innerHTML = html;
        enableDragDrop(projectId);
        wireCrmTaskControls(projectId);
      }
    });
    
  } catch (error) {
    console.error("Error adding column:", error);
    alert("Failed to add column: " + error.message);
  }
}

// Make showAddColumnModal globally accessible
if (typeof window !== "undefined") {
  window.showAddColumnModal = showAddColumnModal;
}

// ==========================
// Delete Column Function
// ==========================
function deleteColumn(projectId, columnName, itemCount = 0) {
  if (itemCount > 0) {
    alert("Column has tasks, move them first before deleting.");
    return;
  }

  if (!confirm(`Are you sure you want to delete the column "${columnName}"? Any tasks in this column will remain but won't be visible until moved to another column.`)) {
    return;
  }
  
  const currentHash = window.location.hash;
  const params = new URLSearchParams(currentHash.split("?")[1]);
  const boardId = params.get("board") || "";
  
  // Delete from database
  fetch(`${API_BASE}/api/projects/${projectId}/columns`, {
    method: "DELETE",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      name: columnName,
      board: boardId
    })
  })
  .then(res => res.json())
  .then(data => {
    if (!data.success) {
      throw new Error(data.error || "Failed to delete column");
    }
    
    // Refresh the CRM tab
    const project = { id: projectId };
    crmTab(project).then(html => {
      const crmContainer = document.getElementById("crm-container");
      if (crmContainer) {
        crmContainer.innerHTML = html;
        enableDragDrop(projectId);
        wireCrmTaskControls(projectId);
      }
    });
  })
  .catch(error => {
    console.error("Error deleting column:", error);
    alert("Failed to delete column: " + error.message);
  });
}

// Make deleteColumn globally accessible
if (typeof window !== "undefined") {
  window.deleteColumn = deleteColumn;
}

function attachCRMEventHandlers(projectId) {
  // Reattach dropdown and buttons
  const dd = document.getElementById("crm-add-dd");
  const menu = document.getElementById("crm-add-menu");
  
  if (dd && menu) {
    dd.onclick = (e) => {
      e.stopPropagation();
      menu.style.display = menu.style.display === "none" ? "block" : "none";
    };
    
    menu.querySelectorAll(".dropdown-item").forEach(btn =>
      btn.addEventListener("click", (e) => {
        const type = e.currentTarget.dataset.type;
        showTaskModal(projectId, "New", type);
        menu.style.display = "none";
      })
    );
  }
}

function handleCardDelete(evt, taskId, projectId) {
  if (evt && typeof evt.stopPropagation === "function") evt.stopPropagation();
  if (!getProjectAccess().canManage) {
    alert("Only project admins/managers can delete tasks.");
    return;
  }
  deleteTask(taskId, projectId);
}

function taskCardHtml(t, index, projectId) {
  const { canManage } = getProjectAccess();
  const taskTitle = escapeHtml(t.task_name || "Untitled Task");
  const taskNumber = index + 1;
  const dueDate = t.due_date ? new Date(t.due_date) : null;
  const taskId = String(t.task_id || "").trim().toUpperCase();
  const taskType = String(t.task_type || t.type || "").trim().toLowerCase();
  const isBug = taskType === "bug" || taskId.startsWith("BUG");
  const workItemIcon = isBug
    ? '<span class="task-bug-pill" title="Bug">Bug</span>'
    : "";

  // 🔹 Assignee initials (max 2)
  const assignedPeople = (t.assigned_to || "")
    .split(",")
    .map((name) => {
      let cleanName = name.trim();
      if (cleanName.includes(":")) cleanName = cleanName.split(":")[1].trim();
      return cleanName.toUpperCase();
    })
    .filter(Boolean)
    .map((n) => {
      const parts = n.split(" ");
      const initials =
        parts.length >= 2 ? parts[0][0] + parts[1][0] : n.slice(0, 2); // force 2 letters

      return `<span class="asg">${initials}</span>`;
    })
    .join("");

  // 🔹 Due date style
  let dueColor = "green";
  if (dueDate) {
    const today = new Date();
    const diffDays = Math.ceil((dueDate - today) / (1000 * 60 * 60 * 24));

    if (diffDays < 0) dueColor = "red";
    else if (diffDays <= 1) dueColor = "orange";
  }

  const dueString = dueDate
    ? dueDate.toLocaleDateString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
    })
    : "—";

  // Format due time if available
  const dueTimeString = t.due_time ? t.due_time : null;

  return `
    <div class="kan-card modern" draggable="true" data-id="${t.guid}" style="background:var(--surface-color) !important; border-radius:8px; margin-bottom:8px; box-shadow:0 1px 3px rgba(0,0,0,0.1); border:1px solid var(--border-color); position:relative;">
      <div class="card-top" style="padding:12px; display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
        <span class="card-title" style="color:var(--text-primary) !important; font-size:14px; line-height:1.4;"><strong>${workItemIcon}${taskNumber ? taskNumber + ". " : ""}${taskTitle}</strong></span>
        ${
          canManage
            ? `<button class="task-del-btn" title="Delete task" onclick="handleCardDelete(event, '${t.guid}', '${projectId}')" style="background:transparent; border:none; color:#9ca3af; cursor:pointer; padding:2px;">
          <i class="fa-solid fa-trash"></i>
        </button>`
            : ""
        }
      </div>

      <div class="card-mid" style="padding:0 12px;">
        <div class="assignees">${assignedPeople || ""}</div>
      </div>
      
      <div class="task-separator" style="height:1px; background:rgba(0,0,0,0.1); margin:8px 12px;"></div>

      <div class="card-bottom" style="padding:0 12px 12px; display:flex; justify-content:flex-end; gap:6px; flex-wrap:wrap;">
        <span class="due-pill ${dueColor}" style="font-size:12px; padding:2px 8px; border-radius:12px; background:${dueColor === 'red' ? '#fee2e2' : dueColor === 'orange' ? '#fed7aa' : '#dcfce7'}; color:${dueColor === 'red' ? '#dc2626' : dueColor === 'orange' ? '#ea580c' : '#16a34a'};">${dueString}</span>
        ${dueTimeString ? `<span class="due-time-pill" style="font-size:12px; padding:2px 8px; border-radius:12px; background:#e0e7ff; color:#4338ca;"><i class="fa-solid fa-clock" style="font-size:10px; margin-right:4px;"></i>${dueTimeString}</span>` : ''}
      </div>
    </div>
  `;
}

const enableDragDrop = (projectId, boardId) => {
  const lists = document.querySelectorAll(".kan-list");

  lists.forEach((list) => {
    // Allow dropping
    list.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      list.classList.add("drop-active");
    });

    list.addEventListener("dragleave", () => {
      list.classList.remove("drop-active");
    });

    // Handle drop
    list.addEventListener("drop", async (e) => {
      e.preventDefault();
      list.classList.remove("drop-active");

      const cardId = e.dataTransfer.getData("text/plain");
      const newCol = list.getAttribute("data-col").trim();
      const card = document.querySelector(`.kan-card[data-id="${cardId}"]`);
      const currentCol = card
        ?.closest(".kan-list")
        ?.getAttribute("data-col")
        ?.trim();

      if (!card || !newCol || !currentCol) return;
      if (currentCol === newCol) return;

      // Move visually
      const targetBody = list.querySelector(".kan-list-body") || list;
      targetBody.appendChild(card);
      card.classList.add("drop-animate");
      setTimeout(() => card.classList.remove("drop-animate"), 400);

      // Update backend
      const res = await moveTask(projectId, cardId, newCol);
      if (res.success) {
        console.log(`✅ Task moved to ${newCol}`);
        setTimeout(() => renderProjectDetails(projectId, "crm"), 300);
      } else {
        alert("❌ Move failed: " + (res.error || "Unknown error"));
      }
    });
  });

  // Draggable cards
  const cards = document.querySelectorAll(".kan-card");

  cards.forEach((card) => {
    // Drag start
    card.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", card.dataset.id);
      e.dataTransfer.effectAllowed = "move";

      // 🔥 Custom drag ghost so cursor NEVER disappears on white card
      const dragGhost = document.createElement("div");
      dragGhost.style.width = "140px";
      dragGhost.style.height = "40px";
      dragGhost.style.background = "rgba(0,0,0,0.45)";
      dragGhost.style.borderRadius = "6px";
      dragGhost.style.position = "absolute";
      dragGhost.style.top = "-1000px"; // hide it
      document.body.appendChild(dragGhost);

      e.dataTransfer.setDragImage(dragGhost, 70, 20);

      card.classList.add("dragging");

      setTimeout(() => dragGhost.remove(), 30);
    });

    // Drag end
    card.addEventListener("dragend", () => {
      card.classList.remove("dragging");
    });

    // Click to open details
    card.addEventListener("click", (e) => {
      const taskId = card.dataset.id;
      if (taskId) openTaskDetailsPage(projectId, taskId);
    });
  });
  enableHorizontalAutoScroll();
  enableVerticalAutoScroll();
};
function enableVerticalAutoScroll() {
  let isDragging = false;
  let rafId = null;
  let currentScrollTarget = null;
  let pendingDelta = 0;

  // Optional debug — set to true to see logs
  const DEBUG = false;

  // Utility: find the nearest scrollable ancestor under the point
  function findScrollableAtPoint(x, y) {
    let el = document.elementFromPoint(x, y);
    if (!el) return document.scrollingElement || document.body;

    while (el && el !== document.body) {
      const style = window.getComputedStyle(el);
      const overflowY = style.overflowY;
      const canScroll =
        el.scrollHeight > el.clientHeight &&
        (overflowY === "auto" ||
          overflowY === "scroll" ||
          overflowY === "overlay");
      if (canScroll) return el;
      el = el.parentElement;
    }
    // fallback to the app-area or page scroll
    return (
      document.querySelector("#app-content") ||
      document.querySelector(".page-body") ||
      document.scrollingElement ||
      document.body
    );
  }

  function applyScroll() {
    if (!isDragging) {
      pendingDelta = 0;
      currentScrollTarget = null;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      return;
    }

    if (pendingDelta !== 0 && currentScrollTarget) {
      // Use scrollBy so browsers maintain scroll behavior
      try {
        currentScrollTarget.scrollBy({
          top: pendingDelta,
          left: 0,
          behavior: "auto",
        });
      } catch (err) {
        // fallback for older browsers
        currentScrollTarget.scrollTop += pendingDelta;
      }
      if (DEBUG) console.log("v-scroll", currentScrollTarget, pendingDelta);
      // decay/pause rather than continuous accumulation
      pendingDelta = 0;
    }

    rafId = requestAnimationFrame(applyScroll);
  }

  document.addEventListener("dragstart", () => {
    isDragging = true;
    if (!rafId) applyScroll();
  });

  document.addEventListener("dragend", () => {
    isDragging = false;
  });

  document.addEventListener(
    "dragover",
    (e) => {
      if (!isDragging) return;

      // determine best scroll container under cursor
      const scrollTarget = findScrollableAtPoint(e.clientX, e.clientY);
      currentScrollTarget = scrollTarget;

      // zone sizes and speed tuning
      const topZone = 120;
      const bottomZone = 120;
      const maxSpeed = 28; // px per frame (tweakable)

      // compute mouse relative to scrollTarget rect
      const rect = scrollTarget.getBoundingClientRect();
      const y = e.clientY;

      let scrollAmount = 0;

      // if pointer near top of scroll container -> scroll up
      if (y < rect.top + topZone) {
        const pct = (rect.top + topZone - y) / topZone;
        scrollAmount = -Math.min(maxSpeed, Math.ceil(pct * maxSpeed));
      }
      // if near bottom -> scroll down
      else if (y > rect.bottom - bottomZone) {
        const pct = (y - (rect.bottom - bottomZone)) / bottomZone;
        scrollAmount = Math.min(maxSpeed, Math.ceil(pct * maxSpeed));
      }

      // accumulate delta for rAF to apply (keeps scrolling smooth)
      pendingDelta += scrollAmount;

      // prevent default to allow drop targets to receive events
      e.preventDefault();
    },
    { passive: false }
  );
}


// ============================
// 📌 Auto-scroll while dragging
// ============================
function enableHorizontalAutoScroll() {
  const wrap = document.querySelector(".kan-wrap");
  if (!wrap) return;

  let scrollSpeed = 15;

  wrap.addEventListener("dragover", (e) => {
    const bounding = wrap.getBoundingClientRect();
    const x = e.clientX;

    const leftEdge = bounding.left + 80; // 80px from left
    const rightEdge = bounding.right - 80; // 80px from right

    if (x < leftEdge) {
      wrap.scrollLeft -= scrollSpeed; // scroll left
    } else if (x > rightEdge) {
      wrap.scrollLeft += scrollSpeed; // scroll right
    }
  });
}

// ==========================
// ✅ Move Task (PATCH Status)
// ==========================
async function moveTask(projectId, taskId, newCol) {
  try {
    const payload = { task_status: newCol };

    const res = await fetch(`${API_ROOT}/api/tasks/${taskId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await res.json();
    return data;
  } catch (err) {
    console.error("moveTask error:", err);
    return { success: false, error: err.message };
  }
}

// ==========================
// Add New Task Modal
// ==========================
function showTaskModal(projectId, defaultStatus = "New", workItemType = "Task") {
  if (!getProjectAccess().canManageTasks) {
    alert("You don't have permission to create project tasks.");
    return;
  }
  const currentHash = window.location.hash;
  const params = new URLSearchParams(currentHash.split("?")[1]);
  const boardParam = params.get("board") || "General";
  const boardName = params.get("boardName") || boardParam;

  // ✅ Redirect to full page form instead of modal
  renderTaskFormPage(projectId, boardParam, defaultStatus, workItemType);
}
// this fun for multi select for assigned to
function initMultiSelect(elementId, items) {
  const wrapper = document.getElementById(elementId);
  const selectedContainer = wrapper.querySelector(".selected-items");
  const dropdown = wrapper.querySelector(".dropdown");
  const search = wrapper.querySelector(".search-input");

  let selected = [];

  wrapper.addEventListener("click", () => {
    dropdown.style.display = "block";
    search.focus();
  });

  document.addEventListener("click", (e) => {
    if (!wrapper.contains(e.target)) dropdown.style.display = "none";
  });

  function renderDropdown(filter = "") {
    dropdown.innerHTML = "";
    items
      .filter((i) => (i.name || '').toLowerCase().includes(filter.toLowerCase()))
      .forEach((i) => {
        const div = document.createElement("div");
        div.textContent = i.name;
        div.addEventListener("click", () => toggleItem(i));
        dropdown.appendChild(div);
      });
  }

  function toggleItem(item) {
    if (selected.some((s) => s.id === item.id)) {
      selected = selected.filter((s) => s.id !== item.id);
    } else {
      selected.push(item);
    }
    renderSelected();
  }

  function renderSelected() {
    selectedContainer.innerHTML = "";

    selected.forEach((s) => {
      const tag = document.createElement("div");
      tag.className = "selected-tag";
      tag.innerHTML = `${s.name} <span data-id="${s.id}">×</span>`;

      tag.querySelector("span").addEventListener("click", () => {
        selected = selected.filter((x) => x.id !== s.id);
        renderSelected();
      });

      selectedContainer.appendChild(tag);
    });
  }

  search.addEventListener("input", (e) => {
    renderDropdown(e.target.value);
  });

  renderDropdown();

  return {
    getSelected: () => selected,
    addSelected: (item) => {
      if (!selected.some((s) => s.id === item.id)) {
        selected.push(item);
        const selectedContainer = wrapper.querySelector(".selected-items");
        renderSelected();
      }
    },
  };
}

function renderTaskFormPage(projectId, boardName, defaultStatus = "New", workItemType = "Task") {
  // Resolve board identifier safely from URL or fallback to provided name/General
  const params = new URLSearchParams(window.location.hash.split("?")[1] || "");
  const boardParamRaw = params.get("board") || boardName || "General";
  const boardNameRaw = params.get("boardName") || boardName || boardParamRaw;
  const boardParam = decodeURIComponent(boardParamRaw);
  const resolvedBoardName = decodeURIComponent(boardNameRaw);
  const normalizedWorkItemType = String(workItemType || "Task").trim().toLowerCase() === "bug" ? "Bug" : "Task";
  const app = document.getElementById("app-content");

  app.innerHTML = `
    <div class="card" style="max-width:900px; margin:0 auto; padding:24px 28px; border-radius:24px;">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <h2 style="margin:0;">Add New Task</h2>
        <button id="task-back" class="btn btn-light" style="border-radius:999px; padding:0.45rem 1.1rem;">← Back</button>
      </div>
      <hr style="margin:12px 0;">
      <div class="modal-form modern-form task-form">
        <div class="form-section">
          <div class="form-section-header">
            <div>
              <p class="form-eyebrow">Task</p>
              <h3>Task Details</h3>
            </div>
          </div>
          <div class="form-grid two-col">
            <div class="form-field" style="grid-column:1 / -1;">
              <label class="form-label" for="tk-name">Title *</label>
              <input class="input-control" id="tk-name" type="text" placeholder="Enter task title" required />
            </div>

            <div class="form-field" style="grid-column:1 / -1;">
              <label class="form-label" for="tk-desc">Description</label>
              <textarea class="input-control" id="tk-desc" rows="3" placeholder="Task description"></textarea>
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-workitemtype">Work Item Type</label>
              <select class="input-control" id="tk-workitemtype">
                <option value="Task" ${normalizedWorkItemType === "Task" ? "selected" : ""}>Task</option>
                <option value="Bug" ${normalizedWorkItemType === "Bug" ? "selected" : ""}>Bug</option>
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-version">Version</label>
              <select class="input-control" id="tk-version">
                <option value="${boardParam}">${resolvedBoardName || boardParam}</option>
              </select>
            </div>

            <div class="form-field" style="grid-column:1 / -1;">
              <label class="form-label" for="assignedTo">Assigned To</label>
              <div class="multi-select" id="assignedTo">
                <div class="selected-items"></div>
                <input 
                  type="text" 
                  placeholder="Touch to select users…" 
                  class="search-input" 
                />
                <div class="dropdown"></div>
              </div>
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-priority">Priority</label>
              <select class="input-control" id="tk-priority">
                <option>Low</option>
                <option selected>Medium</option>
                <option>High</option>
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-status">Status</label>
              <select class="input-control" id="tk-status" disabled>
                <option>${defaultStatus}</option>
              </select>
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-assigneddate">Assigned Date</label>
              <input class="input-control" type="date" id="tk-assigneddate" />
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-due">Due Date</label>
              <input class="input-control" type="date" id="tk-due" />
            </div>

            <div class="form-field">
              <label class="form-label" for="tk-duetime">Due Time</label>
              <input class="input-control" type="time" id="tk-duetime" />
            </div>
          </div>
        </div>
        <div style="display:flex; justify-content:flex-end; gap:12px; margin-top:24px;">
          <button type="button" id="tk-cancel" class="btn btn-secondary">Cancel</button>
          <button type="submit" form="task-form" class="btn btn-primary">Save Task</button>
        </div>
      </div>
    </div>
  `;

  // =========================
  // ✅ DATE VALIDATION (UI)
  // =========================
  const today = new Date().toISOString().split("T")[0];

  const assignedInput = document.getElementById("tk-assigneddate");
  assignedInput.setAttribute("min", today);
  assignedInput.value = today; // auto-set today
  assignedInput.readOnly = true; // ❌ user cannot change date

  document.getElementById("tk-due").setAttribute("min", today);

  // Native time input is used for Due Time instead of Flatpickr

  // =========================
  // Load Contributors
  // =========================
  // ---- NEW MULTI-SELECT FOR ASSIGNED TO ----
  async function populateContributorsDropdown() {
    try {
      const res = await fetch(
        `${PROJECTS_API}/${projectId}/contributors`
      );
      const data = await res.json();

      if (!res.ok || !data.contributors) return;

      // Convert contributors into usable format
      const contributors = data.contributors
        .map((c) => ({
          id: c.employee_id || c.employeeId,
          name: c.employee_name || c.employeeName || c.employee_id || c.employeeId || '',
        }))
        .filter((c) => c.id && c.name);

      // Initialize multi-select
      const assignedSelect = initMultiSelect("assignedTo", contributors);

      // Store selected getter globally so saving can access it
      window.getAssignedUsers = () => assignedSelect.getSelected();
    } catch (err) {
      console.error("Error fetching contributors:", err);
    }
  }

  populateContributorsDropdown();

  // =========================
  // Load Versions (boards), preselecting the one we arrived from
  // =========================
  (async function populateVersionsDropdown() {
    const versionSelect = document.getElementById("tk-version");
    if (!versionSelect) return;
    try {
      const res = await fetch(`${API_ROOT}/api/projects/${encodeURIComponent(projectId)}/boards`);
      const data = await res.json();
      if (!res.ok || !data.success || !Array.isArray(data.boards) || !data.boards.length) return;
      versionSelect.innerHTML = data.boards
        .map(
          (b) =>
            `<option value="${b.board_id}" ${b.board_id === boardParam ? "selected" : ""}>${b.board_name || b.board_id}</option>`
        )
        .join("");
    } catch (err) {
      console.error("Error fetching versions:", err);
    }
  })();

  // =========================
  // CANCEL
  // =========================
  document.getElementById("task-back").onclick = () => {
    window.location.hash = `#/time-projects?id=${encodeURIComponent(projectId)}`;
    renderProjectsWorkspace(projectId);
  };
  document.getElementById("tk-cancel").onclick = () =>
    document.getElementById("task-back").click();

  // =========================
  // SAVE TASK (with date rules)
  // =========================
  // Remove any existing task-form to prevent stale closures capturing old projectId
  const existingForm = document.getElementById("task-form");
  if (existingForm) {
    existingForm.remove();
  }
  const taskForm = document.createElement("form");
  taskForm.id = "task-form";
  taskForm.style.display = "none";
  document.body.appendChild(taskForm);
  
  taskForm.onsubmit = async (e) => {
    e.preventDefault();

    const startDate = document.getElementById("tk-assigneddate").value;
    const dueDate = document.getElementById("tk-due").value;

    if (startDate && startDate < today) {
      alert("⚠️ Start date cannot be before today.");
      return;
    }

    if (startDate && dueDate && dueDate < startDate) {
      alert("⚠️ Due date must be equal or greater than start date.");
      return;
    }

    // ✅ FIX — use your multi-select getter
    const assignedUsers = window.getAssignedUsers();
    // Store as "EMPID:Name" so backend can match by employee ID reliably
    const assignedTo = assignedUsers.map((u) => `${u.id}:${u.name}`).join(", ");

    const versionSelect = document.getElementById("tk-version");
    const boardIdValue = versionSelect && versionSelect.value ? versionSelect.value : boardParam;
    const boardNameValue =
      versionSelect && versionSelect.selectedOptions && versionSelect.selectedOptions[0]
        ? versionSelect.selectedOptions[0].textContent || boardParam
        : resolvedBoardName || boardParam;

    // Read selected work item type from dropdown
    const selectedWorkItemType = document.getElementById("tk-workitemtype").value;

    const dueTime = document.getElementById("tk-duetime").value || null;
    
    const payload = {
      task_name: document.getElementById("tk-name").value.trim(),
      task_description: document.getElementById("tk-desc").value.trim(),
      task_type: selectedWorkItemType,
      task_priority: document.getElementById("tk-priority").value,
      task_status: defaultStatus,
      assigned_to: assignedTo, // ✅ FIXED
      assigned_date: startDate,
      due_date: dueDate,
      due_time: dueTime,
      // Store both board id + human-readable name so tasks stay scoped to current board
      board_name: boardNameValue,
      board_id: boardIdValue,
    };

    const res = await fetch(
      `${API_ROOT}/api/projects/${projectId}/tasks`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );

    const data = await res.json();
    if (res.ok && data.success) {
      alert("✅ Task created successfully!");
      window.location.hash = `#/time-projects?id=${encodeURIComponent(projectId)}`;
      renderProjectsWorkspace(projectId);
    } else {
      alert("❌ Failed: " + (data.error || "Unknown error"));
    }
  };
}

// ==========================
// Delete Task
// ==========================
async function deleteTask(taskId, projectId) {
  if (!confirm("🗑️ Delete this task?")) return;
  const res = await fetch(`${API_ROOT}/api/tasks/${taskId}`, {
    method: "DELETE",
  });
  const data = await res.json();
  if (res.ok && data.success) {
    alert("✅ Deleted");
    renderProjectDetails(projectId, "crm");
  } else {
    alert("❌ " + (data.error || "Failed to delete"));
  }
}

async function openTaskDetailsPage(projectId, taskId) {
  const app = document.getElementById("app-content");

  const res = await fetch(`${API_BASE}/api/tasks/${taskId}`);
  if (!res.ok) {
    const txt = await res.text();
    app.innerHTML = `<div class="placeholder-text">Failed to load task: ${txt}</div>`;
    return;
  }

  const data = await res.json();
  const t = data.task || {};
  const dueTimeValue = String(t.due_time || "").slice(0, 5);

  app.innerHTML = `
    <div class="card" style="max-width:900px; margin:24px auto 32px; padding:24px;">
      <div style="display:flex; justify-content:space-between; align-items:center;">
        <h2>${escapeHtml(t.task_name || "")}</h2>
        <button id="tk-back" class="btn btn-light">← Back</button>
      </div>
      <hr>

      <h3 class="form-section-title">Task Information</h3>

      <div class="form-grid-2col" id="task-detail-form">

        <div class="task-detail-group full-col"><label>Task Title</label>
          <input id="td-title" value="${escapeHtml(
    t.task_name || ""
  )}" readonly class="readonly-input">
        </div>

        <div class="task-detail-group full-col"><label>Description</label>
          <textarea id="td-desc" readonly class="readonly-input">${escapeHtml(
    t.task_description || ""
  )}</textarea>
        </div>

        <div class="task-detail-group">
          <label>Assigned To</label>

          <div class="multi-select" id="assignedToEdit">
              <div class="selected-items"></div>
              <input type="text" placeholder="Touch to select users..." class="search-input" />
              <div class="dropdown"></div>
          </div>

        </div>


        <div class="task-detail-group">
          <label>Status</label>
          <select id="td-status" class="readonly-input" disabled>
            ${window.GLOBAL_CRM_COLS.map(
    (s) =>
      `<option value="${s}" ${(t.task_status || "").toLowerCase() === s.toLowerCase()
        ? "selected"
        : ""
      }>${s}</option>`
  ).join("")}
          </select>
        </div>

        

        <div class="task-detail-group"><label>Priority</label>
          <input id="td-priority" value="${escapeHtml(
    t.task_priority || ""
  )}" readonly class="readonly-input">
        </div>

        <div class="task-detail-group"><label>Due Date</label>
          <input type="date" id="td-due" value="${t.due_date || ""
    }" readonly class="readonly-input">
        </div>

        <div class="task-detail-group"><label>Due Time</label>
          <input type="time" id="td-duetime" value="${dueTimeValue || ""
    }" readonly class="readonly-input">
        </div>

      </div>

      <div style="display:flex; justify-content:flex-end; gap:10px; margin-top:20px;">
        <button id="td-edit" class="btn btn-primary">Edit</button>
        <button id="td-del" class="btn btn-danger">Delete</button>
      </div>
    </div>
  `;
  // // 🔐 L1 cannot edit/delete inside task details
  // const role = localStorage.getItem("role") || "L1";
  // if (role === "L1") {
  //   document.getElementById("td-edit")?.remove();
  //   document.getElementById("td-del")?.remove();
  // }
  // ------------------------------
  // Contributors dropdown
  // ------------------------------
  // Initialize multi-select (same component as Add Task)
  async function loadAssignedToMultiSelect() {
    try {
      const res = await fetch(
        `${API_ROOT}/api/projects/${projectId}/contributors`
      );
      const data = await res.json();

      const contributors = data.contributors.map((c) => ({
        id: c.employee_id || c.employeeId,
        name: c.employee_name || c.employeeName,
      }));

      // Pre-selected values (convert from CSV string)
      const pre = (t.assigned_to || "")
        .split(",")
        .map((x) => {
          let cleanName = x.trim();
          if (cleanName.includes(":")) cleanName = cleanName.split(":")[1].trim();
          return cleanName;
        })
        .filter((x) => x);

      const multi = initMultiSelect("assignedToEdit", contributors);

      // Pre-select existing contributors
      contributors.forEach((user) => {
        if (pre.includes(user.name)) {
          multi.addSelected(user);
        }
      });

      // Expose getter for save action
      window.getAssignedUsersEdit = () => multi.getSelected();
    } catch (err) {
      console.error("AssignedTo load error:", err);
    }
  }

  loadAssignedToMultiSelect();

  // =========================
  // BACK BUTTON
  // =========================
  document.getElementById("tk-back").onclick = () => {
    const boardParam =
      new URLSearchParams(window.location.hash.split("?")[1] || "").get(
        "board"
      ) || "";

    window.location.hash = `#/time-projects?id=${encodeURIComponent(
      projectId
    )}&tab=crm${boardParam ? "&board=" + encodeURIComponent(boardParam) : ""}`;

    renderProjectDetails(projectId, "crm");
  };

  // =========================
  // EDIT MODE
  // =========================
  const editBtn = document.getElementById("td-edit");

  editBtn.onclick = async () => {
    const isEdit = editBtn.textContent.trim() === "Edit";

    const fields = document.querySelectorAll(
      "#task-detail-form input, #task-detail-form textarea, #task-detail-form select"
    );

    if (isEdit) {
      fields.forEach((f) => {
        f.removeAttribute("readonly");
        f.removeAttribute("disabled");
        f.classList.remove("readonly-input");
      });

      // Date UI rule
      const today = new Date().toISOString().split("T")[0];
      document.getElementById("td-due").setAttribute("min", today);

      editBtn.textContent = "Save";
    } else {
      const today = new Date().toISOString().split("T")[0];
      const dueDate = document.getElementById("td-due").value;

      // Rule: Due Date >= Today
      if (dueDate && dueDate < today) {
        alert("⚠️ Due date cannot be a past date.");
        return;
      }

      // Get selected users from multi-select
      const assignedList = window.getAssignedUsersEdit();
      // Store as "EMPID:Name" so backend can match by employee ID reliably
      const assignedTo = assignedList.map((u) => `${u.id}:${u.name}`).join(", ");

      const payload = {
        task_name: document.getElementById("td-title").value.trim(),
        task_description: document.getElementById("td-desc").value.trim(),
        task_priority: document.getElementById("td-priority").value.trim(),
        task_status: document.getElementById("td-status").value,
        assigned_to: assignedTo,
        due_date: dueDate,
        due_time: document.getElementById("td-duetime").value || null,
      };

      const resPatch = await fetch(`${API_BASE}/api/tasks/${taskId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const resp = await resPatch.json().catch(() => ({ success: false }));

      if (resPatch.ok && resp.success) {
        alert("Task updated!");
        renderProjectDetails(projectId, "crm");
      } else {
        alert("Update failed!");
      }
    }
  };

  // ----------------------------
  // DELETE TASK
  // ----------------------------
  const { canManage, canManageTasks } = getProjectAccess();
  if (!canManageTasks) {
    document.getElementById("td-edit")?.remove();
    document.getElementById("td-del")?.remove();
    return;
  }
  if (!canManage) {
    document.getElementById("td-del")?.remove();
    return;
  }

  const deleteBtn = document.getElementById("td-del");
  if (deleteBtn) {
    deleteBtn.onclick = async () => {
      await deleteTask(taskId, projectId);
    };
  }
}

// ==========================================================================
// Projects workspace: Projects → Dates → Versions & tasks (3-pane redesign)
// ==========================================================================

const workspaceState = {
  projectId: null,
  dateKey: null,
  projectFilter: "Active",
  category: readPref("category", "realtime") === "internal" ? "internal" : "realtime",
  search: "",
};
const projectTaskCounts = new Map();
let lastWorkspaceBoards = [];

const PW_STYLES = `
<style>
  .proj-workspace{
    --pw-surface:#fff; --pw-ink:#172033; --pw-sub:#71809a; --pw-accent:#4f46e5;
    --pw-accent-strong:#3730a3; --pw-tint:#eef2ff; --pw-line:#e4e9f2; --pw-soft:#f7f9fc;
    --pw-pop:0 18px 50px -34px rgba(15,23,42,.32);
    display:grid; grid-template-columns:minmax(220px, .78fr) minmax(210px, .68fr) minmax(520px, 2.5fr); gap:16px;
    height:min(790px, calc(100vh - 255px)); min-height:560px; max-width:1680px; margin:0 auto;
  }
  @media (max-width: 1180px){ .proj-workspace{ grid-template-columns:minmax(200px,.8fr) minmax(190px,.7fr); height:auto; min-height:0; } .pw-main{ grid-column:1/-1; min-height:620px!important; } }
  @media (max-width: 700px){ .proj-workspace{ grid-template-columns:1fr; gap:12px; } .pw-main{ grid-column:auto; min-height:520px!important; } .pw-projects,.pw-dates{ min-height:260px!important; } }
  .pw-col{
    background:var(--pw-surface); border:1px solid var(--pw-line); border-radius:20px;
    box-shadow:var(--pw-pop); display:flex; flex-direction:column; overflow:hidden; min-height:0;
  }
  .pw-col-head{ display:flex; align-items:center; justify-content:space-between; gap:10px; padding:17px 18px; border-bottom:1px solid var(--pw-line); background:var(--pw-surface); }
  .pw-col-head h3{ margin:0; font-size:14px; letter-spacing:.02em; font-weight:750; color:var(--pw-ink); display:flex; align-items:center; gap:8px; }
  .pw-col-head .pw-sub{ font-size:12px; font-weight:500; color:var(--pw-sub); }
  .pw-icon-btn{
    width:34px; height:34px; border-radius:11px; border:1px solid var(--pw-line); background:var(--pw-surface);
    color:var(--pw-accent); display:inline-flex; align-items:center; justify-content:center; cursor:pointer; transition:.18s ease;
  }
  .pw-icon-btn:hover{ background:var(--pw-tint); border-color:#c7d2fe; transform:translateY(-1px); }
  .pw-head-actions{ display:flex; gap:8px; flex-wrap:wrap; }
  .pw-link-btn{
    font-size:12px; font-weight:600; color:var(--pw-accent); text-decoration:none; padding:6px 10px;
    border:1px solid #e0e7ff; border-radius:999px; background:var(--pw-tint); display:inline-flex; align-items:center; gap:6px;
  }
  .pw-link-btn:hover{ opacity:.85; }
  .pw-project-list, .pw-dates-list, .pw-main-body{ overflow-y:auto; padding:10px; flex:1; }
  .pw-project-filters{display:flex;gap:6px;padding:10px 10px 2px;background:var(--pw-surface)}
  .pw-filter-btn{flex:1;display:flex;justify-content:center;align-items:center;gap:7px;border:1px solid transparent;background:transparent;color:var(--pw-sub);border-radius:11px;padding:8px 7px;font:inherit;font-size:11px;font-weight:750;cursor:pointer;transition:.18s ease}
  .pw-filter-btn:hover{background:var(--pw-soft);color:var(--pw-ink)}
  .pw-filter-btn.active{background:var(--pw-tint);color:var(--pw-accent-strong);border-color:#dfe4ff}
  .pw-filter-count{min-width:19px;height:19px;display:inline-grid;place-items:center;border-radius:7px;background:var(--pw-soft);color:var(--pw-sub);font-size:10px}
  .pw-filter-btn.active .pw-filter-count{background:var(--pw-tint);color:var(--pw-accent-strong)}
  .pw-project-row{
    display:flex; align-items:center; justify-content:space-between; gap:8px;
    padding:11px 10px; border-radius:13px; cursor:pointer; margin-bottom:5px; border:1px solid transparent; transition:.18s ease;
  }
  .pw-project-row:hover{ background:var(--pw-soft); }
  .pw-project-row.selected{ background:var(--pw-tint); border-color:var(--pw-line); box-shadow:inset 3px 0 0 var(--pw-accent); }
  .pw-project-row-main{ display:flex; align-items:center; gap:10px; min-width:0; }
  .pw-project-row-text{ min-width:0; }
  .pw-project-name{ font-size:13px; font-weight:700; color:var(--pw-ink); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:170px; }
  .pw-project-meta{ font-size:11.5px; color:var(--pw-sub); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:150px; }
  .pw-dot{ width:9px; height:9px; border-radius:50%; flex:0 0 auto; background:#94a3b8; }
  .pw-dot.active{ background:#22c55e; } .pw-dot.inactive{ background:#94a3b8; } .pw-dot.cancelled{ background:#ef4444; } .pw-dot.completed{ background:#3b82f6; }
  .pw-project-row-actions{ display:flex; gap:4px; opacity:0; transition:opacity .18s ease; }
  .pw-project-row:hover .pw-project-row-actions,.pw-project-row:focus-within .pw-project-row-actions{ opacity:1; }
  .pw-project-row-actions .pw-icon-btn{ width:24px; height:24px; border-radius:8px; }
  .pw-date-row{
    width:100%; display:flex; align-items:center; justify-content:space-between; gap:8px;
    padding:10px 12px; border-radius:12px; border:1px solid transparent; background:none; cursor:pointer;
    margin-bottom:4px; font-size:13px; color:var(--pw-ink); font-weight:600; text-align:left;
  }
  .pw-date-row:hover{ background:var(--pw-soft); }
  .pw-date-row.selected{ background:var(--pw-tint); border-color:#dce2ff; color:var(--pw-accent-strong); box-shadow:inset 3px 0 0 var(--pw-accent); }
  .pw-today-tag{ font-size:9px; font-weight:800; color:#fff; background:linear-gradient(135deg,#6366f1,#4338ca); padding:3px 7px; border-radius:999px; margin-left:5px; letter-spacing:.03em; }
  .pw-date-badge{font-size:10px;font-weight:750;color:var(--pw-sub);background:var(--pw-soft);border:1px solid var(--pw-line);border-radius:999px;padding:4px 8px;white-space:nowrap}
  .pw-date-badge.has-new{color:#087f72;background:#e9fbf6;border-color:#c7f1e7}
  .pw-version-block{ border:1px solid var(--pw-line); border-radius:17px; padding:14px 15px; margin-bottom:15px; background:var(--pw-surface); box-shadow:0 8px 24px -24px rgba(15,23,42,.35); }
  .pw-version-head{ display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; margin-bottom:10px; }
  .pw-version-title{ font-size:14px; font-weight:750; color:var(--pw-ink); display:flex; align-items:center; gap:8px; }
  .pw-version-dot{ width:8px; height:8px; border-radius:50%; background:#94a3b8; }
  .pw-version-dot.active{ background:#22c55e; } .pw-version-dot.inactive{ background:#94a3b8; } .pw-version-dot.cancelled{ background:#ef4444; } .pw-version-dot.completed{ background:#3b82f6; }
  .pw-version-meta{ font-size:12px; font-weight:400; color:var(--pw-sub); }
  .pw-version-actions{ display:flex; align-items:center; gap:8px; }
  .pw-version-status{ font-size:12px; font-weight:600; border-radius:999px; padding:5px 22px 5px 10px; border:1px solid var(--pw-line); cursor:pointer; }
  .pw-btn-add-task{
    font-size:12px; font-weight:700; color:#fff; background:linear-gradient(135deg,#5b5ce2,#4338ca); border:none; border-radius:10px;
    padding:8px 12px; cursor:pointer; display:inline-flex; align-items:center; gap:6px; box-shadow:0 5px 12px -8px #4338ca; transition:.18s ease;
  }
  .pw-btn-add-task:hover{transform:translateY(-1px);box-shadow:0 8px 16px -9px #4338ca}
  .pw-task-table th, .pw-task-table td{ padding:10px 12px; }
  .pw-task-table th{ white-space:nowrap; }
  .pw-task-name{ font-weight:600; color:var(--pw-ink); }
  .pw-task-table tbody tr:hover{background:#fafbff}
  .pw-task-table .placeholder-text{text-align:center;padding:26px}
  .pw-priority{ font-size:11px; font-weight:700; padding:3px 9px; border-radius:999px; text-transform:capitalize; }
  .pw-priority-low{ background:#e8f0fe; color:#1a73e8; } .pw-priority-medium{ background:#fff4e5; color:#c07400; } .pw-priority-high{ background:#fde7e9; color:#c62828; }
  .pw-phase-select{
    font-size:11.5px; font-weight:700; border-radius:999px; padding:5px 20px 5px 10px; border:1px solid transparent; cursor:pointer; outline:none;
    min-width:88px;
  }
  .pw-pill-open{ background:#f1f5f9; color:#64748b; }
  .pw-pill-progress{ background:#dbeafe; color:#1d4ed8; }
  .pw-pill-pending{ background:#fef3c7; color:#b45309; }
  .pw-pill-done{ background:#dcfce7; color:#15803d; }
  .pw-empty-state{padding:28px 18px;text-align:center;color:var(--pw-sub);font-size:12px;line-height:1.6}
  .pw-modal-intro{margin:0 0 16px;color:#71809a;font-size:12px}
  .pw-phase-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
  .pw-phase-field .form-label{font-size:11px}
  .pw-task-modal .form-grid{row-gap:13px}
  .pw-task-modal .form-section{margin:0}
  .pw-task-modal .multi-select{min-height:42px}
  .pw-required{color:#e11d48}
  @media(max-width:640px){.pw-phase-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.pw-project-row-actions{opacity:1}.pw-col-head{padding:14px}.pw-main .pw-col-head{align-items:flex-start;flex-direction:column}.pw-task-table{min-width:760px}}
</style>
`;

const fmtDateLabel = (iso) => {
  if (!iso) return "";
  const d = new Date(`${iso}T00:00:00`);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
};

const PHASE_KEYS = [
  { key: "phase_plan", label: "Phase Plan" },
  { key: "development", label: "Development" },
  { key: "testing", label: "Testing" },
  { key: "deployment", label: "Deployment" },
];
const PHASE_OPTIONS = ["Open", "In Progress", "Pending", "Done"];
const phasePillClass = (v) => {
  const s = String(v || "Open").toLowerCase();
  if (s === "done") return "pw-pill-done";
  if (s === "in progress") return "pw-pill-progress";
  if (s === "pending") return "pw-pill-pending";
  return "pw-pill-open";
};

// ==========================
// 18 plan P7 - VTAB Tracker workspace (Projects -> Dates -> Versions & tasks)
// ==========================
let workspaceData = null; // { projectId, category, boards, versions, tasks, tasksByVersion, sectionsSaved }
let vtabKeysWired = false;

const todayIsoLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

const ownerNames = (assignedTo) =>
  String(assignedTo || "")
    .split(",")
    .map((part) => part.split(":").slice(1).join(":").trim() || part.trim())
    .filter(Boolean)
    .join(", ");

function categoryProjects(category = workspaceState.category) {
  // 22 plan: INT-MEETINGS only holds the meeting time, it is never a category people open
  return projectsCache.filter((p) => projectCategory(p) === category && p.id !== "INT-MEETINGS");
}

function renderProjectRows(selectedId, canManage) {
  const visibleProjects = categoryProjects().filter((p) => {
    const active = normalizeProjectStatus(p.status) === "Active";
    return workspaceState.projectFilter === "Active" ? active : !active;
  });
  if (!visibleProjects.length) {
    const what = workspaceState.category === "internal" ? "work categories" : "projects";
    return `<div class="pw-empty-state">${workspaceState.projectFilter === "Active" ? `No active ${what}.` : `No inactive ${what}.`}</div>`;
  }
  return visibleProjects
    .map((p) => {
      const status = normalizeProjectStatus(p.status);
      const name = escapeHtml(p.name || "");
      const count = projectTaskCounts.get(p.id);
      return `
      <div class="pw-project-row ${p.id === selectedId ? "selected" : ""}" data-id="${escapeHtml(p.id)}" style="--vt-proj-color:${projectColor(p.id)}">
        <div class="pw-project-row-main">
          <span class="pw-dot ${projectStatusClass(status)}"></span>
          <div class="pw-project-row-text">
            <div class="pw-project-name" title="${name}">${name}</div>
          </div>
        </div>
        ${canManage
          ? `<div class="pw-project-row-actions">
              <button class="pw-icon-btn pw-row-edit" data-id="${p._recordId}" title="Edit"><i class="fa-solid fa-pen"></i></button>
              <button class="pw-icon-btn pw-row-hold" data-id="${p._recordId}" data-status="${status}" title="${status === "Active" ? "Hold" : "Reactivate"}"><i class="fa-solid ${status === "Active" ? "fa-pause" : "fa-play"}"></i></button>
              <button class="pw-icon-btn pw-row-del" data-id="${p._recordId}" title="Delete"><i class="fa-solid fa-trash"></i></button>
            </div>`
          : ""
        }
        ${count === undefined ? "" : `<span class="vt-count" title="${count} ${count === 1 ? "task" : "tasks"}">${count}</span>`}
      </div>`;
    })
    .join("");
}

function wireProjectRows(canManage) {
  document.querySelectorAll(".pw-project-row, .vt-strip-dot[data-id]").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.closest(".pw-project-row-actions")) return;
      const id = row.getAttribute("data-id");
      document.querySelector(".vtab")?.classList.remove("drawer-open");
      if (id === workspaceState.projectId) return;
      workspaceState.dateKey = null;
      renderProjectsWorkspace(id);
    });
  });
  if (!canManage) return;
  document.querySelectorAll(".pw-row-edit").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const proj = projectsCache.find((p) => p._recordId === btn.getAttribute("data-id"));
      showProjectModal(proj);
    })
  );
  document.querySelectorAll(".pw-row-del").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      await handleDeleteProject(btn.getAttribute("data-id"));
    })
  );
  document.querySelectorAll(".pw-row-hold").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const recordId = btn.getAttribute("data-id");
      const current = btn.getAttribute("data-status");
      const next = current === "Active" ? "Inactive" : "Active";
      try {
        const res = await fetch(`${PROJECTS_API}/${encodeURIComponent(recordId)}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ crc6f_projectstatus: next }),
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.success === false) throw new Error(out.error || "Failed to update status");
        await fetchProjects();
        await renderProjectsWorkspace(workspaceState.projectId);
      } catch (err) {
        showToast(err?.message || "Failed to update project status", "error");
      }
    })
  );
}

/** Loads boards, their sections and every task of the project once, then draws the date rail and main card. */
async function loadWorkspaceDates(projectId) {
  const datesList = document.getElementById("pw-dates-list");
  const mainBody = document.getElementById("pw-main-body");
  if (!datesList || !mainBody) return;
  datesList.innerHTML = `<div class="placeholder-text">Loading…</div>`;
  mainBody.innerHTML = `<div class="placeholder-text">Loading…</div>`;

  const project = projectsCache.find((p) => p.id === projectId) || {};
  const category = projectCategory(project);
  const failures = [];
  const getJson = async (url) => {
    try {
      // plan 20 (1): never wait forever - a request that takes over 20 s is aborted
      const res = await fetchWithTimeout(url);
      const data = await readJson(res);
      if (res.ok && data.success !== false) return data;
      failures.push(data.error || `Request failed (${res.status}).`);
      return null;
    } catch (err) {
      console.error("Projects workspace load failed:", url, err);
      failures.push(err.message || String(err));
      return null;
    }
  };
  const [boardsData, versionsData, tasksResult] = await Promise.all([
    getJson(`${API_ROOT}/api/projects/${encodeURIComponent(projectId)}/boards`),
    category === "realtime" ? getJson(`${API_ROOT}/api/projects/${encodeURIComponent(projectId)}/versions`) : Promise.resolve(null),
    fetchProjectTasks(projectId),
  ]);
  if (workspaceState.projectId !== projectId) return; // the user moved on while this loaded
  if (!boardsData && !Array.isArray(tasksResult)) {
    // nothing came back: show why, with a way to try again, instead of a spinner that never ends
    const reason = escapeHtml(failures[0] || tasksResult?.error || "The server did not answer.");
    const retryHTML = `<div class="vt-empty vt-load-error"><p>Could not load this project. ${reason}</p><button type="button" class="vt-btn vt-retry-load"><i class="fa-solid fa-rotate-right"></i> Retry</button></div>`;
    datesList.innerHTML = `<div class="placeholder-text">Could not load.</div>`;
    mainBody.innerHTML = retryHTML;
    mainBody.querySelector(".vt-retry-load")?.addEventListener("click", () => loadWorkspaceDates(projectId));
    return;
  }

  const boards = boardsData?.boards || [];
  lastWorkspaceBoards = boards;
  const tasks = Array.isArray(tasksResult) ? tasksResult : [];
  projectTaskCounts.set(projectId, tasks.length);
  const countBadge = document.querySelector(`.pw-project-row[data-id="${CSS.escape(projectId)}"]`);
  if (countBadge && !countBadge.querySelector(".vt-count")) {
    countBadge.insertAdjacentHTML("beforeend", `<span class="vt-count" title="${tasks.length} ${tasks.length === 1 ? "task" : "tasks"}">${tasks.length}</span>`);
  }

  // versions = boards + section (current / next / closed)
  const sectionById = new Map((versionsData?.versions || []).map((v) => [v.version_id, v]));
  let versions = boards.map((b) => {
    const meta = sectionById.get(b.board_id) || {};
    return { ...b, version_id: b.board_id, name: b.board_name || b.board_id, section_type: meta.section_type || null, sort_order: meta.sort_order || 0 };
  });
  if (versions.length && !versions.some((v) => v.section_type === "current")) {
    const newest = [...versions].sort((a, b) => String(b.update_date || "").localeCompare(String(a.update_date || "")))[0];
    newest.section_type = "current";
  }
  versions.forEach((v) => {
    v.section_type = v.section_type || "next";
  });
  const order = { current: 0, next: 1, closed: 2 };
  versions = versions.sort((a, b) => order[a.section_type] - order[b.section_type] || a.sort_order - b.sort_order || String(b.update_date || "").localeCompare(String(a.update_date || "")));

  const tasksByVersion = new Map(versions.map((v) => [v.version_id, []]));
  const loose = [];
  tasks.forEach((t) => {
    const key = t.board_id || t.version_id;
    if (tasksByVersion.has(key)) tasksByVersion.get(key).push(t);
    else loose.push(t);
  });
  if (loose.length) {
    versions.push({ version_id: "__none__", name: "Not in a version", section_type: "next", board_id: "", guid: "", loose: true });
    tasksByVersion.set("__none__", loose);
  }

  workspaceData = {
    projectId,
    project,
    category,
    boards,
    versions,
    tasks,
    tasksByVersion,
    sectionsSaved: versionsData ? versionsData.sections_saved !== false : false,
    tasksFailed: !Array.isArray(tasksResult),
  };

  const boardToggle = document.querySelector(".vt-toggle a");
  const currentVersion = versions.find((v) => v.section_type === "current" && !v.loose);
  if (boardToggle && currentVersion) {
    boardToggle.href = `#/time-projects?id=${encodeURIComponent(projectId)}&tab=crm&board=${encodeURIComponent(currentVersion.board_id)}&boardName=${encodeURIComponent(currentVersion.name || "")}`;
  }

  renderDateRail();
  renderWorkspaceMain();

  const addDateBtn = document.getElementById("pw-add-date");
  if (addDateBtn) addDateBtn.onclick = () => showVersionModal(projectId);
}

function renderDateRail() {
  const datesList = document.getElementById("pw-dates-list");
  const strip = document.getElementById("vt-date-strip");
  if (!datesList || !workspaceData) return;
  const today = todayIsoLocal();
  const rail = buildDateRail(workspaceData.tasks, workspaceData.boards, today);
  if (workspaceState.dateKey && !rail.some((r) => r.iso === workspaceState.dateKey)) workspaceState.dateKey = null;

  const allRow = `
    <button class="vt-date ${workspaceState.dateKey ? "" : "on"}" data-key="">
      <span class="vt-date-main">All dates</span>
      <span class="vt-quiet">${workspaceData.tasks.length} ${workspaceData.tasks.length === 1 ? "task" : "tasks"}</span>
      <span class="vt-date-sub">Every version and task</span>
    </button>`;
  datesList.innerHTML = `<div class="vt-dates">${allRow}${rail
    .map((r) => {
      const label = dateRailLabels(r.iso);
      return `
      <button class="vt-date ${r.iso === workspaceState.dateKey ? "on" : ""}" data-key="${r.iso}" title="Tasks created or updated on ${label.main}">
        <span class="vt-date-main">${label.main}</span>
        ${r.newCount ? `<span class="vt-new">+${r.newCount} new</span>` : `<span class="vt-quiet">${r.total ? `${r.total} updated` : "—"}</span>`}
        <span class="vt-date-sub">${label.sub}${r.iso === today ? '<span class="vt-today">Today</span>' : ""}</span>
      </button>`;
    })
    .join("")}</div>`;
  if (strip) {
    strip.innerHTML = rail
      .slice(0, 12)
      .map((r) => `<button class="vt-strip-dot ${r.iso === workspaceState.dateKey ? "on" : ""}" data-key="${r.iso}" title="${dateRailLabels(r.iso).main}">${Number(r.iso.slice(8))}</button>`)
      .join("");
  }
  document.querySelectorAll(".vt-date, #vt-date-strip .vt-strip-dot").forEach((btn) => {
    btn.addEventListener("click", () => {
      const key = btn.getAttribute("data-key") || null;
      workspaceState.dateKey = workspaceState.dateKey === key && key ? null : key;
      renderDateRail();
      renderWorkspaceMain();
    });
  });
}

function kpiHTML(kpis, category) {
  const { release, pipeline, mix, priorities, nextQueue, scopeCount } = kpis;
  const pctOf = (n) => (scopeCount ? Math.round((n / scopeCount) * 100) : 0);
  const ring = `
    <div class="vt-kpi">
      <div class="vt-kpi-title">${category === "internal" ? "Completion" : "Active release"}</div>
      <div class="vt-ring-wrap">
        <div class="vt-ring" style="--pct:${release.pct}"><span>${release.pct}%</span></div>
        <div class="vt-ring-text">
          <strong title="${escapeHtml(release.name)}">${escapeHtml(category === "internal" ? "All tasks" : release.name || "No current version")}</strong>
          ${release.done} of ${release.total} done
        </div>
      </div>
    </div>`;
  const middle =
    category === "internal"
      ? `
    <div class="vt-kpi">
      <div class="vt-kpi-title">Status mix</div>
      <div class="vt-stack">${["todo", "progress", "done", "blocked"].map((k) => `<i class="vt-c-${k}" style="width:${pctOf(mix[k])}%" title="${STATUS_BUCKET_LABELS[k]}: ${mix[k]}"></i>`).join("")}</div>
      <div class="vt-legend">${["todo", "progress", "done", "blocked"].map((k) => `<span><b class="vt-c-${k}"></b>${STATUS_BUCKET_LABELS[k]} ${mix[k]}</span>`).join("")}</div>
    </div>`
      : `
    <div class="vt-kpi">
      <div class="vt-kpi-title">Pipeline velocity</div>
      <div class="vt-bars">${pipeline.map((p) => `<div class="vt-bar-row"><span>${p.label}</span><span class="vt-bar"><i style="width:${p.pct}%"></i></span><strong>${p.pct}%</strong></div>`).join("")}</div>
    </div>`;
  const pulse = `
    <div class="vt-kpi">
      <div class="vt-kpi-title">Priority &amp; pulse</div>
      <div class="vt-stack">${["p1", "p2", "p3"].map((k) => `<i class="vt-c-${k}" style="width:${pctOf(priorities[k])}%" title="${k.toUpperCase()}: ${priorities[k]}"></i>`).join("")}</div>
      <div class="vt-legend">${["p1", "p2", "p3"].map((k) => `<span><b class="vt-c-${k}"></b>${k.toUpperCase()} ${priorities[k]}</span>`).join("")}</div>
      ${category === "internal" ? "" : `<div class="vt-queue">Next release queue: <strong>${nextQueue}</strong> planned</div>`}
    </div>`;
  return `<div class="vt-kpis">${ring}${middle}${pulse}</div>`;
}

function renderWorkspaceMain() {
  const mainBody = document.getElementById("pw-main-body");
  if (!mainBody || !workspaceData) return;
  const { project, category, versions, tasksByVersion, tasks } = workspaceData;
  const { canManage, canManageTasks, canCreateBoards } = getProjectAccess();
  const dateKey = workspaceState.dateKey;
  const query = workspaceState.search;
  const filtering = Boolean(dateKey || String(query || "").trim());
  const kpis = computeKpis({ category, versions, tasksByVersion, phases: PHASE_KEYS });
  const datePill = dateKey ? dateRailLabels(dateKey).main : "All dates";
  // 22 plan: a category for daily meetings or a checklist has its own panel instead of a task list
  const dailyMode = category === "internal" && project.mode !== "standard" ? project.mode : "";

  const header = `
    <div class="vt-header">
      <div class="vt-header-top">
        <div style="min-width:0">
          <h2 title="${escapeHtml(project.name)}">${escapeHtml(project.name || project.id)}</h2>
          <div class="vt-header-sub">
            <span class="vt-pill">${category === "internal" ? "Internal work" : "Real-time project"}</span>
            <span class="vt-pill"><i class="fa-regular fa-calendar"></i> ${datePill}</span>
            <span${dailyMode && !tasks.length ? " hidden" : ""}>${tasks.length} ${tasks.length === 1 ? "task" : "tasks"}${category === "realtime" ? ` · ${workspaceData.boards.length} ${workspaceData.boards.length === 1 ? "version" : "versions"}` : ""}</span>
          </div>
        </div>
        <div class="vt-header-actions">
          <a class="vt-btn" href="#/time-projects?id=${encodeURIComponent(project.id)}&tab=contributors"><i class="fa-solid fa-users"></i> Contributors</a>
          <button ${dailyMode && !tasks.length ? "hidden" : ""} class="vt-btn ${readPref("insightsHidden", false) ? "" : "is-active"}" id="vt-toggle-insights" type="button" aria-expanded="${readPref("insightsHidden", false) ? "false" : "true"}" aria-controls="vt-insights-panel"><i class="fa-solid fa-chart-simple"></i> Insights</button>
          ${category === "realtime" && canCreateBoards ? '<button class="vt-btn" id="vt-add-version" type="button"><i class="fa-solid fa-code-branch"></i> Version</button>' : ""}
          ${canBulkAssign(project.id) ? '<button class="vt-btn" id="vt-bulk-assign" type="button"><i class="fa-solid fa-user-plus"></i> Assign tasks</button>' : ""}
          ${canManageTasks && !dailyMode ? '<button class="vt-btn primary" id="vt-add-task" type="button"><i class="fa-solid fa-plus"></i> New Task</button>' : ""}
        </div>
      </div>
      <div class="vt-insights-wrap" id="vt-insights-panel"${readPref("insightsHidden", false) || (dailyMode && !tasks.length) ? " hidden" : ""}>${kpiHTML(kpis, category)}</div>
    </div>`;

  const notices = [];
  if (workspaceData.tasksFailed) notices.push("Tasks could not be loaded. Use Refresh to try again.");
  if (category === "realtime" && versions.length && !workspaceData.sectionsSaved) {
    notices.push("Version sections are shown from version dates. Promoting a version needs the 018 database update.");
  }

  const filterTasks = (list, versionName) => list.filter((t) => taskTouchedOn(t, dateKey) && matchesSearch(t, versionName, query));
  let body = "";
  if (dailyMode && !tasks.length) {
    body = "";
  } else if (category === "internal") {
    const groups = versions.length ? versions : [{ version_id: "__all__", name: "" }];
    const map = versions.length ? tasksByVersion : new Map([["__all__", tasks]]);
    const cards = groups
      .map((v) => {
        const rows = filterTasks(map.get(v.version_id) || [], v.name);
        if (filtering && !rows.length) return "";
        return renderInternalBlock(v, rows, groups.length > 1, canManageTasks);
      })
      .filter(Boolean);
    body = cards.length ? cards.join("") : `<div class="vt-empty">${filtering ? "No tasks match this date or search." : "No tasks yet. Use New Task to add one."}</div>`;
  } else if (!versions.length) {
    body = `<div class="vt-empty">No versions yet.${canCreateBoards ? " Create a version to start adding tasks." : ""}</div>`;
  } else {
    const sections = ["current", "next", "closed"];
    const parts = [];
    sections.forEach((sec) => {
      const cards = versions
        .filter((v) => v.section_type === sec)
        .map((v) => {
          const rows = filterTasks(tasksByVersion.get(v.version_id) || [], v.name);
          if (filtering && !rows.length) return "";
          return renderVersionBlock(v, rows, tasksByVersion.get(v.version_id) || [], canManage, canManageTasks);
        })
        .filter(Boolean);
      if (cards.length) parts.push(`<div class="vt-section-title">${SECTION_LABELS[sec]}</div>${cards.join("")}`);
    });
    body = parts.length ? parts.join("") : `<div class="vt-empty">No tasks match this date or search.</div>`;
  }

  mainBody.innerHTML = `<div class="vt-main-scroll">${header}${notices.map((n) => `<div class="vt-notice">${n}</div>`).join("")}<div id="vt-daily"></div>${body}</div>`;
  if (dailyMode === "checklist") mountChecklist(document.getElementById("vt-daily"), { projectId: project.id });
  if (dailyMode === "recurring") mountDailyMeetings(document.getElementById("vt-daily"), { projectId: project.id, history: true });
  document.getElementById("vt-bulk-assign")?.addEventListener("click", () => openBulkAssign(bulkContext(project.id)));
  wireVersionBlocks(workspaceData.projectId, canManage, canManageTasks);
  document.getElementById("vt-toggle-insights")?.addEventListener("click", (e) => {
    const panel = document.getElementById("vt-insights-panel");
    if (!panel) return;
    const hide = !panel.hidden;
    panel.hidden = hide;
    writePref("insightsHidden", hide);
    const btn = e.currentTarget;
    btn.classList.toggle("is-active", !hide);
    btn.setAttribute("aria-expanded", String(!hide));
  });
  document.getElementById("vt-add-version")?.addEventListener("click", () => showVersionModal(workspaceData.projectId));
  document.getElementById("vt-add-task")?.addEventListener("click", () => {
    const current = versions.find((v) => v.section_type === "current" && !v.loose) || versions.find((v) => !v.loose);
    openWorkspaceTaskForm(workspaceData.projectId, current?.board_id || "", current?.name || "");
  });
}

function taskNameCell(t) {
  const name = escapeHtml(t.task_name || "");
  const due = t.due_date ? fmtDateLabel(String(t.due_date).slice(0, 10)) : "";
  return `
    <td class="vt-task-cell">
      <div class="vt-task-name" title="${name}">${name}</div>
      <div class="vt-task-meta" title="${escapeHtml(ownerNames(t.assigned_to))}">${escapeHtml(t.task_id || "")}${t.assigned_to ? ` · ${escapeHtml(ownerNames(t.assigned_to))}` : ""}${due ? ` · <span class="${t.is_overdue ? "vt-overdue" : ""}">Due ${due}</span>` : ""}</div>
    </td>`;
}

const prioChip = (t) => {
  const p = priorityInfo(t.task_priority);
  return `<span class="vt-prio ${p.cls}" title="${escapeHtml(p.label)}">${p.code}</span>`;
};

const statusChip = (t) => {
  const b = statusBucket(t.task_status);
  return `<span class="vt-status ${b}">${escapeHtml(t.task_status || STATUS_BUCKET_LABELS[b])}</span>`;
};

function renderVersionBlock(version, tasks, allTasks, canManage, canManageTasks) {
  const sec = version.section_type;
  const closed = sec === "closed";
  const editable = canManageTasks && !closed;
  const done = allTasks.filter(isTaskDone).length;
  const current = sec === "current";
  const phaseCells = (t) =>
    PHASE_KEYS.map(
      (ph) => `
      <td>
        ${editable
          ? `<select class="pw-phase-select ${phasePillClass(t[ph.key])}" data-guid="${t.guid}" data-field="${ph.key}" data-prev="${escapeHtml(t[ph.key] || "Open")}" title="${ph.label}" aria-label="${ph.label}">
              ${PHASE_OPTIONS.map((o) => `<option value="${o}" ${String(t[ph.key] || "Open") === o ? "selected" : ""}>${o}</option>`).join("")}
            </select>`
          : `<span class="pw-phase-select ${phasePillClass(t[ph.key])}" style="cursor:default;" title="${ph.label}">${t[ph.key] === "Done" ? "Done ✔" : escapeHtml(t[ph.key] || "Open")}</span>`}
      </td>`
    ).join("");
  const rowActions = (t) => {
    if (!editable) return "";
    const promote = sec === "next" && workspaceData.versions.some((v) => v.section_type === "current" && !v.loose)
      ? `<button class="vt-row-btn vt-task-promote" data-guid="${t.guid}" title="Move this task to the current version">Promote →</button>` : "";
    return `<span class="vt-row-actions">${promote}<button class="vt-row-btn vt-task-edit" data-guid="${t.guid}">Edit</button></span>`;
  };
  const cols = current
    ? "<th>#</th><th>Task</th><th>Priority</th><th>Phase Plan</th><th>Development</th><th>Testing</th><th>Deployment</th><th></th>"
    : `<th>#</th><th>Task</th><th>Priority</th><th>${closed ? "Status" : "Status / Plan"}</th><th></th>`;
  const colCount = current ? 8 : 5;
  const rows = tasks.length
    ? tasks
        .map(
          (t, i) => `
    <tr data-guid="${t.guid}">
      <td>${i + 1}</td>
      ${taskNameCell(t)}
      <td>${prioChip(t)}</td>
      ${current ? phaseCells(t) : `<td>${closed ? statusChip(t) : isTaskDone(t) ? statusChip(t) : `<span class="vt-status todo">Planned</span>`}</td>`}
      <td style="text-align:right">${rowActions(t)}</td>
    </tr>`
        )
        .join("")
    : `<tr><td colspan="${colCount}" class="vt-empty">No tasks in this version yet.</td></tr>`;

  const actions = [];
  if (!version.loose && canManage && sec !== "current") {
    actions.push(`<button class="vt-btn vt-version-section" data-version="${escapeHtml(version.version_id)}" data-section="current"><i class="fa-solid fa-arrow-up"></i> Promote to Current</button>`);
  }
  if (!version.loose && canManage && sec === "current") {
    actions.push(`<button class="vt-btn vt-version-section" data-version="${escapeHtml(version.version_id)}" data-section="closed"><i class="fa-solid fa-box-archive"></i> Close</button>`);
  }
  if (!version.loose && canManageTasks && !closed) {
    actions.push(`<button class="vt-btn pw-btn-add-task" data-board-id="${escapeHtml(version.board_id || "")}" data-board-name="${escapeHtml(version.name || "")}"><i class="fa-solid fa-plus"></i> Task</button>`);
  }
  if (!version.loose && canManage) {
    actions.push(`<button class="vt-btn pw-version-edit" data-guid="${version.guid}" title="Edit version"><i class="fa-solid fa-pen"></i> Edit</button>`);
  }

  return `
    <div class="pw-version-block ${closed ? "vt-closed" : ""}" data-guid="${version.guid || ""}" data-board-id="${escapeHtml(version.board_id || "")}">
      <div class="pw-version-head">
        <div class="pw-version-title">
          <span class="vt-sec vt-sec-${sec}">${SECTION_LABELS[sec]}</span>
          <span class="vt-version-name" title="${escapeHtml(version.name)}">${escapeHtml(version.name)}</span>
          ${version.update_date ? `<span class="pw-version-meta">${fmtDateLabel(version.update_date)}</span>` : ""}
          <span class="vt-progress-mini">${done}/${allTasks.length} done</span>
        </div>
        <div class="pw-version-actions">${actions.join("")}</div>
      </div>
      <div class="table-container">
        <table class="table pw-task-table">
          <thead><tr>${cols}</tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
}

function renderInternalBlock(group, tasks, showTitle, canManageTasks) {
  const statuses = ["New", "In Progress", "Hold", "Completed"];
  const rows = tasks.length
    ? tasks
        .map((t, i) => {
          const name = escapeHtml(t.task_name || "");
          const due = t.due_date ? fmtDateLabel(String(t.due_date).slice(0, 10)) : "—";
          return `
      <tr data-guid="${t.guid}">
        <td>${i + 1}</td>
        <td class="vt-task-cell"><div class="vt-task-name" title="${name}">${name}</div><div class="vt-task-meta">${escapeHtml(t.task_id || "")}</div></td>
        <td class="vt-task-meta" style="max-width:200px" title="${escapeHtml(ownerNames(t.assigned_to))}">${escapeHtml(ownerNames(t.assigned_to)) || "—"}</td>
        <td class="${t.is_overdue ? "vt-overdue" : ""}" style="white-space:nowrap">${due}</td>
        <td>${prioChip(t)}</td>
        <td>${canManageTasks
          ? `<select class="pw-phase-select vt-status-select ${phasePillClass(statusBucket(t.task_status) === "done" ? "Done" : statusBucket(t.task_status) === "progress" ? "In Progress" : statusBucket(t.task_status) === "blocked" ? "Pending" : "Open")}" data-guid="${t.guid}" data-prev="${escapeHtml(t.task_status || "New")}" aria-label="Status">
              ${[...new Set([...(t.task_status && !statuses.includes(t.task_status) ? [t.task_status] : []), ...statuses])].map((s) => `<option value="${escapeHtml(s)}" ${String(t.task_status || "New") === s ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}
            </select>`
          : statusChip(t)}</td>
        <td style="text-align:right">${canManageTasks ? `<span class="vt-row-actions"><button class="vt-row-btn vt-task-edit" data-guid="${t.guid}">Edit</button></span>` : ""}</td>
      </tr>`;
        })
        .join("")
    : `<tr><td colspan="7" class="vt-empty">No tasks here yet.</td></tr>`;
  return `
    <div class="pw-version-block" data-board-id="${escapeHtml(group.board_id || "")}">
      ${showTitle ? `<div class="pw-version-head"><div class="pw-version-title"><span class="vt-version-name" title="${escapeHtml(group.name)}">${escapeHtml(group.name)}</span></div></div>` : ""}
      <div class="table-container">
        <table class="table pw-task-table">
          <thead><tr><th>#</th><th>Task</th><th>Owner</th><th>Due</th><th>Priority</th><th>Status</th><th></th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
    </div>`;
}

async function patchTask(guid, body) {
  const res = await fetch(`${API_ROOT}/api/tasks/${encodeURIComponent(guid)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok || out.success === false) {
    const err = new Error(out.error || "Could not save the task.");
    err.status = res.status;
    throw err;
  }
  return out;
}

const findTask = (guid) => (workspaceData?.tasks || []).find((t) => t.guid === guid);

async function reloadWorkspace() {
  if (workspaceData?.projectId) await loadWorkspaceDates(workspaceData.projectId);
}

function wireVersionBlocks(projectId, canManage, canManageTasks) {
  document.querySelectorAll(".pw-phase-select[data-field]").forEach((sel) => {
    sel.addEventListener("change", async (e) => {
      const el = e.currentTarget;
      const guid = el.getAttribute("data-guid");
      const field = el.getAttribute("data-field");
      const value = el.value;
      el.disabled = true;
      try {
        await patchTask(guid, { [field]: value });
        el.className = `pw-phase-select ${phasePillClass(value)}`;
        el.setAttribute("data-prev", value);
        const task = findTask(guid);
        if (task) task[field] = value;
      } catch (err) {
        showToast(
          err.status === 409 ? err.message || "Phase status columns are not installed yet. Run the Projects migration to save these changes." : err?.message || "Could not update phase status.",
          err.status === 409 ? "warning" : "error",
          8000
        );
        el.value = el.getAttribute("data-prev") || "Open";
      } finally {
        el.disabled = false;
      }
    });
  });

  document.querySelectorAll(".vt-status-select").forEach((sel) => {
    sel.addEventListener("change", async (e) => {
      const el = e.currentTarget;
      el.disabled = true;
      try {
        await patchTask(el.getAttribute("data-guid"), { task_status: el.value });
        showToast("Status updated.", "success");
        await reloadWorkspace();
      } catch (err) {
        showToast(err?.message || "Could not update the status.", "error", 8000);
        el.value = el.getAttribute("data-prev") || "New";
        el.disabled = false;
      }
    });
  });

  document.querySelectorAll(".vt-task-promote").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const current = workspaceData.versions.find((v) => v.section_type === "current" && !v.loose);
      if (!current) return;
      btn.disabled = true;
      try {
        await patchTask(btn.getAttribute("data-guid"), { board_id: current.board_id, version_id: current.version_id });
        showToast(`Moved to ${shortTitle(current.name, 6)}.`, "success");
        await reloadWorkspace();
      } catch (err) {
        showToast(err?.message || "Could not move the task.", "error", 8000);
        btn.disabled = false;
      }
    });
  });

  document.querySelectorAll(".vt-task-edit").forEach((btn) => {
    btn.addEventListener("click", () => showWorkspaceTaskEdit(findTask(btn.getAttribute("data-guid"))));
  });

  if (canManage) {
    document.querySelectorAll(".vt-version-section").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const versionId = btn.getAttribute("data-version");
        const section = btn.getAttribute("data-section");
        btn.disabled = true;
        try {
          await setVersionSection(projectId, versionId, section);
          showToast(section === "current" ? "Version is now current. The previous current version was closed." : "Version closed.", "success");
          await reloadWorkspace();
        } catch (err) {
          showToast(err?.message || "Could not change the version section.", err.status === 409 ? "warning" : "error", 8000);
          btn.disabled = false;
        }
      });
    });
    document.querySelectorAll(".pw-version-edit").forEach((btn) => {
      btn.addEventListener("click", () => showVersionModal(projectId, btn.getAttribute("data-guid")));
    });
  }

  if (canManageTasks) {
    document.querySelectorAll(".pw-btn-add-task").forEach((btn) => {
      btn.addEventListener("click", () => openWorkspaceTaskForm(projectId, btn.getAttribute("data-board-id"), btn.getAttribute("data-board-name")));
    });
  }
}

async function setVersionSection(projectId, versionId, section) {
  const res = await fetchWithTimeout(`${API_ROOT}/api/projects/${encodeURIComponent(projectId)}/versions/${encodeURIComponent(versionId)}/section`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ section_type: section }),
  });
  const out = await res.json().catch(() => ({}));
  if (!res.ok || out.success === false) {
    const err = new Error(out.error || "Could not change the version section.");
    err.status = res.status;
    throw err;
  }
}

function showWorkspaceTaskEdit(task) {
  if (!task) return;
  const statuses = [...new Set([task.task_status || "New", "New", "In Progress", "Hold", "Completed"])];
  const formHtml = `
    <div class="modal-form modern-form leave-form pw-task-modal">
      <div class="form-section">
        <div class="form-grid two-col">
          <div class="form-field" style="grid-column:1/-1">
            <label class="form-label" for="vt-edit-name">Task / feature name</label>
            <input class="input-control" id="vt-edit-name" maxlength="250" value="${escapeHtml(task.task_name || "")}" />
          </div>
          <div class="form-field">
            <label class="form-label" for="vt-edit-priority">Priority</label>
            <select class="input-control" id="vt-edit-priority">${["Low", "Medium", "High"].map((p) => `<option ${String(task.task_priority || "Medium") === p ? "selected" : ""}>${p}</option>`).join("")}</select>
          </div>
          <div class="form-field">
            <label class="form-label" for="vt-edit-status">Status</label>
            <select class="input-control" id="vt-edit-status">${statuses.map((s) => `<option ${String(task.task_status || "New") === s ? "selected" : ""}>${escapeHtml(s)}</option>`).join("")}</select>
          </div>
          <div class="form-field">
            <label class="form-label" for="vt-edit-start">Start date</label>
            <input class="input-control" type="date" id="vt-edit-start" value="${String(task.start_date || "").slice(0, 10)}" />
          </div>
          <div class="form-field">
            <label class="form-label" for="vt-edit-due">Due date</label>
            <input class="input-control" type="date" id="vt-edit-due" value="${String(task.due_date || "").slice(0, 10)}" />
          </div>
        </div>
        <p class="pw-modal-intro" style="margin-top:12px">Assigned to: ${escapeHtml(ownerNames(task.assigned_to)) || "nobody"}. Change people from the task's project page.</p>
      </div>
    </div>`;
  renderModal(`Edit ${escapeHtml(task.task_id || "task")}`, formHtml, "vt-edit-save", "large", "Save");
  const form = document.getElementById("modal-form");
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = document.getElementById("vt-edit-name").value.trim();
    const start = document.getElementById("vt-edit-start").value || null;
    const due = document.getElementById("vt-edit-due").value || null;
    if (!name) return showToast("Enter a task name.", "warning");
    if (start && due && due < start) return showToast("The due date can't be before the start date.", "warning");
    const body = {
      task_name: name,
      task_priority: document.getElementById("vt-edit-priority").value,
      task_status: document.getElementById("vt-edit-status").value,
      start_date: start,
      due_date: due,
    };
    const save = document.getElementById("vt-edit-save");
    if (save) save.disabled = true;
    try {
      await patchTask(task.guid, body);
      closeModal();
      showToast("Task saved.", "success");
      await reloadWorkspace();
    } catch (err) {
      showToast(err?.message || "Could not save the task.", "error", 8000);
      if (save) save.disabled = false;
    }
  });
}

function showVersionModal(projectId, versionOrGuid = null) {
  const version = typeof versionOrGuid === "string" ? lastWorkspaceBoards.find((b) => b.guid === versionOrGuid) || null : versionOrGuid;
  const isEdit = !!version;
  const todayIso = todayIsoLocal();
  const currentSection = (workspaceData?.versions || []).find((v) => v.guid && version && v.guid === version.guid)?.section_type || "next";
  const sectionPicker = `
          <div class="form-field" style="grid-column:1 / -1;">
            <span class="form-label">Section</span>
            <div class="vt-section-pick" role="radiogroup" aria-label="Version section">
              ${[
                ["current", "Current", "The release being built now. The old current one is closed."],
                ["next", "Upcoming", "Planned for a later release."],
                ["closed", "Closed", "Released or stopped. Read-only."],
              ]
                .map(([key, label, help]) => `<label><span><input type="radio" name="vr-section" value="${key}" ${currentSection === key ? "checked" : ""}/><strong>${label}</strong></span><span class="form-section-copy">${help}</span></label>`)
                .join("")}
            </div>
          </div>`;

  const formHtml = `
    <div class="modal-form modern-form leave-form board-form-v2">
      <div class="form-section">
        <div class="form-section-header">
          <div><p class="form-eyebrow">Version</p><h3>${isEdit ? "Edit version" : "New version"}</h3></div>
          <p class="form-section-copy">Group tasks under a release version with start and end dates.</p>
        </div>
        <div class="form-grid two-col">
          <div class="form-field with-icon" style="grid-column:1 / -1;">
            <label class="form-label" for="vr-name">Version name</label>
            <div class="input-wrapper"><i class="fa-solid fa-code-branch"></i>
              <input class="input-control" type="text" id="vr-name" placeholder="e.g. v1.2 - Billing" value="${version?.board_name || ""}" />
            </div>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="vr-start-date">Start date</label>
            <div class="input-wrapper"><i class="fa-regular fa-calendar"></i>
              <input class="input-control" type="date" id="vr-start-date" value="${version?.start_date || version?.update_date || todayIso}" />
            </div>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="vr-end-date">End date</label>
            <div class="input-wrapper"><i class="fa-regular fa-calendar-check"></i>
              <input class="input-control" type="date" id="vr-end-date" value="${version?.end_date || ""}" />
            </div>
          </div>
          <div class="form-field with-icon" style="grid-column:1 / -1;">
            <label class="form-label" for="vr-status">Status</label>
            <div class="input-wrapper"><i class="fa-solid fa-signal"></i>
              <select class="input-control" id="vr-status">
                ${PROJECT_STATUS_OPTIONS.map((o) => `<option value="${o}" ${(version?.status || "Active") === o ? "selected" : ""}>${o}</option>`).join("")}
              </select>
            </div>
          </div>
          <div class="form-field" style="grid-column:1 / -1;">
            <label class="form-label" for="vr-desc">Description</label>
            <textarea class="input-control" id="vr-desc" rows="3">${version?.board_description || ""}</textarea>
          </div>
          ${sectionPicker}
        </div>
      </div>
    </div>`;

  // plan 20 (4.7): a click next to the form must not throw the typed values away
  renderModal(isEdit ? "Edit Version" : "New Version", formHtml, "vr-save", "large", "Save", null, { closeOnOutside: false });

  const form = document.getElementById("modal-form");
  form?.querySelector(".modal-body")?.insertAdjacentHTML("afterbegin", `<div id="vr-error" class="vt-form-error" role="alert" hidden></div>`);
  const showError = (message) => {
    const box = document.getElementById("vr-error");
    if (!box) return alert(message);
    box.textContent = message;
    box.hidden = false;
    box.scrollIntoView({ block: "nearest" });
  };
  let saving = false;

  // a submit handler (not a click on the submit button) so the form never reloads the page
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (saving) return; // plan 20 (4.4): a double-click must not create two versions
    const errorBox = document.getElementById("vr-error");
    if (errorBox) errorBox.hidden = true;
    const startDate = document.getElementById("vr-start-date")?.value || "";
    const endDate = document.getElementById("vr-end-date")?.value || "";
    if (startDate && endDate && endDate < startDate) {
      showError("End date cannot be before start date.");
      document.getElementById("vr-end-date")?.focus();
      return;
    }
    const payload = {
      board_name: document.getElementById("vr-name").value.trim(),
      board_description: document.getElementById("vr-desc").value.trim(),
      status: document.getElementById("vr-status").value,
      update_date: startDate || null,
      start_date: startDate || null,
      end_date: endDate || null,
    };
    if (!payload.board_name) {
      showError("Please enter a version name.");
      document.getElementById("vr-name")?.focus();
      return;
    }
    const pickedSection = document.querySelector('input[name="vr-section"]:checked')?.value || currentSection;
    const saveBtn = document.getElementById("vr-save");
    const saveLabel = saveBtn?.innerHTML;
    saving = true;
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Saving…';
    }
    const done = () => {
      saving = false;
      if (saveBtn && saveBtn.isConnected) {
        saveBtn.disabled = false;
        saveBtn.innerHTML = saveLabel;
      }
    };
    try {
      const url = isEdit ? `${API_ROOT}/api/boards/${version.guid}` : `${API_ROOT}/api/projects/${projectId}/boards`;
      const method = isEdit ? "PATCH" : "POST";
      // board create can retry on the server, so allow a little longer than the usual 20 s
      const res = await fetchWithTimeout(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }, 40000);
      const data = await readJson(res);
      if (!(res.ok && data.success)) {
        // plan 20 (4.5/4.6): keep the form open and say what went wrong inside it
        const message = res.status === 409 && data.duplicate
          ? `A version called "${payload.board_name}" already exists in this project. Use another name.`
          : data.error || `The version could not be saved (${res.status}).`;
        showError(message);
        done();
        return;
      }
      const versionId = isEdit ? version.board_id : data.board_id;
      let sectionWarning = "";
      if (versionId && (pickedSection !== currentSection || (!isEdit && pickedSection !== "next"))) {
        try {
          await setVersionSection(projectId, versionId, pickedSection);
        } catch (err) {
          sectionWarning = `Version saved, but its section was not: ${err.message}`;
        }
      }
      closeModal();
      workspaceState.dateKey = null;
      if (sectionWarning) {
        showToast(sectionWarning, "warning", 8000);
      } else if (data.update_date_saved === false) {
        showToast("Version saved without its date. Run the Projects database migration to enable date grouping.", "warning", 8000);
      } else {
        showToast(isEdit ? "Version updated." : "Version created.", "success");
      }
      const { canManage, canCreateBoards, canManageTasks } = getProjectAccess();
      await loadWorkspaceDates(projectId, canManage, canCreateBoards, canManageTasks);
    } catch (err) {
      console.error("Error saving version:", err);
      showError(err?.message ? `Could not reach the server: ${err.message}` : "Could not reach the server. Try again.");
      done();
    }
  });
}

function openWorkspaceTaskForm(projectId, boardId, boardName) {
  if (!getProjectAccess().canManageTasks) {
    alert("You don't have permission to create project tasks.");
    return;
  }
  const internal = workspaceData?.projectId === projectId && workspaceData.category === "internal";
  const safeBoardId = boardId || lastWorkspaceBoards[0]?.board_id || "General";
  const safeBoardName = boardName || lastWorkspaceBoards.find((b) => b.board_id === safeBoardId)?.board_name || safeBoardId;
  const versionOptions = lastWorkspaceBoards.map((board) =>
    `<option value="${board.board_id}" ${board.board_id === safeBoardId ? "selected" : ""}>${board.board_name || board.board_id}</option>`
  ).join("");
  const initialPhaseFields = PHASE_KEYS.map((phase) => `
    <div class="form-field with-icon pw-phase-field">
      <label class="form-label" for="tk-phase-${phase.key}">${phase.label}</label>
      <div class="input-wrapper"><i class="fa-solid fa-circle-half-stroke"></i>
        <select class="input-control" id="tk-phase-${phase.key}">
          ${PHASE_OPTIONS.map((option) => `<option value="${option}" ${option === "Open" ? "selected" : ""}>${option}</option>`).join("")}
        </select>
      </div>
    </div>`).join("");

  const formHtml = `
    <div class="modal-form modern-form leave-form pw-task-modal">
      <div class="form-section">
        <p class="pw-modal-intro">Create a task in <strong>${escapeHtml(internal ? workspaceData.project?.name || safeBoardName : safeBoardName)}</strong>. Assigned work remains available in My Tasks for time tracking.</p>
        <div class="form-grid two-col">
          <div class="form-field with-icon" style="grid-column:1/-1">
            <label class="form-label" for="pw-task-name">Task / feature name <span class="pw-required">*</span></label>
            <div class="input-wrapper"><i class="fa-solid fa-list-check"></i><input class="input-control" id="pw-task-name" maxlength="250" placeholder="e.g. Build release dashboard" required /></div>
          </div>
          <div class="form-field with-icon" style="grid-column:1/-1">
            <label class="form-label" for="pw-task-description">Description</label>
            <div class="input-wrapper"><i class="fa-regular fa-note-sticky"></i><textarea class="input-control" id="pw-task-description" rows="2" placeholder="Add context, links, or acceptance notes"></textarea></div>
          </div>
          <div class="form-field with-icon" ${internal && lastWorkspaceBoards.length < 2 ? 'style="display:none"' : ""}>
            <label class="form-label" for="pw-task-version">${internal ? "Group" : "Version"}</label>
            <div class="input-wrapper"><i class="fa-solid fa-code-branch"></i>
              <select class="input-control" id="pw-task-version">${versionOptions || `<option value="${safeBoardId}">${safeBoardName}</option>`}</select>
            </div>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="pw-task-priority">Priority</label>
            <div class="input-wrapper"><i class="fa-solid fa-flag"></i><select class="input-control" id="pw-task-priority"><option value="Low">Low</option><option value="Medium" selected>Medium</option><option value="High">High</option></select></div>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="pw-task-status">Task status</label>
            <div class="input-wrapper"><i class="fa-solid fa-circle-dot"></i><select class="input-control" id="pw-task-status" disabled><option value="New" selected>New</option></select></div>
          </div>
          <div class="form-field" style="grid-column:1/-1">
            <label class="form-label" for="pw-assigned-to">Assigned contributors <span class="pw-required">*</span></label>
            <div class="multi-select" id="pw-assigned-to"><div class="selected-items"></div><input type="text" placeholder="Select one or more project contributors" class="search-input" /><div class="dropdown"></div></div>
            <small class="form-section-copy" id="pw-contributors-hint">Choose at least one contributor so the task appears in their My Tasks.</small>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="pw-assigned-date">Assigned date</label>
            <div class="input-wrapper"><i class="fa-regular fa-calendar"></i><input class="input-control" id="pw-assigned-date" type="date" readonly /></div>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="pw-due-date">Due date</label>
            <div class="input-wrapper"><i class="fa-regular fa-calendar-check"></i><input class="input-control" id="pw-due-date" type="date" /></div>
          </div>
          <div class="form-field with-icon">
            <label class="form-label" for="pw-due-time">Due time</label>
            <div class="input-wrapper"><i class="fa-regular fa-clock"></i><input class="input-control" id="pw-due-time" type="time" /></div>
          </div>
        </div>
        ${internal ? "" : `<div class="form-section-header" style="margin:18px 0 10px"><div><p class="form-eyebrow">Delivery tracking</p><h3 style="font-size:14px;margin:0">Phase status</h3></div></div>
        <div class="pw-phase-grid">${initialPhaseFields}</div>`}
      </div>
    </div>`;

  renderModal("New task", formHtml, "pw-task-save", "large", "Create task");
  const today = new Date().toISOString().slice(0, 10);
  const assignedDate = document.getElementById("pw-assigned-date");
  const dueDate = document.getElementById("pw-due-date");
  assignedDate.value = today;
  assignedDate.min = today;
  dueDate.min = today;
  let getSelectedContributors = () => [];

  const loadAssignees = internal
    ? listAllEmployees().then((res) => {
        const list = Array.isArray(res) ? res : (res?.items || res?.employees || []);
        return list
          .filter((emp) => isActiveEmployee(emp))
          .map((emp) => {
            const id = emp.employee_id || emp.id || emp.employeeId || emp.crc6f_employeeid || "";
            const name =
              emp.name ||
              emp.fullName ||
              emp.full_name ||
              `${emp.first_name || emp.firstName || emp.crc6f_firstname || ""} ${emp.last_name || emp.lastName || emp.crc6f_lastname || ""}`.trim() ||
              id;
            return { id, name };
          })
          .filter((person) => person.id && person.name);
      })
    : fetch(`${PROJECTS_API}/${encodeURIComponent(projectId)}/contributors`)
        .then((res) => {
          if (!res.ok) throw new Error("Could not load project contributors.");
          return res.json();
        })
        .then((data) =>
          (data.contributors || [])
            .map((person) => ({
              id: person.employee_id || person.employeeId,
              name: person.employee_name || person.employeeName || person.employee_id || person.employeeId || "",
            }))
            .filter((person) => person.id && person.name)
        );

  loadAssignees
    .then((contributors) => {
      if (!contributors.length) {
        const hint = document.getElementById("pw-contributors-hint");
        if (hint) {
          hint.textContent = internal
            ? "No active employees found."
            : "Add contributors to this project before assigning tasks.";
        }
        return;
      }
      const picker = initMultiSelect("pw-assigned-to", contributors);
      getSelectedContributors = picker.getSelected;
    })
    .catch((err) => {
      console.error("Failed to load project contributors:", err);
      const hint = document.getElementById("pw-contributors-hint");
      if (hint) hint.textContent = "Contributors could not be loaded. Close and reopen this form to try again.";
    });

  const taskForm = document.getElementById("modal-form");
  taskForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const title = document.getElementById("pw-task-name").value.trim();
    const selectedContributors = getSelectedContributors();
    if (!title) return showToast("Enter a task name.", "warning");
    if (!selectedContributors.length) return showToast(internal ? "Select at least one employee." : "Select at least one project contributor.", "warning");
    if (dueDate.value && dueDate.value < today) return showToast("Due date cannot be before today.", "warning");
    const versionSelect = document.getElementById("pw-task-version");
    const payload = {
      task_name: title,
      task_description: document.getElementById("pw-task-description").value.trim(),
      task_type: "Task",
      task_priority: document.getElementById("pw-task-priority").value,
      task_status: "New",
      assigned_to: selectedContributors.map((person) => `${person.id}:${person.name}`).join(", "),
      assigned_date: assignedDate.value,
      due_date: dueDate.value || null,
      due_time: document.getElementById("pw-due-time").value || null,
      board_id: versionSelect.value || safeBoardId,
      board_name: versionSelect.selectedOptions?.[0]?.textContent || safeBoardName,
    };
    if (!internal) for (const phase of PHASE_KEYS) payload[phase.key] = document.getElementById(`tk-phase-${phase.key}`).value;

    const saveButton = document.getElementById("pw-task-save");
    saveButton.disabled = true;
    saveButton.textContent = "Saving…";
    try {
      const res = await fetch(`${API_ROOT}/api/projects/${encodeURIComponent(projectId)}/tasks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok || out.success === false) throw new Error(out.error || "Failed to create task.");
      closeModal();
      if (out.phase_fields_saved === false) {
        showToast("Task created and assigned. Run the database migration to save its phase statuses.", "warning", 8000);
      } else {
        showToast("Task created and assigned.", "success");
      }
      const { canManage, canCreateBoards, canManageTasks } = getProjectAccess();
      await loadWorkspaceDates(projectId, canManage, canCreateBoards, canManageTasks);
    } catch (err) {
      showToast(err?.message || "Could not create this task.", "error", 8000);
      saveButton.disabled = false;
      saveButton.textContent = "Create task";
    }
  });
}

function railCollapsed(rail) {
  const legacy = Boolean(readPref("railsCollapsed", false));
  const saved = readPref(`${rail}RailCollapsed`, null);
  return saved === null ? legacy : Boolean(saved);
}

function updateRailChevron(root, rail, isCollapsed) {
  const icon = root.querySelector(`.vt-collapse[data-rail="${rail}"] i`);
  if (icon) icon.className = `fa-solid ${isCollapsed ? "fa-chevron-right" : "fa-chevron-left"}`;
}

function toggleRail(rail) {
  const root = document.querySelector(".vtab");
  if (!root) return;
  if (window.matchMedia("(max-width: 1180px)").matches) {
    root.classList.toggle("drawer-open");
    return;
  }
  const cls = rail === "dates" ? "dates-collapsed" : "projects-collapsed";
  const next = !root.classList.contains(cls);
  root.classList.toggle(cls, next);
  writePref(`${rail}RailCollapsed`, next);
  updateRailChevron(root, rail, next);
}

function toggleRails() {
  const root = document.querySelector(".vtab");
  if (!root) return;
  if (window.matchMedia("(max-width: 1180px)").matches) {
    root.classList.toggle("drawer-open");
    return;
  }
  const next = !(root.classList.contains("projects-collapsed") && root.classList.contains("dates-collapsed"));
  root.classList.toggle("projects-collapsed", next);
  root.classList.toggle("dates-collapsed", next);
  writePref("projectsRailCollapsed", next);
  writePref("datesRailCollapsed", next);
  writePref("railsCollapsed", next);
  updateRailChevron(root, "projects", next);
  updateRailChevron(root, "dates", next);
}

function wireVtabKeys() {
  if (vtabKeysWired) return;
  vtabKeysWired = true;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "[" || e.ctrlKey || e.metaKey || e.altKey) return;
    if (!document.querySelector(".vtab")) return;
    const t = e.target;
    if (t && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))) return;
    if (document.querySelector("#modal-container .modal-overlay")) return;
    e.preventDefault();
    toggleRails();
  });
}

function exportWorkspacePdf() {
  const done = () => {
    document.body.classList.remove("vtab-printing");
    window.removeEventListener("afterprint", done);
  };
  document.body.classList.add("vtab-printing");
  window.addEventListener("afterprint", done);
  window.print();
  setTimeout(done, 1500);
}

async function createDefaultInternalCategories() {
  try {
    const res = await fetch(`${API_ROOT}/api/projects/internal/default-categories`, { method: "POST" });
    const out = await res.json().catch(() => ({}));
    if (!res.ok || out.success === false) throw Object.assign(new Error(out.error || "Could not create the categories."), { status: res.status });
    const made = (out.created || []).length;
    showToast(made ? `Created ${made} internal ${made === 1 ? "category" : "categories"}.` : "All starter categories already exist.", "success");
    await renderProjectsWorkspace(null);
  } catch (err) {
    showToast(err?.message || "Could not create the categories.", err.status === 409 ? "warning" : "error", 8000);
  }
}

/** Plan 20 (5): which page the workspace is on. Projects (#/time-projects) shows Real-Time projects only;
 *  Internal Works (#/time-internal-works) shows internal categories only. */
function workspaceRouteFor(category) {
  return category === "internal" ? "#/time-internal-works" : "#/time-projects";
}

async function renderProjectsWorkspace(selectedId, mode = workspaceState.category) {
  await fetchProjects();
  const appEl = document.getElementById("app-content");
  const { canManage, canCreateBoards } = getProjectAccess();
  wireVtabKeys();

  // the page decides the category; a deep link to a project of the other kind moves to its own page
  workspaceState.category = mode === "internal" ? "internal" : "realtime";
  const linked = selectedId ? projectsCache.find((p) => p.id === selectedId) : null;
  if (linked && projectCategory(linked) !== workspaceState.category) {
    window.location.replace(`${workspaceRouteFor(projectCategory(linked))}?id=${encodeURIComponent(linked.id)}`);
    return;
  }
  const category = workspaceState.category;
  const inCategory = categoryProjects(category);

  if (linked && normalizeProjectStatus(linked.status) !== "Active") workspaceState.projectFilter = "Inactive";
  const visibleProjects = inCategory.filter((project) => {
    const active = normalizeProjectStatus(project.status) === "Active";
    return workspaceState.projectFilter === "Active" ? active : !active;
  });
  const remembered = readPref(`lastProject.${category}`, null);
  const pick = [selectedId, workspaceState.projectId, remembered].find((id) => id && visibleProjects.some((p) => p.id === id));
  const pid = pick || visibleProjects[0]?.id || null;
  if (pid !== workspaceState.projectId) {
    workspaceState.dateKey = null;
    workspaceData = null;
  }
  workspaceState.projectId = pid;
  if (pid) writePref(`lastProject.${category}`, pid);
  const proj = projectsCache.find((p) => p.id === pid);
  const activeCount = inCategory.filter((p) => normalizeProjectStatus(p.status) === "Active").length;
  const inactiveCount = inCategory.length - activeCount;
  const projCollapsed = railCollapsed("projects");
  const datesCollapsed = railCollapsed("dates");
  const projChevron = projCollapsed ? "fa-chevron-right" : "fa-chevron-left";
  const datesChevron = datesCollapsed ? "fa-chevron-right" : "fa-chevron-left";
  const collapsedClasses = [
    projCollapsed ? "projects-collapsed" : "",
    datesCollapsed ? "dates-collapsed" : "",
  ].filter(Boolean).join(" ");
  const isInternal = category === "internal";
  const boardLink = proj && !isInternal
    ? `#/time-projects?id=${encodeURIComponent(proj.id)}&tab=crm`
    : "";

  const pageTitle = isInternal ? "Internal Works" : "Projects";
  appEl.innerHTML = getPageContentHTML(
    pageTitle,
    `${PW_STYLES}
    <div class="vtab ${collapsedClasses}">
      <div class="vt-topbar">
        <div class="vt-topbar-title"><i class="fa-solid fa-diagram-project" style="color:var(--vt-accent)"></i><span title="${escapeHtml(proj?.name || "")}">${escapeHtml(proj?.name || pageTitle)}</span></div>
        <label class="vt-search"><i class="fa-solid fa-magnifying-glass"></i><input id="vt-search" type="search" placeholder="Search tasks, versions, people" value="${escapeHtml(workspaceState.search)}" aria-label="Search tasks and versions" /></label>
        <div class="vt-toggle" role="group" aria-label="View">
          <button class="on" type="button" aria-pressed="true"><i class="fa-solid fa-table-list"></i> Table</button>
          ${boardLink ? `<a href="${boardLink}" title="Kanban board for this project"><i class="fa-solid fa-table-columns"></i> Board</a>` : ""}
        </div>
        <button class="vt-btn" id="vt-export" type="button" ${pid ? "" : "disabled"}><i class="fa-regular fa-file-pdf"></i> Export PDF</button>
        <button class="vt-btn" id="vt-refresh" type="button"><i class="fa-solid fa-rotate"></i> Refresh</button>
      </div>
      ${isInternal ? '<div id="vt-meetings"></div>' : ""}
      <div class="proj-workspace">
        <div class="pw-col pw-projects">
          <div class="pw-col-head">
            <h3><i class="fa-solid fa-layer-group" style="color:#4f46e5"></i> <span class="vt-label">${isInternal ? "Categories" : "Projects"}</span></h3>
            ${canManage ? `<button id="pw-add-project" class="pw-link-btn" type="button"><i class="fa-solid fa-plus"></i> New</button>` : ""}
            <button class="vt-collapse" data-rail="projects" type="button" title="Collapse or expand the projects panel" aria-label="Collapse or expand the projects panel"><i class="fa-solid ${projChevron}"></i></button>
          </div>
          <div class="vt-strip-icons">${visibleProjects
            .slice(0, 20)
            .map((p) => `<button class="vt-strip-dot ${p.id === pid ? "on" : ""}" data-id="${escapeHtml(p.id)}" title="${escapeHtml(p.name)}" style="border-left:3px solid ${projectColor(p.id)}">${escapeHtml(String(p.name || p.id).trim().slice(0, 2).toUpperCase())}</button>`)
            .join("")}</div>
          <div class="vt-rail-body">
            <div class="pw-project-filters" role="tablist" aria-label="Project status">
              <button class="pw-filter-btn ${workspaceState.projectFilter === "Active" ? "active" : ""}" data-filter="Active" role="tab" aria-selected="${workspaceState.projectFilter === "Active"}">Active <span class="pw-filter-count">${activeCount}</span></button>
              <button class="pw-filter-btn ${workspaceState.projectFilter === "Inactive" ? "active" : ""}" data-filter="Inactive" role="tab" aria-selected="${workspaceState.projectFilter === "Inactive"}">Inactive <span class="pw-filter-count">${inactiveCount}</span></button>
            </div>
            <div class="pw-project-list" id="pw-project-list">${renderProjectRows(pid, canManage)}</div>
            ${isInternal && canManage ? `<div class="vt-rail-foot"><button class="vt-btn" id="vt-default-cats" type="button"><i class="fa-solid fa-wand-magic-sparkles"></i> Create default categories</button></div>` : ""}
          </div>
        </div>
        <div class="pw-col pw-dates" id="pw-dates-col">
          <div class="pw-col-head">
            <h3><i class="fa-regular fa-calendar" style="color:#4f46e5"></i> <span class="vt-label">Dates</span></h3>
            ${canCreateBoards && !isInternal && pid ? '<button id="pw-add-date" class="pw-link-btn" type="button"><i class="fa-solid fa-plus"></i> Date</button>' : ""}
            <button class="vt-collapse" data-rail="dates" type="button" title="Collapse or expand the dates panel" aria-label="Collapse or expand the dates panel"><i class="fa-solid ${datesChevron}"></i></button>
          </div>
          <div class="vt-strip-icons" id="vt-date-strip"></div>
          <div class="vt-rail-body">
            <div class="pw-dates-list" id="pw-dates-list">${pid ? '<div class="placeholder-text">Loading…</div>' : '<div class="pw-empty-state">Pick a project to see its dates.</div>'}</div>
          </div>
        </div>
        <div class="pw-col pw-main" id="pw-main-col">
          <div class="pw-main-body" id="pw-main-body" style="padding:0;display:flex;flex-direction:column;min-height:0">${pid
            ? '<div class="placeholder-text">Loading…</div>'
            : `<div class="vt-empty">${inCategory.length ? "No project in this status view." : isInternal ? `No internal work categories yet.${canManage ? " Use “Create default categories” or + New." : ""}` : `No projects yet.${canManage ? " Use + New to add one." : ""}`}</div>`}</div>
        </div>
      </div>
    </div>`,
    ""
  );

  if (isInternal) mountDailyMeetings(document.getElementById("vt-meetings"), { history: true });
  wireProjectRows(canManage);
  document.getElementById("pw-add-project")?.addEventListener("click", () => showProjectModal({ category }));
  document.getElementById("vt-default-cats")?.addEventListener("click", createDefaultInternalCategories);
  document.getElementById("vt-export")?.addEventListener("click", exportWorkspacePdf);
  document.getElementById("vt-refresh")?.addEventListener("click", () => renderProjectsWorkspace(workspaceState.projectId));
  document.querySelectorAll(".vt-collapse").forEach((b) => b.addEventListener("click", () => toggleRail(b.getAttribute("data-rail") || "projects")));
  let searchTimer = null;
  document.getElementById("vt-search")?.addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    const value = e.target.value;
    searchTimer = setTimeout(() => {
      workspaceState.search = value;
      renderWorkspaceMain();
    }, 180);
  });
  document.querySelectorAll(".pw-filter-btn").forEach((button) => {
    button.addEventListener("click", () => {
      const nextFilter = button.getAttribute("data-filter");
      if (nextFilter === workspaceState.projectFilter) return;
      workspaceState.projectFilter = nextFilter;
      workspaceState.dateKey = null;
      renderProjectsWorkspace(null);
    });
  });

  if (pid) await loadWorkspaceDates(pid);
}

// ==========================
// Route entry point
// ==========================
/** Switching between Projects and Internal Works starts from that page's own last project. */
function enterWorkspaceMode(mode) {
  if (workspaceState.category !== mode) {
    workspaceState.projectId = null;
    workspaceState.dateKey = null;
    workspaceData = null;
  }
  workspaceState.category = mode;
}

export const renderProjectsRoute = async () => {
  // Ensure we have projects from backend/local seed
  await fetchProjects();

  // Parse hash query for deep links
  const { id, tab = "details" } = getQuery();

  // "details" and "contributors" keep their existing tabbed page; everything
  // else (no id, or the retired "boards"/"crm" tabs) lands on the new
  // Projects → Dates → Versions workspace.
  if (id && (tab === "details" || tab === "contributors" || tab === "crm")) {
    renderProjectDetails(id, tab);
  } else {
    enterWorkspaceMode("realtime");
    await renderProjectsWorkspace(id || null, "realtime");
  }
};

/** Plan 20 (5): Internal Works page. Same workspace, internal categories only; Contributors and Insights
 *  (tab=contributors / tab=details) open the same project pages as before. */
export const renderInternalWorksRoute = async () => {
  await fetchProjects();
  const { id, tab = "" } = getQuery();
  if (id && (tab === "details" || tab === "contributors")) {
    renderProjectDetails(id, tab);
    return;
  }
  enterWorkspaceMode("internal");
  await renderProjectsWorkspace(id || null, "internal");
};
