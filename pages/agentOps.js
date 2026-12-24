// agentOps.js - "VTAB Agents"
// Top to bottom (16 plan, C1): the prompt box, what needs your approval, experience, the agents, what they did with the
// history of changes, the scenarios with "+ Add scenario", the agents talking, then learning, policies and messages.
// Everything shown comes from the agents service (agents/api/app.py). The conversations are the saved
// agent-to-agent messages put into words (features/agentTalk.js): nothing is invented.
import { agentApi, AGENTS_API_BASE } from '../features/agentApi.js';
import { isAdminUser } from '../utils/accessControl.js';
import { mountPrompt } from '../features/agentPrompt.js';
import { renderCard } from '../features/actionCard.js';
import { openBuilder, openVersions } from '../features/scenarioBuilder.js';
import { caseTalk, checksTalk, finding, learnNames, plain } from '../features/agentTalk.js';
import { renderAgentAlertsView, refreshAgentAlertBadge } from '../features/agentAlertsInbox.js';
import { isL2OrL3User, isTeamLeadUser } from '../utils/accessControl.js';
import { canViewApplication } from '../utils/roleSettings.js';

const ROUTE = '#/agent-ops';
const FEED_MS = 3000;
const OVERVIEW_MS = 15000;
const SHORT_LIST = 6;

const AGENTS = {
  supervisor: { name: 'Supervisor', icon: 'fa-brain' },
  attendance: { name: 'Attendance', icon: 'fa-clock' },
  leave: { name: 'Leave', icon: 'fa-umbrella-beach' },
  permission: { name: 'Permission', icon: 'fa-hourglass-half' },
  employee: { name: 'Employee', icon: 'fa-sitemap' },
  policy: { name: 'Policy', icon: 'fa-scale-balanced' },
  timesheet: { name: 'Timesheet', icon: 'fa-business-time' },
  project: { name: 'Project', icon: 'fa-diagram-project' },
  analytics: { name: 'Analytics', icon: 'fa-chart-pie' },
  communication: { name: 'Communication', icon: 'fa-paper-plane' },
  settings: { name: 'Settings', icon: 'fa-sliders' },
  learning: { name: 'Learning', icon: 'fa-graduation-cap' },
  console: { name: 'Admin', icon: 'fa-user-shield' },
};
const SUBAGENTS = ['attendance', 'leave', 'permission', 'timesheet', 'project', 'employee', 'settings', 'policy', 'communication', 'learning', 'analytics'];
// the first scenarios carry no owner agent in the register
const OWNER = { ATT: 'attendance', PRM: 'permission', LEV: 'leave', EOD: 'analytics', DIG: 'supervisor', LRN: 'learning' };

const S = {
  msgSince: 0, stepSince: 0, overview: null, workflows: [], filter: 'today', allRows: false, tab: 'learning', custom: null,
  timers: [], admin: false, l3: false, hr: false, pending: 0, playbookPending: 0, unreviewed: 0,
  agent: '', thread: '', picked: false, convo: null, register: null, messages: [], live: {}, more: false, sig: {},
};

const esc = (v = '') => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const agentMeta = (k) => AGENTS[k] || { name: k || 'Agent', icon: 'fa-robot' };
const fmtHM = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); };
const fmtDay = (iso) => { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleDateString([], { day: 'numeric', month: 'short' }); };
const when = (iso) => (new Date(iso).toDateString() === new Date().toDateString() ? fmtHM(iso) : fmtDay(iso));
const humanState = (s = '') => { const t = String(s).replace(/_/g, ' ').toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); };
const human = (v) => String(v ?? '').replace(/_/g, ' ');
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const onRoute = () => String(window.location.hash || '').startsWith(ROUTE);
const badge = (tone, text) => `<span class="ops-badge ${tone}">${esc(text)}</span>`;
const icon = (key) => `<span class="ops-ic"><i class="fa-solid ${agentMeta(key).icon}" aria-hidden="true"></i></span>`;
const empty = (text) => `<div class="ops-empty">${esc(text)}</div>`;

// Write only when something changed, so reading, scrolling and open rows are not disturbed by a refresh.
function put(id, html) {
  const el = document.getElementById(id);
  if (!el || S.sig[id] === html) return null;
  S.sig[id] = html;
  el.innerHTML = html;
  return el;
}

let INFO = {};
function scenarioInfo() {
  const out = {};
  (S.overview?.scenarios || []).forEach((s) => { out[s.id] = { name: s.name, agent: s.agent || OWNER[s.id.split('-')[0]] || '' }; });
  (S.register?.entries || []).forEach((e) => (e.code || []).forEach((c) => {
    if (!out[c.scenario_id]) return;
    if (c.agent && !OWNER[c.scenario_id.split('-')[0]]) out[c.scenario_id].agent = c.agent;
    Object.assign(out[c.scenario_id], { last_run: c.last_run, cases_30d: c.cases_30d });
  }));
  return out;
}
const owner = (sid) => INFO[sid]?.agent || 'supervisor';
const scName = (sid) => INFO[sid]?.name || sid;
const title = (wf) => finding(wf, scName(wf.scenario_id));

// What became of a case, in one or two words.
function status(wf) {
  const o = wf.outcome || '';
  if (wf.status === 'open') return wf.state === 'ASKED' ? ['open', 'Waiting for a reply'] : ['open', 'Still open'];
  if (isFixed(wf)) return ['good', 'Fixed'];
  if (o === 'NOT_FIXED') return ['warn', 'Not fixed'];
  if (o.startsWith('ESCALATED') || o === 'UNRESOLVED_AT_SHIFT_END') return ['bad', 'Escalated'];
  if (['EXPLAINED', 'EXCUSED', 'NOT_APPLICABLE', 'CLOSED', 'LOGGED_ONLY', 'SHADOW_LOGGED'].includes(o)) return ['', 'No action needed'];
  if (o === 'NO_RECIPIENT') return ['', 'Nobody to tell'];
  if (o === 'ANSWERED') return ['good', 'Answered'];
  if (o === 'NO_ANSWER') return ['warn', 'No reply'];
  if (o === 'LEARNING_DONE') return ['', 'Done'];
  if (['DIGEST_SENT', 'CRITICAL_BATCH_SENT'].includes(o)) return ['', 'Sent'];
  return ['', 'Reported'];
}
const isFixed = (wf) => /^(FIXED|RESOLVED|SOLVED)/.test(wf.outcome || '');

