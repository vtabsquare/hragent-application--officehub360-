// topNav.js - turns the existing sidebar into a top menu bar with dropdowns.
// It reuses the rendered menu elements, so links, permissions and click
// handlers stay exactly as they are. Used by l1Shell.js and managerShell.js.
import './topNav.css';
import './topNavPremium.css';
import './topNavHome.css';

// icon and one-line hint shown for each dropdown entry
const MENU_ITEMS = {
    'time-my-tasks': ['fa-list-check', 'Your assigned work'],
    'time-my-timesheet': ['fa-calendar-week', 'Weekly hours and submit'],
    'time-team-timesheet': ['fa-people-group', 'Review team hours'],
    'time-summary': ['fa-chart-pie', 'Tasks and meetings compared'],
    'time-clients': ['fa-handshake', 'Client directory'],
    'time-projects': ['fa-diagram-project', 'Projects and boards'],
    'attendance-my': ['fa-user-check', 'Your monthly record'],
    'attendance-team': ['fa-users-viewfinder', 'Team presence'],
    'attendance-holidays': ['fa-umbrella-beach', 'Company holiday list'],
    'leave-my': ['fa-plane-departure', 'Balance and history'],
    'leave-team': ['fa-user-group', 'Team time off'],
    compoff: ['fa-clock-rotate-left', 'Compensatory days'],
    permission: ['fa-hourglass-half', 'Short time off'],
    employees: ['fa-address-book', 'People directory'],
    interns: ['fa-user-graduate', 'Intern records'],
    'team-management': ['fa-sitemap', 'Reporting structure'],
    inbox: ['fa-inbox', 'Requests and updates'],
    assets: ['fa-box-open', 'Company equipment'],
    onboarding: ['fa-user-plus', 'New joiner steps'],
    settings: ['fa-gear', 'Preferences'],
    'admin-dashboard': ['fa-chart-line', 'Company overview'],
    'agent-ops': ['fa-tower-broadcast', 'Agent activity'],
};

const itemKey = (li) => li.dataset.group || li.querySelector('.nav-link')?.dataset.page || '';

function decorateLinks(list) {
    list.querySelectorAll('li li > a.nav-link:not(.nav-toggle), .l1-more .nav-submenu > li > a.nav-link:not(.nav-toggle)').forEach((link) => {
        if (link.querySelector('.l1-mi-text')) return;
        const [icon, hint] = link.getAttribute('href')?.includes('tab=faceauth')
            ? ['fa-fingerprint', 'Face sign-in control']
            : MENU_ITEMS[link.dataset.page] || ['fa-arrow-right', ''];
        const label = link.textContent.trim();
        link.innerHTML = `<span class="l1-mi-icon"><i class="fa-solid ${icon}"></i></span><span class="l1-mi-text"><b></b><small>${hint}</small></span>`;
        link.querySelector('b').textContent = label;
    });
}

/**
 * Keeps `primary` on the bar (in that order) and moves everything else under "More".
 * Returns the menu list, or null if it is missing or already built.
 */
function buildMenu(sidebar, { primary, labels }) {
    const list = sidebar.querySelector('.sidebar-nav');
    if (!list || list.querySelector('.l1-more')) return null;

    const title = sidebar.querySelector('.sidebar-title');
    if (title && !title.classList.contains('oa-wordmark')) {
        title.classList.add('oa-wordmark');
        title.innerHTML = '<span class="oa-wm-dark">Office</span><span class="oa-wm-accent">Agent</span><span class="oa-wm-dark">360</span>';
    }

    const byKey = new Map();
    const extras = [];
    [...list.children].forEach((li) => {
        if (li.querySelector('.nav-section-title')) { li.remove(); return; }
        const key = itemKey(li);
        if (labels[key]) {
            const label = li.querySelector('.nav-toggle-label span');
            if (label) label.textContent = labels[key];
        }
        if (primary.includes(key)) byKey.set(key, li);
        else extras.push(li);
    });
    primary.forEach((key) => { if (byKey.has(key)) list.appendChild(byKey.get(key)); });

    if (extras.length) {
        const more = document.createElement('li');
        more.className = 'nav-group l1-more';
        more.innerHTML = `
            <a href="#" class="nav-link nav-toggle">
                <span class="nav-toggle-label"><i class="fa-solid fa-ellipsis"></i><span>More</span></span>
                <i class="fa-solid fa-chevron-down"></i>
            </a>
            <ul class="nav-submenu"></ul>`;
        extras.forEach((li) => more.querySelector('.nav-submenu').appendChild(li));
        list.appendChild(more);
    }
    decorateLinks(list);
    return list;
}

const closeMenus = (except) => {
    document.querySelectorAll('#sidebar .nav-group.l1-open').forEach((g) => {
        if (g !== except) g.classList.remove('l1-open');
    });
};

// Dropdowns use their own class: the router adds "open" to the active group,
// which would otherwise leave a dropdown hanging open after every navigation.
function bindMenu(sidebar, onToggle) {
    sidebar.addEventListener('click', (e) => {
        const link = e.target.closest('.nav-link');
        if (!link) return;
        if (!link.classList.contains('nav-toggle')) { closeMenus(); return; }
        const group = link.closest('.nav-group');
        // a group marked l1-direct has a single entry: go straight to it
        if (group.classList.contains('l1-direct')) {
            e.preventDefault();
            closeMenus();
            window.location.hash = group.querySelector('.nav-submenu .nav-link').getAttribute('href');
            return;
        }
        if (onToggle?.(group)) {
            e.preventDefault();
            closeMenus();
            return;
        }
        closeMenus(group);
        group.classList.toggle('l1-open');
    });
    document.addEventListener('click', (e) => { if (!e.target.closest('#sidebar')) closeMenus(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenus(); });
    window.addEventListener('hashchange', () => closeMenus());
}

// The menu must stop where the header actions begin.
function trackHeaderWidth(header) {
    const apply = () => document.body.style.setProperty('--l1-actions-w', `${header.offsetWidth}px`);
    apply();
    if (window.ResizeObserver) new ResizeObserver(apply).observe(header);
}

// The app collapses the sidebar to icons on desktop; a top bar must never collapse.
function keepExpanded() {
    const app = document.getElementById('app-container');
    if (!app) return;
    const undo = () => { if (app.classList.contains('sidebar-hidden')) app.classList.remove('sidebar-hidden'); };
    undo();
    new MutationObserver(undo).observe(app, { attributes: true, attributeFilter: ['class'] });
}

/** Returns the menu list so the caller can adjust it, or null if nothing was done. */
export function mountTopNav({ primary, labels = {}, onToggle }) {
    const sidebar = document.getElementById('sidebar');
    const header = document.getElementById('header');
    if (!sidebar || !header) return null;

    document.body.classList.add('top-nav');
    const list = buildMenu(sidebar, { primary, labels });
    if (!list) return null;
    bindMenu(sidebar, onToggle);
    keepExpanded();
    trackHeaderWidth(header);
    return list;
}
