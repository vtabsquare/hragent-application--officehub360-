// supervisorUI.js - premium presentation layer for the Supervisor Agent.
// Pure UI: renders its own elements on top of the app and never touches app DOM or styles.

import { state } from '../state.js';
import { present, withdraw } from './agentAssistant.js';
import { AGENT_LOOK } from './agentGuides.js';

const esc = (v = '') => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const TONES = {
  brand: ['#6366f1', '#8b5cf6'], good: ['#10b981', '#14b8a6'], warn: ['#f59e0b', '#f97316'],
  bad: ['#ef4444', '#ec4899'], info: ['#0ea5e9', '#6366f1'],
};

function styles() {
  if (document.getElementById('sv-styles')) return;
  const st = document.createElement('style');
  st.id = 'sv-styles';
  st.textContent = `
.sv-root{--a:#6366f1;--b:#8b5cf6;--ink:#0f172a;--sub:#52607a;--mute:#94a3b8;--bg:rgba(255,255,255,.92);--soft:rgba(99,102,241,.06);--line:rgba(15,23,42,.08);font-family:Inter,system-ui,sans-serif;color:var(--ink)}
[data-theme="dark"] .sv-root{--ink:#f1f5f9;--sub:#b6c2d9;--mute:#7c8aa5;--bg:rgba(17,24,46,.92);--soft:rgba(148,163,184,.1);--line:rgba(148,163,184,.16)}
.sv-root *{box-sizing:border-box}
.sv-veil{position:fixed;inset:0;z-index:2147483200;display:grid;place-items:center;padding:18px;background:radial-gradient(900px 500px at 50% 40%,rgba(79,70,229,.28),rgba(2,6,23,.62));backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);opacity:0;transition:opacity .35s}
.sv-veil.in{opacity:1}
.sv-card{position:relative;width:min(448px,100%);max-height:calc(100vh - 36px);overflow:auto;border-radius:28px;background:var(--bg);box-shadow:0 40px 90px -24px rgba(15,10,60,.65),inset 0 0 0 1px rgba(255,255,255,.14);padding:30px 28px 22px;text-align:center;transform:translateY(26px) scale(.94);transition:transform .55s cubic-bezier(.18,.9,.24,1.22)}
.sv-veil.in .sv-card{transform:none}
.sv-card::before{content:"";position:absolute;left:0;right:0;top:0;height:150px;background:radial-gradient(320px 150px at 50% 0,color-mix(in srgb,var(--a) 28%,transparent),transparent 75%);pointer-events:none}
.sv-orb{position:relative;width:84px;height:84px;margin:0 auto 16px;display:grid;place-items:center}
.sv-orb::before,.sv-orb::after{content:"";position:absolute;inset:0;border-radius:50%}
.sv-orb::before{background:conic-gradient(from 0deg,var(--a),var(--b),transparent 70%,var(--a));animation:sv-spin 3.2s linear infinite;-webkit-mask:radial-gradient(circle,transparent 62%,#000 63%);mask:radial-gradient(circle,transparent 62%,#000 63%)}
.sv-orb::after{box-shadow:0 0 0 0 color-mix(in srgb,var(--a) 45%,transparent);animation:sv-pulse 2.2s ease-out infinite}
.sv-core{width:62px;height:62px;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:24px;background:linear-gradient(140deg,var(--a),var(--b));box-shadow:0 14px 30px -10px var(--a)}
@keyframes sv-spin{to{transform:rotate(360deg)}}
@keyframes sv-pulse{0%{box-shadow:0 0 0 0 color-mix(in srgb,var(--a) 40%,transparent)}100%{box-shadow:0 0 0 22px transparent}}
.sv-eyebrow{display:inline-flex;align-items:center;gap:6px;font-size:10.5px;font-weight:800;letter-spacing:.16em;text-transform:uppercase;color:var(--a);background:color-mix(in srgb,var(--a) 11%,transparent);padding:5px 11px;border-radius:999px}
.sv-card h3{margin:14px 0 8px;font-size:22px;line-height:1.28;letter-spacing:-.02em;font-weight:750;color:var(--ink)}
.sv-card p{margin:0 auto;max-width:360px;font-size:14px;line-height:1.6;color:var(--sub)}
.sv-facts{display:flex;gap:8px;margin:18px 0 0}
.sv-fact{flex:1;min-width:0;background:var(--soft);border:1px solid var(--line);border-radius:14px;padding:10px 6px}
.sv-fact b{display:block;font-size:15px;font-weight:750;font-variant-numeric:tabular-nums;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--ink)}
.sv-fact span{font-size:11px;color:var(--mute)}
.sv-bars{display:flex;gap:8px;margin-top:14px;padding:12px 10px 8px;border:1px solid var(--line);border-radius:16px;background:var(--soft)}
.sv-bar{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;gap:5px}
.sv-bar em{font-style:normal;font-size:10.5px;font-weight:700;color:var(--sub);font-variant-numeric:tabular-nums}
.sv-bar span{font-size:11px;color:var(--mute)}.sv-bar.now span{color:var(--a);font-weight:800}
.sv-track{width:100%;max-width:26px;height:62px;display:flex;align-items:flex-end;border-radius:8px;background:color-mix(in srgb,var(--a) 9%,transparent);overflow:hidden}
.sv-track i{display:block;width:100%;border-radius:8px;background:linear-gradient(180deg,var(--b),var(--a));transform-origin:bottom;animation:sv-grow .6s cubic-bezier(.2,.9,.3,1.1) both}
@keyframes sv-grow{from{transform:scaleY(0)}to{transform:none}}
.sv-list{margin-top:10px;display:flex;flex-direction:column;gap:2px;text-align:left}
.sv-list div{display:flex;justify-content:space-between;gap:12px;padding:5px 4px;font-size:12.5px;color:var(--sub);border-bottom:1px solid var(--line)}
.sv-list div:last-child{border-bottom:0}.sv-list span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.sv-list b{flex:none;color:var(--ink);font-variant-numeric:tabular-nums}
.sv-choices{display:flex;flex-direction:column;gap:8px;margin-top:18px;text-align:left}
.sv-choice{display:flex;align-items:center;gap:11px;width:100%;border:1px solid var(--line);background:var(--soft);border-radius:15px;padding:11px 13px;cursor:pointer;font:inherit;text-align:left;color:var(--ink);transition:transform .18s,border-color .18s,background .18s;animation:sv-rise .4s both}
.sv-choice:hover,.sv-choice:focus-visible{transform:translateX(3px);border-color:var(--a);background:color-mix(in srgb,var(--a) 10%,transparent);outline:none}
.sv-choice[hidden]{display:none}.sv-choice:disabled{cursor:default;opacity:.45}.sv-choice.busy{opacity:1;border-color:var(--a)}
.sv-choices.many{max-height:min(310px,38vh);overflow-y:auto;padding:2px 4px 2px 2px;margin-top:8px;scrollbar-width:thin}.sv-choices.many .sv-choice{flex:none}
.sv-search{width:100%;box-sizing:border-box;margin-top:16px;border:1px solid var(--line);background:var(--soft);color:var(--ink);border-radius:13px;padding:10px 13px;font:inherit;font-size:13.5px}.sv-search:focus{outline:2px solid var(--a);outline-offset:1px}
.sv-choice i.lead{width:32px;height:32px;flex:none;border-radius:10px;display:grid;place-items:center;color:var(--a);background:color-mix(in srgb,var(--a) 14%,transparent)}
.sv-choice div{flex:1;min-width:0}.sv-choice b{display:block;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.sv-choice small{font-size:11.5px;color:var(--mute)}
@keyframes sv-rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.sv-actions{display:flex;flex-direction:column;gap:6px;margin-top:20px}
.sv-btn{border:0;border-radius:15px;padding:14px 18px;font:700 14px Inter,system-ui,sans-serif;cursor:pointer;display:flex;align-items:center;justify-content:center;gap:9px;transition:transform .15s,filter .15s,box-shadow .2s}
.sv-btn:focus-visible{outline:3px solid color-mix(in srgb,var(--a) 55%,transparent);outline-offset:2px}
.sv-btn.primary{color:#fff;background:linear-gradient(135deg,var(--a),var(--b));box-shadow:0 14px 28px -12px var(--a)}
.sv-btn.primary:hover{transform:translateY(-1px);filter:brightness(1.07)}.sv-btn.primary:disabled{cursor:progress;filter:saturate(.7)}
.sv-btn.ghost{background:transparent;color:var(--sub);padding:11px}.sv-btn.ghost:hover{background:var(--soft);color:var(--ink)}
.sv-foot{margin-top:10px;font-size:11px;color:var(--mute)}
#agent-toast-stack{position:fixed;top:92px;right:20px;z-index:2147483000;display:flex;flex-direction:column;align-items:flex-end;gap:12px;width:min(400px,calc(100vw - 32px));pointer-events:none}
.sv-toast{width:100%}
.sv-toast{pointer-events:auto;flex:none;position:relative;border-radius:20px;background:var(--bg);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);border:1px solid var(--line);box-shadow:0 22px 48px -18px rgba(15,23,42,.42);padding:15px 16px;transform:translateX(30px) scale(.96);opacity:0;transition:transform .5s cubic-bezier(.18,.9,.24,1.2),opacity .3s}
.sv-toast.in{transform:none;opacity:1}.sv-toast.out{transform:translateX(34px);opacity:0}
.sv-row{display:flex;gap:12px;align-items:flex-start}
.sv-ico{width:40px;height:40px;flex:none;border-radius:13px;display:grid;place-items:center;color:#fff;font-size:16px;background:linear-gradient(140deg,var(--a),var(--b));box-shadow:0 10px 20px -10px var(--a)}
.sv-main{flex:1;min-width:0}
.sv-kicker{font-size:10.5px;font-weight:800;letter-spacing:.13em;text-transform:uppercase;color:var(--a)}
.sv-title{margin:3px 0 3px;font-size:14.5px;font-weight:700;line-height:1.35;color:var(--ink)}
.sv-text{margin:0;font-size:12.5px;line-height:1.55;color:var(--sub)}
.sv-close{border:0;background:transparent;color:var(--mute);width:28px;height:28px;border-radius:9px;cursor:pointer;flex:none}.sv-close:hover{background:var(--soft);color:var(--ink)}
.sv-toast .sv-facts{margin-top:12px}.sv-toast .sv-fact{text-align:center;padding:8px 4px}.sv-toast .sv-fact b{font-size:13.5px}
.sv-toast .sv-actions{flex-direction:row;margin-top:12px}.sv-toast .sv-btn{padding:10px 14px;font-size:12.5px;border-radius:12px}
.sv-dock{position:fixed;right:98px;bottom:30px;z-index:2147481000}
/* demo recording: brain button hidden, its code still runs. Delete the next line to bring it back */
#sv-dock{display:none!important}
.sv-fab{width:48px;height:48px;border-radius:17px;border:0;cursor:pointer;color:#fff;font-size:18px;background:linear-gradient(140deg,#312e81,#6366f1 60%,#8b5cf6);box-shadow:0 16px 30px -12px rgba(79,70,229,.8);transition:transform .2s}
.sv-fab:hover{transform:translateY(-2px) scale(1.04)}
.sv-badge{position:absolute;top:-6px;right:-6px;min-width:19px;height:19px;border-radius:10px;background:#ef4444;color:#fff;font:800 11px/19px Inter,system-ui,sans-serif;text-align:center;border:2px solid #fff}
.sv-panel{position:absolute;right:0;bottom:60px;width:min(320px,calc(100vw - 40px));border-radius:22px;background:var(--bg);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);border:1px solid var(--line);box-shadow:0 30px 60px -22px rgba(15,23,42,.5);padding:16px;animation:sv-rise .3s both}
.sv-panel h4{margin:0 0 2px;font-size:14px;color:var(--ink)}.sv-panel>p{margin:0 0 10px;font-size:11.5px;color:var(--mute)}
.sv-line{display:flex;align-items:center;gap:10px;width:100%;border:0;background:transparent;padding:9px 6px;border-radius:12px;cursor:pointer;text-align:left;font:inherit;color:var(--ink)}
.sv-line:hover{background:var(--soft)}
.sv-line i{width:28px;height:28px;border-radius:9px;display:grid;place-items:center;font-size:12px;color:var(--a);background:color-mix(in srgb,var(--a) 13%,transparent);flex:none}
.sv-line b{display:block;font-size:12.5px}.sv-line small{font-size:11px;color:var(--mute)}
.sv-card{scrollbar-width:none}
@media (max-height:900px){.sv-card{padding-top:20px;padding-bottom:16px}.sv-orb{width:62px;height:62px;margin-bottom:10px}.sv-core{width:46px;height:46px;font-size:18px}.sv-card h3{margin:10px 0 6px;font-size:19px}.sv-choices{margin-top:12px;gap:6px}.sv-choice{padding:8px 11px}.sv-actions{margin-top:12px}.sv-actions .sv-btn.primary{padding:12px}}
@media (max-width:640px){.sv-dock{right:92px;bottom:24px}.sv-card{padding:24px 18px 18px}.sv-card h3{font-size:19px}}
@media (prefers-reduced-motion:reduce){.sv-root *,.sv-root *::before,.sv-root *::after,.sv-veil,.sv-card,.sv-toast{animation:none!important;transition:none!important}}
`;
  document.head.appendChild(st);
}

