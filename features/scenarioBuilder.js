// scenarioBuilder.js - "+ Add scenario" (16 plan, G1): describe it, check the filled form, see what it would find today,
// save it switched off, then switch it on. The service checks every field again and sends nothing for a preview.
import './adminPanels.css';
import './agentPrompt.css';
import { agentApi } from './agentApi.js';
import { tableHTML } from './agentPrompt.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const EXAMPLE = 'When someone has 3 or more overdue tasks, tell their manager and offer to extend.';
const EMPTY = { check: 'overdue_tasks', every: 'daily', at: '10:00', day: 0, minutes: 30, repeat_days: 3 };
const option = (v, label, now) => `<option value="${esc(v)}" ${String(now) === String(v) ? 'selected' : ''}>${esc(label)}</option>`;

function busy(button, text) {
  const was = button.innerHTML;
  button.disabled = true;
  button.innerHTML = `<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> ${text}`;
  return () => { button.disabled = false; button.innerHTML = was; };
}

/**
 * info: what GET /ops/custom-scenarios returned. old: the scenario to change, or nothing for a new one.
 * Resolves with true when something was saved.
 */
export function openBuilder(info, old = null) {
  const dialog = document.createElement('dialog');
  dialog.className = 'ap-dialog sb-dialog';
  dialog.setAttribute('aria-label', old ? `Change ${old.name}` : 'Add a scenario');
  document.body.appendChild(dialog);
  dialog.showModal();
  let saved = false, words = old?.description || '';
  const closed = new Promise((resolve) => dialog.addEventListener('close', () => { dialog.remove(); resolve(saved); }));
  const $ = (sel) => dialog.querySelector(sel);
  const fail = (text) => { const p = $('[role="alert"]'); if (!p) return; p.textContent = text; p.hidden = !text; if (text) p.scrollIntoView({ block: 'nearest' }); };

  // a ready-made check brings its own name, limit, message, buttons and who is told
  const fromCheck = (rule, key) => {
    const c = info.checks.find((x) => x.key === key);
    return c ? { ...rule, check: key, name: c.name, agent: c.agent, n: c.n, message: c.message, told: c.told, severity: c.severity, offers: [...c.offers] } : { ...rule, check: 'own' };
  };

  const describe = () => {
    dialog.innerHTML = `<form><h2>Add a scenario</h2><p class="ap-quiet">Describe it in one sentence: what to look for, who to tell and what to offer.</p>
      <div class="ap-field"><label for="sb-words">What should the agents watch for?</label><textarea id="sb-words" class="input-control" rows="3" maxlength="500" placeholder="${esc(EXAMPLE)}"></textarea></div>
      <p class="ap-error" role="alert" hidden></p>
      <div class="ap-actions"><button type="button" class="btn btn-secondary" data-x="close">Cancel</button><button type="button" class="btn btn-secondary" data-x="blank">Fill in the form myself</button><button class="btn btn-primary">Continue</button></div></form>`;
    $('[data-x="close"]').onclick = () => dialog.close();
    $('[data-x="blank"]').onclick = () => { words = $('textarea').value.trim(); form(fromCheck(EMPTY, EMPTY.check), ''); };
    $('form').onsubmit = async (e) => {
      e.preventDefault();
      words = $('textarea').value.trim();
      if (!words) { fail('Write one sentence first.'); return; }
      const done = busy($('.btn-primary'), 'Working it out');
      try {
        const r = (await agentApi.draftScenario(words)).data;
        form(r.rule ? { ...EMPTY, ...r.rule } : fromCheck(EMPTY, EMPTY.check), r.note);
      } catch (err) { done(); fail(err.message); }
    };
    $('textarea').focus();
  };

  const form = (rule, note) => {
    const ready = info.checks.find((x) => x.key === rule.check);
    const field = (id, label, control, wide = '') => `<div class="ap-field ${wide}"><label for="sb-${id}">${label}</label>${control}</div>`;
    const select = (id, list, now) => `<select id="sb-${id}" name="${id}" class="input-control">${list.map(([v, l]) => option(v, l, now)).join('')}</select>`;
    const limit = !ready || ready.n !== null;
    const time = `<input name="at" aria-label="Time" type="time" class="input-control" value="${esc(rule.at)}">`;
    const when = {
      minutes: `<input name="minutes" aria-label="Minutes" type="number" min="5" max="1440" class="input-control" value="${esc(rule.minutes)}"> minutes`,
      daily: time,
      weekly: `<select name="day" aria-label="Day" class="input-control">${info.days.map((d, i) => option(i, d, rule.day)).join('')}</select> ${time}`,
    }[rule.every];
    const checks = [...info.checks.map((c) => [c.key, c.label]), ...(rule.check === 'own' ? [['own', 'A check written for this scenario']] : [])];
    dialog.innerHTML = `<form novalidate><h2>${old ? `Change “${esc(old.name)}”` : 'Check the form'}</h2>${note ? `<p class="ap-quiet">${esc(note)}</p>` : ''}
      <div class="sb-grid">
        ${field('name', 'Name', `<input id="sb-name" name="name" class="input-control" maxlength="80" value="${esc(rule.name)}">`)}
        ${field('agent', 'Agent', select('agent', info.agents.map((a) => [a.key, a.name]), rule.agent))}
        ${field('check', 'What to look for', select('check', checks, rule.check), limit ? '' : 'wide')}
        ${limit ? field('n', `Limit${ready?.unit ? ` (${esc(ready.unit)})` : ready ? '' : ' (if the check uses one)'}`, `<input id="sb-n" name="n" type="number" min="0" step="any" class="input-control" value="${esc(rule.n)}">`) : ''}
        ${ready ? '' : field('sql', 'The check itself', `<textarea id="sb-sql" name="sql" class="input-control sb-sql" rows="4" spellcheck="false">${esc(rule.sql)}</textarea>`, 'wide')}
        ${field('every', 'How often', `<div class="sb-pair">${select('every', [['minutes', 'Every'], ['daily', 'Every day at'], ['weekly', 'Once a week on']], rule.every)} ${when}</div>`, 'wide')}
        ${field('told', 'Who is told', select('told', Object.entries(info.told), rule.told))}
        ${field('severity', 'Importance', select('severity', Object.entries(info.severity), rule.severity))}
        ${field('message', 'Message', `<input id="sb-message" name="message" class="input-control" maxlength="300" value="${esc(rule.message)}">`, 'wide')}
        ${field('repeat_days', 'Don’t repeat for (days)', `<input id="sb-repeat_days" name="repeat_days" type="number" min="1" max="365" class="input-control" value="${esc(rule.repeat_days)}">`)}
      </div>
      <fieldset class="sb-checks"><legend>What the agent offers in the popup</legend>${info.offers.map((o) => `<label><input type="checkbox" name="offers" value="${esc(o.key)}" ${(rule.offers || []).includes(o.key) ? 'checked' : ''}> ${esc(o.label)}</label>`).join('')}</fieldset>
      <div data-x="preview" aria-live="polite"></div>
      <p class="ap-error" role="alert" hidden></p>
      <div class="ap-actions"><button type="button" class="btn btn-secondary" data-x="close">Cancel</button><button type="button" class="btn btn-secondary" data-x="look">Preview</button><button class="btn btn-primary" disabled title="Look at the preview first">Save, switched off</button></div></form>`;
    const el = $('form'), save = $('.btn-primary'), preview = $('[data-x="preview"]');
    let round = 0;
    const read = () => { const d = new FormData(el); return { ...rule, ...Object.fromEntries([...d].filter(([k]) => k !== 'offers')), offers: d.getAll('offers') }; };
    $('[data-x="close"]').onclick = () => dialog.close();
    // what was looked at must be what is saved
    el.addEventListener('input', () => { round += 1; save.disabled = true; preview.innerHTML = ''; });
    $('[name="check"]').onchange = (e) => { form(fromCheck(read(), e.target.value), note); $('[name="check"]').focus(); };
    $('[name="every"]').onchange = () => { form(read(), note); $('[name="every"]').focus(); };
    $('[data-x="look"]').onclick = async (e) => {
      const done = busy(e.currentTarget, 'Looking'), mine = (round += 1);
      fail('');
      try {
        const p = (await agentApi.previewScenario(read())).data;
        if (mine !== round || !el.isConnected) return;
        preview.innerHTML = `<section class="sb-preview"><h3>Today this would have found ${p.count === 1 ? '1 case' : `${p.more ? 'more than ' : ''}${p.count} cases`}</h3><p class="ap-quiet">${esc(p.how_often)}. Nothing was sent.</p>
          ${p.warning ? `<p class="ap-error">${esc(p.warning)}</p>` : ''}
          ${p.popup ? `<div class="sb-popup ${esc(p.rule.severity)}"><b>${esc(p.popup.title)}</b><p>${esc(p.popup.body)}</p>${p.popup.buttons.map((b) => `<span>${esc(b)}</span>`).join('')}<p class="ap-quiet">To: ${esc(p.popup.to.join(', ') || 'nobody')}</p></div>` : ''}
          ${p.count ? tableHTML(p.table) : ''}</section>`;
        save.disabled = Boolean(p.too_many);
        preview.scrollIntoView({ block: 'nearest' });
      } catch (err) { fail(err.message); } finally { done(); }
    };
    el.onsubmit = async (e) => {
      e.preventDefault();
      if (save.disabled) return;
      const done = busy(save, 'Saving');
      try {
        const s = (await agentApi.saveScenario({ id: old?.id, description: words, rule: read() })).data;
        saved = true;
        finished(s);
      } catch (err) { done(); fail(err.message); }
    };
  };

  const finished = (s) => {
    dialog.innerHTML = `<h2>Saved</h2><p>“${esc(s.name)}” is saved and switched off. Switch it on when you are ready.</p><p class="ap-error" role="alert" hidden></p>
      <div class="ap-actions"><button class="btn btn-secondary" data-x="later">Leave it off</button><button class="btn btn-primary" data-x="on">Switch on</button></div>`;
    $('[data-x="later"]').onclick = () => dialog.close();
    $('[data-x="on"]').onclick = async (e) => {
      const done = busy(e.currentTarget, 'Switching on');
      try { await agentApi.scenarioState(s.id, 'on'); dialog.close(); } catch (err) { done(); fail(err.message); }
    };
  };

  if (old) form({ ...EMPTY, ...old.rule }, ''); else describe();
  return closed;
}

/** Earlier versions of one scenario, newest first. */
export function openVersions(s, info) {
  const dialog = document.createElement('dialog');
  dialog.className = 'ap-dialog sb-dialog';
  const at = (iso) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
  const limit = (r) => (r.n === null || r.n === undefined ? '' : ` · limit ${esc(r.n)}`);
  dialog.innerHTML = `<h2>${esc(s.name)}</h2><p class="ap-quiet">${esc(s.description)}</p>${s.versions.map((v) => `<section class="sb-preview"><h3>Version ${esc(v.version)}</h3><p class="ap-quiet">${esc(v.by)}, ${esc(at(v.created_at))}</p>
      <p>${esc(v.rule.message)}${limit(v.rule)} · ${esc(info.told[v.rule.told])} · not again for ${esc(v.rule.repeat_days)} days</p></section>`).join('')}
    <div class="ap-actions"><button class="btn btn-primary">Close</button></div>`;
  document.body.appendChild(dialog);
  dialog.querySelector('.btn').onclick = () => dialog.close();
  dialog.addEventListener('close', () => dialog.remove());
  dialog.showModal();
}
