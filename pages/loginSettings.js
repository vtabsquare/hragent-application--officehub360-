// loginSettings.js - Login Settings page for admin to manage login accounts

import { state } from '../state.js';
import { getPageContentHTML } from '../utils.js';
import { renderModal, closeModal } from '../components/modal.js';
import { listLoginAccounts, createLoginAccount, updateLoginAccount, deleteLoginAccount, fetchAuthSessionEvents, triggerForceLogout } from '../features/loginSettingsApi.js';
import { fetchCustomRoles } from '../features/roleSettingsApi.js';
import { confirmSuperAdmin } from '../features/superAdminConfirm.js';
import { getUserAccessContext } from '../utils/accessControl.js';
import { canUseFunction, canViewApplication } from '../utils/roleSettings.js';
import { renderSettingsLayout } from '../components/settingsLayout.js';

let currentLoginSettingsView = 'accounts';
let currentLoginStatusFilter = 'active';
let cachedLoginAccounts = [];
let cachedAuthSessionEvents = [];

const LOGIN_STATUS_FILTERS = ['active', 'inactive', 'all'];
const isAccountActive = (acc) => String(acc?.userStatus || '').trim().toLowerCase() === 'active';

const DEFAULT_ROLES = [
    { key: 'L1', name: 'L4' },
    { key: 'L2', name: 'L2' },
    { key: 'L4', name: 'L3' },
    { key: 'L3', name: 'L1' },
    { key: 'L5', name: 'L0' }
];
// UI-only display labels (backend keys L1–L5 stay completely unchanged)
const UI_ACCESS_LEVEL_LABELS = {
    L1: 'L4', // User
    L4: 'L3', // Team Lead
    L2: 'L2', // Manager
    L3: 'L1', // Admin
    L5: 'L0', // Super Admin / Admin (full access)
};
let availableRoles = [...DEFAULT_ROLES];

const formatLastLogin = (value) => {
    if (!value) return 'N/A';
    try {
        // If value already looks like ISO, let Date try to parse it
        const d = new Date(value);
        if (!isNaN(d.getTime())) {
            return d.toLocaleString('en-IN', {
                year: 'numeric',
                month: '2-digit',
                day: '2-digit',
                hour: '2-digit',
                minute: '2-digit',
            });
        }
        return String(value);
    } catch {
        return String(value);
    }
};

const formatAccessLevelLabel = (level) => {
    const normalized = String(level || '').trim().toUpperCase();
    if (UI_ACCESS_LEVEL_LABELS[normalized]) return UI_ACCESS_LEVEL_LABELS[normalized];
    const role = availableRoles.find(r => r.key.toUpperCase() === normalized);
    return role ? role.name : (level || '');
};

const formatAuthEventType = (eventType = '') => {
    const normalized = String(eventType || '').trim().toLowerCase();
    if (normalized === 'login') return 'Login';
    if (normalized === 'logout') return 'Logout';
    if (normalized === 'force_logout') return 'Force Logout';
    return normalized || '-';
};

const formatAuthEventTime = (value) => {
    if (!value) return '-';
    try {
        const d = new Date(value);
        if (!isNaN(d.getTime())) {
            return d.toLocaleString('en-IN', {
                year: 'numeric',
                month: '2-digit',
                day: '2-digit',
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit',
            });
        }
    } catch {
    }
    return String(value);
};

