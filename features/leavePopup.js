// leavePopup.js - one popup for Apply Leave, Comp Off and Permission (L1 only).
// It opens the app's own forms, so the fields, checks and submit handlers are
// exactly the existing ones. This file only adds the switcher on top.
import { closeModal } from '../components/modal.js';
import { showApplyLeaveModal } from '../pages/leaveTracker.js';
import { showRequestCompOffModal } from '../pages/comp_off.js';
import { showRequestPermissionModal } from '../pages/permission.js';
import './leavePopup.css';

const TABS = {
    leave: { page: 'leave-my', label: 'Apply Leave', icon: 'fa-plane-departure', link: 'View my leaves', open: () => showApplyLeaveModal() },
    compoff: { page: 'compoff', label: 'Comp Off', icon: 'fa-clock-rotate-left', link: 'View my comp off requests', open: () => showRequestCompOffModal() },
    permission: { page: 'permission', label: 'Permission', icon: 'fa-hourglass-half', link: 'View my permission requests', open: () => showRequestPermissionModal() },
};

// only offer what the user's menu already allows
const allowedTabs = () => Object.keys(TABS).filter((key) => document.querySelector(`#sidebar .nav-link[data-page="${TABS[key].page}"]`));

let switching = false;

/** Once the existing handler closes the form after a successful submit, show that list. */
function followSubmit(overlay, tab) {
    const container = document.getElementById('modal-container');
    let submitted = false;
    overlay.querySelector('#modal-form')?.addEventListener('submit', () => { submitted = true; });
    overlay.addEventListener('click', (e) => {
        if (e.target === overlay || e.target.closest('.modal-close-btn')) submitted = false;
    }, true);
    const observer = new MutationObserver(() => {
        if (overlay.isConnected) return;
        observer.disconnect();
        if (submitted) window.location.hash = `#/${TABS[tab].page}`;
    });
    observer.observe(container, { childList: true });
}

function addSwitcher(tab, tabs) {
    const overlay = document.getElementById('modal-overlay');
    const header = overlay?.querySelector('.modal-header');
    if (!header) return;
    overlay.classList.add('l1-leave-popup');

    const bar = document.createElement('div');
    bar.className = 'l1-tabs';
    bar.innerHTML = `
        <div role="tablist">
            ${tabs.map((key) => `<button type="button" role="tab" data-tab="${key}" aria-selected="${key === tab}"><i class="fa-solid ${TABS[key].icon}"></i> ${TABS[key].label}</button>`).join('')}
        </div>
        <a href="#/${TABS[tab].page}">${TABS[tab].link} <i class="fa-solid fa-arrow-right"></i></a>`;
    header.after(bar);

    bar.addEventListener('click', (e) => {
        if (e.target.closest('a')) { closeModal(); return; }
        const button = e.target.closest('[data-tab]');
        if (!button || button.dataset.tab === tab) return;
        button.classList.add('loading');
        openLeavePopup(button.dataset.tab);
    });
    followSubmit(overlay, tab);
}

export async function openLeavePopup(tab) {
    if (switching) return;
    const tabs = allowedTabs();
    if (!tabs.length) return;
    const target = tabs.includes(tab) ? tab : tabs[0];
    const before = document.getElementById('modal-overlay');
    switching = true;
    let dismissed = false;
    before?.addEventListener('click', (e) => {
        if (e.target === before || e.target.closest('.modal-close-btn')) dismissed = true;
    }, true);
    try {
        // the permission form loads shift settings first, so this can take a moment
        await TABS[target].open();
        // closed while the next form was loading: keep it closed
        if (dismissed) closeModal();
        else addSwitcher(target, tabs);
    } finally {
        switching = false;
    }
}