const tone = (el, name) => {
  const [a, b] = TONES[name] || TONES.brand;
  el.style.setProperty('--a', a);
  el.style.setProperty('--b', b);
};

const factsHTML = (facts) => (facts?.length
  ? `<div class="sv-facts">${facts.map((f) => `<div class="sv-fact"><b title="${esc(f.value)}">${esc(f.value)}</b><span>${esc(f.label)}</span></div>`).join('')}</div>` : '');

// one bar per day: value drives the height, `text` is the visible label
const barsHTML = (bars) => {
  if (!bars?.length) return '';
  const max = Math.max(8 * 3600, ...bars.map((b) => b.value));
  return `<div class="sv-bars">${bars.map((b, i) => `<div class="sv-bar${b.highlight ? ' now' : ''}">
    <em>${esc(b.text)}</em><div class="sv-track"><i style="height:${Math.round((b.value / max) * 100)}%;animation-delay:${0.1 + i * 0.07}s"></i></div><span>${esc(b.label)}</span></div>`).join('')}</div>`;
};

const next = (fn) => requestAnimationFrame(() => requestAnimationFrame(fn));

let openDialog = null;
export const isDialogOpen = () => !!openDialog;

// ---- nothing pops up uninvited: the agent first says hello in a small nudge, and the person opens it
const WAIT_MS = 4 * 60000;
const LATER_MS = 60 * 60000;
const speaker = (kicker) => {
  const [who, agent] = /attendance/i.test(kicker) ? ['Attendance agent', 'attendance'] : /time tracker/i.test(kicker) ? ['Time Tracker agent', 'timesheet']
    : /timesheet/i.test(kicker) ? ['Timesheet agent', 'timesheet'] : /leave/i.test(kicker) ? ['Leave agent', 'leave']
      : /project|task/i.test(kicker) ? ['Project agent', 'project'] : /permission/i.test(kicker) ? ['Permission agent', 'permission'] : ['Supervisor', 'supervisor'];
  const [, icon, c1, c2] = AGENT_LOOK[agent];
  return { name: who, icon, c1, c2, person: String(state.user?.name || '').trim().split(/\s+/)[0] || '' };
};