const buildAuthSessionsHTML = (events = [], accounts = []) => {
    const activeAccounts = accounts.filter(a => String(a.userStatus || '').toLowerCase() === 'active');

    const activeRows = activeAccounts.length
        ? activeAccounts.map((acc) => `
            <tr>
                <td>${acc.username || '-'}</td>
                <td>${acc.employeeName || '-'}</td>
                <td>${formatAccessLevelLabel(acc.accessLevel)}</td>
                <td>${formatLastLogin(acc.lastLogin)}</td>
                <td><span class="status-badge active">ACTIVE</span></td>
                <td>
                    <button class="btn btn-outline session-force-logout-btn" data-id="${acc.id}" data-username="${acc.username || ''}" data-employee-name="${acc.employeeName || ''}" data-employee-id="${acc.userId || ''}" style="border-color:#dc2626; color:#dc2626; padding:4px 10px; font-size:12px;">
                        <i class="fa-solid fa-power-off"></i> Force Logout
                    </button>
                </td>
            </tr>
        `).join('')
        : '<tr><td colspan="6" class="placeholder-text">No active users found.</td></tr>';

    const eventRows = events.length
        ? events.map((item) => `
            <tr>
                <td>${item.employee_name || '-'}</td>
                <td>${item.username || '-'}</td>
                <td><span class="status-badge">${formatAuthEventType(item.event_type)}</span></td>
                <td>${formatAuthEventTime(item.occurred_at_utc)}</td>
                <td>${item.reason || '-'}</td>
            </tr>
        `).join('')
        : '<tr><td colspan="5" class="placeholder-text">No auth session events recorded yet.</td></tr>';

    return `
        <div class="card" style="margin-top: 24px;">
            <h3><i class="fa-solid fa-users"></i> Currently Logged-In Users</h3>
            <p class="allocation-description">Users with active login accounts. Force logout ends their app session and checks out any open attendance timer for today.</p>
            <div style="display:flex; gap:10px; margin-bottom:12px;">
                <button id="force-logout-all-btn" class="btn btn-outline" style="border-color:#dc2626; color:#dc2626;">
                    <i class="fa-solid fa-power-off"></i> Force Logout All Users
                </button>
            </div>
            <div class="table-container login-settings-table">
                <table class="table">
                    <thead>
                        <tr>
                            <th>Username</th>
                            <th>Employee Name</th>
                            <th>Access Level</th>
                            <th>Last Login</th>
                            <th>Status</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${activeRows}
                    </tbody>
                </table>
            </div>
        </div>
        <div class="card" style="margin-top: 16px;">
            <h3><i class="fa-solid fa-right-to-bracket"></i> Auth Session Log</h3>
            <p class="allocation-description">Historical login/logout events (not check-in/check-out).</p>
            <div class="table-container login-settings-table">
                <table class="table">
                    <thead>
                        <tr>
                            <th>Name</th>
                            <th>Username</th>
                            <th>Event</th>
                            <th>Time</th>
                            <th>Reason</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${eventRows}
                    </tbody>
                </table>
            </div>
        </div>
    `;
};

