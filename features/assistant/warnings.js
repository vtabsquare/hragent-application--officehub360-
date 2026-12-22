// warnings.js - overdue and long-running-timer warnings, shared by the popups
// and the chat (L1 only). Nothing here writes to the app: a request for a new
// task or more time is an email draft that the user sends.
import { state } from '../../state.js';
import { apiBase } from '../../config.js';
import { getTotalSecondsToday, isCheckedIn } from '../attendanceRenderer.js';
import { fetchEmployeeLeaves } from '../leaveApi.js';
import { activeTimer, empId } from '../homeL1.js';
import { runningMeeting } from '../dailyMeetings.js';
import { detect, hm, runningSegment } from '../timeTrackerAgent.js';
import { showDialog, isDialogOpen } from '../supervisorUI.js';
import { extendSupervisor } from '../supervisorCompanion.js';
import { pressTimer } from './actions.js';
import { draftMoreTime, draftNewTask } from './requestDesk.js';
import { datesIn } from './details.js';
import { taskLabel } from '../taskLabel.js';

const LONG_RUN = 10 * 3600; // one unbroken run longer than this looks forgotten
const BASE = apiBase.replace(/\/$/, '');

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const lateText = (t) => (t.daysLate ? `${plural(t.daysLate, 'day')} overdue` : 'overdue today');
const today = () => new Date().toDateString();
const store = (key) => `l1_warn_${state.user?.id}_${key}`;
const read = (key) => { try { return localStorage.getItem(store(key)); } catch { return null; } };
const write = (key, value) => { try { localStorage.setItem(store(key), value); } catch { /* private mode */ } };
const snoozed = (key) => Date.now() < Number(read(`snooze_${key}`) || 0);
const snooze = (key, minutes) => write(`snooze_${key}`, String(Date.now() + minutes * 60000));

/** The running task if it has been running too long, even one left from an earlier day. */
export function longRun() {
    try {
        const timer = JSON.parse(localStorage.getItem(`tt_active_${state.user?.id}`) || 'null');
        const seconds = runningSegment(timer, new Date());
        if (!timer?.task_guid || seconds < LONG_RUN) return null;
        return { guid: timer.task_guid, name: taskLabel(timer, 'a task'), seconds };
    } catch {
        return null;
    }
}

const deadlines = (tasks) => detect({ now: new Date(), tasks }).find((f) => f.code === 'DEADLINES') || { overdue: [], dueToday: [] };

// ------------------------------------------------ request a task / more time
async function managerEmail() {
    try {
        const get = async (path) => (await fetch(`${BASE}${path}`, { cache: 'no-store' })).json();
        const map = (await get(`/api/team-management/hierarchy?search=${encodeURIComponent(empId())}&pageSize=25`)).items || [];
        const manager = map.find((i) => i.employeeId === empId())?.managerId;
        if (!manager) return '';
        const found = (await get(`/api/employees?search=${encodeURIComponent(manager)}&pageSize=25`)).employees || [];
        return found.find((e) => String(e.employee_id).toUpperCase() === manager)?.email || '';
    } catch {
        return ''; // the draft opens with an empty "To" instead
    }
}

