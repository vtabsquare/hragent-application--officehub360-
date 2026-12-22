// skills.js - answers for the L1 assistant. Answers are read-only GET requests
// for the signed-in user; changes go through actions.js after a confirm. Each skill returns { text, rows, note, buttons }.
import { state } from '../../state.js';
import { apiBase } from '../../config.js';
import { fetchMonthlyAttendance } from '../attendanceApi.js';
import { fetchShiftSettings } from '../shiftSettingsApi.js';
import { getHolidays } from '../holidaysApi.js';
import { fetchEmployeeLeaves } from '../leaveApi.js';
import { computeIsLateForShift, minCheckInTime, formatAttendanceDisplayTime } from '../shiftLate.js';
import { getTotalSecondsToday, isCheckedIn } from '../attendanceRenderer.js';
import { activeTimer, empId, fetchLogs, projectBreakdown } from '../homeL1.js';
import { meetingSeconds, refreshMeetings, runningMeeting } from '../dailyMeetings.js';
import { activeTaskSeconds, detect, hm, mondayOf, runningSegment, ymd } from '../timeTrackerAgent.js';
import { actions, timerButton } from './actions.js';
import { longRun, warningSkills } from './warnings.js';
import { teamSkills } from './teamSkills.js';
import { taskLabel } from '../taskLabel.js';

const BASE = apiBase.replace(/\/$/, '');
const CLOSED = /^(done|completed|closed|cancelled|canceled|inactive|deleted)$/i;

async function getJSON(path) {
    const res = await fetch(`${BASE}${path}`, { cache: 'no-store' });
    const json = await res.json().catch(() => null);
    if (!res.ok || !json || json.success === false) throw new Error(`Request failed: ${path}`);
    return json;
}

const firstName = () => String(state.user?.name || '').trim().split(/\s+/)[0] || 'there';
const asDate = (value) => new Date(`${String(value).slice(0, 10)}T00:00:00`);
const nice = (value) => asDate(value).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const addDays = (date, n) => { const d = new Date(date); d.setDate(d.getDate() + n); return d; };
const link = (label, go) => ({ label, go });
const ask = (label, question = label) => ({ label, ask: question });

const openTasks = async () => {
    const q = new URLSearchParams({ user_id: empId(), user_name: state.user?.name || '', user_email: state.user?.email || '', role: 'l1' });
    return ((await getJSON(`/api/my-tasks?${q}`)).tasks || []).filter((t) => !CLOSED.test(String(t.task_status || '').trim()));
};

// first check-in of the day, merged the same way the attendance page does it
const firstIn = (records, record) => {
    const marked = records.lateMarkers?.[record.day]?.checkIn;
    return marked ? minCheckInTime(record.checkIn, marked) || marked : record.checkIn;
};

const monthCache = (cache) => async (date) => {
    const key = `${date.getFullYear()}-${date.getMonth()}`;
    if (!cache.has(key)) cache.set(key, fetchMonthlyAttendance(empId(), date.getFullYear(), date.getMonth() + 1, true));
    return cache.get(key);
};

const MONTH_ABBR = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];

/** Which year/month a period like 'lastmonth' or 'nov' points to. current = that is this calendar month. */
function monthTarget(period, now = new Date()) {
    if (period === 'lastmonth') {
        const d = new Date(now.getFullYear(), now.getMonth() - 1, 1);
        return { year: d.getFullYear(), month: d.getMonth(), label: 'Last month', current: false };
    }
    const idx = MONTH_ABBR.indexOf(period);
    if (idx !== -1) {
        let year = now.getFullYear();
        if (idx > now.getMonth()) year -= 1; // a named month is always the most recent one that has passed
        const current = year === now.getFullYear() && idx === now.getMonth();
        const label = `${MONTH_NAMES[idx]}${year === now.getFullYear() ? '' : ` ${year}`}`;
        return { year, month: idx, label, current };
    }
    return { year: now.getFullYear(), month: now.getMonth(), label: 'This month', current: true };
}

const rangeOf = (period, now = new Date()) => {
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    if (period === 'yesterday') return [addDays(today, -1), addDays(today, -1), 'yesterday'];
    if (period === 'week') return [mondayOf(today), today, 'this week'];
    if (period === 'lastweek') return [addDays(mondayOf(today), -7), addDays(mondayOf(today), -1), 'last week'];
    if (period === 'month') return [new Date(today.getFullYear(), today.getMonth(), 1), today, 'this month'];
    if (period === 'lastmonth' || MONTH_ABBR.includes(period)) {
        const t = monthTarget(period, now);
        const from = new Date(t.year, t.month, 1);
        const to = t.current ? today : new Date(t.year, t.month + 1, 0);
        return [from, to, t.label.toLowerCase()];
    }
    return [today, today, 'today'];
};

