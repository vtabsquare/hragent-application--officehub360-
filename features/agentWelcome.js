// agentWelcome.js - right after someone signs in, the agents introduce themselves on the home page:
// they fly in, orbit the Supervisor, each says what it watches, then they all fold into the agent orb
// and "take over" the app. Plays once per sign-in. Pure UI: it never touches app data.

import { state } from '../state.js';
import { AGENT_LOOK } from './agentGuides.js';
import { resumeNudges } from './agentAssistant.js';

const SEEN = 'aa_welcome_seen';
const esc = (v = '') => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const onHome = () => ['', '#', '#/', '#/home'].includes(location.hash);

const TEAM = [
  ['attendance', 'I watch check-ins and tell you when you can check out.'],
  ['timesheet', 'I catch hours that don’t add up, before anyone else does.'],
  ['leave', 'I remind you before your leave runs out.'],
  ['project', 'I flag tasks that are slipping past their dates.'],
  ['permission', 'I keep track of the time you owe and make up.'],
  ['employee', 'I keep people records and equipment in order.', true],
];

const user = () => state.user || window.state?.user || {};
const firstName = () => {
  const n = String(user().name || '').trim().split(/\s+/)[0] || '';
  return n ? n[0].toUpperCase() + n.slice(1) : '';
};
const marker = () => { try { return sessionStorage.getItem('auth_session_started_at') || localStorage.getItem('auth_session_started_at') || ''; } catch { return ''; } };

/** Plays the welcome once for each sign-in, the first time the person is on the home page. */
export function maybeWelcome() {
  const m = marker();
  let seen = '';
  try { seen = localStorage.getItem(SEEN) || ''; } catch { /* private mode */ }
  if (!m || seen === m || document.querySelector('.aw')) return;
  let tries = 0;
  const t = setInterval(() => {
    tries += 1;
    if (tries > 60) { clearInterval(t); return; }
    if (!firstName() || !onHome() || document.querySelector('.modal-overlay.visible')) return;
    clearInterval(t);
    try { localStorage.setItem(SEEN, m); } catch { /* ignore */ }
    playWelcome();
  }, 250);
}

