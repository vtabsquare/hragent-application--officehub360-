import { isManagerOrAdmin, isL2OrL3User, isSuperAdminUser, isTeamLeadUser } from './utils/accessControl.js';
import { canViewApplication, canUseFunction } from './utils/roleSettings.js';
import { isEnabled } from './features/featureFlags.js';

// Access denied page for non-admin users
const renderAccessDenied = (redirectPath = '#/') => {
  document.getElementById('app-content').innerHTML = `
    <div class="card" style="padding: 40px; text-align: center;">
      <i class="fa-solid fa-lock" style="font-size: 48px; color: #e74c3c; margin-bottom: 16px;"></i>
      <h2>Access Denied</h2>
      <p>You don't have permission to access this page.</p>
      <button class="btn btn-primary" onclick="window.location.hash='${redirectPath}'" style="margin-top: 16px;">
        <i class="fa-solid fa-arrow-left"></i> Go Back
      </button>
    </div>
  `;
};

// Pages about the signed-in person themselves. A super admin has none: nobody tracks them (16 plan, Phase B).
const PERSONAL_PAGES = new Set(['/attendance-my', '/time-tracker', '/time-my-tasks', '/time-my-timesheet', '/leave-tracker', '/leave-my', '/permission', '/compoff']);

const renderNotForRole = () => {
  document.getElementById('app-content').innerHTML = `
    <div class="card" style="padding: 40px; text-align: center;" role="status">
      <i class="fa-solid fa-user-shield" style="font-size: 44px; color: var(--text-secondary); margin-bottom: 16px;"></i>
      <h2>Not available for your role</h2>
      <p style="color: var(--text-secondary);">Full-access admins don't check in, log hours or request leave, so this page doesn't apply to you.</p>
      <a class="btn btn-primary" href="#/" style="margin-top: 16px; display: inline-block;">Go to Home</a>
    </div>`;
};

const loaders = {
  "/": async () => (await import('./pages/home.js')).renderHomePage,
  "/employees": async () => (await import('./pages/employees.js')).renderEmployeesPage,
  "/interns": async () => (await import('./pages/interns.js')).renderInternsPage,
  "/employees/bulk-upload": async () => (await import('./pages/employees.js')).renderBulkUploadPage,
  "/employees/bulk-delete": async () => (await import('./pages/employees.js')).renderBulkDeletePage,
  "/team-management": async () => (await import('./pages/teamManagement.js')).renderTeamManagementPage,
  "/inbox": async () => (await import('./pages/shared.js')).renderInboxPage,
  "/meet": async () => (await import('./pages/meet_redesign.js')).renderMeetPage,
  "/chat": async () => (await import('./pages/chats.js')).renderChatPage,
  "/time-tracker": async () => (await import('./pages/shared.js')).renderTimeTrackerPage,
  "/time-my-tasks": async () => (await import('./pages/shared.js')).renderMyTasksPage,
  "/time-my-timesheet": async () => (await import('./pages/shared.js')).renderMyTimesheetPage,
  "/time-team-timesheet": async () => (await import('./pages/shared.js')).renderTeamTimesheetPage,
  "/time-summary": async () => (await import('./pages/timeSummary.js')).renderTimeSummaryPage, // 22 plan: tasks vs. meetings
  "/time-clients": async () => (await import('./pages/shared.js')).renderTTClientsPage,
  "/time-projects": async () => (await import('./pages/projects.js')).renderProjectsRoute,
  // plan 20 (5): Internal Works has its own page below Projects (same permission as Projects)
  "/time-internal-works": async () => (await import('./pages/projects.js')).renderInternalWorksRoute,
  "/leave-tracker": async () => (await import('./pages/leaveTracker.js')).renderLeaveTrackerPage,
  "/leave-my": async () => (await import('./pages/leaveTracker.js')).renderLeaveTrackerPage,
  "/leave-team": async () => (await import('./pages/leaveTracker.js')).renderLeaveTrackerPage,
  "/leave-settings": async () => (await import('./pages/leaveSettings.js')).renderLeaveSettingsPage,
  "/shift-settings": async () => (await import('./pages/shiftSettings.js')).renderShiftSettingsPage,
  // moved into the Admin Dashboard (16 plan, C2); the old address keeps working
  "/attendance-monitor": async () => async () => { window.location.replace('#/admin-dashboard?tab=today'); },
  "/login-settings": async () => (await import('./pages/loginSettings.js')).renderLoginSettingsPage,
  "/compoff": async () => (await import('./pages/comp_off.js')).renderCompOffPage,
  "/permission": async () => (await import('./pages/permission.js')).renderPermissionPage,
  "/attendance-my": async () => (await import('./pages/attendance.js')).renderMyAttendancePage,
  "/attendance-team": async () => (await import('./pages/attendance.js')).renderTeamAttendancePage,
  "/admin-dashboard": async () => (await import('./pages/adminDashboard.js')).renderAdminDashboardPage,
  "/agent-ops": async () => (await import('./pages/agentOps.js')).renderAgentOpsPage,
  "/assets": async () => (await import('./pages/assets.js')).renderAssetsPage,
  "/attendance-holidays": async () => (await import('./pages/holidays.js')).renderHolidaysPage,
  "/onboarding": async () => (await import('./pages/onboarding.js')).renderOnboardingPage,
  "/interns/detail": async () => (await import('./pages/internDetail.js')).renderInternDetailPage,
  "/faceauth-settings": async () => (await import('./pages/faceAuthSettings.js')).renderFaceAuthSettings,
  "/faceauth-reverify": async () => (await import('./pages/faceAuthReverify.js')).renderFaceAuthReverifyPage,
  "/role-settings": async () => (await import('./pages/roleSettings.js')).renderRoleSettingsPage,
  "/settings": async () => async () => {
    const { renderSettingsLayout } = await import('./components/settingsLayout.js');
    const { getPageContentHTML } = await import('./utils.js');
    document.getElementById('app-content').innerHTML = getPageContentHTML('Settings', renderSettingsLayout('none', `
        <div class="card" style="padding: 40px; text-align: center;">
            <i class="fa-solid fa-gear" style="font-size: 48px; color: var(--text-secondary); margin-bottom: 16px;"></i>
            <h2>Settings</h2>
            <p style="color: var(--text-secondary);">Please select a setting category from the sidebar.</p>
        </div>
    `));
  },
};

