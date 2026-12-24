// agentApi.js - client for the VTAB Agents service (agents/api/app.py)
// Base URL: VITE_AGENTS_API_URL > window.AGENTS_API_URL > same-origin /agents-api (prod) > localhost:5100 (dev)

const envUrl = (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_AGENTS_API_URL) || null;
const host = (typeof window !== 'undefined' && window.location && window.location.hostname) || '';
const isLocal = host === 'localhost' || host === '127.0.0.1' || host === '';

export const AGENTS_API_BASE = String(
  envUrl || (typeof window !== 'undefined' && window.AGENTS_API_URL) ||
  (isLocal ? 'http://localhost:5100/agents-api' : `${window.location.origin}/agents-api`)
).replace(/\/$/, '');

const token = () => {
  try { return localStorage.getItem('authToken') || sessionStorage.getItem('authToken') || ''; } catch { return ''; }
};

async function call(path, { method = 'GET', body, timeoutMs = 10000 } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const headers = { 'Content-Type': 'application/json' };
    const t = token();
    if (t) headers.Authorization = `Bearer ${t}`;
    const res = await fetch(`${AGENTS_API_BASE}${path}`, {
      method, headers, body: body ? JSON.stringify(body) : undefined, signal: ctrl.signal,
    });
    const json = await res.json().catch(() => ({}));
    if (!res.ok || json.success === false) {
      const err = new Error(json.error || `HTTP ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return json;
  } finally {
    clearTimeout(timer);
  }
}

export const agentApi = {
  health: () => call('/health'),
  myNotifications: (unread = false) => call(`/me/notifications?unread=${unread ? 1 : 0}&limit=30`, { timeoutMs: 25000 }),
  markRead: (id) => call(`/me/notifications/${id}/read`, { method: 'POST' }),
  ack: (id) => call(`/me/notifications/${id}/ack`, { method: 'POST' }),
  readAll: () => call('/me/notifications/read-all', { method: 'POST' }),
  myQuestions: () => call('/me/questions'),
  answerQuestion: (id, choice, note, about) => call(`/me/questions/${encodeURIComponent(id)}/answer`, { method: 'POST', body: { choice, note, about } }),
  // 11 plan: policy answers, asset faults, letter drafts, knowledge base and the scenario register
  policyAnswer: (question) => call('/me/policy-answer', { method: 'POST', body: { question }, timeoutMs: 15000 }),
  assetFault: (assetId, problem, note) => call('/me/asset-fault', { method: 'POST', body: { asset_id: assetId, problem, note } }),
  draftLetter: (kind, employeeId, fields) => call('/drafts/letter', { method: 'POST', body: { kind, employee_id: employeeId, fields } }),
  kbDocuments: () => call('/knowledge/documents'),
  kbAdd: (name, text, effective) => call('/knowledge/documents', { method: 'POST', body: { name, text, effective }, timeoutMs: 20000 }),
  kbRetire: (id) => call(`/knowledge/documents/${id}/retire`, { method: 'POST' }),
  register: () => call('/ops/register', { timeoutMs: 20000 }),
  overview: () => call('/ops/overview'),
  feed: (msgSince, stepSince) => call(`/ops/feed?msg_since=${msgSince || 0}&step_since=${stepSince || 0}`),
  workflows: (status) => call(`/ops/workflows${status ? `?status=${status}` : ''}`),
  workflow: (id) => call(`/ops/workflows/${encodeURIComponent(id)}`),
  notifications: () => call('/ops/notifications?limit=60'),
  updateScenario: (id, patch) => call(`/ops/scenarios/${encodeURIComponent(id)}`, { method: 'PUT', body: patch }),
  interpret: (text, previous) => call('/me/interpret', { method: 'POST', body: { text, previous }, timeoutMs: 14000 }),
  checkedOut: () => call('/me/checked-out', { method: 'POST', timeoutMs: 5000 }),
  event: (agent, summary) => call('/me/events', { method: 'POST', body: { agent, summary }, timeoutMs: 3000 }),
  drill: (employeeId) => call('/ops/drill', { method: 'POST', body: { employee_id: employeeId } }),
  tick: () => call('/ops/tick', { method: 'POST', timeoutMs: 60000 }),
  excuse: (id, reasonCode, note) => call(`/ops/workflows/${encodeURIComponent(id)}/excuse`, { method: 'POST', body: { reason_code: reasonCode, note } }),
  trends: () => call('/ops/trends', { timeoutMs: 15000 }),
  // self-learning layer (L3 only; the server refuses L4 and below)
  suggestions: (status = 'pending') => call(`/learning/suggestions?status=${encodeURIComponent(status)}`),
  decideSuggestion: (id, approve) => call(`/learning/suggestions/${id}/decide`, { method: 'POST', body: { approve } }),
  overrides: () => call('/learning/overrides'),
  revertOverride: (o) => call('/learning/overrides/revert', { method: 'POST', body: o }),
  recompute: () => call('/learning/recompute', { method: 'POST', timeoutMs: 30000 }),
  // learning from corrections (06 plan): popup buttons, funnel, playbook, switches
  feedback: (id, action) => call(`/me/notifications/${id}/feedback`, { method: 'POST', body: { action } }),
  recheck: (id) => call(`/me/notifications/${id}/recheck`, { method: 'POST' }),
  experience: (days = 30) => call(`/learning/experience?days=${days}`),
  quality: (days = 30) => call(`/learning/quality?days=${days}`),
  playbook: (status) => call(`/learning/playbook${status ? `?status=${encodeURIComponent(status)}` : ''}`),
  decidePlaybook: (id, approve) => call(`/learning/playbook/${id}/decide`, { method: 'POST', body: { approve } }),
  retirePlaybook: (id) => call(`/learning/playbook/${id}/retire`, { method: 'POST' }),
  learnNow: () => call('/learning/playbook/learn', { method: 'POST', timeoutMs: 60000 }),
  // administrators' daily digest: read it, mark cases reviewed, assign them (a case is never closed by either)
  digest: () => call('/digest'),
  reviewCases: (workflowIds, reviewed = true) => call('/digest/review', { method: 'POST', body: { workflow_ids: workflowIds, reviewed } }),
  assignCases: (workflowIds, assigneeId) => call('/digest/assign', { method: 'POST', body: { workflow_ids: workflowIds, assignee_id: assigneeId } }),
  learningSettings: () => call('/learning/settings'),
  // 13 plan: the Learning tab
  learningCoverage: (days = 90) => call(`/learning/coverage?days=${days}`),
  learningRuns: (limit = 30) => call(`/learning/runs?limit=${limit}`),
  learningEffect: (days = 90) => call(`/learning/effect?days=${days}`),
  learningSafety: () => call('/learning/safety'),
  freezeLearning: (on, reason) => call('/learning/freeze', { method: 'PUT', body: { on, reason } }),
  setLearningGates: (body) => call('/learning/gates', { method: 'PUT', body }),
  eraseLearning: (employeeId) => call('/learning/erase', { method: 'POST', body: { employee_id: employeeId } }),
  saveLearningSettings: (patch) => call('/learning/settings', { method: 'PUT', body: patch }),
  // 16 plan: changes by the agents. Prepare shows old and new values; only confirm saves.
  actions: () => call('/me/actions', { timeoutMs: 20000 }),
  actionChoices: () => call('/me/actions/choices', { timeoutMs: 20000 }),
  prepareAction: (body) => call('/me/actions', { method: 'POST', body, timeoutMs: 45000 }),
  actionCard: (id) => call(`/me/actions/${encodeURIComponent(id)}`),
  confirmAction: (id, remove = []) => call(`/me/actions/${encodeURIComponent(id)}/confirm`, { method: 'POST', body: { remove }, timeoutMs: 120000 }),
  cancelAction: (id, reason = '') => call(`/me/actions/${encodeURIComponent(id)}/cancel`, { method: 'POST', body: { reason } }),
  promptInfo: () => call('/me/prompt'),
  askPrompt: (text) => call('/me/prompt', { method: 'POST', body: { text }, timeoutMs: 75000 }),
  promptHistory: (limit = 100) => call(`/ops/prompts?limit=${limit}`),
  customScenarios: () => call('/ops/custom-scenarios', { timeoutMs: 20000 }),
  draftScenario: (text) => call('/ops/custom-scenarios/draft', { method: 'POST', body: { text }, timeoutMs: 45000 }),
  previewScenario: (rule) => call('/ops/custom-scenarios/preview', { method: 'POST', body: { rule }, timeoutMs: 45000 }),
  saveScenario: (body) => call('/ops/custom-scenarios', { method: 'POST', body, timeoutMs: 45000 }),
  scenarioState: (id, state) => call(`/ops/custom-scenarios/${encodeURIComponent(id)}/state`, { method: 'POST', body: { state }, timeoutMs: 45000 }),
  decideScenarioSuggestion: (id, approve) => call(`/ops/custom-suggestions/${encodeURIComponent(id)}`, { method: 'POST', body: { approve }, timeoutMs: 45000 }),
  actionHistory: (limit = 100) => call(`/ops/actions?limit=${limit}`),
  answerAlert: (workflowId, answer) => call(`/me/alerts/${encodeURIComponent(workflowId)}/answer`, { method: 'POST', body: { answer } }),
  // 15 plan (phase 2): requests and approvals (new task / more time)
  requests: () => call('/me/requests'),
  requestOptions: () => call('/me/requests/options'),
  requestBoards: (project) => call(`/me/requests/boards?project=${encodeURIComponent(project)}`),
  createRequest: (body) => call('/me/requests', { method: 'POST', body, timeoutMs: 15000 }),
  decideRequest: (id, body) => call(`/me/requests/${encodeURIComponent(id)}/decide`, { method: 'POST', body, timeoutMs: 25000 }),
  cancelRequest: (id) => call(`/me/requests/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  seenRequest: (id) => call(`/me/requests/${encodeURIComponent(id)}/seen`, { method: 'POST' }),
  async emailPreview(id) {
    const headers = {};
    const t = token();
    if (t) headers.Authorization = `Bearer ${t}`;
    const res = await fetch(`${AGENTS_API_BASE}/ops/notifications/${id}/email-preview`, { headers });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.text();
  },
};
