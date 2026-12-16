// agentAssistant.js - how the VTAB Agents talk to a person, in four steps:
//   1. nudge   a small animated "Hey Asha, the Timesheet agent has a message about your timesheet"
//   2. panel   opened by the person: what happened, the facts, and what the agent can do about it
//   3. guide   takes them to the right page, points at the problem and lists the steps
//   4. check   looks at the data again and says honestly whether it is fixed
// Presentation only: what each choice does is decided by the caller (features/agentNotifications.js).
import { watchSaves } from './agentSpots.js';

const esc = (v = '') => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const calm = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const wait = (ms) => new Promise((r) => setTimeout(r, calm() ? Math.min(ms, 60) : ms));
const frame = (fn) => requestAnimationFrame(() => requestAnimationFrame(fn));
const COLLAPSE_MS = 14000;
const QUICK_MS = 45000; // a question waits a little longer for its answer

const items = [];          // waiting views, most urgent first
let working = false;       // an answer given on the nudge itself is being carried out
let nudge = null, nudgeFor = '', collapseTimer = 0, panel = null, coach = null;

// ================================================================== styles
function styles() {
  if (document.getElementById('aa-styles')) return;
  const st = document.createElement('style');
  st.id = 'aa-styles';
  st.textContent = `
#agent-toast-stack{position:fixed;top:92px;right:20px;z-index:2147483000;display:flex;flex-direction:column;align-items:flex-end;gap:12px;width:min(400px,calc(100vw - 32px));pointer-events:none}
.aa{--c1:#6366f1;--c2:#a855f7;--ink:#0f172a;--sub:#475569;--mute:#64748b;--card:rgba(255,255,255,.94);--solid:#fff;--soft:#f4f6fb;--line:rgba(15,23,42,.09);--act:#4f46e5;color:var(--ink);font:400 14px/1.5 Inter,system-ui,sans-serif;text-align:left}
[data-theme=dark] .aa,.dark-theme .aa{--ink:#f1f5f9;--sub:#c3cee0;--mute:#94a3b8;--card:rgba(19,26,46,.95);--solid:#18213a;--soft:#202b47;--line:rgba(148,163,184,.2);--act:#a5b4fc;color-scheme:dark}
.aa *{box-sizing:border-box}.aa p,.aa h3,.aa ol,.aa ul{margin:0;padding:0}.aa button{font-family:inherit}
.aa button:focus-visible,.aa input:focus-visible,.aa select:focus-visible{outline:3px solid color-mix(in srgb,var(--c1) 55%,transparent);outline-offset:2px}

/* orb: the agent's face */
.aa-orb{position:relative;width:52px;height:52px;flex:none;border:0;padding:0;background:none;border-radius:50%;display:grid;place-items:center;color:#fff;isolation:isolate}
.aa-orb::before{content:"";position:absolute;inset:-5px;z-index:-2;border-radius:46% 54% 58% 42%/52% 44% 56% 48%;background:conic-gradient(from 0deg,var(--c1),var(--c2),#38bdf8,var(--c1));filter:blur(7px);opacity:.75;animation:aa-spin 6s linear infinite,aa-blob 5s ease-in-out infinite}
.aa-orb::after{content:"";position:absolute;inset:0;z-index:-1;border-radius:50%;background:radial-gradient(circle at 32% 26%,rgba(255,255,255,.6),transparent 42%),linear-gradient(140deg,var(--c1),var(--c2));box-shadow:inset 0 -6px 14px rgba(15,10,60,.28)}
.aa-orb i{font-size:19px;filter:drop-shadow(0 1px 2px rgba(15,10,60,.35))}
.aa-orb.big{width:64px;height:64px}.aa-orb.big i{font-size:24px}
.aa-orb.busy::before{animation-duration:1.1s,1.6s}
.aa-orb.done{--c1:#059669;--c2:#34d399}.aa-orb.done i{animation:aa-pop .5s cubic-bezier(.2,1.6,.4,1)}
.aa-count{position:absolute;top:-5px;right:-5px;min-width:20px;height:20px;padding:0 5px;border-radius:10px;background:#dc2626;color:#fff;font-size:11.5px;font-weight:700;line-height:20px;box-shadow:0 0 0 2px var(--solid)}
@keyframes aa-spin{to{rotate:360deg}}
@keyframes aa-blob{50%{border-radius:56% 44% 42% 58%/44% 56% 46% 54%;scale:1.07}}
@keyframes aa-pop{from{scale:.2;opacity:0}}

/* typing dots */
.aa-dots{display:inline-flex;gap:5px;padding:5px 2px}
.aa-dots i{width:8px;height:8px;border-radius:50%;background:linear-gradient(140deg,var(--c1),var(--c2));animation:aa-dot 1.1s ease-in-out infinite}
.aa-dots i:nth-child(2){animation-delay:.14s}.aa-dots i:nth-child(3){animation-delay:.28s}
@keyframes aa-dot{0%,65%,100%{transform:none;opacity:.45}32%{transform:translateY(-6px);opacity:1}}

/* 1. nudge */
.aa-nudge{pointer-events:auto;order:-1;position:relative;width:100%;display:flex;align-items:flex-start;gap:14px;padding:16px;border-radius:24px;background:var(--card);backdrop-filter:blur(18px) saturate(1.4);-webkit-backdrop-filter:blur(18px) saturate(1.4);box-shadow:0 24px 50px -18px color-mix(in srgb,var(--c1) 45%,rgba(15,23,42,.35)),0 2px 8px rgba(15,23,42,.06);transform:translateX(40px) scale(.9);opacity:0;transform-origin:100% 0;transition:transform .6s cubic-bezier(.2,1.2,.3,1),opacity .3s}
.aa-nudge::before{content:"";position:absolute;inset:0;border-radius:inherit;padding:1.5px;background:linear-gradient(110deg,var(--line) 30%,var(--c1),var(--c2),var(--line) 70%);background-size:300% 100%;animation:aa-sheen 5s linear infinite;-webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask:linear-gradient(#000 0 0) content-box exclude,linear-gradient(#000 0 0);pointer-events:none}
@keyframes aa-sheen{from{background-position:150% 0}to{background-position:-150% 0}}
.aa-nudge.in{transform:none;opacity:1}.aa-nudge.out{transform:translateX(30px) scale(.94);opacity:0;transition-duration:.25s}
.aa-say{flex:1;min-width:0}.aa-hey{font-weight:700;font-size:15px}.aa-say p{font-size:14px;color:var(--sub);text-wrap:pretty}.aa-say p b{color:var(--ink);font-weight:650}
.aa-say .w{display:inline-block;animation:aa-word .42s cubic-bezier(.2,.9,.3,1) both}
@keyframes aa-word{from{opacity:0;transform:translateY(8px);filter:blur(4px)}}
.aa-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:11px;animation:aa-word .4s .15s both}
.aa-btn{border:0;border-radius:12px;padding:9px 16px;font-size:13.5px;font-weight:650;line-height:1.3;cursor:pointer;display:inline-flex;align-items:center;gap:8px;background:var(--soft);color:var(--ink);transition:transform .15s,box-shadow .2s,background .2s}
.aa-btn:hover{transform:translateY(-1px)}.aa-btn:active{transform:scale(.97)}.aa-btn:disabled{opacity:.6;cursor:default;transform:none}
.aa-btn.main{color:#fff;background:linear-gradient(120deg,#4f46e5,#7c3aed);box-shadow:0 10px 20px -10px #4f46e5}
.aa-btn.main i{transition:transform .2s}.aa-btn.main:hover i{transform:translateX(3px)}
.aa-btn.text{background:none;color:var(--mute);padding:9px 10px}.aa-btn.text:hover{color:var(--ink)}
.aa-more{margin-left:auto;font-size:12.5px;color:var(--mute)}
.aa-nudge.mini{width:auto;padding:0;background:none;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none;border-radius:50%}.aa-nudge.mini::before,.aa-nudge.mini .aa-say{display:none}
.aa-nudge.mini .aa-orb{width:56px;height:56px;cursor:pointer;animation:aa-float 3.6s ease-in-out infinite}
@keyframes aa-float{50%{translate:0 -5px}}

/* 2. panel */
.aa-veil{position:fixed;inset:0;z-index:2147483100;display:grid;place-items:center;padding:18px;background:rgba(15,18,45,.42);backdrop-filter:blur(7px);-webkit-backdrop-filter:blur(7px);opacity:0;transition:opacity .3s}
.aa-veil.in{opacity:1}
.aa-panel{position:relative;width:min(520px,100%);max-height:calc(100vh - 36px);display:flex;flex-direction:column;border-radius:30px;background:var(--solid);box-shadow:0 50px 110px -30px rgba(15,10,60,.6);overflow:hidden;transition:transform .55s cubic-bezier(.2,1.05,.3,1),opacity .3s}
.aa-panel:focus{outline:none}
.aa-glow{position:absolute;inset:0 0 auto;height:210px;pointer-events:none;background:radial-gradient(320px 170px at 14% 0,color-mix(in srgb,var(--c1) 30%,transparent),transparent 72%),radial-gradient(300px 150px at 82% -10%,color-mix(in srgb,var(--c2) 26%,transparent),transparent 72%);animation:aa-drift 8s ease-in-out infinite alternate}
@keyframes aa-drift{to{transform:translateX(26px) scale(1.12)}}
.aa-head{position:relative;display:flex;align-items:center;gap:16px;padding:22px 22px 14px 26px}
.aa-head b{display:block;font-size:16px;font-weight:700}.aa-head small{font-size:12.5px;color:var(--mute)}.aa-head div{flex:1;min-width:0}
.aa-x{width:36px;height:36px;flex:none;border:0;border-radius:12px;background:transparent;color:var(--mute);font-size:16px;cursor:pointer}.aa-x:hover{background:var(--soft);color:var(--ink)}
.aa-flow{position:relative;overflow-y:auto;padding:4px 26px 22px;display:flex;flex-direction:column;gap:14px;scrollbar-width:thin;scrollbar-color:color-mix(in srgb,var(--mute) 55%,transparent) transparent}
.aa-flow::-webkit-scrollbar{width:8px}.aa-flow::-webkit-scrollbar-track{background:transparent}.aa-flow::-webkit-scrollbar-thumb{background:color-mix(in srgb,var(--mute) 45%,transparent);border-radius:8px}
.aa-flow>*{animation:aa-rise .5s cubic-bezier(.2,.9,.3,1) both}
@keyframes aa-rise{from{opacity:0;transform:translateY(14px)}}
.aa-flow h3{font-size:21px;font-weight:700;line-height:1.3;letter-spacing:-.015em;color:var(--ink);text-wrap:balance}.aa-flow h3+p{margin-top:6px;color:var(--sub);max-width:60ch}
.aa-lead{display:flex;gap:10px;align-items:flex-start;font-weight:600}.aa-lead i{margin-top:4px;color:var(--act)}
.aa-tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:10px}
.aa-tile{background:var(--soft);border-radius:16px;padding:11px 14px;min-width:0}.aa-tile span{display:block;font-size:12.5px;color:var(--mute)}.aa-tile b{font-weight:650;overflow-wrap:anywhere}
.aa-list{background:var(--soft);border-radius:16px;padding:12px 16px}.aa-list>span{font-size:12.5px;color:var(--mute)}.aa-list li{list-style:none;padding:6px 0;border-top:1px solid var(--line);font-size:13.5px}.aa-list li:first-child{border:0}
.aa-bars{background:var(--soft);border-radius:18px;padding:14px 16px;display:grid;gap:10px}.aa-bars>span{font-size:12.5px;color:var(--mute)}
.aa-bar{display:grid;grid-template-columns:84px 1fr 48px;align-items:center;gap:10px;font-size:13px}.aa-bar b{text-align:right;font-weight:650;font-variant-numeric:tabular-nums}
.aa-track{position:relative;height:14px;border-radius:7px;background:var(--line)}.aa-track i{position:absolute;inset:0 auto 0 0;border-radius:7px;background:linear-gradient(90deg,var(--c1) var(--ok),#f43f5e calc(var(--ok) + 1%));transform-origin:0 50%;animation:aa-grow .9s .2s cubic-bezier(.2,.9,.3,1) both}
.aa-track em{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--ink);border-radius:2px}
@keyframes aa-grow{from{transform:scaleX(0)}}
.aa-opts{display:grid;gap:9px}
.aa-opt{display:flex;align-items:center;gap:13px;width:100%;border:1px solid var(--line);border-radius:17px;background:var(--solid);color:var(--ink);padding:12px 14px;cursor:pointer;text-align:left;transition:transform .2s cubic-bezier(.2,1.4,.4,1),border-color .2s,background .2s;animation:aa-rise .45s cubic-bezier(.2,.9,.3,1) both}
.aa-opt:hover{transform:translateX(5px);border-color:var(--c1);background:color-mix(in srgb,var(--c1) 6%,var(--solid))}.aa-opt:active{transform:scale(.985)}.aa-opt:disabled{opacity:.55;cursor:default;transform:none}
.aa-opt>i:first-child{width:36px;height:36px;flex:none;border-radius:12px;display:grid;place-items:center;font-size:14.5px;background:color-mix(in srgb,var(--c1) 13%,transparent);color:var(--act)}
.aa-opt span{flex:1;min-width:0;font-weight:650}.aa-opt small{display:block;font-weight:400;font-size:12.5px;color:var(--mute)}.aa-opt .go{color:var(--mute);font-size:12px}
.aa-opt.main{border-color:transparent;color:#fff;background:linear-gradient(120deg,#4f46e5,#7c3aed);box-shadow:0 16px 28px -16px #4f46e5}.aa-opt.main small,.aa-opt.main .go{color:rgba(255,255,255,.86)}.aa-opt.main>i:first-child{background:rgba(255,255,255,.2);color:#fff}
.aa-picks{display:flex;flex-wrap:wrap;gap:8px}
.aa-pick{border:1px solid var(--line);border-radius:999px;background:var(--solid);color:var(--ink);padding:9px 15px;font-size:13.5px;font-weight:600;cursor:pointer;transition:transform .2s cubic-bezier(.2,1.4,.4,1),border-color .2s;animation:aa-rise .4s both}
.aa-pick:hover{transform:translateY(-2px);border-color:var(--c1)}.aa-pick[aria-pressed=true]{background:#4f46e5;border-color:#4f46e5;color:#fff}
.aa-field{width:100%;border:1px solid var(--line);border-radius:14px;background:var(--soft);color:var(--ink);padding:11px 14px;font:400 14px Inter,system-ui,sans-serif;margin:0}.aa-field::placeholder{color:var(--mute);opacity:1}
.aa-hint{background:color-mix(in srgb,var(--c1) 9%,transparent);border-radius:14px;padding:10px 14px;font-size:13.5px;color:var(--sub)}.aa-hint i{color:var(--act);margin-right:6px}
.aa-draft pre{white-space:pre-wrap;max-height:190px;overflow:auto;margin:8px 0;padding:12px 14px;border-radius:14px;background:var(--soft);color:var(--ink);font:400 13px/1.55 Inter,system-ui,sans-serif}.aa-draft summary{cursor:pointer;font-weight:650;color:var(--act)}
.aa-foot{font-size:12.5px;color:var(--mute)}
.aa-tag{display:inline-block;margin-left:6px;padding:1px 8px;border-radius:8px;background:#fef3c7;color:#78350f;font-size:11.5px;font-weight:600}

/* 3 and 4. guide and check */
.aa-coach{position:fixed;left:50%;bottom:26px;z-index:2147483050;width:min(440px,calc(100vw - 32px));display:flex;gap:15px;padding:17px 18px;border-radius:24px;background:var(--card);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);box-shadow:0 0 0 1px var(--line),0 30px 60px -20px color-mix(in srgb,var(--c1) 50%,rgba(15,23,42,.4));transform:translate(-50%,50px) scale(.94);opacity:0;transition:transform .6s cubic-bezier(.2,1.2,.3,1),opacity .3s}
.aa-coach.in{transform:translate(-50%,0);opacity:1}
.aa-coach b{font-size:15px;font-weight:700}.aa-coach p{color:var(--sub);font-size:13.5px}
.aa-steps{list-style:none;display:grid;gap:2px;margin-top:6px!important}
.aa-step{display:flex;gap:10px;align-items:flex-start;width:100%;border:0;background:none;color:var(--ink);padding:5px 0;text-align:left;font-size:13.5px;cursor:pointer}
.aa-step i{width:19px;height:19px;flex:none;margin-top:1px;border-radius:50%;border:2px solid var(--mute);display:grid;place-items:center;font-size:9px;color:transparent;transition:.25s cubic-bezier(.2,1.6,.4,1)}
.aa-step[aria-pressed=true]{color:var(--mute);text-decoration:line-through}.aa-step[aria-pressed=true] i{background:#059669;border-color:#059669;color:#fff;scale:1.1}
.aa-spot{position:relative;z-index:2;border-radius:10px;animation:aa-spot 1.5s ease-in-out infinite!important}
@keyframes aa-spot{0%,100%{box-shadow:0 0 0 3px #6366f1,0 0 0 4px rgba(99,102,241,.3)}50%{box-shadow:0 0 0 3px #a855f7,0 0 0 14px rgba(168,85,247,0)}}
.aa-step.now span{font-weight:650}.aa-step.now i{border-color:var(--c1);box-shadow:0 0 0 4px color-mix(in srgb,var(--c1) 18%,transparent);animation:aa-ring 1.6s ease-in-out infinite}
@keyframes aa-ring{50%{box-shadow:0 0 0 7px color-mix(in srgb,var(--c1) 6%,transparent)}}
.aa-step.pop i{animation:aa-pop .5s cubic-bezier(.2,1.6,.4,1)}
.aa-how{display:block;font-size:12px;color:var(--act);font-weight:500;text-decoration:none;margin-top:2px}.aa-how[hidden]{display:none}
.aa-prog{display:flex;align-items:center;gap:10px;margin-top:4px;font-size:12px;color:var(--mute)}.aa-prog em{font-style:normal;font-weight:700;color:var(--ink)}
.aa-meter{flex:1;height:6px;border-radius:3px;background:var(--line);overflow:hidden}.aa-meter i{display:block;height:100%;width:0;border-radius:3px;background:linear-gradient(90deg,var(--c1),var(--c2));transition:width .6s cubic-bezier(.2,.9,.3,1)}
.aa-scan{position:relative;height:4px;margin-top:10px;border-radius:2px;background:var(--line);overflow:hidden}.aa-scan i{position:absolute;inset:0 auto 0 0;width:35%;border-radius:2px;background:linear-gradient(90deg,transparent,var(--c1),var(--c2),transparent);animation:aa-scan 1.3s ease-in-out infinite}
@keyframes aa-scan{from{transform:translateX(-100%)}to{transform:translateX(300%)}}
.aa-ptr{position:fixed;left:0;top:0;z-index:2147483040;pointer-events:none;display:flex;align-items:center;gap:8px;opacity:0;transition:transform .6s cubic-bezier(.25,1.15,.35,1),opacity .3s}
.aa-ptr.in{opacity:1}
.aa-ptr-dot{position:relative;width:34px;height:34px;flex:none;border-radius:50%;display:grid;place-items:center;color:#fff;font-size:15px;background:linear-gradient(140deg,var(--c1),var(--c2));box-shadow:0 10px 24px -8px var(--c1),0 0 0 4px color-mix(in srgb,var(--c1) 22%,transparent);animation:aa-bob 1.4s ease-in-out infinite}
.aa-ptr.up .aa-ptr-dot i{rotate:180deg}
@keyframes aa-bob{50%{translate:0 -6px}}
.aa-ptr.arrive .aa-ptr-dot::after{content:"";position:absolute;inset:0;border-radius:50%;border:2px solid var(--c1);animation:aa-ripple .9s ease-out}
@keyframes aa-ripple{to{transform:scale(2.4);opacity:0}}
.aa-ptr-tip{max-width:240px;padding:7px 12px;border-radius:12px;background:var(--solid);color:var(--ink);font-size:12.5px;font-weight:600;box-shadow:0 10px 30px -10px rgba(15,23,42,.45),0 0 0 1px var(--line);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.aa-ptr-tip:empty{display:none}
.aa-burst{position:absolute;left:50%;top:50%;width:0;height:0;pointer-events:none}
.aa-step i,.aa-orb{position:relative}
.aa-burst i{position:absolute;width:6px;height:6px;margin:-3px;border-radius:2px;background:hsl(var(--h) 85% 60%);animation:aa-fly .9s cubic-bezier(.15,.8,.3,1) forwards}
@keyframes aa-fly{to{transform:translate(var(--dx),var(--dy)) rotate(220deg);opacity:0}}
.aa-note{margin-top:8px;display:flex;flex-wrap:wrap;gap:6px}.aa-note span{padding:3px 10px;border-radius:999px;background:var(--soft);font-size:12.5px;color:var(--sub)}.aa-note b{color:var(--ink);font-weight:650}
@media (max-width:520px){.aa-ptr-tip{display:none}.aa-nudge,.aa-nudge.out{transform:translateY(-18px) scale(.95)}.aa-nudge.in:not(.out){transform:none}.aa-flow{padding:4px 18px 18px}.aa-head{padding:18px 16px 12px 20px}.aa-flow h3{font-size:19px}.aa-bar{grid-template-columns:72px 1fr 44px}}
@media (prefers-reduced-motion:reduce){.aa,.aa *,.aa::before,.aa *::before,.aa *::after,.aa-spot,.aa-ptr{animation:none!important;transition-duration:.01ms!important}.aa-spot{box-shadow:0 0 0 3px #6366f1}}`;
  document.head.appendChild(st);
}

