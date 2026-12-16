// agentSpots.js - where on the page each step of an agent's guide happens.
// planSteps() turns a guide's steps into { text, find, saves } so the coach can point at the right button, row or
// day, tick the step off by itself when the person does it, and check the data once they have saved.
// It only reads the page. Nothing here clicks, types or changes a record.
import { daysIn, onPage, spotFor } from './agentGuides.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
async function until(fn, ms) {
  for (const end = Date.now() + ms; ; await sleep(200)) {
    const v = fn();
    if (v && (!Array.isArray(v) || v.length)) return v;
    if (Date.now() >= end) return null;
  }
}

const visible = (el) => !!el && el.isConnected && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
const all = (sel, root = document) => [...root.querySelectorAll(sel)].filter(visible);
const content = () => document.getElementById('app-content') || document.body;
const label = (el) => [el.innerText, el.getAttribute('aria-label'), el.title, el.placeholder, el.value]
  .filter((s) => typeof s === 'string').join(' ').replace(/\s+/g, ' ').trim().toLowerCase();

// ---------------------------------------------------------- the alert's own facts
/** Names, tasks, projects and dates the alert talks about, to find their rows on the page. */
function factWords(item) {
  const out = new Set();
  (item.facts || []).forEach((f) => {
    if (/^(shift|end date|logged|hours|share|count|open tasks|days left|minutes)$/i.test(f.label || '')) return;
    String(f.value ?? '').split(/;\s*|,\s+|\s+·\s+/).forEach((part) => {
      const v = part.replace(/\(\+?\d+ more\)/, '').replace(/:\s*[\d.]+h$/, '').replace(/\((?:EMP|INT)\d+\)/i, '').trim();
      if (v.length >= 3 && !/^[\d\s.:%h-]+$/.test(v) && !/^(—|-|none|yes|no)$/i.test(v)) out.add(v.toLowerCase());
    });
  });
  return [...out].slice(0, 12);
}

const ROWS = 'tr, .inbox-item, .employee-card, .intern-card, .asset-card, .project-card, .card-item, li.list-item';

/** Rows on the page that mention something from the alert, smallest first. */
function factRows(item) {
  const words = factWords(item);
  if (!words.length) return [];
  const hits = all(ROWS, content()).filter((r) => {
    const t = r.innerText.toLowerCase();
    return t.length < 600 && words.some((w) => t.includes(w));
  });
  // a row inside another matching row: keep the inner one
  return hits.filter((r) => !hits.some((o) => o !== r && r.contains(o))).slice(0, 6);
}

// ---------------------------------------------------------- buttons by their words
const SKIP = new Set(['the', 'and', 'each', 'listed', 'shown', 'them', 'they', 'their', 'what', 'with', 'that', 'this', 'there', 'your',
  'you', 'for', 'one', 'ones', 'from', 'into', 'once', 'have', 'been', 'need', 'needs', 'want', 'would', 'still', 'look', 'open', 'see',
  'check', 'find', 'person', 'someone', 'else', 'it', 'if', 'or', 'to', 'of', 'on', 'in', 'is', 'a', 'an', 'at', 'page', 'top', 'back',
  'help', 'not', 'any', 'some', 'every', 'about', 'next', 'last', 'all', 'show', 'tell']);
const stem = (w) => w.replace(/(ing|ed|es|s)$/, '');

function buttonsFor(text) {
  const words = String(text).toLowerCase().match(/[a-z-]+/g)?.filter((w) => w.length >= 3 && !SKIP.has(w)).map(stem) || [];
  if (!words.length) return [];
  const scored = all('button, a.btn, [role="button"], .inbox-tab, input[type="submit"]', document)
    .filter((b) => !b.closest('.aa') && !b.closest('nav, .sidebar, #sidebar') && !b.disabled)
    .map((b) => {
      const l = label(b);
      if (!l || l.length > 40) return null;
      const lw = (l.match(/[a-z-]+/g) || []).map(stem);
      const score = words.filter((w) => lw.includes(w)).length;
      return score ? { b, score: score + (b.id ? 0.5 : 0) - l.length / 200 } : null;
    }).filter(Boolean).sort((x, y) => y.score - x.score);
  return scored.length ? [scored[0].b] : [];
}

// ---------------------------------------------------------- what each page offers
// every "where" takes the alert and returns a finder, so a rule can use the alert's facts
const byId = (id) => () => () => { const e = document.getElementById(id); return visible(e) ? [e] : []; };

/** On My Attendance: the calendar days named in the alert. */
const calendarDays = (item) => () => {
  const now = new Date();
  const days = daysIn(item).filter((d) => d.getMonth() === now.getMonth() && d.getFullYear() === now.getFullYear()).map((d) => String(d.getDate()));
  return days.length ? all('.calendar-day[data-day]', content()).filter((c) => days.includes(c.dataset.day)) : [];
};
/** In the Inbox: the requests from the people the alert names, else every waiting request. */
const inboxItems = (item) => () => { const mine = factRows(item).filter((r) => r.matches('.inbox-item')); return mine.length ? mine : all('.inbox-item', content()).slice(0, 3); };
const inboxButtons = (item) => () => {
  const rows = inboxItems(item)();
  return rows.flatMap((r) => all('.inbox-item-actions .btn', r)).slice(0, 4);
};

