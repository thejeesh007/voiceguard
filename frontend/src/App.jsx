import React, { useCallback, useEffect, useState } from 'react'
import { Activity, FileSearch, Radio, Shield, SlidersHorizontal } from 'lucide-react'
import { api, wsUrl } from './api'
import CallAuditInspector from './components/CallAuditInspector'
import LiveStreamTester from './components/LiveStreamTester'
import OverviewPanel from './components/OverviewPanel'
import PolicyPlayground from './components/PolicyPlayground'

const TABS = [
  { id: 'overview', label: 'Overview & 100k SLA', icon: Activity },
  { id: 'inspector', label: 'Call Audit Inspector', icon: FileSearch },
  { id: 'stream', label: 'Live WebSocket Verifier', icon: Radio },
  { id: 'policies', label: 'Policies & Sandbox', icon: SlidersHorizontal },
]

export default function App() {
  const [tab, setTab] = useState('overview')
  const [overview, setOverview] = useState(null)
  const [calls, setCalls] = useState([])
  const [policies, setPolicies] = useState([])
  const [benchmark, setBenchmark] = useState(null)
  const [auditChain, setAuditChain] = useState(null)
  const [benchmarkLoading, setBenchmarkLoading] = useState(false)
  const [simLoading, setSimLoading] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [filters, setFilters] = useState({
    domain: '',
    verdict: '',
    invariant_id: '',
    search: '',
  })

  const refreshOverview = useCallback(async () => {
    const [data, chain] = await Promise.all([api.getOverview(), api.getAuditChain()])
    setOverview(data)
    setAuditChain(chain)
    if (data.last_benchmark) setBenchmark(data.last_benchmark)
  }, [])

  const refreshCalls = useCallback(async () => {
    const res = await api.listCalls({ ...filters, limit: 80 })
    setCalls(res.items || [])
  }, [filters])

  const refreshPolicies = useCallback(async () => {
    const res = await api.listPolicies()
    setPolicies(res.packs || [])
  }, [])

  useEffect(() => {
    refreshOverview()
    refreshPolicies()
  }, [refreshOverview, refreshPolicies])

  useEffect(() => {
    refreshCalls()
  }, [refreshCalls])

  // Subscribe to live audit stream updates
  useEffect(() => {
    const ws = new WebSocket(wsUrl('/ws/live'))
    ws.onopen = () => setWsConnected(true)
    ws.onclose = () => setWsConnected(false)
    ws.onmessage = () => {
      refreshOverview()
      refreshCalls()
    }
    return () => ws.close()
  }, [refreshOverview, refreshCalls])

  async function handleRunBenchmark(totalCalls) {
    setBenchmarkLoading(true)
    try {
      const report = await api.runBenchmark(totalCalls)
      setBenchmark(report)
    } finally {
      setBenchmarkLoading(false)
    }
  }

  async function handleSimulate(payload) {
    setSimLoading(true)
    try {
      await api.simulate(payload)
      await Promise.all([refreshOverview(), refreshCalls()])
    } finally {
      setSimLoading(false)
    }
  }

  async function handleToggleInvariant(invariantId, enabled) {
    await api.toggleInvariant(invariantId, enabled)
    await refreshPolicies()
  }

  function handleSelectInvariantFromOverview(invariantId) {
    setFilters((f) => ({ ...f, invariant_id: invariantId }))
    setTab('inspector')
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Top Navbar */}
      <header className="border-b border-slate-800/80 bg-slate-950/90 backdrop-blur sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-sky-500/15 border border-sky-500/30 flex items-center justify-center">
              <Shield className="w-4 h-4 text-sky-400" />
            </div>
            <div>
              <span className="font-bold text-sm tracking-tight text-white">VoiceGuard</span>
              <span className="hidden sm:inline text-xs text-slate-400 ml-2">
                AI Voice Agent Safety & Invariant Verification
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-[11px]">
              <span
                className={`w-2 h-2 rounded-full ${
                  wsConnected ? 'bg-emerald-400 animate-pulse' : 'bg-slate-600'
                }`}
              />
              <span className="text-slate-300">
                {wsConnected ? 'Live Audit Feed' : 'Connecting...'}
              </span>
            </div>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-1 overflow-x-auto">
          {TABS.map((t) => {
            const Icon = t.icon
            const active = tab === t.id
            return (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-2 px-3.5 py-2.5 text-xs font-medium border-b-2 transition whitespace-nowrap ${
                  active
                    ? 'border-sky-400 text-sky-300'
                    : 'border-transparent text-slate-400 hover:text-slate-200'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {t.label}
              </button>
            )
          })}
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6">
        {tab === 'overview' && (
          <OverviewPanel
            overview={overview}
            auditChain={auditChain}
            benchmark={benchmark}
            onRunBenchmark={handleRunBenchmark}
            benchmarkLoading={benchmarkLoading}
            onSelectInvariant={handleSelectInvariantFromOverview}
          />
        )}
        {tab === 'inspector' && (
          <CallAuditInspector
            calls={calls}
            scenarios={overview?.scenarios || []}
            filters={filters}
            setFilters={setFilters}
            onSimulate={handleSimulate}
            simLoading={simLoading}
            onRefresh={refreshCalls}
          />
        )}
        {tab === 'stream' && (
          <LiveStreamTester
            onStreamFinished={() => {
              refreshOverview()
              refreshCalls()
            }}
          />
        )}
        {tab === 'policies' && (
          <PolicyPlayground
            policies={policies}
            onToggleInvariant={handleToggleInvariant}
          />
        )}
      </main>
    </div>
  )
}
