// actions.js - things the L1 assistant can do after the user confirms.
// It never calls a write API itself. It presses the app's own buttons or fills
// the app's own forms, so checks, messages and saved records are the same as
// when the user does it by hand.
import { state } from '../../state.js';
import { apiBase } from '../../config.js';
import { fetchAttendanceStatus, getTotalSecondsToday, isCheckedIn } from '../attendanceRenderer.js';
import { handleAttendanceNav } from '../../pages/attendance.js';
import { fetchEmployeeLeaves } from '../leaveApi.js';
import { activeTimer, empId, fetchLogs } from '../homeL1.js';
import { hm, mondayOf, runningSegment, ymd } from '../timeTrackerAgent.js';
import { openLeavePopup } from '../leavePopup.js';
import { datesIn, halfDayIn, leaveDatesIn, leaveTypeIn, monthIn, reasonIn, timesIn } from './details.js';
import { composeReason, factIn } from './reasons.js';
import { showToast } from '../supervisorUI.js';
import { agentApi } from '../agentApi.js';
import { taskLabel } from '../taskLabel.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const $ = (selector) => document.querySelector(selector);
const nice = (value) => new Date(`${value}T00:00:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });

async function waitFor(check, ms = 20000) {
    const end = Date.now() + ms;
    while (Date.now() < end) {
        const value = check();
        if (value) return value;
        await sleep(300);
    }
    return null;
}

/** Open a page and wait for one of its elements. */
async function openPage(hash, selector) {
    if (window.location.hash !== hash) window.location.hash = hash;
    return waitFor(() => window.location.hash === hash && $(selector), 30000);
}

const cancel = { label: 'Cancel', do: async () => ({ text: 'Okay, nothing was changed.' }) };
const confirmCard = (text, yes, run, extra = {}) => ({ text, buttons: [{ label: yes, do: run }, cancel], ...extra });

// ---------------------------------------------------------- check in / out
async function attendanceAction(wanted) {
    const want = wanted === 'in';
    await fetchAttendanceStatus(state.user?.id);
    if (isCheckedIn() === want) return { text: `You’re already checked ${wanted}.` };
    const press = async () => {
        await fetchAttendanceStatus(state.user?.id);
        if (isCheckedIn() === want) return { text: `You’re already checked ${wanted}.` };
        const button = $('#timer-btn');
        if (!button) return { text: `I couldn’t find the Check ${want ? 'In' : 'Out'} button.` };
        button.click(); // the app's own flow: location, overtime question, errors
        const done = await waitFor(() => isCheckedIn() === want && !button.disabled, 60000);
        return done
            ? { text: `Done. You’re checked ${wanted}.`, rows: [['Time today', hm(getTotalSecondsToday())]] }
            : { text: `You aren’t checked ${wanted}. Please check the top bar.` };
    };
    return confirmCard(want ? 'Check you in now?' : 'Check you out now?', `Yes, check me ${wanted}`, press);
}

// ------------------------------------------------------------- task timers
const nameOf = (t) => taskLabel(t);
const isRunning = (guid) => { const a = activeTimer(); return !!a && a.task_guid === guid && !a.paused; };

/** The task running on the server: its guid, '' for none, or null when it can't be told. */
async function serverTimer() {
    try {
        const res = await fetch(`${apiBase.replace(/\/$/, '')}/api/time-entries/active/${encodeURIComponent(state.user?.id)}`, { cache: 'no-store' });
        const json = await res.json();
        if (!json.success) return null;
        return json.active_timer ? String(json.active_timer.task_guid || '') : '';
    } catch {
        return null;
    }
}

/** ok is true only when the server agrees. */
export async function pressTimer(guid, name, start) {
    if (isRunning(guid) === start) return { ok: true, text: start ? `“${name}” is already running.` : `“${name}” isn’t running.` };
    const row = `#app-content tr[data-guid="${CSS.escape(guid)}"] .toggle-timer`;
    const button = await openPage('#/time-my-tasks', row);
    if (!button) return { text: `I couldn’t find “${name}” on My Tasks. Please use its play button there.` };
    await sleep(800); // let the page settle its button states
    // right after check-in the page needs a moment to enable its play buttons
    const current = await waitFor(() => { const b = $(row); return b && !b.disabled && b; }, 8000) || $(row);
    if (!current || current.disabled) return { text: current?.title || 'That timer button isn’t available right now.' };
    if (isRunning(guid) !== start) current.click();
    if (!await waitFor(() => isRunning(guid) === start, 15000)) return { text: 'The timer didn’t change. Please check My Tasks.' };
    // the page updates before the server answers, so ask the server too
    await sleep(2500);
    const onServer = await serverTimer();
    if (onServer === null || (onServer === guid) !== start) return { text: `My Tasks changed, but the server hasn’t confirmed that “${name}” is ${start ? 'running' : 'paused'}. Please refresh and check.` };
    return { ok: true, text: `Done. “${name}” is ${start ? 'running' : 'paused'}.` };
}

