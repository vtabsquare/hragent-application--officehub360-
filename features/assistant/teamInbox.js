// teamInbox.js - the Supervisor's inbox check, extended for approvers: when a new
// request from the team appears in any of the four queues, pop a toast with a
// button that opens the assistant on "What's pending my approval?".
// Reads only. What was already seen is remembered in this browser (localStorage).
import { showToast } from '../supervisorUI.js';
import { askAssistant } from './assistant.js';
import { KINDS, loadRoster, myId, pendingFor, plural } from './team.js';

const key = () => `mgr_seen_pending_${myId()}`;
const load = () => { try { return JSON.parse(localStorage.getItem(key()) || 'null'); } catch { return null; } };
const save = (ids) => { try { localStorage.setItem(key(), JSON.stringify(ids)); } catch { /* private mode */ } };
const review = () => { if (!askAssistant('What’s pending my approval?')) window.location.hash = '#/inbox'; };

/** Returns the function supervisorCompanion's checkInbox() calls after its own check. */
export function teamInbox(caps) {
    return async () => {
        const roster = await loadRoster(caps);
        if (caps.scope === 'team' && !roster.size) return;
        const { items, failed } = await pendingFor(caps, roster);
        const ids = items.map((i) => `${i.kind}:${i.id}`);
        const seen = load();
        // first run only records a baseline; a queue that couldn't be read keeps its old ids
        const kept = (seen || []).filter((id) => failed.includes(id.split(':')[0]));
        save([...new Set([...ids, ...kept])]);
        if (!seen) return;
        const fresh = items.filter((i) => !seen.includes(`${i.kind}:${i.id}`));
        if (!fresh.length) return;
        const count = (k) => fresh.filter((i) => i.kind === k).length;
        const one = fresh.length === 1 ? fresh[0] : null;
        showToast({
            tone: 'info',
            icon: 'fa-user-check',
            kicker: 'Inbox · Supervisor',
            title: one ? `New ${KINDS[one.kind].noun} from ${one.name} needs your approval` : `${plural(fresh.length, 'new request')} need your approval`,
            message: one ? one.what : Object.keys(KINDS).filter(count).map((k) => plural(count(k), KINDS[k].noun)).join(' · '),
            facts: one ? [] : Object.keys(KINDS).filter(count).map((k) => ({ label: KINDS[k].label, value: count(k) })),
            topic: one ? `a request from ${one.name}` : 'requests waiting for you',
            lead: 'Want to review it now?',
            action: 'Review',
            onAction: review,
            duration: 30000,
            key: `team-pending-${ids.length}-${fresh.map((i) => i.id).join('|')}`,
        });
    };
}

export const teamDockItems = () => [{
    icon: 'fa-user-check', title: 'Team approvals', subtitle: 'What’s pending my approval?', run: review,
}];
