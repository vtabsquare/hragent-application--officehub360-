// agentPrompt.js - "Ask or tell the agents…" (16 plan, Phase F). A question is answered with a table, a change with a
// card that shows the old and the new value. Nothing is saved before Confirm, and the service checks who may see what.
import './adminPanels.css';
import './agentPrompt.css';
import { agentApi } from './agentApi.js';
import { renderCard } from './actionCard.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/** One value as people read it: 15 Dec 2026, Yes, 1,250. */
export function showValue(v, type) {
  if (v === null || v === undefined || v === '') return '<span class="pb-none" aria-label="empty">–</span>';
  if (type === 'yes') return v ? 'Yes' : 'No';
  if (type === 'number') return esc(Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 }));
  if (type === 'date') {
    const d = new Date(`${v}T00:00:00`);
    return Number.isNaN(d.getTime()) ? esc(v) : esc(d.toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' }));
  }
  return esc(v);
}

export function tableHTML(t) {
  if (!t.rows.length) return '<p class="pb-empty">Nothing found.</p>';
  const cls = (c) => (c.type === 'number' ? 'n' : '');
  return `<div class="pb-scroll" tabindex="0" role="region" aria-label="Result"><table class="ap-table"><thead><tr>${t.columns.map((c) => `<th scope="col" class="${cls(c)}">${esc(c.label)}</th>`).join('')}</tr></thead>
    <tbody>${t.rows.map((r) => `<tr>${t.columns.map((c) => `<td class="${cls(c)}">${showValue(r[c.key], c.type)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

/** Draws the box into `host`. onDone() is called after something was changed or asked for. */
export async function mountPrompt(host, { onDone } = {}) {
  let info;
  try { info = (await agentApi.promptInfo()).data; } catch { host.hidden = true; return; }
  if (!host.isConnected) return;
  host.hidden = false;
  const off = info.off ? 'disabled' : '';
  const note = info.off || `I can answer questions and prepare supported changes. Changes show the old and new value first, then wait for your approval.${info.gemini ? ' Other requests are interpreted by the language service; it receives your sentence and table/action names, never HR records.' : ' The language service is off, so only requests recognized locally are available.'}`;
  host.innerHTML = `<form class="pb-form"><label for="pb-text">Ask or tell the agents</label>
      <div class="pb-line"><input id="pb-text" class="input-control" maxlength="500" autocomplete="off" placeholder="For example: ${esc(info.examples[0])}" ${off}>
        <button class="btn btn-primary" ${off}>Ask</button></div></form>
    <p class="pb-note">${esc(note)}</p>
    ${info.off ? '' : '<div class="pb-chips" data-pb="chips"></div>'}
    <div class="pb-answer" aria-live="polite" hidden></div>`;
  if (info.off) return;
  const form = host.querySelector('form'), input = host.querySelector('input'), button = form.querySelector('button'), box = host.querySelector('.pb-answer');
  let followUpText = '';
  const chips = () => {
    const row = (title, list) => (list.length ? `<div><small>${title}</small>${list.map((t) => `<button type="button" class="pb-chip" data-prompt="${esc(t)}">${esc(t)}</button>`).join('')}</div>` : '');
    host.querySelector('[data-pb="chips"]').innerHTML = row('You asked lately', info.last) + row('Try', info.examples.filter((t) => !info.last.includes(t)));
  };
  const close = () => { box.hidden = true; box.innerHTML = ''; input.focus(); };
  const head = (a, title) => `<header class="pb-head"><div><h4>${esc(title)}</h4><small>${esc(a.agent_name)}</small></div><button type="button" class="pb-x" data-pb="close" aria-label="Close the answer"><i class="fa-solid fa-xmark"></i></button></header>`;

  const show = (a) => {
    if (a.kind === 'card') {
      box.innerHTML = '<div></div>';
      renderCard(box.firstElementChild, a.card, { onDone, onClose: close });
    } else if (a.kind === 'table') {
      box.innerHTML = `${head(a, a.title)}${tableHTML(a)}
        <p class="pb-note">${a.more ? `Showing the first ${a.count} rows.` : `${a.count} ${a.count === 1 ? 'row' : 'rows'}.`}</p>
        <details class="pb-how"><summary>How I got this</summary><p>${esc(a.how)}</p><p>Looked at: ${esc(a.read)}.</p><pre>${esc(a.sql)}</pre></details>`;
    } else if (a.kind === 'choose') {
      box.innerHTML = `${head(a, a.text)}<div class="pb-options">${a.options.map((o) => `<button type="button" class="pb-option" data-prompt="${esc(o.prompt)}"><b>${esc(o.label)}</b>${o.sub ? `<small>${esc(o.sub)}</small>` : ''}</button>`).join('')}</div>`;
    } else if (a.kind === 'ask') {
      box.innerHTML = `${head(a, 'One more detail')}<p>${esc(a.text)}</p><form class="pb-followup"><div class="pb-line"><input class="input-control" name="answer" maxlength="300" autocomplete="off" aria-label="Your answer" placeholder="Type your answer"><button class="btn btn-primary">Continue</button></div></form>`;
    } else {
      box.innerHTML = `${head(a, a.title || (a.refused ? 'Not possible' : 'Answer'))}<p>${esc(a.text)}</p>${a.page ? `<a class="btn btn-secondary" href="${esc(a.page)}">${esc(a.label)}</a>` : ''}`;
    }
  };

  const ask = async (text) => {
    if (button.disabled || !text.trim()) { input.focus(); return; }
    input.value = text;
    followUpText = text;
    button.disabled = true;
    box.hidden = false;
    box.innerHTML = '<p class="pb-wait"><i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i> Looking that up</p>';
    try {
      show((await agentApi.askPrompt(text)).data);
      // sentences about passwords are not kept, here either
      if (!/pass\s?(word|code)|pwd/i.test(text)) { info.last = [text, ...info.last.filter((t) => t !== text)].slice(0, 5); chips(); }
    } catch (err) {
      box.innerHTML = `<p class="ap-error" role="alert">${esc(err.message || 'That didn’t work. Please try again.')}</p>`;
    } finally { button.disabled = false; }
  };
  box.addEventListener('submit', (e) => {
    const follow = e.target.closest('.pb-followup');
    if (!follow) return;
    e.preventDefault();
    const answer = new FormData(follow).get('answer')?.toString().trim();
    if (answer) ask(`${followUpText}, ${answer}`);
  });
  form.addEventListener('submit', (e) => { e.preventDefault(); ask(input.value); });
  host.addEventListener('click', (e) => {
    const p = e.target.closest('[data-prompt]');
    if (p) ask(p.dataset.prompt);
    if (e.target.closest('[data-pb="close"]')) close();
  });
  chips();
}