const orb = (v, cls = '', icon = v.icon) => `<span class="aa-orb ${cls}" aria-hidden="true"><i class="fa-solid ${esc(icon)}"></i></span>`;
const dots = '<span class="aa-dots" role="img" aria-label="Typing"><i></i><i></i><i></i></span>';
const paint = (el, v) => { el.style.setProperty('--c1', v.c1); el.style.setProperty('--c2', v.c2); };
const words = (html) => { let i = 0; return html.split(/( |<b>.*?<\/b>)/).filter((w) => w !== '').map((w) => (w === ' ' ? ' ' : `<span class="w" style="animation-delay:${(i++) * 45}ms">${w}</span>`)).join(''); };

function host() {
  styles();
  let el = document.getElementById('agent-toast-stack');
  if (!el) {
    el = document.createElement('div');
    el.id = 'agent-toast-stack';
    el.setAttribute('aria-live', 'polite');
    document.body.appendChild(el);
  }
  return el;
}

// ================================================================== 1. nudge
/** Adds one message. `v.key` must be unique; a message already waiting is not added twice. */
export function present(v) {
  if (items.some((x) => x.key === v.key) || panel?.view.key === v.key || coach?.view.key === v.key) return;
  const at = items.findIndex((x) => (x.rank ?? 2) > (v.rank ?? 2));
  items.splice(at < 0 ? items.length : at, 0, v);
  renderNudge();
}

