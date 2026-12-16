// agentTalk.js - puts the agents' saved messages into plain words for the VTAB Agents page.
// Input: the real message log (who asked whom, the request, the reply). Output: chat lines
// {from, to, text, at}. Senders are never changed and no line is added without a saved message,
// finding or step behind it. Look-ups that only fetch a name or a list of people are left out.

const NAMES = {};
const HIDDEN = new Set(['get_profile', 'names', 'directory', 'correlate', 'status', 'thresholds']);

const n = (v) => (Array.isArray(v) ? v.length : 0);
const one = (c, a, b = `${a}s`) => `${c} ${c === 1 ? a : b}`;
const list = (xs) => { const a = [...new Set(xs.filter(Boolean))]; return a.length > 3 ? `${a.slice(0, 2).join(', ')} and ${a.length - 2} others` : a.length > 1 ? `${a.slice(0, -1).join(', ')} and ${a[a.length - 1]}` : a[0] || ''; };
const person = (id) => NAMES[id] || id || 'this person';
const people = (xs) => list((xs || []).map((p) => (typeof p === 'string' ? person(p) : p.name || person(p.employee_id))));
const time = (v) => { const s = String(v || ''); if (/^\d\d:\d\d/.test(s)) return s.slice(0, 5); const d = new Date(v); return Number.isNaN(d.getTime()) ? s : d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); };
const local = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
let SAID = new Date();  // when the message being worded was sent: "today" means that day
const day = (v) => {
  const s = String(v || '').slice(0, 10), d = new Date(`${s}T00:00:00`), t = new Date(SAID);
  if (Number.isNaN(d.getTime())) return 'that day';
  if (s === local(t)) return 'today';
  t.setDate(t.getDate() + 1);
  return s === local(t) ? 'tomorrow' : `on ${d.toLocaleDateString([], { day: 'numeric', month: 'short' })}`;
};
const found = (r, none, some) => (n(r) ? some(n(r), r) : none);
const sentence = (s) => (/[.!?]$/.test(s) ? s : `${s}.`);
const lower = (s) => (/^[A-Z][a-z]/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s);

/** "4 account(s) have" -> "4 accounts have", "1 task(s) have" -> "1 task has". */
export function plain(text) {
  return String(text ?? '').replace(/\b(\d+)([^.;:\d]*?)\(s\)( (?:have|are)\b)?/g, (_, c, mid, verb) => {
    const single = c === '1';
    return `${c}${mid}${single ? '' : /person$/.test(mid) ? '' : 's'}${verb ? (single ? { ' have': ' has', ' are': ' is' }[verb] : verb) : ''}`
      .replace(/(\d+)( person)$/, (m, k) => (k === '1' ? m : `${k} people`));
  }).replace(/\(s\)/g, 's');
}

export function learnNames({ workflows = [], messages = [] }) {
  const add = (p) => { if (p && p.employee_id && p.name && !p.asset_id) NAMES[p.employee_id] = p.name; };
  workflows.forEach((w) => { const c = w.context || {}; if (w.employee_id && c.employee_name) NAMES[w.employee_id] = c.employee_name; });
  messages.forEach((m) => {
    const r = m.reply;
    if (m.capability === 'get_profile') add(r);
    if (m.capability === 'names' && r && typeof r === 'object') Object.entries(r).forEach(([k, v]) => { if (typeof v === 'string') NAMES[k] = v; });
    (m.payload?.recipients || []).forEach(add);
    [...(r?.first_line || []), ...(r?.admins || []), ...(['admins', 'hr_admins', 'directory'].includes(m.capability) && Array.isArray(r) ? r : [])].forEach(add);
  });
}

