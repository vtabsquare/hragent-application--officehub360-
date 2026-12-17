// roleLabel.js - how a role is shown to people (18 plan, P4).
// The top role is stored as L5 / 'superadmin' and is never renamed in data; on screen it reads "Admin (full access)".
export const FULL_ACCESS_LABEL = 'Admin (full access)';

export function displayRole(role) {
  const r = String(role ?? '').trim();
  const key = r.toLowerCase().replace(/[\s_-]/g, '');
  if (key === 'l5' || key === 'superadmin') return FULL_ACCESS_LABEL;
  return r;
}