/** Shows whatever waited, for example once the welcome scene has finished. */
export function resumeNudges() { renderNudge(); }

/** Takes a message away, for example when its case was closed meanwhile. */
export function withdraw(key) {
  const i = items.findIndex((x) => x.key === key);
  if (i >= 0) { items.splice(i, 1); renderNudge(); }
}
export const isPanelOpen = () => !!panel;

function dropNudge() {
  clearTimeout(collapseTimer);
  const el = nudge;
  nudge = null; nudgeFor = '';
  if (el) { el.classList.add('out'); setTimeout(() => el.remove(), 260); }
}

function renderNudge() {
  if (working) return;
  // hold the queue while the agents greet someone, or while a guide is walking them through a fix
  if (document.documentElement.dataset.aaWelcome === 'on' || coach) { dropNudge(); return; }
  const v = items[0];
  if (!v || panel) { dropNudge(); return; }
  const sig = `${v.key}|${items.length}`;
  if (nudge && nudgeFor === sig) return;
  const fresh = !nudge || nudge.dataset.key !== v.key;
  const others = items.length - 1;
  if (!fresh) { // same message, only the number waiting changed
    nudgeFor = sig;
    nudge.querySelector('.aa-count')?.remove();
    nudge.querySelector('.aa-orb').insertAdjacentHTML('beforeend', others ? `<span class="aa-count">${items.length}</span>` : '');
    const more = nudge.querySelector('.aa-more');
    if (more) more.textContent = others ? `${others} more waiting` : '';
    return;
  }
  dropNudge();
  nudgeFor = sig;
  const el = document.createElement('div');
  el.className = 'aa aa-nudge';
  el.dataset.key = v.key;
  paint(el, v);
  el.innerHTML = `<button class="aa-orb" aria-label="Show the message from the ${esc(v.name)}"><i class="fa-solid ${esc(v.icon)}"></i>${others ? `<span class="aa-count">${items.length}</span>` : ''}</button><div class="aa-say">${dots}</div>`;
  nudge = el;
  host().prepend(el);
  frame(() => el.classList.add('in'));
  el.querySelector('.aa-orb').addEventListener('click', () => (el.classList.contains('mini') ? expand(el) : openPanel()));
  el.addEventListener('mouseenter', () => clearTimeout(collapseTimer));
  el.addEventListener('mouseleave', () => arm(el));
  wait(1300).then(() => {
    if (nudge !== el) return;
    const left = items.length - 1;
    const line = v.nudge ? esc(v.nudge) : `The <b>${esc(v.name)}</b> has a message about <b>${esc(v.topic)}</b>.`;
    if (v.quick) { quickNudge(el, v, line); return; }
    if (v.note) { noteNudge(el, v); return; }
    el.querySelector('.aa-say').innerHTML = `<div class="aa-hey">${words(`Hey ${esc(v.person || 'there')}!`)}</div><p>${words(line)}</p>
      <div class="aa-row"><button class="aa-btn main" data-open>${esc(v.openLabel || 'Open')} <i class="fa-solid fa-arrow-right"></i></button><button class="aa-btn text" data-later>Later</button><span class="aa-more">${left ? `${left} more waiting` : ''}</span></div>`;
    el.querySelector('[data-open]').addEventListener('click', openPanel);
    el.querySelector('[data-later]').addEventListener('click', () => { items.splice(0).forEach((x) => x.onSnooze?.()); renderNudge(); });
    arm(el);
  });
}

