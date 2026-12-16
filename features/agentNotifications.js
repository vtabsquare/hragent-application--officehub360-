// agentNotifications.js - messages from the VTAB Agents, shown by features/agentAssistant.js.
// Real-time via the socket server ("agent:notification", routed to the user's room),
// plus unread catch-up on login and a slow polling fallback.
// This file decides what each message offers; every choice only tells the agents what happened.
// The agents then re-check the data themselves, and nothing in the app is changed from here.
import { state } from '../state.js';
import { agentApi } from './agentApi.js';
import { present, withdraw } from './agentAssistant.js';
import { guideFor, onPage } from './agentGuides.js';
import { planSteps } from './agentSpots.js';
import { plain } from './agentTalk.js';
import { actionsForNotification } from './assistant/alertActions.js';
import { fetchAttendanceStatus, isCheckedIn } from './attendanceRenderer.js';

const POLL_MS = 60000;
const SNOOZE_MS = 60 * 60000;
const CHECK_MS = 85000;       // the agents look again within one round (30 s) of "I fixed it"
const FOOT = 'Nothing is changed until you confirm it.';

let started = false;
let myId = '';
let pollTimer = null;
const settled = new Set();    // handled in this session
const critical = new Set();   // critical alerts on screen: gone as soon as someone solved them
const askedCases = new Set(); // cases already shown as a question

