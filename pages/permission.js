import { state } from "../state.js";
import { getPageContentHTML } from "../utils.js";
import { renderModal, closeModal } from "../components/modal.js";
import { updateNotificationBadge } from "../features/notificationApi.js";
import {
  createPermissionRequest,
  fetchPermissionRequests,
  compensationBadgeHTML,
  formatHoursMinutes,
} from "../features/permissionApi.js";
import "../features/compensation.css";
import { fetchShiftSettings } from "../features/shiftSettingsApi.js";
import { listEmployees } from "../features/employeeApi.js";
import { isAdminUser } from "../utils/accessControl.js";

// -------------------------------------------------------------
// Local time helpers (disable past times for today's date)
// -------------------------------------------------------------
const getTodayDateStr = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

const toDateStr = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

const getNowTimeStr = () => {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};

/** Remaining days of the current work week (today .. Fri/Sat), excluding Sunday. */
const getRemainingWorkWeekDates = (workWeek = "mon-sat") => {
  const today = new Date();
  const monday = new Date(today);
  const isoDow = (today.getDay() + 6) % 7; // Mon=0 ... Sun=6
  monday.setDate(today.getDate() - isoDow);
  const lastIdx = workWeek === "mon-fri" ? 4 : 5; // Fri or Sat offset from Monday
  const dates = [];
  for (let i = isoDow; i <= lastIdx; i++) {
    const d = new Date(monday);
    d.setDate(monday.getDate() + i);
    dates.push(toDateStr(d));
  }
  return dates;
};

const formatCompensationLabel = (req) => {
  if (!req.compensationMode || req.compensationMode === "none") return "-";
  const c = req.compensation; // 18 plan P1: status worked out on the server
  if (c) {
    if (c.status === "not_required") return "-";
    const left = ["pending", "partial", "overdue"].includes(c.status)
      ? `<div class="subtle" style="font-size:12px;">${formatHoursMinutes(c.remainingHours)} left &middot; by ${c.deadline || "-"}</div>`
      : "";
    return `${compensationBadgeHTML(c.status, c.compensatedHours, c.requiredHours)}${left}`;
  }
  if (req.compensated) return `✅ Compensated (${req.compensationHours}h)`;
  const label = req.compensationMode === "today" ? "Today" : `Makeup: ${req.makeupDate || "-"}`;
  return `⏳ ${req.compensationHours}h due (${label})`;
};

const getPermissionContentHTML = () => {
  const uniqueRequests = (state.permissionRequests || [])
    .filter((req, idx, arr) => arr.findIndex((r) => r.id === req.id) === idx);

  const requestRows = uniqueRequests
    .map(
      (req) => `
        <tr>
            <td>${req.date}</td>
            <td>${req.startTime} - ${req.endTime}</td>
            <td>${req.reason || "-"}</td>
            <td><span class="status-badge ${req.status.toLowerCase()}">${req.status}</span></td>
            <td>${formatCompensationLabel(req)}</td>
            <td>${req.appliedForOthers ? `👤 ${req.appliedBy || "Admin"}` : "-"}</td>
        </tr>
    `
    )
    .join("");

  return `
        <div class="card">
            <h3 style="margin-bottom: 0.5rem;">My Permission Requests</h3>
            <p class="subtle" style="margin-bottom: 1.5rem;">
                Attendance automatically pauses at the start time you request, whether or not it has
                been approved yet. Approval is just for record-keeping. You must click Check In yourself
                to resume once you're back.
            </p>
            <div class="table-container">
                <table class="table">
                    <thead>
                        <tr>
                            <th>Date</th>
                            <th>Time</th>
                            <th>Reason</th>
                            <th>Status</th>
                            <th>Compensation</th>
                            <th>Applied By Admin</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${requestRows ||
    `<tr><td colspan="6" class="placeholder-text">No permission requests found.</td></tr>`
    }
                    </tbody>
                </table>
            </div>
        </div>
    `;
};