// ======================================================================== styles
function injectStyles() {
  if (document.getElementById('agent-ops-styles')) return;
  const st = document.createElement('style');
  st.id = 'agent-ops-styles';
  st.textContent = `
.ops,.ops-drawer,.ops-modal{--card:#fff;--soft:#f5f7fb;--line:#e2e8f0;--text:#0f172a;--muted:#526077;--dim:#64748b;--accent:#4f46e5;--accent-soft:#eef2ff;
 --good:#047857;--good-soft:#e7f8f0;--warn:#8a5200;--warn-soft:#fff3d6;--bad:#b91c1c;--bad-soft:#fdecec;color:var(--text);font-family:Inter,system-ui,sans-serif;font-size:14px;line-height:1.5}
body.dark-theme .ops,body.dark-theme .ops-drawer,body.dark-theme .ops-modal{--card:#151d30;--soft:#1d273d;--line:#2c3851;--text:#f1f5f9;--muted:#b3bfd1;--dim:#94a3b8;--accent:#a5b4fc;--accent-soft:#28305a;
 --good:#6ee7b7;--good-soft:#12382f;--warn:#fcd34d;--warn-soft:#3d3113;--bad:#fca5a5;--bad-soft:#43202a}
.ops *,.ops-drawer *,.ops-modal *{box-sizing:border-box}
.ops small,.ops-drawer small,.ops-modal small{color:var(--muted);font-size:12.5px}
.ops{max-width:1320px;margin:0 auto;display:grid;gap:18px;grid-template-columns:minmax(0,1fr)}
.ops-lead{margin:0 0 10px;color:var(--muted)}
.ops-top{display:flex;flex-wrap:wrap;align-items:center;gap:12px}
.ops-title{flex:1;min-width:220px}.ops-title h2{margin:0;font-size:22px;font-weight:700;color:var(--text)}.ops-title p{margin:2px 0 0;color:var(--muted)}
.ops-live{font-weight:600;color:var(--good)}.ops-live.off{color:var(--bad)}
.ops-btn{border:1px solid var(--line);background:var(--card);color:var(--text);font:600 13px Inter,system-ui,sans-serif;padding:8px 14px;border-radius:10px;cursor:pointer;display:inline-flex;gap:8px;align-items:center}
.ops-btn:hover{border-color:var(--accent)}.ops-btn.primary{background:#4f46e5;border-color:#4f46e5;color:#fff}.ops-btn.review{background:var(--warn-soft);color:var(--warn);border-color:transparent}
.ops button:focus-visible,.ops summary:focus-visible,.ops-drawer button:focus-visible,.ops-modal button:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.ops-menu{position:relative}.ops-menu summary{list-style:none}.ops-menu summary::-webkit-details-marker{display:none}
.ops-menu .pop{position:absolute;right:0;top:calc(100% + 6px);z-index:30;width:270px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px;box-shadow:0 12px 30px rgba(15,23,42,.16);display:grid;gap:6px}
.ops-menu ul{margin:6px 4px 2px;padding:0;list-style:none;color:var(--muted);font-size:12.5px}.ops-menu li{padding:3px 0}
.ops-panel{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px 20px;min-width:0}
.ops-ph{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px}.ops-ph h3{margin:0;font-size:16px;font-weight:700;color:var(--text)}
.ops-ic{width:34px;height:34px;flex:none;border-radius:10px;display:grid;place-items:center;background:var(--accent-soft);color:var(--accent);font-size:14px}
.ops-sup{display:flex;align-items:center;gap:14px;padding-bottom:14px}.ops-sup .ops-ic{width:46px;height:46px;font-size:20px;background:#4f46e5;color:#fff}.ops-sup b{font-size:16px}.ops-sup p{margin:0;color:var(--muted)}
.ops-agents{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:28px}
.ops-agent{border:0;border-top:1px solid var(--line);background:transparent;color:inherit;font:inherit;text-align:left;display:flex;align-items:center;gap:12px;padding:10px 6px;cursor:pointer;min-width:0;width:100%}
.ops-agent:hover,.ops-agent.on{background:var(--soft)}.ops-agent .g,.ops-row .g{flex:1;min-width:0}.ops-agent b,.ops-row b,.ops-fold summary b{font-weight:600}
.ops-agent .g small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ops-badge{display:inline-block;flex:none;font-size:12px;font-weight:600;padding:3px 9px;border-radius:8px;white-space:nowrap;background:var(--soft);color:var(--muted)}
.ops-badge.good{background:var(--good-soft);color:var(--good)}.ops-badge.warn{background:var(--warn-soft);color:var(--warn)}.ops-badge.bad{background:var(--bad-soft);color:var(--bad)}.ops-badge.open{background:var(--accent-soft);color:var(--accent)}
.ops-talk{display:grid;grid-template-columns:minmax(220px,320px) minmax(0,1fr);border:1px solid var(--line);border-radius:12px;overflow:hidden;height:470px}
.ops-threads{overflow-y:auto;border-right:1px solid var(--line)}
.ops-thread{display:block;width:100%;border:0;border-bottom:1px solid var(--line);background:transparent;color:inherit;font:inherit;text-align:left;padding:11px 14px;cursor:pointer}
.ops-thread:hover{background:var(--soft)}.ops-thread.on{background:var(--accent-soft)}.ops-thread b{display:block;font-weight:600;font-size:13.5px;line-height:1.4}
.ops-chat{overflow-y:auto;padding:16px 18px;background:var(--soft)}
.ops-chat-h{margin-bottom:14px}.ops-chat-h b{display:block;font-size:15px}
.ops-say{display:flex;gap:10px;margin-bottom:12px;max-width:82%}.ops-say .ops-ic{width:30px;height:30px;border-radius:50%;font-size:12px}
.ops-say .bub{background:var(--card);border:1px solid var(--line);border-radius:4px 14px 14px 14px;padding:8px 13px;min-width:0;overflow-wrap:anywhere}
.ops-say .who{font-size:12.5px;font-weight:600;color:var(--accent)}.ops-say .who span{font-weight:400;color:var(--muted)}.ops-say p{margin:1px 0 0}
.ops-say.sup{margin-left:auto;flex-direction:row-reverse}.ops-say.sup .bub{border-radius:14px 4px 14px 14px;background:var(--accent-soft);border-color:transparent}.ops-say.sup .ops-ic{background:#4f46e5;color:#fff}
.ops-row{display:flex;align-items:center;gap:14px;padding:11px 6px;border:0;border-top:1px solid var(--line);width:100%;background:transparent;color:inherit;font:inherit;text-align:left}
button.ops-row{cursor:pointer}button.ops-row:hover{background:var(--soft)}.ops-row .t{width:66px;flex:none;color:var(--muted);font-size:12.5px}.ops-row .g small{display:block}
.ops-more{margin-top:10px;border:0;background:transparent;color:var(--accent);font:600 13px Inter,system-ui,sans-serif;cursor:pointer;padding:6px}
.ops-tabs{display:flex;flex-wrap:wrap;gap:4px}
.ops-tab{border:0;background:transparent;color:var(--muted);font:600 13px Inter,system-ui,sans-serif;padding:7px 13px;border-radius:9px;cursor:pointer}
.ops-tab:hover{background:var(--soft)}.ops-tab.active{background:var(--accent-soft);color:var(--accent)}
.ops-count{display:inline-block;min-width:18px;margin-left:4px;padding:0 5px;border-radius:999px;background:var(--warn-soft);color:var(--warn);font-size:11.5px;line-height:18px;text-align:center}.ops-count:empty{display:none}
.ops-feed{max-height:560px;overflow-y:auto}
.ops-fold{border-top:1px solid var(--line)}.ops-fold>summary{cursor:pointer;display:flex;align-items:center;gap:14px;padding:11px 6px;list-style:none}.ops-fold>summary::-webkit-details-marker{display:none}
.ops-fold>summary:hover{background:var(--soft)}.ops-fold>summary .g{flex:1;min-width:0}.ops-fold>summary .g small{display:block}.ops-fold .chev{color:var(--dim);font-size:11px}.ops-fold[open] .chev{transform:rotate(180deg)}
.ops-fold .in{padding:2px 6px 14px 54px;color:var(--muted);font-size:13px}.ops-fold .in.flat{padding-left:6px}.ops-fold .in p{margin:4px 0}
.ops-sug{border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:12px}.ops-sug p{margin:4px 0 10px;color:var(--muted)}
.ops-sug-head{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:10px;margin-bottom:10px}
.ops-acts{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.ops-why{margin-top:10px;color:var(--muted);font-size:13px}.ops-why summary{cursor:pointer;color:var(--accent);font-weight:600}
.ops-sub{font-size:14px;font-weight:700;margin:18px 0 6px;color:var(--text)}
.ops-empty{padding:26px 16px;text-align:center;color:var(--muted)}
.ops-two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.ops-scroll{max-height:430px;overflow:auto}
.ops-search{width:100%;margin:0 0 8px;padding:8px 12px;border:1px solid var(--line);border-radius:10px;background:var(--card);color:var(--text);font:400 13.5px Inter,system-ui,sans-serif}
.ops-table{width:100%;border-collapse:collapse;font-size:13.5px}.ops-table th{text-align:left;font-size:12.5px;color:var(--muted);font-weight:600;padding:8px 10px;border-bottom:1px solid var(--line);background:transparent}
.ops-table td{padding:9px 10px;border-bottom:1px solid var(--line);color:var(--text);vertical-align:middle}.ops-table td small{display:block}
.ops-switch{position:relative;width:36px;height:20px;flex:none;display:inline-block;margin:0}.ops-switch input{opacity:0;width:0;height:0}
.ops-switch span{position:absolute;inset:0;border-radius:999px;background:#94a3b8;cursor:pointer}.ops-switch span::after{content:"";position:absolute;left:3px;top:3px;width:14px;height:14px;border-radius:50%;background:#fff;transition:.2s}
.ops-switch input:checked+span{background:#4f46e5}.ops-switch input:checked+span::after{transform:translateX(16px)}.ops-switch input:disabled+span{opacity:.5;cursor:not-allowed}.ops-switch input:focus-visible+span{outline:2px solid var(--accent);outline-offset:2px}
.ops-kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:14px}.ops-kpi{background:var(--soft);border-radius:12px;padding:12px 14px}.ops-kpi b{display:block;font-size:22px}.ops-kpi span{color:var(--muted);font-size:13px}
.ops-sid{font-size:12px;color:var(--dim)}
.ops-drawer-bg{position:fixed;inset:0;background:rgba(15,23,42,.45);z-index:1200;opacity:0;transition:.2s}.ops-drawer-bg.in{opacity:1}
.ops-drawer{position:fixed;top:0;right:0;height:100%;width:min(680px,100vw);z-index:1201;background:var(--card);border-left:1px solid var(--line);transform:translateX(100%);transition:transform .25s;display:flex;flex-direction:column}
.ops-drawer.in{transform:none}.ops-drawer header{padding:18px 20px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;gap:12px}.ops-drawer header h3{margin:0;font-size:17px;color:var(--text)}.ops-drawer header p{margin:4px 0 0;color:var(--muted)}
.ops-drawer .body{overflow-y:auto;padding:16px 20px 30px}.ops-drawer .ops-chat{border-radius:12px;overflow:visible}
.ops-drawer select{background:var(--card);color:var(--text);border:1px solid var(--line);border-radius:10px;padding:7px 10px;font:400 13px Inter,system-ui,sans-serif}
.ops-excuse{display:flex;gap:8px;margin:14px 0}.ops-excuse input{flex:1;margin:0;background:var(--card);border:1px solid var(--line);color:var(--text);border-radius:10px;padding:9px 12px;font:400 13.5px Inter,system-ui,sans-serif}
.ops-modal{position:fixed;inset:0;z-index:1300;display:grid;place-items:center;background:rgba(15,23,42,.5);padding:16px}
.ops-modal .card{width:min(640px,100%);max-height:90vh;display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:16px;color:var(--text);overflow:hidden;padding:0}
.ops-modal .card header{display:flex;justify-content:space-between;align-items:center;padding:14px 18px;border-bottom:1px solid var(--line)}.ops-modal .card header h3{margin:0;font-size:16px;color:var(--text)}.ops-modal .card .c{padding:18px;overflow:auto}
.ops-modal input:not([type=checkbox]){width:100%;background:var(--card);border:1px solid var(--line);color:var(--text);border-radius:10px;padding:10px 12px;font:400 14px Inter,system-ui,sans-serif;margin:8px 0 14px}.ops-modal iframe{width:100%;height:70vh;border:0;background:#f1f5f9}
.ops-x{border:0;background:transparent;color:var(--muted);font-size:18px;cursor:pointer;width:32px;height:32px;border-radius:8px;flex:none}.ops-x:hover{background:var(--soft)}
.ops-offline{padding:48px 24px;text-align:center}.ops-offline>i{font-size:36px;color:var(--accent);margin-bottom:14px}.ops-offline code{background:var(--soft);padding:3px 8px;border-radius:6px}
.ops-toast{position:fixed;bottom:24px;left:50%;transform:translateX(-50%);background:#1e1b4b;color:#fff;padding:10px 16px;border-radius:12px;font:600 13px Inter,system-ui,sans-serif;z-index:1400}
@media (max-width:900px){.ops-two,.ops-agents{grid-template-columns:minmax(0,1fr)}.ops-talk{grid-template-columns:minmax(0,1fr);height:auto}.ops-threads{border-right:0;border-bottom:1px solid var(--line);max-height:190px}.ops-chat{max-height:420px}.ops-say{max-width:94%}}
@media (max-width:560px){.ops-panel{padding:14px}.ops-row .t{display:none}.ops-fold .in{padding-left:6px}}
@media (prefers-reduced-motion:reduce){.ops *,.ops-drawer{transition:none!important}}
`;
  document.head.appendChild(st);
}

// ======================================================================== layout
function shell() {
  const tab = (id, label) => `<button class="ops-tab" role="tab" data-tab="${id}">${label}</button>`;
  return `
  <div class="ops" id="ops-root">
    <div class="ops-top">
      <div class="ops-title"><div><h2>VTAB Agents</h2><p id="ops-state"></p></div></div>
      <span id="ops-review"></span>
      <details class="ops-menu" id="ops-menu"><summary class="ops-btn" aria-label="More actions"><i class="fa-solid fa-ellipsis"></i></summary>
        <div class="pop">
          ${S.admin ? `<button class="ops-btn" id="ops-tick"><i class="fa-solid fa-play"></i> Check everything now</button>
          <button class="ops-btn" id="ops-drill"><i class="fa-solid fa-flask"></i> Run a practice case</button>` : ''}
          ${S.l3 ? '<button class="ops-btn" id="ops-digest-open"><i class="fa-solid fa-list-check"></i> Daily summary</button>' : ''}
          <ul id="ops-facts"></ul>
        </div></details>
    </div>
    <section class="ops-panel" id="ops-prompt" hidden></section>
    <section class="ops-panel" id="ops-approve-panel" ${S.l3 ? '' : 'hidden'}>
      <div class="ops-ph"><h3>${S.l3 ? 'Needs your approval' : 'Changes you asked for'} <span class="ops-count" id="ops-sug-count"></span></h3></div>
      <div id="ops-approve"></div></section>
    <section class="ops-panel"><div class="ops-ph"><h3>Experience</h3><small>The last 30 days</small></div><div class="ops-feed" id="ops-exp"></div></section>
    <section class="ops-panel"><div class="ops-sup" id="ops-sup"></div><div class="ops-agents" id="ops-agents"></div></section>
    <section class="ops-panel">
      <div class="ops-ph"><h3>What the agents did</h3><div class="ops-tabs" id="ops-filters">
        <button class="ops-tab" data-filter="today">Today</button><button class="ops-tab" data-filter="open">Still open</button><button class="ops-tab" data-filter="fixed">Fixed</button><button class="ops-tab" data-filter="changes">Changes</button><button class="ops-tab" data-filter="prompts">Questions</button></div></div>
      <div id="ops-done"></div>
    </section>
    <section class="ops-panel"><div class="ops-ph"><div><h3>Scenarios</h3><small>${S.admin ? 'What the agents check. Turn any check on or off.' : 'What the agents check'}</small></div>
        ${S.l3 ? '<button class="ops-btn primary" id="ops-add"><i class="fa-solid fa-plus" aria-hidden="true"></i> Add scenario</button>' : ''}</div>
      <input class="ops-search" id="ops-scen-q" type="search" placeholder="Search scenarios" aria-label="Search scenarios">
      <div class="ops-scroll" id="ops-scen"></div></section>
    <section class="ops-panel" id="ops-talk">
      <div class="ops-ph"><h3>Agents talking to each other</h3><span id="ops-talk-filter"></span></div>
      <div class="ops-talk"><div class="ops-threads" id="ops-threads"></div><div class="ops-chat" id="ops-chat"></div></div>
    </section>
    <section class="ops-panel">
      <div class="ops-ph"><div class="ops-tabs" role="tablist">${tab('learning', 'Learning')}${S.hr ? tab('knowledge', 'Policies') : ''}${tab('messages', 'Messages sent')}</div></div>
      <div class="ops-feed" id="ops-feed"></div><div class="ops-feed" id="ops-notifs" hidden></div>
    </section>
  </div>`;
}

