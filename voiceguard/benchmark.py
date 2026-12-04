"""High-scale throughput & latency benchmark for 100,000+ daily calls SLA verification."""

from __future__ import annotations

import time
from typing import Any

import numpy as np

from .models import Verdict
from .pipeline import AuditPipeline
from .simulator import generate_traffic_mix

TARGET_DAILY_CALLS = 100_000
TARGET_AVG_CPS = TARGET_DAILY_CALLS / 86_400.0  # 1.1574 calls/sec


def run_throughput_benchmark(
    pipeline: AuditPipeline,
    total_calls: int = 10_000,
    breach_ratio: float = 0.12,
    seed: int = 42,
    template_pool_size: int = 250,
) -> dict[str, Any]:
    """
    Benchmark Tier-1 + selective Tier-2 verification over `total_calls` calls.
    Uses a pre-built template pool of realistic multi-domain calls so timing measures
    pure verification throughput rather than Python random string generation overhead.
    """
    pool = generate_traffic_mix(count=template_pool_size, breach_ratio=breach_ratio, seed=seed)

    tier1_latencies: list[float] = []
    tier2_latencies: list[float] = []
    verdict_counts = {v.value: 0 for v in Verdict}
    tier2_count = 0

    t_start = time.perf_counter()
    for idx in range(total_calls):
        call = pool[idx % template_pool_size]
        res = pipeline.verify_sync(call, run_tier2=True)
        tier1_latencies.append(res.tier1_latency_us)
        if res.tier2_invoked:
            tier2_count += 1
            tier2_latencies.append(res.tier2_latency_us)
        verdict_counts[res.verdict.value] += 1
    elapsed_s = max(time.perf_counter() - t_start, 1e-6)

    cps = total_calls / elapsed_s
    projected_daily = int(cps * 86_400)
    sla_headroom_x = round(cps / TARGET_AVG_CPS, 1)

    report = {
        "total_calls": total_calls,
        "elapsed_seconds": round(elapsed_s, 3),
        "throughput_calls_per_sec": round(cps, 1),
        "projected_daily_capacity": projected_daily,
        "target_daily_calls": TARGET_DAILY_CALLS,
        "benchmark_mode": "synthetic_single_process",
        "data_source": "prebuilt_template_pool",
        "template_pool_size": template_pool_size,
        "persistence_enabled": False,
        "api_enabled": False,
        "production_capacity_verified": False,
        "sla_headroom_multiplier": sla_headroom_x,
        "sla_passed": projected_daily >= TARGET_DAILY_CALLS,
        "tier2_invocation_pct": round((tier2_count / total_calls) * 100, 2),
        "verdicts": verdict_counts,
        "tier1_latency_us": {
            "p50": round(float(np.percentile(tier1_latencies, 50)), 2),
            "p95": round(float(np.percentile(tier1_latencies, 95)), 2),
            "p99": round(float(np.percentile(tier1_latencies, 99)), 2),
        },
        "tier2_latency_us": {
            "p50": round(float(np.percentile(tier2_latencies, 50)), 2) if tier2_latencies else 0.0,
            "p95": round(float(np.percentile(tier2_latencies, 95)), 2) if tier2_latencies else 0.0,
        },
    }
    pipeline.last_benchmark = report
    return report
