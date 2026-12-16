// assistant.js - assistant layer on top of the existing chat window.
// L1: sentences it recognises are answered from the user's own records.
// L4 / L2 / L3: the same, plus team (or org) questions and approvals, limited
// by roleCapabilities.js. Everything else goes to the existing chat exactly as before.
import { detectIntent, followUp } from './intents.js';
import { agentApi } from '../agentApi.js';
import { answer, SUGGESTED } from './skills.js';
import { openLeavePopup } from '../leavePopup.js';
import { initWarnings } from './warnings.js';
import { capabilitiesFor } from './roleCapabilities.js';
import { refusalReply } from './teamSkills.js';
import './assistant.css';

// set to "1" to go back to the old chat only: one switch for L1, one for L4/L2/L3
const OFF_KEYS = { self: 'l1_assistant_off', team: 'mgr_assistant_off', org: 'mgr_assistant_off' };
const RETRY_AFTER = 20000; // leave the interpreter alone this long after it fails

let previous = null; // last answered intent, for follow-up questions
let downUntil = 0;
let replaying = false; // true while a sentence is being handed to the old chat
let caps = capabilitiesFor('L1'); // replaced by initAssistant()
let started = false;
const switchedOff = () => localStorage.getItem(OFF_KEYS[caps.scope]) === '1';

const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
};

const box = () => document.getElementById('ai-messages');
const scroll = () => { const c = box(); if (c) c.scrollTop = c.scrollHeight; };

function bubble(role) {
    box().querySelector('.ai-welcome')?.remove();
    const message = el('div', `ai-message ai-message-${role} l1-as`);
    const content = el('div', 'ai-message-content');
    if (role === 'assistant') {
        const avatar = el('div', 'ai-message-avatar');
        avatar.innerHTML = '<i class="fa-solid fa-wand-magic-sparkles"></i>';
        content.appendChild(avatar);
    }
    const text = el('div', 'ai-message-text');
    content.appendChild(text);
    message.appendChild(content);
    box().appendChild(message);
    return text;
}

function render(target, reply) {
    target.textContent = '';
    target.appendChild(el('p', 'l1-as-text', reply.text));
    if (reply.rows?.length) {
        const list = el('ul', 'l1-as-rows');
        reply.rows.forEach(([label, value, extra]) => {
            const row = el('li');
            const name = el('span', '', String(label));
            if (extra) name.appendChild(el('small', '', String(extra)));
            row.append(name, el('b', '', String(value)));
            list.appendChild(row);
        });
        target.appendChild(list);
    }
    if (reply.note) target.appendChild(el('p', 'l1-as-note', reply.note));
    if (reply.buttons?.length) {
        const bar = el('div', 'l1-as-actions');
        reply.buttons.forEach((b) => {
            const button = el('button', '', b.label);
            button.type = 'button';
            button.addEventListener('click', () => {
                if (b.do) {
                    // a choice is used once, so nothing can be done twice
                    target.querySelectorAll('button, input, textarea').forEach((other) => { other.disabled = true; });
                    act(b);
                    return;
                }
                if (b.run) { b.run(); return; }
                if (b.ask) { run(b.ask, detectIntent(b.ask, caps)); return; }
                document.getElementById('ai-close')?.click();
                if (b.leave) openLeavePopup(b.leave);
                else window.location.hash = b.go;
            });
            bar.appendChild(button);
        });
        target.appendChild(bar);
    }
    if (reply.input) {
        // the person types the missing detail here; used once, like the buttons
        const { type = 'text', hint, value: start = '', label = 'Use this' } = reply.input;
        const form = el('form', 'l1-as-input');
        const field = el(type === 'date' ? 'input' : 'textarea');
        if (type === 'date') field.type = 'date';
        else { field.rows = start ? 3 : 2; field.maxLength = 300; field.placeholder = hint; }
        field.value = start;
        field.setAttribute('aria-label', hint);
        const send = el('button', '', label);
        send.type = 'submit';
        form.append(field, send);
        const submit = (e) => {
            e.preventDefault();
            const value = field.value.trim();
            if (!value || send.disabled) { field.focus(); return; }
            target.querySelectorAll('button, input, textarea').forEach((x) => { x.disabled = true; });
            act({ label: value, do: () => reply.input.do(value) });
        };
        form.addEventListener('submit', submit);
        field.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) submit(e); });
        target.appendChild(form);
        if (reply.input.focus) field.focus();
    }
    scroll();
}

/** Carry out the choice the user pressed and show what happened. */
async function act(choice) {
    if (!box()) return;
    bubble('user').textContent = choice.label;
    const target = bubble('assistant');
    target.textContent = 'Working…';
    scroll();
    try {
        render(target, await choice.do());
    } catch (err) {
        console.warn('[l1-assistant] action', choice.label, err);
        render(target, { text: 'Something went wrong. Please check the page before trying again.' });
    }
}

async function run(question, intent) {
    if (!box() || !intent) return;
    bubble('user').textContent = question;
    const target = bubble('assistant');
    target.textContent = 'Checking…';
    scroll();
    await reply(target, { ...intent, text: question });
}

async function reply(target, intent) {
    previous = { name: intent.name, period: intent.period || 'today' };
    try {
        if (!caps.intents.has(intent.name)) {
            // found, but not for this role: say why, or treat it as someone else's data
            const refused = refusalReply(intent.name, caps);
            if (refused) { render(target, refused); return; }
            intent = { ...intent, name: 'others' };
        }
        render(target, await answer(intent, caps));
    } catch (err) {
        console.warn('[l1-assistant]', intent.name, err);
        render(target, { text: 'I couldn’t load that just now. Please try again in a moment.' });
    }
}