const firstName = () => String((state.user || window.state?.user || {}).name || '').trim().split(/\s+/)[0] || '';
const timeAgo = (iso) => {
  const t = new Date(iso).getTime();
  if (!t) return '';
  const s = Math.max(0, Math.round((Date.now() - t) / 1000));
  if (s < 45) return 'Just now';
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`;
  const d = new Date(t);
  return d.toDateString() === new Date().toDateString() ? `Today, ${d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}` : d.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
};

// "Later" is remembered in this browser only.
const snoozeKey = (key) => `aa_later_${myId}_${key}`;
const snooze = (key, ms = SNOOZE_MS) => { try { localStorage.setItem(snoozeKey(key), String(Date.now() + ms)); } catch { settled.add(key); } };
const snoozed = (key) => { try { return Date.now() < Number(localStorage.getItem(snoozeKey(key)) || 0); } catch { return false; } };

const SUBS = { // the agents' own buttons, in the person's words
  fixed_it: ['fa-circle-check', 'I’ve already fixed it', 'I’ll check it right now'],
  approved_overtime: ['fa-user-clock', 'It’s correct, it was approved overtime', 'I’ll note that and close it'],
  not_applicable: ['fa-hand', 'This doesn’t apply to me', 'I’ll close this one'],
  later: ['fa-bell', 'Remind me later', 'I’ll come back to it'],
};
const THANKS = {
  approved_overtime: ['Understood', 'I’ve noted it as approved extra time and closed this.'],
  not_applicable: ['No problem', 'I’ve closed this one.'],
  later: ['Of course', 'I’ll remind you later.'],
};

function headline(g, title, item) {
  if (g.code !== 'H13' || !g.mine) return title;
  const n = String((item.facts || []).find((f) => f.label === 'Days')?.value || '').split('; ').filter(Boolean).length;
  return n > 1 ? `You logged more hours than your shift on ${n} days` : 'You logged more hours than your shift';
}

function base(item, key) {
  const g = guideFor(item);
  const drill = /^\[Drill\]/.test(item.title || '');
  const title = headline(g, plain(String(item.title || '').replace(/^\[Drill\]\s*/, '')), item);
  const body = g.code === 'H13' && g.mine ? 'A timer may have kept running, or the time went on the wrong day.' : plain(item.body);
  return { ...g, key, person: firstName(), title, body, facts: item.facts || [], when: timeAgo(item.created_at), drill, hint: item.assist?.hint || '', draft: item.draft || '',
    foot: FOOT, plan: g.route && g.steps.length ? () => planSteps(item, g) : null };
}

const goOption = (v, before) => ({ main: true, icon: 'fa-location-arrow', label: `Take me to ${v.place}`, sub: v.steps.length ? 'I’ll come along and show you what to do' : '',
  run: async (ui) => { await before?.(); ui.guide(); } });

function alertView(n) {
  const key = `n${n.id}`;
  const v = base(n, key);
  const assist = n.assist && n.assist.open ? n.assist : null; // a case the agent keeps following up
  const send = (action) => agentApi.feedback(n.id, action);
  const read = () => { settled.add(key); if (!n.live) agentApi.markRead(n.id).catch(() => {}); };
  const options = actionsForNotification(n);
  const checkable = !!n.workflow_id && !n.live && !v.drill && !/^WF-(EOD01|ANL02|ANL03|LRN01|LRN02|DIG01|P14|C5|K13|K14|E5|I4)-/.test(n.workflow_id);
  if (options.some((o) => o.own)) critical.add(key);
  if (v.route && !onPage(v.route) && !options.some((o) => o.main)) options.push(goOption(v, () => { if (assist) send('used_assist').catch(() => {}); }));
  else if (v.route && !onPage(v.route)) options.push({ ...goOption(v, () => { if (assist) send('used_assist').catch(() => {}); }), main: false });
  else if (v.route && v.steps.length) options.push({ ...goOption(v), main: !options.some((o) => o.main), label: 'Show me what to do' });
  if (assist) {
    (assist.buttons || []).forEach((b) => {
      const [icon, label, sub] = SUBS[b.action] || ['fa-check', b.label, ''];
      options.push({ icon, label, sub, run: async (ui) => {
        if (b.action === 'fixed_it') { settled.add(key); ui.check(); return; }
        await send(b.action);
        settled.add(key);
        await ui.say(...(THANKS[b.action] || ['Thanks', 'I’ve noted that.']));
      } });
    });
  } else {
    if (checkable) options.push({ icon: 'fa-circle-check', label: 'I’ve already fixed it', sub: 'I’ll check the data myself', run: async (ui) => { settled.add(key); ui.check(); } });
    options.push({ icon: 'fa-check', label: n.severity === 'success' ? 'Great, thanks' : 'Got it, I’ll take care of it', run: async (ui) => { if (!n.live) await agentApi.ack(n.id); settled.add(key); await ui.say('Thanks', 'I’ve noted that you’ve seen this.', { hold: 1500 }); } });
    options.push({ icon: 'fa-bell', label: 'Remind me in an hour', run: async (ui) => { snooze(key); ui.close(); } });
  }
  return { ...v, options, rank: n.severity === 'critical' ? 0 : n.severity === 'warning' ? 1 : 2, canCheck: !!assist || checkable,
    onOpen: () => { if (assist) send('opened').catch(() => {}); },
    onSnooze: () => snooze(key), onDismiss: read,
    onDone: async () => { settled.add(key); if (!n.live) await agentApi.ack(n.id).catch(() => {}); },
    // "I fixed it" is never taken on trust: the agent looks at the data again and closes the case only if it is gone
    check: async (going) => {
      settled.add(key);
      if (!assist) { // any other alert: the agent re-runs its own detection for this case, a few times while data settles
        for (const end = Date.now() + CHECK_MS; going();) {
          const r = (await agentApi.recheck(n.id)).data?.result;
          if (r === 'gone') return true;
          if (r === 'unknown') { if (!n.live) await agentApi.ack(n.id).catch(() => {}); return 'unknown'; }
          if (r === 'watching') break; // followed by the learning loop: wait for it below
          if (Date.now() + 8000 >= end) return false;
          await new Promise((res) => setTimeout(res, 8000));
        }
        if (!going()) return false;
      } else await send('fixed_it');
      for (const end = Date.now() + CHECK_MS; Date.now() < end && going();) {
        await new Promise((r) => setTimeout(r, 5000));
        const row = ((await agentApi.myNotifications().catch(() => ({}))).data || []).find((r) => r.id === n.id);
        if (row && row.assist && !row.assist.open) return true;
      }
      return false;
    } };
}

function questionView(q) {
  const key = `q${q.workflow_id}`;
  const v = base({ ...q, audience: 'employee' }, key);
  const options = v.route && !onPage(v.route) ? [{ ...goOption(v, () => snooze(key)), main: false, label: `Show me ${v.place} first`, sub: 'I’ll ask again in an hour' }] : [];
  return { ...v, title: v.title.replace(/ - what is holding them up\?$/, ''), body: '', options, rank: 1, foot: '',
    ask: { choices: q.choices || [], colleagues: q.colleagues, send: async (choice, note, about) => { await agentApi.answerQuestion(q.workflow_id, choice, note, about || undefined); settled.add(key); } },
    onSnooze: () => snooze(key), onDismiss: () => snooze(key) };
}

export function showAgentNotification(n) {
  if (!n || !n.id) return;
  const key = `n${n.id}`;
  if (settled.has(key) || snoozed(key)) return;
  if (askedCases.has(n.workflow_id) && n.audience === 'employee') return; // already there as a question
  // If an old ATT-01 alert about the signed-in user arrives after they already checked in, retire it silently
  const aboutMe = !n.audience || n.audience === 'employee' || String(n.body || '').toUpperCase().includes(`(${myId})`);
  const isAtt01 = /^WF-ATT01-/i.test(String(n.workflow_id || '')) && aboutMe;
  // ...and a "still checked in" alert about them that arrives after they checked out (asked of the server,
  // because the page's own flag is not set yet while it loads)
  const isAtt02 = /^WF-ATT02-/i.test(String(n.workflow_id || '')) && (!n.audience || n.audience === 'employee');
  if (isAtt02) {
    fetchAttendanceStatus(myId).then((s) => {
      if (s && !s.is_active_session) { settled.add(key); agentApi.markRead(n.id).catch(() => {}); withdraw(key); }
      else present(alertView(n));
    }).catch(() => present(alertView(n)));
    return;
  }
  if (isAtt01 && isCheckedIn()) {
    settled.add(key);
    agentApi.markRead(n.id).catch(() => {});
    return;
  }
  present(alertView(n));
}

async function catchUp() {
  try {
    ((await agentApi.myQuestions()).data || []).forEach((q) => {
      askedCases.add(q.workflow_id);
      const key = `q${q.workflow_id}`;
      if (!settled.has(key) && !snoozed(key)) present(questionView(q));
    });
  } catch { /* no questions available */ }
  try {
    const rows = (await agentApi.myNotifications(true)).data || [];
    rows.filter((n) => n.assist && !n.assist.open).forEach((n) => withdraw(`n${n.id}`)); // solved in the meantime
    const unread = new Set(rows.map((n) => `n${n.id}`));
    [...critical].filter((key) => !unread.has(key)).forEach((key) => { critical.delete(key); withdraw(key); });
    rows.filter((n) => !(n.assist && !n.assist.open)).forEach(showAgentNotification);
  } catch { /* agent service unavailable: stay silent, the app is unaffected */ }
}

export function initAgentNotifications(socket, employeeId) {
  myId = String(employeeId || '').trim().toUpperCase();
  if (started || !myId) return;
  started = true;
  if (socket && typeof socket.on === 'function') {
    socket.on('agent:notification', (msg) => {
      const rid = String(msg?.recipient_id || '').toUpperCase();
      if (rid && rid !== myId) return;
      const n = msg?.notification || msg;
      if (n.audience === 'employee' || n.live) showAgentNotification(n);
      else catchUp(); // its buttons are worked out from the data as it is now
    });
  }
  setTimeout(catchUp, 2500);
  pollTimer = setInterval(catchUp, POLL_MS);
}

export function stopAgentNotifications() {
  if (pollTimer) clearInterval(pollTimer);
  pollTimer = null;
  started = false;
}
