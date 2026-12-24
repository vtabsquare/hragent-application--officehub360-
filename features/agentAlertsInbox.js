// agentAlertsInbox.js - Dedicated Agent Alerts & Notifications preview dropdown + full persistent inbox view.
// Reuses existing agentApi, alertActions, and agentGuides so dismissed/missed agent alerts can always be
// reviewed and acted on later. Works for both admins (inside #/agent-ops) and non-admins (standalone alerts view).
import { agentApi } from './agentApi.js';
import { guideFor } from './agentGuides.js';
import { plain } from './agentTalk.js';
import { actionsForNotification } from './assistant/alertActions.js';

const AGENTS = {
  attendance: { name: 'Attendance', icon: 'fa-clock', color: '#2563eb' },
  leave: { name: 'Leave', icon: 'fa-umbrella-beach', color: '#059669' },
  permission: { name: 'Permission', icon: 'fa-hourglass-half', color: '#d97706' },
  timesheet: { name: 'Timesheet', icon: 'fa-business-time', color: '#7c3aed' },
  project: { name: 'Project', icon: 'fa-diagram-project', color: '#4f46e5' },
  employee: { name: 'Employee', icon: 'fa-sitemap', color: '#0891b2' },
  settings: { name: 'Settings', icon: 'fa-sliders', color: '#dc2626' },
  policy: { name: 'Policy', icon: 'fa-scale-balanced', color: '#64748b' },
  analytics: { name: 'Analytics', icon: 'fa-chart-pie', color: '#0284c7' },
  communication: { name: 'Communication', icon: 'fa-paper-plane', color: '#6366f1' },
  learning: { name: 'Learning', icon: 'fa-graduation-cap', color: '#9333ea' },
  supervisor: { name: 'Supervisor', icon: 'fa-brain', color: '#4f46e5' },
};

const FEEDBACK_LABELS = {
  fixed_it: ['fa-circle-check', 'I’ve fixed it'],
  approved_overtime: ['fa-user-clock', 'Approved overtime'],
  not_applicable: ['fa-hand', 'Doesn’t apply'],
  later: ['fa-bell', 'Remind later'],
};

