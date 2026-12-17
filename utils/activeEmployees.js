// activeEmployees.js - one place that decides whether an employee row is active (18 plan, P0/P3).
// Rows come in several shapes (crc6f_activeflag, active, status), so every form is accepted.

const TRUE_VALUES = new Set([true, 1, 'true', 'True', 'TRUE', '1', 'Active', 'active', 'ACTIVE', 'yes', 'Yes']);

export function isActiveEmployee(e) {
  if (!e || typeof e !== 'object') return false;
  const keys = ['crc6f_activeflag', 'active', 'activeflag', 'active_flag', 'is_active', 'isActive'];
  for (const k of keys) {
    if (k in e && e[k] !== null && e[k] !== undefined && e[k] !== '') return TRUE_VALUES.has(e[k]);
  }
  if (typeof e.status === 'string' && e.status) return e.status.toLowerCase() === 'active';
  return true; // no flag at all: treat as active, the same as the database default
}

export function onlyActive(list) {
  return (Array.isArray(list) ? list : []).filter(isActiveEmployee);
}