/** A simple question is answered right on the nudge: one tap, no second window. v.quick = [{ label, main, busy, run }]. */
function quickNudge(el, v, line) {
  const say = el.querySelector('.aa-say');
  say.innerHTML = `<div class="aa-hey">${words(esc(v.hello || `Hey ${v.person || 'there'}!`))}</div><p>${words(line)}</p>
    <div class="aa-row">${v.quick.map((q, i) => `<button class="aa-btn ${q.main ? 'main' : ''}" data-q="${i}">${esc(q.label)}</button>`).join('')}</div>`;
  say.querySelectorAll('[data-q]').forEach((b) => b.addEventListener('click', async () => {
    const q = v.quick[Number(b.dataset.q)];
    if (working) return;
    working = true;
    clearTimeout(collapseTimer);
    if (q.busy) say.innerHTML = `<div class="aa-hey">${esc(q.busy)}</div>${dots}`;
    let end = null;
    try { end = await q.run(); } catch (e) { end = { title: 'That didn’t go through', text: e.message, bad: true }; }
    if (end?.title) {
      say.innerHTML = `<div class="aa-hey">${esc(end.title)}</div>${end.text ? `<p>${esc(end.text)}</p>` : ''}`;
      const face = el.querySelector('.aa-orb');
      if (face) face.innerHTML = `<i class="fa-solid ${end.bad ? 'fa-triangle-exclamation' : 'fa-check'}"></i>`;
      await new Promise((r) => setTimeout(r, end.bad ? 7000 : 1700));
    }
    const i = items.indexOf(v);
    if (i >= 0) items.splice(i, 1);
    working = false;
    dropNudge();
    v.onAnswered?.();
    setTimeout(renderNudge, 450);
  }));
  arm(el);
}