const esc = (v = '') => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const timeAgo = (iso) => {
  const t = new Date(iso).getTime();
  if (!t) return '';
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 45) return 'Just now';
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))}m ago`;
  const d = new Date(t);
  return d.toDateString() === new Date().toDateString()
    ? `Today, ${d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`
    : d.toLocaleDateString([], { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });
};

const agentKeyFor = (n) => {
  const explicit = String(n.agent || n.source_agent || '').trim().toLowerCase();
  if (explicit && AGENTS[explicit]) return explicit;
  const g = guideFor(n);
  const code = String(g.code || n.workflow_id || n.template || '').toUpperCase();
  if (/ATT/.test(code)) return 'attendance';
  if (/LEV|LEAVE/.test(code)) return 'leave';
  if (/PRM|PERM/.test(code)) return 'permission';
  if (/TS|TIME|H13|EOD/.test(code)) return 'timesheet';
  if (/PRJ|P\d|TASK/.test(code)) return 'project';
  if (/SEC|SET/.test(code)) return 'settings';
  if (/ANL|DIG/.test(code)) return 'analytics';
  if (/LRN/.test(code)) return 'learning';
  if (/EMP/.test(code)) return 'employee';
  return 'supervisor';
};

const severityOf = (n) => {
  const s = String(n.severity || n.level || '').toLowerCase();
  if (s === 'critical' || s === 'error' || s === 'high') return ['critical', 'Critical'];
  if (s === 'warning' || s === 'warn' || s === 'medium') return ['warning', 'Warning'];
  return ['info', 'Info'];
};

const isUnread = (n) => !n.read_at && !n.is_read;
const isResolved = (n) => Boolean(n.resolved_at || (n.assist && n.assist.open === false) || n.feedback_action === 'not_applicable' || n.feedback_action === 'approved_overtime');
const needsAction = (n) => !isResolved(n) && (isUnread(n) || Boolean(n.assist && n.assist.open));

let _cachedAlerts = [];
let _cachedAt = 0;
let _dropdownOpen = false;
let _viewState = { filter: 'needs_action', agent: 'all', busyId: null };
let _stylesInjected = false;
const ALERTS_CACHE_MS = 15000;

const friendlyError = (e) => {
  const msg = String(e?.message || '');
  if (/abort|timeout/i.test(msg)) return 'The agents service took too long to respond. Please try again.';
  return msg || 'Agent service unavailable.';
};

function injectAlertsStyles() {
  if (_stylesInjected) return;
  _stylesInjected = true;
  const style = document.createElement('style');
  style.id = 'oa-agent-alerts-styles';
  style.textContent = `
    /* ---- Navbar Bell Dropdown Preview ---- */
    .aa-dd-wrap { width: 340px; max-width: calc(100vw - 24px); padding: 0; border-radius: 14px; overflow: hidden; }
    .aa-dd-head { display:flex; align-items:center; justify-content:space-between; gap:8px; padding:12px 14px; border-bottom:1px solid var(--border-color, #e2e8f0); }
    .aa-dd-title { display:flex; align-items:center; gap:8px; font-weight:700; font-size:14px; color:var(--text-primary, #0f172a); }
    .aa-dd-pill { font-size:11px; font-weight:700; padding:2px 8px; border-radius:999px; background:rgba(79,70,229,0.12); color:#4f46e5; }
    .aa-dd-readall { background:none; border:none; padding:0; font-size:12px; font-weight:600; color:#4f46e5; cursor:pointer; }
    .aa-dd-readall:hover { text-decoration:underline; }
    .aa-dd-list { max-height: 310px; overflow-y:auto; padding:6px; display:flex; flex-direction:column; gap:4px; }
    .aa-dd-item { display:flex; gap:10px; align-items:flex-start; width:100%; text-align:left; background:transparent; border:1px solid transparent; border-radius:10px; padding:9px 10px; cursor:pointer; transition:all 0.16s ease; }
    .aa-dd-item:hover { background:var(--surface-hover, #f1f5f9); border-color:var(--border-color, #e2e8f0); }
    .aa-dd-item.unread { background:rgba(79,70,229,0.05); }
    .aa-dd-ic { width:32px; height:32px; border-radius:9px; display:flex; align-items:center; justify-content:center; flex-shrink:0; font-size:13px; }
    .aa-dd-body { min-width:0; flex:1; }
    .aa-dd-row { display:flex; align-items:center; justify-content:space-between; gap:6px; }
    .aa-dd-headline { font-size:12.5px; font-weight:600; color:var(--text-primary, #0f172a); line-height:1.3; overflow:hidden; text-overflow:ellipsis; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; }
    .aa-dd-meta { margin-top:3px; font-size:11px; color:var(--text-secondary, #64748b); display:flex; align-items:center; gap:6px; }
    .aa-dd-dot { width:7px; height:7px; border-radius:50%; background:#4f46e5; flex-shrink:0; }
    .aa-dd-empty { padding:26px 14px; text-align:center; font-size:13px; color:var(--text-secondary, #64748b); }
    .aa-dd-foot { padding:10px 12px; border-top:1px solid var(--border-color, #e2e8f0); }
    .aa-dd-all { width:100%; display:inline-flex; align-items:center; justify-content:center; gap:8px; padding:9px 12px; border:none; border-radius:10px; background:linear-gradient(90deg,#4f46e5,#6366f1); color:#fff; font-weight:600; font-size:13px; cursor:pointer; transition:filter 0.15s ease; }
    .aa-dd-all:hover { filter:brightness(1.06); }

    /* ---- Full Agent Alerts & Notifications Inbox View ---- */
    .aa-inbox { display:flex; flex-direction:column; gap:16px; width:100%; }
    .aa-header { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; }
    .aa-header h2 { margin:0; font-size:20px; font-weight:800; color:var(--text-primary, #0f172a); display:flex; align-items:center; gap:10px; }
    .aa-header p { margin:4px 0 0; font-size:13.5px; color:var(--text-secondary, #64748b); }
    .aa-controls { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; }
    .aa-tabs { display:inline-flex; align-items:center; gap:4px; padding:4px; border-radius:12px; background:var(--surface-hover, #f1f5f9); border:1px solid var(--border-color, #e2e8f0); flex-wrap:wrap; }
    .aa-tab { display:inline-flex; align-items:center; gap:7px; padding:7px 14px; border:none; border-radius:9px; background:transparent; color:var(--text-secondary, #64748b); font-size:13px; font-weight:600; cursor:pointer; transition:all 0.18s ease; }
    .aa-tab.active { background:var(--surface-color, #fff); color:#4f46e5; box-shadow:0 2px 8px rgba(79,70,229,0.14); }
    .aa-tab-cnt { font-size:11px; font-weight:700; padding:1px 7px; border-radius:999px; background:rgba(100,116,139,0.12); }
    .aa-tab.active .aa-tab-cnt { background:rgba(79,70,229,0.12); color:#4f46e5; }
    .aa-right-ctrl { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
    .aa-select { padding:7px 12px; border-radius:9px; border:1px solid var(--border-color, #cbd5e1); background:var(--surface-color, #fff); color:var(--text-primary, #0f172a); font-size:13px; cursor:pointer; }
    .aa-btn { display:inline-flex; align-items:center; gap:7px; padding:7px 13px; border-radius:9px; border:1px solid var(--border-color, #cbd5e1); background:var(--surface-color, #fff); color:var(--text-primary, #0f172a); font-size:12.5px; font-weight:600; cursor:pointer; transition:all 0.15s ease; }
    .aa-btn:hover:not(:disabled) { border-color:#4f46e5; color:#4f46e5; }
    .aa-btn.primary { background:linear-gradient(90deg,#4f46e5,#6366f1); border-color:transparent; color:#fff; box-shadow:0 4px 12px rgba(79,70,229,0.22); }
    .aa-btn.primary:hover:not(:disabled) { filter:brightness(1.06); color:#fff; }
    .aa-btn:disabled { opacity:0.55; cursor:not-allowed; }
    .aa-list { display:flex; flex-direction:column; gap:12px; }
    .aa-card { background:var(--surface-color, #fff); border:1px solid var(--border-color, #e2e8f0); border-radius:16px; padding:18px 20px; box-shadow:0 4px 14px rgba(15,23,42,0.04); transition:border-color 0.16s ease, box-shadow 0.16s ease; }
    .aa-card.unread { border-left:4px solid #4f46e5; }
    .aa-card.sev-critical.unread { border-left-color:#dc2626; }
    .aa-card.sev-warning.unread { border-left-color:#d97706; }
    .aa-card-top { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; flex-wrap:wrap; }
    .aa-card-agent { display:flex; align-items:center; gap:11px; }
    .aa-agent-ic { width:38px; height:38px; border-radius:11px; display:flex; align-items:center; justify-content:center; font-size:15px; flex-shrink:0; }
    .aa-card-title { margin:0; font-size:15px; font-weight:700; color:var(--text-primary, #0f172a); line-height:1.3; }
    .aa-card-sub { margin-top:3px; font-size:12px; color:var(--text-secondary, #64748b); display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
    .aa-sev { font-size:11px; font-weight:700; padding:2px 8px; border-radius:999px; text-transform:uppercase; letter-spacing:0.03em; }
    .aa-sev.critical { background:rgba(220,38,38,0.12); color:#dc2626; }
    .aa-sev.warning { background:rgba(217,119,6,0.14); color:#b45309; }
    .aa-sev.info { background:rgba(37,99,235,0.12); color:#2563eb; }
    .aa-state-pill { font-size:11px; font-weight:600; padding:2px 8px; border-radius:999px; background:rgba(16,185,129,0.12); color:#047857; }
    .aa-card-body { margin:12px 0 0; font-size:13.5px; line-height:1.5; color:var(--text-secondary, #475569); white-space:pre-wrap; }
    .aa-facts { margin-top:12px; display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:8px; }
    .aa-fact { padding:8px 11px; border-radius:10px; background:var(--surface-hover, #f8fafc); border:1px solid var(--border-color, #e2e8f0); }
    .aa-fact-k { font-size:11px; font-weight:600; color:var(--text-secondary, #64748b); text-transform:uppercase; letter-spacing:0.03em; }
    .aa-fact-v { margin-top:2px; font-size:13px; font-weight:600; color:var(--text-primary, #0f172a); word-break:break-word; }
    .aa-actions { margin-top:14px; padding-top:12px; border-top:1px solid var(--border-color, #eef2f6); display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
    .aa-empty-card { background:var(--surface-color, #fff); border:1px dashed var(--border-color, #cbd5e1); border-radius:16px; padding:44px 20px; text-align:center; color:var(--text-secondary, #64748b); }
  `;
  document.head.appendChild(style);
}

export async function refreshAgentAlertBadge() {
  injectAlertsStyles();
  const badge = document.getElementById('notification-badge');
  try {
    const res = await agentApi.myNotifications(true);
    const rows = Array.isArray(res?.data) ? res.data : [];
    const unreadCount = rows.filter((n) => !(n.assist && n.assist.open === false)).length;
    if (badge) {
      badge.textContent = String(unreadCount);
      badge.style.display = unreadCount > 0 ? 'flex' : 'none';
    }
    return unreadCount;
  } catch {
    if (badge) badge.style.display = 'none';
    return 0;
  }
}

function renderDropdownHTML(rows = []) {
  const unreadRows = rows.filter(isUnread);
  // Keep the bell focused on alerts that still need attention. Read history stays in the full inbox.
  const preview = unreadRows.slice(0, 5);
  const body = preview.length
    ? preview.map((n) => {
        const ak = agentKeyFor(n);
        const meta = AGENTS[ak] || AGENTS.supervisor;
        const [sev] = severityOf(n);
        const unread = isUnread(n);
        const title = plain(String(n.title || '').replace(/^\[Drill\]\s*/, '')) || `${meta.name} alert`;
        return `
          <button type="button" class="aa-dd-item ${unread ? 'unread' : ''}" data-open-alert="${esc(n.id)}">
            <span class="aa-dd-ic" style="background:${meta.color}18; color:${meta.color};"><i class="fa-solid ${meta.icon}"></i></span>
            <span class="aa-dd-body">
              <span class="aa-dd-row">
                <span class="aa-dd-headline">${esc(title)}</span>
                ${unread ? `<span class="aa-dd-dot" style="background:${sev === 'critical' ? '#dc2626' : sev === 'warning' ? '#d97706' : '#4f46e5'};"></span>` : ''}
              </span>
              <span class="aa-dd-meta">
                <span>${esc(meta.name)}</span>
                <span>&middot;</span>
                <span>${esc(timeAgo(n.created_at))}</span>
              </span>
            </span>
          </button>
        `;
      }).join('')
    : `<div class="aa-dd-empty"><i class="fa-regular fa-bell-slash" style="font-size:20px; margin-bottom:6px; display:block;"></i>No agent alerts right now.</div>`;

  return `
    <div class="aa-dd-head">
      <span class="aa-dd-title">
        <span>Agent Alerts</span>
        ${unreadRows.length ? `<span class="aa-dd-pill">${unreadRows.length} unread</span>` : ''}
      </span>
      ${unreadRows.length ? `<button type="button" class="aa-dd-readall" id="aa-dd-readall">Mark all read</button>` : ''}
    </div>
    <div class="aa-dd-list">${body}</div>
    <div class="aa-dd-foot">
      <button type="button" class="aa-dd-all" id="aa-dd-view-all">
        <span>View All Alerts</span>
        <i class="fa-solid fa-arrow-right"></i>
      </button>
    </div>
  `;
}

export function closeAgentAlertDropdown() {
  const dd = document.getElementById('notification-dropdown');
  if (dd) {
    dd.style.display = 'none';
    dd.classList.remove('aa-open');
  }
  _dropdownOpen = false;
}

export async function toggleAgentAlertDropdown(event) {
  if (event) event.stopPropagation();
  injectAlertsStyles();
  const dd = document.getElementById('notification-dropdown');
  if (!dd) {
    window.location.hash = '#/agent-ops?tab=alerts';
    return;
  }
  if (_dropdownOpen && dd.style.display === 'block') {
    closeAgentAlertDropdown();
    return;
  }
  dd.classList.add('aa-dd-wrap', 'aa-open');
  dd.style.padding = '0';
  dd.style.display = 'block';
  _dropdownOpen = true;
  if (_cachedAlerts.length && Date.now() - _cachedAt < ALERTS_CACHE_MS) {
    dd.innerHTML = renderDropdownHTML(_cachedAlerts);
  } else {
    dd.innerHTML = `<div class="aa-dd-empty"><i class="fa-solid fa-spinner fa-spin"></i> Loading alerts…</div>`;
    try {
      const res = await agentApi.myNotifications(false);
      _cachedAlerts = Array.isArray(res?.data) ? res.data : [];
      _cachedAt = Date.now();
    } catch {
      _cachedAlerts = [];
    }
    dd.innerHTML = renderDropdownHTML(_cachedAlerts);
  }
  dd.querySelector('#aa-dd-view-all')?.addEventListener('click', (e) => {
    e.stopPropagation();
    closeAgentAlertDropdown();
    window.location.hash = '#/agent-ops?tab=alerts';
  });
  dd.querySelector('#aa-dd-readall')?.addEventListener('click', async (e) => {
    e.stopPropagation();
    try {
      await agentApi.readAll();
      _cachedAlerts = _cachedAlerts.map((n) => ({ ...n, read_at: n.read_at || new Date().toISOString() }));
      await refreshAgentAlertBadge();
      dd.innerHTML = renderDropdownHTML(_cachedAlerts);
      dd.querySelector('#aa-dd-view-all')?.addEventListener('click', () => { closeAgentAlertDropdown(); window.location.hash = '#/agent-ops?tab=alerts'; });
    } catch {}
  });
  dd.querySelectorAll('[data-open-alert]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      closeAgentAlertDropdown();
      window.location.hash = '#/agent-ops?tab=alerts';
    });
  });
}

function filteredAlerts() {
  return _cachedAlerts.filter((n) => {
    if (_viewState.agent !== 'all' && agentKeyFor(n) !== _viewState.agent) return false;
    if (_viewState.filter === 'needs_action') return needsAction(n);
    if (_viewState.filter === 'unread') return isUnread(n);
    if (_viewState.filter === 'resolved') return isResolved(n);
    return true;
  });
}

function renderAlertCard(n) {
  const ak = agentKeyFor(n);
  const meta = AGENTS[ak] || AGENTS.supervisor;
  const [sev, sevLabel] = severityOf(n);
  const unread = isUnread(n);
  const resolved = isResolved(n);
  const title = plain(String(n.title || '').replace(/^\[Drill\]\s*/, '')) || `${meta.name} notification`;
  const body = plain(n.body || '');
  const facts = Array.isArray(n.facts) ? n.facts.filter((f) => f && f.label) : [];
  const assistBtns = (n.assist && n.assist.open && Array.isArray(n.assist.buttons)) ? n.assist.buttons : [];
  const navActions = actionsForNotification(n) || [];
  const g = guideFor(n);
  const busy = _viewState.busyId === String(n.id);

  const factsHTML = facts.length
    ? `<div class="aa-facts">${facts.map((f) => `<div class="aa-fact"><div class="aa-fact-k">${esc(f.label)}</div><div class="aa-fact-v">${esc(f.value)}</div></div>`).join('')}</div>`
    : '';

  const actionBtns = [];
  navActions.forEach((a, idx) => {
    actionBtns.push(`<button type="button" class="aa-btn ${a.main ? 'primary' : ''}" data-aa-nav="${esc(n.id)}:${idx}" ${busy ? 'disabled' : ''}>${a.icon ? `<i class="fa-solid ${esc(a.icon)}"></i>` : ''}<span>${esc(a.label)}</span></button>`);
  });
  if (g.route && !navActions.some((a) => a.main)) {
    actionBtns.push(`<button type="button" class="aa-btn primary" data-aa-go="${esc(g.route)}" data-aa-id="${esc(n.id)}" ${busy ? 'disabled' : ''}><i class="fa-solid fa-arrow-up-right-from-square"></i><span>Open ${esc(g.place || 'page')}</span></button>`);
  }
  assistBtns.forEach((b) => {
    const [ic, lbl] = FEEDBACK_LABELS[b.action] || ['fa-check', b.label || b.action];
    actionBtns.push(`<button type="button" class="aa-btn" data-aa-fb="${esc(n.id)}:${esc(b.action)}" ${busy ? 'disabled' : ''}><i class="fa-solid ${ic}"></i><span>${esc(lbl)}</span></button>`);
  });
  if (unread) {
    actionBtns.push(`<button type="button" class="aa-btn" data-aa-read="${esc(n.id)}" ${busy ? 'disabled' : ''}><i class="fa-regular fa-circle-check"></i><span>Mark as read</span></button>`);
  }

  return `
    <article class="aa-card sev-${sev} ${unread ? 'unread' : ''}" data-alert-id="${esc(n.id)}">
      <div class="aa-card-top">
        <div class="aa-card-agent">
          <span class="aa-agent-ic" style="background:${meta.color}18; color:${meta.color};"><i class="fa-solid ${meta.icon}"></i></span>
          <div>
            <h3 class="aa-card-title">${esc(title)}</h3>
            <div class="aa-card-sub">
              <strong>${esc(meta.name)} Agent</strong>
              <span>&middot;</span>
              <span>${esc(timeAgo(n.created_at))}</span>
              <span class="aa-sev ${sev}">${esc(sevLabel)}</span>
              ${resolved ? `<span class="aa-state-pill">Resolved</span>` : (unread ? `<span class="aa-dd-pill">Unread</span>` : '')}
            </div>
          </div>
        </div>
      </div>
      ${body ? `<p class="aa-card-body">${esc(body)}</p>` : ''}
      ${factsHTML}
      ${actionBtns.length ? `<div class="aa-actions">${actionBtns.join('')}</div>` : ''}
    </article>
  `;
}

export async function renderAgentAlertsView(mountEl, { standalone = false, toast } = {}) {
  injectAlertsStyles();
  if (!mountEl) return;
  const showToast = toast || ((msg) => console.log('[AGENT-ALERTS]', msg));
  mountEl.innerHTML = `<div class="aa-empty-card"><i class="fa-solid fa-spinner fa-spin" style="font-size:20px; margin-bottom:8px;"></i><div>Loading agent alerts…</div></div>`;

  const load = async (force = false) => {
    if (!force && _cachedAlerts.length && Date.now() - _cachedAt < ALERTS_CACHE_MS) {
      return true;
    }
    try {
      const res = await agentApi.myNotifications(false);
      _cachedAlerts = Array.isArray(res?.data) ? res.data : [];
      _cachedAt = Date.now();
    } catch (e) {
      mountEl.innerHTML = `<div class="aa-empty-card"><i class="fa-solid fa-triangle-exclamation" style="font-size:22px; color:#d97706; margin-bottom:8px; display:block;"></i><div><strong>Could not load agent alerts right now.</strong></div><div style="margin-top:4px; font-size:13px;">${esc(friendlyError(e))}</div><button type="button" class="aa-btn primary" id="aa-retry-load" style="margin-top:14px;"><i class="fa-solid fa-rotate-right"></i><span>Try again</span></button></div>`;
      mountEl.querySelector('#aa-retry-load')?.addEventListener('click', async () => {
        mountEl.innerHTML = `<div class="aa-empty-card"><i class="fa-solid fa-spinner fa-spin" style="font-size:20px; margin-bottom:8px;"></i><div>Loading agent alerts…</div></div>`;
        if (await load(true)) { paint(); refreshAgentAlertBadge(); }
      });
      return false;
    }
    return true;
  };

  const paint = () => {
    const counts = {
      needs_action: _cachedAlerts.filter(needsAction).length,
      unread: _cachedAlerts.filter(isUnread).length,
      all: _cachedAlerts.length,
      resolved: _cachedAlerts.filter(isResolved).length,
    };
    const items = filteredAlerts();
    const presentAgents = [...new Set(_cachedAlerts.map(agentKeyFor))].sort();
    const tabs = [
      ['needs_action', 'Needs Action'],
      ['unread', 'Unread'],
      ['all', 'All'],
      ['resolved', 'Resolved'],
    ];

    mountEl.innerHTML = `
      <div class="aa-inbox">
        ${standalone ? `
          <div class="aa-header">
            <div>
              <h2><i class="fa-solid fa-bell" style="color:#4f46e5;"></i> Agent Alerts &amp; Notifications</h2>
              <p>Review missed or pending alerts from OfficeAgent360 agents and take action directly.</p>
            </div>
          </div>
        ` : ''}
        <div class="aa-controls">
          <div class="aa-tabs" role="tablist" aria-label="Filter agent alerts">
            ${tabs.map(([k, lbl]) => `
              <button type="button" role="tab" aria-selected="${_viewState.filter === k}" class="aa-tab ${_viewState.filter === k ? 'active' : ''}" data-aa-filter="${k}">
                <span>${lbl}</span>
                <span class="aa-tab-cnt">${counts[k]}</span>
              </button>
            `).join('')}
          </div>
          <div class="aa-right-ctrl">
            <select id="aa-agent-select" class="aa-select" aria-label="Filter by agent">
              <option value="all" ${_viewState.agent === 'all' ? 'selected' : ''}>All Agents</option>
              ${presentAgents.map((ak) => `<option value="${esc(ak)}" ${_viewState.agent === ak ? 'selected' : ''}>${esc((AGENTS[ak] || AGENTS.supervisor).name)} Agent</option>`).join('')}
            </select>
            ${counts.unread > 0 ? `<button type="button" class="aa-btn" id="aa-mark-all"><i class="fa-solid fa-check-double"></i><span>Mark all read</span></button>` : ''}
            <button type="button" class="aa-btn" id="aa-refresh"><i class="fa-solid fa-rotate-right"></i><span>Refresh</span></button>
          </div>
        </div>
        <div class="aa-list">
          ${items.length ? items.map(renderAlertCard).join('') : `
            <div class="aa-empty-card">
              <i class="fa-regular fa-bell-slash" style="font-size:26px; margin-bottom:10px; display:block; opacity:0.65;"></i>
              <strong>No alerts in this view.</strong>
              <div style="margin-top:4px; font-size:13px;">Switch to <em>All</em> to see past alerts and notifications.</div>
            </div>
          `}
        </div>
      </div>
    `;

    mountEl.querySelectorAll('[data-aa-filter]').forEach((b) => {
      b.addEventListener('click', () => {
        _viewState.filter = b.dataset.aaFilter;
        paint();
      });
    });
    mountEl.querySelector('#aa-agent-select')?.addEventListener('change', (e) => {
      _viewState.agent = e.target.value;
      paint();
    });
    mountEl.querySelector('#aa-refresh')?.addEventListener('click', async () => {
      if (await load(true)) { paint(); refreshAgentAlertBadge(); }
    });
    mountEl.querySelector('#aa-mark-all')?.addEventListener('click', async () => {
      try {
        await agentApi.readAll();
        _cachedAlerts = _cachedAlerts.map((n) => ({ ...n, read_at: n.read_at || new Date().toISOString() }));
        await refreshAgentAlertBadge();
        showToast('All agent alerts marked as read');
        paint();
      } catch (e) { showToast(e?.message || 'Failed to mark all read'); }
    });
    mountEl.querySelectorAll('[data-aa-read]').forEach((b) => {
      b.addEventListener('click', async () => {
        const id = b.dataset.aaRead;
        _viewState.busyId = id;
        paint();
        try {
          await agentApi.markRead(id);
          const item = _cachedAlerts.find((x) => String(x.id) === String(id));
          if (item) item.read_at = new Date().toISOString();
          await refreshAgentAlertBadge();
          showToast('Marked as read');
        } catch (e) { showToast(e?.message || 'Could not mark as read'); }
        _viewState.busyId = null;
        paint();
      });
    });
    mountEl.querySelectorAll('[data-aa-fb]').forEach((b) => {
      b.addEventListener('click', async () => {
        const [id, action] = b.dataset.aaFb.split(':');
        _viewState.busyId = id;
        paint();
        try {
          await agentApi.feedback(id, action);
          await agentApi.markRead(id).catch(() => {});
          const item = _cachedAlerts.find((x) => String(x.id) === String(id));
          if (item) {
            item.read_at = new Date().toISOString();
            item.feedback_action = action;
            if (item.assist && action !== 'later') item.assist.open = false;
          }
          await refreshAgentAlertBadge();
          showToast(action === 'fixed_it' ? 'Agents will re-check this right away.' : 'Response recorded.');
        } catch (e) { showToast(e?.message || 'Could not send response'); }
        _viewState.busyId = null;
        paint();
      });
    });
    mountEl.querySelectorAll('[data-aa-go]').forEach((b) => {
      b.addEventListener('click', async () => {
        const id = b.dataset.aaId;
        const route = b.dataset.aaGo;
        if (id) {
          agentApi.markRead(id).catch(() => {});
          refreshAgentAlertBadge().catch(() => {});
        }
        window.location.hash = route;
      });
    });
    mountEl.querySelectorAll('[data-aa-nav]').forEach((b) => {
      b.addEventListener('click', async () => {
        const [id, idxStr] = b.dataset.aaNav.split(':');
        const item = _cachedAlerts.find((x) => String(x.id) === String(id));
        if (!item) return;
        const act = (actionsForNotification(item) || [])[Number(idxStr)];
        if (act && typeof act.run === 'function') {
          try {
            await act.run({
              close: () => {},
              guide: () => { const g = guideFor(item); if (g.route) window.location.hash = g.route; },
              check: () => agentApi.feedback(item.id, 'fixed_it').catch(() => {}),
              reply: (t) => showToast(t || 'Done'),
            });
          } catch (e) { showToast(e?.message || 'Action failed'); }
          await refreshAgentAlertBadge();
        }
      });
    });
  };

  if (await load()) {
    paint();
    refreshAgentAlertBadge().catch(() => {});
  }
}
