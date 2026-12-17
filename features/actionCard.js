// actionCard.js - the one way a change by an agent is shown and confirmed (16 plan, 4.1).
// Fill in what is missing, see the old and the new value, take off a line, then Confirm. Nothing is saved before that;
// the agents' service does the checks, the portal saves it with the sign-in of the person who clicked.
import './adminPanels.css';
import './actionCard.css';
import { agentApi } from './agentApi.js';
import { askReason } from './formDialog.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let seq = 0;
let lists = null;

/** People, presets, projects and clients this person may choose from. Kept for five minutes. */
async function choices() {
  if (!lists || Date.now() - lists.at > 300000) lists = { at: Date.now(), ...((await agentApi.actionChoices()).data || {}) };
  return lists;
}

const listFor = (f) => (f.type === 'employee' ? 'people' : { preset: 'presets', project: 'projects', client: 'clients', leave_type: 'leave_types' }[f.name] || '');

function control(f, value, id, n) {
  const at = `id="${id}" name="${esc(f.name)}" ${f.required ? 'required' : ''}`;
  if (f.type.startsWith('choice:') || f.type === 'yes') {
    const options = f.type === 'yes' ? [['true', 'On'], ['false', 'Off']] : f.type.slice(7).split('|').map((o) => [o, LEVELS[o] && f.name === 'role' ? `${LEVELS[o]} (${o})` : PHASES[o] || o]);
    return `<select class="input-control" ${at}><option value="">Choose</option>${options.map(([v, l]) => `<option value="${esc(v)}" ${String(value ?? '') === v ? 'selected' : ''}>${esc(l)}</option>`).join('')}</select>`;
  }
  const type = { date: 'date', time: 'time', number: 'number' }[f.type] || 'text';
  const list = listFor(f);
  return `<input class="input-control" ${at} type="${type}" value="${esc(String(value ?? '').trim())}" ${type === 'number' ? 'min="0" step="any"' : 'maxlength="500"'} ${list ? `list="ac-${n}-${list}" autocomplete="off"` : ''}>`;
}
const LEVELS = { L1: 'Employee', L2: 'Manager', L3: 'Admin', L4: 'Team Lead', L5: 'Admin (full access)' };
const PHASES = { unpaid: 'Unpaid internship', paid: 'Paid internship', probation: 'Probation', postprob: 'After probation', approve: 'Approve', reject: 'Reject' };

const STATE = {
  prepared: ['', ''], requested: ['fa-paper-plane', 'Sent to the admins'], saving: ['fa-spinner', 'Saving'], done: ['fa-circle-check', 'Saved'], failed: ['fa-triangle-exclamation', 'Not saved'],
  refused: ['fa-ban', 'Not possible'], cancelled: ['fa-xmark', 'Cancelled'], expired: ['fa-hourglass-end', 'Too old'],
};

function line(x, open) {
  const [icon, text] = STATE[x.state] || ['', x.state];
  const changes = x.changes.map((c) => `<div class="ac-change"><dt>${esc(c.label)}</dt><dd>${x.creates ? '' : `<del>${esc(c.old)}</del><i class="fa-solid fa-arrow-right" aria-hidden="true"></i><span class="sr-only">becomes</span>`}<ins>${esc(c.new)}</ins></dd></div>`).join('');
  return `<li class="ac-line ac-${esc(x.state)}" data-line="${esc(x.id)}"><div class="ac-head"><b>${esc(x.target)}</b>${text ? `<span class="ac-state"><i class="fa-solid ${icon}" aria-hidden="true"></i> ${text}</span>` : ''}${open ? `<button type="button" class="ac-remove" data-ac="remove" title="Take off" aria-label="Take ${esc(x.target)} off"><i class="fa-solid fa-xmark"></i></button>` : ''}</div>
    <dl>${changes}</dl>${x.reason ? `<p class="ac-small">Reason: ${esc(x.reason)}</p>` : ''}${x.error ? `<p class="ac-error">${esc(x.error)}</p>` : ''}${x.warning && x.state === 'prepared' ? `<p class="ac-small">${esc(x.warning)}</p>` : ''}</li>`;
}

/**
 * Shows a prepared card inside `box` and keeps it up to date.
 * onDone(card): after something was saved, sent or cancelled. onClose: adds a Close button.
 */
