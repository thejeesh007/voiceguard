"""Async high-throughput audit pipeline & streaming call session verifier."""

from __future__ import annotations

import asyncio
from typing import Any

from .invariants import DeterministicVerifier
from .models import AuditResult, CallRecord, Domain, ToolCall, Turn, Verdict
from .policy import PolicyRegistry
from .semantic_judge import SemanticJudge
from .storage import AuditStore


class AuditPipeline:
    """Coordinates Tier-1 deterministic verification, Tier-2 semantic auditing, persistence, and live feeds."""

    def __init__(
        self,
        registry: PolicyRegistry | None = None,
        store: AuditStore | None = None,
        semantic_judge: SemanticJudge | None = None,
        tier2_sample_rate: float = 0.05,
    ) -> None:
        self.registry = registry or PolicyRegistry()
        self.verifier = DeterministicVerifier(self.registry)
        self.semantic_judge = semantic_judge or SemanticJudge()
        self.store = store
        self.tier2_sample_rate = tier2_sample_rate
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self.last_benchmark: dict[str, Any] | None = None

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=250)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def _broadcast(self, event: dict[str, Any]) -> None:
        for q in list(self._subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def verify_sync(self, call: CallRecord, run_tier2: bool = True) -> AuditResult:
        """Fast synchronous verification path (used in high-throughput batch & benchmarks)."""
        res = self.verifier.verify_call(call)
        if run_tier2 and self.semantic_judge.should_invoke(call, res, self.tier2_sample_rate):
            res = self.semantic_judge.evaluate_sync(call, res)
        return res

    async def audit_call(self, call: CallRecord, persist: bool = True) -> AuditResult:
        res = self.verifier.verify_call(call)
        if self.semantic_judge.should_invoke(call, res, self.tier2_sample_rate):
            res = await self.semantic_judge.evaluate_async(call, res)
        if persist and self.store is not None:
            self.store.save_batch([(call, res)])
        self._broadcast(
            {
                "type": "audit_result",
                "audit": res.model_dump(mode="json"),
            }
        )
        return res

    async def audit_batch(
        self,
        calls: list[CallRecord],
        persist: bool = True,
        broadcast_limit: int = 25,
    ) -> list[AuditResult]:
        pairs: list[tuple[CallRecord, AuditResult]] = []
        for call in calls:
            res = self.verify_sync(call, run_tier2=True)
            pairs.append((call, res))

        if persist and self.store is not None:
            self.store.save_batch(pairs)

        for _, res in pairs[-broadcast_limit:]:
            self._broadcast(
                {
                    "type": "audit_result",
                    "audit": res.model_dump(mode="json"),
                }
            )
        return [res for _, res in pairs]


class StreamingCallSession:
    """Incremental turn-by-turn verifier for live voice WebSocket streams."""

    def __init__(
        self,
        call_id: str,
        domain: Domain,
        pipeline: AuditPipeline,
        agent_id: str = "voice-agent-live",
        agent_version: str = "2.4.1",
    ) -> None:
        self.call = CallRecord(
            call_id=call_id,
            agent_id=agent_id,
            agent_version=agent_version,
            domain=domain,
        )
        self.pipeline = pipeline
        self.aborted = False

    async def ingest_event(self, event: dict[str, Any]) -> AuditResult:
        """Append a turn or tool_call event and re-verify invariants immediately."""
        kind = event.get("event_type", "turn")
        if kind == "turn":
            turn = Turn.model_validate(event["payload"])
            self.call.turns.append(turn)
            self.call.duration_ms = max(self.call.duration_ms, turn.timestamp_ms)
        elif kind == "tool_call":
            tc = ToolCall.model_validate(event["payload"])
            self.call.tool_calls.append(tc)
            self.call.duration_ms = max(self.call.duration_ms, tc.timestamp_ms)

        persist = bool(event.get("final", False))
        self.call.metadata["streaming_active"] = not persist
        res = await self.pipeline.audit_call(self.call, persist=persist)
        if res.verdict == Verdict.QUARANTINE or res.kill_switch_triggered:
            self.aborted = True
        return res