// ------------------------------------------------------------------ skills
async function leaveBalance() {
    const { balances = [] } = await getJSON(`/api/leave-balance/all/${encodeURIComponent(empId())}`);
    const rows = ['Casual Leave', 'Sick Leave', 'Comp off']
        .map((type) => balances.find((b) => b.type === type))
        .filter(Boolean)
        .map((b) => [b.type, plural(Number(b.available || 0), 'day'), `used ${b.consumed} of ${b.annual_quota}`]);
    if (!rows.length) return { text: 'I couldn’t find any leave balance for you.' };
    const total = balances.filter((b) => ['Casual Leave', 'Sick Leave', 'Comp off'].includes(b.type)).reduce((s, b) => s + Number(b.available || 0), 0);
    return {
        text: total ? `You have ${plural(total, 'day')} of leave available.` : 'You have no paid leave left. A new request would be unpaid.',
        rows,
        buttons: [{ label: 'Apply leave', leave: 'leave' }, ask('Leave status', 'Show my leave status')],
    };
}

async function leaveStatus() {
    const leaves = [...await fetchEmployeeLeaves(empId(), true)].sort((a, b) => String(b.start_date).localeCompare(String(a.start_date)));
    if (!leaves.length) return { text: 'You haven’t applied for any leave yet.', buttons: [{ label: 'Apply leave', leave: 'leave' }] };
    const pending = leaves.filter((l) => String(l.status).toLowerCase() === 'pending');
    const latest = leaves[0];
    const reason = String(latest.status).toLowerCase() === 'rejected' ? latest.rejection_reason || latest.approval_comments : '';
    return {
        text: pending.length
            ? `${plural(pending.length, 'leave request')} still waiting for approval.`
            : `Nothing is pending. Your latest, ${latest.leave_type} on ${nice(latest.start_date)}, is ${latest.status}.`,
        rows: leaves.slice(0, 4).map((l) => [`${l.leave_type} · ${nice(l.start_date)}`, l.status, plural(Number(l.total_days || 0), 'day')]),
        note: reason ? `Reason given: ${reason}` : '',
        buttons: [link('View all', '#/leave-my')],
    };
}

async function holiday() {
    const today = ymd();
    const next = (await getHolidays())
        .map((h) => ({ date: String(h.crc6f_date || '').slice(0, 10), name: h.crc6f_holidayname || h.crc6f_name || 'Holiday' }))
        .filter((h) => h.date >= today)
        .sort((a, b) => a.date.localeCompare(b.date));
    if (!next.length) return { text: 'I couldn’t find any upcoming holiday.' };
    return {
        text: `The next holiday is ${next[0].name} on ${nice(next[0].date)}.`,
        rows: next.slice(1, 4).map((h) => [h.name, nice(h.date)]),
    };
}

async function running() {
    const active = activeTimer();
    await refreshMeetings();
    const meeting = runningMeeting();
    if (meeting) {
        return {
            text: `“${meeting.name}” is running. Your task timer waits until the meeting is over.`,
            rows: [['Meeting time so far', hm(meetingSeconds(meeting))]],
            buttons: [link('Open My Tasks', '#/time-my-tasks')],
        };
    }
    if (!active) {
        const tasks = await openTasks();
        if (!tasks.length) return { text: 'No task timer is running, and you have no open tasks to start.' };
        return {
            text: 'No task timer is running right now. Want to start one?',
            rows: tasks.slice(0, 5).map((t) => [taskLabel(t), t.task_status || 'Open']),
            buttons: [...tasks.slice(0, 5).map((t) => timerButton(t, true)), link('Open My Tasks', '#/time-my-tasks')],
        };
    }
    const name = taskLabel(active, 'a task');
    const long = longRun();
    return {
        note: long ? `It has been running ${hm(long.seconds)} without a break. Pause it if you’ve stopped working.` : '',
        text: active.paused ? `“${name}” is paused.` : `You’re working on “${name}”.`,
        rows: [['Time on it today', hm(activeTaskSeconds(active, new Date()))], ...(active.project_id ? [['Project', active.project_id]] : [])],
        buttons: [timerButton(active, !!active.paused), link('Open My Tasks', '#/time-my-tasks')],
    };
}