export function renderCard(box, first, { onDone, onClose } = {}) {
  let card = first;
  const off = new Set();
  const draw = (error = '') => {
    const lines = card.lines.filter((x) => !off.has(x.id));
    const open = lines.filter((x) => ['prepared', 'failed'].includes(x.state) || (x.state === 'requested' && !card.needs_admin));
    const waits = !card.mine && open.some((x) => x.state === 'requested');
    const n = open.length;
    const retry = n && open.every((x) => x.state === 'failed');
    const label = retry ? 'Try again' : card.needs_admin ? 'Ask the admins' : n > 1 ? `Confirm all ${n}` : 'Confirm';
    box.innerHTML = `<section class="ac-card" aria-label="${esc(card.title)}"><header><h3>${esc(card.title)}</h3><small>${esc(card.agent_name)}${waits ? ` · asked by ${esc(open[0].requested_by_name)}` : ''}</small></header>
      <ul>${lines.map((x) => line(x, card.lines.length - off.size > 1 && x.state === 'prepared')).join('')}</ul>
      ${(card.problems || []).map((p) => `<p class="ac-error"><b>${esc(p.target)}:</b> ${esc(p.error)}</p>`).join('')}
      ${n && card.needs_admin && !retry ? '<p class="ac-small">An admin has to confirm this. They get your request with one click.</p>' : ''}
      <p class="ac-error" role="alert" ${error ? '' : 'hidden'}>${esc(error)}</p>
      <div class="ap-actions">${n ? `<button type="button" class="btn btn-secondary" data-ac="cancel">${waits ? 'Decline' : 'Cancel'}</button><button type="button" class="btn btn-primary" data-ac="confirm">${label}</button>` : onClose ? '<button type="button" class="btn btn-primary" data-ac="close">Close</button>' : ''}</div></section>`;
  };
  box.onclick = async (e) => {
    const b = e.target.closest('[data-ac]');
    if (!b || b.disabled) return;
    const what = b.dataset.ac;
    if (what === 'close') { onClose?.(card); return; }
    if (what === 'remove') { off.add(b.closest('[data-line]').dataset.line); draw(); box.querySelector('[data-ac="confirm"]')?.focus(); return; }
    const all = [...box.querySelectorAll('button')];
    const run = async (call) => {
      all.forEach((x) => { x.disabled = true; });
      if (what === 'confirm') b.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Saving';
      try {
        const problems = card.problems;
        card = { ...(await call()).data, problems };
        draw();
        if (!card.lines.some((x) => !off.has(x.id) && x.state === 'prepared')) onDone?.(card);
        box.querySelector('[data-ac]')?.focus();
        return true;
      } catch (err) { draw(err.message || 'That didn’t work. Please try again.'); return false; }
    };
    if (what === 'confirm') await run(() => agentApi.confirmAction(card.id, [...off]));
    else if (b.textContent === 'Decline') await askReason('Why not?', { submit: 'Decline', onSubmit: async ({ reason }) => { if (!(await run(() => agentApi.cancelAction(card.id, reason)))) throw new Error('That didn’t work. Please try again.'); } });
    else if (await run(() => agentApi.cancelAction(card.id))) onClose?.(card);
  };
  draw();
}

/**
 * The form for what an offer still needs, then the card, in one popup.
 * offer: {action, title, items, fields, workflow_id} from the agents, or {card: id} for one that exists already.
 * Resolves with the card when something was done, or null.
 */
