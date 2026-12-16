// attendanceHours.js - adds hours to each date of the My Attendance calendar (L1 only).
// Read-only: attendance hours come from what the page already loaded, task time
// from a GET of the time tracker logs.
import { state } from '../state.js';
import { getTotalSecondsToday } from './attendanceRenderer.js';
import { activeTimer, fetchLogs } from './homeL1.js';
import { runningSegment, ymd } from './timeTrackerAgent.js';
import './attendanceHours.css';

const duration = (seconds) => {
    const mins = Math.round(seconds / 60);
    return `${Math.floor(mins / 60)}h ${String(mins % 60).padStart(2, '0')}m`;
};

/** Checked-in seconds for a day; today also counts the running check-in. */
function attendanceSeconds(day, isToday) {
    const id = String(state.user?.id || '').toUpperCase();
    const row = (state.attendanceData[id] || state.attendanceData[state.user?.id] || {})[day];
    let seconds = Math.max(0, Number(row?.duration || 0) * 3600);
    if (isToday) seconds = Math.max(seconds, getTotalSecondsToday()); // the header timer's figure
    return seconds;
}

const line = (kind, icon, title, seconds) =>
    `<span class="l1-cal-${kind}" title="${title}: ${duration(seconds)}"><i class="fa-solid ${icon}"></i>${duration(seconds)}</span>`;

function paint(grid, taskSeconds, year, month) {
    const today = ymd();
    grid.querySelectorAll('.calendar-day[data-day]').forEach((cell) => {
        const day = Number(cell.dataset.day);
        const key = ymd(new Date(year, month, day));
        const present = attendanceSeconds(day, key === today);
        const tasks = taskSeconds.get(key) || 0;
        cell.querySelector('.l1-cal-times')?.remove();
        if (present < 60 && tasks < 60) return;
        const box = document.createElement('div');
        box.className = 'l1-cal-times';
        box.innerHTML = [
            present >= 60 ? line('in', 'fa-user-clock', 'Hours logged (checked in)', present) : '',
            tasks >= 60 ? line('task', 'fa-list-check', 'Task running time', tasks) : '',
        ].join('');
        cell.appendChild(box);
    });
}

async function decorate(grid) {
    const date = state.currentAttendanceDate;
    const year = date.getFullYear();
    const month = date.getMonth();

    const key = document.createElement('div');
    key.className = 'l1-cal-key';
    key.innerHTML = `
        <span class="l1-cal-in"><i class="fa-solid fa-user-clock"></i> Hours logged (checked in)</span>
        <span class="l1-cal-task"><i class="fa-solid fa-list-check"></i> Task running time</span>`;
    grid.before(key);

    const taskSeconds = new Map();
    paint(grid, taskSeconds, year, month); // attendance hours need no request
    try {
        const logs = await fetchLogs(ymd(new Date(year, month, 1)), ymd(new Date(year, month + 1, 0)));
        logs.forEach((l) => {
            const day = String(l.work_date).slice(0, 10);
            taskSeconds.set(day, (taskSeconds.get(day) || 0) + Number(l.seconds || 0));
        });
        const active = activeTimer();
        if (active) taskSeconds.set(ymd(), (taskSeconds.get(ymd()) || 0) + runningSegment(active, new Date()));
        if (grid.isConnected) paint(grid, taskSeconds, year, month);
    } catch (err) {
        console.warn('[attendance-hours] task time unavailable:', err);
        if (grid.isConnected) key.insertAdjacentHTML('beforeend', '<span>Task time could not be loaded.</span>');
    }
}

/** Call once; decorates the calendar each time the page draws it. */
export function watchAttendanceCalendar() {
    const root = document.getElementById('app-content');
    if (!root) return;
    const check = () => {
        const grid = root.querySelector('.my-attendance-grid');
        if (!grid || grid.dataset.l1Hours) return;
        grid.dataset.l1Hours = '1';
        decorate(grid);
    };
    new MutationObserver(check).observe(root, { childList: true, subtree: true });
    check();
}