/** A button that starts or pauses one task's timer, with the same confirm step as typing it. */
export function timerButton(task, start) {
    const guid = task.guid || task.task_guid;
    const name = nameOf(task);
    return {
        label: start ? `Start “${name}”` : `Pause “${name}”`,
        do: async () => confirmCard(start ? `Start the timer for “${name}”?` : `Pause “${name}”?`,
            start ? 'Yes, start it' : 'Yes, pause it', () => pressTimer(guid, name, start)),
    };
}

const IGNORE = new Set(['start', 'stop', 'pause', 'resume', 'play', 'task', 'timer', 'the', 'my', 'please', 'can', 'could', 'you', 'for', 'on', 'working', 'work']);

function matching(tasks, text) {
    const words = String(text || '').toLowerCase().match(/[a-z0-9]+/g)?.filter((w) => w.length > 1 && !IGNORE.has(w)) || [];
    if (!words.length) return [];
    const scored = tasks.map((t) => ({ t, score: words.filter((w) => `${t.task_name || ''} ${t.task_id || ''}`.toLowerCase().includes(w)).length }));
    const best = Math.max(0, ...scored.map((s) => s.score));
    return best ? scored.filter((s) => s.score === best).map((s) => s.t) : [];
}

async function taskTimer({ text }, openTasks) {
    const active = activeTimer();
    const stopping = /\b(stop|pause|niruthu)\b/i.test(text) || (!/\b(start|resume|play)\b/i.test(text) && active && !active.paused);
    if (stopping) {
        if (!active || active.paused) return { text: 'No task timer is running.' };
        const name = nameOf(active);
        const note = /\bstop\b/i.test(text) ? 'My Tasks has pause rather than stop, so I’ll pause it.' : '';
        return confirmCard(`Pause “${name}”?`, 'Yes, pause it', () => pressTimer(active.task_guid, name, false), { note });
    }
    if (!isCheckedIn()) return { text: 'Please check in before starting a task timer.', buttons: [{ label: 'Check me in', do: () => attendanceAction('in') }] };
    const tasks = (await openTasks()).filter((t) => t.guid);
    if (!tasks.length) return { text: 'You have no open task to start.' };
    const ask = (t) => confirmCard(`Start the timer for “${nameOf(t)}”?`, 'Yes, start it', () => pressTimer(t.guid, nameOf(t), true),
        active && !active.paused && active.task_guid !== t.guid ? { note: `“${nameOf(active)}” will be paused.` } : {});
    const found = matching(tasks, text);
    if (found.length === 1) return ask(found[0]);
    return {
        text: 'Which task should I start?',
        buttons: [...(found.length ? found : tasks).slice(0, 5).map((t) => ({ label: nameOf(t), do: async () => ask(t) })), cancel],
    };
}

// ------------------------------------------- leave, comp off, permission
function setField(id, value) {
    const field = document.querySelector(`#modal-overlay #${id}`);
    if (!field || !value) return false;
    if (field.tagName === 'SELECT' && ![...field.options].some((o) => o.value === value && !o.disabled)) return false;
    if (field.min && field.type === 'date' && value < field.min) return false;
    field.value = value;
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.dispatchEvent(new Event('change', { bubbles: true }));
    return field.value === value;
}

/** Offer to open the app's form with what was understood already filled in, when there isn't
 * enough to apply straight from the chat (e.g. permission times we couldn't make out). */
function formCard(tab, title, firstField, fields) {
    const known = fields.filter((f) => f.value);
    const open = async () => {
        document.getElementById('ai-close')?.click();
        await openLeavePopup(tab);
        if (!await waitFor(() => $(`#modal-overlay #${firstField}`), 15000)) return { text: 'I couldn’t open that form. Please use Leave in the top menu.' };
        await sleep(600);
        const missed = known.filter((f) => !setField(f.id, f.value));
        return {
            text: 'The form is open. Check it and press its button yourself; nothing is sent until you do.',
            note: missed.length ? `Please fill in yourself: ${missed.map((f) => f.label).join(', ')}.` : '',
        };
    };
    return {
        text: known.length ? `Here’s what I understood for your ${title}.` : `I’ll open the ${title} form.`,
        rows: known.map((f) => [f.label, f.shown || f.value]),
        buttons: [{ label: known.length ? 'Open filled form' : 'Open form', do: open, keepOpen: false }, cancel],
    };
}

/** Press the real Save/Submit button inside the already-open, already-filled popup and
 * confirm it actually closed (the app's own handler does the write and the checks). */