async function draftCard(kind, task) {
    const to = await managerEmail();
    const who = state.user?.name || empId();
    const about = task ? `"${task.name}" (due ${task.day}, ${lateText(task)})` : '';
    const subject = kind === 'time' ? `More time needed: ${task?.name || 'my task'}` : 'Request for a new task';
    const body = [
        'Hi,', '',
        kind === 'time'
            ? `I need more time for ${about || 'my current task'}. Could we agree a new due date?`
            : `${about ? `My task ${about} needs to be reviewed. ` : ''}Could you assign me a new task?`,
        '', 'Thanks,', `${who} (${empId()})`,
    ].join('\n');
    const open = () => {
        window.location.href = `mailto:${encodeURIComponent(to)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
        return Promise.resolve({ text: 'I asked your email app to open the draft. It is not sent until you send it.' });
    };
    return {
        text: 'The app has no request for this, so here is an email draft for your manager.',
        rows: [['To', to || 'Add your manager'], ['Subject', subject]],
        note: body.replace(/\n+/g, ' '),
        buttons: [{ label: 'Open email draft', do: open }],
    };
}

/** Ask which task first when more than one is overdue or due today. */
async function request(kind, openTasks, intent = {}) {
    const text = intent.text || '';
    if (kind === 'new') return draftNewTask({ text });
    const [suggestedDate] = datesIn(text);
    const all = (await openTasks().catch(() => [])).filter((t) => t.guid);
    const q = text.toLowerCase();
    const words = q.match(/[a-z0-9]+/g)?.filter((w) => w.length > 2 && !['extend', 'due', 'date', 'task', 'more', 'time', 'the', 'for', 'need', 'friday', 'monday', 'tuesday', 'wednesday', 'thursday', 'tomorrow'].includes(w)) || [];
    const matched = words.length ? all.find((t) => words.some((w) => `${t.task_name || ''} ${t.task_id || ''}`.toLowerCase().includes(w))) : null;
    if (matched) return draftMoreTime({ task: { guid: matched.guid, name: taskLabel(matched), day: String(matched.due_date || '').slice(0, 10) }, suggestedDate: suggestedDate || '' }, openTasks);
    const { overdue, dueToday } = deadlines(all);
    const list = [...overdue, ...dueToday];
    if (list.length === 1) return draftMoreTime({ task: list[0], suggestedDate: suggestedDate || '' }, openTasks);
    return draftMoreTime({ suggestedDate: suggestedDate || '' }, openTasks);
}

// ------------------------------------------------------ what needs attention
async function attention(openTasks) {
    const [tasks, leaves] = await Promise.all([openTasks(), fetchEmployeeLeaves(empId(), true).catch(() => [])]);
    const { overdue, dueToday } = deadlines(tasks);
    const long = longRun();
    const active = activeTimer();
    const pending = leaves.filter((l) => String(l.status).toLowerCase() === 'pending').length;
    const rows = [];
    const buttons = [];
    if (!isCheckedIn() && !getTotalSecondsToday()) {
        rows.push(['Check in', 'Not yet today']);
        buttons.push({ label: 'Check me in', ask: 'Check me in' });
    }
    if (long) {
        rows.push([`“${long.name}” running`, hm(long.seconds)]);
        buttons.push({ label: 'Pause it', do: () => pressTimer(long.guid, long.name, false) });
    } else if (isCheckedIn() && (!active || active.paused) && !runningMeeting()) {
        rows.push(['Task timer', 'None running']);
        buttons.push({ label: 'Start a task', ask: 'Start a task timer' });
    }
    overdue.slice(0, 3).forEach((t) => rows.push([t.name, lateText(t)]));
    dueToday.slice(0, 3).forEach((t) => rows.push([t.name, 'due today']));
    if (overdue.length) buttons.push({ label: 'Ask for more time', ask: 'I need more time' }, { label: 'Request a new task', ask: 'Request a new task' });
    if (pending) rows.push(['Leave awaiting approval', pending]);
    if (new Date().getDay() === 5) buttons.push({ label: 'Check timesheet', ask: 'Is my timesheet submitted?' });
    return { text: rows.length ? 'Here’s what needs your attention.' : 'Nothing needs your attention right now.', rows, buttons };
}

export const warningSkills = (openTasks) => ({
    attention: () => attention(openTasks),
    request_task: (intent) => request('new', openTasks, intent),
    more_time: (intent) => request('time', openTasks, intent),
});

// ------------------------------------------------------------------- popups
/** chat.ask runs a typed question; chat.act runs one action. Both open the chat. */
export function initWarnings(chat) {
    extendSupervisor({
        findings: () => {
            const long = longRun();
            return long && !snoozed('long') ? [{ code: 'LONG_RUN', priority: 1, ...long }] : [];
        },
        handlers: {
            async LONG_RUN(f) {
                if (isDialogOpen()) return false;
                const canPause = activeTimer()?.task_guid === f.guid;
                const choice = await showDialog({
                    tone: 'bad', icon: 'fa-stopwatch', eyebrow: 'Supervisor · Time Tracker Agent', topic: 'a timer running for hours',
                    title: `Still working on “${f.name}”?`,
                    message: 'This timer has been running for a very long time without a break.',
                    facts: [{ label: 'Running for', value: hm(f.seconds) }],
                    primary: canPause ? 'Pause it now' : 'Open My Tasks',
                    secondary: 'I’m still working',
                    footnote: 'If some of this time wasn’t work, correct it on My Timesheet.',
                });
                snooze('long', choice === 'primary' ? 10 : 60);
                if (choice === 'primary' && canPause) chat.act({ label: 'Pause it now', do: () => pressTimer(f.guid, f.name, false) });
                else if (choice === 'primary') window.location.hash = '#/time-my-tasks';
                return true;
            },
            // one overdue task per round, each at most once a day; then the usual deadline card
            async DEADLINES(f, usual) {
                const task = f.overdue.find((t) => read(`asked_${t.key}`) !== today());
                if (!task || snoozed('overdue') || isDialogOpen()) return task ? false : usual();
                const choice = await showDialog({
                    tone: 'bad', icon: 'fa-triangle-exclamation', eyebrow: 'Supervisor · Time Tracker Agent', topic: 'an overdue task',
                    title: `“${task.name}” is ${lateText(task)}`,
                    message: 'What would you like to do?',
                    choices: [
                        { id: 'new', icon: 'fa-plus-circle', title: 'Request a new task', subtitle: 'Draft and send to your manager for approval' },
                        { id: 'time', icon: 'fa-clock', title: 'Ask for more time', subtitle: 'Ask your manager for a new due date' },
                        { id: 'done', icon: 'fa-check', title: 'It’s done', subtitle: 'Mark it done in the chat assistant' },
                    ],
                    secondary: 'Remind me later',
                });
                if (choice === 'new' || choice === 'time') {
                    write(`asked_${task.key}`, today());
                    chat.act({
                        label: choice === 'new' ? 'Request a new task' : 'Ask for more time',
                        do: () => (choice === 'new' ? draftNewTask({ task }) : draftMoreTime({ task })),
                    });
                } else if (choice === 'done') {
                    write(`asked_${task.key}`, today());
                    chat.ask(`Mark ${task.name} as done`);
                } else snooze('overdue', 120);
                return true;
            },
        },
        dockItems: () => [{ icon: 'fa-comments', title: 'Ask the assistant', subtitle: 'What needs my attention?', run: () => chat.ask('What needs my attention?') }],
    });
}