/** Nudge first, dialog when opened. Left alone (or no longer true, see `still`), it counts as dismissed. */
function nudgeThenDialog({ topic, still, nudge, hello, openLabel, quick, ...opts }) {
  const key = `d:${topic}`;
  return new Promise((resolve) => {
    const since = Date.now();
    const end = (result) => { clearInterval(watch); resolve(result); };
    const watch = setInterval(() => {
      if (Date.now() - since < WAIT_MS && (!still || still())) return;
      withdraw(key);
      end('dismiss');
    }, 3000);
    let picked = 'dismiss';
    const answers = quick?.map((q) => ({ ...q, run: async () => { clearInterval(watch); picked = q.id; return q.run?.(); } }));
    present({ ...speaker(opts.eyebrow || ''), key, topic, nudge, hello, openLabel, quick: answers, onAnswered: () => end(picked), rank: 0, onSnooze: () => end('dismiss'),
      openWith: async () => { clearInterval(watch); resolve(await showDialog(opts)); } });
  });
}

/**
 * Centered conversation card from the Supervisor.
 * Resolves with 'primary' | 'secondary' | 'dismiss' | the chosen choice id.
 * `onPrimary` may be async; its progress is shown on the button.
 * `onChoice(id)` may be async too: the picked row shows its progress and the card closes when it is done.
 * With `quick` the question is answered on the nudge itself; its result is the answer's id.
 * With `topic` ("starting your day") the agent nudges first and the card opens when the person asks for it.
 */