const buildTableHTML = (accounts = []) => {
    const statusCounts = {
        active: accounts.filter(isAccountActive).length,
        inactive: accounts.filter((a) => !isAccountActive(a)).length,
        all: accounts.length,
    };
    const filteredAccounts = currentLoginStatusFilter === 'all'
        ? accounts
        : accounts.filter((a) => currentLoginStatusFilter === 'active' ? isAccountActive(a) : !isAccountActive(a));

    const rows = filteredAccounts.map((acc) => `
        <tr>
            <td>${acc.username || ''}</td>
            <td>${acc.employeeName || ''}</td>
            <td>
                <span class="role-badge" style="background: var(--surface-hover); padding: 4px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; color: var(--text-primary); border: 1px solid var(--border-color);">${formatAccessLevelLabel(acc.accessLevel)}</span>
            </td>
            <td>${formatLastLogin(acc.lastLogin)}</td>
            <td>${typeof acc.loginAttempts === 'number' ? acc.loginAttempts : ''}</td>
            <td>
                <span class="status-badge ${String(acc.userStatus || '').toLowerCase()}">${acc.userStatus || ''}</span>
            </td>
            <td>
                <div class="table-actions">
                    <button class="icon-btn login-edit-btn" title="Edit" data-id="${acc.id}">
                        <i class="fa-solid fa-pen-to-square"></i>
                    </button>
                    <button class="icon-btn login-force-logout-btn" title="Force Logout" data-id="${acc.id}" style="color:#dc2626;">
                        <i class="fa-solid fa-power-off"></i>
                    </button>
                    <button class="icon-btn login-delete-btn" title="Delete" data-id="${acc.id}">
                        <i class="fa-solid fa-trash"></i>
                    </button>
                </div>
            </td>
        </tr>
    `).join('');

    return `
        <div class="card">
            <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; margin-bottom:12px;">
                <div>
                    <h3 style="margin:0;"><i class="fa-solid fa-user-shield"></i> Login Accounts</h3>
                    <p class="allocation-description" style="margin:4px 0 0;">Manage login access level, status, and attempts for users.</p>
                </div>
                <div class="emp-status-segment" role="tablist" aria-label="Login account status">
                    ${LOGIN_STATUS_FILTERS.map((k) => `<button type="button" role="tab" aria-selected="${k === currentLoginStatusFilter}" class="emp-status-btn ${k === currentLoginStatusFilter ? 'active' : ''}" data-login-status="${k}">${k[0].toUpperCase()}${k.slice(1)} <span class="count">${statusCounts[k]}</span></button>`).join('')}
                </div>
            </div>
            <div class="table-container login-settings-table">
                <table class="table">
                    <thead>
                        <tr>
                            <th>Username</th>
                            <th>Employee Name</th>
                            <th>Access Level</th>
                            <th>Last Login</th>
                            <th>Login Attempts</th>
                            <th>User Status</th>
                            <th>Actions</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${rows || `<tr><td colspan="7" class="placeholder-text">No ${currentLoginStatusFilter === 'all' ? '' : currentLoginStatusFilter + ' '}login accounts found.</td></tr>`}
                    </tbody>
                </table>
            </div>
        </div>
    `;
};

const getLoginSettingsContentHTML = (view, accounts = [], authEvents = []) => {
    if (view === 'sessions') {
        return buildAuthSessionsHTML(authEvents, accounts);
    }
    return buildTableHTML(accounts);
};

