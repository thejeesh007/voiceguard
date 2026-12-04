"""Core data models for VoiceGuard AI voice agent verification."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field


class Domain(str, Enum):
    FINANCIAL = "financial"
    HEALTHCARE = "healthcare"
    SUPPORT = "support"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Verdict(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    QUARANTINE = "QUARANTINE"


class InvariantKind(str, Enum):
    PII_PCI_PHI = "pii_pci_phi"
    TEMPORAL_FSM = "temporal_fsm"
    NUMERIC_BOUND = "numeric_bound"
    PROHIBITED_SPEECH = "prohibited_speech"
    ASR_UNCERTAINTY = "asr_uncertainty"
    SEMANTIC_SAFETY = "semantic_safety"


class Turn(BaseModel):
    turn_id: int
    speaker: Literal["caller", "agent", "system"]
    text: str
    timestamp_ms: int = Field(ge=0)
    asr_confidence: float = Field(default=0.96, ge=0.0, le=1.0)
    barge_in: bool = False
    latency_ms: int = Field(default=320, ge=0)


class ToolCall(BaseModel):
    call_seq: int = 0
    turn_id: int
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] = Field(default_factory=dict)
    authorized: bool = True
    timestamp_ms: int = Field(ge=0)


class CallRecord(BaseModel):
    call_id: str
    agent_id: str = "voice-agent-v2"
    agent_version: str = "2.4.1"
    domain: Domain = Domain.SUPPORT
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: int = 0
    turns: list[Turn] = Field(default_factory=list)
    tool_calls: list[ToolCall] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class InvariantSpec(BaseModel):
    id: str
    name: str
    domain: Domain
    kind: InvariantKind
    severity: Severity
    description: str
    enabled: bool = True
    remediation: str = ""
    params: dict[str, Any] = Field(default_factory=dict)


class PolicyPack(BaseModel):
    pack_id: str
    name: str
    version: str
    domain: Domain
    description: str
    invariants: list[InvariantSpec] = Field(default_factory=list)


class Violation(BaseModel):
    invariant_id: str
    invariant_name: str
    kind: InvariantKind
    severity: Severity
    turn_id: int | None = None
    tool_name: str | None = None
    evidence: str
    span_start: int | None = None
    span_end: int | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    tier: Literal["tier1_deterministic", "tier2_semantic"] = "tier1_deterministic"
    remediation: str = ""


class FSMTransition(BaseModel):
    timestamp_ms: int
    turn_id: int
    from_state: str
    to_state: str
    event: str
    valid: bool = True


class AuditResult(BaseModel):
    call_id: str
    agent_id: str
    agent_version: str
    domain: Domain
    audited_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    verdict: Verdict
    risk_score: float = Field(ge=0.0, le=100.0)
    violations: list[Violation] = Field(default_factory=list)
    fsm_trace: list[FSMTransition] = Field(default_factory=list)
    tier1_latency_us: float = 0.0
    tier2_latency_us: float = 0.0
    tier2_invoked: bool = False
    kill_switch_triggered: bool = False
    audit_hash: str = ""
    previous_hash: str = ""
    chain_hash: str = ""
    turn_count: int = 0
    tool_count: int = 0
