// 18 plan P7 - VTAB Tracker helpers for the Projects workspace.
// Pure functions only (no DOM, no fetch) so the page code stays readable.

export const CATEGORIES = [
  { key: "realtime", label: "Real-Time Projects", icon: "fa-bolt" },
  { key: "internal", label: "Internal Works", icon: "fa-building-user" },
];

export const SECTION_LABELS = { current: "Current", next: "Upcoming", closed: "Closed" };

const LS_PREFIX = "vtab.";

export function readPref(key, fallback = null) {
  try {
    const raw = localStorage.getItem(LS_PREFIX + key);
    return raw === null ? fallback : JSON.parse(raw);
  } catch {
    return fallback;
  }
}

export function writePref(key, value) {
  try {
    localStorage.setItem(LS_PREFIX + key, JSON.stringify(value));
  } catch {
    /* storage full or blocked: the view still works, it just forgets */
  }
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

/** First `words` words of a name, with an ellipsis when cut. Used where CSS can't clip (PDF, toasts). */
export function shortTitle(name, words = 8) {
  const parts = String(name || "").trim().split(/\s+/).filter(Boolean);
  if (parts.length <= words) return parts.join(" ");
  return `${parts.slice(0, words).join(" ")}…`;
}

export function projectCategory(project) {
  return String(project?.category || "realtime").toLowerCase() === "internal" ? "internal" : "realtime";
}

/** Stable accent colour per project, for the rail's left border. */
export function projectColor(id) {
  let h = 0;
  for (const ch of String(id || "")) h = (h * 31 + ch.charCodeAt(0)) % 360;
  return `hsl(${h} 62% 52%)`;
}

const PRIORITY = {
  high: { code: "P1", cls: "p1" },
  urgent: { code: "P1", cls: "p1" },
  critical: { code: "P1", cls: "p1" },
  medium: { code: "P2", cls: "p2" },
  normal: { code: "P2", cls: "p2" },
  low: { code: "P3", cls: "p3" },
};

export function priorityInfo(value) {
  const key = String(value || "Medium").trim().toLowerCase();
  return { ...(PRIORITY[key] || PRIORITY.medium), label: value || "Medium" };
}

const DONE = new Set(["done", "completed", "complete", "closed"]);
const PROGRESS = new Set(["in progress", "inprogress", "in-progress", "review", "testing"]);
const BLOCKED = new Set(["hold", "on hold", "blocked", "pending"]);

/** To do / In progress / Done / Blocked bucket for a task status. */
export function statusBucket(status) {
  const s = String(status || "").trim().toLowerCase();
  if (DONE.has(s)) return "done";
  if (PROGRESS.has(s)) return "progress";
  if (BLOCKED.has(s)) return "blocked";
  return "todo";
}

export const STATUS_BUCKET_LABELS = { todo: "To do", progress: "In progress", done: "Done", blocked: "Blocked" };

export function isTaskDone(task) {
  return statusBucket(task?.task_status) === "done";
}

const isoOf = (value) => {
  const s = String(value || "").slice(0, 10);
  return /^\d{4}-\d{2}-\d{2}$/.test(s) ? s : "";
};

/** The day a task counts as "new" on the date rail: assigned date, else created date. */
export function taskDay(task) {
  return isoOf(task?.assigned_date) || isoOf(task?.created_at);
}

/** True if the task was created, assigned, updated or completed on `iso`. */
export function taskTouchedOn(task, iso) {
  if (!iso) return true;
  return [task?.assigned_date, task?.created_at, task?.updated_at, task?.completed_on].some((v) => isoOf(v) === iso);
}

/**
 * Date rail entries, newest first: [{iso, total, newCount}].
 * Dates come from task activity and from version dates, so a version created on a quiet day still shows.
 */
export function buildDateRail(tasks, boards, todayIso) {
  const map = new Map();
  const bump = (iso, isNew) => {
    if (!iso) return;
    const row = map.get(iso) || { iso, total: 0, newCount: 0 };
    row.total += 1;
    if (isNew) row.newCount += 1;
    map.set(iso, row);
  };
  (tasks || []).forEach((t) => {
    const created = taskDay(t);
    bump(created, true);
    [t.updated_at, t.completed_on].forEach((v) => {
      const iso = isoOf(v);
      if (iso && iso !== created) bump(iso, false);
    });
  });
  (boards || []).forEach((b) => {
    const iso = isoOf(b.update_date);
    if (iso && !map.has(iso)) map.set(iso, { iso, total: 0, newCount: 0 });
  });
  if (todayIso && !map.has(todayIso)) map.set(todayIso, { iso: todayIso, total: 0, newCount: 0 });
  return Array.from(map.values()).sort((a, b) => b.iso.localeCompare(a.iso));
}

export function dateRailLabels(iso) {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return { main: iso, sub: "" };
  return {
    main: d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }),
    sub: `${d.toLocaleDateString("en-GB", { weekday: "short" })} • ${iso}`,
  };
}

export function matchesSearch(task, versionName, query) {
  const q = String(query || "").trim().toLowerCase();
  if (!q) return true;
  return [task?.task_name, task?.task_id, task?.task_description, task?.assigned_to, versionName]
    .some((v) => String(v || "").toLowerCase().includes(q));
}

/**
 * KPI numbers for the header card.
 * phases: [{key,label}] - pipeline % is the share of current-version tasks whose phase is Done.
 */
export function computeKpis({ category, versions, tasksByVersion, phases }) {
  const current = versions.find((v) => v.section_type === "current") || null;
  const currentTasks = current ? tasksByVersion.get(current.version_id) || [] : [];
  const allTasks = Array.from(tasksByVersion.values()).flat();
  const scope = category === "internal" ? allTasks : currentTasks;

  const done = scope.filter(isTaskDone).length;
  const release = { name: current?.name || "", done, total: scope.length, pct: scope.length ? Math.round((done / scope.length) * 100) : 0 };

  const pipeline = (phases || []).map((p) => {
    const finished = currentTasks.filter((t) => String(t[p.key] || "").toLowerCase() === "done").length;
    return { ...p, pct: currentTasks.length ? Math.round((finished / currentTasks.length) * 100) : 0 };
  });

  const mix = { todo: 0, progress: 0, done: 0, blocked: 0 };
  scope.forEach((t) => {
    mix[statusBucket(t.task_status)] += 1;
  });

  const priorities = { p1: 0, p2: 0, p3: 0 };
  scope.forEach((t) => {
    priorities[priorityInfo(t.task_priority).cls] += 1;
  });

  const nextQueue = versions
    .filter((v) => v.section_type === "next")
    .reduce((sum, v) => sum + (tasksByVersion.get(v.version_id) || []).length, 0);

  return { release, pipeline, mix, priorities, nextQueue, scopeCount: scope.length };
}