export function showDialog({ tone: t = 'brand', icon = 'fa-brain', eyebrow = 'Supervisor Agent', title, message, facts, bars, lines, choices,primary, secondary, onPrimary, busyLabel = 'Working…', footnote, topic, still, onChoice, search, nudge, hello, openLabel, quick }) {
  if (topic) return nudgeThenDialog({ topic, still, tone: t, icon, eyebrow, title, message, facts, bars, lines, choices, primary, secondary, onPrimary, busyLabel, footnote, onChoice, search, nudge, hello, openLabel, quick });
  if (openDialog) return Promise.resolve('dismiss');
  styles();
  return new Promise((resolve) => {
    const veil = document.createElement('div');
    veil.className = 'sv-root sv-veil';
    tone(veil, t);
    veil.innerHTML = `
      <div class="sv-card" role="dialog" aria-modal="true" aria-label="${esc(title)}">
        <div class="sv-orb"><div class="sv-core"><i class="fa-solid ${esc(icon)}"></i></div></div>
        <span class="sv-eyebrow"><i class="fa-solid fa-wand-magic-sparkles"></i>${esc(eyebrow)}</span>
        <h3>${esc(title)}</h3>
        <p>${esc(message)}</p>
        ${factsHTML(facts)}
        ${barsHTML(bars)}
        ${lines?.length ? `<div class="sv-list">${lines.map((l) => `<div><span title="${esc(l.title)}">${esc(l.title)}</span><b>${esc(l.value)}</b></div>`).join('')}</div>` : ''}
        ${search && choices?.length ? `<input class="sv-search" type="search" placeholder="${esc(search)}" aria-label="${esc(search)}">` : ''}
        ${choices?.length ? `<div class="sv-choices${search ? ' many' : ''}">${choices.map((c, i) => `
          <button class="sv-choice" data-choice="${esc(c.id)}" style="animation-delay:${0.08 + Math.min(i, 6) * 0.06}s">
            <i class="fa-solid ${esc(c.icon || 'fa-list-check')} lead"></i>
            <div><b>${esc(c.title)}</b><small>${esc(c.subtitle || '')}</small></div>
            <i class="fa-solid fa-arrow-right" style="color:var(--mute)"></i>
          </button>`).join('')}</div>` : ''}
        <div class="sv-actions">
          ${primary ? `<button class="sv-btn primary" data-act="primary">${esc(primary)}</button>` : ''}
          ${secondary ? `<button class="sv-btn ghost" data-act="secondary">${esc(secondary)}</button>` : ''}
        </div>
        ${footnote ? `<div class="sv-foot"><i class="fa-solid fa-shield-halved"></i> ${esc(footnote)}</div>` : ''}
      </div>`;
    const previousFocus = document.activeElement;
    let busy = false;
    const close = (result) => {
      if (!openDialog) return;
      openDialog = null;
      document.removeEventListener('keydown', onKey);
      veil.classList.remove('in');
      setTimeout(() => veil.remove(), 350);
      try { previousFocus?.focus?.(); } catch { /* ignore */ }
      resolve(result);
    };
    const onKey = (e) => { if (e.key === 'Escape' && !busy) close('dismiss'); };
    veil.addEventListener('click', async (e) => {
      // keep the app's body-level click delegation out of the dialog
      e.stopPropagation();
      if (busy) return;
      const choice = e.target.closest('[data-choice]');
      if (choice && !onChoice) return close(choice.dataset.choice);
      if (choice) {
        busy = true;
        veil.querySelectorAll('button,input').forEach((b) => { b.disabled = true; });
        choice.classList.add('busy');
        choice.querySelector('small').textContent = busyLabel;
        choice.querySelector('i:last-child').className = 'fa-solid fa-circle-notch fa-spin';
        try { await onChoice(choice.dataset.choice); } catch (err) { console.warn('[SUPERVISOR] action failed', err); }
        busy = false;
        return close(choice.dataset.choice);
      }
      const act = e.target.closest('[data-act]');
      if (!act) { if (e.target === veil) close('dismiss'); return; }
      if (act.dataset.act === 'primary' && onPrimary) {
        busy = true;
        act.disabled = true;
        act.innerHTML = `<i class="fa-solid fa-circle-notch fa-spin"></i> ${esc(busyLabel)}`;
        try { await onPrimary(); } catch (err) { console.warn('[SUPERVISOR] action failed', err); }
        busy = false;
      }
      close(act.dataset.act);
    });
    document.addEventListener('keydown', onKey);
    veil.querySelector('.sv-search')?.addEventListener('input', (e) => {
      const q = e.target.value.trim().toLowerCase();
      veil.querySelectorAll('.sv-choice').forEach((c) => { c.hidden = !c.textContent.toLowerCase().includes(q); });
    });
    document.body.appendChild(veil);
    openDialog = { close };
    next(() => { veil.classList.add('in'); veil.querySelector('.sv-btn.primary, .sv-choice')?.focus(); });
  });
}