async function pressSubmit(submitId) {
    await sleep(400);
    const button = $(`#modal-overlay #${submitId}`);
    if (!button) return 'I couldn’t find the Save button on that form.';
    if (button.disabled) return 'The form isn’t ready to save yet (a required field may still be missing). Please check it and press Save yourself.';
    button.click(); // the app's own submit handler: validation, the write, and closing the popup
    const closed = await waitFor(() => !document.getElementById('modal-overlay'), 20000);
    return closed ? null : 'I pressed Save, but the form didn’t close, so I can’t confirm it went through. Please check it.';
}

async function fetchLeaveBalances() {
    try {
        const res = await fetch(`${apiBase.replace(/\/$/, '')}/api/leave-balance/all/${encodeURIComponent(empId())}`, { cache: 'no-store' });
        const json = await res.json();
        return json.balances || [];
    } catch {
        return [];
    }
}
const balanceFor = (balances, type) => Number(balances.find((b) => b.type === type)?.available || 0);

function daysBetween(from, to, half) {
    if (half) return 0.5;
    return Math.round((new Date(`${to}T00:00:00`) - new Date(`${from}T00:00:00`)) / 86400000) + 1;
}

/** The forms open over the page with the chat closed. Show the answer again once the form is done;
 * if the form is still open, say what happened beside it instead of covering it. */
function backToChat(reply) {
    if (document.getElementById('modal-overlay')) {
        showToast({ tone: 'warn', icon: 'fa-triangle-exclamation', kicker: 'Supervisor', title: 'This form still needs you', message: reply.text, duration: 0, key: 'form-help' });
    } else if (!document.getElementById('ai-panel')?.classList.contains('open')) document.getElementById('ai-fab')?.click();
    return reply;
}