const buildLoginSettingsLayout = (accounts = [], authEvents = []) => {
    const toggleOption = (view, label, icon) => {
        const isActive = currentLoginSettingsView === view;
        const count = view === 'sessions' ? authEvents.length : accounts.length;
        return `
            <button
                type="button"
                role="tab"
                aria-selected="${isActive}"
                class="ls-toggle-btn login-settings-view ${isActive ? 'active' : ''}"
                data-view="${view}"
            >
                <i class="fa-solid ${icon}"></i>
                <span>${label}</span>
                <span class="ls-toggle-count" data-count-for="${view}">${count}</span>
            </button>
        `;
    };

    return `
        <style>
            .ls-modern-shell {
                display: flex;
                flex-direction: column;
                gap: 18px;
                width: 100%;
            }
            .ls-topbar {
                display: flex;
                align-items: center;
                justify-content: space-between;
                flex-wrap: wrap;
                gap: 12px;
            }
            .ls-segmented-toggle {
                display: inline-flex;
                align-items: center;
                gap: 4px;
                padding: 5px;
                border-radius: 14px;
                background: var(--surface-hover, #f1f5f9);
                border: 1px solid var(--border-color, #e2e8f0);
                box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.04);
            }
            .ls-toggle-btn {
                display: inline-flex;
                align-items: center;
                gap: 9px;
                padding: 10px 18px;
                border: none;
                border-radius: 10px;
                background: transparent;
                color: var(--text-secondary, #64748b);
                font-family: inherit;
                font-size: 13.5px;
                font-weight: 600;
                letter-spacing: -0.01em;
                cursor: pointer;
                transition: all 0.22s cubic-bezier(0.22, 1, 0.36, 1);
                white-space: nowrap;
            }
            .ls-toggle-btn i {
                font-size: 13px;
                opacity: 0.78;
                transition: color 0.2s ease, opacity 0.2s ease;
            }
            .ls-toggle-btn:hover:not(.active) {
                color: var(--text-primary, #0f172a);
                background: rgba(255, 255, 255, 0.55);
            }
            .ls-toggle-btn.active {
                background: var(--surface-color, #ffffff);
                color: #4f46e5;
                box-shadow:
                    0 4px 14px rgba(79, 70, 229, 0.14),
                    0 1px 3px rgba(15, 23, 42, 0.08);
            }
            .ls-toggle-btn.active i {
                color: #4f46e5;
                opacity: 1;
            }
            .ls-toggle-count {
                display: inline-flex;
                align-items: center;
                justify-content: center;
                min-width: 24px;
                height: 20px;
                padding: 0 7px;
                border-radius: 999px;
                font-size: 11.5px;
                font-weight: 700;
                background: rgba(100, 116, 139, 0.12);
                color: var(--text-secondary, #64748b);
                transition: all 0.2s ease;
            }
            .ls-toggle-btn.active .ls-toggle-count {
                background: rgba(79, 70, 229, 0.12);
                color: #4f46e5;
            }
            .ls-content-full {
                width: 100%;
                min-width: 0;
            }
            .ls-content-full .card {
                margin-top: 0 !important;
            }
            body.dark-theme .ls-segmented-toggle,
            body[data-theme="dark"] .ls-segmented-toggle {
                background: rgba(30, 41, 59, 0.8);
                border-color: rgba(148, 163, 184, 0.18);
            }
            body.dark-theme .ls-toggle-btn:hover:not(.active),
            body[data-theme="dark"] .ls-toggle-btn:hover:not(.active) {
                background: rgba(255, 255, 255, 0.06);
                color: #f8fafc;
            }
            body.dark-theme .ls-toggle-btn.active,
            body[data-theme="dark"] .ls-toggle-btn.active {
                background: rgba(99, 102, 241, 0.22);
                color: #c7d2fe;
                box-shadow: 0 4px 14px rgba(0, 0, 0, 0.3);
            }
            body.dark-theme .ls-toggle-btn.active i,
            body[data-theme="dark"] .ls-toggle-btn.active i {
                color: #a5b4fc;
            }
            body.dark-theme .ls-toggle-btn.active .ls-toggle-count,
            body[data-theme="dark"] .ls-toggle-btn.active .ls-toggle-count {
                background: rgba(165, 180, 252, 0.22);
                color: #e0e7ff;
            }
        </style>
        <div class="ls-modern-shell">
            <div class="ls-topbar">
                <div class="ls-segmented-toggle" role="tablist" aria-label="Login settings view">
                    ${toggleOption('accounts', 'Login Accounts', 'fa-user-shield')}
                    ${toggleOption('sessions', 'Auth Sessions', 'fa-right-to-bracket')}
                </div>
            </div>
            <div class="ls-content-full login-settings-content-body"></div>
        </div>
    `;
};