function stack() {
  let el = document.getElementById('agent-toast-stack');
  if (!el) {
    el = document.createElement('div');
    el.id = 'agent-toast-stack';
    el.setAttribute('aria-live', 'polite');
    document.body.appendChild(el);
  }
  return el;
}

/** A message with something to do (`action`) arrives as an agent nudge; a plain tip slides in as a small card. */
export function showToast({ tone: t = 'info', icon = 'fa-brain', kicker = 'Supervisor', title, message, facts, action, onAction, onSeen, duration = 14000, key, topic, lead }) {
  if (action) {
    const id = `t:${key || title}`;
    const later = () => setTimeout(() => showToast({ tone: t, icon, kicker, title, message, facts, action, onAction, onSeen, duration, key, topic, lead }), LATER_MS);
    present({ ...speaker(kicker), key: id, topic: topic || title, title, body: message, facts, lead: lead || 'Shall I take you there?', rank: t === 'bad' ? 1 : 2, onSnooze: later,
      options: [
        { main: true, icon: 'fa-location-arrow', label: action, run: (ui) => { ui.close(); onSeen?.(); onAction?.(); } },
        { icon: 'fa-check', label: 'Got it, thanks', run: (ui) => { onSeen?.(); ui.close(); } },
        { icon: 'fa-bell', label: 'Remind me in an hour', run: (ui) => { later(); ui.close(); } },
      ] });
    return;
  }
  // a plain tip: the same agent nudge as everything else, which leaves by itself after `duration`
  present({ ...speaker(kicker), key: `n:${key || title}`, note: true, topic: topic || title, title, body: message, facts,
    lead: lead || 'Here is what I noticed.', duration, onSeen, rank: t === 'bad' ? 1 : 2 });
}