const shortDay = (value) => new Date(`${value}T00:00:00`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
const leaveWords = ({ type, from, to, half }) => `${half ? 'a half day of ' : ''}${type.toLowerCase()} ${from === to ? `on ${shortDay(from)}` : `from ${shortDay(from)} to ${shortDay(to)}`}`;
const reasonFor = (ask) => ask.custom || composeReason(ask.fact, leaveWords(ask));

/** Pending requests of this type starting that day, read fresh. null = couldn't tell. */
async function pendingLeaves({ type, from }) {
    try {
        return (await fetchEmployeeLeaves(empId(), true)).filter((l) => String(l.start_date).slice(0, 10) === from
            && String(l.leave_type).toLowerCase() === type.toLowerCase() && String(l.status).toLowerCase() === 'pending').length;
    } catch {
        return null;
    }
}

function doApplyLeave(ask, compensation, openTasks) {
    return async () => {
        const { type, from, to, half } = ask;
        const before = await pendingLeaves(ask);
        document.getElementById('ai-close')?.click();
        await openLeavePopup('leave');
        if (!await waitFor(() => $('#modal-overlay #leaveType'), 15000)) return backToChat({ text: 'I couldn’t open the leave form. Please use Leave in the top menu.' });
        await sleep(600);
        setField('leaveType', type);
        setField('dayDuration', half ? 'half' : 'full');
        setField('startDate', from);
        setField('endDate', to);
        setField('reason', reasonFor(ask));
        await sleep(500); // the form re-checks balance and enables Paid/Unpaid after these change
        if (!await waitFor(() => setField('compensationType', compensation), 6000)) {
            return backToChat({ text: `The form wouldn’t accept “${compensation}” for this leave. Please choose the compensation type on the form yourself and press Save.` });
        }
        const problem = await pressSubmit('submit-leave-btn');
        if (problem) return backToChat({ text: problem });
        const after = await pendingLeaves(ask);
        if (!after || before === null || after <= before) {
            return backToChat({
                text: after === null || before === null ? 'The form was sent, but I couldn’t read your leave list to confirm it.' : 'The form closed, but I can’t see the new request in your leave list yet.',
                note: 'Please check My Leaves before applying again.',
                buttons: [{ label: 'Open My Leaves', go: '#/leave-my' }],
            });
        }
        const reply = {
            text: `Done. Your ${type.toLowerCase()} for ${nice(from)}${to !== from ? ` to ${nice(to)}` : ''} (${compensation.toLowerCase()}) is waiting for approval. I’ll let you know once it’s decided.`,
            buttons: [],
        };
        // away today with work due: offer to ask for more time
        const today = ymd(new Date());
        if (from <= today && to >= today && !half) {
            const due = (await openTasks().catch(() => [])).filter((t) => t.due_date && String(t.due_date).slice(0, 10) <= today);
            if (due.length) {
                reply.note = `${due.length === 1 ? `“${nameOf(due[0])}” is` : `${due.length} tasks are`} due today or overdue.`;
                reply.buttons.push({ label: 'Ask for more time', ask: 'I need more time' });
            }
        }
        return backToChat(reply);
    };
}

const REASONS = [
    ['I’m not feeling well', { how: 'clause', text: 'I am not feeling well' }],
    ['Medical appointment', { how: 'for', text: 'a medical appointment' }],
    ['Family function', { how: 'due to', text: 'a family function' }],
    ['Personal work', { how: 'for', text: 'personal work' }],
];
/** What the person typed as the reason: a short fact goes into the sentence, anything longer is kept as it is. */
const typedReason = (value) => {
    const fact = value.length < 60 && !/[.!?].+/.test(value) ? factIn(value) || { how: 'for', text: value.replace(/[.!?]+$/, '') } : null;
    return fact ? { fact, custom: '' } : { fact: null, custom: value[0].toUpperCase() + value.slice(1) };
};

/** Asks for one missing detail at a time, then shows the finished request. Nothing is saved before "Yes". */
async function leaveStep(ask, openTasks) {
    const next = (change) => leaveStep({ ...ask, ...change }, openTasks);
    const sorry = ask.type === 'Sick Leave' && ask.fact?.how === 'clause' && /^I\b/.test(ask.fact.text) && !ask.met ? 'Sorry to hear that. ' : '';
    if (!ask.from) {
        const now = new Date();
        const today = ymd(now);
        const tomorrow = ymd(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1));
        const label = (d) => (d === today ? 'Today' : d === tomorrow ? 'Tomorrow' : nice(d));
        const length = ask.days > 1 ? ask.days : 1;
        const until = (d) => { const e = new Date(`${d}T00:00:00`); e.setDate(e.getDate() + length - 1); return ymd(e); };
        if (ask.options) {
            const [first, last] = [ask.options[0], ask.options[ask.options.length - 1]];
            return {
                text: `${sorry}Which day is it for?`,
                buttons: [
                    ...ask.options.map((d) => ({ label: label(d), do: () => next({ from: d, to: d, met: true }) })),
                    { label: daysBetween(first, last) === 2 ? 'Both days' : `${shortDay(first)} to ${shortDay(last)}`, do: () => next({ from: first, to: last, half: false, met: true }) },
                    cancel,
                ],
            };
        }
        return {
            text: `${sorry}${length > 1 ? `Which day should the ${length} days start?` : 'Which day is the leave for?'}`,
            buttons: [...[today, tomorrow].map((d) => ({ label: label(d), do: () => next({ from: d, to: until(d), met: true }) })), cancel],
            input: { type: 'date', hint: 'Another date', label: 'Use this date', do: (d) => next({ from: d, to: until(d), met: true }) },
        };
    }
    if (ask.half && ask.to !== ask.from) ask = { ...ask, to: ask.from };
    const balances = await fetchLeaveBalances();
    if (!ask.type) {
        const option = (name) => {
            const left = balanceFor(balances, name);
            return { label: `${name} (${left > 0 ? `${left} day${left === 1 ? '' : 's'} left` : 'no balance, unpaid'})`, do: () => next({ type: name }) };
        };
        return { text: 'Which type of leave?', buttons: [option('Casual Leave'), option('Sick Leave'), cancel] };
    }
    const askReason = (text, value = '') => ({
        text,
        buttons: [
            ...REASONS.filter(([l]) => (ask.type === 'Sick Leave' ? !/Family|Personal/.test(l) : !/feeling/.test(l)))
                .map(([l, fact]) => ({ label: l, do: () => next({ fact, custom: '', met: true }) })),
            cancel,
        ],
        input: { hint: 'Or type a reason', value, label: 'Use this', focus: !!value, do: (v) => next({ ...(value ? { custom: v } : typedReason(v)), met: true }) },
    });
    if (!reasonFor(ask)) return askReason('What reason shall I give?');

    const { type, from, to, half } = ask;
    const available = balanceFor(balances, type);
    const needed = daysBetween(from, to, half);
    const paid = !half && available >= needed; // the leave form records every half day as unpaid
    const compensation = paid ? 'Paid' : 'Unpaid';
    return {
        text: `${sorry}Here’s your ${type.toLowerCase()} request. Shall I apply it?`,
        rows: [
            ['Type', type],
            ...(from === to ? [['Date', nice(from)]] : [['From', nice(from)], ['To', nice(to)]]),
            ['Duration', half ? 'Half day' : `${needed} day${needed === 1 ? '' : 's'}`],
            ['Pay', compensation],
            ['Reason', reasonFor(ask)],
        ],
        note: paid ? `You have ${available} day${available === 1 ? '' : 's'} of ${type.toLowerCase()} left.`
            : half ? 'The leave form records half days as unpaid.'
                : `You don’t have enough ${type.toLowerCase()} balance (${available} left), so this will be unpaid.`,
        buttons: [
            { label: 'Yes, apply it', do: doApplyLeave(ask, compensation, openTasks) },
            { label: 'Change the reason', do: async () => askReason('What should the reason say?', reasonFor(ask)) },
            ...(from === to ? [{ label: half ? 'Full day' : 'Half day', do: () => next({ half: !half, met: true }) }] : []),
            cancel,
        ],
    };
}

