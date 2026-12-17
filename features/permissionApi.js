import { API_BASE_URL } from '../config.js';

const BASE_URL = API_BASE_URL.replace(/\/$/, '');

const withQuery = (path, params = {}) => {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    qs.set(key, String(value));
  });
  const query = qs.toString();
  return `${BASE_URL}${path}${query ? `?${query}` : ''}`;
};

const normalizeRequest = (item = {}) => ({
  id: item.id || item.request_id || item.requestId || '',
  permissionId: item.permission_id || item.permissionId || '',
  employeeId: item.employee_id || item.employeeId || '',
  date: item.date || '',
  startTime: item.start_time || item.startTime || '',
  endTime: item.end_time || item.endTime || '',
  reason: item.reason || '',
  status: item.status || 'Pending',
  approvedBy: item.approved_by || item.approvedBy || '',
  approvedOn: item.approved_on || item.approvedOn || '',
  rejectionReason: item.rejection_reason || item.rejectionReason || '',
  pausedAt: item.paused_at || item.pausedAt || '',
  createdAt: item.created_at || item.createdAt || '',
  compensationMode: item.compensation_mode || item.compensationMode || 'none',
  makeupDate: item.makeup_date || item.makeupDate || null,
  compensationHours: Number(item.compensation_hours ?? item.compensationHours ?? 0) || 0,
  compensated: !!(item.compensated ?? false),
  compensatedAt: item.compensated_at || item.compensatedAt || '',
  appliedBy: item.applied_by || item.appliedBy || '',
  appliedForOthers: !!(item.applied_for_others ?? item.appliedForOthers ?? false),
  // 18 plan P1: computed on the server (pending / partial / completed / overdue / cancelled / not_required)
  compensation: normalizeCompensation(item.compensation),
});

function normalizeCompensation(c) {
  if (!c || typeof c !== 'object') return null;
  return {
    status: c.status || 'pending',
    requiredHours: Number(c.required_hours ?? 0) || 0,
    compensatedHours: Number(c.compensated_hours ?? 0) || 0,
    remainingHours: Number(c.remaining_hours ?? 0) || 0,
    deadline: c.deadline || null,
  };
}

const normalizeDueRow = (item = {}) => ({
  id: item.id || '',
  permissionId: item.permission_id || '',
  employeeId: item.employee_id || '',
  employeeName: item.employee_name || item.employee_id || '',
  permissionDate: item.permission_date || '',
  startTime: item.start_time || '',
  endTime: item.end_time || '',
  hoursDue: Number(item.hours_due ?? 0) || 0,
  requiredHours: Number(item.required_hours ?? item.hours_due ?? 0) || 0,
  compensatedHours: Number(item.compensated_hours ?? 0) || 0,
  remainingHours: Number(item.remaining_hours ?? item.hours_due ?? 0) || 0,
  makeupDate: item.makeup_date || null,
  compensationMode: item.compensation_mode || 'none',
  status: item.status || (item.overdue ? 'overdue' : 'pending'),
  overdue: !!item.overdue,
});

/** "1h 15m" from hours. */
export const formatHoursMinutes = (hours) => {
  const mins = Math.round((Number(hours) || 0) * 60);
  if (mins < 60) return `${mins}m`;
  const m = mins % 60;
  return m ? `${Math.floor(mins / 60)}h ${m}m` : `${Math.floor(mins / 60)}h`;
};

export const COMPENSATION_BADGES = {
  pending: { label: 'Pending compensation', cls: 'comp-badge comp-pending' },
  partial: { label: 'Partially compensated', cls: 'comp-badge comp-partial' },
  completed: { label: 'Completed', cls: 'comp-badge comp-completed' },
  overdue: { label: 'Overdue', cls: 'comp-badge comp-overdue' },
  cancelled: { label: 'Cancelled', cls: 'comp-badge comp-cancelled' },
  not_required: { label: 'Not required', cls: 'comp-badge comp-cancelled' },
};

/** Badge HTML for a compensation status; partial shows "1h 15m / 2h". */
export const compensationBadgeHTML = (status, compensated = 0, required = 0) => {
  const b = COMPENSATION_BADGES[status] || COMPENSATION_BADGES.pending;
  const extra = status === 'partial' ? ` <small>${formatHoursMinutes(compensated)} / ${formatHoursMinutes(required)}</small>` : '';
  return `<span class="${b.cls}" title="${b.label}">${b.label}${extra}</span>`;
};

const readJson = async (response, fallback) => {
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.success === false) {
    throw new Error(data.error || data.message || fallback);
  }
  return data;
};

/** Admin: full record, computed status, attendance on both days and the history log. */
export const getCompensationDetail = async (id) => {
  const response = await fetch(`${BASE_URL}/api/permissions/${encodeURIComponent(id)}/compensation`, { cache: 'no-store' });
  return readJson(response, 'Failed to load compensation details');
};

/** Admin: re-read the makeup day's attendance and save the credited hours from it. */
export const recalculateCompensation = async (id) => {
  const response = await fetch(`${BASE_URL}/api/permissions/${encodeURIComponent(id)}/compensation/recalculate`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
  });
  return readJson(response, 'Failed to recalculate compensation');
};

/** Admin correction: { compensated_hours?, status?, makeup_date?, reason } - reason is required. */
export const correctCompensation = async (id, body) => {
  const response = await fetch(`${BASE_URL}/api/permissions/${encodeURIComponent(id)}/compensation`, {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
  });
  return readJson(response, 'Failed to save the correction');
};

export const fetchPermissionRequests = async (filters = {}) => {
  const url = withQuery('/api/permissions', {
    status: filters.status,
    employee_id: filters.employeeId,
    date: filters.date,
  });
  const response = await fetch(url, { cache: 'no-store' });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.message || 'Failed to fetch permission requests');
  }
  return (data.requests || []).map(normalizeRequest);
};

export const createPermissionRequest = async (requestData = {}) => {
  const response = await fetch(`${BASE_URL}/api/permissions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(requestData),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.message || 'Failed to create permission request');
  }
  return normalizeRequest(data.request || requestData);
};

export const approvePermissionRequest = async (requestId, approvedBy) => {
  const response = await fetch(`${BASE_URL}/api/permissions/${encodeURIComponent(requestId)}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ approved_by: approvedBy }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.message || 'Failed to approve permission request');
  }
  return data;
};

export const rejectPermissionRequest = async (requestId, rejectedBy, reason = '') => {
  const response = await fetch(`${BASE_URL}/api/permissions/${encodeURIComponent(requestId)}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rejected_by: rejectedBy, reason }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.message || 'Failed to reject permission request');
  }
  return data;
};

/** Org-wide list of outstanding permission compensations, for the Admin Dashboard panel. */
export const fetchCompensationDue = async (status = 'all') => {
  const response = await fetch(withQuery('/api/permissions/compensation-due', { status }), { cache: 'no-store' });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    throw new Error(data.error || data.message || 'Failed to fetch compensation due list');
  }
  return (data.due || []).map(normalizeDueRow);
};

/** For the dashboard banner: is the employee currently inside an approved-or-not permission window today? */
export const fetchActivePermission = async (employeeId) => {
  const response = await fetch(`${BASE_URL}/api/permissions/active/${encodeURIComponent(employeeId)}`, { cache: 'no-store' });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.success) {
    return { active: false };
  }
  return {
    active: !!data.active,
    request: data.request ? normalizeRequest(data.request) : null,
  };
};
