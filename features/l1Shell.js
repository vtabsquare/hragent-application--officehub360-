// l1Shell.js - UI-only skin for L1 (User) accounts.
// Uses the shared top menu bar (topNav.js) and adds the L1 shortcuts, page
// styling and assistant greeting bubble.
import { getUserAccessContext } from '../utils/accessControl.js';
import { openLeavePopup } from './leavePopup.js';
import { watchAttendanceCalendar } from './attendanceHours.js';
import { initL1Assistant } from './assistant/assistant.js';
import { mountAssistantBubble } from './assistantBubble.js';
import { mountTopNav } from './topNav.js';
import './l1Shell.css';

export const isL1User = () => {
    const { role, isAdmin, isManager } = getUserAccessContext();
    return role === 'L1' && !isAdmin && !isManager;
};

// Menu entries that stay directly on the bar; everything else goes under "More".
const PRIMARY = ['home', 'time-tracker', 'attendance-tracker', 'leave-tracker'];
const SHORT_LABELS = { 'attendance-tracker': 'Attendance', 'leave-tracker': 'Leaves & Permissions' };
const BUBBLE_KEY = 'l1_bubble_closed';
const QUICK_ASKS = [
    ['Check my hours', 'Show my attendance summary'],
    ['Apply leave', 'Request a leave'],
    ['Project status', 'Show my project status'],
];

// Attendance goes straight to My Attendance (Holidays leaves the menu) and
// Leave opens a popup. The original links stay in place, hidden, so
// permissions and the active highlight keep working.
function simplifyGroups(list) {
    list.querySelector('.nav-link[data-page="attendance-holidays"]')?.closest('li').remove();

    const attendance = list.querySelector('.nav-group[data-group="attendance-tracker"], .nav-link[data-page="attendance-my"]')?.closest('.nav-group');
    const links = attendance?.querySelectorAll('.nav-submenu .nav-link');
    if (links?.length === 1 && links[0].dataset.page === 'attendance-my') attendance.classList.add('l1-direct');

    list.querySelector('.nav-link[data-page="leave-my"]')?.closest('.nav-group')?.classList.add('l1-popup');
}

function addBubble() {
    mountAssistantBubble({
        id: 'l1-bubble',
        storageKey: BUBBLE_KEY,
        quickAsks: QUICK_ASKS,
        intro: 'Ask about leaves, attendance, timesheets, tasks, projects, or anything in OfficeHub360.',
    });
}

// Leave opens a popup instead of a dropdown.
const openLeaveShortcut = (group) => {
    if (!group.classList.contains('l1-popup')) return false;
    openLeavePopup('leave');
    return true;
};

/** Call once, after the sidebar and header have been rendered. */
export function applyL1Shell() {
    if (!isL1User()) return false;
    const list = mountTopNav({ primary: PRIMARY, labels: SHORT_LABELS, onToggle: openLeaveShortcut });
    if (!list) return false;

    document.body.classList.add('l1-shell');
    simplifyGroups(list);
    document.addEventListener('click', (e) => {
        const apply = e.target.closest('[data-l1-leave]');
        if (apply) openLeavePopup(apply.dataset.l1Leave);
    });
    addBubble();
    watchAttendanceCalendar();
    initL1Assistant();
    return true;
}