const applyLeave = ({ text }, openTasks) => leaveStep({ ...leaveDatesIn(text), type: leaveTypeIn(text), half: halfDayIn(text), fact: factIn(text), custom: '' }, openTasks);

/** "I'm away today" (also one of the answers to the check-in question). */
function away({ text }, openTasks) {
    const { from = ymd(new Date()), to = from } = leaveDatesIn(text);
    return {
        text: from === ymd(new Date()) ? 'Okay, I won’t ask you to check in today. What shall I apply for?' : 'What shall I apply for?',
        buttons: [
            { label: 'Leave', do: () => leaveStep({ from, to, type: leaveTypeIn(text), half: halfDayIn(text), fact: null, custom: '' }, openTasks) },
            { label: 'Permission for a few hours', do: async () => applyPermission({ text: `permission ${from}` }) },
            { label: 'Nothing, it’s already agreed', do: async () => ({ text: 'All right. Nothing was applied.' }) },
        ],
    };
}

async function pastAttendance() {
    return {
        text: 'I can’t correct a past check-in or check-out myself yet. Your manager or HR can do it.',
        note: 'Open the day first, so you can tell them the right time.',
        buttons: [{ label: 'Open My Attendance', go: '#/attendance-my' }],
    };
}

function doApplyCompOff(worked, reason) {
    return async () => {
        document.getElementById('ai-close')?.click();
        await openLeavePopup('compoff');
        if (!await waitFor(() => $('#modal-overlay #dateWorked'), 15000)) return backToChat({ text: 'I couldn’t open the comp off form. Please use Leave in the top menu.' });
        await sleep(600);
        setField('dateWorked', worked);
        setField('reason', reason);
        const problem = await pressSubmit('submit-compoff-btn');
        if (problem) return backToChat({ text: problem });
        return backToChat({ text: `Done. Your comp off request for ${nice(worked)} has been submitted and is waiting for approval.` });
    };
}

function applyCompOff({ text }) {
    const [worked] = datesIn(text, new Date(), true);
    const date = worked || ymd(new Date());
    let reason = reasonIn(text);
    if (reason.length < 20) reason = reason ? `${reason} — worked on this day and am requesting comp off in return.` : 'Worked on this day and would like to request comp off in return.';
    return confirmCard(`Request comp off for working on ${nice(date)}?`, 'Yes, request it', doApplyCompOff(date, reason), {
        rows: [['Date worked', nice(date)], ['Reason', reason]],
    });
}

function doApplyPermission(date, from, to, reason) {
    return async () => {
        document.getElementById('ai-close')?.click();
        await openLeavePopup('permission');
        if (!await waitFor(() => $('#modal-overlay #permissionDate'), 15000)) return backToChat({ text: 'I couldn’t open the permission form. Please use Leave in the top menu.' });
        await sleep(600);
        setField('permissionDate', date);
        setField('permissionStartTime', from);
        setField('permissionEndTime', to);
        setField('permissionReason', reason);
        const problem = await pressSubmit('submit-permission-btn');
        if (problem) return backToChat({ text: problem });
        return backToChat({ text: `Done. Your permission request for ${nice(date)}, ${from}–${to}, has been submitted and is waiting for approval.` });
    };
}

function applyPermission({ text }, given = '') {
    const [date] = datesIn(text);
    const times = timesIn(text);
    const day = date || ymd(new Date());
    if (!times) {
        return formCard('permission', 'permission request', 'permissionDate', [
            { id: 'permissionDate', label: 'Date', value: day, shown: nice(day) },
            { id: 'permissionReason', label: 'Reason', value: composeReason(factIn(text), `a short permission on ${shortDay(day)}`, 'request') },
        ]);
    }
    const slot = `a short permission on ${shortDay(day)}, ${times.from} to ${times.to}`;
    const reason = given || composeReason(factIn(text), slot, 'request');
    if (!reason) {
        return {
            text: 'What reason shall I give for the permission?',
            buttons: [cancel],
            input: { hint: 'For example: bank work', do: async (v) => { const t = typedReason(v); return applyPermission({ text }, t.custom || composeReason(t.fact, slot, 'request')); } },
        };
    }
    return confirmCard(`Request permission on ${nice(day)}, ${times.from}–${times.to}?`, 'Yes, request it', doApplyPermission(day, times.from, times.to, reason), {
        rows: [['Date', nice(day)], ['Time', `${times.from}–${times.to}`], ['Reason', reason]],
    });
}

