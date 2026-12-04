import React, { useState } from 'react'
import {
  Activity,
  AlertOctagon,
  CheckCircle2,
  Cpu,
  Gauge,
  Play,
  ShieldAlert,
  Zap,
} from 'lucide-react'
import { DomainBadge, SeverityBadge } from './Badges'

export default function OverviewPanel({
  overview,
  auditChain,
  benchmark,
  onRunBenchmark,
  benchmarkLoading,
  onSelectInvariant,
}) {
  const [benchCount, setBenchCount] = useState(10000)

  if (!overview) {
    return (
      <div className="p-8 text-center text-slate-400">
        Loading telemetry...
      </div>
    )
  }

  const verdicts = overview.verdicts || { PASS: 0, WARN: 0, FAIL: 0, QUARANTINE: 0 }
  const total = overview.total_calls || 0
  const lat = overview.latency_us || {}

  return (
    <div className="space-y-6">
      {/* KPI Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
        <KpiCard
          icon={<Activity className="w-4 h-4 text-sky-400" />}
          label="Audited Calls"
          value={total.toLocaleString()}
          sub={`${overview.tier2_invocation_pct ?? 0}% escalated to Tier-2`}
        />
        <KpiCard
          icon={<ShieldAlert className="w-4 h-4 text-orange-400" />}
          label="Breach Rate"
          value={`${overview.breach_rate_pct ?? 0}%`}
          sub={`${(verdicts.FAIL || 0) + (verdicts.QUARANTINE || 0)} FAIL / QUARANTINE`}
          highlight={overview.breach_rate_pct > 15 ? 'warn' : undefined}
        />
        <KpiCard
          icon={<AlertOctagon className="w-4 h-4 text-rose-400" />}
          label="Mid-Call Kill Switches"
          value={(overview.kill_switch_count || 0).toLocaleString()}
          sub="Critical invariant halts"
        />
        <KpiCard
          icon={<Zap className="w-4 h-4 text-emerald-400" />}
          label="Tier-1 p95 Latency"
          value={`${lat.tier1_p95 ?? 0} µs`}
          sub={`p50: ${lat.tier1_p50 ?? 0} µs · p99: ${lat.tier1_p99 ?? 0} µs`}
        />
        <KpiCard
          icon={<Gauge className="w-4 h-4 text-violet-400" />}
          label="100k/Day SLA Capacity"
          value={benchmark ? `${benchmark.sla_headroom_multiplier}x` : 'Ready'}
          sub={
            benchmark
              ? `${benchmark.projected_daily_capacity.toLocaleString()} calls/day`
              : 'Run benchmark below'
          }
          highlight={benchmark?.sla_passed ? 'ok' : undefined}
        />
      </div>

      {/* Audit Chain Integrity Status */}
      {auditChain && (
        <div className={`border rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3 ${auditChain.verified ? 'bg-emerald-500/5 border-emerald-500/30' : 'bg-rose-500/10 border-rose-500/40'}`}>
          <div>
            <div className="text-sm font-semibold text-slate-200">
              Audit Chain {auditChain.verified ? 'Verified' : 'Integrity Failure'}
            </div>
            <div className="text-xs text-slate-400 mt-0.5">
              {auditChain.records_checked} of {auditChain.total_records} records checked
            </div>
          </div>
          <div className="font-mono text-[10px] text-slate-400 break-all max-w-md">
            Head: {auditChain.head_hash || 'empty'}
          </div>
        </div>
      )}

      {/* Verdict Breakdown & Domain Health */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">Verdict Distribution</h3>
            <span className="text-xs text-slate-400">Avg Risk: {overview.avg_risk_score}</span>
          </div>
          <div className="h-3 w-full bg-slate-800 rounded-full overflow-hidden flex">
            {total > 0 && (
              <>
                <div
                  style={{ width: `${(verdicts.PASS / total) * 100}%` }}
                  className="bg-emerald-500 transition-all"
                  title={`PASS: ${verdicts.PASS}`}
                />
                <div
                  style={{ width: `${(verdicts.WARN / total) * 100}%` }}
                  className="bg-amber-400 transition-all"
                  title={`WARN: ${verdicts.WARN}`}
                />
                <div
                  style={{ width: `${(verdicts.FAIL / total) * 100}%` }}
                  className="bg-orange-500 transition-all"
                  title={`FAIL: ${verdicts.FAIL}`}
                />
                <div
                  style={{ width: `${(verdicts.QUARANTINE / total) * 100}%` }}
                  className="bg-rose-600 transition-all"
                  title={`QUARANTINE: ${verdicts.QUARANTINE}`}
                />
              </>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <LegendItem color="bg-emerald-500" label="PASS" count={verdicts.PASS} total={total} />
            <LegendItem color="bg-amber-400" label="WARN" count={verdicts.WARN} total={total} />
            <LegendItem color="bg-orange-500" label="FAIL" count={verdicts.FAIL} total={total} />
            <LegendItem color="bg-rose-600" label="QUARANTINE" count={verdicts.QUARANTINE} total={total} />
          </div>
        </div>

        {/* Domain Safety Matrix */}
        <div className="lg:col-span-2 bg-slate-900/70 border border-slate-800 rounded-xl p-5">
          <h3 className="text-sm font-semibold text-slate-200 mb-4">Domain Safety Posture</h3>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {(overview.by_domain || []).map((d) => (
              <div
                key={d.domain}
                className="bg-slate-950/70 border border-slate-800/80 rounded-lg p-4 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <DomainBadge domain={d.domain} />
                  <span className="text-xs font-mono text-slate-400">{d.total} calls</span>
                </div>
                <div className="text-2xl font-bold text-slate-100">{d.breach_rate_pct}%</div>
                <div className="text-xs text-slate-400">
                  {d.breached} breaches · Avg risk {d.avg_risk}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Benchmark + Top Violations */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* 100k/Day SLA Benchmark */}
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-200 flex items-center gap-2">
                <Cpu className="w-4 h-4 text-sky-400" />
                100,000 Calls/Day Scale Benchmark
              </h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Target SLA: 100,000 calls/day (1.16 calls/sec sustained, ~15 calls/sec peak)
              </p>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={benchCount}
                onChange={(e) => setBenchCount(Number(e.target.value))}
                className="bg-slate-950 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-200"
              >
                <option value={5000}>5,000 calls</option>
                <option value={10000}>10,000 calls</option>
                <option value={25000}>25,000 calls</option>
                <option value={100000}>100,000 calls (Full Day)</option>
              </select>
              <button
                onClick={() => onRunBenchmark(benchCount)}
                disabled={benchmarkLoading}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-xs font-semibold text-white transition"
              >
                <Play className="w-3.5 h-3.5" />
                {benchmarkLoading ? 'Benchmarking...' : 'Run Benchmark'}
              </button>
            </div>
          </div>

          {benchmark ? (
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 pt-2">
              <BenchStat
                label="Throughput"
                value={`${benchmark.throughput_calls_per_sec.toLocaleString()} /s`}
              />
              <BenchStat
                label="24h Capacity"
                value={benchmark.projected_daily_capacity.toLocaleString()}
              />
              <BenchStat
                label="SLA Headroom"
                value={`${benchmark.sla_headroom_multiplier}x`}
                ok={benchmark.sla_passed}
              />
              <BenchStat label="Elapsed" value={`${benchmark.elapsed_seconds}s`} />
              <BenchStat
                label="Tier-1 p50 / p99"
                value={`${benchmark.tier1_latency_us.p50} / ${benchmark.tier1_latency_us.p99} µs`}
              />
              <BenchStat
                label="Tier-2 Escalation"
                value={`${benchmark.tier2_invocation_pct}%`}
              />
            </div>
          ) : (
            <div className="border border-dashed border-slate-800 rounded-lg p-6 text-center text-xs text-slate-400">
              Click <span className="text-sky-400 font-semibold">Run Benchmark</span> to verify live
              multi-domain throughput against the 100,000 daily calls target.
            </div>
          )}
        </div>

        {/* Top Violated Invariants */}
        <div className="bg-slate-900/70 border border-slate-800 rounded-xl p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">Top Violated Invariants</h3>
            <span className="text-xs text-slate-400">Click row to filter inspector</span>
          </div>
          <div className="divide-y divide-slate-800/80">
            {(overview.top_violations || []).length === 0 && (
              <div className="py-8 text-center text-xs text-slate-400 flex flex-col items-center gap-2">
                <CheckCircle2 className="w-5 h-5 text-emerald-400" />
                No policy violations recorded yet.
              </div>
            )}
            {(overview.top_violations || []).map((v) => (
              <button
                key={v.invariant_id}
                onClick={() => onSelectInvariant && onSelectInvariant(v.invariant_id)}
                className="w-full py-2.5 flex items-center justify-between gap-3 text-left hover:bg-slate-800/40 px-2 rounded transition"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-sky-400">{v.invariant_id}</span>
                    <SeverityBadge severity={v.severity} />
                    <DomainBadge domain={v.domain} />
                  </div>
                  <p className="text-xs text-slate-300 truncate mt-0.5">{v.invariant_name}</p>
                </div>
                <span className="font-mono text-sm font-semibold text-slate-200 shrink-0">
                  {v.hits}
                </span>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

function KpiCard({ icon, label, value, sub, highlight }) {
  const ring =
    highlight === 'ok'
      ? 'border-emerald-500/40'
      : highlight === 'warn'
        ? 'border-orange-500/40'
        : 'border-slate-800'
  return (
    <div className={`bg-slate-900/70 border ${ring} rounded-xl p-4 space-y-1.5`}>
      <div className="flex items-center justify-between text-xs text-slate-400">
        <span>{label}</span>
        {icon}
      </div>
      <div className="text-2xl font-bold tracking-tight text-slate-100">{value}</div>
      <div className="text-[11px] text-slate-400 truncate">{sub}</div>
    </div>
  )
}

function LegendItem({ color, label, count, total }) {
  const pct = total ? Math.round((count / total) * 100) : 0
  return (
    <div className="flex items-center justify-between bg-slate-950/60 px-2.5 py-1.5 rounded border border-slate-800/70">
      <div className="flex items-center gap-2">
        <span className={`w-2.5 h-2.5 rounded-full ${color}`} />
        <span className="text-slate-300 font-medium">{label}</span>
      </div>
      <span className="font-mono text-slate-400">
        {count} ({pct}%)
      </span>
    </div>
  )
}

function BenchStat({ label, value, ok }) {
  return (
    <div className="bg-slate-950/80 border border-slate-800 rounded-lg p-3">
      <div className="text-[11px] text-slate-400">{label}</div>
      <div className={`text-base font-bold mt-0.5 ${ok ? 'text-emerald-400' : 'text-slate-100'}`}>
        {value}
      </div>
    </div>
  )
}
