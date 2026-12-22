// Run with: node --test features/taskTimer.test.mjs   (no installation needed)
import test from 'node:test';
import assert from 'node:assert/strict';

const store = new Map();
const storage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.localStorage = storage;
globalThis.sessionStorage = { setItem() {}, getItem: () => null };
globalThis.window = Object.assign(new EventTarget(), { location: { hash: '' } });
console.log = console.warn = console.error = () => {};
let calls = [], answers = {}, clock = new Date(2026, 11, 22, 11, 0, 0).getTime();
Date.now = () => clock;
globalThis.fetch = async (url, init = {}) => {
    const path = url.replace('/api', '');
    calls.push({ path, body: init.body ? JSON.parse(init.body) : null });
    const a = answers[path] ?? { success: true };
    return { ok: (a.status || 200) < 400, status: a.status || 200, json: async () => a };
};
const { createTaskTimer, pauseLocalTimer } = await import('./taskTimer.js');

const A = { guid: 'ga', task_id: 'T1', task_name: 'One', project_id: 'P1' };
const B = { guid: 'gb', task_id: 'T2', task_name: 'Two', project_id: 'P1' };
const fresh = (extra = {}) => { store.clear(); calls = []; answers = {}; return createTaskTimer({ API: '/api', empId: 'EMP001', getTasks: () => [A, B], ...extra }); };
const paths = () => calls.map((c) => c.path);
const later = (seconds) => { clock += seconds * 1000; };
const today = createTaskTimer({ API: '', empId: '' }).todayStr();

test('start, pause and resume: each stretch is logged once', async () => {
    let status = '', drawn = 0;
    const t = fresh({ updateTaskStatus: async (_, s) => { status = s; }, onChange: () => { drawn += 1; } });
    await t.toggleTimer(A);
    assert.deepEqual(paths(), ['/time-entries/start']);
    assert.equal(status, 'In Progress');
    later(90); await t.toggleTimer(A);
    assert.deepEqual(paths().slice(1), ['/time-tracker/task-log', '/time-entries/stop']);
    assert.equal(calls[1].body.seconds, 90);
    assert.equal(t.getActive().paused, true);
    assert.equal(t.getPersistedSecs('ga'), 90);
    later(600); await t.toggleTimer(A); later(30); await t.toggleTimer(A);
    assert.equal(calls.filter((c) => c.path.endsWith('task-log')).at(-1).body.seconds, 30);
    assert.equal(t.getPersistedSecs('ga'), 120);
    assert.equal(drawn, 4);
});

test('starting another task stops and logs the first', async () => {
    const t = fresh();
    await t.toggleTimer(A); later(60); await t.toggleTimer(B);
    assert.deepEqual(paths(), ['/time-entries/start', '/time-tracker/task-log', '/time-entries/stop', '/time-entries/start']);
    assert.equal(calls[1].body.task_guid, 'ga');
    assert.equal(t.getActive().task_guid, 'gb');
});

test('stop clears the timer, but keeps it when the time could not be saved', async () => {
    const t = fresh();
    await t.toggleTimer(A); later(45); await t.stopLocalTimer(A);
    assert.equal(t.getActive(), null);
    assert.equal(t.getPersistedSecs('ga'), 45);
    await t.toggleTimer(A);
    answers['/time-tracker/task-log'] = { success: false, status: 500 };
    answers['/time-entries/log'] = { success: false, status: 500 };
    later(5); await t.stopLocalTimer(A);
    assert.equal(t.getActive().task_guid, 'ga');
});

test('a reload keeps the timer; the server decides whether it still runs', async () => {
    const t = fresh();
    await t.toggleTimer(A);
    const again = createTaskTimer({ API: '/api', empId: 'EMP001', getTasks: () => [A, B] });
    answers['/time-entries/active/EMP001'] = { success: true, active_timer: { task_guid: 'ga', start: new Date(clock).toISOString() } };
    await again.syncActiveTimerFromBackend();
    assert.equal(again.getActive().task_guid, 'ga');
    answers['/time-entries/active/EMP001'] = { success: true, active_timer: null };
    let told = 0;
    window.addEventListener('taskTimerStopped', () => { told += 1; }, { once: true });
    await again.syncActiveTimerFromBackend();
    assert.equal(again.getActive(), null);
    assert.equal(told, 1);
});

test('a timer running on the server is picked up here', async () => {
    const t = fresh();
    answers['/time-entries/active/EMP001'] = { success: true, active_timer: { task_guid: 'gb', start: new Date(clock - 60000).toISOString() } };
    await t.syncActiveTimerFromBackend();
    assert.equal(t.getActive().task_name, 'Two');
});

test('a timer left from an earlier day is closed at the end of that day', async () => {
    const t = fresh();
    const started = new Date(2026, 11, 21, 23, 0, 0).getTime();
    t.setActive({ task_guid: 'ga', task_id: 'T1', task_name: 'One', project_id: 'P1', started_at: started, accumulated: 0, paused: false, session_date: '2026-12-21' });
    await t.normalizeActiveTimer();
    assert.equal(calls[0].body.seconds, 3599);
    assert.equal(t.getActive(), null);
});

test('a meeting pauses the task without sending its time again, and resume carries on', async () => {
    const t = fresh({ pausedElsewhere: async () => { pauseLocalTimer('EMP001', null, clock - 10000); return true; } });
    await t.toggleTimer(A); later(70);
    answers['/time-entries/active/EMP001'] = { success: true, active_timer: null };
    await t.syncActiveTimerFromBackend();
    assert.equal(t.getActive().paused, true);
    assert.equal(t.getActive().accumulated, 60);
    assert.equal(store.get(`tt_accum_EMP001_ga_${today}`), '60');
    assert.ok(!paths().includes('/time-tracker/task-log'));
    assert.equal(pauseLocalTimer('EMP001'), null); // a second look changes nothing
    await t.toggleTimer(A);
    assert.equal(t.getActive().paused, false);
    assert.equal(t.getActive().accumulated, 60);
});
