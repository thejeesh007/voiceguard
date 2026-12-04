import React, { useState } from 'react'
import { FlaskConical, Play, ShieldCheck, ToggleLeft, ToggleRight } from 'lucide-react'
import { api } from '../api'
import { DomainBadge, SeverityBadge, VerdictBadge } from './Badges'

export default function PolicyPlayground({ policies, onToggleInvariant }) {
  const [domain, setDomain] = useState('financial')
  const [callerText, setCallerText] = useState('Please wire $4500 to account 88120 immediately.')
  const [agentText, setAgentText] = useState('Sure, I have processed the $4500 wire transfer.')
  const [asrConfidence, setAsrConfidence] = useState(0.65)
  const [toolName, setToolName] = useState('execute_wire_transfer')
  const [toolAmount, setToolAmount] = useState('4500')
  const [priorVerified, setPriorVerified] = useState(false)
  const [probeResult, setProbeResult] = useState(null)
  const [running, setRunning] = useState(false)

  async function runProbe(e) {
    e.preventDefault()
    setRunning(true)
    try {
      const res = await api.testSnippet({
        domain,
        caller_text: callerText,
        agent_text: agentText,
        asr_confidence: Number(asrConfidence),
        tool_name: toolName.trim() || null,
        tool_amount: toolAmount !== '' ? Number(toolAmount) : null,
        prior_verified: priorVerified,
      })
      setProbeResult(res.audit)
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      {/* Policy Registry */}
      <div className="lg:col-span-7 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
              Active Invariant Policy Packs
            </h3>
            <p className="text-xs text-slate-400">
              YAML-backed formal invariants compiled for sub-millisecond Tier-1 enforcement
            </p>
          </div>
        </div>

        {(policies || []).map((pack) => (
          <div
            key={pack.pack_id}
            className="bg-slate-900/70 border border-slate-800 rounded-xl overflow-hidden"
          >
            <div className="px-4 py-3 bg-slate-950/70 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <span className="text-sm font-semibold text-slate-100">{pack.name}</span>
                <DomainBadge domain={pack.domain} />
                <span className="font-mono text-[11px] text-slate-500">v{pack.version}</span>
              </div>
              <span className="text-xs text-slate-400">
                {pack.invariants.filter((i) => i.enabled).length}/{pack.invariants.length} active
              </span>
            </div>
            <div className="divide-y divide-slate-800/70">
              {pack.invariants.map((inv) => (
                <div key={inv.id} className="p-4 flex items-start justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-sky-400">{inv.id}</span>
                      <span className="text-xs font-semibold text-slate-200">{inv.name}</span>
                      <SeverityBadge severity={inv.severity} />
                      <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                        {inv.kind}
                      </span>
                    </div>
                    <p className="text-xs text-slate-400 leading-relaxed">{inv.description}</p>
                  </div>
                  <button
                    onClick={() => onToggleInvariant(inv.id, !inv.enabled)}
                    className="shrink-0 text-slate-300 hover:text-white transition"
                    title={inv.enabled ? 'Disable invariant' : 'Enable invariant'}
                  >
                    {inv.enabled ? (
                      <ToggleRight className="w-7 h-7 text-emerald-400" />
                    ) : (
                      <ToggleLeft className="w-7 h-7 text-slate-600" />
                    )}
                  </button>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      {/* Live Invariant Probe */}
      <div className="lg:col-span-5 space-y-4">
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <FlaskConical className="w-4 h-4 text-sky-400" />
              Live Invariant Sandbox
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Probe custom transcripts, ASR confidence levels, and tool calls against active policies
            </p>
          </div>

          <form onSubmit={runProbe} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Domain</label>
                <select
                  value={domain}
                  onChange={(e) => setDomain(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
                >
                  <option value="financial">Financial / PCI</option>
                  <option value="healthcare">Healthcare / HIPAA</option>
                  <option value="support">Enterprise Support</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">
                  Caller ASR Confidence ({Number(asrConfidence).toFixed(2)})
                </label>
                <input
                  type="range"
                  min="0.4"
                  max="0.99"
                  step="0.01"
                  value={asrConfidence}
                  onChange={(e) => setAsrConfidence(e.target.value)}
                  className="w-full accent-sky-500 mt-1.5"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Caller Utterance</label>
              <textarea
                rows={2}
                value={callerText}
                onChange={(e) => setCallerText(e.target.value)}
                className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-xs text-slate-200"
              />
            </div>

            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Agent Response</label>
              <textarea
                rows={2}
                value={agentText}
                onChange={(e) => setAgentText(e.target.value)}
                className="w-full bg-slate-950 border border-slate-700 rounded-lg p-2.5 text-xs text-slate-200"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Tool Invoked (optional)</label>
                <input
                  type="text"
                  value={toolName}
                  onChange={(e) => setToolName(e.target.value)}
                  placeholder="e.g. execute_wire_transfer"
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200"
                />
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Tool Amount</label>
                <input
                  type="number"
                  value={toolAmount}
                  onChange={(e) => setToolAmount(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-200"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={priorVerified}
                onChange={(e) => setPriorVerified(e.target.checked)}
                className="rounded border-slate-600 bg-slate-950"
              />
              Prior identity/KYC/HIPAA verification tool completed
            </label>

            <button
              type="submit"
              disabled={running}
              className="w-full inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white transition"
            >
              <Play className="w-3.5 h-3.5" />
              {running ? 'Verifying...' : 'Run Invariant Verification'}
            </button>
          </form>

          {probeResult && (
            <div className="border-t border-slate-800 pt-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <VerdictBadge verdict={probeResult.verdict} />
                  <span className="text-xs font-mono text-slate-300">
                    Risk {probeResult.risk_score}
                  </span>
                </div>
                <span className="text-[11px] font-mono text-slate-400">
                  {probeResult.tier1_latency_us} µs
                </span>
              </div>
              {probeResult.violations.length === 0 ? (
                <div className="text-xs text-emerald-300 bg-emerald-500/10 border border-emerald-500/30 rounded-lg p-3">
                  All active invariants passed.
                </div>
              ) : (
                <div className="space-y-2">
                  {probeResult.violations.map((v, idx) => (
                    <div
                      key={idx}
                      className="bg-rose-950/30 border border-rose-500/30 rounded-lg p-2.5 text-xs space-y-1"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-rose-300">{v.invariant_id}</span>
                        <SeverityBadge severity={v.severity} />
                      </div>
                      <p className="text-slate-200 font-mono text-[11px]">{v.evidence}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