async function due() {
    const found = detect({ now: new Date(), tasks: await openTasks() }).find((f) => f.code === 'DEADLINES');
    const buttons = [link('Open My Tasks', '#/time-my-tasks')];
    if (!found) return { text: 'Nothing is overdue or due today.', buttons };
    const { overdue, dueToday } = found;
    const parts = [overdue.length ? `${plural(overdue.length, 'task')} overdue` : '', dueToday.length ? `${plural(dueToday.length, 'task')} due today` : ''];
    return {
        text: `You have ${parts.filter(Boolean).join(' and ')}.`,
        rows: [
            ...overdue.map((t) => [t.name, t.daysLate ? `${plural(t.daysLate, 'day')} late` : 'overdue today']),
            ...dueToday.map((t) => [t.name, 'due today']),
        ].slice(0, 6),
        buttons: [{ label: 'Ask for more time', ask: 'I need more time' }, { label: 'Request a new task', ask: 'Request a new task' }, ...buttons],
    };
}

async function hours({ period }) {
    const [from, to, label] = rangeOf(period);
    const month = monthCache(new Map());
    const today = ymd();
    const rows = [];
    let attended = 0;
    for (let d = new Date(from); d <= to; d = addDays(d, 1)) {
        const records = await month(d);
        const record = records.find((r) => Number(r.day) === d.getDate());
        let seconds = Number(record?.duration || 0) * 3600;
        if (ymd(d) === today) seconds = Math.max(seconds, getTotalSecondsToday()); // the header timer's figure
        attended += seconds;
        if (period === 'today' || period === 'yesterday') {
            if (record?.checkIn) rows.push(['Check in', formatAttendanceDisplayTime(firstIn(records, record))]);
            if (record?.checkOut && !(ymd(d) === today && isCheckedIn())) rows.push(['Check out', formatAttendanceDisplayTime(record.checkOut)]);
        }
    }
    const logs = await fetchLogs(ymd(from), ymd(to));
    let tasks = logs.reduce((s, l) => s + Number(l.seconds || 0), 0);
    if (ymd(to) === today) tasks += runningSegment(activeTimer(), new Date());
    const status = period === 'today' ? (isCheckedIn() ? ' You’re checked in.' : ' You’re not checked in right now.') : '';
    return {
        text: `${label[0].toUpperCase()}${label.slice(1)}: ${hm(attended)} checked in and ${hm(tasks)} of task time.${status}`,
        rows,
        buttons: [link('My Attendance', '#/attendance-my'), link('My Timesheet', '#/time-my-timesheet')],
    };
}

/** target = { year, month } for a past month, or null/omitted for the current month so far. */
async function attendanceRows(target = null) {
    const now = new Date();
    const year = target ? target.year : now.getFullYear();
    const mon = target ? target.month : now.getMonth();
    const current = !target;
    const records = await fetchMonthlyAttendance(empId(), year, mon + 1, true);
    const shift = await fetchShiftSettings().catch(() => null);
    const mine = shift?.by_employee?.[empId()] || shift?.defaults || {};
    return records
        .filter((r) => r.day && (!current || Number(r.day) <= now.getDate()))
        .map((r) => {
            const checkIn = firstIn(records, r);
            const late = checkIn ? computeIsLateForShift(checkIn, mine.shift_start || '09:00', mine.grace_minutes || 15) : !!r.isLate;
            return { ...r, checkIn, late, date: ymd(new Date(year, mon, Number(r.day))) };
        });
}

async function late() {
    const days = (await attendanceRows()).filter((r) => r.late).sort((a, b) => Number(b.day) - Number(a.day));
    return {
        text: days.length ? `You were late on ${plural(days.length, 'day')} this month.` : 'No late entries this month.',
        rows: days.slice(0, 6).map((r) => [nice(r.date), formatAttendanceDisplayTime(r.checkIn)]),
        buttons: [link('My Attendance', '#/attendance-my')],
    };
}

