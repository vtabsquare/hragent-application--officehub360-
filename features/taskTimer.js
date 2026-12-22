// taskTimer.js - one person's task timer: start, pause, resume, stop, and keeping the browser and the server in step
// (22 plan, step 3). Moved out of My Tasks unchanged, so other pages can use it. It draws nothing: the page passes in
// what it needs and is told when something changed.

/** Marks the running task as paused in this browser after the SERVER stopped it and saved its time (a meeting started).
 *  Nothing is sent, so the minutes are not counted twice; the play button then offers Resume. */
export function pauseLocalTimer(employeeId, taskGuid = null, now = Date.now()) {
    const key = `tt_active_${employeeId}`;
    try {
        const cur = JSON.parse(localStorage.getItem(key) || 'null');
        if (!cur || cur.paused || !cur.started_at || (taskGuid && cur.task_guid !== taskGuid)) return null;
        const total = (cur.accumulated || 0) + Math.max(0, Math.floor((now - Number(cur.started_at)) / 1000));
        const paused = { ...cur, accumulated: total, paused: true, started_at: null };
        localStorage.setItem(key, JSON.stringify(paused));
        localStorage.setItem(`tt_accum_${String(employeeId || '').toUpperCase()}_${cur.task_guid}_${cur.session_date}`, String(total));
        return paused;
    } catch {
        return null;
    }
}