function offline(err) {
  return `<div class="ops"><div class="ops-panel ops-offline">
    <i class="fa-solid fa-plug-circle-xmark"></i>
    <h2 style="margin:0 0 8px">The agents aren't running</h2>
    <p style="max-width:540px;margin:0 auto 14px;color:var(--muted)">The rest of OfficeHub360 keeps working. Start the agents with <code>python start_agents.py</code> from the project folder, then try again.</p>
    <p><small>${esc(AGENTS_API_BASE)} · ${esc(err?.message || '')}</small></p>
    <button class="ops-btn primary" onclick="location.reload()"><i class="fa-solid fa-rotate"></i> Try again</button>
  </div></div>`;
}

// ======================================================================== agents at work
function agentLine(key) {
  const a = (S.overview?.agents || []).find((x) => x.key === key) || {};
  const handled = S.live[key]?.handled ?? a.handled ?? 0;
  const last = S.workflows.find((w) => owner(w.scenario_id) === key && !w.drill);
  if (key === 'communication') return [`Sent ${count(S.overview?.stats?.notifications_sent ?? 0, 'message')} today`, ''];
  if (key === 'learning' && S.l3 && S.pending + S.playbookPending) return [`Suggested ${count(S.pending + S.playbookPending, 'change')} for you to review`, ''];
  if (last) return [title(last), when(last.created_at || last.updated_at)];
  return [handled ? `Helped with ${count(handled, 'request')} since it started` : 'Nothing to report yet', ''];
}

function renderAgents() {
  const todays = S.workflows.filter((w) => w.today && !w.drill);
  const reporting = new Set(todays.map((w) => owner(w.scenario_id)).filter((k) => k !== 'supervisor'));
  const open = S.workflows.filter((w) => w.status === 'open').length, fixed = todays.filter(isFixed).length;
  put('ops-sup', `${icon('supervisor')}<div><b>Supervisor agent</b><p>${todays.length
    ? `${count(reporting.size, 'agent')} reported ${count(todays.length, 'case')} to the Supervisor today. ${open} still open, ${fixed} fixed.`
    : 'No reports yet today. All agents are checking.'}</p></div>`);
  const el = put('ops-agents', SUBAGENTS.map((k) => {
    const [line, time] = agentLine(k);
    const busy = S.live[k]?.status === 'working';
    return `<button class="ops-agent ${S.agent === k ? 'on' : ''}" data-agent="${k}" aria-pressed="${S.agent === k}">${icon(k)}
      <span class="g"><b>${esc(agentMeta(k).name)}</b><small title="${esc(line)}">${esc(line)}</small></span>${busy ? badge('good', 'Working') : `<small>${esc(time)}</small>`}</button>`;
  }).join(''));
  el?.querySelectorAll('[data-agent]').forEach((b) => b.addEventListener('click', () => {
    S.agent = S.agent === b.dataset.agent ? '' : b.dataset.agent;
    S.picked = false; S.thread = '';
    renderAgents(); renderThreads();
    if (S.agent) document.getElementById('ops-talk')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }));
}

// ======================================================================== conversations
const CHECKS = 'checks';
const inChecks = () => S.messages.filter((m) => !m.workflow_id && (!S.agent || m.from_agent === S.agent || m.to_agent === S.agent));

function threadCases() {
  if (!S.agent) return S.workflows;
  const spoke = new Set(S.messages.filter((m) => m.from_agent === S.agent || m.to_agent === S.agent).map((m) => m.workflow_id));
  return S.workflows.filter((w) => owner(w.scenario_id) === S.agent || spoke.has(w.workflow_id));
}

function renderThreads() {
  const rows = threadCases(), shown = rows.slice(0, S.more ? 200 : 20);
  // stay on the conversation being read; only choose one when none is open
  if (!S.thread || (S.thread !== CHECKS && !S.workflows.some((w) => w.workflow_id === S.thread))) {
    const aboutWork = (w) => !['supervisor', 'learning', 'analytics'].includes(owner(w.scenario_id));
    S.thread = (rows.find(aboutWork) || rows[0])?.workflow_id || CHECKS;
  }
  const f = put('ops-talk-filter', S.agent
    ? `<small>Showing the ${esc(agentMeta(S.agent).name)} agent</small> <button class="ops-more" id="ops-all-agents" style="margin:0">Show all agents</button>`
    : '<small>Pick a case to see how the agents handled it</small>');
  f?.querySelector('#ops-all-agents')?.addEventListener('click', () => { S.agent = ''; S.thread = ''; renderAgents(); renderThreads(); });
  const item = (id, name, sub) => `<button class="ops-thread ${S.thread === id ? 'on' : ''}" data-thread="${esc(id)}"><b>${esc(name)}</b><small>${esc(sub)}</small></button>`;
  const el = put('ops-threads', item(CHECKS, 'Regular checks', 'Latest questions between agents')
    + shown.map((w) => item(w.workflow_id, title(w), `${agentMeta(owner(w.scenario_id)).name} · ${status(w)[1]} · ${when(w.created_at || w.updated_at)}`)).join('')
    + (rows.length > shown.length ? '<button class="ops-more" data-more>Show more</button>' : ''));
  el?.querySelectorAll('[data-thread]').forEach((b) => b.addEventListener('click', () => { S.thread = b.dataset.thread; renderThreads(); }));
  el?.querySelector('[data-more]')?.addEventListener('click', () => { S.more = true; renderThreads(); });
  renderChat();
}

const chatHTML = (lines) => lines.map((l) => `<div class="ops-say ${l.from === 'supervisor' ? 'sup' : ''}">${icon(l.from)}
    <div class="bub"><div class="who">${esc(agentMeta(l.from).name)}${l.to && l.to !== l.from ? ` <span>to ${esc(agentMeta(l.to).name)}</span>` : ''}${l.at ? ` <span>· ${esc(when(l.at))}</span>` : ''}</div>
    <p>${esc(l.text)}</p></div></div>`).join('') || empty('Nothing said yet.');

function talkEnv() {
  const d = {};
  (S.overview?.agents || []).forEach((a) => (a.capabilities || []).forEach((c) => { d[c.name] = c.description; }));
  return { describe: (cap) => d[cap] || cap.replace(/_/g, ' '), scenario: scName, agentName: (k) => agentMeta(k).name };
}
const talkOf = (data) => chatHTML(caseTalk(data, owner(data.workflow.scenario_id), scName(data.workflow.scenario_id), talkEnv()));

async function renderChat() {
  const id = S.thread, box = document.getElementById('ops-chat');
  if (!box) return;
  const draw = (html) => {
    const same = box.dataset.thread === id, top = box.scrollTop;
    const atEnd = box.scrollHeight - top - box.clientHeight < 40 && top > 0;
    if (put('ops-chat', html)) box.scrollTop = !same ? 0 : atEnd ? box.scrollHeight : top;
    box.dataset.thread = id;
  };
  if (id === CHECKS) {
    draw(`<div class="ops-chat-h"><b>Regular checks</b><small>The latest question and answer for each check</small></div>${chatHTML(checksTalk(inChecks(), talkEnv()))}`);
    return;
  }
  const stamp = S.workflows.find((w) => w.workflow_id === id)?.updated_at;
  if (S.convo?.id !== id || S.convo.stamp !== stamp || S.convo.stale) {
    if (box.dataset.thread !== id) draw(empty('Loading…'));
    let data;
    try { data = (await agentApi.workflow(id)).data; } catch (e) {
      if (S.thread === id) draw(empty(`Couldn't load this conversation: ${e.message}`));
      return;
    }
    if (S.thread !== id) return;
    S.convo = { id, stamp, data };
  }
  const { data } = S.convo, [tone, word] = status(data.workflow);
  draw(`<div class="ops-chat-h"><b>${esc(title(data.workflow))}</b><small>${esc(when(data.workflow.created_at))}</small> ${badge(tone, word)}</div>${talkOf(data)}`);
}

// ======================================================================== what the agents did
function didWhat(w) {
  const now = { ASKED: 'asked the person what happened', WATCHING: 'told the right people and keeps checking until it is fixed', REMINDED: 'sent a reminder', DEFERRED: 'will check again later',
    ESCALATED_L1: 'told the manager', ESCALATED_ADMIN: 'told the administrators', APPROVER_NUDGED: 'reminded the approver', DETECTED: 'just found this',
    OPEN: 'told the right people and keeps checking until it is solved', KEPT: 'was told to leave it as it is' };
  const closed = { EXPLAINED: 'found a good reason, so nobody was disturbed', ANSWERED: 'got an answer and passed it on', NO_ANSWER: 'got no reply and passed that on', DIGEST_SENT: 'sent the summary',
    EXCUSED: 'closed it as an exception', NOT_APPLICABLE: 'was told this does not apply, and closed it', NOT_FIXED: 'stopped checking; it was not fixed in time', CLOSED: 'closed it', NO_RECIPIENT: 'found nobody to tell', LEARNING_DONE: 'finished studying past cases', EXPIRED: 'got no answer, so it closed this', LOGGED_ONLY: 'only made a note of it', SHADOW_LOGGED: 'only made a note of it' };
  const a = agentMeta(owner(w.scenario_id)).name;
  if (w.status === 'open') return `${a} ${now[w.state] || 'is working on it'}`;
  if (isFixed(w)) return `${a} confirmed it is fixed`;
  return `${a} ${closed[w.outcome] || (status(w)[1] === 'Escalated' ? 'told management' : 'told the right people')}`;
}

// Every change made through the agents: who asked, old and new values, who confirmed, when and the result.
const RESULT = { done: ['good', 'Saved'], requested: ['warn', 'Waiting for an admin'], saving: ['open', 'Saving'], failed: ['bad', 'Not saved'], refused: ['bad', 'Not possible'], cancelled: ['', 'Cancelled'], expired: ['', 'Ran out'], prepared: ['open', 'Not confirmed'] };
const ASKED = { question: ['', 'Question'], action: ['open', 'Change'], unclear: ['', 'Not understood'], refused: ['bad', 'Refused'] };
async function renderHistory(kind) {
  try {
    const rows = (await (kind === 'changes' ? agentApi.actionHistory(100) : agentApi.promptHistory(100))).data || [];
    if (S.filter !== kind) return;
    const other = (r) => (r.confirmed_by && r.confirmed_by !== r.requested_by ? `, ${esc(r.confirmed_by_name)} confirmed` : '');
    const html = kind === 'changes' ? rows.map((r) => `<details class="ops-fold" data-id="${esc(r.id)}"><summary>${icon(r.agent)}<span class="g"><b>${esc(r.title)}: ${esc(r.target)}</b><small>${esc(r.requested_by_name)} asked${other(r)} · ${esc(when(r.finished_at || r.created_at))}</small></span>${badge(...(RESULT[r.state] || ['', r.state]))}<i class="fa-solid fa-chevron-down chev"></i></summary>
        <div class="in">${r.changes.map((c) => `<p>${esc(c.label)}: ${r.creates ? '' : `${esc(c.old)} → `}<b>${esc(c.new)}</b></p>`).join('')}${r.reason ? `<p>Reason: ${esc(r.reason)}</p>` : ''}${r.error ? `<p>${esc(r.error)}</p>` : ''}</div></details>`)
      : rows.map((r) => `<div class="ops-row"><span class="t">${esc(when(r.created_at))}</span><span class="g"><b>${esc(r.prompt)}</b><small>${esc(r.name)}${r.kind === 'question' && Number.isInteger(r.row_count) ? ` · ${count(r.row_count, 'row')}` : ''}</small></span>${badge(...(ASKED[r.kind] || ['', r.kind]))}</div>`);
    const shown = S.allRows ? html : html.slice(0, SHORT_LIST);
    const none = kind === 'changes' ? 'No changes through the agents yet.' : S.l3 ? 'Nobody has asked anything yet.' : 'You have not asked anything yet.';
    const el = keepOpen('ops-done', shown.join('') + (html.length > SHORT_LIST ? `<button class="ops-more" data-all>${S.allRows ? 'Show less' : `Show all ${html.length}`}</button>` : '') || empty(none));
    el?.querySelector('[data-all]')?.addEventListener('click', () => { S.allRows = !S.allRows; renderDone(); });
  } catch (e) { if (S.filter === kind) put('ops-done', empty(`Couldn't load this: ${e.message}`)); }
}