// What was found, in one sentence. Most checks write their own title; the first ones keep only the facts.
const FINDINGS = {
  'ATT-01': (c) => `${c.employee_name} hasn't checked in yet`,
  'ATT-02': (c) => `${c.employee_name} is still checked in after the shift ended`,
  'ATT-03': (c) => `${c.employee_name} was late on ${one(c.count, 'day')} in the last ${c.window_days} days`,
  'PRM-01': (c) => `${c.employee_name} hasn't come back from a permission`,
  'LEV-01': (c) => `${c.employee_name}'s leave starts soon and isn't decided`,
  'LEV-04': (c) => `${c.employee_name} had ${one(c.count, 'leave request')} rejected this quarter`,
  'PRJ-01': (c) => `${c.project_name} has ${one(c.overdue, 'overdue task')} and may finish late`,
  'PRJ-02': (c) => `${c.employee_name} holds ${c.held} of ${c.open_tasks} open tasks in ${c.project_name}`,
  'ASSET-01': (c) => `${c.name} is still assigned to ${c.assigned_to}, who has left`,
  'EOD-01': () => 'End-of-day summary for administrators',
  'DIG-01': () => 'Daily summary for administrators',
  'LRN-01': () => 'Studied past cases to learn from them',
};
export function finding(wf, scenarioName = '') {
  const c = wf.context || {};
  if (c.title) return plain(c.title);
  if (FINDINGS[wf.scenario_id] && (c.employee_name || c.project_name)) return FINDINGS[wf.scenario_id](c);
  return c.employee_name ? `${scenarioName}: ${c.employee_name}` : scenarioName;
}