/** A tip with nothing to do: said on the nudge, with its facts, then it leaves by itself (duration 0 = stays). */
function noteNudge(el, v) {
  const say = el.querySelector('.aa-say');
  const facts = (v.facts || []).filter((f) => f && String(f.value ?? '') !== '').slice(0, 3);
  say.innerHTML = `<div class="aa-hey">${words(esc(v.title || `Hey ${v.person || 'there'}!`))}</div>${v.body ? `<p>${words(esc(v.body))}</p>` : ''}
    ${facts.length ? `<div class="aa-note">${facts.map((f) => `<span>${esc(f.label)} <b>${esc(f.value)}</b></span>`).join('')}</div>` : ''}
    <div class="aa-row"><button class="aa-btn main" data-ok>Got it</button></div>`;
  const gone = () => { const i = items.indexOf(v); if (i >= 0) items.splice(i, 1); v.onSeen?.(); dropNudge(); setTimeout(renderNudge, 450); };
  say.querySelector('[data-ok]').addEventListener('click', gone);
  if (v.duration) setTimeout(() => { if (nudge === el && !el.matches(':hover')) gone(); }, v.duration);
}

// Left alone, the nudge shrinks to just the orb, so it never covers the page for long.
function arm(el) {
  clearTimeout(collapseTimer);
  collapseTimer = setTimeout(() => { if (nudge === el && !el.matches(':hover') && !el.contains(document.activeElement)) el.classList.add('mini'); }, items[0]?.quick ? QUICK_MS : COLLAPSE_MS);
}
function expand(el) { el.classList.remove('mini'); arm(el); }

// ================================================================== 2. panel
const splitList = (s) => String(s).replace(/ \(\+(\d+) more\)$/, '; and $1 more').split(/; /).filter(Boolean);