function styles() {
  if (document.getElementById('aw-styles')) return;
  const st = document.createElement('style');
  st.id = 'aw-styles';
  st.textContent = `
.aw{position:fixed;inset:0;z-index:2147483300;font-family:Inter,system-ui,sans-serif;color:#fff;overflow:hidden;opacity:0;transition:opacity .6s ease}
.aw.in{opacity:1}.aw.out{opacity:0;transition:opacity .7s ease .15s}
.aw-veil{position:absolute;inset:0;background:radial-gradient(ellipse 70% 60% at 50% 36%,rgba(10,12,32,.06),rgba(10,12,32,.32));backdrop-filter:blur(5px) saturate(1.05);-webkit-backdrop-filter:blur(5px) saturate(1.05)}
.aw-aurora{position:absolute;inset:-20%;pointer-events:none;filter:blur(70px);opacity:.55}
.aw-aurora i{position:absolute;width:46vmax;height:46vmax;border-radius:50%;mix-blend-mode:screen;animation:aw-drift 14s ease-in-out infinite alternate}
.aw-aurora i:nth-child(1){left:8%;top:6%;background:#6366f1}
.aw-aurora i:nth-child(2){right:4%;top:18%;background:#a855f7;animation-delay:-5s;animation-duration:17s}
.aw-aurora i:nth-child(3){left:30%;bottom:-6%;background:#0ea5e9;animation-delay:-9s;animation-duration:20s;opacity:.7}
.aw canvas{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.aw-status{position:absolute;top:22px;left:50%;transform:translate(-50%,-14px);display:flex;align-items:center;gap:9px;padding:8px 16px 8px 12px;border-radius:999px;background:rgba(15,18,42,.72);border:1px solid rgba(165,180,252,.22);box-shadow:0 8px 24px -8px rgba(15,10,60,.5);backdrop-filter:blur(10px);font-size:13px;color:#c7d2fe;letter-spacing:.02em;opacity:0;transition:all .6s cubic-bezier(.2,.9,.3,1.2)}
.aw-status.in{opacity:1;transform:translate(-50%,0)}.aw-status b{color:#fff;font-variant-numeric:tabular-nums}
.aw-live{width:8px;height:8px;border-radius:50%;background:#34d399;box-shadow:0 0 0 0 rgba(52,211,153,.7);animation:aw-live 1.6s ease-out infinite}
.aw-skip{position:absolute;top:18px;right:20px;display:flex;align-items:center;gap:8px;padding:9px 16px;border-radius:999px;border:1px solid rgba(165,180,252,.22);background:rgba(15,18,42,.72);backdrop-filter:blur(10px);color:#e0e7ff;font:600 13px Inter,system-ui,sans-serif;cursor:pointer;transition:background .2s,transform .2s}
.aw-skip:hover{background:rgba(30,27,75,.9);transform:translateY(-1px)}
.aw-orb{position:absolute;left:0;top:0;width:var(--s);height:var(--s);margin:calc(var(--s) / -2) 0 0 calc(var(--s) / -2);border-radius:50%;display:grid;place-items:center;isolation:isolate;cursor:pointer;will-change:transform,opacity;opacity:0}
.aw-orb::before{content:"";position:absolute;inset:-14%;z-index:-2;border-radius:46% 54% 58% 42%/52% 44% 56% 48%;background:conic-gradient(from 0deg,var(--c1),var(--c2),#38bdf8,var(--c1));filter:blur(10px);opacity:.8;animation:aw-spin 6s linear infinite,aw-blob 5s ease-in-out infinite}
.aw-orb::after{content:"";position:absolute;inset:0;z-index:-1;border-radius:50%;background:radial-gradient(circle at 32% 24%,rgba(255,255,255,.75),transparent 40%),linear-gradient(140deg,var(--c1),var(--c2));box-shadow:inset 0 -8px 18px rgba(15,10,60,.35),0 12px 30px -8px var(--c1)}
.aw-orb>i{font-size:calc(var(--s) * .36);filter:drop-shadow(0 2px 3px rgba(15,10,60,.4))}
.aw-orb .aw-tag{position:absolute;top:calc(100% + 10px);left:50%;transform:translate(-50%,-4px);white-space:nowrap;padding:5px 11px;border-radius:999px;background:rgba(15,23,42,.78);border:1px solid rgba(255,255,255,.14);font-size:12px;font-weight:600;opacity:0;transition:all .25s;pointer-events:none}
.aw-orb:hover .aw-tag,.aw-orb.on .aw-tag{opacity:1;transform:translate(-50%,0)}
.aw-orb.on::before{filter:blur(14px);opacity:1;inset:-26%}
.aw-sup{--s:112px;--c1:#6366f1;--c2:#a855f7;cursor:default}
.aw-sup.in{opacity:1;animation:aw-born 1s cubic-bezier(.2,1.5,.4,1) both}
.aw-sup .aw-wave{position:absolute;inset:0;border-radius:50%;border:1.5px solid rgba(165,180,252,.55);animation:aw-wave 2.8s ease-out infinite;z-index:-3}
.aw-sup .aw-wave:nth-of-type(2){animation-delay:.93s}.aw-sup .aw-wave:nth-of-type(3){animation-delay:1.86s}
.aw-sup svg{position:absolute;inset:-22px;width:calc(100% + 44px);height:calc(100% + 44px);animation:aw-spin 18s linear infinite;z-index:-3;overflow:visible}
.aw-sup.speak>i{animation:aw-talk .5s ease-in-out infinite alternate}
.aw-card{position:absolute;left:50%;bottom:max(26px,6vh);width:min(560px,calc(100vw - 32px));transform:translate(-50%,30px);opacity:0;padding:22px 26px 20px;border-radius:24px;background:linear-gradient(160deg,rgba(30,27,75,.84),rgba(15,18,42,.86));border:1px solid rgba(165,180,252,.22);box-shadow:0 30px 80px -20px rgba(15,10,60,.55),inset 0 1px 0 rgba(255,255,255,.12);backdrop-filter:blur(18px);-webkit-backdrop-filter:blur(18px);transition:all .7s cubic-bezier(.2,.9,.3,1.1);text-align:center}
.aw-card.in{opacity:1;transform:translate(-50%,0)}.aw-card.gone{opacity:0;transform:translate(-50%,40px) scale(.96)}
.aw-who{display:inline-flex;align-items:center;gap:7px;font-size:12px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--wc,#a5b4fc);transition:color .3s}
.aw-who::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor;box-shadow:0 0 10px currentColor}
.aw-title{margin:8px 0 6px;font-size:clamp(24px,4.2vw,34px);font-weight:800;letter-spacing:-.02em;line-height:1.15;min-height:1.15em}
.aw-title span{background:linear-gradient(90deg,#c4b5fd,#7dd3fc,#f0abfc,#c4b5fd);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;animation:aw-shine 4s linear infinite}
.aw-line{margin:0 auto;max-width:460px;font-size:15.5px;line-height:1.55;color:#dbe2ff;min-height:3.1em}
.aw-line.typing::after{content:"";display:inline-block;width:2px;height:1.05em;margin-left:2px;vertical-align:-2px;background:#c7d2fe;animation:aw-caret .8s steps(1) infinite}
.aw-dots{display:flex;justify-content:center;gap:7px;margin-top:12px;min-height:8px}
.aw-dots i{width:7px;height:7px;border-radius:999px;background:rgba(255,255,255,.22);transition:all .35s}
.aw-dots i.on{width:22px;background:var(--dc,#a5b4fc)}.aw-dots i.done{background:rgba(165,180,252,.65)}
.aw-actions{display:flex;justify-content:center;gap:10px;margin-top:16px;height:0;opacity:0;overflow:hidden;transition:all .5s}
.aw-actions.in{height:46px;opacity:1}
.aw-go{display:inline-flex;align-items:center;gap:10px;padding:12px 26px;border:0;border-radius:14px;background:linear-gradient(135deg,#6366f1,#a855f7);color:#fff;font:700 15px Inter,system-ui,sans-serif;cursor:pointer;box-shadow:0 12px 30px -8px rgba(139,92,246,.8);position:relative;overflow:hidden;transition:transform .2s}
.aw-go:hover{transform:translateY(-2px)}
.aw-go::after{content:"";position:absolute;inset:0;background:linear-gradient(110deg,transparent 30%,rgba(255,255,255,.45),transparent 70%);transform:translateX(-100%);animation:aw-glint 2.4s ease-in-out infinite}
.aw-ring{position:fixed;width:60px;height:60px;margin:-30px 0 0 -30px;border-radius:50%;border:2px solid #a5b4fc;pointer-events:none;z-index:2147483301;animation:aw-ring .9s ease-out forwards}
.aw-sweep{position:fixed;inset:0;pointer-events:none;z-index:2147483299;background:linear-gradient(105deg,transparent 35%,rgba(167,139,250,.16) 45%,rgba(125,211,252,.22) 50%,rgba(167,139,250,.16) 55%,transparent 65%);transform:translateX(-100%);animation:aw-sweep 1.3s cubic-bezier(.5,0,.3,1) forwards}
@keyframes aw-spin{to{transform:rotate(360deg)}}
@keyframes aw-blob{50%{border-radius:58% 42% 46% 54%/44% 58% 42% 56%}}
@keyframes aw-drift{to{transform:translate(8vmax,6vmax) scale(1.15)}}
@keyframes aw-live{to{box-shadow:0 0 0 10px rgba(52,211,153,0)}}
@keyframes aw-born{0%{scale:0;rotate:-40deg;filter:brightness(3)}60%{filter:brightness(1.4)}100%{scale:1;rotate:0deg;filter:none}}
@keyframes aw-wave{0%{transform:scale(1);opacity:.9}100%{transform:scale(2.4);opacity:0}}
@keyframes aw-talk{to{transform:scale(1.12) translateY(-1px)}}
@keyframes aw-shine{to{background-position:-200% 0}}
@keyframes aw-caret{50%{opacity:0}}
@keyframes aw-glint{0%,55%{transform:translateX(-100%)}100%{transform:translateX(100%)}}
@keyframes aw-ring{0%{transform:scale(.4);opacity:1}100%{transform:scale(3.2);opacity:0}}
@keyframes aw-sweep{to{transform:translateX(100%)}}
@media (max-width:640px){.aw-sup{--s:88px}.aw-line{font-size:14.5px}.aw-card{padding:18px 18px 16px}.aw-status{top:70px}}
@media (prefers-reduced-motion:reduce){.aw *,.aw *::before{animation:none!important;transition:none!important}}
`;
  document.head.appendChild(st);
}