export const renderPermissionPage = async () => {
  document.getElementById("app-content").innerHTML = `
    <div class="loading-screen">
      <p>Loading Permission requests...</p>
    </div>
  `;

  state.permissionRequests = [];

  try {
    const empId = state.user?.id || state.user?.employee_id;
    if (empId) {
      state.permissionRequests = await fetchPermissionRequests({ employeeId: empId });
    }
  } catch (err) {
    console.error("Error fetching permission requests:", err);
    state.permissionRequests = [];
  }

  const applyForOthersBtn = isAdminUser()
    ? `
    <button id="apply-permission-others-btn" class="btn btn-secondary">
      <i class="fa-solid fa-user-plus"></i> APPLY FOR OTHERS
    </button>
  `
    : "";
  const controls = `
    <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
        <button id="request-permission-btn" class="btn btn-primary">
          <i class="fa-solid fa-plus"></i> REQUEST PERMISSION
        </button>
        ${applyForOthersBtn}
    </div>
  `;
  const content = getPermissionContentHTML();

  document.getElementById("app-content").innerHTML = getPageContentHTML(
    "Permission",
    content,
    controls
  );
  // Note: the "REQUEST PERMISSION" / "APPLY FOR OTHERS" button clicks are
  // handled by the global delegated click listener in index.js (mirrors
  // request-compoff-btn).
};

export const showRequestPermissionModal = async (options = {}) => {
  const applyForOthers = Boolean(options?.applyForOthers);

  if (applyForOthers && !isAdminUser()) {
    alert("Only admins can apply permission for other employees.");
    return;
  }

  const today = getTodayDateStr();
  const nowTime = getNowTimeStr();
  const selfEmpId = String(state.user?.id || state.user?.employee_id || "").toUpperCase();

  // Look up the employee's work week (mon-fri / mon-sat) to constrain the
  // "Compensate This Week" makeup-day picker to real remaining work days.
  // For "apply for others" this is refreshed once an employee is picked.
  let workWeek = "mon-sat";
  try {
    const empId = applyForOthers ? "" : selfEmpId;
    const settings = await fetchShiftSettings();
    const row = (settings?.employees || []).find(
      (e) => String(e.employee_id || "").toUpperCase() === String(empId || "").toUpperCase()
    );
    workWeek = row?.work_week || settings?.defaults?.work_week || "mon-sat";
  } catch (err) {
    console.warn("[PERMISSION] Could not load work week, defaulting to mon-sat:", err);
  }
  const remainingWorkDates = getRemainingWorkWeekDates(workWeek);

  const employeeSelectionField = applyForOthers
    ? `
                    <div class="form-field">
                        <label class="form-label" for="permissionEmployeeId">Employee</label>
                        <select id="permissionEmployeeId" class="input-control" required>
                            <option value="" selected>Select employee</option>
                        </select>
                    </div>
      `
    : "";

  const formHTML = `
        <div class="modal-form modern-form leave-form permission-request-form">
            <input type="hidden" id="permission-apply-mode" value="${applyForOthers ? "others" : "self"}">
            <div class="form-section">
                <div class="form-grid">
                    ${employeeSelectionField}
                    <div class="form-field">
                        <label class="form-label" for="permissionDate">Date</label>
                        <input type="date" id="permissionDate" class="input-control" value="${today}" ${applyForOthers ? "readonly" : ""} required>
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="permissionStartTime">Start Time</label>
                        <input type="time" id="permissionStartTime" class="input-control" required>
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="permissionEndTime">End Time</label>
                        <input type="time" id="permissionEndTime" class="input-control" required>
                    </div>
                    <div class="form-field" style="grid-column: 1 / -1;">
                        <label class="form-label" for="permissionReason">Reason</label>
                        <textarea id="permissionReason" class="input-control" rows="4" placeholder="Enter reason" required></textarea>
                    </div>
                    <div class="form-field" style="grid-column: 1 / -1;">
                        <label class="form-label">Compensation</label>
                        <p class="subtle" style="margin: 0 0 8px 0; font-size: 0.85rem;">
                            If this permission falls near/at the end of your shift, you can choose to make up
                            the hours instead of ending your day short.
                        </p>
                        <div style="display:flex; gap: 16px; flex-wrap: wrap;">
                            <label style="display:flex; align-items:center; gap:6px; font-weight:normal;">
                                <input type="radio" name="compensationMode" value="none" checked> Don't compensate
                            </label>
                            <label style="display:flex; align-items:center; gap:6px; font-weight:normal;">
                                <input type="radio" name="compensationMode" value="today"> Compensate today
                            </label>
                            <label style="display:flex; align-items:center; gap:6px; font-weight:normal;">
                                <input type="radio" name="compensationMode" value="week"> Compensate this week
                            </label>
                        </div>
                        <div id="permissionMakeupDateField" class="form-field" style="margin-top: 10px; display:none;">
                            <label class="form-label" for="permissionMakeupDate">Makeup Day (this week)</label>
                            <select id="permissionMakeupDate" class="input-control">
                                ${remainingWorkDates.map((d) => `<option value="${d}">${d}</option>`).join("")}
                            </select>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    `;
  renderModal(
    applyForOthers ? "Apply Permission for Others" : "Request Permission",
    formHTML,
    "submit-permission-btn",
    "normal",
    applyForOthers ? "Apply Permission" : "Submit"
  );

  // Populate the employee dropdown for "apply for others".
  if (applyForOthers) {
    const employeeSel = document.getElementById("permissionEmployeeId");
    if (employeeSel) {
      try {
        const allEmployees = await listEmployees(1, 5000);
        const options = (allEmployees.items || [])
          .map((emp) => {
            const employeeId = String(emp.employee_id || emp.id || "").trim().toUpperCase();
            const employeeName =
              `${emp.first_name || ""} ${emp.last_name || ""}`.trim() || emp.name || employeeId;
            return { employeeId, employeeName };
          })
          .filter((emp) => emp.employeeId && emp.employeeId !== selfEmpId)
          .sort((a, b) => a.employeeName.localeCompare(b.employeeName, undefined, { sensitivity: "base" }));

        options.forEach((emp) => {
          const option = document.createElement("option");
          option.value = emp.employeeId;
          option.textContent = `${emp.employeeName} (${emp.employeeId})`;
          employeeSel.appendChild(option);
        });
      } catch (err) {
        console.warn("Failed to load employee options for apply-for-others:", err);
        employeeSel.innerHTML = '<option value="" selected>Unable to load employees</option>';
      }
    }
  }

  const dateInput = document.getElementById("permissionDate");
  const startInput = document.getElementById("permissionStartTime");

  // Show/hide the makeup-day picker based on the selected compensation mode.
  const makeupField = document.getElementById("permissionMakeupDateField");
  document.querySelectorAll('input[name="compensationMode"]').forEach((radio) => {
    radio.addEventListener("change", (e) => {
      makeupField.style.display = e.target.value === "week" ? "block" : "none";
    });
  });
};