function factsHTML(facts = []) {
  const rows = facts.filter((f) => f && String(f.value ?? '') !== '').slice(0, 8);
  // hours per day against the shift: drawn, because the gap is the whole point
  const shift = parseFloat((rows.find((f) => /^shift$/i.test(f.label)) || {}).value);
  const days = rows.find((f) => /^days$/i.test(f.label));
  const bars = shift && days ? splitList(days.value).map((d) => d.match(/^(.+?): ([\d.]+)h$/)).filter(Boolean) : [];
  if (bars.length) {
    const top = Math.max(shift, ...bars.map((b) => Number(b[2]))) * 1.05;
    return `<div class="aa-bars"><span>Hours logged. The line marks the ${esc(shift)}-hour shift.</span>${bars.map(([, d, h]) => `<div class="aa-bar"><span>${esc(d)}</span><div class="aa-track"><i style="width:${(h / top) * 100}%;--ok:${Math.min(100, (shift / h) * 100)}%"></i><em style="left:${(shift / top) * 100}%"></em></div><b>${esc(h)}h</b></div>`).join('')}</div>`;
  }
  const long = rows.filter((f) => splitList(f.value).length > 1), short = rows.filter((f) => !long.includes(f));
  return `${short.length ? `<div class="aa-tiles">${short.map((f) => `<div class="aa-tile"><span>${esc(f.label)}</span><b>${esc(f.value)}</b></div>`).join('')}</div>` : ''}${long.map((f) => `<div class="aa-list"><span>${esc(f.label)}</span><ul>${splitList(f.value).map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>`).join('')}`;
}

const optHTML = (o, i) => `<button class="aa-opt ${o.main ? 'main' : ''}" data-opt="${i}" style="animation-delay:${i * 70}ms"><i class="fa-solid ${esc(o.icon)}"></i><span>${esc(o.label)}${o.sub ? `<small>${esc(o.sub)}</small>` : ''}</span><i class="fa-solid fa-chevron-right go"></i></button>`;

async function openPanel() {
  if (working || panel || !items.length) return;
  const from = nudge?.getBoundingClientRect();
  const v = items.shift();
  if (v.openWith) { // this message has its own dialog (check-in, week review ...): show that instead
    dropNudge();
    panel = { view: v };
    try { await v.openWith(); } finally { panel = null; setTimeout(renderNudge, 450); }
    return;
  }
  const back = document.activeElement;
  const veil = document.createElement('div');
  veil.className = 'aa aa-veil';
  paint(veil, v);
  veil.innerHTML = `<section class="aa-panel" role="dialog" aria-modal="true" aria-label="Message from the ${esc(v.name)}" tabindex="-1"><div class="aa-glow"></div>
    <header class="aa-head">${orb(v, 'big')}<div><b>${esc(v.name)}${v.drill ? '<span class="aa-tag">Practice</span>' : ''}</b><small>${esc([v.when, items.length ? `${items.length} more waiting` : ''].filter(Boolean).join(' · '))}</small></div><button class="aa-x" aria-label="Close"><i class="fa-solid fa-xmark"></i></button></header>
    <div class="aa-flow" aria-live="polite"></div></section>`;
  const card = veil.querySelector('.aa-panel'), flow = veil.querySelector('.aa-flow');
  panel = { view: v, el: veil };
  dropNudge();
  document.body.appendChild(veil);
  if (from && from.width && !calm()) { // grow out of the nudge
    const to = card.getBoundingClientRect();
    card.style.cssText = `transition:none;opacity:.4;transform:translate(${from.left + from.width / 2 - to.left - to.width / 2}px,${from.top + from.height / 2 - to.top - to.height / 2}px) scale(${Math.min(1, from.width / to.width)},.35)`;
  }
  frame(() => { veil.classList.add('in'); card.style.cssText = ''; });
  card.focus({ preventScroll: true });

  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    document.removeEventListener('keydown', keys);
    veil.classList.remove('in');
    card.style.transform = 'translateY(16px) scale(.96)';
    setTimeout(() => veil.remove(), 300);
    panel = null;
    if (back?.isConnected) back.focus?.({ preventScroll: true });
    setTimeout(renderNudge, 450);
  };
  const dismiss = () => { v.onDismiss?.(); close(); };
  const keys = (e) => {
    if (e.key === 'Escape') dismiss();
    if (e.key !== 'Tab') return;
    const f = [...card.querySelectorAll('button:not(:disabled),input,select,summary')].filter((x) => x.offsetParent);
    const edge = e.shiftKey ? f[0] : f[f.length - 1];
    if (f.length && (document.activeElement === edge || (e.shiftKey && document.activeElement === card))) { e.preventDefault(); (e.shiftKey ? f[f.length - 1] : f[0]).focus(); }
  };
  document.addEventListener('keydown', keys);
  veil.addEventListener('mousedown', (e) => { if (e.target === veil) dismiss(); });
  veil.querySelector('.aa-x').addEventListener('click', dismiss);

  const add = (html) => { const t = document.createElement('div'); t.innerHTML = html; const n = t.firstElementChild; flow.appendChild(n); return n; };
  const typing = async (ms) => { const d = add(`<div>${dots}</div>`); await wait(ms); d.remove(); };
  // swap the conversation for one closing line, then move on
  const say = async (title, text, { icon = 'fa-check', hold = 2200 } = {}) => {
    flow.innerHTML = '';
    const face = veil.querySelector('.aa-orb');
    face.classList.add('done');
    face.innerHTML = `<i class="fa-solid ${icon}"></i>`;
    add(`<div><h3>${esc(title)}</h3><p>${esc(text)}</p></div>`);
    await new Promise((r) => setTimeout(r, hold));
    close();
  };
  const api = { view: v, close, say, guide: () => { close(); startGuide(v); }, check: () => { close(); startCheck(v); } };
  v.onOpen?.();

  await typing(650);
  if (closed) return;
  add(`<div><h3>${esc(v.title)}</h3>${v.body ? `<p>${esc(v.body)}</p>` : ''}</div>`);
  const facts = factsHTML(v.facts);
  if (facts) add(`<div style="display:grid;gap:10px;animation-delay:.12s">${facts}</div>`);
  if (v.hint) add(`<p class="aa-hint"><i class="fa-solid fa-lightbulb"></i>${esc(v.hint)}</p>`);
  if (v.draft) {
    const d = add(`<details class="aa-draft" open><summary>The draft I prepared</summary><pre>${esc(v.draft)}</pre><button class="aa-btn"><i class="fa-regular fa-copy"></i> Copy</button></details>`);
    d.querySelector('button').addEventListener('click', async (e) => {
      const b = e.currentTarget;
      try { await navigator.clipboard.writeText(v.draft); b.textContent = 'Copied'; } catch { b.textContent = 'Select the text to copy'; }
    });
  }
  await wait(350);
  if (closed) return;
  await typing(700);
  if (closed) return;
  add(`<p class="aa-lead"><i class="fa-solid fa-wand-magic-sparkles"></i><span>${esc(v.lead)}</span></p>`);
  if (v.ask) askHTML(v, add, api);
  const opts = v.options || [];
  if (opts.length) {
    const box = add(`<div class="aa-opts">${opts.map(optHTML).join('')}</div>`);
    box.querySelectorAll('[data-opt]').forEach((b) => b.addEventListener('click', async () => {
      flow.querySelectorAll('button').forEach((x) => { x.disabled = true; });
      try { await opts[Number(b.dataset.opt)].run(api); } catch (e) {
        flow.querySelectorAll('button').forEach((x) => { x.disabled = false; });
        box.querySelector('.err')?.remove();
        box.insertAdjacentHTML('beforeend', `<p class="aa-hint err" role="alert">That didn’t go through: ${esc(e.message)}. Please try again.</p>`);
      }
    }));
  }
  if (v.foot) add(`<p class="aa-foot">${esc(v.foot)}</p>`);
  if (!calm()) flow.scrollTo({ top: 0 });
}