// [step words, where] per page, in order of preference; the first that finds something on the page wins
const PAGE = {
  '#/attendance-my': [[/check ?in|check ?out/i, byId('timer-btn')], [/submit/i, byId('submit-attendance-btn')], [/day|month|missing|fix/i, calendarDays]],
  '#/leave-my': [[/apply|leave|book|dates|comp-?off|use/i, byId('apply-leave-btn')]],
  '#/compoff': [[/comp-?off|claim|raise|request/i, byId('request-compoff-btn')]],
  '#/permission': [[/permission|more time|find|mark|check the date/i, (item) => () => factRows(item)], [/permission|ask/i, byId('request-permission-btn')]],
  '#/inbox': [[/approve|reject|decide|confirm|cancel/i, inboxButtons], [/open|request|report|timesheet|look|compare|read/i, inboxItems]],
  '#/time-my-timesheet': [[/submit/i, byId('ts-submit')], [/add (the|what)|add a/i, byId('ts-add-row')]],
  '#/time-my-tasks': [[/task|timer|stop|start|status|update/i, (item) => () => factRows(item).filter((r) => r.matches('tr[data-guid]'))]],
  '#/team-management': [[/manager|assign|correct/i, byId('tm-assign-btn')]],
  '#/shift-settings': [[/shift/i, (item) => () => factRows(item)], [/shift/i, byId('add-shift-preset-btn')]],
  '#/attendance-holidays': [[/holiday|add|fix/i, (item) => () => factRows(item)], [/holiday|add/i, byId('add-holiday-btn')]],
  '#/assets': [[/asset|collect|reassign|correct|repair|open/i, (item) => () => factRows(item)]],
  '#/time-projects': [[/project|task|open|reassign|date|rate|add|close/i, (item) => () => factRows(item)]],
  '#/time-team-timesheet': [[/day|entr|who|look|compare/i, (item) => () => factRows(item)]],
  '#/attendance-team': [[/day|record|who|look|correct|check/i, (item) => () => factRows(item)]],
  '#/leave-team': [[/request|who|overlap|dates|balance|look|see/i, (item) => () => factRows(item)]],
  '#/login-settings': [[/disable|account|lock|level|person|admin|who/i, (item) => () => factRows(item)]],
  '#/employees': [[/./, (item) => () => factRows(item)]],
  '#/interns': [[/./, (item) => () => factRows(item)]],
};

// a step with one of these words is done when something is saved, not just clicked
const SAVES = /\b(save|submit|apply|approve|reject|add|give|assign|enter|type|fix|correct|disable|mark|close|reassign|change|claim|raise|move|cancel|stop|press check)\b/i;

/**
 * The guide's steps with where each one happens. find(move) resolves to the elements to point at ([] = nothing
 * exact on this page; the step is then ticked by hand). `move` lets the timesheet turn to the right week once.
 */
export function planSteps(item, guide) {
  const route = (guide.route || '').split('?')[0];
  const rules = PAGE[route] || [];
  return (guide.steps || []).map((text, i) => ({
    text,
    saves: SAVES.test(text),
    find: async (move = true) => {
      if (!onPage(guide.route)) return [];
      // a form is open for this step: point at its own save button (the app's modals keep it in .modal-footer)
      if (SAVES.test(text)) {
        const form = all('.modal-overlay.visible .modal, .modal-overlay.visible, .inbox-mode-modal-content, .cancel-leave-modal-content')
          .filter((m) => !m.closest('.aa'))[0];
        if (form) {
          const btns = all('.modal-footer button, button[type="submit"], .btn-primary, .btn-success', form).filter((b) => !b.disabled && !/cancel|close/i.test(label(b)));
          if (btns.length) return [btns[btns.length - 1]];
        }
      }
      // the exact days on My Timesheet and the Check In button, as before
      if ((route === '#/time-my-timesheet' && i === 0) || guide.code === 'ATT01' || guide.code === 'ATT02') {
        const exact = await spotFor(item, guide, move).catch(() => []);
        if (exact.length) return exact;
      }
      for (const [words, where] of rules) {
        if (!words.test(text)) continue;
        const found = await until(where(item), 2500);
        if (found?.length) return found;
      }
      return (await until(() => buttonsFor(text), 1200)) || [];
    },
  }));
}

// ---------------------------------------------------------- "something was saved"
// The coach listens while it guides: any successful change the app sends to its server counts as a save.
let watching = false;
export function watchSaves() {
  if (watching || typeof window.fetch !== 'function') return;
  watching = true;
  const real = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const res = await real(input, init);
    try {
      const method = String(init?.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
      const url = String(input instanceof Request ? input.url : input);
      if (method !== 'GET' && res.ok && !/agents-api|\/status\/|\/heartbeat|\/presence|socket/i.test(url)) {
        window.dispatchEvent(new CustomEvent('aa:saved', { detail: { url, method } }));
      }
    } catch { /* never break the app's own request */ }
    return res;
  };
}