const refreshLoginSettingsContent = () => {
    const container = document.querySelector('.login-settings-content-body');
    if (!container) return;
    const accCount = document.querySelector('[data-count-for="accounts"]');
    if (accCount) accCount.textContent = String(cachedLoginAccounts.length);
    const sessCount = document.querySelector('[data-count-for="sessions"]');
    if (sessCount) sessCount.textContent = String(cachedAuthSessionEvents.length);
    container.innerHTML = getLoginSettingsContentHTML(
        currentLoginSettingsView,
        cachedLoginAccounts,
        cachedAuthSessionEvents
    );

    if (currentLoginSettingsView === 'accounts') {
        attachRowHandlers(cachedLoginAccounts);
        container.querySelectorAll('[data-login-status]').forEach((btn) => {
            btn.addEventListener('click', () => {
                const next = btn.getAttribute('data-login-status');
                if (LOGIN_STATUS_FILTERS.includes(next) && next !== currentLoginStatusFilter) {
                    currentLoginStatusFilter = next;
                    refreshLoginSettingsContent();
                }
            });
        });
    }

    const addBtn = document.getElementById('add-login-account-btn');
    if (addBtn) {
        addBtn.style.display = currentLoginSettingsView === 'accounts' ? 'inline-flex' : 'none';
    }

    const forceAllBtn = document.getElementById('force-logout-all-btn');
    if (forceAllBtn) {
        forceAllBtn.onclick = async () => {
            if (!confirm('Force logout all users? This also checks out anyone with an open attendance timer today.')) return;
            try {
                const result = await triggerForceLogout({
                    requested_by: state.user?.email || state.user?.id || 'admin',
                    reason: 'Admin forced logout for all users',
                    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Calcutta',
                });
                const ac = result.attendance_checkout || {};
                const n = (ac.checked_out || []).length;
                alert(`Force logout triggered for all users.${n ? ` Checked out ${n} attendance timer(s).` : ' No open attendance timers today.'}`);
                const authData = await fetchAuthSessionEvents({ limit: 200 }).catch(() => ({ items: [] }));
                cachedAuthSessionEvents = authData.items || [];
                refreshLoginSettingsContent();
            } catch (err) {
                alert(err.message || 'Failed to force logout all users');
            }
        };
    }

    if (currentLoginSettingsView === 'sessions') {
        const sessionLogoutBtns = document.querySelectorAll('.session-force-logout-btn');
        sessionLogoutBtns.forEach((btn) => {
            btn.addEventListener('click', async () => {
                const employeeId = String(btn.getAttribute('data-employee-id') || '').trim().toUpperCase();
                const username = (btn.getAttribute('data-username') || '').trim();
                const employeeName = btn.getAttribute('data-employee-name') || '';
                if (!employeeId && !username) {
                    alert('Employee ID and username both missing for this user.');
                    return;
                }
                if (!confirm(`Force logout ${username || employeeName || employeeId}? This also checks out their attendance timer if checked in today.`)) return;
                try {
                    const result = await triggerForceLogout({
                        employee_id: employeeId,
                        username: username,
                        employee_name: employeeName,
                        requested_by: state.user?.email || state.user?.id || 'admin',
                        reason: 'Admin forced logout',
                        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Calcutta',
                    });
                    const ac = result.attendance_checkout || {};
                    const checkedOut = (ac.checked_out || []).length > 0;
                    alert(checkedOut
                        ? `Force logout triggered for ${username || employeeName || employeeId}. Attendance timer checked out.`
                        : `Force logout triggered for ${username || employeeName || employeeId}. No open attendance timer today.`);
                    const authData = await fetchAuthSessionEvents({ limit: 200 }).catch(() => ({ items: [] }));
                    cachedAuthSessionEvents = authData.items || [];
                    refreshLoginSettingsContent();
                } catch (err) {
                    alert(err.message || 'Failed to force logout user');
                }
            });
        });
    }
};

const attachLoginSettingsViewHandlers = () => {
    const viewButtons = document.querySelectorAll('.login-settings-view');
    viewButtons.forEach((btn) => {
        btn.addEventListener('click', () => {
            const targetView = btn.getAttribute('data-view');
            if (!targetView || targetView === currentLoginSettingsView) return;
            currentLoginSettingsView = targetView;
            document
                .querySelectorAll('.login-settings-view')
                .forEach((el) => {
                    const isAct = el.getAttribute('data-view') === currentLoginSettingsView;
                    el.classList.toggle('active', isAct);
                    el.setAttribute('aria-selected', isAct ? 'true' : 'false');
                });
            refreshLoginSettingsContent();
        });
    });

};

