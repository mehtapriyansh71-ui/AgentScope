const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api'

export class ApiError extends Error {
  constructor(message, status, details = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.details = details
  }
}

async function request(path, options = {}) {
  const url = `${API_BASE}${path}`
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  }

  let res
  try {
    res = await fetch(url, { ...options, headers })
  } catch (err) {
    throw new ApiError(
      'Cannot reach the AgentScope backend API. Ensure the FastAPI server is running.',
      0,
      err?.message || null,
    )
  }

  let body = null
  const contentType = res.headers.get('content-type') || ''
  if (contentType.includes('application/json')) {
    body = await res.json().catch(() => null)
  }

  if (!res.ok) {
    const message =
      body?.error?.message ||
      body?.detail ||
      (Array.isArray(body?.detail) ? body.detail.map((d) => d.msg).join('; ') : null) ||
      `Request failed with status ${res.status}`
    throw new ApiError(message, res.status, body?.error || body?.detail || null)
  }

  return body && typeof body === 'object' && 'data' in body ? body.data : body
}

function buildQuery(params = {}) {
  const qs = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') {
      qs.set(k, String(v))
    }
  })
  const str = qs.toString()
  return str ? `?${str}` : ''
}

export const api = {
  health: () => request('/health'),

  // Agents
  listAgents: (params) => request(`/agents${buildQuery(params)}`),
  getAgent: (id) => request(`/agents/${id}`),
  createAgent: (payload) => request('/agents', { method: 'POST', body: JSON.stringify(payload) }),
  updateAgent: (id, payload) =>
    request(`/agents/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  updateAgentStatus: (id, payload) =>
    request(`/agents/${id}/status`, { method: 'PATCH', body: JSON.stringify(payload) }),
  testAgentConnection: (id) =>
    request(`/agents/${id}/test-connection`, { method: 'POST' }),
  listEnvCredentials: () => request('/agents/credentials/env-options'),

  // Runs
  createRun: (payload) => request('/runs', { method: 'POST', body: JSON.stringify(payload) }),
  listRuns: (params) => request(`/runs${buildQuery(params)}`),
  getRun: (runId) => request(`/runs/${runId}`),
  getRunSteps: (runId) => request(`/runs/${runId}/steps`),
  getRunEvaluation: (runId) => request(`/runs/${runId}/evaluation`),
  evaluateRun: (runId, payload = {}) =>
    request(`/runs/${runId}/evaluate`, { method: 'POST', body: JSON.stringify(payload) }),
  submitManualEvaluation: (runId, payload) =>
    request(`/runs/${runId}/evaluate/manual`, { method: 'POST', body: JSON.stringify(payload) }),

  // Evaluations & Test Cases
  listEvaluationProfiles: () => request('/evaluation-profiles'),
  listTestCases: (params) => request(`/test-cases${buildQuery(params)}`),
  createTestCase: (payload) =>
    request('/test-cases', { method: 'POST', body: JSON.stringify(payload) }),
  updateTestCase: (id, payload) =>
    request(`/test-cases/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  runEvaluationSuite: (payload) =>
    request('/evaluation-suites/run', { method: 'POST', body: JSON.stringify(payload) }),

  // Comparisons
  createComparison: (payload) =>
    request('/comparisons', { method: 'POST', body: JSON.stringify(payload) }),
  listComparisons: () => request('/comparisons'),
  getComparison: (comparisonId) => request(`/comparisons/${comparisonId}`),

  // Dashboard & Analytics
  getDashboardSummary: (params) => request(`/dashboard/summary${buildQuery(params)}`),
  getAgentPerformance: (params) => request(`/dashboard/agent-performance${buildQuery(params)}`),
  getAnalytics: (params) => request(`/analytics${buildQuery(params)}`),
}