export function createTaskTimer({ API, empId, getTasks = () => [], updateTaskStatus = async () => {}, onLogged = async () => {}, onChange = () => {},
    pausedElsewhere = async () => false }) {
    const ACTIVE_KEY = (id) => `tt_active_${id}`;
    const todayStr = () => { const t = new Date(); return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`; };
    const PER_TASK_KEY = (emp, guid, date) => `tt_accum_${String(emp || '').toUpperCase()}_${guid}_${date}`;
    const getActive = () => { try { return JSON.parse(localStorage.getItem(ACTIVE_KEY(empId)) || 'null'); } catch { return null; } };
    const setActive = (obj) => { try { localStorage.setItem(ACTIVE_KEY(empId), JSON.stringify(obj)); } catch { } };
    const clearActive = () => { try { localStorage.removeItem(ACTIVE_KEY(empId)); } catch { } };

    const getPersistedSecs = (guid) => { try { return Number(localStorage.getItem(PER_TASK_KEY(empId, guid, todayStr())) || '0') || 0; } catch { return 0; } };
    const setPersistedSecs = (guid, secs) => { try { localStorage.setItem(PER_TASK_KEY(empId, guid, todayStr()), String(Math.max(0, secs | 0))); } catch { } };

    const postTimesheetLog = async ({ seconds, task, started_at = null, ended_at = null }) => {
        const safeSeconds = Math.max(0, Number(seconds || 0) | 0);
        if (safeSeconds <= 0) return true;
        console.log('[MY_TASKS] postTimesheetLog called with:', { seconds, task, started_at, ended_at });
        const body = {
            employee_id: empId,
            project_id: task.project_id,
            task_guid: task.guid,
            task_id: task.task_id,
            task_name: task.task_name,
            seconds: safeSeconds,
            work_date: todayStr(), // legacy fallback
            description: '',
            session_start_ms: started_at || null,
            session_end_ms: ended_at || Date.now(),
            tz_offset_minutes: new Date().getTimezoneOffset()
        };
        const logEndpoints = [`${API}/time-tracker/task-log`, `${API}/time-entries/log`];
        console.log('[MY_TASKS] Request body:', body);
        let lastError = '';
        for (const endpoint of logEndpoints) {
            try {
                console.log('[MY_TASKS] Posting to:', endpoint);
                const res = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
                console.log('[MY_TASKS] Response status:', res.status);
                const result = await res.json().catch(() => ({ success: false }));
                console.log('[MY_TASKS] Response data:', result);

                if (res.ok && result.success !== false) {
                    try { sessionStorage.setItem('tt_last_log', JSON.stringify(body)); } catch { }
                    try { await onLogged(); } catch { }
                    return true;
                }

                lastError = result.error || String(res.status || 'Request failed');
                if (res.status === 404) continue;
            } catch (err) {
                lastError = String(err?.message || err || 'Network error');
                console.error('[MY_TASKS] Timesheet upsert network error:', err);
            }
        }
        console.error('[MY_TASKS] Timesheet upsert failed:', lastError || 'No supported endpoint succeeded');
        return false;
    };

    const activeDateKey = (active) => {
        if (!active) return '';
        if (active.session_date) return String(active.session_date);
        const started = Number(active.started_at || 0);
        if (!started) return '';
        const dt = new Date(started);
        if (Number.isNaN(dt.getTime())) return '';
        return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
    };

    const syncActiveTimerFromBackend = async () => {
        try {
            const res = await fetch(`${API}/time-entries/active/${empId}`);
            const result = await res.json().catch(() => ({ success: false }));
            
            const localActive = getActive();

            if (!result.success || !result.active_timer) {
                if (localActive && !localActive.paused) {
                    if (await pausedElsewhere()) return; // a meeting paused it: keep it, so it can be resumed
                    // Backend is source of truth: if it has no active timer, always stop the local one.
                    // Do NOT rely on isCheckedIn() — its cache is stale right after auto-checkout.
                    console.warn('[MY_TASKS] Backend has no active timer but local is running. Force stopping...');
                    clearActive();
                    window.dispatchEvent(new CustomEvent('taskTimerStopped', { detail: { reason: 'backend_sync' } }));
                }
                return;
            }

            const backendTimer = result.active_timer;
            
            // If backend has an active timer but local doesn't match, sync it
            if (backendTimer && backendTimer.task_guid) {
                const backendTaskGuid = backendTimer.task_guid;
                const startTime = new Date(backendTimer.start).getTime();
                
                // Check if local timer matches backend
                if (!localActive || localActive.task_guid !== backendTaskGuid) {
                    // Find the task in our tasks list to get full details
                    const matchingTask = getTasks().find(t => t.guid === backendTaskGuid);
                    
                    if (matchingTask) {
                        console.log('[MY_TASKS] Syncing active timer from backend:', backendTimer);
                        const now = Date.now();
                        const elapsed = Math.floor((now - startTime) / 1000);
                        
                        setActive({
                            task_guid: backendTaskGuid,
                            task_id: matchingTask.task_id,
                            task_name: matchingTask.task_name,
                            project_id: matchingTask.project_id,
                            started_at: startTime,
                            accumulated: Math.max(0, elapsed),
                            paused: false,
                            session_date: todayStr()
                        });
                    }
                }
            } else if (!backendTimer && localActive && !localActive.paused) {
                // Backend has no active timer but local does (not paused) - clear local
                console.log('[MY_TASKS] Clearing local timer - not found on backend');
                clearActive();
            }
        } catch (err) {
            console.warn('[MY_TASKS] Failed to sync active timer from backend:', err);
        }
    };

    const normalizeActiveTimer = async () => {
        const active = getActive();
        if (!active || !active.task_guid) return;
        const today = todayStr();
        const activeDay = activeDateKey(active);
        if (!activeDay || activeDay === today) return;

        // Stale paused timers should never carry over days.
        if (active.paused) {
            clearActive();
            return;
        }

        const startedAt = Number(active.started_at || 0);
        if (!startedAt) {
            clearActive();
            return;
        }

        const startDt = new Date(startedAt);
        if (Number.isNaN(startDt.getTime())) {
            clearActive();
            return;
        }

        // Close stale running session at end of its original local day.
        const endOfStartDay = new Date(startDt);
        endOfStartDay.setHours(23, 59, 59, 999);
        const endedAt = Math.max(startedAt, endOfStartDay.getTime());
        const elapsed = Math.max(1, Math.floor((endedAt - startedAt) / 1000));
        const task = {
            guid: active.task_guid,
            task_id: active.task_id,
            task_name: active.task_name,
            project_id: active.project_id,
        };

        try {
            await postTimesheetLog({
                seconds: elapsed,
                task,
                started_at: startedAt,
                ended_at: endedAt,
            });
        } catch (err) {
            console.warn('[MY_TASKS] Failed stale timer auto-log:', err);
        }

        try {
            await stopTaskTimer(task);
        } catch { }

        clearActive();
    };

    const startTaskTimer = async (task) => {
        try {
            const res = await fetch(`${API}/time-entries/start`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    task_guid: task.guid,
                    user_id: empId
                })
            });
            const result = await res.json().catch(() => ({ success: false }));
            if (result.success) {
                console.log('[MY_TASKS] Task timer started on backend:', result);
                return true;
            } else {
                console.error('[MY_TASKS] Failed to start task timer:', result.error);
                return false;
            }
        } catch (err) {
            console.error('[MY_TASKS] Error starting task timer:', err);
            return false;
        }
    };

    const stopTaskTimer = async (task) => {
        try {
            const res = await fetch(`${API}/time-entries/stop`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    task_guid: task.guid,
                    user_id: empId
                })
            });
            const result = await res.json().catch(() => ({ success: false }));
            if (result.success) {
                console.log('[MY_TASKS] Task timer stopped on backend:', result);
                return true;
            } else {
                console.error('[MY_TASKS] Failed to stop task timer:', result.error);
                return false;
            }
        } catch (err) {
            console.error('[MY_TASKS] Error stopping task timer:', err);
            return false;
        }
    };

    const toggleTimer = async (t) => {
        const cur = getActive();
        // If timer is running for this task, pause it
        if (cur && cur.task_guid === t.guid && !cur.paused) {
            const elapsed = Math.floor((Date.now() - Number(cur.started_at)) / 1000);
            const totalAccumulated = (cur.accumulated || 0) + elapsed;
            setActive({ ...cur, accumulated: totalAccumulated, paused: true, started_at: null });
            setPersistedSecs(t.guid, totalAccumulated);
            await postTimesheetLog({ seconds: elapsed, task: t, started_at: cur.started_at, ended_at: Date.now() });
            await stopTaskTimer(t);
            onChange();
            return;
        }

        // If another task is running, stop it first
        if (cur && cur.task_guid && cur.task_guid !== t.guid && !cur.paused) {
            // Auto-pause current and upsert
            const elapsed = Math.floor((Date.now() - Number(cur.started_at)) / 1000);
            const totalAccumulated = (cur.accumulated || 0) + elapsed;
            // Persist for the old task
            setPersistedSecs(cur.task_guid, totalAccumulated);
            await postTimesheetLog({
                seconds: elapsed,
                task: { guid: cur.task_guid, task_id: cur.task_id, task_name: cur.task_name, project_id: cur.project_id },
                started_at: cur.started_at,
                ended_at: Date.now()
            });
            await stopTaskTimer({ guid: cur.task_guid });
            // Clear active
            clearActive();
        }
        // Start or resume this task
        if (cur && cur.task_guid === t.guid && cur.paused) {
            // Resume from paused state
            const now = Date.now();
            setActive({ ...cur, started_at: now, paused: false, session_date: todayStr() });
            await startTaskTimer(t);
        } else {
            // Start fresh
            // Seed with persisted seconds for today so it continues from stored value
            const persisted = getPersistedSecs(t.guid);
            const now = Date.now();
            setActive({ task_guid: t.guid, task_id: t.task_id, task_name: t.task_name, project_id: t.project_id, started_at: now, accumulated: persisted, paused: false, session_date: todayStr() });
            await startTaskTimer(t);
        }
        await updateTaskStatus(t, 'In Progress');
        onChange();
    };

    const stopLocalTimer = async (t) => {
        const cur = getActive();
        if (!cur || cur.task_guid !== t.guid) return;

        // Calculate total seconds (accumulated + current session if running)
        let segmentSeconds = 0;
        let segmentStartedAt = null;
        if (!cur.paused && cur.started_at) {
            segmentStartedAt = cur.started_at;
            segmentSeconds = Math.floor((Date.now() - Number(cur.started_at)) / 1000);
        }
        const totalSeconds = Math.max(0, (cur.accumulated || 0) + segmentSeconds);

        // persist and upsert
        setPersistedSecs(t.guid, totalSeconds);
        const ok = await postTimesheetLog({ seconds: segmentSeconds, task: t, started_at: segmentStartedAt, ended_at: Date.now() });
        await stopTaskTimer(t);
        if (ok) {
            clearActive();
        }
    };

    return { todayStr, getActive, setActive, clearActive, getPersistedSecs, setPersistedSecs, postTimesheetLog,
        syncActiveTimerFromBackend, normalizeActiveTimer, startTaskTimer, stopTaskTimer, toggleTimer, stopLocalTimer };
}