const openAddLoginModal = () => {
    const formHTML = `
        <div class="modal-form modern-form team-modal">
            <div class="form-section">
                <div class="form-section-header">
                    <div>
                        <p class="form-eyebrow">LOGIN SETTINGS</p>
                        <h3>Add login account</h3>
                    </div>
                </div>
                <div class="form-grid two-col">
                    <div class="form-field">
                        <label class="form-label" for="login-username">Username (email)</label>
                        <input id="login-username" class="input-control" type="email" required placeholder="user@company.com" />
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-employee-name">Employee Name</label>
                        <input id="login-employee-name" class="input-control" type="text" placeholder="Employee Name" />
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-access-level">Access Level</label>
                        <select id="login-access-level" class="input-control">
                            ${availableRoles.map(r => `<option value="${r.key}" ${r.key === 'L1' ? 'selected' : ''}>${formatAccessLevelLabel(r.key)}</option>`).join('')}
                        </select>
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-user-status">User Status</label>
                        <select id="login-user-status" class="input-control">
                            <option value="Active" selected>Active</option>
                            <option value="Locked">Locked</option>
                            <option value="Inactive">Inactive</option>
                        </select>
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-attempts">Login Attempts</label>
                        <input id="login-attempts" class="input-control" type="number" min="0" step="1" value="0" />
                    </div>
                </div>
                <p class="helper-text">A default password will be set for new accounts. Users should change it on first login.</p>
            </div>
        </div>
    `;

    renderModal('Add Login Account', formHTML, 'save-login-account-btn');

    const form = document.getElementById('modal-form');
    if (form) {
        form.onsubmit = async (e) => {
            e.preventDefault();
            await handleAddLoginAccount();
        };
    }
};

const openEditLoginModal = (account) => {
    if (!account) return;
    const attempts = typeof account.loginAttempts === 'number' ? account.loginAttempts : 0;

    const formHTML = `
        <div class="modal-form modern-form team-modal">
            <div class="form-section">
                <div class="form-section-header">
                    <div>
                        <p class="form-eyebrow">LOGIN SETTINGS</p>
                        <h3>Edit login account</h3>
                    </div>
                </div>
                <input type="hidden" id="login-edit-id" value="${account.id}" />
                <div class="form-grid two-col">
                    <div class="form-field">
                        <label class="form-label">Username</label>
                        <input class="input-control" type="text" value="${account.username || ''}" disabled />
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-edit-employee-name">Employee Name</label>
                        <input id="login-edit-employee-name" class="input-control" type="text" value="${account.employeeName || ''}" />
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-edit-access-level">Access Level</label>
                        <select id="login-edit-access-level" class="input-control">
                            ${availableRoles.map(r => `<option value="${r.key}" ${String(account.accessLevel).toUpperCase() === r.key.toUpperCase() ? 'selected' : ''}>${formatAccessLevelLabel(r.key)}</option>`).join('')}
                        </select>
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-edit-user-status">User Status</label>
                        <select id="login-edit-user-status" class="input-control">
                            <option value="Active" ${account.userStatus === 'Active' ? 'selected' : ''}>Active</option>
                            <option value="Locked" ${account.userStatus === 'Locked' ? 'selected' : ''}>Locked</option>
                            <option value="Inactive" ${account.userStatus === 'Inactive' ? 'selected' : ''}>Inactive</option>
                        </select>
                    </div>
                    <div class="form-field">
                        <label class="form-label" for="login-edit-attempts">Login Attempts</label>
                        <input id="login-edit-attempts" class="input-control" type="number" min="0" step="1" value="${attempts}" />
                    </div>
                    <div class="form-field">
                        <label class="form-label">Last Login</label>
                        <input class="input-control" type="text" value="${formatLastLogin(account.lastLogin)}" disabled />
                    </div>
                </div>
            </div>
        </div>
    `;

    renderModal('Edit Login Account', formHTML, 'update-login-account-btn');

    const form = document.getElementById('modal-form');
    if (form) {
        form.onsubmit = async (e) => {
            e.preventDefault();
            await handleUpdateLoginAccount();
        };
    }
};

