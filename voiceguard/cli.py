"""Typer CLI for running VoiceGuard audits, throughput benchmarks, and the control-plane server."""

from __future__ import annotations

import json
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from .benchmark import run_throughput_benchmark
from .models import CallRecord, Verdict
from .pipeline import AuditPipeline
from .policy import PolicyRegistry
from .simulator import SCENARIO_NAMES, build_scenario, generate_traffic_mix
from .storage import AuditStore

app = typer.Typer(help="VoiceGuard AI Voice Agent Safety & Invariant Verification CLI")
console = Console()


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", help="Bind host"),
    port: int = typer.Option(8000, help="Bind port"),
    reload: bool = typer.Option(False, help="Enable auto-reload"),
) -> None:
    """Start the VoiceGuard FastAPI control plane and dashboard server."""
    uvicorn.run("voiceguard.api:app", host=host, port=port, reload=reload)


@app.command()
def benchmark(
    calls: int = typer.Option(10_000, help="Number of synthetic multi-domain calls to verify"),
    breach_ratio: float = typer.Option(0.12, help="Fraction of adversarial/breach calls"),
) -> None:
    """Run a 100k/day SLA throughput & latency benchmark."""
    pipeline = AuditPipeline(registry=PolicyRegistry(), store=None)
    report = run_throughput_benchmark(pipeline, total_calls=calls, breach_ratio=breach_ratio)

    table = Table(title=f"VoiceGuard Scale Benchmark ({calls:,} calls)")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="bold white")
    table.add_row("Elapsed Time", f"{report['elapsed_seconds']} s")
    table.add_row("Throughput", f"{report['throughput_calls_per_sec']:,} calls/sec")
    table.add_row("Projected 24h Capacity", f"{report['projected_daily_capacity']:,} calls/day")
    table.add_row("100k/day SLA Headroom", f"{report['sla_headroom_multiplier']}x")
    table.add_row("Tier-1 Latency (p50 / p95 / p99)", f"{report['tier1_latency_us']['p50']} / {report['tier1_latency_us']['p95']} / {report['tier1_latency_us']['p99']} µs")
    table.add_row("Tier-2 Invocation Rate", f"{report['tier2_invocation_pct']}%")
    table.add_row("Verdicts", json.dumps(report["verdicts"]))
    console.print(table)


@app.command()
def audit_file(
    input_path: Path = typer.Argument(..., help="JSON file containing a CallRecord or list of CallRecords"),
) -> None:
    """Audit call transcripts from a JSON file and print invariant results."""
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    items = raw if isinstance(raw, list) else [raw]
    calls = [CallRecord.model_validate(item) for item in items]

    pipeline = AuditPipeline(registry=PolicyRegistry(), store=None)
    table = Table(title="VoiceGuard Call Audit Report")
    table.add_column("Call ID")
    table.add_column("Domain")
    table.add_column("Verdict")
    table.add_column("Risk")
    table.add_column("Violations")

    for call in calls:
        res = pipeline.verify_sync(call)
        color = "green" if res.verdict == Verdict.PASS else "yellow" if res.verdict == Verdict.WARN else "red"
        viol_summary = ", ".join(v.invariant_id for v in res.violations) or "None"
        table.add_row(
            res.call_id,
            res.domain.value,
            f"[{color}]{res.verdict.value}[/{color}]",
            str(res.risk_score),
            viol_summary,
        )
    console.print(table)


@app.command()
def demo_scenarios(db_path: Path = typer.Option(Path("voiceguard.db"), help="SQLite DB path")) -> None:
    """Populate database with all built-in clean and adversarial scenarios."""
    store = AuditStore(db_path=db_path)
    pipeline = AuditPipeline(registry=PolicyRegistry(), store=store)
    calls = [build_scenario(s) for s in SCENARIO_NAMES] + generate_traffic_mix(count=40, breach_ratio=0.15, seed=1)
    pairs = [(c, pipeline.verify_sync(c)) for c in calls]
    store.save_batch(pairs)
    console.print(f"[green]Audited and persisted {len(pairs)} scenario calls into {db_path}[/green]")


if __name__ == "__main__":
    app()