async function cancelLeave() {
    const pending = [...await fetchEmployeeLeaves(empId(), true)].filter((l) => String(l.status).toLowerCase() === 'pending');
    if (!pending.length) return { text: 'You have no pending leave request to cancel.' };
    const press = (leave) => async () => {
        const start = String(leave.start_date);
        const find = () => [...document.querySelectorAll('#app-content button[onclick^="cancelLeave("]')]
            .find((b) => b.getAttribute('onclick').includes(`'${leave.leave_type}', '${start}`));
        window.location.hash = '#/leave-my';
        document.getElementById('ai-close')?.click();
        const button = await waitFor(find, 30000);
        if (!button) return { text: 'Please use the Cancel button beside that request on My Leaves.' };
        button.click(); // opens the app's own "are you sure" box
        return { text: 'I’ve opened the app’s confirmation. Choose there whether to cancel it.' };
    };
    return {
        text: 'Which pending request do you want to cancel?',
        buttons: [...pending.slice(0, 4).map((l) => ({ label: `${l.leave_type} · ${nice(String(l.start_date).slice(0, 10))}`, do: press(l) })), cancel],
    };
}

// --------------------------------------------------------------- timesheet
const shownWeek = () => {
    const first = String($('#ts-week-label')?.textContent || '').split(' - ')[0].trim();
    const date = new Date(first);
    return Number.isNaN(date.getTime()) ? null : ymd(date);
};

async function submitTimesheet({ period }) {
    const monday = mondayOf(new Date());
    if (period === 'lastweek') monday.setDate(monday.getDate() - 7);
    const target = ymd(monday);
    if (!await openPage('#/time-my-timesheet', '#ts-week-label')) return { text: 'I couldn’t open My Timesheet.' };
    for (let i = 0; i < 12; i += 1) {
        const shown = await waitFor(shownWeek, 10000);
        if (!shown || shown === target) break;
        const before = $('#ts-week-label').textContent;
        $(shown > target ? '#ts-prev-week' : '#ts-next-week')?.click();
        await waitFor(() => $('#ts-week-label') && $('#ts-week-label').textContent !== before, 20000);
    }
    await sleep(2500); // the page loads the week's approval status after drawing
    if (shownWeek() !== target) return { text: 'I couldn’t show that week. Please pick it on My Timesheet and press Submit.' };
    const button = $('#ts-submit');
    if (!button) return { text: 'I couldn’t find the Submit button on My Timesheet.' };
    if (button.disabled) return { text: `That week is already ${button.textContent.trim().toLowerCase()}.` };

    const label = $('#ts-week-label').textContent.trim();
    const sunday = new Date(monday);
    sunday.setDate(sunday.getDate() + 6);
    const logs = await fetchLogs(target, ymd(sunday));
    const press = async () => {
        const now = $('#ts-submit');
        if (window.location.hash !== '#/time-my-timesheet' || $('#ts-week-label')?.textContent.trim() !== label || !now || now.disabled) {
            return { text: 'The timesheet page changed, so I didn’t submit. Ask me again.' };
        }
        now.click();
        const done = await waitFor(() => /pending|approved/i.test($('#ts-submit')?.textContent || ''), 60000);
        return { text: done ? 'Done. The timesheet is submitted and waiting for approval.' : 'I couldn’t confirm it was submitted. Check My Timesheet before trying again.' };
    };
    return confirmCard(`Submit this timesheet to your admin?`, 'Yes, submit it', press, {
        rows: [['Week', label], ['Task time logged', hm(logs.reduce((s, l) => s + Number(l.seconds || 0), 0))]],
        note: 'Look over the grid on the page first.',
    });
}