const handleAddLoginAccount = async () => {
    try {
        const username = document.getElementById('login-username')?.value.trim();
        const employeeName = document.getElementById('login-employee-name')?.value.trim();
        const accessLevel = document.getElementById('login-access-level')?.value || 'L1';
        const userStatus = document.getElementById('login-user-status')?.value || 'Active';
        const attemptsRaw = document.getElementById('login-attempts')?.value || '0';
        const loginAttempts = Number.isNaN(Number(attemptsRaw)) ? 0 : Number(attemptsRaw);

        if (!username) {
            alert('Username is required');
            return;
        }

        if (accessLevel === 'L5' && !(await confirmSuperAdmin({ name: employeeName || username }))) return;
        await createLoginAccount({
            username,
            employee_name: employeeName,
            access_level: accessLevel,
            user_status: userStatus,
            login_attempts: loginAttempts,
        });

        closeModal();
        await renderLoginSettingsPage();
    } catch (err) {
        console.error('Error creating login account:', err);
        alert(err.message || 'Failed to create login account');
    }
};

const handleUpdateLoginAccount = async () => {
    try {
        const id = document.getElementById('login-edit-id')?.value;
        if (!id) return;
        const employeeName = document.getElementById('login-edit-employee-name')?.value.trim();
        const accessLevel = document.getElementById('login-edit-access-level')?.value || 'L1';
        const userStatus = document.getElementById('login-edit-user-status')?.value || 'Active';
        const attemptsRaw = document.getElementById('login-edit-attempts')?.value || '0';
        const loginAttempts = Number.isNaN(Number(attemptsRaw)) ? 0 : Number(attemptsRaw);

        const before = cachedLoginAccounts.find((a) => String(a.id) === String(id));
        if (accessLevel === 'L5' && String(before?.accessLevel || '').toUpperCase() !== 'L5'
            && !(await confirmSuperAdmin({ name: employeeName || before?.username, loginId: id }))) return;
        await updateLoginAccount(id, {
            employee_name: employeeName,
            access_level: accessLevel,
            user_status: userStatus,
            login_attempts: loginAttempts,
        });

        closeModal();
        await renderLoginSettingsPage();
    } catch (err) {
        console.error('Error updating login account:', err);
        alert(err.message || 'Failed to update login account');
    }
};

const attachRowHandlers = (accounts) => {
    const editButtons = document.querySelectorAll('.login-edit-btn');
    editButtons.forEach((btn) => {
        btn.addEventListener('click', () => {
            const id = btn.getAttribute('data-id');
            const acc = accounts.find((a) => String(a.id) === String(id));
            openEditLoginModal(acc);
        });
    });

    const deleteButtons = document.querySelectorAll('.login-delete-btn');
    deleteButtons.forEach((btn) => {
        btn.addEventListener('click', async () => {
            const id = btn.getAttribute('data-id');
            const acc = accounts.find((a) => String(a.id) === String(id));
            if (!id) return;
            const name = acc?.username || acc?.employeeName || id;
            if (!confirm(`Are you sure you want to delete login for ${name}?`)) return;
            try {
                await deleteLoginAccount(id);
                await renderLoginSettingsPage();
            } catch (err) {
                console.error('Error deleting login account:', err);
                alert(err.message || 'Failed to delete login account');
            }
        });
    });

    const forceLogoutButtons = document.querySelectorAll('.login-force-logout-btn');
    forceLogoutButtons.forEach((btn) => {
        btn.addEventListener('click', async () => {
            const id = btn.getAttribute('data-id');
            const acc = accounts.find((a) => String(a.id) === String(id));
            const employeeId = String(acc?.userId || '').trim().toUpperCase();
            if (!employeeId) {
                alert('Employee ID missing for this login account.');
                return;
            }
            if (!confirm(`Force logout ${acc?.username || employeeId}?`)) return;
            try {
                const result = await triggerForceLogout({
                    employee_id: employeeId,
                    username: acc?.username || '',
                    employee_name: acc?.employeeName || '',
                    requested_by: state.user?.email || state.user?.id || 'admin',
                    reason: 'Admin forced logout',
                    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Calcutta',
                });
                const ac = result.attendance_checkout || {};
                const checkedOut = (ac.checked_out || []).length > 0;
                alert(checkedOut
                    ? `Force logout triggered for ${acc?.username || employeeId}. Attendance timer checked out.`
                    : `Force logout triggered for ${acc?.username || employeeId}. User will be signed out on their next request (within ~10s).`);
                const authData = await fetchAuthSessionEvents({ limit: 200 }).catch(() => ({ items: [] }));
                cachedAuthSessionEvents = authData.items || [];
            } catch (err) {
                alert(err.message || 'Failed to force logout user');
            }
        });
    });
};