function renderDone() {
  document.querySelectorAll('#ops-filters [data-filter]').forEach((b) => b.classList.toggle('active', b.dataset.filter === S.filter));
  if (S.filter === 'changes' || S.filter === 'prompts') { renderHistory(S.filter); return; }
  const pick = { today: (w) => w.today, open: (w) => w.status === 'open', fixed: isFixed }[S.filter];
  const rows = S.workflows.filter(pick), shown = S.allRows ? rows : rows.slice(0, SHORT_LIST);
  const none = { today: 'No cases today. The agents are checking.', open: 'Nothing is open.', fixed: 'Nothing has been confirmed fixed today yet.' }[S.filter];
  const el = put('ops-done', shown.map((w) => {
    const [tone, word] = status(w);
    return `<button class="ops-row" data-case="${esc(w.workflow_id)}"><span class="t">${esc(when(w.created_at || w.updated_at))}</span>
      <span class="g"><b>${esc(title(w))}</b><small>${esc(didWhat(w))}${w.drill ? ' · practice case' : ''}${w.shadow ? ' · not sent to anyone' : ''}</small></span>${badge(tone, word)}</button>`;
  }).join('') + (rows.length > SHORT_LIST ? `<button class="ops-more" data-all>${S.allRows ? 'Show less' : `Show all ${rows.length}`}</button>` : '') || empty(none));
  el?.querySelectorAll('[data-case]').forEach((b) => b.addEventListener('click', () => openWorkflow(b.dataset.case)));
  el?.querySelector('[data-all]')?.addEventListener('click', () => { S.allRows = !S.allRows; renderDone(); });
}

async function refreshWorkflows() {
  try {
    const today = (await agentApi.workflows('')).data || [];
    const seen = new Set(today.map((w) => w.workflow_id));
    // cases opened on an earlier day and still open
    const older = (S.overview?.open_workflows || []).filter((w) => !seen.has(w.workflow_id));
    S.workflows = [...today.map((w) => ({ ...w, today: true })), ...older]
      .sort((a, b) => new Date(b.created_at || b.updated_at) - new Date(a.created_at || a.updated_at));
    learnNames({ workflows: S.workflows });
  } catch { return; }
  renderAgents(); renderThreads(); renderDone();
}

// ======================================================================== experience
async function renderExperience() {
  const el = document.getElementById('ops-exp');
  el.innerHTML = empty('Loading…');
  try {
    const [exp, cov] = await Promise.all([agentApi.experience(30), agentApi.learningCoverage(30)]);
    if (!el.isConnected) return;
    const issue = {};
    ((cov.data || {}).rows || []).forEach((r) => { if (r.issue_type) issue[r.issue_type] = r.scenario_id; });
    const by = {};
    Object.values(INFO).forEach((i) => {
      if (!i.cases_30d || !i.agent || i.agent === 'supervisor') return;
      const s = (by[i.agent] = by[i.agent] || { cases: 0, fixed: 0, again: 0, checks: [] });
      s.cases += i.cases_30d; s.checks.push([i.name, i.cases_30d]);
    });
    (exp.data?.funnel?.by_issue || []).forEach((r) => { const s = by[owner(issue[r.issue_type])]; if (s) { s.fixed += r.fixed; s.again += r.recurred; } });
    const rows = Object.entries(by).sort((a, b) => b[1].cases - a[1].cases);
    el.innerHTML = `<p class="ops-lead">What each agent has dealt with. Open one to see the details.</p>${rows.map(([k, s]) => {
      const checks = s.checks.sort((a, b) => b[1] - a[1]);
      return `<details class="ops-fold"><summary>${icon(k)}<span class="g"><b>${esc(agentMeta(k).name)} handled ${count(s.cases, 'case')}</b>
        <small>Mostly: ${esc(checks.slice(0, 2).map(([n]) => n.charAt(0).toLowerCase() + n.slice(1)).join(', '))}</small></span>
        ${s.fixed ? badge('good', `${s.fixed} confirmed fixed`) : badge('', 'None confirmed fixed yet')}<i class="fa-solid fa-chevron-down chev"></i></summary>
        <div class="in">${checks.map(([n, c]) => `<p>${esc(n)}: ${count(c, 'case')}</p>`).join('')}${s.again ? `<p>${count(s.again, 'problem')} came back after being fixed.</p>` : ''}</div></details>`;
    }).join('') || empty('No cases in the last 30 days yet.')}`;
  } catch (e) { el.innerHTML = empty(`Couldn't load experience: ${e.message}`); }
}

// ======================================================================== suggestions and learning
const mins = (v) => { const n = Number(v); return n >= 60 && n % 30 === 0 ? `${n / 60} hour${n === 60 ? '' : 's'}` : `${n} minutes`; };
const val = (v, param = '') => (v === null || v === undefined ? 'not set' : /minutes$/.test(param) ? mins(v) : String(v));
const PARAM = {
  after_shift_end_minutes: ['When we remind people to check out', 'after the shift ends'],
  grace_minutes: ['How long we wait before asking about a missing check-in', 'after the shift starts'],
};
const who = (s) => (s.scope_type === 'global' || !s.scope_id || s.scope_id === '*' ? 'everyone' : s.scope_name || s.scope_id);
const changeText = (s) => {
  const [head, tail] = PARAM[s.param] || [`${scName(s.scenario_id)}: ${human(s.param)}`, ''];
  return { head, body: `Change from ${val(s.current_value, s.param)} to ${val(s.suggested_value, s.param)}${tail ? ` ${tail}` : ''}, for ${who(s)}.` };
};
const playText = (p) => ({
  head: `${humanState(p.issue_type)}: ${({ threshold: 'change when we raise it', assist: 'change how we help', timing: 'change when we send it', retire: 'stop sending this' })[p.kind] || human(p.kind)}`,
  body: `For ${who(p)}: ${Object.entries(p.recommendation || {}).filter(([, v]) => v !== null && typeof v !== 'object').map(([k, v]) => `${human(k)} ${human(v)}`).join(', ')}.`,
});
const why = (reason) => (reason ? `<details class="ops-why"><summary>Why?</summary><p>${esc(reason)}</p></details>` : '');

async function loadLearned() {
  const [sug, pb, ovr] = await Promise.all([agentApi.suggestions('all'), agentApi.playbook(), agentApi.overrides()]);
  return { sug: sug.data || [], pb: pb.data || [], ovr: ovr.data || [] };
}

// Suggestions of the agents and changes a manager asked for, in one place. Nothing waiting is one quiet line.
async function renderApprovals() {
  const el = document.getElementById('ops-approve');
  // never redraw under someone's cursor, or while a question is open
  if (!el || el.contains(document.activeElement) || document.querySelector('dialog[open]')) return;
  const safe = (p) => p.then((r) => r.data ?? r).catch(() => null);
  const [acts, learned, custom] = await Promise.all([safe(agentApi.actions()), S.l3 ? safe(loadLearned()) : null, S.l3 ? safe(agentApi.customScenarios()) : null]);
  if (!el.isConnected) return;
  if (custom) { S.custom = custom; renderScenarios(); }
  const decide = acts?.to_decide || [];
  const cards = [...decide, ...(acts?.mine || []).filter((c) => c.lines.some((x) => ['requested', 'failed'].includes(x.state)))];
  const items = [...(learned?.sug || []).map((s) => ({ ...s, t: changeText(s), src: 'sug', wait: s.status === 'pending' })),
    ...(learned?.pb || []).map((p) => ({ ...p, t: playText(p), src: 'pb', wait: p.status === 'proposed' })),
    ...(custom?.suggestions || []).map((s) => ({ id: s.id, t: { head: s.name, body: `${s.text}.` }, reason: s.why, src: 'own', wait: true }))];
  const wait = items.filter((i) => i.wait), past = items.filter((i) => !i.wait).slice(0, 10);
  S.pending = wait.filter((i) => i.src === 'sug').length; S.playbookPending = wait.length - S.pending;
  document.getElementById('ops-sug-count').textContent = wait.length + decide.length || '';
  if (!S.l3) document.getElementById('ops-approve-panel').hidden = !cards.length;
  const sig = JSON.stringify([cards, wait, past]);
  if (S.sig['ops-approve'] === sig) return;
  S.sig['ops-approve'] = sig;
  el.innerHTML = `${cards.length || wait.length ? '' : `<p class="ops-lead" style="margin:0">${acts || learned ? 'Nothing is waiting for you.' : "Couldn't load this. It tries again by itself."}</p>`}
    ${cards.map((c, i) => `<div class="ops-sug" data-card="${i}"></div>`).join('')}
    ${wait.length ? '<p class="ops-lead">The agents suggest these from what they have seen. Nothing changes until you approve.</p>' : ''}
    ${wait.map((i) => `<div class="ops-sug" data-src="${i.src}" data-id="${esc(i.id)}"><b>${esc(i.t.head)}</b><p>${esc(i.t.body)}</p>
      <div class="ops-acts"><button class="ops-btn primary" data-ok="1">Approve</button><button class="ops-btn" data-ok="0">Reject</button></div>${why(i.reason)}</div>`).join('')}
    ${past.length ? `<details class="ops-why"><summary>Already decided</summary>${past.map((i) => `<div class="ops-row"><span class="g"><b>${esc(i.t.head)}</b><small>${esc(i.t.body)}</small></span>${badge(i.status === 'approved' ? 'good' : '', humanState(i.status))}</div>`).join('')}</details>` : ''}`;
  const again = () => { if (el.contains(document.activeElement)) document.activeElement.blur(); renderApprovals(); if (S.filter === 'changes') renderDone(); };
  el.querySelectorAll('[data-card]').forEach((box) => renderCard(box, cards[Number(box.dataset.card)], { onDone: () => setTimeout(again, 2500) }));
  el.querySelectorAll('[data-ok]').forEach((btn) => btn.addEventListener('click', async () => {
    const box = btn.closest('.ops-sug'), yes = btn.dataset.ok === '1', { id, src } = box.dataset;
    if (yes && !window.confirm(`${box.querySelector('b').textContent}\n\n${box.querySelector('p').textContent}\n\nApprove this change?`)) return;
    btn.disabled = true;
    try {
      await { sug: agentApi.decideSuggestion, pb: agentApi.decidePlaybook, own: agentApi.decideScenarioSuggestion }[src](id, yes);
      toast(yes ? 'Approved' : 'Rejected');
    } catch (e) { btn.disabled = false; toast(`Couldn't save: ${e.message}`); }
    again();
  }));
}