// A question: tap an answer, add a note if useful, send.
function askHTML(v, add, api) {
  const { choices, colleagues = [], send } = v.ask;
  const box = add(`<div style="display:grid;gap:11px"><div class="aa-picks" role="group" aria-label="Choose an answer">${choices.map((c, i) => `<button class="aa-pick" aria-pressed="false" data-id="${esc(c.id)}" style="animation-delay:${i * 50}ms">${esc(c.label)}</button>`).join('')}</div>
    <div class="aa-then" hidden style="display:none">
      ${colleagues.length ? `<select class="aa-field" hidden aria-label="Who are you waiting on? Optional"><option value="">Who are you waiting on? (optional)</option>${colleagues.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join('')}</select>` : ''}
      <input class="aa-field" maxlength="300" placeholder="Add a note (optional, seen by your manager and HR)" aria-label="Note">
      <div><button class="aa-btn main" data-send>Send answer <i class="fa-solid fa-arrow-right"></i></button></div><p class="aa-foot" role="alert"></p></div></div>`);
  const then = box.querySelector('.aa-then'), sel = box.querySelector('select');
  let choice = '';
  box.querySelectorAll('.aa-pick').forEach((b) => b.addEventListener('click', () => {
    choice = b.dataset.id;
    box.querySelectorAll('.aa-pick').forEach((x) => x.setAttribute('aria-pressed', x === b));
    then.hidden = false; then.style.cssText = 'display:grid;gap:10px';
    if (sel) sel.hidden = choice !== 'blocked';
    then.scrollIntoView({ block: 'nearest', behavior: calm() ? 'auto' : 'smooth' });
  }));
  box.querySelector('[data-send]').addEventListener('click', async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    try { await send(choice, box.querySelector('input').value.trim(), choice === 'blocked' && sel ? sel.value : ''); await api.say('Thanks, got it', 'I’ve passed your answer on. You don’t need to do anything else here.'); } catch (err) {
      b.disabled = false;
      then.querySelector('.aa-foot').textContent = `That didn’t go through: ${err.message}. Please try again.`;
    }
  });
}

// ================================================================== 3. guide on the page
// The coach card lists the steps; a pointer glides to where each step happens and the step ticks itself off when
// the person does it (a click on the spot, or a save the app sends). When every step is done the agent checks the
// data by itself. Steps with nothing exact to point at are ticked by tapping them.
function dropCoach() {
  if (!coach) return;
  const { el, timer, stop } = coach;
  clearInterval(timer);
  stop?.();
  document.querySelectorAll('.aa-spot').forEach((n) => n.classList.remove('aa-spot'));
  document.querySelectorAll('.aa-ptr').forEach((n) => { n.classList.remove('in'); setTimeout(() => n.remove(), 300); });
  coach = null;
  setTimeout(renderNudge, 900); // whatever waited during the guide can come in now
  el.classList.remove('in');
  setTimeout(() => el.remove(), 300);
}

function coachCard(v, html) {
  dropCoach();
  styles();
  const el = document.createElement('aside');
  el.className = 'aa aa-coach';
  el.setAttribute('aria-live', 'polite');
  el.setAttribute('aria-label', `${v.name} is helping`);
  paint(el, v);
  el.innerHTML = html;
  document.body.appendChild(el);
  coach = { view: v, el, timer: 0 };
  frame(() => el.classList.add('in'));
  el.querySelector('.aa-x')?.addEventListener('click', () => { v.onDismiss?.(); dropCoach(); });
  return el;
}

const x = '<button class="aa-x" aria-label="Close"><i class="fa-solid fa-xmark"></i></button>';

/** The pointer that glides to the current spot, with the step written on it. */
function pointer(v) {
  const p = document.createElement('div');
  p.className = 'aa aa-ptr';
  p.setAttribute('aria-hidden', 'true');
  paint(p, v);
  p.innerHTML = '<span class="aa-ptr-dot"><i class="fa-solid fa-hand-pointer"></i></span><span class="aa-ptr-tip"></span>';
  document.body.appendChild(p);
  let target = null;
  const place = () => {
    if (!target?.isConnected) { p.classList.remove('in'); return; }
    const r = target.getBoundingClientRect();
    if (!r.width && !r.height) { p.classList.remove('in'); return; }
    const below = r.bottom + 70 < window.innerHeight;
    const left = Math.min(window.innerWidth - 40, Math.max(12, r.left + Math.min(r.width / 2, 60)));
    p.style.transform = `translate(${left}px,${below ? r.bottom + 8 : r.top - 52}px)`;
    p.classList.toggle('up', !below);
    p.classList.add('in');
  };
  const timer = setInterval(place, 120);
  return {
    to(el, text) { target = el; p.querySelector('.aa-ptr-tip').textContent = text || ''; p.classList.remove('arrive'); void p.offsetWidth; p.classList.add('arrive'); place(); },
    hide() { target = null; p.classList.remove('in'); },
    stop() { clearInterval(timer); p.classList.remove('in'); setTimeout(() => p.remove(), 300); },
  };
}

function burst(host) {
  if (calm()) return;
  const b = document.createElement('span');
  b.className = 'aa-burst';
  b.innerHTML = Array.from({ length: 14 }, (_, i) => {
    const a = (i / 14) * Math.PI * 2, d = 38 + (i % 3) * 16;
    return `<i style="--dx:${Math.cos(a) * d}px;--dy:${Math.sin(a) * d}px;--h:${(i * 47) % 360}"></i>`;
  }).join('');
  host.appendChild(b);
  setTimeout(() => b.remove(), 1100);
}

/** Steps as the guide plans them: { text, saves, find(move) }. Old views give only `steps` and maybe `spot`. */
const planOf = (v) => (v.plan ? v.plan() : (v.steps || []).map((text, i) => ({ text, saves: false, find: !i && v.spot ? v.spot : async () => [] })));

