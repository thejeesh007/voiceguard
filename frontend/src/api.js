const BASE = ''
const API_KEY = import.meta.env.VITE_VOICEGUARD_API_KEY || ''

async function req(url, options = {}) {
  const res = await fetch(`${BASE}${url}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(API_KEY ? { Authorization: `Bearer ${API_KEY}` } : {}),
      ...(options.headers || {}),
    },
    ...options,
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res.json()
}

export const api = {
  getOverview: () => req('/api/metrics/overview'),
  getAuditChain: () => req('/api/audit-chain'),
  listCalls: (params = {}) => {
    const q = new URLSearchParams()
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') q.set(k, String(v))
    })
    return req(`/api/calls?${q.toString()}`)
  },
  getCallDetail: (callId) => req(`/api/calls/${encodeURIComponent(callId)}`),
  listPolicies: () => req('/api/policies'),
  toggleInvariant: (invariantId, enabled) =>
    req(`/api/policies/invariants/${encodeURIComponent(invariantId)}`, {
      method: 'PUT',
      body: JSON.stringify({ enabled }),
    }),
  testSnippet: (payload) =>
    req('/api/policies/test-snippet', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  simulate: (payload) =>
    req('/api/simulate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  runBenchmark: (totalCalls = 10000) =>
    req('/api/benchmark', {
      method: 'POST',
      body: JSON.stringify({ total_calls: totalCalls, breach_ratio: 0.12 }),
    }),
  clearCalls: () => req('/api/calls', { method: 'DELETE' }),
}

export function wsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const separator = path.includes('?') ? '&' : '?'
  const suffix = API_KEY ? `${separator}token=${encodeURIComponent(API_KEY)}` : ''
  return `${proto}//${window.location.host}${path}${suffix}`
}