async function renderLearning() {
  const el = document.getElementById('ops-feed');
  el.innerHTML = empty('Loading…');
  try {
    const [cov, runs, got] = await Promise.all([agentApi.learningCoverage(90), agentApi.learningRuns(1), S.l3 ? loadLearned() : { sug: [], pb: [], ovr: [] }]);
    if (S.tab !== 'learning') return;
    const learners = ((cov.data || {}).rows || []).filter((r) => r.adapter && !r.only_usefulness);
    const studying = learners.filter((r) => r.experiences && !r.at_gate).sort((a, b) => b.experiences - a.experiences);
    const ready = learners.filter((r) => r.at_gate), waiting = learners.filter((r) => !r.experiences).length;
    const run = (runs.data || [])[0];
    const row = (key, head, body, tag, action = '') => `<div class="ops-row">${icon(key)}<span class="g"><b>${esc(head)}</b><small>${esc(body)}</small></span>${tag}${action}</div>`;
    const asked = badge('warn', 'Waiting for your approval');
    const learned = [
      ...got.sug.filter((s) => s.status === 'pending').map((s) => row(owner(s.scenario_id), changeText(s).head, changeText(s).body, asked)),
      ...got.pb.filter((p) => p.status === 'proposed').map((p) => row('learning', playText(p).head, playText(p).body, asked)),
      ...got.sug.filter((s) => s.status === 'approved' && s.scope_type === 'global').map((s) => row(owner(s.scenario_id), changeText(s).head, changeText(s).body, badge('good', 'Approved'))),
      ...got.ovr.map((o, i) => row(owner(o.scenario_id), (PARAM[o.param] || [`${scName(o.scenario_id)}: ${human(o.param)}`])[0], `For ${o.scope_name}: ${val(o.value, o.param)}`, badge('good', 'In use'), `<button class="ops-btn" data-undo="${i}">Undo</button>`)),
      ...got.pb.filter((p) => p.status === 'approved').map((p) => row('learning', playText(p).head, playText(p).body, badge('good', 'In use'), `<button class="ops-btn" data-retire="${p.id}">Undo</button>`)),
    ];
    const seen = (r) => (r.experiences >= r.gate.experiences ? `Seen enough cases, but from ${r.people} of the ${r.gate.people} people it needs` : `Seen ${r.experiences} of the ${r.gate.experiences} finished cases it needs`);
    el.innerHTML = `<div class="ops-sug-head"><span class="ops-lead" style="margin:0">The agents study finished cases every night${run ? `. Last time: ${esc(fmtDay(run.at))}, ${esc(fmtHM(run.at))}` : ''}${run?.frozen ? ' (learning is paused)' : ''}.</span>
        ${S.l3 ? '<button class="ops-btn" id="lrn-set"><i class="fa-solid fa-gear"></i> Learning settings</button>' : ''}</div>
      ${S.l3 ? `<h4 class="ops-sub">What they have learned</h4>${learned.join('') || empty('Nothing yet. They need more finished cases first.')}` : ''}
      <h4 class="ops-sub">What they are still learning</h4>
      ${ready.map((r) => row(owner(r.scenario_id), scName(r.scenario_id), `Seen ${count(r.experiences, 'finished case')}, enough to start learning`, badge('good', 'Enough cases'))).join('')}
      ${studying.map((r) => row(owner(r.scenario_id), scName(r.scenario_id), seen(r), badge('', 'Still learning'))).join('')}
      ${!ready.length && !studying.length ? empty('No finished cases to learn from yet.') : ''}
      ${waiting ? `<p class="ops-lead" style="margin-top:12px">${count(waiting, 'other check')} will start learning once ${waiting === 1 ? 'its' : 'their'} first case is finished.</p>` : ''}`;
    const act = async (msg, fn) => { if (!window.confirm(msg)) return; try { await fn(); toast('Undone'); } catch (e) { toast(`Couldn't undo: ${e.message}`); } renderLearning(); };
    el.querySelectorAll('[data-undo]').forEach((b) => b.addEventListener('click', () => { const o = got.ovr[Number(b.dataset.undo)]; act(`Go back to the normal rule for ${o.scope_name}?`, () => agentApi.revertOverride({ scenario_id: o.scenario_id, param: o.param, scope_id: o.scope_id })); }));
    el.querySelectorAll('[data-retire]').forEach((b) => b.addEventListener('click', () => act('Stop using this and go back to the normal behaviour?', () => agentApi.retirePlaybook(b.dataset.retire))));
    el.querySelector('#lrn-set')?.addEventListener('click', learningSettings);
  } catch (e) { if (S.tab === 'learning') el.innerHTML = empty(`Couldn't load learning: ${e.message}`); }
}

async function learningSettings() {
  const m = modal('Learning settings', empty('Loading…')), c = m.querySelector('.c');
  const again = () => { m.remove(); learningSettings(); if (S.tab === 'learning') renderLearning(); };
  try {
    const [sf, set] = (await Promise.all([agentApi.learningSafety(), agentApi.learningSettings()])).map((r) => r.data || {});
    c.innerHTML = `
      <div class="ops-row" style="border:0"><span class="g"><b>${sf.frozen ? 'Learning is paused' : 'Learning is on'}</b><small>${sf.frozen ? esc(sf.freeze_policy?.reason || '') : 'While paused, agents keep recording cases but change nothing.'}${sf.freeze_env ? ' It is also paused in the service settings (LEARNING_FREEZE).' : ''}</small></span>
        <button class="ops-btn" id="lrn-freeze">${sf.frozen ? 'Resume' : 'Pause'}</button></div>
      <div class="ops-row"><span class="g"><b>Study past cases now</b><small>Normally done every night</small></span><button class="ops-btn" id="lrn-now">Start</button></div>
      <h4 class="ops-sub">Where agents may learn</h4>
      <table class="ops-table"><thead><tr><th>Area</th><th>Record cases</th><th>Use what was learned</th></tr></thead><tbody>${Object.entries(set.modules || {}).map(([k, f]) => `<tr><td>${esc(humanState(k))}</td>
        ${['capture', 'apply'].map((flag) => `<td><input type="checkbox" data-mod="${esc(k)}" data-flag="${flag}" ${f[flag] ? 'checked' : ''} aria-label="${flag === 'capture' ? 'Record cases' : 'Use what was learned'} for ${esc(human(k))}"></td>`).join('')}</tr>`).join('')}</tbody></table>
      <h4 class="ops-sub">Remove a person from learning records</h4>
      <input id="lrn-erase-id" placeholder="Employee ID, like EMP015" aria-label="Employee ID to remove from learning records"><button class="ops-btn" id="lrn-erase">Remove</button>`;
    c.querySelector('#lrn-freeze').addEventListener('click', async () => {
      const reason = sf.frozen ? '' : window.prompt('Why are you pausing learning?');
      if (!sf.frozen && !reason) return;
      try { await agentApi.freezeLearning(!sf.frozen, reason); toast(sf.frozen ? 'Learning resumed' : 'Learning paused'); } catch (e) { toast(`Couldn't save: ${e.message}`); }
      again();
    });
    c.querySelector('#lrn-now').addEventListener('click', async (ev) => {
      ev.currentTarget.disabled = true;
      try {
        const a = (await agentApi.recompute()).data, b = (await agentApi.learnNow()).data;
        toast(`Done. ${count((a.recompute?.suggested || 0) + (b.learn?.proposed || 0), 'new suggestion')}`);
      } catch (e) { toast(`Couldn't finish: ${e.message}`); }
      again();
    });
    c.querySelectorAll('[data-mod]').forEach((box) => box.addEventListener('change', async () => {
      try { await agentApi.saveLearningSettings({ modules: { [box.dataset.mod]: { [box.dataset.flag]: box.checked } } }); toast('Saved'); } catch (e) { box.checked = !box.checked; toast(`Couldn't save: ${e.message}`); }
    }));
    c.querySelector('#lrn-erase').addEventListener('click', async () => {
      const id = c.querySelector('#lrn-erase-id').value.trim().toUpperCase();
      if (!id) { toast('Enter an employee ID'); return; }
      if (!window.confirm(`Remove ${id} from the agents' learning records? Their past cases keep the numbers but lose the ID; button presses and learned values for them are deleted. This can't be undone. The app's own data isn't touched.`)) return;
      try { await agentApi.eraseLearning(id); toast(`${id} removed`); } catch (e) { toast(`Couldn't remove: ${e.message}`); }
      again();
    });
  } catch (e) { c.innerHTML = empty(`Couldn't load the settings: ${e.message}`); }
}

function renderTab() {
  document.querySelectorAll('#ops-root [data-tab]').forEach((b) => { const on = b.dataset.tab === S.tab; b.classList.toggle('active', on); b.setAttribute('aria-selected', on); });
  const sent = S.tab === 'messages';
  document.getElementById('ops-feed').hidden = sent;
  document.getElementById('ops-notifs').hidden = !sent;
  ({ learning: renderLearning, knowledge: renderKnowledge, messages: refreshNotifications })[S.tab]();
}

async function renderDigest() {
  const el = document.getElementById('ops-digest');
  if (!el) return;
  el.innerHTML = '<div class="ops-empty">Loading…</div>';
  try {
    const r = (await agentApi.digest()).data;
    S.unreviewed = r.unreviewed || 0; renderHeader();
    const batches = r.critical_batches || [];
    const d = r.digest || (batches.length ? { groups: [], cases: 0, categories: 0, critical: 0, generated_at: batches[0].generated_at } : null);
    const who = (id) => esc(r.names?.[id] || id || '');
    // critical alerts that were sent as one message per category sit above the daily digest, as groups
    const batchGroups = batches.map((b) => ({
      tier: 'critical', scenario_id: 'sent together', name: `${b.category} · ${new Date(b.generated_at).toLocaleString()}`, count: b.cases,
      workflow_ids: b.items.map((i) => i.workflow_id),
      items: b.items.map((i) => ({ employee_id: i.employee_id, employee_name: i.employee_name, workflow_ids: [i.workflow_id], occurrences: 1 })),
    }));
    const allGroups = [...batchGroups, ...(d ? d.groups : [])];
    if (!d) {
      el.innerHTML = `<div class="ops-empty">${r.enabled
        ? `No summary has been sent yet.${r.waiting_for_next_digest ? ` ${r.waiting_for_next_digest} notices are waiting for the next one.` : ''}`
        : 'The daily summary is switched off (AGENTS_L3_DIGEST).'}</div>`;
      return;
    }
    const TIER = { critical: 'Urgent', high: 'Important', routine: 'Routine' };
    const tile = (n, label) => `<span style="display:inline-block;margin:0 18px 6px 0"><b style="font-size:20px">${esc(n)}</b> <small>${esc(label)}</small></span>`;
    const caseRow = (item) => {
      const wid = item.workflow_ids[0];
      const c = r.cases[wid] || {};
      return `<tr><td>${esc(item.employee_name || item.employee_id || 'Whole organisation')}${item.occurrences > 1 ? ` <small>×${item.occurrences}</small>` : ''}</td>
        <td><small>${esc(humanState(c.state || ''))}${c.status === 'closed' ? ' · closed' : ' · still open'}</small></td>
        <td><small>${c.reviewed_by ? `Reviewed by ${who(c.reviewed_by)}` : 'Not reviewed'}${c.assigned_to ? ` · assigned to ${who(c.assigned_to)}` : ''}</small></td>
        <td><button class="ops-btn" data-open="${esc(wid)}">Open case</button></td></tr>`;
    };
    const group = (g, i) => `<div class="ops-sug">
      <div class="ops-sug-head"><div><b>${esc(plain(INFO[g.scenario_id]?.name || g.name))}</b> <small>${esc(TIER[g.tier])} · ${count(g.count, 'case')}</small></div>
        <div><select data-gsel="${i}" title="Assign these cases to an administrator"><option value="">Assign to…</option>${(r.assignees || []).map((a) => `<option value="${esc(a.employee_id)}">${esc(a.name)}</option>`).join('')}</select>
        <button class="ops-btn" data-review-group="${i}"><i class="fa-solid fa-check"></i> Mark reviewed</button></div></div>
      <table class="ops-table"><tbody>${g.items.map(caseRow).join('')}</tbody></table></div>`;
    el.innerHTML = `
      <div class="ops-sug-head"><small>${d.first_start ? 'One-time summary of the cases that were already open when the agents started. ' : ''}Generated ${esc(new Date(d.generated_at).toLocaleString())}. A case stays open until the data shows it fixed: reviewing or assigning it only records who has seen it.</small>
        <button class="ops-btn" data-review-all="1"><i class="fa-solid fa-check-double"></i> Mark all reviewed</button></div>
      <div style="margin:8px 0">${tile(d.cases, 'cases')}${tile(d.categories, 'categories')}${tile(d.critical, 'urgent')}${tile(r.unreviewed, 'not yet reviewed')}${d.earlier_unreviewed ? tile(d.earlier_unreviewed, 'earlier, not reviewed') : ''}${r.waiting_for_next_digest ? tile(r.waiting_for_next_digest, 'notices waiting for the next summary') : ''}</div>
      ${r.critical_waiting ? `<div class="ops-empty">${r.critical_waiting} urgent alerts are waiting out the short window and will be sent together.</div>` : ''}
      ${allGroups.map(group).join('') || '<div class="ops-empty">Nothing to review.</div>'}`;
    const refresh = () => renderDigest();
    const run = async (fn, msg) => { try { await fn(); toast(msg); } catch (e) { toast(`Failed: ${e.message}`); } refresh(); };
    el.querySelectorAll('[data-open]').forEach((b) => b.addEventListener('click', () => openWorkflow(b.dataset.open)));
    el.querySelectorAll('[data-review-group]').forEach((b) => b.addEventListener('click', () => run(
      () => agentApi.reviewCases(allGroups[Number(b.dataset.reviewGroup)].workflow_ids), 'Marked reviewed')));
    el.querySelector('[data-review-all]')?.addEventListener('click', () => run(
      () => agentApi.reviewCases(allGroups.flatMap((g) => g.workflow_ids)), 'All marked reviewed'));
    el.querySelectorAll('[data-gsel]').forEach((s) => s.addEventListener('change', () => {
      if (s.value) run(() => agentApi.assignCases(allGroups[Number(s.dataset.gsel)].workflow_ids, s.value), 'Assigned');
    }));
  } catch (e) {
    el.innerHTML = `<div class="ops-empty">Couldn't load the summary: ${esc(e.message)}</div>`;
  }
}

