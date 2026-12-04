import React from 'react'

const VERDICT_STYLES = {
  PASS: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  WARN: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  FAIL: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
  QUARANTINE: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
}

const SEVERITY_STYLES = {
  low: 'bg-slate-700/60 text-slate-300 border-slate-600',
  medium: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  high: 'bg-orange-500/15 text-orange-300 border-orange-500/30',
  critical: 'bg-rose-500/20 text-rose-300 border-rose-500/40',
}

const DOMAIN_STYLES = {
  financial: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  healthcare: 'bg-teal-500/15 text-teal-300 border-teal-500/30',
  support: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
}

export function VerdictBadge({ verdict }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-semibold border ${
        VERDICT_STYLES[verdict] || VERDICT_STYLES.PASS
      }`}
    >
      {verdict}
    </span>
  )
}

export function SeverityBadge({ severity }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold uppercase tracking-wide border ${
        SEVERITY_STYLES[severity] || SEVERITY_STYLES.medium
      }`}
    >
      {severity}
    </span>
  )
}

export function DomainBadge({ domain }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium capitalize border ${
        DOMAIN_STYLES[domain] || DOMAIN_STYLES.support
      }`}
    >
      {domain}
    </span>
  )
}