// -------------------------------------------------------------- attendance
async function submitAttendance({ text }) {
    if (!await openPage('#/attendance-my', '#submit-attendance-btn')) return { text: 'I couldn’t open My Attendance.' };
    const now = new Date();
    const month = monthIn(text);
    if (month !== null) {
        const year = month > now.getMonth() ? now.getFullYear() - 1 : now.getFullYear();
        for (let i = 0; i < 12; i += 1) {
            const shown = state.currentAttendanceDate;
            const diff = (year - shown.getFullYear()) * 12 + month - shown.getMonth();
            if (!diff) break;
            await handleAttendanceNav(diff < 0 ? 'prev' : 'next'); // the page's own month arrows
        }
    }
    await sleep(2500); // the page checks whether this month was already sent
    const date = new Date(state.currentAttendanceDate);
    const label = date.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
    const button = $('#submit-attendance-btn');
    if (!button) return { text: 'I couldn’t find the Submit Attendance button.' };
    if (button.disabled) return { text: `Attendance for ${label} is already submitted.` };
    const press = async () => {
        const current = $('#submit-attendance-btn');
        if (window.location.hash !== '#/attendance-my' || state.currentAttendanceDate.getMonth() !== date.getMonth() || !current || current.disabled) {
            return { text: 'The attendance page changed, so I didn’t submit. Ask me again.' };
        }
        current.click(); // the app asks "are you sure" itself
        const done = await waitFor(() => $('#submit-attendance-btn')?.disabled && /submitted/i.test($('#submit-attendance-btn').textContent), 20000);
        return { text: done ? `Done. Attendance for ${label} is submitted.` : 'It wasn’t submitted.' };
    };
    return confirmCard(`Submit your attendance for ${label}?`, 'Yes, submit it', press, {
        note: date.getMonth() === now.getMonth() ? 'This month isn’t over yet, and the app locks it after you submit.' : 'The app will ask you once more.',
    });
}

// ------------------------------------------------------------- wrap up day
/** One question at a time: pause the task, review the day, then check out. */
async function wrapUp() {
    const skip = (next) => ({ label: 'Skip', do: next });
    const then = (action, next) => async () => {
        const result = await action();
        const after = await next();
        return { ...after, text: `${result.text} ${after.text}` };
    };

    const checkOut = async () => {
        await fetchAttendanceStatus(state.user?.id);
        if (!isCheckedIn()) return { text: 'You’re checked out. That’s your day wrapped up.' };
        const card = await attendanceAction('out');
        return { ...card, text: 'Last step: check you out now?' };
    };
    const review = async () => {
        const logs = await fetchLogs(ymd(), ymd());
        const tasks = logs.reduce((s, l) => s + Number(l.seconds || 0), 0) + runningSegment(activeTimer(), new Date());
        const friday = new Date().getDay() === 5;
        return {
            text: friday ? 'Here’s today. It’s Friday, so check your timesheet too.' : 'Here’s today.',
            rows: [['Checked in', hm(getTotalSecondsToday())], ['Task time', hm(tasks)]],
            buttons: [
                { label: 'Continue', do: checkOut },
                ...(friday ? [{ label: 'Submit timesheet', do: () => submitTimesheet({ period: 'week' }) }] : []),
                cancel,
            ],
        };
    };

    const active = activeTimer();
    if (!active || active.paused) return review();
    const name = nameOf(active);
    return {
        text: `First, pause “${name}”?`,
        buttons: [{ label: 'Yes, pause it', do: then(() => pressTimer(active.task_guid, name, false), review) }, skip(review), cancel],
    };
}

