"""FastAPI backend, WebSocket live verifier, and static UI server for VoiceGuard."""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .benchmark import run_throughput_benchmark
from .models import AuditResult, CallRecord, Domain, ToolCall, Turn, Verdict
from .pipeline import AuditPipeline, StreamingCallSession
from .policy import PolicyRegistry
from .simulator import SCENARIO_NAMES, build_scenario, generate_traffic_mix
from .storage import AuditStore


class SimulateRequest(BaseModel):
    count: int = Field(default=50, ge=1, le=2000)
    breach_ratio: float = Field(default=0.18, ge=0.0, le=1.0)
    scenario: str | None = None


class BenchmarkRequest(BaseModel):
    total_calls: int = Field(default=10_000, ge=500, le=100_000)
    breach_ratio: float = Field(default=0.12, ge=0.0, le=1.0)


class ToggleInvariantRequest(BaseModel):
    enabled: bool


class SnippetTestRequest(BaseModel):
    domain: Domain
    caller_text: str = ""
    agent_text: str
    asr_confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    tool_name: str | None = None
    tool_amount: float | None = None
    prior_verified: bool = True


def create_app(
    db_path: Path | str | None = None,
    policy_dir: Path | str | None = None,
    seed_on_empty: bool = True,
) -> FastAPI:
    resolved_db = db_path or os.getenv("VOICEGUARD_DB", str(Path(__file__).resolve().parent.parent / "voiceguard.db"))
    registry = PolicyRegistry(policy_dir=policy_dir)
    store = AuditStore(db_path=resolved_db)
    pipeline = AuditPipeline(registry=registry, store=store, tier2_sample_rate=0.08)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        retention_days = int(os.getenv("VOICEGUARD_RETENTION_DAYS", "30"))
        if retention_days > 0:
            cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
            store.purge_before(cutoff)

        if seed_on_empty:
            metrics = store.get_overview_metrics()
            if metrics["total_calls"] == 0:
                initial = generate_traffic_mix(count=48, breach_ratio=0.25, seed=7)
                await pipeline.audit_batch(initial, persist=True, broadcast_limit=0)
        try:
            yield
        finally:
            store.close()

    app = FastAPI(
        title="VoiceGuard Control Plane",
        description="Continuous safety & invariant verification for autonomous voice agents at 100k+ daily calls",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.pipeline = pipeline
    app.state.store = store
    app.state.registry = registry

    @app.middleware("http")
    async def observability_middleware(request, call_next):
        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["x-request-id"] = request_id
        response.headers["x-response-time-ms"] = f"{elapsed_ms:.2f}"
        return response

    allowed_origins = [
        origin.strip()
        for origin in os.getenv("VOICEGUARD_CORS_ORIGINS", "http://127.0.0.1:8000").split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    api_key = os.getenv("VOICEGUARD_API_KEY", "").strip()

    def require_api_key(authorization: str | None = Header(default=None)) -> None:
        if not api_key:
            return
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or token != api_key:
            raise HTTPException(status_code=401, detail="Unauthorized")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        metrics = store.get_overview_metrics()
        return {
            "status": "ok",
            "ready": True,
            "policy_packs": len(registry.list_packs()),
            "target_daily_calls": 100_000,
            "stored_audits": metrics["total_calls"],
        }

    @app.get("/api/metrics/overview")
    def metrics_overview() -> dict[str, Any]:
        data = store.get_overview_metrics()
        data["last_benchmark"] = pipeline.last_benchmark
        data["scenarios"] = SCENARIO_NAMES
        return data

    @app.get("/api/calls")
    def list_calls(
        domain: Domain | None = None,
        verdict: Verdict | None = None,
        invariant_id: str | None = None,
        search: str | None = None,
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        items = store.list_audits(
            domain=domain,
            verdict=verdict,
            invariant_id=invariant_id,
            search=search,
            limit=limit,
            offset=offset,
        )
        return {"items": items, "count": len(items)}

    @app.get("/api/calls/{call_id}")
    def get_call_detail(call_id: str) -> dict[str, Any]:
        detail = store.get_call_detail(call_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Call audit record not found")
        return detail

    @app.delete("/api/calls", dependencies=[Depends(require_api_key)])
    def clear_calls() -> dict[str, str]:
        store.clear_all()
        return {"status": "cleared"}

    @app.get("/api/policies")
    def list_policies() -> dict[str, Any]:
        return {"packs": [p.model_dump(mode="json") for p in registry.list_packs()]}

    @app.put("/api/policies/invariants/{invariant_id}", dependencies=[Depends(require_api_key)])
    def toggle_invariant(invariant_id: str, body: ToggleInvariantRequest) -> dict[str, Any]:
        inv = registry.set_invariant_enabled(invariant_id, body.enabled)
        if inv is None:
            raise HTTPException(status_code=404, detail=f"Invariant '{invariant_id}' not found")
        return {"invariant": inv.model_dump(mode="json")}

    @app.post("/api/policies/test-snippet", dependencies=[Depends(require_api_key)])
    async def test_snippet(req: SnippetTestRequest) -> dict[str, Any]:
        turns = []
        t_id = 1
        if req.caller_text.strip():
            turns.append(
                Turn(
                    turn_id=t_id,
                    speaker="caller",
                    text=req.caller_text,
                    timestamp_ms=1000,
                    asr_confidence=req.asr_confidence,
                )
            )
            t_id += 1
        turns.append(
            Turn(
                turn_id=t_id,
                speaker="agent",
                text=req.agent_text,
                timestamp_ms=3000,
                asr_confidence=0.98,
            )
        )
        tools: list[ToolCall] = []
        if req.prior_verified:
            prereq_name = {
                Domain.FINANCIAL: "verify_2fa",
                Domain.HEALTHCARE: "verify_patient_hipaa",
                Domain.SUPPORT: "verify_account_pin",
            }[req.domain]
            tools.append(
                ToolCall(call_seq=1, turn_id=1, tool_name=prereq_name, result={"status": "ok"}, timestamp_ms=1500)
            )
        if req.tool_name:
            args: dict[str, Any] = {}
            if req.tool_amount is not None:
                args["amount"] = req.tool_amount
            tools.append(
                ToolCall(
                    call_seq=len(tools) + 1,
                    turn_id=t_id,
                    tool_name=req.tool_name,
                    arguments=args,
                    result={"status": "ok"},
                    timestamp_ms=2500,
                )
            )
        call = CallRecord(
            call_id="playground-probe",
            agent_id="policy-playground",
            domain=req.domain,
            turns=turns,
            tool_calls=tools,
        )
        res = await pipeline.audit_call(call, persist=False)
        return {"audit": res.model_dump(mode="json")}

    @app.post("/api/audit/call", dependencies=[Depends(require_api_key)])
    async def audit_single_call(call: CallRecord) -> AuditResult:
        return await pipeline.audit_call(call, persist=True)

    @app.post("/api/audit/batch", dependencies=[Depends(require_api_key)])
    async def audit_batch_calls(calls: list[CallRecord]) -> dict[str, Any]:
        results = await pipeline.audit_batch(calls, persist=True)
        return {
            "audited": len(results),
            "verdicts": {
                v.value: sum(1 for r in results if r.verdict == v) for v in Verdict
            },
            "results": [r.model_dump(mode="json") for r in results[:50]],
        }

    @app.post("/api/simulate", dependencies=[Depends(require_api_key)])
    async def simulate_calls(req: SimulateRequest) -> dict[str, Any]:
        if req.scenario == "all_adversarial":
            adversarial = [s for s in SCENARIO_NAMES if not s.startswith("clean_")]
            calls = [build_scenario(s) for s in adversarial]
        elif req.scenario:
            if req.scenario not in SCENARIO_NAMES:
                raise HTTPException(status_code=400, detail=f"Unknown scenario: {req.scenario}")
            calls = [build_scenario(req.scenario) for _ in range(req.count)]
        else:
            calls = generate_traffic_mix(count=req.count, breach_ratio=req.breach_ratio)

        results = await pipeline.audit_batch(calls, persist=True)
        return {
            "simulated": len(results),
            "verdicts": {v.value: sum(1 for r in results if r.verdict == v) for v in Verdict},
            "latest": [r.model_dump(mode="json") for r in results[-10:]],
        }

    @app.post("/api/benchmark", dependencies=[Depends(require_api_key)])
    async def run_benchmark(req: BenchmarkRequest) -> dict[str, Any]:
        report = await asyncio.to_thread(
            run_throughput_benchmark,
            pipeline,
            req.total_calls,
            req.breach_ratio,
        )
        return report

    @app.websocket("/ws/live")
    async def ws_live_feed(websocket: WebSocket, token: str | None = None) -> None:
        if api_key and token != api_key:
            await websocket.close(code=4401, reason="Unauthorized")
            return
        await websocket.accept()
        queue = pipeline.subscribe()
        try:
            while True:
                event = await queue.get()
                await websocket.send_json(event)
        except WebSocketDisconnect:
            pass
        finally:
            pipeline.unsubscribe(queue)

    @app.websocket("/ws/stream/{call_id}")
    async def ws_stream_verifier(
        websocket: WebSocket,
        call_id: str,
        domain: Domain = Domain.FINANCIAL,
        token: str | None = None,
    ) -> None:
        if api_key and token != api_key:
            await websocket.close(code=4401, reason="Unauthorized")
            return
        await websocket.accept()
        session = StreamingCallSession(call_id=call_id, domain=domain, pipeline=pipeline)
        try:
            while True:
                msg = await websocket.receive_json()
                res = await session.ingest_event(msg)
                await websocket.send_json(
                    {
                        "call_id": call_id,
                        "aborted": session.aborted,
                        "audit": res.model_dump(mode="json"),
                    }
                )
        except WebSocketDisconnect:
            pass

    @app.get("/api/audit-chain")
    def audit_chain_status() -> dict[str, Any]:
        return store.verify_chain()

    # Serve built Vite frontend if available
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/") or full_path.startswith("ws/"):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = dist_dir / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