export function openActionCard(offer, { source = 'popup' } = {}) {
  const n = ++seq;
  const dialog = document.createElement('dialog');
  dialog.className = 'ap-dialog ac-dialog';
  dialog.setAttribute('aria-label', offer.title || offer.label || 'Change');
  dialog.innerHTML = '<p class="ac-small"><i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> One moment…</p>';
  document.body.appendChild(dialog);
  dialog.addEventListener('click', (e) => e.stopPropagation());
  dialog.showModal();
  let result = null;
  const closed = new Promise((resolve) => dialog.addEventListener('close', () => { dialog.remove(); resolve(result); }));
  const show = (card) => renderCard(dialog, card, { onDone: (c) => { result = c; }, onClose: () => dialog.close() });
  const fail = (err, back) => {
    dialog.innerHTML = `<h2>${esc(offer.title || offer.label)}</h2><p class="ac-error" role="alert">${esc(err.message || 'That didn’t work.')}</p><div class="ap-actions">${back ? '<button type="button" class="btn btn-secondary" data-x="back">Back</button>' : ''}<button type="button" class="btn btn-primary" data-x="close">Close</button></div>`;
    dialog.querySelector('[data-x="close"]').onclick = () => dialog.close();
    if (back) dialog.querySelector('[data-x="back"]').onclick = back;
  };
  const prepare = (items, reason) => agentApi.prepareAction({ action: offer.action, items, reason, source, workflow_id: offer.workflow_id });

  const form = (items, keep = '') => {
    const several = items.length > 1;
    dialog.innerHTML = `<form method="dialog" novalidate><h2>${esc(offer.title || offer.label)}</h2>
      ${items.map((it, i) => `<fieldset class="ac-item" data-i="${i}">${it._title ? `<legend>${esc(it._title)}</legend>` : ''}${several ? `<button type="button" class="ac-remove" data-x="off" aria-label="Take ${esc(it._title || 'this line')} off" title="Take off"><i class="fa-solid fa-xmark"></i></button>` : ''}
        <div class="ac-grid">${offer.fields.map((f, j) => `<div class="ap-field"><label for="ac-${n}-${i}-${j}">${esc(f.label)}${f.required || f.type === 'text' ? '' : ' <small>(optional)</small>'}</label>${control(f, it[f.name], `ac-${n}-${i}-${j}`, n)}</div>`).join('')}</div></fieldset>`).join('')}
      ${several && offer.fields.length === 1 && offer.fields[0].type !== 'text' ? '<button type="button" class="ac-link" data-x="same">Use the first answer for all</button>' : ''}
      ${['people', 'presets', 'projects', 'clients', 'leave_types'].map((k) => `<datalist id="ac-${n}-${k}">${((lists || {})[k] || []).map((o) => `<option value="${esc(o.id)}">${esc(o.name)}</option>`).join('')}</datalist>`).join('')}
      <p class="ac-error" role="alert" ${keep ? '' : 'hidden'}>${esc(keep)}</p>
      <div class="ap-actions"><button type="button" class="btn btn-secondary" data-x="close">Cancel</button><button type="submit" class="btn btn-primary">See what changes</button></div></form>`;
    const el = dialog.querySelector('form');
    const read = () => [...el.querySelectorAll('.ac-item')].map((box) => {
      const it = { ...items[box.dataset.i] };
      offer.fields.forEach((f) => { it[f.name] = box.querySelector(`[name="${f.name}"]`).value.trim(); });
      return it;
    });
    el.onclick = (e) => {
      const b = e.target.closest('[data-x]');
      if (b?.dataset.x === 'close') dialog.close();
      if (b?.dataset.x === 'off') { const now = read(); now.splice([...el.querySelectorAll('.ac-item')].indexOf(b.closest('.ac-item')), 1); form(now); }
      if (b?.dataset.x === 'same') { const all = [...el.querySelectorAll('.ac-item .input-control')]; all.forEach((x) => { x.value = all[0].value; }); }
    };
    el.onsubmit = async (e) => {
      e.preventDefault();
      const now = read();
      const miss = offer.fields.find((f) => f.required && now.some((it) => !it[f.name]));
      if (miss) { form(now, `Please fill in: ${miss.label}.`); return; }
      const button = el.querySelector('[type="submit"]');
      button.disabled = true;
      try { show((await prepare(now.map(plain))).data); } catch (err) { form(now, err.message || 'That didn’t work. Please try again.'); }
    };
    el.querySelector('.input-control')?.focus();
  };
  const plain = (it) => Object.fromEntries(Object.entries(it).filter(([k, v]) => k[0] !== '_' && v !== ''));

  (async () => {
    try {
      if (offer.card) { show((await agentApi.actionCard(offer.card)).data); return; }
      if ((offer.fields || []).length) { if (offer.fields.some(listFor)) await choices().catch(() => {}); form(offer.items); return; }
      show((await prepare(offer.items.map(plain))).data);
    } catch (err) { fail(err); }
  })();
  return closed;
}