/** Give the sentence to the existing chat, exactly as if it had just been sent. */
function toOldChat(text) {
    const input = document.getElementById('ai-input');
    const send = document.getElementById('ai-send');
    if (!input || !send) return;
    input.value = text;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    replaying = true;
    try { send.click(); } finally { replaying = false; }
}

/** Phrases we don't know: ask the interpreter what they mean. */
async function understand(text) {
    if (!box()) return;
    const asked = bubble('user');
    asked.textContent = text;
    const target = bubble('assistant');
    target.textContent = 'Checking…';
    scroll();
    const handOver = () => {
        asked.closest('.ai-message').remove();
        target.closest('.ai-message').remove();
        toOldChat(text);
    };
    let found;
    try {
        found = (await agentApi.interpret(text, previous)).data;
    } catch (err) {
        if (err.status !== 429) downUntil = Date.now() + RETRY_AFTER;
        console.warn('[l1-assistant] interpreter unavailable:', err.message);
        handOver();
        return;
    }
    if (found.intent === 'unknown') {
        // Y4: maybe it is a policy question. Answered only from HR's policy documents, with the source quoted.
        try {
            const p = (await agentApi.policyAnswer(text)).data;
            if (p && p.found) {
                const rows = (p.sources || []).map((s) => ['Source', s.source]);
                rows.push(['Not settled?', 'Please ask HR']);
                render(target, { text: p.answer, rows });
                return;
            }
        } catch (err) {
            console.warn('[l1-assistant] policy answers unavailable:', err.message);
        }
        render(target, {
            text: 'I’m not sure how to help with that yet.',
            buttons: [{ label: 'What can you do?', ask: 'What can you do?' }, { label: 'Ask the general chat', run: handOver }],
        });
        return;
    }
    await reply(target, { name: found.intent, period: found.period, text });
}

// the existing chat's step-by-step flows ask for a reply and offer "cancel"
function oldFlowWaiting() {
    const last = [...(box()?.querySelectorAll('.ai-message-assistant') || [])].pop();
    return !!last && !last.classList.contains('l1-as') && /cancel|please (type|enter|select)|type \**['"]?(yes|no)/i.test(last.textContent);
}

/** Take over the event only when we can answer it ourselves. */
function intercept(event, question) {
    const text = String(question || '').trim();
    if (replaying || !text || switchedOff() || oldFlowWaiting()) return;
    const intent = followUp(text, previous) || detectIntent(text, caps);
    // "cancel" and friends belong to the old chat; long text is not a question for us
    const askable = !intent && text.length <= 300 && text.includes(' ') && Date.now() >= downUntil;
    if (!intent && !askable) return;
    event.preventDefault();
    event.stopPropagation();
    const input = document.getElementById('ai-input');
    if (input) input.value = '';
    const send = document.getElementById('ai-send');
    if (send) send.disabled = true;
    if (intent) run(text, intent);
    else understand(text);
}

function decorateWelcome() {
    const list = document.querySelector('#ai-panel .ai-welcome .ai-suggestions');
    if (!list || list.dataset.l1) return;
    list.dataset.l1 = '1';
    list.replaceChildren(...(caps.scope === 'self' ? SUGGESTED : caps.suggested).map((q) => {
        const button = el('button', 'ai-suggestion', q);
        button.type = 'button';
        button.dataset.question = q;
        return button;
    }));
    const footer = document.querySelector('#ai-panel .ai-powered');
    if (footer) footer.textContent = caps.scope === 'self' ? 'Answers about your work come from your own records' : 'Answers come from the app’s own records for you and your team';
}

const openChat = () => {
    if (!document.getElementById('ai-panel')?.classList.contains('open')) document.getElementById('ai-fab')?.click();
};

/** Open the chat and ask a question, as if typed. Used by the Supervisor's toasts. */
export function askAssistant(question) {
    if (!started || switchedOff()) return false;
    openChat();
    run(question, detectIntent(question, caps));
    return true;
}

/** The capabilities this session was started with (null before initAssistant). */
export const assistantCaps = () => (started ? caps : null);

/**
 * Call once per signed-in user. role: 'L1'..'L4'; access: { isAdmin, isManager }
 * from getUserAccessContext(). Capture phase runs before the chat's own handlers.
 */
export function initAssistant(role, access = {}) {
    if (started) return caps;
    started = true;
    caps = capabilitiesFor(role, access);
    // L1's overdue / long-timer popups; popup buttons continue in the chat
    if (caps.scope === 'self' && !switchedOff()) {
        initWarnings({
            ask: (question) => { openChat(); run(question, detectIntent(question, caps)); },
            act: (choice) => { openChat(); act(choice); },
        });
    }

    document.addEventListener('click', (e) => {
        const suggestion = e.target.closest('#ai-panel .ai-suggestion');
        if (suggestion) intercept(e, suggestion.dataset.question);
        else if (e.target.closest('#ai-send')) intercept(e, document.getElementById('ai-input')?.value);
        else if (e.target.closest('#ai-fab')) decorateWelcome();
    }, true);
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey && e.target.id === 'ai-input') intercept(e, e.target.value);
    }, true);
    return caps;
}

/** Kept so the L1 shell's call site doesn't change. */
export function initL1Assistant() {
    return initAssistant('L1', { isAdmin: false, isManager: false });
}