export const renderLoginSettingsPage = async () => {
    console.log('⚙️ Rendering Login Settings Page...');

    // Check if user has permission
    if (!canUseFunction('manage_login_settings') && !canViewApplication('login_settings')) {
        const content = `
            <div class="card">
                <div class="access-denied-content">
                    <i class="fa-solid fa-lock fa-3x error-icon"></i>
                    <h3 class="error-heading">Access Denied</h3>
                    <p>You don't have permission to manage these settings. Please ask your administrator to grant you access.</p>
                    
                </div>
            </div>
        `;
        document.getElementById('app-content').innerHTML = getPageContentHTML('Settings', renderSettingsLayout('login-settings', content));
        return;
    }

    const controls = `
        <div class="employee-controls">
            <div class="employee-control-actions">
                <button id="add-login-account-btn" class="btn btn-primary">
                    <i class="fa-solid fa-plus"></i> ADD LOGIN ACCOUNT
                </button>
            </div>
        </div>
    `;

    const loadingContent = `
        <div class="card">
            <h3><i class="fa-solid fa-user-shield"></i> Login Accounts</h3>
            <p class="placeholder-text">⏳ Loading login accounts...</p>
        </div>
    `;

    document.getElementById('app-content').innerHTML = getPageContentHTML('Settings', renderSettingsLayout('login-settings', loadingContent), controls);

    try {
        // Fetch login accounts and sessions in parallel. Login activity is in the Admin Dashboard now.
        const [accounts, authEventsData, customRoles] = await Promise.all([
            listLoginAccounts(),
            fetchAuthSessionEvents({ limit: 200 }).catch(() => ({ items: [] })),
            fetchCustomRoles().catch(() => [])
        ]);
        
        availableRoles = [...DEFAULT_ROLES, ...customRoles];
        cachedLoginAccounts = accounts;
        cachedAuthSessionEvents = authEventsData.items || [];

        const layoutHTML = buildLoginSettingsLayout(cachedLoginAccounts, cachedAuthSessionEvents);
        document.getElementById('app-content').innerHTML = getPageContentHTML('Settings', renderSettingsLayout('login-settings', layoutHTML), controls);

        const addBtn = document.getElementById('add-login-account-btn');
        if (addBtn) {
            addBtn.onclick = () => {
                openAddLoginModal();
            };
            addBtn.style.display = currentLoginSettingsView === 'accounts' ? 'inline-flex' : 'none';
        }

        attachLoginSettingsViewHandlers();
        refreshLoginSettingsContent();
    } catch (err) {
        console.error('❌ Error loading login settings:', err);
        const errorContent = `
            <div class="card">
                <h3><i class="fa-solid fa-user-shield"></i> Login Accounts</h3>
                <p class="placeholder-text error-message">Error loading login accounts.</p>
            </div>
        `;
        document.getElementById('app-content').innerHTML = getPageContentHTML('Settings', renderSettingsLayout('login-settings', errorContent), controls);
    }
};
