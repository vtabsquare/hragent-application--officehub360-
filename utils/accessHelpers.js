import { normalizeRole } from './accessControl.js';

/** Role and flags for a user record from the server. The access level decides; a job title never makes an admin. */
export const deriveRoleInfo = (payload = {}) => {
  const role = normalizeRole(payload.access_level) || normalizeRole(payload.accessLevel)
    || normalizeRole(payload.access) || normalizeRole(payload.role) || 'L1';
  const isSuperAdmin = role === 'L5';
  const isAdmin = isSuperAdmin || role === 'L3';
  const isManager = Boolean(isAdmin || role === 'L2' || payload.is_manager);
  return { role, isAdmin, isSuperAdmin, isManager };
};
