// requestDesk.js - Phase 2 UI for requests and approvals (new tasks & more time).
// Uses agents/core/requests_desk.py (/agents-api/me/requests/*). Nothing is saved
// to the portal until the reporting manager approves.
import { agentApi } from '../agentApi.js';
import { showDialog, showToast, isDialogOpen } from '../supervisorUI.js';
import { formDialog, askReason } from '../formDialog.js';
import { taskLabel } from '../taskLabel.js';
import { pressTimer } from './actions.js';

const cancel = { label: 'Cancel', do: async () => ({ text: 'Okay, nothing was sent.' }) };
const nice = (v) => {
  if (!v) return '—';
  const d = new Date(`${String(v).slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime()) ? String(v) : d.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
};
const esc = (v = '') => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function tidyName(raw) {
  const s = String(raw || '').replace(/^(?:create|add|request|make|new)\s+(?:a\s+)?(?:new\s+)?(?:task|bug)\s*(?:for|to|in|about|:)?\s*/i, '').trim();
  return s ? s[0].toUpperCase() + s.slice(1, 140) : '';
}

/** Chat flow: draft a new task request and send it to the reporting manager for approval. */
export async function draftNewTask({ text = '', task = null } = {}) {
  let opts;
  try {
    opts = (await agentApi.requestOptions()).data;
  } catch (err) {
    return { text: `I couldn’t reach the request desk just now (${err.message || 'service unavailable'}).` };
  }
  const projects = opts.projects || [];
  if (!projects.length) {
    return { text: 'You are not assigned to any active project yet, so I cannot draft a task request.' };
  }
  const q = String(text || '').toLowerCase();
  const matchedProj = (task?.project_id && projects.find((p) => p.id === task.project_id))
    || projects.find((p) => q.includes(p.name.toLowerCase()) || q.includes(p.id.toLowerCase()))
    || (projects.length === 1 ? projects[0] : null);
  let rawForName = String(text || '');
  if (matchedProj) {
    const escRe = (v) => String(v).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    rawForName = rawForName
      .replace(new RegExp(`\\b(?:in|for|under|on)\\s+${escRe(matchedProj.name)}\\b`, 'i'), '')
      .replace(new RegExp(`\\b${escRe(matchedProj.name)}\\b`, 'i'), '')
      .replace(new RegExp(`\\b${escRe(matchedProj.id)}\\b`, 'i'), '');
  }

  const state = {
    kind: 'new',
    project: matchedProj,
    board: null,
    name: tidyName(rawForName),
    description: '',
    type: /\bbug\b/i.test(text) ? 'Bug' : 'Task',
    priority: /\bhigh\b/i.test(text) ? 'High' : /\blow\b/i.test(text) ? 'Low' : 'Medium',
    start_date: opts.start_date,
    start_time: opts.start_time || '',
    due_date: (opts.due_dates || [])[1] || (opts.due_dates || [])[0] || opts.start_date,
    due_time: opts.due_time || '18:00',
    about: task ? `${task.name} (${task.day || 'overdue'})` : '',
  };

  const step = async (patch = {}) => {
    Object.assign(state, patch);
    if (!state.project) {
      return {
        text: 'Which project is this new task for?',
        buttons: [...projects.slice(0, 6).map((p) => ({ label: p.name, do: () => step({ project: p, board: null }) })), cancel],
      };
    }
    if (!state.board) {
      let boards = [];
      try { boards = (await agentApi.requestBoards(state.project.id)).data || []; } catch { boards = []; }
      if (boards.length === 1) state.board = boards[0];
      else if (boards.length > 1) {
        return {
          text: `Which board in ${state.project.name}?`,
          buttons: [...boards.slice(0, 6).map((b) => ({ label: b.name, do: () => step({ board: b }) })), cancel],
        };
      } else {
        state.board = { id: '', name: 'Default' };
      }
    }
    if (!state.name || state.name.length < 3) {
      return {
        text: `What should the ${state.type.toLowerCase()} in ${state.project.name} be called?`,
        buttons: [cancel],
        input: { hint: 'e.g. Export monthly payroll sheet', label: 'Use this name', focus: true, do: (v) => step({ name: tidyName(v) || v.trim() }) },
      };
    }
    if (!state.description) {
      return {
        text: `Add a short description for “${state.name}” (or skip to use the task name).`,
        buttons: [{ label: 'Skip', do: () => step({ description: state.name }) }, cancel],
        input: { hint: 'What needs to be done?', label: 'Use description', do: (v) => step({ description: v.trim() }) },
      };
    }
    const approvers = (opts.approvers || []).join(', ') || 'your manager';
    const send = async () => {
      try {
        const res = (await agentApi.createRequest({
          kind: 'new',
          project_id: state.project.id,
          board_id: state.board.id,
          name: state.name,
          description: state.description,
          type: state.type,
          priority: state.priority,
          start_date: state.start_date,
          start_time: state.start_time,
          due_date: state.due_date,
          due_time: state.due_time,
          about: state.about,
        })).data;
        return {
          text: `Sent to ${approvers} for approval (${res.ref}). I’ll let you know as soon as they decide.`,
          rows: [['Project', state.project.name], ['Task', state.name], ['Due', `${nice(state.due_date)} ${state.due_time}`]],
        };
      } catch (err) {
        return { text: err.message || 'Could not submit the request.' };
      }
    };
    return {
      text: `Send this new ${state.type.toLowerCase()} request to ${approvers}?`,
      rows: [
        ['Project', `${state.project.name}${state.board.name ? ` · ${state.board.name}` : ''}`],
        ['Name', state.name],
        ['Priority / Type', `${state.priority} · ${state.type}`],
        ['Start', `${nice(state.start_date)}${state.start_time ? ` at ${state.start_time}` : ''}`],
        ['Due', `${nice(state.due_date)} at ${state.due_time}`],
        ['Description', state.description],
      ],
      note: 'Nothing is created in the project until your manager approves.',
      buttons: [
        { label: 'Yes, send for approval', do: send },
        { label: 'Change priority', do: async () => ({ text: 'Choose priority:', buttons: [...['High', 'Medium', 'Low'].map((p) => ({ label: p, do: () => step({ priority: p }) })), cancel] }) },
        { label: 'Change due date', do: async () => ({
          text: 'Choose a due date:',
          buttons: [...(opts.due_dates || []).map((d) => ({ label: nice(d), do: () => step({ due_date: d }) })), cancel],
          input: { type: 'date', hint: 'Another date', label: 'Use date', do: (d) => step({ due_date: d }) },
        }) },
        cancel,
      ],
    };
  };
  return step();
}

/** Chat flow: ask the reporting manager for more time (new due date) on an open task. */
export async function draftMoreTime({ task = null, suggestedDate = '', reason = '' } = {}, openTasks = async () => []) {
  let opts;
  try {
    opts = (await agentApi.requestOptions()).data;
  } catch (err) {
    return { text: `I couldn’t reach the request desk just now (${err.message || 'service unavailable'}).` };
  }
  let target = task;
  if (!target) {
    const tasks = (await openTasks().catch(() => [])).filter((t) => t.guid);
    if (!tasks.length) return { text: 'You have no open tasks to extend.' };
    if (tasks.length === 1) target = { guid: tasks[0].guid, name: taskLabel(tasks[0]), day: String(tasks[0].due_date || '').slice(0, 10) };
    else {
      return {
        text: 'Which task needs more time?',
        buttons: [...tasks.slice(0, 6).map((t) => ({
          label: taskLabel(t),
          do: () => draftMoreTime({ task: { guid: t.guid, name: taskLabel(t), day: String(t.due_date || '').slice(0, 10) }, suggestedDate, reason }, openTasks),
        })), cancel],
      };
    }
  }
  const state = {
    due_date: suggestedDate || (opts.more_dates || [])[1] || (opts.more_dates || [])[0] || '',
    reason: reason || '',
  };
  const step = async (patch = {}) => {
    Object.assign(state, patch);
    if (!state.due_date) {
      return {
        text: `What new due date do you need for “${target.name}”?`,
        buttons: [...(opts.more_dates || []).map((d) => ({ label: nice(d), do: () => step({ due_date: d }) })), cancel],
        input: { type: 'date', hint: 'Pick a date', label: 'Use date', do: (d) => step({ due_date: d }) },
      };
    }
    if (!state.reason) {
      return {
        text: `Why do you need until ${nice(state.due_date)} for “${target.name}”?`,
        buttons: [
          { label: 'Waiting on dependencies', do: () => step({ reason: 'Waiting on dependencies to finish before completing this task.' }) },
          { label: 'Scope took longer than planned', do: () => step({ reason: 'The work took longer than originally estimated.' }) },
          cancel,
        ],
        input: { hint: 'Type a short reason', label: 'Use reason', focus: true, do: (v) => step({ reason: v.trim() }) },
      };
    }
    const approvers = (opts.approvers || []).join(', ') || 'your manager';
    const send = async () => {
      try {
        const res = (await agentApi.createRequest({
          kind: 'time',
          task_guid: target.guid,
          due_date: state.due_date,
          reason: state.reason,
        })).data;
        return { text: `Sent to ${approvers} (${res.ref}). When approved, the due date will update to ${nice(state.due_date)}.` };
      } catch (err) {
        return { text: err.message || 'Could not submit the request.' };
      }
    };
    return {
      text: `Ask ${approvers} to extend “${target.name}” to ${nice(state.due_date)}?`,
      rows: [
        ['Task', target.name],
        ...(target.day ? [['Current due', nice(target.day)]] : []),
        ['New due date', nice(state.due_date)],
        ['Reason', state.reason],
      ],
      buttons: [
        { label: 'Yes, ask for more time', do: send },
        { label: 'Change date', do: () => step({ due_date: '' }) },
        cancel,
      ],
    };
  };
  return step();
}

const nameOf = (r) => r.task || r.draft?.name || 'the task';

/** What an approver needs to see, as [label, value] lines. Used by the popup and by the Inbox. */
export function requestLines(r) {
  const d = r.draft || {};
  return [
    ['Task', nameOf(r)],
    ['Project', d.project_name || d.project_id],
    ...(r.kind === 'new'
      ? [['Priority', d.priority], ['Start', nice(d.start_date)], ['Due', nice(d.due_date)], ['Description', d.description]]
      : [['Due now', nice(d.old_due_date)], ['New date', nice(d.due_date)]]),
    ['Reason', r.reason],
    ...(r.facts || []).map((f) => [f.label, f.value]),
  ].filter(([, v]) => v && v !== '—');
}

export const approveRequest = (r) => decide(r, { decision: 'approve' });

export const rejectRequest = async (r) => !!(await askReason(`Reject ${nameOf(r)}?`, {
  message: `${r.employee_name} will see your reason.`,
  onSubmit: async (v) => { await decide(r, { decision: 'reject', reason: v.reason }, true); },
}));

export async function changeRequest(r) {
  const d = r.draft || {};
  const fields = [{ name: 'due_date', label: r.kind === 'new' ? 'Due date' : 'New due date', type: 'date', value: String(d.due_date || '').slice(0, 10), required: true }];
  if (r.kind === 'new') fields.push({ name: 'priority', label: 'Priority', type: 'select', options: ['Low', 'Medium', 'High'], value: d.priority || 'Medium', required: true });
  return !!(await formDialog({
    title: `Change and approve ${nameOf(r)}`, fields, submit: 'Approve with these changes',
    message: r.kind === 'new' ? `Asked by ${r.employee_name}.` : `${r.employee_name} asked to move it from ${nice(d.old_due_date)} to ${nice(d.due_date)}.`,
    onSubmit: async (v) => { await decide(r, { decision: 'approve', changes: v }, true); },
  }));
}

/** The approver's popup: Approve, Change date, or Reject with a reason. */
export async function showManagerRequestDialog(req) {
  if (!req || isDialogOpen()) return false;
  const isNew = req.kind === 'new';
  const choice = await showDialog({
    tone: 'brand',
    icon: isNew ? 'fa-list-check' : 'fa-calendar-plus',
    eyebrow: 'Request Desk · Approval needed',
    title: `${req.employee_name} is asking for ${isNew ? 'a new task' : 'more time'}`,
    message: isNew ? nameOf(req) : `${nameOf(req)}: ${nice(req.draft?.old_due_date)} → ${nice(req.draft?.due_date)}`,
    lines: requestLines(req).slice(1).map(([title, value]) => ({ title, value })),
    choices: [
      { id: 'approve', icon: 'fa-check', title: 'Approve', subtitle: isNew ? 'Creates the task in the project' : 'Changes the due date in the project' },
      { id: 'change', icon: 'fa-pen', title: isNew ? 'Change before approving' : 'Change date', subtitle: isNew ? 'Another due date or priority' : 'Approve with another date' },
      { id: 'reject', icon: 'fa-xmark', title: 'Reject', subtitle: 'With a reason' },
    ],
    secondary: 'Decide later',
  });
  if (choice === 'approve') return approveRequest(req);
  if (choice === 'change') return changeRequest(req);
  if (choice === 'reject') return rejectRequest(req);
  return false;
}

/** True when it was decided. With `throwing`, an error goes to the open form instead of a message. */
async function decide(r, body, throwing = false) {
  let res;
  try {
    res = (await agentApi.decideRequest(r.id, body)).data;
  } catch (err) {
    if (throwing) throw err;
    showToast({ tone: 'bad', icon: 'fa-triangle-exclamation', kicker: 'Request Desk', title: 'Your decision wasn’t saved', message: err.message, duration: 12000 });
    return err.status === 409; // someone else was faster: the list needs a refresh
  }
  const name = nameOf(res);
  if (res.state === 'REJECTED') {
    showToast({ tone: 'info', icon: 'fa-circle-xmark', kicker: 'Request Desk', title: `Rejected: ${name}`, message: `${r.employee_name} gets your reason.`, duration: 9000 });
  } else if (res.result?.verified) {
    showToast({ tone: 'good', icon: 'fa-circle-check', kicker: 'Request Desk', title: `Approved: ${name}`, message: res.kind === 'new' ? `Created in the project as ${res.result.task_id || 'a new task'}.` : `It is now due ${nice(res.draft?.due_date)}.`, duration: 9000 });
  } else {
    // the portal answered "saved", but the record couldn't be read back: never call that done
    showToast({ tone: 'warn', icon: 'fa-circle-question', kicker: 'Request Desk', title: `Please check ${name}`, message: 'The portal accepted it, but I couldn’t confirm the change. Look at the task in Projects.', duration: 0, key: `req-check-${r.id}` });
  }
  return true;
}

const shownDecisions = new Set();
const shownApprovals = new Set();

function showOutcome(r) {
  const approved = r.state === 'DONE';
  const sure = !approved || r.result?.verified;
  const guid = r.result?.task_guid;
  const startable = approved && r.kind === 'new' && guid;
  const by = r.decided_by || 'Your manager';
  showToast({
    tone: approved ? (sure ? 'good' : 'warn') : 'bad',
    icon: approved ? 'fa-circle-check' : 'fa-circle-xmark',
    kicker: 'Request Desk',
    title: `${approved ? 'Approved' : 'Rejected'}: ${nameOf(r)}`,
    message: !approved ? `${by}: ${r.note || 'No reason given.'}`
      : !sure ? `${by} approved it, but I couldn’t confirm it in the project yet. Please check My Tasks.`
        : r.kind === 'new' ? `${by} approved your new task. Ready to start?`
          : `${by} moved the due date to ${nice(r.draft?.due_date)}.${(r.changed || []).includes('due_date') ? ' That is a different date from the one you asked for.' : ''}`,
    action: startable ? 'Start it now' : 'Open My Tasks',
    onAction: () => { if (startable) pressTimer(guid, nameOf(r), true); else window.location.hash = '#/time-my-tasks'; },
    // read only when the person has answered the popup, not because it was on the screen
    onSeen: () => agentApi.seenRequest(r.id).catch(() => shownDecisions.delete(r.id)),
    duration: 0,
    key: `req-done-${r.id}`,
    topic: `your request for ${nameOf(r)}`,
    lead: approved ? 'Good news. Want to see it?' : 'Let’s look at what to do next.',
  });
}

/** Outcomes of this person's own requests, and requests they were asked to decide. Others are in the Inbox.
 *  `open` shows a waiting request even when its popup was closed before (used by "Review and decide"). */
export async function checkRequestDesk({ open = false } = {}) {
  let data;
  try { data = (await agentApi.requests()).data; } catch { return false; }
  for (const r of (data?.mine || [])) {
    if (['DONE', 'REJECTED'].includes(r.state) && !r.seen && !shownDecisions.has(r.id)) { shownDecisions.add(r.id); showOutcome(r); }
  }
  const next = (data?.to_decide || []).find((r) => r.asked_me && (open || !shownApprovals.has(r.id)));
  if (!next || isDialogOpen()) return false;
  shownApprovals.add(next.id);
  await showManagerRequestDialog(next);
  return true;
}