/** The older slide-in card, kept for callers that need it. */
export function showPlainToast({ tone: t = 'info', icon = 'fa-brain', kicker = 'Supervisor', title, message, facts, action, onAction, duration = 14000, key }) {
  styles();
  const host = stack();
  if (key && host.querySelector(`[data-key="${CSS.escape(key)}"]`)) return;
  const el = document.createElement('div');
  el.className = 'sv-root sv-toast';
  el.setAttribute('role', 'status');
  if (key) el.dataset.key = key;
  tone(el, t);
  el.innerHTML = `
    <div class="sv-row">
      <div class="sv-ico"><i class="fa-solid ${esc(icon)}"></i></div>
      <div class="sv-main">
        <div class="sv-kicker">${esc(kicker)}</div>
        <div class="sv-title">${esc(title)}</div>
        ${message ? `<p class="sv-text">${esc(message)}</p>` : ''}
      </div>
      <button class="sv-close" aria-label="Dismiss"><i class="fa-solid fa-xmark"></i></button>
    </div>
    ${factsHTML(facts)}
    ${action ? `<div class="sv-actions"><button class="sv-btn primary">${esc(action)} <i class="fa-solid fa-arrow-right"></i></button></div>` : ''}`;
  let timer = null;
  const close = () => {
    clearTimeout(timer);
    el.classList.add('out');
    setTimeout(() => el.remove(), 320);
  };
  const arm = () => { if (duration) timer = setTimeout(close, duration); };
  el.addEventListener('click', (e) => e.stopPropagation());
  el.addEventListener('mouseenter', () => clearTimeout(timer));
  el.addEventListener('mouseleave', arm);
  el.querySelector('.sv-close').addEventListener('click', close);
  el.querySelector('.sv-btn')?.addEventListener('click', () => { close(); onAction?.(); });
  host.appendChild(el);
  next(() => el.classList.add('in'));
  arm();
}

