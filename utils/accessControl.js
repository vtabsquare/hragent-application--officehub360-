import { state } from '../state.js';

// Rank, not number: employee (L1) < team lead (L4) < manager (L2) < admin (L3) < super admin (L5).
// Rights come from the access level only: never from a job title, an employee ID or an email address.
export const ROLE_NAMES = { L1: 'User', L4: 'Team Lead', L2: 'Manager', L3: 'Admin', L5: 'Admin (full access)' };

/** 'L1'..'L5' out of whatever was stored ("l3", "L 3", "Level 3"), or '' when there is no level in it. */
export const normalizeRole = (value) => {
  const m = String(value || '').trim().toUpperCase().match(/^(?:LEVEL|L)\s*([1-5])$/);
  return m ? `L${m[1]}` : '';
};

export const getUserAccessContext = () => {
  let persistedRole = '';
  let persistedAuthUser = null;
  try {
    persistedRole = localStorage.getItem('role') || '';
    const rawAuth = localStorage.getItem('auth');
    if (rawAuth) {
      const parsed = JSON.parse(rawAuth);
      persistedAuthUser = parsed?.user || null;
    }
  } catch {
    persistedRole = '';
    persistedAuthUser = null;
  }

  const role = normalizeRole(
    state.user?.access_level ||
    state.user?.accessLevel ||
    state.user?.access ||
    state.user?.role ||
    persistedAuthUser?.access_level ||
    persistedAuthUser?.accessLevel ||
    persistedAuthUser?.access ||
    persistedAuthUser?.role ||
    persistedRole
  );
  const empId = String(state.user?.id || '').trim().toUpperCase();
  const email = String(state.user?.email || '').trim().toLowerCase();

  const derivedRole = role || 'L1';
  const isSuperAdmin = derivedRole === 'L5';
  const isAdmin = isSuperAdmin || derivedRole === 'L3';
  // a "Manager" job title still marks a manager, as the server does; the team list decides whose requests they see
  const isManager = Boolean(isAdmin || derivedRole === 'L2' || state.user?.is_manager);

  return {
    role: derivedRole,
    empId,
    email,
    isAdmin,
    isSuperAdmin,
    isManager,
  };
};

export const isAdminUser = () => getUserAccessContext().isAdmin;

export const isSuperAdminUser = () => getUserAccessContext().isSuperAdmin;

/** Managers, admins and super admins. */
export const isL2OrL3User = () => ['L2', 'L3', 'L5'].includes(getUserAccessContext().role);

export const isManagerOrAdmin = () => getUserAccessContext().isManager;

/** May correct other people's comp-off balances (the server still checks whose). */
export const isL3User = isManagerOrAdmin;

export const isTeamLeadUser = () => getUserAccessContext().role === 'L4';
