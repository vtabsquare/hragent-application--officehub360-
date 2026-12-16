// managerShell.js - assistant layer for team leads (L4), managers (L2) and admins (L3).
// Sibling of l1Shell.js: uses the shared top menu bar (topNav.js), starts the
// role-aware assistant, adds the greeting bubble, and (for approvers) the "new
// request needs your approval" toast. Page content is left as it is.
import { getUserAccessContext, isSuperAdminUser } from '../utils/accessControl.js';
import { initAssistant } from './assistant/assistant.js';
import { mountAssistantBubble } from './assistantBubble.js';
import { extendSupervisor } from './supervisorCompanion.js';
import { teamDockItems, teamInbox } from './assistant/teamInbox.js';
import { mountTopNav } from './topNav.js';
import { openLeavePopup } from './leavePopup.js';
import './managerShell.css';

export const isManagerRoleUser = () => {
    const { role, isAdmin, isManager } = getUserAccessContext();
    return role === 'L4' || isManager || isAdmin;
};

const PRIMARY = ['home', 'time-tracker', 'attendance-tracker', 'leave-tracker', 'employee-module'];
const LABELS = { 'attendance-tracker': 'Attendance', 'leave-tracker': 'Leaves', 'employee-module': 'People' };
const ADMIN_PAGES = ['admin-dashboard', 'agent-ops'];
// below this width there is no room for People on the bar
const NARROW = '(max-width: 1200px)';

const heading = (text) => {
    const li = document.createElement('li');
    li.className = 'l1-heading';
    li.textContent = text;
    return li;
};

// Inbox is used often, so it becomes a header icon that mirrors the bell's count.
function moveInboxToHeader(list) {
    const item = list.querySelector('.nav-link[data-page="inbox"]')?.closest('li');
    const bell = document.getElementById('notification-bell');
    if (!item || !bell) return;
    item.remove();

    const inbox = document.createElement('a');
    inbox.href = '#/inbox';
    inbox.className = 'notification-bell tn-inbox';
    inbox.title = 'Inbox';
    inbox.setAttribute('aria-label', 'Inbox');
    inbox.innerHTML = '<i class="fa-solid fa-inbox"></i><span class="notification-badge" style="display:none"></span>';
    bell.before(inbox);

    const source = document.getElementById('notification-badge');
    const count = inbox.querySelector('.notification-badge');
    if (!source) return;
    const sync = () => { count.textContent = source.textContent; count.style.display = source.style.display; };
    sync();
    new MutationObserver(sync).observe(source, { attributes: true, childList: true, characterData: true, subtree: true });
}

function arrangeMenu(list) {
    moveInboxToHeader(list);

    const people = list.querySelector(':scope > li[data-group="employee-module"]');
    const onboarding = list.querySelector('.nav-link[data-page="onboarding"]')?.closest('li');
    if (people && onboarding) people.querySelector('.nav-submenu').appendChild(onboarding);

    list.querySelectorAll(':scope > li.nav-group:not(.l1-more)').forEach((group) => {
        const links = group.querySelectorAll('.nav-submenu .nav-link');
        if (!links.length) group.remove();
        else if (links.length === 1) group.classList.add('l1-direct');
    });

    const more = list.querySelector('.l1-more');
    const menu = more?.querySelector(':scope > .nav-submenu');
    if (!menu) return;

    const items = [...menu.children];
    const admin = items.filter((li) => ADMIN_PAGES.includes(li.querySelector('.nav-link')?.dataset.page));
    const general = items.filter((li) => !admin.includes(li));
    if (admin.length && general.length) menu.append(heading('Admin'), ...admin, heading('General'), ...general);

    if (!people?.isConnected) return;
    const narrow = window.matchMedia(NARROW);
    const place = () => {
        people.classList.remove('l1-open');
        if (narrow.matches) menu.prepend(people);
        else list.insertBefore(people, more);
    };
    place();
    narrow.addEventListener('change', place);
}

/** Call once, after the header has been rendered. No-ops for L1 accounts. */
export function applyManagerShell() {
    if (!isManagerRoleUser()) return false;
    const { role, isAdmin, isManager } = getUserAccessContext();
    document.body.classList.add('mgr-shell');
    const list = mountTopNav({ primary: PRIMARY, labels: LABELS });
    if (list) arrangeMenu(list);
    // the Apply button on the Home leave card
    document.addEventListener('click', (e) => {
        const apply = e.target.closest('[data-l1-leave]');
        if (apply) openLeavePopup(apply.dataset.l1Leave);
    });
    const caps = initAssistant(role, { isAdmin, isManager });

    mountAssistantBubble({
        id: 'mgr-bubble',
        storageKey: 'mgr_bubble_closed',
        quickAsks: [
            caps.canApprove ? ['Pending approvals', 'What’s pending my approval?'] : ['On leave', 'Who’s on leave this week?'],
            ['Absent today', 'Who’s absent today?'],
            ['Overdue tasks', caps.scope === 'org' ? 'What’s overdue across the company?' : 'What’s overdue on my team?'],
        ],
        intro: isSuperAdminUser() ? 'Ask about approvals, attendance, leave and tasks across the company.' : caps.scope === 'org'
            ? 'Ask about approvals, attendance, leave and tasks across the company, or about your own work.'
            : 'Ask about your team’s approvals, attendance, leave and tasks, or about your own work.',
    });

    if (caps.canApprove) extendSupervisor({ inbox: teamInbox(caps), dockItems: teamDockItems });
    return true;
}
