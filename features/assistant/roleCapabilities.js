// roleCapabilities.js - what each role may ask the assistant and what it may do.
// Single source of truth. The backend endpoints keep their own checks; this only
// decides what the assistant offers, so a phrase never leaks a capability.

// The app's own Inbox shows approval queues only to managers and admins
// (isManagerOrAdmin in pages/shared.js), so team leads (L4) don't approve there.
// The assistant does the same. Set to true only if the business decides L4
// should approve their own team's requests.
export const L4_CAN_APPROVE = false;

export const L1_INTENTS = [
    'leave_balance', 'leave_status', 'holiday', 'running', 'due', 'hours', 'late', 'month',
    'timesheet', 'projects', 'check_in', 'check_out', 'apply_leave', 'apply_compoff',
    'apply_permission', 'cancel_leave', 'task_timer', 'submit_timesheet', 'submit_attendance',
    'wrap_up', 'attention', 'request_task', 'more_time', 'others', 'help', 'greet',
    'away', 'past_attendance', 'mark_task_done', 'log_hours', 'report_blocker', 'asset_fault', 'wfh_request',
];

// what is left of those for a super admin, who has no own check-in, hours, leave or tasks
const NOT_PERSONAL = ['holiday', 'projects', 'others', 'help', 'greet'];

export const TEAM_READ_INTENTS = [
    'team_pending_approvals', 'team_attendance_today', 'team_on_leave', 'team_overdue_tasks', 'employee_task_load',
];

export const APPROVAL_INTENTS = [
    'approve_leave', 'reject_leave', 'approve_permission', 'reject_permission',
    'approve_compoff', 'reject_compoff', 'approve_attendance', 'reject_attendance',
    'approve_request', 'reject_request', // no kind named: look in every queue
];

export const PHASE_INTENTS = ['set_task_phase'];
export const ADMIN_ONLY_INTENTS = ['org_headcount', 'org_pending_summary'];
export const TEAM_INTENTS = [...TEAM_READ_INTENTS, ...APPROVAL_INTENTS, ...PHASE_INTENTS];

const SELF_SUGGESTED = [
    'What is my leave balance?',
    'Which task is running?',
    'How many hours this week?',
    'Is anything overdue?',
    'Is my timesheet submitted?',
    'What needs my attention?',
];

/**
 * role: 'L1'..'L5'; access: { isAdmin, isManager } from getUserAccessContext().
 * scope: 'self' (own records), 'team' (people who report to you), 'org' (everyone).
 */
export function capabilitiesFor(role, { isAdmin = false, isManager = false } = {}) {
    // admin first: getUserAccessContext() marks L3 as manager too
    let scope = 'self';
    let canApprove = false;
    let directOnly = false;
    if (isAdmin || role === 'L3') { scope = 'org'; canApprove = true; }
    else if (isManager || role === 'L2') { scope = 'team'; canApprove = true; }
    else if (role === 'L4') { scope = 'team'; canApprove = L4_CAN_APPROVE; directOnly = true; }

    if (scope === 'self') {
        return { role, scope, directOnly, canApprove: false, intents: new Set(L1_INTENTS), suggested: SELF_SUGGESTED };
    }
    const superAdmin = role === 'L5';
    const intents = new Set([
        ...(superAdmin ? NOT_PERSONAL : L1_INTENTS), ...TEAM_READ_INTENTS, ...PHASE_INTENTS,
        ...(canApprove ? APPROVAL_INTENTS : []),
        ...(scope === 'org' ? ADMIN_ONLY_INTENTS : []),
    ]);
    const suggested = [
        canApprove ? 'What’s pending my approval?' : 'Who’s on leave this week?',
        'Who’s absent today?',
        scope === 'org' ? 'What’s overdue across the company?' : 'What’s overdue on my team?',
        ...(canApprove ? ['Who’s on leave this week?'] : []),
        ...(scope === 'org' ? ['How many people do we have?'] : []),
        ...(superAdmin ? [] : ['What is my leave balance?', 'What needs my attention?']),
    ];
    return { role, scope, directOnly, canApprove, intents, suggested };
}

/** Is a team-only or admin-only intent being asked by a role that may not use it? */
export function refusalFor(name, caps) {
    if (caps.intents.has(name)) return null;
    if (caps.role === 'L5' && L1_INTENTS.includes(name)) return 'no_personal';
    if (ADMIN_ONLY_INTENTS.includes(name)) return 'org_only';
    if (APPROVAL_INTENTS.includes(name)) return caps.scope === 'self' ? 'others' : 'cannot_approve';
    if (TEAM_INTENTS.includes(name)) return 'others';
    return 'others';
}