async function startGuide(v) {
  if (v.route && window.location.hash.split('?')[0] !== v.route.split('?')[0]) window.location.hash = v.route;
  const steps = planOf(v);
  if (!steps.length) { v.onDismiss?.(); return; }
  watchSaves();
  const n = steps.length;
  const el = coachCard(v, `${orb(v)}<div class="aa-say"><b>I’m right here with you</b>
    <div class="aa-prog"><span>Step <em>1</em> of ${n}</span><div class="aa-meter"><i></i></div></div>
    <ol class="aa-steps">${steps.map((s, i) => `<li><button class="aa-step" data-i="${i}" aria-pressed="false"><i class="fa-solid fa-check"></i><span>${esc(s.text)}<small class="aa-how" hidden></small></span></button></li>`).join('')}</ol>
    <div class="aa-row"><button class="aa-btn main" data-done>${v.canCheck ? 'I’m done, check it' : 'All done'}</button></div></div>${x}`);
  const mine = coach;
  const ptr = pointer(v);
  const done = new Set();
  let cur = -1, targets = [], touched = false, offClicks = () => {};
  const buttons = [...el.querySelectorAll('.aa-step')];
  const live = () => coach === mine;

  const mark = (list, scroll) => {
    document.querySelectorAll('.aa-spot').forEach((s) => s.classList.remove('aa-spot'));
    list.forEach((s, i) => { s.classList.add('aa-spot'); if (scroll && !i) s.scrollIntoView({ block: 'center', behavior: calm() ? 'auto' : 'smooth' }); });
  };
  const progress = () => {
    el.querySelector('.aa-prog em').textContent = String(Math.min(n, done.size + 1));
    el.querySelector('.aa-meter i').style.width = `${(done.size / n) * 100}%`;
  };
  const listen = (list, i) => {
    offClicks();
    const hit = () => {
      touched = true;
      if (!steps[i].saves) setTimeout(() => { if (live() && cur === i) complete(i); }, 350);
      else { const how = buttons[i].querySelector('.aa-how'); how.hidden = false; how.textContent = 'Now save it and I’ll tick this off.'; }
    };
    list.forEach((t) => t.addEventListener('pointerdown', hit, true));
    offClicks = () => list.forEach((t) => t.removeEventListener('pointerdown', hit, true));
  };

  async function activate(i) {
    cur = i; touched = false;
    buttons.forEach((b, j) => b.classList.toggle('now', j === i));
    progress();
    ptr.hide();
    const found = await steps[i].find(true).catch(() => []);
    if (!live() || cur !== i) return;
    targets = found || [];
    mark(targets, true);
    if (targets.length) { ptr.to(targets[0], steps[i].text); listen(targets, i); } else {
      offClicks();
      const how = buttons[i].querySelector('.aa-how');
      how.hidden = false; how.textContent = 'Tap this step when you’ve done it.';
    }
  }

  function complete(i) {
    if (done.has(i) || !live()) return;
    done.add(i);
    const b = buttons[i];
    b.setAttribute('aria-pressed', 'true');
    b.classList.remove('now');
    b.querySelector('.aa-how').hidden = true;
    b.classList.add('pop'); burst(b.querySelector('i'));
    progress();
    const next = steps.findIndex((_, j) => !done.has(j));
    if (next < 0) { allDone(); return; }
    if (i === cur) setTimeout(() => { if (live()) activate(next); }, 450);
  }

  function allDone() {
    offClicks(); ptr.hide(); mark([], false);
    const say = el.querySelector('.aa-say > b');
    say.textContent = v.canCheck ? 'That’s everything. Let me check it' : 'That’s everything';
    burst(el.querySelector('.aa-orb'));
    setTimeout(() => { if (live()) (v.canCheck ? startCheck(v) : finished(v)); }, 1300);
  }

  const onSave = () => {
    if (!live() || cur < 0) return;
    if (steps[cur].saves || touched) complete(cur);
  };
  window.addEventListener('aa:saved', onSave);
  mine.stop = () => { window.removeEventListener('aa:saved', onSave); offClicks(); ptr.stop(); };

  buttons.forEach((b, i) => b.addEventListener('click', () => {
    if (done.has(i)) { done.delete(i); b.setAttribute('aria-pressed', 'false'); b.classList.remove('pop'); progress(); return; }
    complete(i);
  }));
  el.querySelector('[data-done]').addEventListener('click', () => (v.canCheck ? startCheck(v) : finished(v)));
  // the page redraws itself after a save: keep pointing at the same place, but never move the person
  mine.timer = setInterval(async () => {
    // a step that ends in a save also follows a form that opens later, to its own save button
    if (!live() || cur < 0 || done.has(cur) || (!steps[cur].saves && targets.length && targets.every((t) => t.isConnected))) return;
    const again = await steps[cur].find(false).catch(() => []);
    if (!live() || !again?.length || again[0] === targets[0]) return;
    targets = again; mark(again, false); ptr.to(again[0], steps[cur].text); listen(again, cur);
  }, 1500);
  activate(0);
}

async function finished(v, text = 'I’ve noted that you’ve seen to it.') {
  const el = coachCard(v, `${orb(v, 'done', 'fa-check')}<div class="aa-say"><b>Nice work${v.person ? `, ${esc(v.person)}` : ''}</b><p>${esc(text)}</p></div>${x}`);
  burst(el.querySelector('.aa-orb'));
  await v.onDone?.();
  setTimeout(() => { if (coach?.el === el) dropCoach(); }, 4500);
}

// ================================================================== 4. the agent checks for itself
async function startCheck(v) {
  coachCard(v, `${orb(v, 'busy')}<div class="aa-say"><b>Checking it now</b><p>I’m looking at the latest data. This can take up to a minute, so carry on.</p><div class="aa-scan"><i></i></div></div>${x}`);
  const mine = coach;
  let fixed = null;
  try { fixed = await v.check(() => coach === mine); } catch (e) {
    if (coach === mine) coachCard(v, `${orb(v)}<div class="aa-say"><b>I couldn’t check just now</b><p>${esc(e.message)}. I’ll look again by myself later.</p></div>${x}`);
    return;
  }
  if (coach !== mine) return;
  if (fixed === 'unknown') { finished(v, 'This one has nothing for me to re-check, so I’ve noted that you’ve seen to it.'); return; }
  if (fixed) {
    const el = coachCard(v, `${orb(v, 'done', 'fa-check')}<div class="aa-say"><b>All sorted${v.person ? `, ${esc(v.person)}` : ''}</b><p>I checked the data again and the problem is gone. I’ve closed this case.</p></div>${x}`);
    burst(el.querySelector('.aa-orb'));
    setTimeout(() => { if (coach?.el === el) dropCoach(); }, 8000);
    return;
  }
  const el = coachCard(v, `${orb(v)}<div class="aa-say"><b>I can still see it</b><p>If you only just saved, give it a moment. I’ll keep checking and close it once it’s fixed.</p><div class="aa-row">${v.route ? '<button class="aa-btn main" data-again>Show me again</button>' : ''}<button class="aa-btn" data-ok>OK</button></div></div>${x}`);
  el.querySelector('[data-again]')?.addEventListener('click', () => startGuide(v));
  el.querySelector('[data-ok]').addEventListener('click', dropCoach);
}
