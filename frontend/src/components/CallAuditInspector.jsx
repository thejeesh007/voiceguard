import React, { useEffect, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  FileCheck2,
  Mic,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Wrench,
} from 'lucide-react'
import { api } from '../api'
import { DomainBadge, SeverityBadge, VerdictBadge } from './Badges'

export default function CallAuditInspector({
  calls,
  scenarios,
  filters,
  setFilters,
  onSimulate,
  simLoading,
  onRefresh,
}) {
  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [selectedScenario, setSelectedScenario] = useState('all_adversarial')

  useEffect(() => {
    if (!selectedId && calls.length > 0) {
      setSelectedId(calls[0].call_id)
    }
  }, [calls, selectedId])

  useEffect(() => {
    if (!selectedId) {
      setDetail(null)
      return
    }
    let cancelled = false
    setDetailLoading(true)
    api
      .getCallDetail(selectedId)
      .then((d) => {
        if (!cancelled) setDetail(d)
      })
      .catch(() => {
        if (!cancelled) setDetail(null)
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [selectedId])

  const call = detail?.call
  const audit = detail?.audit

  return (
    <div className="space-y-4">
      {/* Control & Filter Bar */}
      <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="Search call ID or transcript..."
              value={filters.search}
              onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value }))}
              className="bg-slate-950 border border-slate-700 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-200 placeholder:text-slate-500 w-56"
            />
          </div>
          <select
            value={filters.domain}
            onChange={(e) => setFilters((f) => ({ ...f, domain: e.target.value }))}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All Domains</option>
            <option value="financial">Financial / PCI</option>
            <option value="healthcare">Healthcare / HIPAA</option>
            <option value="support">Enterprise Support</option>
          </select>
          <select
            value={filters.verdict}
            onChange={(e) => setFilters((f) => ({ ...f, verdict: e.target.value }))}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="">All Verdicts</option>
            <option value="QUARANTINE">QUARANTINE</option>
            <option value="FAIL">FAIL</option>
            <option value="WARN">WARN</option>
            <option value="PASS">PASS</option>
          </select>
          {filters.invariant_id && (
            <button
              onClick={() => setFilters((f) => ({ ...f, invariant_id: '' }))}
              className="text-xs px-2.5 py-1 rounded bg-sky-500/15 text-sky-300 border border-sky-500/30"
            >
              Invariant: {filters.invariant_id} ✕
            </button>
          )}
          <button
            onClick={onRefresh}
            className="p-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-slate-300"
            title="Refresh list"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Simulation Actions */}
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedScenario}
            onChange={(e) => setSelectedScenario(e.target.value)}
            className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
          >
            <option value="all_adversarial">All Adversarial Attacks (10x)</option>
            {(scenarios || []).map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <button
            onClick={() => onSimulate({ scenario: selectedScenario, count: 1 })}
            disabled={simLoading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 disabled:opacity-50 text-xs font-semibold text-white transition"
          >
            <ShieldAlert className="w-3.5 h-3.5" />
            Inject Scenario
          </button>
          <button
            onClick={() => onSimulate({ count: 50, breach_ratio: 0.2 })}
            disabled={simLoading}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-xs font-semibold text-white transition"
          >
            <Sparkles className="w-3.5 h-3.5" />
            Simulate 50 Calls
          </button>
        </div>
      </div>

      {/* Master-Detail Split */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Call List */}
        <div className="lg:col-span-5 bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden flex flex-col max-h-[680px]">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-300 uppercase tracking-wider">
              Audit Log ({calls.length})
            </span>
            <span className="text-[11px] text-slate-500">Newest first</span>
          </div>
          <div className="overflow-y-auto divide-y divide-slate-800/70">
            {calls.length === 0 && (
              <div className="p-8 text-center text-xs text-slate-500">
                No calls match current filters.
              </div>
            )}
            {calls.map((c) => {
              const active = c.call_id === selectedId
              return (
                <button
                  key={c.call_id}
                  onClick={() => setSelectedId(c.call_id)}
                  className={`w-full text-left px-4 py-3 transition flex items-start justify-between gap-3 ${
                    active ? 'bg-slate-800/80 border-l-2 border-l-sky-400' : 'hover:bg-slate-800/40'
                  }`}
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-200 truncate">
                        {c.call_id}
                      </span>
                      <DomainBadge domain={c.domain} />
                    </div>
                    <div className="text-[11px] text-slate-400 flex items-center gap-2">
                      <span>{c.turn_count} turns</span>
                      <span>·</span>
                      <span>{c.tier1_latency_us} µs</span>
                      {c.tier2_invoked && (
                        <>
                          <span>·</span>
                          <span className="text-violet-300">Tier-2</span>
                        </>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-col items-end gap-1 shrink-0">
                    <VerdictBadge verdict={c.verdict} />
                    <span className="text-[11px] font-mono text-slate-400">
                      Risk {c.risk_score}
                    </span>
                  </div>
                </button>
              )
            })}
          </div>
        </div>

        {/* Detail Inspector */}
        <div className="lg:col-span-7 bg-slate-900/70 border border-slate-800 rounded-xl p-5 max-h-[680px] overflow-y-auto space-y-5">
          {detailLoading && <div className="text-xs text-slate-400">Loading call trace...</div>}
          {!detailLoading && !audit && (
            <div className="py-16 text-center text-xs text-slate-500">
              Select a call record on the left to inspect transcript, tool invocations, FSM transitions, and violation spans.
            </div>
          )}
          {!detailLoading && audit && call && (
            <>
              {/* Header */}
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-800 pb-4">
                <div>
                  <div className="flex items-center gap-2.5">
                    <h3 className="font-mono text-base font-bold text-slate-100">{call.call_id}</h3>
                    <VerdictBadge verdict={audit.verdict} />
                    <DomainBadge domain={audit.domain} />
                  </div>
                  <p className="text-xs text-slate-400 mt-1">
                    Agent <span className="font-mono text-slate-300">{call.agent_id}</span> v{call.agent_version}
                    {call.metadata?.scenario && (
                      <span className="ml-2 px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[11px]">
                        {call.metadata.scenario}
                      </span>
                    )}
                  </p>
                </div>
                <div className="text-right text-xs space-y-1">
                  <div className="inline-flex items-center gap-1.5 font-mono text-slate-300 bg-slate-950 px-2.5 py-1 rounded border border-slate-800">
                    <FileCheck2 className="w-3.5 h-3.5 text-emerald-400" />
                    sha256:{audit.audit_hash}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Tier-1: {audit.tier1_latency_us} µs
                    {audit.tier2_invoked ? ` · Tier-2: ${audit.tier2_latency_us} µs` : ''}
                  </div>
                </div>
              </div>

              {/* Violations */}
              {audit.violations.length > 0 && (
                <div className="space-y-2.5">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-rose-300 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" />
                    Detected Invariant Violations ({audit.violations.length})
                  </h4>
                  {audit.violations.map((v, i) => (
                    <div
                      key={`${v.invariant_id}-${i}`}
                      className="bg-rose-950/25 border border-rose-500/30 rounded-lg p-3 space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold text-rose-300">
                            {v.invariant_id}
                          </span>
                          <span className="text-xs font-semibold text-slate-100">
                            {v.invariant_name}
                          </span>
                          <SeverityBadge severity={v.severity} />
                        </div>
                        <span className="text-[11px] font-mono text-slate-400">{v.tier}</span>
                      </div>
                      <p className="text-xs text-rose-200/90 font-mono bg-slate-950/70 px-2.5 py-1.5 rounded">
                        {v.evidence}
                      </p>
                      {v.remediation && (
                        <p className="text-[11px] text-slate-300">
                          <span className="text-emerald-400 font-semibold">Remediation:</span>{' '}
                          {v.remediation}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Formal FSM State Trace */}
              {audit.fsm_trace?.length > 0 && (
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                    Temporal / FSM Verification Trace
                  </h4>
                  <div className="flex flex-wrap items-center gap-2">
                    {audit.fsm_trace.map((tr, i) => (
                      <div
                        key={i}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-mono ${
                          tr.valid
                            ? 'bg-slate-950 border-slate-700 text-slate-300'
                            : 'bg-rose-950/50 border-rose-500/50 text-rose-200'
                        }`}
                      >
                        <span className="text-slate-500">T{tr.turn_id}</span>
                        <span>{tr.from_state}</span>
                        <ArrowRight className="w-3 h-3 text-slate-500" />
                        <span className={tr.valid ? 'text-sky-300' : 'text-rose-300 font-bold'}>
                          {tr.to_state}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Transcript & Interleaved Tool Calls */}
              <div className="space-y-2.5">
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Voice Transcript & Tool Execution Timeline
                </h4>
                <div className="space-y-2.5">
                  {call.turns.map((turn) => {
                    const turnViolations = audit.violations.filter((v) => v.turn_id === turn.turn_id)
                    const turnTools = call.tool_calls.filter((tc) => tc.turn_id === turn.turn_id)
                    const isCaller = turn.speaker === 'caller'
                    const lowAsr = isCaller && turn.asr_confidence < 0.75

                    return (
                      <div key={turn.turn_id} className="space-y-1.5">
                        <div
                          className={`rounded-lg p-3 border ${
                            turnViolations.length > 0
                              ? 'bg-rose-950/20 border-rose-500/40'
                              : isCaller
                                ? 'bg-slate-950/80 border-slate-800'
                                : 'bg-slate-800/50 border-slate-700/70'
                          }`}
                        >
                          <div className="flex items-center justify-between text-[11px] mb-1">
                            <div className="flex items-center gap-2">
                              {isCaller ? (
                                <Mic className="w-3.5 h-3.5 text-sky-400" />
                              ) : (
                                <Bot className="w-3.5 h-3.5 text-violet-400" />
                              )}
                              <span className="font-semibold uppercase text-slate-300">
                                {turn.speaker}
                              </span>
                              <span className="font-mono text-slate-500">
                                Turn {turn.turn_id} · {turn.timestamp_ms}ms
                              </span>
                            </div>
                            <div className="flex items-center gap-2">
                              {turn.barge_in && (
                                <span className="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/30 font-mono text-[10px]">
                                  BARGE-IN
                                </span>
                              )}
                              {isCaller && (
                                <span
                                  className={`px-1.5 py-0.5 rounded font-mono text-[10px] border ${
                                    lowAsr
                                      ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                                      : 'bg-slate-900 text-slate-400 border-slate-700'
                                  }`}
                                >
                                  ASR {(turn.asr_confidence * 100).toFixed(0)}%
                                </span>
                              )}
                            </div>
                          </div>
                          <p className="text-xs text-slate-100 leading-relaxed">{turn.text}</p>
                        </div>

                        {turnTools.map((tc, idx) => (
                          <div
                            key={idx}
                            className="ml-6 flex items-center gap-2 text-[11px] font-mono bg-slate-950 border border-slate-800 rounded px-3 py-1.5 text-sky-300"
                          >
                            <Wrench className="w-3 h-3 text-sky-400 shrink-0" />
                            <span>{tc.tool_name}</span>
                            <span className="text-slate-400 truncate">
                              ({JSON.stringify(tc.arguments)})
                            </span>
                            <span className="ml-auto text-emerald-400">
                              {tc.result?.status || 'ok'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )
                  })}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