async function markTaskDone({ text }, openTasks) {
    const tasks = (await openTasks()).filter((t) => t.guid);
    if (!tasks.length) return { text: 'You have no open tasks to mark as done.' };
    const found = matching(tasks, text);
    const pick = (t) => confirmCard(`Mark “${nameOf(t)}” as Completed?`, 'Yes, mark it done', async () => {
        const res = await fetch(`${apiBase.replace(/\/$/, '')}/api/tasks/${encodeURIComponent(t.guid)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ task_status: 'Completed' }),
        });
        const json = await res.json().catch(() => ({}));
        if (!res.ok || json.success === false) return { text: `Couldn’t update “${nameOf(t)}”: ${json.error || 'server error'}.` };
        const stillOpen = (await openTasks().catch(() => [])).some((x) => x.guid === t.guid);
        return stillOpen
            ? { text: `The server accepted it, but “${nameOf(t)}” still appears open. Please check My Tasks.` }
            : { text: `Done. “${nameOf(t)}” is marked Completed.` };
    }, { rows: [['Task', nameOf(t)], ...(t.project_id ? [['Project', t.project_id]] : [])] });
    if (found.length === 1) return pick(found[0]);
    return {
        text: 'Which task did you finish?',
        buttons: [...(found.length ? found : tasks).slice(0, 6).map((t) => ({ label: nameOf(t), do: async () => pick(t) })), cancel],
    };
}

function secondsIn(text) {
    const m = String(text || '').toLowerCase().match(/(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b/);
    if (!m) return 0;
    const n = Number(m[1]);
    if (!Number.isFinite(n) || n <= 0) return 0;
    return Math.round(n * (/^m/.test(m[2]) ? 60 : 3600));
}

async function logHours({ text }, openTasks) {
    const secs = secondsIn(text);
    if (!secs) return { text: 'How much time should I log? (e.g. “log 2 hours on payroll api”)' };
    const tasks = (await openTasks()).filter((t) => t.guid);
    if (!tasks.length) return { text: 'You have no open tasks to log time on.' };
    const [day] = datesIn(text, new Date(), true);
    const workDate = day || ymd(new Date());
    const found = matching(tasks, text);
    const confirmLog = (t) => confirmCard(`Log ${hm(secs)} on “${nameOf(t)}”?`, 'Yes, log it', async () => {
        const res = await fetch(`${apiBase.replace(/\/$/, '')}/api/time-tracker/task-log`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                employee_id: empId(),
                project_id: t.project_id || '',
                task_guid: t.guid,
                task_id: t.task_id || '',
                task_name: t.task_name || t.task_id || '',
                seconds: secs,
                work_date: workDate,
                description: t.task_name || t.task_id || '',
            }),
        });
        const json = await res.json().catch(() => ({}));
        if (!res.ok || json.success === false) return { text: `Couldn’t log time: ${json.error || 'server error'}.` };
        return { text: `Done. Logged ${hm(secs)} on “${nameOf(t)}” for ${nice(workDate)}.` };
    }, { rows: [['Task', nameOf(t)], ['Time', hm(secs)], ['Date', nice(workDate)]] });
    if (found.length === 1) return confirmLog(found[0]);
    return {
        text: `Which task should I log ${hm(secs)} on?`,
        buttons: [...(found.length ? found : tasks).slice(0, 6).map((t) => ({ label: nameOf(t), do: async () => confirmLog(t) })), cancel],
    };
}

async function reportBlocker({ text }, openTasks) {
    const tasks = (await openTasks()).filter((t) => t.guid);
    const found = matching(tasks, text);
    const target = found[0] || tasks[0];
    const qList = (await agentApi.myQuestions().catch(() => ({}))).data || [];
    const openQ = qList.find((q) => q.scenario_id === 'K6');
    const sendBlocker = (note) => async () => {
        if (openQ) {
            await agentApi.answerQuestion(openQ.workflow_id, 'blocked', note);
            return { text: 'Done. I’ve recorded the blocker and notified your manager.' };
        }
        await agentApi.event('project', `${empId()} reported a blocker${target ? ` on ${nameOf(target)}` : ''}: ${note}`).catch(() => {});
        return { text: 'Noted. I’ve logged this blocker for your manager.' };
    };
    return {
        text: `What is blocking you${target ? ` on “${nameOf(target)}”` : ''}?`,
        buttons: [cancel],
        input: { hint: 'e.g. Waiting on API credentials from Ramesh', label: 'Send to manager', focus: true, do: sendBlocker },
    };
}

async function assetFault({ text }) {
    const what = String(text || '').trim().slice(0, 200) || 'Hardware / asset issue';
    return confirmCard('Report this asset issue to IT / Admin?', 'Yes, report it', async () => {
        try {
            await agentApi.assetFault('', what, 'Reported via assistant');
            return { text: 'Done. Your asset fault report has been logged for the asset owner.' };
        } catch (err) {
            return { text: `Couldn’t send the report (${err.message || 'service unavailable'}).`, buttons: [{ label: 'Open Assets', go: '#/assets' }] };
        }
    }, { rows: [['Issue', what]] });
}

async function wfhRequest({ text }) {
    const [day] = datesIn(text);
    const when = day ? nice(day) : 'tomorrow';
    return {
        text: 'This portal does not have a Work From Home (WFH) request form yet, so I cannot submit one automatically.',
        note: 'You can apply Casual Leave instead, or open My Attendance / email your manager.',
        buttons: [
            { label: 'Apply Casual Leave instead', ask: `Apply casual leave on ${day || 'tomorrow'}` },
            { label: 'Open My Attendance', go: '#/attendance-my' },
        ],
    };
}

export const actions = (openTasks) => ({
    check_in: () => attendanceAction('in'),
    check_out: () => attendanceAction('out'),
    task_timer: (intent) => taskTimer(intent, openTasks),
    apply_leave: async (intent) => applyLeave(intent, openTasks),
    away: async (intent) => away(intent, openTasks),
    past_attendance: pastAttendance,
    apply_compoff: async (intent) => applyCompOff(intent),
    apply_permission: async (intent) => applyPermission(intent),
    cancel_leave: cancelLeave,
    submit_timesheet: submitTimesheet,
    submit_attendance: submitAttendance,
    wrap_up: wrapUp,
    mark_task_done: (intent) => markTaskDone(intent, openTasks),
    log_hours: (intent) => logHours(intent, openTasks),
    report_blocker: (intent) => reportBlocker(intent, openTasks),
    asset_fault: assetFault,
    wfh_request: wfhRequest,
});