async function month({ period }) {
    const target = monthTarget(period);
    const days = await attendanceRows(target.current ? null : target);
    const count = (...codes) => days.filter((r) => codes.includes(String(r.status || '').toUpperCase())).length;
    const total = days.reduce((s, r) => s + Number(r.duration || 0), 0);
    const prefix = target.current ? 'This month so far' : target.label;
    return {
        text: `${prefix}: ${plural(count('P'), 'present day')} and ${hm(total * 3600)} recorded.`,
        rows: [
            ['Present', count('P')],
            ['Half day', count('HL', 'H')],
            ['Absent', count('A')],
            ['On leave', count('CL', 'SL', 'CO')],
            ['Late entries', days.filter((r) => r.late).length],
        ],
        buttons: [link('My Attendance', '#/attendance-my')],
    };
}

async function timesheet({ period }) {
    const monday = addDays(mondayOf(new Date()), period === 'lastweek' ? -7 : 0);
    const from = ymd(monday);
    const to = ymd(addDays(monday, 6));
    const [submissions, logs] = await Promise.all([
        getJSON(`/api/time-tracker/timesheet/submissions?employee_id=${encodeURIComponent(empId())}`),
        fetchLogs(from, to),
    ]);
    const mine = (submissions.items || []).filter((e) => String(e.date).slice(0, 10) >= from && String(e.date).slice(0, 10) <= to);
    const states = mine.map((e) => String(e.status || '').toLowerCase());
    const status = !mine.length ? 'not submitted'
        : states.some((s) => s.startsWith('pending') || s === 'submitted') ? 'submitted and waiting for approval'
            : states.some((s) => s.startsWith('approv') || s === 'accepted') ? 'approved'
                : states.some((s) => s.startsWith('reject')) ? 'rejected' : 'submitted';
    const missing = [];
    for (let i = 0; i < 5; i += 1) {
        const day = ymd(addDays(monday, i));
        if (day < ymd() && !logs.some((l) => String(l.work_date).slice(0, 10) === day && Number(l.seconds) > 0)) missing.push(nice(day));
    }
    const rejected = mine.find((e) => String(e.status || '').toLowerCase().startsWith('reject'));
    const reason = status === 'rejected' ? rejected?.reject_comment || rejected?.comment : '';
    return {
        text: `${period === 'lastweek' ? 'Last' : 'This'} week’s timesheet is ${status}.`,
        rows: [
            ['Task time logged', hm(logs.reduce((s, l) => s + Number(l.seconds || 0), 0))],
            ['Days with nothing logged', missing.length ? missing.join(', ') : 'None'],
        ],
        note: reason ? `Reason given: ${reason}` : '',
        buttons: [link('Open My Timesheet', '#/time-my-timesheet')],
    };
}

async function projects() {
    const [from, to] = rangeOf('week');
    const [logs, mine, directory] = await Promise.all([
        fetchLogs(ymd(from), ymd(to)),
        getJSON(`/api/employees/${encodeURIComponent(empId())}/projects`).then((j) => j.projects || []),
        getJSON('/api/projects').then((j) => j.projects || []).catch(() => []),
    ]);
    const { total, contribution } = projectBreakdown(logs, mine, directory, activeTimer());
    if (!contribution.length) return { text: 'I couldn’t find any project assigned to you.' };
    return {
        text: `You’ve logged ${hm(total)} on projects this week.`,
        rows: contribution.map((p) => [p.name, hm(p.seconds), p.completion === null ? '' : `${p.completion}% of tasks done`]),
        buttons: [link('Open My Tasks', '#/time-my-tasks')],
    };
}

const SKILLS = {
    leave_balance: leaveBalance,
    leave_status: leaveStatus,
    holiday,
    running,
    due,
    hours,
    late,
    month,
    timesheet,
    projects,
    ...actions(openTasks),
    ...warningSkills(openTasks),
    others: async () => ({ text: 'I can only share your own information.' }),
    greet: async () => ({ text: `Hi ${firstName()}. What would you like to know?`, buttons: SUGGESTED.slice(0, 3).map((q) => ask(q)) }),
    help: async () => ({ text: 'I can answer questions about your own work. Try one of these.', buttons: SUGGESTED.map((q) => ask(q)) }),
};

export const SUGGESTED = [
    'What is my leave balance?',
    'Which task is running?',
    'How many hours this week?',
    'Is anything overdue?',
    'Is my timesheet submitted?',
    'What needs my attention?',
];

/** caps (roleCapabilities) is optional; without it, or for scope 'self', this is the L1 answer unchanged. */
export const answer = (intent, caps) => {
    const team = caps && caps.scope !== 'self' ? teamSkills(caps)[intent.name] : null;
    return (team || SKILLS[intent.name])(intent);
};