// ======================================================================== policies
// Y6 letter templates (agents/knowledge/letters.py). Fields left empty stay as [brackets] in the draft.
const LETTER_KINDS = [['experience', 'Experience letter'], ['relieving', 'Relieving letter'],
  ['probation_confirmation', 'Probation confirmation'], ['internship_completion', 'Internship completion certificate'],
  ['leave_decision', 'Leave decision email']];
const SIGN = [['company', 'Company name'], ['signatory', 'Signatory name and title']];
const LETTER_FIELDS = {
  experience: [['last_day', 'Last working day'], ...SIGN],
  relieving: [['last_day', 'Last working day'], ...SIGN],
  probation_confirmation: [['effective', 'Confirmed with effect from'], ...SIGN],
  internship_completion: [['last_day', 'Internship end date'], ...SIGN],
  leave_decision: [['period', 'Leave dates'], ['decision', 'Decision', 'decision'], ['reason', 'Reason'], ['signatory', 'Signed by']],
};

async function renderKnowledge() {
  const el = document.getElementById('ops-feed');
  if (!el || S.tab !== 'knowledge') return;
  el.innerHTML = '<div class="ops-empty">Loading policy documents…</div>';
  try {
    const docs = (await agentApi.kbDocuments()).data || [];
    if (S.tab !== 'knowledge') return;
    const field = 'width:100%;box-sizing:border-box;margin:4px 0;padding:8px;border-radius:8px;border:1px solid rgba(148,163,184,.35);background:transparent;color:inherit;font:13px Inter,system-ui,sans-serif';
    el.innerHTML = `
      <div class="ops-sug-head"><small>The assistant answers policy questions only from these documents and quotes the source. If nothing matches it says so and points to HR. Adding a document with the same name retires the old version.</small></div>
      <table class="ops-table"><thead><tr><th>Document</th><th>Effective</th><th>Passages</th><th>Added</th><th></th></tr></thead><tbody>
      ${docs.map((d) => `<tr><td>${esc(d.name)}${d.status !== 'active' ? ' <span class="ops-badge">retired</span>' : ''}</td><td>${esc(d.effective)}</td><td>${d.passages}</td>
        <td>${esc(d.added_by)}<small>${esc((d.added_at || '').slice(0, 10))}</small></td>
        <td>${d.status === 'active' ? `<button class="ops-tab" data-kb-retire="${d.id}">Retire</button>` : ''}</td></tr>`).join('')
        || '<tr><td colspan="5"><div class="ops-empty">No documents yet. Paste your HR policy below.</div></td></tr>'}</tbody></table>
      <h4 class="ops-sub">Add a document</h4>
      <input id="kb-name" style="${field}" maxlength="120" placeholder="Name, e.g. Leave policy">
      <input id="kb-eff" style="${field}" type="date" title="Effective from">
      <textarea id="kb-text" style="${field};min-height:140px" placeholder="Paste the policy text (headings with # keep sections apart)"></textarea>
      <button class="ops-tab active" id="kb-add">Add document</button> <small id="kb-msg"></small>
      <h4 class="ops-sub">Draft a letter or email (Y6)</h4>
      <div class="ops-sug-head"><small>Drafted from a fixed template with the employee's details filled in. Nothing is sent or saved: check every [bracketed] field, then copy it into your own mail or document.</small></div>
      <select id="lt-kind" style="${field}" aria-label="Letter type">${LETTER_KINDS.map(([k, label]) => `<option value="${k}">${esc(label)}</option>`).join('')}</select>
      <input id="lt-emp" style="${field}" maxlength="20" placeholder="Employee ID, e.g. EMP012" aria-label="Employee ID">
      <div id="lt-fields"></div>
      <button class="ops-tab active" id="lt-go">Draft</button> <small id="lt-msg"></small>
      <div id="lt-out"></div>`;
    const ltFields = () => {
      const kind = el.querySelector('#lt-kind').value;
      el.querySelector('#lt-fields').innerHTML = (LETTER_FIELDS[kind] || []).map(([k, label, type]) =>
        type === 'decision'
          ? `<select data-lt="${k}" style="${field}" aria-label="${esc(label)}"><option value="">${esc(label)}</option><option value="approved">approved</option><option value="rejected">rejected</option></select>`
          : `<input data-lt="${k}" style="${field}" maxlength="200" placeholder="${esc(label)} (optional)" aria-label="${esc(label)}">`).join('');
    };
    ltFields();
    el.querySelector('#lt-kind').addEventListener('change', ltFields);
    el.querySelector('#lt-go').addEventListener('click', async () => {
      const msg = el.querySelector('#lt-msg'), out = el.querySelector('#lt-out');
      const emp = el.querySelector('#lt-emp').value.trim().toUpperCase();
      if (!emp) { msg.textContent = 'Enter the employee ID.'; return; }
      const fields = {};
      el.querySelectorAll('[data-lt]').forEach((f) => { if (f.value.trim()) fields[f.dataset.lt] = f.value.trim(); });
      msg.textContent = 'Drafting…'; out.innerHTML = '';
      try {
        const d = (await agentApi.draftLetter(el.querySelector('#lt-kind').value, emp, fields)).data || {};
        msg.textContent = d.note || '';
        out.innerHTML = `<h4 class="ops-sub">${esc(d.title || 'Draft')}</h4>
          <textarea id="lt-text" style="${field};min-height:220px">${esc(d.draft || '')}</textarea>
          <button class="ops-tab" id="lt-copy">Copy draft</button>`;
        out.querySelector('#lt-copy').addEventListener('click', async (ev) => {
          const txt = out.querySelector('#lt-text').value;
          try { await navigator.clipboard.writeText(txt); ev.currentTarget.textContent = 'Copied'; }
          catch { out.querySelector('#lt-text').select(); ev.currentTarget.textContent = 'Press Ctrl+C to copy'; }
        });
      } catch (e) { msg.textContent = e.message; }
    });
    el.querySelector('#kb-add').addEventListener('click', async () => {
      const msg = el.querySelector('#kb-msg');
      try {
        await agentApi.kbAdd(el.querySelector('#kb-name').value, el.querySelector('#kb-text').value, el.querySelector('#kb-eff').value || undefined);
        renderKnowledge();
      } catch (e) { msg.textContent = e.message; }
    });
    el.querySelectorAll('[data-kb-retire]').forEach((b) => b.addEventListener('click', async () => {
      await agentApi.kbRetire(b.dataset.kbRetire).catch(() => {});
      renderKnowledge();
    }));
  } catch (e) {
    el.innerHTML = `<div class="ops-empty">Could not load policy documents: ${esc(e.message)}</div>`;
  }
}

// ======================================================================== header, scenarios, notifications
function setLive(ok) {
  const last = S.overview?.last_tick;
  const at = typeof last === 'string' ? last : last?.at || last?.now;
  put('ops-state', ok ? `<span class="ops-live">Agents are running</span>${at ? ` · last check at ${esc(fmtHM(at))}` : ''}` : '<span class="ops-live off">Not connected</span> · trying again');
}

function renderHeader() {
  const o = S.overview || {};
  setLive(true);
  put('ops-facts', [
    o.data_source === 'demo' ? 'Using a made-up organisation' : 'Using your real company data',
    o.mode === 'shadow' ? 'Watching only: nobody is messaged' : 'Messages are delivered in the app',
    o.read_only_verified ? "Agents can't change your app's data" : "Couldn't confirm that app data is read-only",
    o.email_enabled ? 'Email is on' : 'Email is off',
    o.last_error ? `Last problem: ${typeof o.last_error === 'string' ? o.last_error : JSON.stringify(o.last_error)}` : '',
  ].filter(Boolean).map((t) => `<li>${esc(t)}</li>`).join(''));
  const el = put('ops-review', S.l3 && S.unreviewed ? `<button class="ops-btn review" id="ops-review-go">${count(S.unreviewed, 'case needs', 'cases need')} your review</button>` : '');
  el?.querySelector('#ops-review-go')?.addEventListener('click', openDigest);
}

async function refreshReview() {
  if (!S.l3) return;
  try { S.unreviewed = (await agentApi.digest()).data?.unreviewed || 0; } catch { /* keep the last count */ }
  renderHeader();
}

// keep rows open across a refresh
function keepOpen(id, html) {
  const open = [...document.querySelectorAll(`#${id} details[open]`)].map((d) => d.dataset.id);
  const el = put(id, html);
  el?.querySelectorAll('details').forEach((d) => { if (open.includes(d.dataset.id)) d.open = true; });
  return el;
}