// Question and answer per request. Anything not listed falls back to the capability's own description.
const TALK = {
  get_leave_on: [(p) => `is ${person(p.employee_id)} on leave ${day(p.day)}?`, (r) => (!r || r.state === 'none' ? 'No, there is no leave for that day.'
    : r.state === 'approved' ? `Yes, on approved ${r.leave_type || 'leave'}${r.half_day ? ' for half the day' : ''}.` : `There is a ${r.leave_type || 'leave'} request, but it isn't approved yet.`)],
  on_leave: [(p) => `who is on leave ${day(p.day)}?`, (r) => found(r, 'Nobody is on leave.', (c, x) => `${people(x)} ${c === 1 ? 'is' : 'are'} on leave.`)],
  get_permission_window: [(p) => `does ${person(p.employee_id)} have permission to be away ${day(p.day)}?`, (r) => (r?.covering ? `Yes, from ${time(r.start_time)} to ${time(r.end_time)}.` : 'No, there is no permission for that time.')],
  get_today_status: [(p) => `has ${person(p.employee_id)} checked in?`, (r) => (!r?.checked_in ? 'No, not yet.' : `Yes, at ${time(r.checkin_at)}${r.active === false ? ', and has checked out since' : ''}.`)],
  expected_window: [(p) => `when should ${person(p.employee_id)} start work ${day(p.day)}?`, (r) => (r?.holiday ? `It's a holiday: ${r.holiday}.` : r?.working_day === false ? "It isn't a working day for them."
    : `At ${time(r?.shift_start)}${r?.grace_minutes ? `, with ${r.grace_minutes} minutes of grace` : ''}.`)],
  scan_missing_checkins: [() => "is there anyone who should have checked in but hasn't?", (r) => found(r, 'No, nobody right now.', (c, x) => `Yes: ${people(x)}.`)],
  scan_open_sessions: [() => 'is anyone still checked in long after their shift?', (r) => found(r, 'No, nobody right now.', (c, x) => `Yes: ${people(x)}.`)],
  scan_unreturned: [() => "has anyone not come back from a permission?", (r) => found(r, 'No, everyone is accounted for.', (c, x) => `Yes: ${people(x)}.`)],
  pending_leaves_starting: [(p) => `are any leave requests starting ${day(p.day)} still undecided?`, (r) => found(r, 'No, none.', (c) => `Yes, ${c}.`)],
  late_pattern: [(p) => `who has been late ${p.min_late} or more times in ${p.days} days?`, (r) => found(r, 'Nobody.', (c, x) => `${people(x)}.`)],
  team_anomaly: [() => 'is a whole team missing, which could mean a system problem?', (r) => found(r, 'No, nothing unusual.', (c) => `Yes, ${one(c, 'team')}.`)],
  faceauth_trouble: [() => 'has anyone missed a face check?', (r) => found(r, 'No, nobody.', (c, x) => `Yes: ${people(x)}.`)],
  attended_hours: [(p) => `how long was everyone at work ${day(p.day)}?`, (r) => (Object.keys(r || {}).length ? `I have the hours for ${one(Object.keys(r).length, 'person', 'people')}.` : 'There are no hours for that day.')],
  day_snapshot: [(p) => `how many people checked in ${day(p.day)}?`, (r) => `${r?.checked_in ?? 0} of ${r?.employees ?? 0}.`],
  hours_logged: [(p) => `how many hours did ${person(p.employee_id)} log ${day(p.day)}?`, (r) => `${one(r?.hours ?? 0, 'hour')}.`],
  get_escalation_chain: [(p) => `who should we tell about ${person(p.employee_id)}?`, (r) => { const f = r?.first_line || []; return !f.length ? 'There is nobody available.' : f.every((x) => x.audience === 'admin') ? `No manager is available, so the administrators: ${people(f)}.` : `${people(f)}.`; }],
  admins: [() => 'who are the administrators?', (r) => (n(r) ? `${people(r)}.` : 'There are none.')],
  hr_admins: [() => 'who handles HR matters?', (r) => (n(r) ? `${people(r)}.` : 'Nobody is set up for that.')],
  viewers: [() => 'who receives the trend reports?', (r) => (n(r) ? `${people(r)}.` : 'Nobody is set up for that.')],
  tasks_due_by: [(p) => `does ${person(p.employee_id)} have tasks due before ${day(p.until).replace(/^on /, '')}?`, (r) => found(r, 'No, none.', (c) => `Yes, ${one(c, 'task')}.`)],
  evaluate: [() => 'what do our rules say we should do?', (r) => `${({ explained: 'Nothing needs doing.', defer: 'Wait and check again later.', nudge_approver: 'Remind the approver.', remind: 'Send a reminder.', needs_human: 'A person should decide.' })[r?.decision] || ''} ${r?.reason || ''}${r?.reason && !/\.$/.test(r.reason) ? '.' : ''}`.trim()],
  conflicts: [() => 'do any of our rules contradict each other today?', (r) => found(r, 'No.', (c) => `Yes, in ${one(c, 'case')}.`)],
  daily_summary: [() => 'can you put together the end-of-day summary?', () => "Done, it's ready."],
};

const TEMPLATE = {
  att01_reminder: 'remind them to check in', att01_escalation_l1: "let them know this person still hasn't checked in", att01_escalation_admin: "let them know this person still hasn't checked in",
  att01_pending_leave: 'ask them to decide the leave request', att01_resolved: 'let them know this is sorted out', att02_reminder: 'remind them to check out', att02_manager: 'let them know this person is still checked in',
  prm01_manager: "let them know this person hasn't come back", lev01_nudge: 'ask them to decide the leave request', lev01_escalation: 'let them know the leave request is still undecided', eod_digest: 'send them the end-of-day summary',
};

function notifyTalk(m) {
  const p = m.payload || {}, r = m.reply || {}, c = p.context || {}, to = people(p.recipients) || 'them';
  const ask = TEMPLATE[p.template] ? `please message ${to} and ${TEMPLATE[p.template]}.` : c.title ? `please tell ${to}: "${sentence(plain(c.title))}"` : `please let ${to} know about this.`;
  const parts = [];
  if (r.sent) parts.push(`sent to ${one(r.sent, 'person', 'people')}`);
  if (r.held) parts.push(`${r.held} will get it in the daily summary`);
  if (r.batching) parts.push(`${r.batching} will get it in a few minutes`);
  if (r.rate_limited) parts.push(`${r.rate_limited} already had enough messages today`);
  if (r.suppressed > (r.rate_limited || 0)) parts.push('recorded only, not sent');
  const done = parts.length ? `${parts.join(', ')}.` : 'they already have this message.';
  return [ask, done.charAt(0).toUpperCase() + done.slice(1)];
}

