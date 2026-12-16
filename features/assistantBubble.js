// assistantBubble.js - the "How can I help you today?" greeting bubble beside the
// chat button, shared by the L1 shell and the manager shell so the two never drift.
// Styles: .l1-bubble rules in l1Shell.css (loaded for every user); the colour
// variables come from body.l1-shell or body.mgr-shell.

const today = () => new Date().toDateString();
const onHome = () => ['', '#', '#/'].includes(window.location.hash);

/** Type a question into the existing chat and send it, as if the user had. */
export function askViaChat(question) {
    const panel = document.getElementById('ai-panel');
    if (panel && !panel.classList.contains('open')) document.getElementById('ai-fab')?.click();
    const input = document.getElementById('ai-input');
    const send = document.getElementById('ai-send');
    if (!input || !send) return;
    input.value = question;
    input.dispatchEvent(new Event('input'));
    send.click();
}

/**
 * quickAsks: [[chip label, question], ...]. storageKey: where "closed for today"
 * is remembered. Shown on the home page only, once a day until closed.
 */
export function mountAssistantBubble({ id = 'l1-bubble', storageKey, quickAsks, intro }) {
    if (document.getElementById(id)) return;
    const bubble = document.createElement('aside');
    bubble.id = id;
    bubble.className = 'l1-bubble';
    bubble.innerHTML = `
        <header>
            <span class="l1-bubble-logo"><i class="fa-solid fa-wand-magic-sparkles"></i></span>
            <strong>OfficeHub360 Agent</strong>
            <button type="button" class="l1-bubble-close" aria-label="Close"><i class="fa-solid fa-xmark"></i></button>
        </header>
        <h4>How can I help you today?</h4>
        <p></p>
        <div class="l1-bubble-chips">
            ${quickAsks.map(([label], i) => `<button type="button" data-ask="${i}"></button>`).join('')}
        </div>`;
    bubble.querySelector('p').textContent = intro;
    bubble.querySelectorAll('[data-ask]').forEach((chip, i) => { chip.textContent = quickAsks[i][0]; });
    document.body.appendChild(bubble);

    const sync = () => {
        bubble.hidden = !onHome() || localStorage.getItem(storageKey) === today();
    };
    bubble.addEventListener('click', (e) => {
        if (e.target.closest('.l1-bubble-close')) {
            localStorage.setItem(storageKey, today());
            sync();
            return;
        }
        const chip = e.target.closest('[data-ask]');
        if (chip) askViaChat(quickAsks[Number(chip.dataset.ask)][1]);
    });
    window.addEventListener('hashchange', sync);
    // step out of the way once the reader scrolls into the page
    const shell = document.querySelector('.page-shell');
    shell?.addEventListener('scroll', () => bubble.classList.toggle('l1-away', shell.scrollTop > 160), { passive: true });
    sync();
}
