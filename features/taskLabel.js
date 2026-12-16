// taskLabel.js - how a task is named everywhere: "TASK042 Payroll export". A task without a number shows its name only.
export function taskLabel(t, fallback = 'this task') {
    const id = String(t?.task_id || t?.taskId || '').trim();
    const name = String(t?.task_name || t?.name || '').trim();
    if (!name || name === id) return id || fallback;
    return id && !name.startsWith(`${id} `) ? `${id} ${name}` : name;
}

export const lateWords = (days) => (days > 0 ? `${days} day${days === 1 ? '' : 's'} overdue` : 'overdue since earlier today');