/** The scene itself. Also on window.replayAgentWelcome() so it can be shown again. */
export function playWelcome() {
  if (document.querySelector('.aw')) return;
  styles();
  const calm = reduced();
  const u = user();
  const name = firstName() || 'there';
  const admin = !!(u.is_admin || /admin|hr|manager/i.test(String(u.role || u.access_level || '')));
  const team = TEAM.filter(([, , adminOnly]) => !adminOnly || admin)
    .map(([id, line]) => { const [label, icon, c1, c2] = AGENT_LOOK[id] || AGENT_LOOK.supervisor; return { id, line, label, icon, c1, c2 }; });
  const hour = new Date().getHours();
  const greet = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';

  document.documentElement.dataset.aaWelcome = 'on';
  const root = document.createElement('div');
  root.className = 'aw';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  root.setAttribute('aria-label', `Welcome, ${name}. Your agents are here.`);
  root.innerHTML = `
    <div class="aw-veil"></div><canvas></canvas>
    <div class="aw-status"><span class="aw-live"></span><span><b>0</b> agents online</span></div>
    <button class="aw-skip" type="button">Skip <i class="fa-solid fa-forward"></i></button>
    <div class="aw-orb aw-sup"><span class="aw-wave"></span><span class="aw-wave"></span><span class="aw-wave"></span>
      <svg viewBox="0 0 100 100"><defs><linearGradient id="aw-g" x1="0" x2="1"><stop offset="0" stop-color="#a5b4fc"/><stop offset="1" stop-color="#f0abfc" stop-opacity=".2"/></linearGradient></defs>
      <circle cx="50" cy="50" r="48" fill="none" stroke="url(#aw-g)" stroke-width=".8" stroke-dasharray="2 5"/></svg>
      <i class="fa-solid fa-brain"></i></div>
    ${team.map((a, i) => `<div class="aw-orb aw-mate" data-i="${i}" style="--s:58px;--c1:${a.c1};--c2:${a.c2}" tabindex="0" aria-label="${esc(a.label)}"><i class="fa-solid ${a.icon}"></i><span class="aw-tag">${esc(a.label)}</span></div>`).join('')}
    <div class="aw-card"><div class="aw-who">Supervisor agent</div><h2 class="aw-title"></h2><p class="aw-line" aria-live="polite"></p>
      <div class="aw-dots">${team.map(() => '<i></i>').join('')}</div>
      <div class="aw-actions"><button class="aw-go" type="button">Let’s go <i class="fa-solid fa-arrow-right"></i></button></div></div>`;
  document.body.appendChild(root);

  const $ = (s) => root.querySelector(s);
  const sup = $('.aw-sup'), card = $('.aw-card'), who = $('.aw-who'), title = $('.aw-title'), line = $('.aw-line');
  const dots = [...root.querySelectorAll('.aw-dots i')], count = $('.aw-status b');
  const mates = [...root.querySelectorAll('.aw-mate')].map((el, i) => ({ el, a: team[i], phase: 'wait', t0: 0, x: 0, y: 0, s: 0, o: 0, depth: 0 }));
  const canvas = $('canvas'), ctx = canvas.getContext('2d');
  const S = { cx: 0, cy: 0, r: 0, ry: 0, ang: -Math.PI / 2, spd: calm ? 0 : 1, mx: 0, my: 0, px: 0, py: 0, active: -1, hover: -1, supFree: true, live: true, trail: [], last: performance.now() };
  let ending = false, fast = false;

  // --- layout, sky and the orbit loop -----------------------------------------------------------
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const layout = () => {
    const w = innerWidth, h = innerHeight;
    canvas.width = w * dpr; canvas.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    S.cx = w / 2; S.cy = h * (h < 640 ? 0.33 : 0.36);
    S.r = Math.max(118, Math.min(w * 0.36, h * 0.27, 250)); S.ry = S.r * 0.58;
  };
  layout();
  const dust = Array.from({ length: calm ? 0 : innerWidth < 640 ? 34 : 70 }, () => ({
    x: Math.random() * innerWidth, y: Math.random() * innerHeight, vx: (Math.random() - 0.5) * 0.25, vy: (Math.random() - 0.5) * 0.25, r: Math.random() * 1.6 + 0.4,
  }));
  const slot = (i) => {
    const a = S.ang + (i * Math.PI * 2) / mates.length;
    const depth = (Math.sin(a) + 1) / 2; // 0 = far side (behind the Supervisor), 1 = near side
    return { x: S.cx + Math.cos(a) * S.r, y: S.cy + Math.sin(a) * S.ry, depth };
  };
  const ease = (t) => 1 - Math.pow(1 - t, 3);
  const easeIn = (t) => t * t * t;
  const bez = (p0, c, p1, t) => ({ x: (1 - t) ** 2 * p0.x + 2 * (1 - t) * t * c.x + t * t * p1.x, y: (1 - t) ** 2 * p0.y + 2 * (1 - t) * t * c.y + t * t * p1.y });

  const frame = (now) => {
    if (!S.live) return;
    const dt = Math.min(48, now - S.last); S.last = now;
    S.spd += ((S.hover >= 0 || calm ? 0 : 1) - S.spd) * 0.06;
    S.ang += dt * 0.00022 * S.spd;
    S.px += (S.mx - S.px) * 0.05; S.py += (S.my - S.py) * 0.05;

    if (S.supFree) sup.style.transform = `translate(${S.cx + S.px * 0.35}px,${S.cy + S.py * 0.35}px)`;
    mates.forEach((m, i) => {
      if (m.phase === 'wait') return;
      const sl = slot(i);
      const par = 0.6 + sl.depth;
      const target = { x: sl.x + S.px * par, y: sl.y + S.py * par };
      const scale = 0.74 + 0.36 * sl.depth;
      if (m.phase === 'in') {
        const t = Math.min(1, (now - m.t0) / 1150), e = ease(t);
        const p = bez(m.from, m.ctrl, target, e);
        m.x = p.x; m.y = p.y; m.s = 0.3 + (scale - 0.3) * e; m.o = Math.min(1, t * 2.2); m.depth = sl.depth;
        if (t >= 1) { m.phase = 'orbit'; count.textContent = String(mates.filter((x) => x.phase !== 'wait' && x.phase !== 'in').length); burstAt(m); }
      } else if (m.phase === 'orbit') {
        m.x = target.x; m.y = target.y; m.s = scale * (i === S.active || i === S.hover ? 1.22 : 1); m.o = 0.72 + 0.28 * sl.depth; m.depth = sl.depth;
      } else if (m.phase === 'out') {
        const t = Math.min(1, (now - m.t0) / 750), e = easeIn(t);
        const dx = m.fx - S.cx, dy = m.fy - S.cy, turn = e * 1.4;
        m.x = S.cx + (dx * Math.cos(turn) - dy * Math.sin(turn)) * (1 - e); m.y = S.cy + (dx * Math.sin(turn) + dy * Math.cos(turn)) * (1 - e);
        m.s = m.fs * (1 - e * 0.75); m.o = 1 - e;
        if (t >= 1) { m.phase = 'gone'; pulse(sup); }
      }
      m.el.style.transform = `translate(${m.x}px,${m.y}px) scale(${m.s})`;
      m.el.style.opacity = m.phase === 'gone' ? 0 : m.o;
      m.el.style.zIndex = String(10 + Math.round(m.depth * 10));
    });
    sup.style.zIndex = '15';
    sky(now);
    requestAnimationFrame(frame);
  };

  function sky(now) {
    const w = innerWidth, h = innerHeight;
    ctx.clearRect(0, 0, w, h);
    // drifting dust, linked to its neighbours and drawn towards the pointer
    const mx = S.cx + S.mx * 12, my = S.cy + S.my * 12;
    for (const p of dust) {
      p.x += p.vx; p.y += p.vy;
      if (p.x < 0 || p.x > w) p.vx *= -1;
      if (p.y < 0 || p.y > h) p.vy *= -1;
      ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fillStyle = 'rgba(165,180,252,.45)'; ctx.fill();
    }
    ctx.lineWidth = 0.6;
    for (let i = 0; i < dust.length; i++) {
      for (let j = i + 1; j < dust.length; j++) {
        const a = dust[i], b = dust[j], d = Math.hypot(a.x - b.x, a.y - b.y);
        if (d < 105) { ctx.strokeStyle = `rgba(165,180,252,${0.12 * (1 - d / 105)})`; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke(); }
      }
      const d = Math.hypot(dust[i].x - mx, dust[i].y - my);
      if (d < 160) { ctx.strokeStyle = `rgba(240,171,252,${0.22 * (1 - d / 160)})`; ctx.beginPath(); ctx.moveTo(dust[i].x, dust[i].y); ctx.lineTo(mx, my); ctx.stroke(); }
    }
    // the network: every agent linked to the Supervisor, the one speaking with a live beam
    const sc = S.supFree ? { x: S.cx + S.px * 0.35, y: S.cy + S.py * 0.35 } : null;
    if (sc) {
      mates.forEach((m, i) => {
        if (m.phase !== 'orbit' && m.phase !== 'in') return;
        const on = i === S.active || i === S.hover;
        const g = ctx.createLinearGradient(sc.x, sc.y, m.x, m.y);
        g.addColorStop(0, 'rgba(165,180,252,.05)'); g.addColorStop(1, on ? m.a.c1 : 'rgba(165,180,252,.28)');
        ctx.strokeStyle = g; ctx.lineWidth = on ? 2.2 : 0.8;
        ctx.setLineDash(on ? [6, 7] : []); ctx.lineDashOffset = on ? -now / 28 : 0;
        ctx.globalAlpha = m.o; ctx.beginPath(); ctx.moveTo(sc.x, sc.y); ctx.lineTo(m.x, m.y); ctx.stroke();
      });
      ctx.setLineDash([]); ctx.globalAlpha = 1;
    }
    // the Supervisor's comet tail while it flies to the agent orb
    if (S.trail.length > 1) {
      for (let i = 1; i < S.trail.length; i++) {
        const k = i / S.trail.length;
        ctx.strokeStyle = `rgba(196,181,253,${0.55 * k})`; ctx.lineWidth = 2 + 16 * k; ctx.lineCap = 'round';
        ctx.beginPath(); ctx.moveTo(S.trail[i - 1].x, S.trail[i - 1].y); ctx.lineTo(S.trail[i].x, S.trail[i].y); ctx.stroke();
      }
    }
  }

  const pulse = (el) => el.animate([{ scale: '1' }, { scale: '1.1' }, { scale: '1' }], { duration: 380, easing: 'cubic-bezier(.2,1.6,.4,1)', composite: 'add' });
  const ring = (x, y, color = '#a5b4fc') => { const r = document.createElement('div'); r.className = 'aw-ring'; r.style.left = `${x}px`; r.style.top = `${y}px`; r.style.borderColor = color; document.body.appendChild(r); setTimeout(() => r.remove(), 950); };
  const burstAt = (m) => { if (!calm) ring(m.x, m.y, m.a.c1); };

  // --- speech --------------------------------------------------------------------------------
  async function type(el, text, speed = 22) {
    if (calm || fast) { el.textContent = text; return; }
    el.textContent = ''; el.classList.add('typing'); sup.classList.add('speak');
    for (let i = 0; i < text.length && !fast; i++) {
      el.textContent += text[i];
      await wait(/[,.!?]/.test(text[i]) ? speed * 6 : speed);
    }
    el.textContent = text; el.classList.remove('typing'); sup.classList.remove('speak');
  }
  const say = (speaker, color) => { who.textContent = speaker; card.style.setProperty('--wc', color || '#a5b4fc'); };
  const hold = (ms) => (fast ? Promise.resolve() : wait(ms));

  // --- interaction ---------------------------------------------------------------------------
  const onMove = (e) => { S.mx = (e.clientX - innerWidth / 2) / (innerWidth / 2) * 18; S.my = (e.clientY - innerHeight / 2) / (innerHeight / 2) * 12; };
  const onKey = (e) => { if (e.key === 'Escape') finish(); else if (e.key === 'Enter' && !ending) { if (fast) finish(); fast = true; } };
  window.addEventListener('pointermove', onMove);
  window.addEventListener('keydown', onKey);
  window.addEventListener('resize', layout);
  mates.forEach((m, i) => {
    m.el.addEventListener('pointerenter', () => { S.hover = i; });
    m.el.addEventListener('pointerleave', () => { if (S.hover === i) S.hover = -1; });
    m.el.addEventListener('click', () => { if (ending || m.phase !== 'orbit') return; pulse(m.el); say(m.a.label, m.a.c1); type(line, m.a.line, 12); });
  });
  $('.aw-skip').addEventListener('click', () => finish());
  $('.aw-go').addEventListener('click', () => finish());

  // --- the script ----------------------------------------------------------------------------
  async function script() {
    requestAnimationFrame(() => root.classList.add('in'));
    requestAnimationFrame(frame);
    await wait(calm ? 0 : 350);
    sup.classList.add('in');
    if (!calm) ring(S.cx, S.cy);
    await hold(500);
    card.classList.add('in');
    $('.aw-status').classList.add('in');
    title.innerHTML = `${esc(greet)}, <span>${esc(name)}</span>`;
    title.animate?.([{ opacity: 0, transform: 'translateY(8px)', filter: 'blur(6px)' }, { opacity: 1, transform: 'none', filter: 'none' }], { duration: calm ? 0 : 700, easing: 'cubic-bezier(.2,.9,.3,1)' });
    await hold(450);
    await type(line, 'I’m your Supervisor agent. Let me introduce the team that works alongside you.');
    if (ending) return;
    // the team arrives from the edges of the screen, each on its own arc
    const now = performance.now();
    mates.forEach((m, i) => {
      const sl = slot(i), a = Math.atan2(sl.y - S.cy, sl.x - S.cx), far = Math.max(innerWidth, innerHeight) * 0.75;
      m.from = { x: S.cx + Math.cos(a + 0.9) * far, y: S.cy + Math.sin(a + 0.9) * far };
      m.ctrl = { x: S.cx + Math.cos(a + 0.45) * far * 0.55, y: S.cy + Math.sin(a + 0.45) * far * 0.55 };
      m.t0 = now + (calm ? -5000 : i * 170); m.phase = 'in';
    });
    await hold(1150 + mates.length * 170);
    if (ending) return;
    // each one says what it looks after
    for (let i = 0; i < mates.length && !ending; i++) {
      S.active = i;
      dots.forEach((d, k) => { d.className = k < i ? 'done' : k === i ? 'on' : ''; });
      card.style.setProperty('--dc', mates[i].a.c1);
      say(mates[i].a.label, mates[i].a.c1);
      mates[i].el.classList.add('on');
      await type(line, mates[i].a.line, 13);
      await hold(780);
      mates[i].el.classList.remove('on');
    }
    if (ending) return;
    S.active = -1;
    dots.forEach((d) => { d.className = 'done'; });
    say('Supervisor agent');
    await type(line, 'If anything comes to the table, I’ll let you know, so you can focus on your work. Have a great day!');
    if (ending) return;
    $('.aw-actions').classList.add('in');
    $('.aw-go').focus({ preventScroll: true });
    await wait(9000);
    finish();
  }

  // --- the takeover: the team folds into the Supervisor, which flies into the agent orb ------
  async function finish() {
    if (ending) return;
    ending = true; fast = true;
    card.classList.add('gone');
    $('.aw-skip').style.opacity = '0';
    $('.aw-status span:last-child').innerHTML = '<b>All</b> agents active';
    const now = performance.now();
    mates.forEach((m, i) => {
      if (m.phase === 'in' || m.phase === 'orbit') { m.fx = m.x; m.fy = m.y; m.fs = m.s; m.t0 = now + i * 90; m.phase = 'out'; } else m.phase = 'gone';
    });
    await wait(calm ? 0 : 750 + mates.length * 90);

    const dockEl = document.querySelector('.aa-nudge .aa-orb');
    const r = dockEl?.getBoundingClientRect();
    const dock = r && r.width ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : { x: innerWidth - 50, y: 118 };
    if (!calm) {
      S.supFree = false;
      const from = { x: S.cx + S.px * 0.35, y: S.cy + S.py * 0.35 };
      const mid = { x: (from.x + dock.x) / 2 + 60, y: Math.min(from.y, dock.y) - 70 };
      const fly = sup.animate([
        { transform: `translate(${from.x}px,${from.y}px) scale(1)` },
        { transform: `translate(${mid.x}px,${mid.y}px) scale(.8)`, offset: 0.45 },
        { transform: `translate(${dock.x}px,${dock.y}px) scale(.42)` },
      ], { duration: 900, easing: 'cubic-bezier(.6,0,.25,1)', fill: 'forwards' });
      const tail = () => {
        if (fly.playState !== 'running') return;
        const b = sup.getBoundingClientRect();
        S.trail.push({ x: b.left + b.width / 2, y: b.top + b.height / 2 });
        if (S.trail.length > 14) S.trail.shift();
        requestAnimationFrame(tail);
      };
      requestAnimationFrame(tail);
      await fly.finished.catch(() => {});
      S.trail = [];
      ring(dock.x, dock.y); setTimeout(() => ring(dock.x, dock.y, '#f0abfc'), 160);
      dockEl?.animate([{ scale: '1' }, { scale: '1.3' }, { scale: '1' }], { duration: 600, easing: 'cubic-bezier(.2,1.6,.4,1)', composite: 'add' });
      sup.style.opacity = '0';
      const sweep = document.createElement('div'); sweep.className = 'aw-sweep'; document.body.appendChild(sweep);
      setTimeout(() => sweep.remove(), 1400);
    }
    root.classList.add('out');
    await wait(calm ? 300 : 850);
    S.live = false;
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('keydown', onKey);
    window.removeEventListener('resize', layout);
    root.remove();
    delete document.documentElement.dataset.aaWelcome;
    resumeNudges();
  }

  script();
}

window.replayAgentWelcome = playWelcome;