// Navigation guard: prevent slow async renders from overwriting the UI
// after the user has already navigated elsewhere.
let __routeNavSeq = 0;
export const getActiveRouteNavSeq = () => __routeNavSeq;

export const router = async () => {
  const navSeq = ++__routeNavSeq;
  // Expose for page modules that want to guard long async work
  try { window.__activeRouteNavSeq = navSeq; } catch {}
  const full = window.location.hash.slice(1) || '/';
  const path = full.split('?')[0] || '/';
  try { window.__activeRoutePath = path; } catch {}

  // If we navigate away from Meet, ensure meet UI artifacts are cleaned up
  if (path !== '/meet') {
    // Call the cleanup function if it exists
    if (typeof window.__cleanupMeetUI === 'function') {
      try { window.__cleanupMeetUI(); } catch (e) { console.warn('cleanupMeetUI error', e); }
    }
    // Also forcefully remove any meet-call-modal from the DOM
    try {
      const modal = document.getElementById('meet-call-modal');
      if (modal) {
        modal.remove();
      }
    } catch (e) {}
  }

  // If another navigation started while we were still here, abort early.
  if (navSeq !== __routeNavSeq) return;

  // Special-case intern detail
  if (path.startsWith('/interns/')) {
    if (!isManagerOrAdmin()) {
      renderAccessDenied("#/employees");
      return;
    }
    const internId = decodeURIComponent(path.substring('/interns/'.length));
    const renderInternDetailPage = await loaders['/interns/detail']();
    await renderInternDetailPage(internId);
    updateActiveNav('/interns');
    return;
  }

  // 18 plan P2: the Clients section is hidden until further notice (data and API are kept)
  if (path === '/time-clients' && !isEnabled('CLIENTS_SECTION')) {
    import('./components/toast.js').then(({ showToast }) => showToast('Clients section is temporarily unavailable.', 'info')).catch(() => {});
    window.location.replace('#/time-projects');
    return;
  }

  if (path === '/time-summary' && !isEnabled('TIME_SUMMARY')) {
    window.location.replace('#/');
    return;
  }

  // Chat and Meet modules are disabled for testing — redirect to home
  if (path === '/chat' || path === '/meet') {
    window.location.hash = '#/';
    return;
  }

  if (PERSONAL_PAGES.has(path) && isSuperAdminUser()) {
    renderNotForRole();
    updateActiveNav(path);
    return;
  }

  let renderer;
  try {
    const loadFn = loaders[path] || loaders['/'];
    renderer = await loadFn();
  } catch (err) {
    console.error('Failed to load page module:', path, err);
    document.getElementById('app-content').innerHTML = `<div class="card" style="padding:40px;text-align:center;"><h3>Page failed to load</h3><p>Please refresh the page.</p></div>`;
    return;
  }

  if (navSeq !== __routeNavSeq) return;

  // Access checks
  if (path.startsWith('/employees')) {
    if (!canViewApplication('employees')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/team-management') {
    if (!canViewApplication('team_management')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/employees/bulk-upload' || path === '/employees/bulk-delete') {
    if (!canUseFunction('view_employee_directory')) {
      renderAccessDenied("#/employees");
      return;
    }
  }
  if (path === '/interns') {
    if (!canViewApplication('interns')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/time-team-timesheet') {
    if (!canViewApplication('time_team_timesheet')) {
      renderAccessDenied("#/time-my-timesheet");
      return;
    }
  }
  if (path === '/time-summary') {
    if (!canViewApplication('time_my_timesheet') && !canViewApplication('time_team_timesheet')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/time-clients') {
    if (!canViewApplication('time_clients')) {
      renderAccessDenied("#/time-my-timesheet");
      return;
    }
  }
  if (path === '/leave-team') {
    if (!canViewApplication('leave_team')) {
      renderAccessDenied("#/leave-my");
      return;
    }
    window.__leaveViewMode = "team";
  } else if (path === '/leave-my') {
    window.__leaveViewMode = "my";
  }
  if (path === '/login-settings') {
    if (!canViewApplication('login_settings')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/shift-settings') {
    if (!canViewApplication('shift_settings')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/attendance-team') {
    if (!canViewApplication('attendance_team')) {
      renderAccessDenied("#/attendance-my");
      return;
    }
  }
  if (path === '/admin-dashboard') {
    if (!canViewApplication('admin_dashboard') && !canViewApplication('attendance_monitor')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/agent-ops') {
    // Anyone signed in may view their own personal Agent Alerts at #/agent-ops?tab=alerts.
    // The full VTAB Agents console remains restricted to admins / L2+ / team leads.
    const q = new URLSearchParams(String(window.location.hash || '').split('?')[1] || '');
    const alertsOnly = q.get('tab') === 'alerts';
    if (!alertsOnly && !(canViewApplication('admin_dashboard') || isL2OrL3User() || isTeamLeadUser())) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/onboarding') {
    if (!canViewApplication('onboarding')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/faceauth-settings') {
    if (!canViewApplication('faceauth_settings')) {
      renderAccessDenied("#/");
      return;
    }
  }
  if (path === '/role-settings') {
    if (!canViewApplication('role_settings')) {
      renderAccessDenied("#/");
      return;
    }
  }

  try {
    await renderer();
  } catch (err) {
    console.error('Page render error:', path, err);
    document.getElementById('app-content').innerHTML = `<div class="card" style="padding:40px;text-align:center;"><h3>Something went wrong</h3><p>${err.message || 'Unknown error'}</p><button class="btn btn-primary" onclick="location.reload()" style="margin-top:12px;">Reload</button></div>`;
  }
  if (navSeq !== __routeNavSeq) return;
  updateActiveNav(path);
};

const updateActiveNav = (path) => {
  let page = (path === '/') ? 'home' : path.slice(1);
  if (['leave-settings', 'shift-settings', 'login-settings', 'faceauth-settings', 'role-settings'].includes(page)) {
    page = 'settings';
  }

  document.querySelectorAll('.nav-group').forEach((group) => {
    group.classList.remove('open');
    group.querySelector('.nav-toggle')?.classList.remove('active');
  });

  document.querySelectorAll('.nav-link').forEach((linkEl) => {
    const link = linkEl;
    const linkPage = link.dataset.page;
    const isActive = linkPage === page;
    link.classList.toggle('active', isActive);

    if (isActive) {
      const parentGroup = link.closest('.nav-group');
      if (parentGroup) {
        parentGroup.classList.add('open');
        parentGroup.querySelector('.nav-toggle')?.classList.add('active');
      }
    }
  });
};

export const initRouter = () => {
  window.addEventListener('hashchange', router);
  window.addEventListener('load', () => {
    if (!window.location.hash) {
      window.location.hash = '#/';
    }
    router();
  });
};