function exchange(m, env) {
  SAID = m.created_at ? new Date(m.created_at) : new Date();
  const line = (from, to, text) => ({ from, to, text, at: m.created_at });
  if (m.kind === 'report') {
    const s = m.capability.replace(/^[A-Z]+-?\d+: /, ''), hit = s.match(/^(\d+) new case\(s\) - (.*)$/);
    const sug = /^Suggestion #/.test(s);
    return [line(m.from_agent, m.to_agent, sug ? 'I have a new suggestion for an administrator to review.' : hit ? `I found ${one(Number(hit[1]), 'new case')}: ${hit[2]}.` : `${plain(s)}${/[.!?]$/.test(s) ? '' : '.'}`)];
  }
  let q, a;
  const check = m.capability.match(/^check_(.+)$/);
  if (m.capability === 'notify') [q, a] = notifyTalk(m);
  else if (TALK[m.capability]) {
    q = TALK[m.capability][0](m.payload || {});
    a = m.ok === false ? '' : TALK[m.capability][1](m.reply);
  } else {
    q = check ? `please check: ${lower(env.scenario(check[1].toUpperCase()))}.` : `please check: ${lower(plain(env.describe(m.capability)))}.`;
    a = Array.isArray(m.reply) ? found(m.reply, 'All clear, nothing found.', (c) => `I found ${one(c, 'case')}.`) : 'Done.';
  }
  if (m.ok === false) a = "Sorry, I couldn't check that. Something went wrong.";
  return [line(m.from_agent, m.to_agent, `${env.agentName(m.to_agent)}, ${q}`), line(m.to_agent, m.from_agent, a)];
}

const ENDING = {
  WATCHING: "I'll keep checking this until it's fixed.", ASKED: "I'm waiting for their reply.", REMINDED: "I'll check again soon.",
};

/** One case as a conversation: the finding, the questions and answers, then how it stands. */
export function caseTalk({ workflow: wf, steps = [], messages = [] }, owner, scenarioName, env) {
  learnNames({ workflows: [wf], messages });
  const c = wf.context || {}, out = [];
  const body = c.body ? ` ${plain(c.body)}` : '';
  out.push({ from: owner, to: 'supervisor', text: `${sentence(finding(wf, scenarioName))}${body}`, at: wf.created_at });
  messages.filter((m) => !HIDDEN.has(m.capability) && m.from_agent !== m.to_agent).forEach((m) => out.push(...exchange(m, env)));
  const last = steps[steps.length - 1];
  if (last && wf.status === 'open' && ENDING[wf.state]) out.push({ from: owner, to: 'supervisor', text: ENDING[wf.state], at: last.created_at });
  if (last && wf.status !== 'open' && /^(FIXED|NOT_FIXED|NOT_APPLICABLE|RESOLVED|ANSWERED|NO_ANSWER|EXCUSED)/.test(wf.outcome || '')) {
    out.push({ from: last.agent || owner, to: 'supervisor', text: `${plain(last.summary)}${/[.!?]$/.test(last.summary) ? '' : '.'}`, at: last.created_at });
  }
  return out;
}

/** The regular checks: only the latest question and answer of each kind, oldest first. */
export function checksTalk(messages, env, keep = 14) {
  const latest = new Map();
  messages.filter((m) => !HIDDEN.has(m.capability) && m.from_agent !== m.to_agent).forEach((m) => {
    const key = m.kind === 'report' ? `r${m.id}` : `${m.from_agent}>${m.to_agent}:${m.capability}`;
    latest.delete(key); latest.set(key, m);
  });
  return [...latest.values()].slice(-keep).flatMap((m) => exchange(m, env));
}