/** Floating Supervisor button with a "today" panel. `getItems` returns the current checklist. */
export function mountDock(getItems) {
  styles();
  document.getElementById('sv-dock')?.remove();
  const dock = document.createElement('div');
  dock.id = 'sv-dock';
  dock.className = 'sv-root sv-dock';
  dock.innerHTML = '<button class="sv-fab" aria-label="Supervisor Agent" title="Supervisor Agent"><i class="fa-solid fa-brain"></i></button>';
  const fab = dock.querySelector('.sv-fab');
  let panel = null;
  const closePanel = () => { panel?.remove(); panel = null; };
  const openPanel = () => {
    const items = getItems();
    panel = document.createElement('div');
    panel.className = 'sv-panel';
    panel.innerHTML = `<h4>Supervisor Agent</h4><p>What needs your attention</p>
      ${items.map((it, i) => `<button class="sv-line" data-i="${i}"><i class="fa-solid ${esc(it.icon)}"></i><div><b>${esc(it.title)}</b><small>${esc(it.subtitle || '')}</small></div></button>`).join('')}`;
    panel.querySelectorAll('[data-i]').forEach((b) => b.addEventListener('click', () => { closePanel(); items[Number(b.dataset.i)].run?.(); }));
    dock.appendChild(panel);
  };
  dock.addEventListener('click', (e) => e.stopPropagation());
  fab.addEventListener('click', () => (panel ? closePanel() : openPanel()));
  document.addEventListener('click', closePanel);
  document.body.appendChild(dock);
  return {
    setBadge(n) {
      dock.querySelector('.sv-badge')?.remove();
      if (n > 0) dock.insertAdjacentHTML('beforeend', `<span class="sv-badge">${n > 9 ? '9+' : n}</span>`);
    },
  };
}