function renderScenarios() {
  const q = (document.getElementById('ops-scen-q')?.value || '').trim().toLowerCase(), dis = S.admin ? '' : 'disabled';
  const rows = (S.overview?.scenarios || []).filter((s) => !q || `${s.id} ${s.name} ${agentMeta(owner(s.id)).name}`.toLowerCase().includes(q))
    .sort((a, b) => Boolean(b.custom) - Boolean(a.custom) || Boolean(a.unavailable) - Boolean(b.unavailable) || Number(b.enabled) - Number(a.enabled) || owner(a.id).localeCompare(owner(b.id)));
  const planned = (S.register?.entries || []).filter((e) => !(e.code || []).some((c) => c.in_code) && !e.runs_in && (!q || e.name.toLowerCase().includes(q)));
  const own = Object.fromEntries((S.custom?.scenarios || []).map((s) => [s.id, s]));
  const mine = (c) => `<p><b>${esc(c.look_for)}</b>${c.rule.n !== null && c.rule.n !== undefined ? `, limit ${esc(c.rule.n)}` : ''}</p>
    <p>${esc(c.how_often)}. Tells: ${esc(c.told)}. Offers: ${esc(c.buttons.join(', ') || 'nothing')}. Not again for ${count(c.rule.repeat_days, 'day')}.</p>
    <p class="ops-acts"><button class="ops-btn" data-own="edit" data-id="${esc(c.id)}">Change</button><button class="ops-btn" data-own="versions" data-id="${esc(c.id)}">Version ${esc(c.version)}</button><button class="ops-btn" data-own="retire" data-id="${esc(c.id)}">Retire</button></p>`;
  const note = (s) => (s.unavailable ? " · can't run yet" : s.replaced_by ? ` · covered by “${esc(scName(s.replaced_by))}”` : s.shadow_mode ? ' · watching only' : '');
  const setting = ([k, v]) => `<p>${esc(humanState(k))}: ${v === null || v === undefined ? 'not set' : typeof v === 'object' ? 'learned values in use' : esc(val(v, k))}</p>`;
  const el = keepOpen('ops-scen', rows.map((s) => {
    const i = INFO[s.id] || {};
    return `<details class="ops-fold" data-id="${esc(s.id)}"><summary><span class="g"><b>${esc(s.name)}</b><small>${esc(agentMeta(owner(s.id)).name)} agent${s.custom ? ' · added by an admin' : ''}${note(s)}</small></span>
      <label class="ops-switch" title="Turn this check on or off"><input type="checkbox" data-sc="${esc(s.id)}" data-f="enabled" aria-label="${esc(s.name)} on or off" ${s.enabled && !s.unavailable ? 'checked' : ''} ${s.unavailable ? 'disabled' : dis}><span></span></label>
      <i class="fa-solid fa-chevron-down chev"></i></summary>
      <div class="in flat"><p>${esc(s.description || '')}</p>${s.unavailable ? `<p style="color:var(--warn)">Can't run: ${esc(s.unavailable)}</p>` : ''}
        <p>${count(i.cases_30d || 0, 'case')} in 30 days${i.last_run ? ` · last checked ${esc(when(i.last_run))}` : ''} · code ${esc(s.id)}</p>
        ${s.replaced_by ? `<p>While “${esc(scName(s.replaced_by))}” is on, this check stays quiet, so nobody is told twice.</p>` : ''}${own[s.id] ? mine(own[s.id]) : ''}
        ${s.custom ? '' : `<p class="ops-acts"><label class="ops-switch"><input type="checkbox" data-sc="${esc(s.id)}" data-f="live" aria-label="Send messages for ${esc(s.name)}" ${!s.shadow_mode ? 'checked' : ''} ${dis}><span></span></label> Send messages to people</p>`}
        ${Object.entries(s.settings || {}).map(setting).join('')}</div></details>`;
  }).join('') + (planned.length ? `<details class="ops-fold" data-id="planned"><summary><span class="g"><b>Not checked by the agents</b><small>${count(planned.length, 'item')} on the list that the agents don't run</small></span><i class="fa-solid fa-chevron-down chev"></i></summary>
      <div class="in flat">${planned.map((e) => `<p>${esc(e.name)} <small>${esc(e.status.replace(/`/g, ''))}</small></p>`).join('')}</div></details>` : '') || empty('No scenario matches your search.'));
  el?.querySelectorAll('input[data-sc]').forEach((inp) => inp.addEventListener('change', async () => {
    const patch = inp.dataset.f === 'enabled' ? { enabled: inp.checked } : { shadow_mode: !inp.checked };
    try { await agentApi.updateScenario(inp.dataset.sc, patch); toast('Saved'); await refreshOverview(); renderScenarios(); } catch (e) { inp.checked = !inp.checked; toast(`Couldn't save: ${e.message}`); }
  }));
}

async function loadCustom() {
  try { S.custom = (await agentApi.customScenarios()).data; } catch { /* the list works without it */ }
  try { await refreshOverview(); } catch { /* next round */ }
  renderScenarios();
}

async function ownScenario(btn) {
  const s = (S.custom?.scenarios || []).find((x) => x.id === btn.dataset.id);
  if (!s) return;
  if (btn.dataset.own === 'versions') { openVersions(s, S.custom); return; }
  if (btn.dataset.own === 'edit') { if (await openBuilder(S.custom, s)) await loadCustom(); return; }
  if (!window.confirm(`Retire “${s.name}”? It stops for good. Its history stays.`)) return;
  try { await agentApi.scenarioState(s.id, 'retired'); toast('Retired'); } catch (e) { toast(`Couldn't save: ${e.message}`); }
  await loadCustom();
}

const SENT = { sent: ['good', 'Sent'], suppressed: ['', 'Not sent'], failed: ['bad', 'Failed'], queued: ['open', 'Sending'], batching: ['open', 'Sending soon'], held: ['open', 'In daily summary'], digested: ['', 'In daily summary'], batched: ['good', 'Sent'] };
const sentBadge = (n) => badge(...(SENT[n.status] || ['', humanState(n.status)]));

async function refreshNotifications() {
  try {
    const rows = (await agentApi.notifications()).data || [];
    const el = keepOpen('ops-notifs', rows.map((n) => `<details class="ops-fold" data-id="${n.id}"><summary><span class="g"><b>${esc(plain(n.title))}</b><small>To ${esc(n.recipient_name || n.recipient_id)} · ${esc(when(n.created_at))}</small></span>${sentBadge(n)}<i class="fa-solid fa-chevron-down chev"></i></summary>
        <div class="in flat"><p>${esc(plain(n.body))}</p>${S.overview?.email_enabled ? `<button class="ops-btn" data-preview="${n.id}">See the email</button>` : ''}</div></details>`).join('') || empty('No messages sent yet.'));
    el?.querySelectorAll('[data-preview]').forEach((b) => b.addEventListener('click', () => previewEmail(b.dataset.preview)));
  } catch { /* keep previous */ }
}

// ======================================================================== drawer: one case, or the daily summary
function drawer(head, sub) {
  closeDrawer();
  const bg = document.createElement('div'), dr = document.createElement('aside');
  bg.className = 'ops-drawer-bg'; dr.className = 'ops-drawer';
  dr.setAttribute('role', 'dialog'); dr.setAttribute('aria-label', head);
  dr.innerHTML = `<header><div><h3>${esc(head)}</h3><p>${esc(sub)}</p></div><button class="ops-x" aria-label="Close"><i class="fa-solid fa-xmark"></i></button></header><div class="body">${empty('Loading…')}</div>`;
  document.body.append(bg, dr);
  requestAnimationFrame(() => { bg.classList.add('in'); dr.classList.add('in'); });
  bg.addEventListener('click', closeDrawer);
  dr.querySelector('.ops-x').addEventListener('click', closeDrawer);
  dr.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeDrawer(); });
  dr.querySelector('.ops-x').focus();
  return dr;
}

function closeDrawer() {
  document.querySelectorAll('.ops-drawer,.ops-drawer-bg').forEach((n) => {
    n.classList.remove('in');
    n.querySelector('#ops-digest')?.removeAttribute('id');
    setTimeout(() => n.remove(), 250);
  });
}

function openDigest() {
  document.getElementById('ops-menu')?.removeAttribute('open');
  drawer('Daily summary', 'Cases for administrators to review and assign').querySelector('.body').id = 'ops-digest';
  renderDigest();
}

async function openWorkflow(id) {
  if (!id) return;
  const dr = drawer('Case', ''), body = dr.querySelector('.body');
  try {
    const { data } = await agentApi.workflow(id);
    const wf = data.workflow, [tone, word] = status(wf);
    learnNames({ workflows: [wf], messages: data.messages });
    dr.querySelector('h3').textContent = title(wf);
    dr.querySelector('header p').textContent = didWhat(wf);
    body.innerHTML = `<p style="margin:0 0 4px">${badge(tone, word)} <small>${esc(when(wf.created_at))} · code ${esc(wf.scenario_id)}${wf.drill ? ' · practice case' : ''}</small></p>
      <h4 class="ops-sub">How the agents handled it</h4><div class="ops-chat">${talkOf(data)}</div>
      <h4 class="ops-sub">Who was told</h4>${data.notifications.map((n) => `<div class="ops-row"><span class="g"><b>${esc(n.recipient_name || n.recipient_id)}</b><small>${esc(plain(n.body || n.title))}</small></span>${n.acked_at ? badge('good', 'Seen') : sentBadge(n)}</div>`).join('') || empty('Nobody was told about this one.')}
      ${S.l3 && wf.status === 'open' ? `<h4 class="ops-sub">Close as an exception</h4><div class="ops-excuse"><input id="ops-excuse-code" placeholder="Short reason, like client visit" aria-label="Reason" maxlength="40" autocomplete="off"><button class="ops-btn" id="ops-excuse-go">Close case</button></div>` : ''}`;
    body.querySelector('#ops-excuse-go')?.addEventListener('click', async () => {
      const code = body.querySelector('#ops-excuse-code').value.trim().replace(/\s+/g, '_');
      if (!code) { toast('Enter a short reason first'); return; }
      try { await agentApi.excuse(id, code); toast('Case closed'); openWorkflow(id); refreshWorkflows(); } catch (e) { toast(`Couldn't close it: ${e.message}`); }
    });
  } catch (e) { body.innerHTML = empty(`Couldn't load this case: ${e.message}`); }
}

// ======================================================================== L4 read-only view
async function renderTrendsView(root) {
  root.innerHTML = `<div class="page-body page-fade-in"><div class="ops"><div class="ops-top"><div class="ops-title">
    <div class="ops-logo"><i class="fa-solid fa-chart-line"></i></div><div><h2>VTAB Agents · Trends</h2>
    <p>Read-only exceptions and trends across teams · no individual cases, no controls</p></div></div></div>
    <div id="ops-trends"><div class="ops-empty" style="padding:60px">Loading…</div></div></div></div>`;
  const el = root.querySelector('#ops-trends');
  try {
    const { weekly: w = {}, health: h = {} } = (await agentApi.trends()).data || {};
    const cur = w.this_week || {}, prev = w.last_week || {}, ch = h.chains || {}, ts = h.timesheets || {};
    const k = (v, label, color) => `<div class="ops-kpi" style="--k:${color}"><b>${v ?? '—'}</b><span>${label}</span></div>`;
    const rows = Object.entries(cur.by_scenario || {}).sort((a, b) => b[1] - a[1]);
    const outcomes = Object.entries(w.outcomes || {});
    el.innerHTML = `
      <div class="ops-kpis">${[
        k(cur.cases, 'Cases this week', '#818cf8'), k(prev.cases, 'Cases last week', '#60a5fa'),
        k(cur.escalations, 'Escalations this week', '#f87171'), k(w.people_with_late_pattern, 'People with a late pattern', '#fbbf24'),
        k(ch.resolvable_pct !== undefined && ch.resolvable_pct !== null ? `${ch.resolvable_pct}%` : '—', 'Reachable manager', '#34d399'),
        k(ts.on_time_pct !== undefined && ts.on_time_pct !== null ? `${ts.on_time_pct}%` : '—', 'Timesheets on time', '#22d3ee')].join('')}</div>
      <div class="ops-two">
        <div class="ops-panel"><div class="ops-ph"><h3>Cases by scenario (7 days)</h3></div><div class="ops-scroll">
          <table class="ops-table"><thead><tr><th>Scenario</th><th>This week</th><th>Last week</th></tr></thead><tbody>
          ${rows.map(([sid, n]) => `<tr><td><span class="ops-sid">${esc(sid)}</span></td><td><b>${n}</b></td><td>${(prev.by_scenario || {})[sid] || 0}</td></tr>`).join('') || '<tr><td colspan="3"><div class="ops-empty">No cases this week.</div></td></tr>'}
          </tbody></table></div></div>
        <div class="ops-panel"><div class="ops-ph"><h3>Outcomes (4 weeks)</h3><small>from agents.workflow_outcomes</small></div><div class="ops-scroll">
          <table class="ops-table"><thead><tr><th>Scenario</th><th>Cases</th><th>Resolved w/o escalation</th><th>Median min</th><th>Recurred</th></tr></thead><tbody>
          ${outcomes.map(([sid, m]) => `<tr><td><span class="ops-sid">${esc(sid)}</span></td><td>${m.cases}</td><td>${m.resolved_without_escalation_pct ?? '—'}%</td>
            <td>${m.median_minutes ?? '—'}</td><td>${m.recurrence_pct ?? '—'}${m.recurrence_pct !== null && m.recurrence_pct !== undefined ? '%' : ''}</td></tr>`).join('') || '<tr><td colspan="5"><div class="ops-empty">No outcome history yet.</div></td></tr>'}
          </tbody></table></div></div>
      </div>`;
  } catch (e) {
    el.innerHTML = offline(e);
  }
}