export const handleRequestPermission = async (e) => {
  e.preventDefault();

  const applyMode = String(
    document.getElementById("permission-apply-mode")?.value || "self"
  ).trim().toLowerCase();
  const applyForOthers = applyMode === "others";
  const selfEmpId = String(state.user?.id || state.user?.employee_id || "").toUpperCase();

  if (applyForOthers && !isAdminUser()) {
    alert("Only admins can apply permission for other employees.");
    return;
  }

  const employeeId = applyForOthers
    ? String(document.getElementById("permissionEmployeeId")?.value || "").trim().toUpperCase()
    : selfEmpId;
  const date = document.getElementById("permissionDate")?.value || "";
  const startTime = document.getElementById("permissionStartTime")?.value || "";
  const endTime = document.getElementById("permissionEndTime")?.value || "";
  const reason = document.getElementById("permissionReason")?.value || "";
  const trimmedReason = reason.trim();
  const compensationMode =
    document.querySelector('input[name="compensationMode"]:checked')?.value || "none";
  const makeupDate = document.getElementById("permissionMakeupDate")?.value || "";

  if (applyForOthers && !employeeId) {
    alert("Please select an employee.");
    return;
  }

  if (!employeeId || !date || !startTime || !endTime || !trimmedReason) {
    alert("Please fill all required fields.");
    return;
  }

  if (endTime <= startTime) {
    alert("End time must be after start time.");
    return;
  }

  const today = getTodayDateStr();
  if (date < today) {
    alert("Cannot apply permission for a past date.");
    return;
  }
  if (compensationMode === "week" && !makeupDate) {
    alert("Please select a makeup day for this week.");
    return;
  }

  try {
    await createPermissionRequest({
      employee_id: employeeId,
      date,
      start_time: startTime,
      end_time: endTime,
      reason: trimmedReason,
      compensation_mode: compensationMode,
      makeup_date: compensationMode === "week" ? makeupDate : undefined,
      applied_for_others: applyForOthers,
      applied_by: applyForOthers ? selfEmpId : undefined,
    });
    closeModal();
    await renderPermissionPage();
    await updateNotificationBadge();
  } catch (err) {
    console.error("Error creating permission request:", err);
    alert(`❌ Failed to submit permission request: ${err.message || err}`);
  }
};