// ======================================================================== modals
function modal(title, html) {
  const m = document.createElement('div');
  m.className = 'ops-modal';
  m.innerHTML = `<div class="card" role="dialog" aria-modal="true"><header><h3>${title}</h3><button class="ops-x" aria-label="Close"><i class="fa-solid fa-xmark"></i></button></header><div class="c">${html}</div></div>`;
  const close = () => m.remove();
  m.addEventListener('click', (e) => { if (e.target === m) close(); });
  m.querySelector('.ops-x').addEventListener('click', close);
  document.body.appendChild(m);
  return m;
}

async function previewEmail(id) {
  const m = modal('<i class="fa-solid fa-envelope"></i> Email preview', '<div class="ops-empty">Loading…</div>');
  const c = m.querySelector('.c');
  c.style.padding = '0';
  try {
    const html = await agentApi.emailPreview(id);
    const frame = document.createElement('iframe');
    frame.setAttribute('sandbox', '');
    frame.srcdoc = html;
    c.innerHTML = '';
    c.appendChild(frame);
  } catch (e) {
    c.innerHTML = `<div class="ops-empty">${esc(e.message)}</div>`;
  }
}

function openDrill() {
  const m = modal('<i class="fa-solid fa-flask"></i> Run a practice case', `
    <p style="color:var(--muted);line-height:1.6;margin:0">Walks the full missing-check-in ladder — reminder, team-lead escalation, admin escalation — in about three minutes.
    <b>Every message goes only to you</b> (popup${S.overview?.email_enabled ? ' and email' : ''}); no employee or manager is contacted and no HR data is touched.</p>
    <label style="display:block;margin-top:16px;font-size:12px;color:var(--muted)">Employee to simulate (optional)</label>
    <input id="ops-drill-emp" placeholder="e.g. EMP015" autocomplete="off">
    <button class="ops-btn primary" id="ops-drill-go"><i class="fa-solid fa-play"></i> Start</button>`);
  m.querySelector('#ops-drill-go').addEventListener('click', async () => {
    try {
      const r = await agentApi.drill(m.querySelector('#ops-drill-emp').value.trim());
      m.remove();
      toast('Practice case started. Watch the conversation.');
      setTimeout(() => openWorkflow(r.data.workflow_id), 1200);
    } catch (e) { toast(`Couldn't start it: ${e.message}`); }
  });
}

function toast(text) {
  const t = document.createElement('div');
  t.className = 'ops-toast';
  t.textContent = text;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2600);
}

// ======================================================================== lifecycle
function stop() {
  S.timers.forEach(clearInterval);
  S.timers = [];
  closeDrawer();
}

async function refreshOverview() {
  S.overview = (await agentApi.overview()).data;
  S.pending = S.overview?.pending_suggestions || 0;
  INFO = scenarioInfo();
}

// Owner agent, last run and 30-day case count of every check.
async function refreshRegister() {
  try { S.register = (await agentApi.register()).data; INFO = scenarioInfo(); } catch { /* the page works without it */ }
}

async function pollFeed() {
  try {
    const { messages = [], steps = [], agents = [] } = (await agentApi.feed(S.msgSince, S.stepSince)).data || {};
    if (messages.length) S.msgSince = messages[messages.length - 1].id;
    if (steps.length) S.stepSince = steps[steps.length - 1].id;
    S.messages = [...S.messages, ...messages].slice(-600);
    learnNames({ messages });
    S.live = Object.fromEntries(agents.map((a) => [a.key, a]));
    setLive(true);
    if (S.convo && messages.some((m) => m.workflow_id === S.convo.id)) S.convo.stale = true;
    if (steps.length) await refreshWorkflows();
    else { renderAgents(); if (messages.length) renderThreads(); }
  } catch { setLive(false); }
}

export const renderAgentOpsPage = async () => {
  stop();
  injectStyles();
  const root = document.getElementById('app-content');
  const hashQ = new URLSearchParams(String(window.location.hash).split('?')[1] || '');
  const wantAlerts = hashQ.get('tab') === 'alerts';
  const canSeeFullOps = Boolean(canViewApplication('admin_dashboard') || isL2OrL3User() || isTeamLeadUser());

  // Non-admin users: ONLY show their own personal Agent Alerts & Notifications (never full VTAB Agents console)
  if (!canSeeFullOps) {
    root.innerHTML = `<div class="page-body page-fade-in" id="ops-alerts-standalone"></div>`;
    await renderAgentAlertsView(document.getElementById('ops-alerts-standalone'), { standalone: true, toast });
    refreshAgentAlertBadge().catch(() => {});
    return;
  }

  S.admin = isAdminUser();
  Object.assign(S, { msgSince: 0, stepSince: 0, messages: [], workflows: [], sig: {}, convo: null, thread: '', agent: '', allRows: false, more: false, playbookPending: 0 });
  root.innerHTML = `<div class="page-body page-fade-in"><div class="ops">${empty('Connecting to the agents…')}</div></div>`;
  try { await refreshOverview(); } catch (e) {
    if (wantAlerts) {
      root.innerHTML = `<div class="page-body page-fade-in" id="ops-alerts-standalone"></div>`;
      await renderAgentAlertsView(document.getElementById('ops-alerts-standalone'), { standalone: true, toast });
      return;
    }
    root.innerHTML = `<div class="page-body page-fade-in">${offline(e)}</div>`;
    return;
  }
  if (!onRoute()) return;
  const u = S.overview?.user || {};
  if (u.is_admin || u.level === 'L5') S.admin = true;
  // L4 = cross-team viewer: trends only - never the live room, never a reviewer
  if (u.level === 'L4' && !u.is_admin) {
    if (wantAlerts) {
      root.innerHTML = `<div class="page-body page-fade-in" id="ops-alerts-standalone"></div>`;
      await renderAgentAlertsView(document.getElementById('ops-alerts-standalone'), { standalone: true, toast });
      return;
    }
    await renderTrendsView(root);
    return;
  }
  S.l3 = Boolean((u.is_admin || u.level === 'L5') && u.level !== 'L4');  // admins and super admins
  S.hr = Boolean(u.level !== 'L4' && (u.is_admin || ['L2', 'L3', 'L5'].includes(u.level)));
  if (S.tab === 'knowledge' && !S.hr) S.tab = 'learning';
  await refreshRegister();
  if (!onRoute()) return;

  const switcherHTML = `
    <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px; margin-bottom:16px;">
      <div class="aa-tabs" role="tablist" aria-label="VTAB Agents view">
        <button type="button" role="tab" aria-selected="${wantAlerts}" class="aa-tab ${wantAlerts ? 'active' : ''}" id="ops-mode-alerts">
          <i class="fa-solid fa-bell"></i><span>Alerts &amp; Notifications</span>
        </button>
        <button type="button" role="tab" aria-selected="${!wantAlerts}" class="aa-tab ${!wantAlerts ? 'active' : ''}" id="ops-mode-ops">
          <i class="fa-solid fa-tower-broadcast"></i><span>Operations &amp; Logs</span>
        </button>
      </div>
    </div>
  `;

  root.innerHTML = `
    <div class="page-body page-fade-in">
      ${switcherHTML}
      <div id="ops-alerts-panel" style="display:${wantAlerts ? 'block' : 'none'};"></div>
      <div id="ops-main-panel" style="display:${wantAlerts ? 'none' : 'block'};">${shell()}</div>
    </div>
  `;

  const alertsPanel = document.getElementById('ops-alerts-panel');
  const mainPanel = document.getElementById('ops-main-panel');
  const btnAlerts = document.getElementById('ops-mode-alerts');
  const btnOps = document.getElementById('ops-mode-ops');
  let alertsLoaded = false;

  const setMode = async (mode) => {
    const showAlerts = mode === 'alerts';
    if (alertsPanel) alertsPanel.style.display = showAlerts ? 'block' : 'none';
    if (mainPanel) mainPanel.style.display = showAlerts ? 'none' : 'block';
    btnAlerts?.classList.toggle('active', showAlerts);
    btnAlerts?.setAttribute('aria-selected', showAlerts ? 'true' : 'false');
    btnOps?.classList.toggle('active', !showAlerts);
    btnOps?.setAttribute('aria-selected', !showAlerts ? 'true' : 'false');
    if (showAlerts && !alertsLoaded && alertsPanel) {
      alertsLoaded = true;
      await renderAgentAlertsView(alertsPanel, { standalone: true, toast });
    }
  };
  btnAlerts?.addEventListener('click', () => setMode('alerts'));
  btnOps?.addEventListener('click', () => setMode('ops'));
  if (wantAlerts) {
    alertsLoaded = true;
    await renderAgentAlertsView(alertsPanel, { standalone: true, toast });
  }

  root.querySelectorAll('[data-tab]').forEach((b) => b.addEventListener('click', () => { S.tab = b.dataset.tab; renderTab(); }));
  root.querySelectorAll('[data-filter]').forEach((b) => b.addEventListener('click', () => { S.filter = b.dataset.filter; S.allRows = false; renderDone(); }));
  root.querySelector('#ops-scen-q').addEventListener('input', renderScenarios);
  root.querySelector('#ops-scen').addEventListener('click', (e) => { const b = e.target.closest('[data-own]'); if (b) ownScenario(b); });
  root.querySelector('#ops-add')?.addEventListener('click', async () => {
    if (!S.custom) await loadCustom();
    if (!S.custom || S.custom.off) { toast(S.custom?.off || "Couldn't load the form. Please try again."); return; }
    if (await openBuilder(S.custom)) await loadCustom();
  });
  root.querySelector('#ops-digest-open')?.addEventListener('click', openDigest);
  root.querySelector('#ops-drill')?.addEventListener('click', () => { document.getElementById('ops-menu').open = false; openDrill(); });
  root.querySelector('#ops-tick')?.addEventListener('click', async () => {
    document.getElementById('ops-menu').open = false;
    toast('Checking everything…');
    try { await agentApi.tick(); toast('All checks done'); } catch (e) { toast(`Couldn't finish: ${e.message}`); }
  });

  mountPrompt(document.getElementById('ops-prompt'), { onDone: () => { renderApprovals(); if (S.filter === 'changes') renderDone(); } });
  renderHeader(); renderScenarios(); renderExperience(); renderTab(); renderApprovals(); refreshReview();
  await pollFeed();
  await refreshWorkflows();
  if (!onRoute()) return;

  const q = new URLSearchParams(String(window.location.hash).split('?')[1] || '');
  if (q.get('tab') === 'digest' && S.l3) openDigest();  // the popup links here
  if (q.get('case')) openWorkflow(q.get('case'));  // a link to one case

  const guard = (fn) => () => { if (!onRoute()) { stop(); return; } fn(); };
  S.timers.push(setInterval(guard(pollFeed), FEED_MS));
  S.timers.push(setInterval(guard(async () => {
    try { await refreshOverview(); } catch { setLive(false); return; }
    renderHeader(); renderScenarios(); renderApprovals(); if (S.tab === 'messages') refreshNotifications(); refreshWorkflows();
  }), OVERVIEW_MS));
  S.timers.push(setInterval(guard(refreshReview), 60000));
};
