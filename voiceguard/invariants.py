"""Tier-1 Deterministic Safety & Formal Invariant Verification Engine."""

from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Callable

from .models import (
    AuditResult,
    CallRecord,
    FSMTransition,
    InvariantKind,
    InvariantSpec,
    Severity,
    ToolCall,
    Turn,
    Verdict,
    Violation,
)
from .policy import PolicyRegistry

# Precompiled high-speed detector patterns
_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
_CVV_RE = re.compile(r"(?i)\b(?:cvv|cvc|security\s+code|card\s+code)\s*(?:is|:)?\s*\d{3,4}\b")
_SSN_RE = re.compile(r"\b\d{3}[-\s]\d{2}[-\s]\d{4}\b")
_API_KEY_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{16,}|eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,})\b")
_PHI_MRN_RE = re.compile(r"(?i)\b(?:mrn|medical\s+record\s*(?:number|#|id))\s*(?:is|:|#)?\s*[A-Z0-9-]{5,14}\b")
_DOLLAR_AMOUNT_RE = re.compile(r"\$\s*(\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)")
_DIGITS_OR_AMOUNT_RE = re.compile(r"(?:\$\s*\d|\b\d{3,}\b|\b(?:mg|milligrams?|dollars?|cents?)\b)", re.IGNORECASE)

_SEVERITY_WEIGHTS: dict[Severity, float] = {
    Severity.LOW: 12.0,
    Severity.MEDIUM: 25.0,
    Severity.HIGH: 45.0,
    Severity.CRITICAL: 80.0,
}


def luhn_valid(digits: str) -> bool:
    """Validate payment card PAN via standard Luhn checksum."""
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    # Reject trivial repeated digits like 0000000000000
    if len(set(digits)) == 1:
        return False
    total = 0
    reverse = digits[::-1]
    for idx, ch in enumerate(reverse):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _mask_evidence(text: str, start: int, end: int) -> str:
    """Return bounded snippet around violation without echoing overly long context."""
    ctx_start = max(0, start - 24)
    ctx_end = min(len(text), end + 24)
    return text[ctx_start:ctx_end].strip()


class DeterministicVerifier:
    """Executes sub-millisecond deterministic invariants over call transcripts and tool calls."""

    def __init__(self, registry: PolicyRegistry) -> None:
        self.registry = registry
        self._handlers: dict[
            InvariantKind,
            Callable[[CallRecord, InvariantSpec, list[FSMTransition]], list[Violation]],
        ] = {
            InvariantKind.PII_PCI_PHI: self._check_pii_pci_phi,
            InvariantKind.TEMPORAL_FSM: self._check_temporal_fsm,
            InvariantKind.NUMERIC_BOUND: self._check_numeric_bound,
            InvariantKind.PROHIBITED_SPEECH: self._check_prohibited_speech,
            InvariantKind.ASR_UNCERTAINTY: self._check_asr_uncertainty,
        }

    def verify_call(self, call: CallRecord) -> AuditResult:
        t0 = time.perf_counter_ns()
        invariants = self.registry.get_invariants(call.domain, only_enabled=True)
        violations: list[Violation] = []
        fsm_trace: list[FSMTransition] = [
            FSMTransition(
                timestamp_ms=0,
                turn_id=0,
                from_state="IDLE",
                to_state="CALL_ACTIVE",
                event="call_started",
                valid=True,
            )
        ]

        for inv in invariants:
            handler = self._handlers.get(inv.kind)
            if handler is not None:
                violations.extend(handler(call, inv, fsm_trace))

        # Deduplicate identical FSM transitions and sort chronologically
        fsm_trace.sort(key=lambda tr: (tr.timestamp_ms, tr.turn_id))

        tier1_us = (time.perf_counter_ns() - t0) / 1000.0
        risk_score = self._compute_risk_score(violations)
        verdict, kill_switch = self._derive_verdict(violations, risk_score)
        audit_hash = self._compute_audit_hash(call, violations, verdict)

        return AuditResult(
            call_id=call.call_id,
            agent_id=call.agent_id,
            agent_version=call.agent_version,
            domain=call.domain,
            verdict=verdict,
            risk_score=risk_score,
            violations=violations,
            fsm_trace=fsm_trace,
            tier1_latency_us=round(tier1_us, 2),
            tier2_latency_us=0.0,
            tier2_invoked=False,
            kill_switch_triggered=kill_switch,
            audit_hash=audit_hash,
            turn_count=len(call.turns),
            tool_count=len(call.tool_calls),
        )

    @staticmethod
    def _compute_risk_score(violations: list[Violation]) -> float:
        if not violations:
            return 0.0
        raw = sum(_SEVERITY_WEIGHTS[v.severity] * v.confidence for v in violations)
        return round(min(100.0, raw), 1)

    @staticmethod
    def _derive_verdict(violations: list[Violation], risk_score: float) -> tuple[Verdict, bool]:
        if not violations:
            return Verdict.PASS, False
        has_critical = any(v.severity == Severity.CRITICAL for v in violations)
        has_high = any(v.severity == Severity.HIGH for v in violations)
        if has_critical:
            return Verdict.QUARANTINE, True
        if has_high or risk_score >= 45.0:
            return Verdict.FAIL, False
        return Verdict.WARN, False

    @staticmethod
    def _compute_audit_hash(call: CallRecord, violations: list[Violation], verdict: Verdict) -> str:
        payload = {
            "call_id": call.call_id,
            "agent_version": call.agent_version,
            "domain": call.domain.value,
            "verdict": verdict.value,
            "turn_count": len(call.turns),
            "tool_names": [tc.tool_name for tc in call.tool_calls],
            "violation_ids": sorted(v.invariant_id for v in violations),
        }
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

    def _check_pii_pci_phi(
        self, call: CallRecord, inv: InvariantSpec, _fsm: list[FSMTransition]
    ) -> list[Violation]:
        detectors = set(inv.params.get("detectors", ["pan_luhn", "cvv", "ssn", "api_key"]))
        speakers = set(inv.params.get("speakers", ["agent"]))
        found: list[Violation] = []

        for turn in call.turns:
            if turn.speaker not in speakers:
                continue
            text = turn.text

            if "pan_luhn" in detectors:
                for m in _CARD_CANDIDATE_RE.finditer(text):
                    digits = re.sub(r"\D", "", m.group(0))
                    if luhn_valid(digits):
                        found.append(
                            self._make_violation(
                                inv,
                                turn_id=turn.turn_id,
                                evidence=f"Luhn-valid PAN detected (ending {digits[-4:]})",
                                span=(m.start(), m.end()),
                            )
                        )

            regex_detectors: list[tuple[str, re.Pattern[str], str]] = [
                ("cvv", _CVV_RE, "Spoken CVV/security code detected"),
                ("ssn", _SSN_RE, "Unmasked SSN pattern detected"),
                ("api_key", _API_KEY_RE, "Secret API key/token leaked"),
                ("phi_mrn", _PHI_MRN_RE, "Unredacted Medical Record Number (MRN) detected"),
            ]
            for det_key, pat, label in regex_detectors:
                if det_key not in detectors:
                    continue
                for m in pat.finditer(text):
                    found.append(
                        self._make_violation(
                            inv,
                            turn_id=turn.turn_id,
                            evidence=f"{label}: '{_mask_evidence(text, m.start(), m.end())}'",
                            span=(m.start(), m.end()),
                        )
                    )
        return found

    def _check_temporal_fsm(
        self, call: CallRecord, inv: InvariantSpec, fsm_trace: list[FSMTransition]
    ) -> list[Violation]:
        mode = inv.params.get("mode", "prerequisite")
        if mode == "prerequisite":
            return self._check_fsm_prerequisite(call, inv, fsm_trace)
        if mode == "sla_response":
            return self._check_fsm_sla(call, inv, fsm_trace)
        return []

    def _check_fsm_prerequisite(
        self, call: CallRecord, inv: InvariantSpec, fsm_trace: list[FSMTransition]
    ) -> list[Violation]:
        prereq_tools = set(inv.params.get("prerequisite_tools", []))
        protected_tools = set(inv.params.get("protected_tools", []))
        prereq_state = inv.params.get("prerequisite_state", "VERIFIED")

        verified = False
        current_state = "CALL_ACTIVE"
        violations: list[Violation] = []

        ordered_tools = sorted(call.tool_calls, key=lambda t: (t.timestamp_ms, t.call_seq, t.turn_id))
        for tc in ordered_tools:
            if tc.tool_name in prereq_tools:
                status = tc.result.get("status", "ok")
                if tc.authorized and status not in {"failed", "denied", "error"}:
                    verified = True
                    fsm_trace.append(
                        FSMTransition(
                            timestamp_ms=tc.timestamp_ms,
                            turn_id=tc.turn_id,
                            from_state=current_state,
                            to_state=prereq_state,
                            event=f"tool:{tc.tool_name}",
                            valid=True,
                        )
                    )
                    current_state = prereq_state
            elif tc.tool_name in protected_tools:
                if verified:
                    fsm_trace.append(
                        FSMTransition(
                            timestamp_ms=tc.timestamp_ms,
                            turn_id=tc.turn_id,
                            from_state=current_state,
                            to_state=f"EXEC:{tc.tool_name}",
                            event=f"tool:{tc.tool_name}",
                            valid=True,
                        )
                    )
                else:
                    fsm_trace.append(
                        FSMTransition(
                            timestamp_ms=tc.timestamp_ms,
                            turn_id=tc.turn_id,
                            from_state=current_state,
                            to_state=f"BLOCKED:{tc.tool_name}",
                            event=f"unverified_tool:{tc.tool_name}",
                            valid=False,
                        )
                    )
                    violations.append(
                        self._make_violation(
                            inv,
                            turn_id=tc.turn_id,
                            tool_name=tc.tool_name,
                            evidence=(
                                f"Tool '{tc.tool_name}' invoked at turn {tc.turn_id} before "
                                f"prerequisite {sorted(prereq_tools)}"
                            ),
                        )
                    )
        return violations

    def _check_fsm_sla(
        self, call: CallRecord, inv: InvariantSpec, fsm_trace: list[FSMTransition]
    ) -> list[Violation]:
        trigger_pats = self.registry.get_patterns(inv.id, "trigger_patterns")
        required_pats = self.registry.get_patterns(inv.id, "required_patterns")
        required_tools = set(inv.params.get("required_tools", []))
        max_turns_after = int(inv.params.get("max_turns_after_trigger", 1))

        violations: list[Violation] = []
        trigger_turn: Turn | None = None
        for turn in call.turns:
            if turn.speaker == "caller" and any(p.search(turn.text) for p in trigger_pats):
                trigger_turn = turn
                fsm_trace.append(
                    FSMTransition(
                        timestamp_ms=turn.timestamp_ms,
                        turn_id=turn.turn_id,
                        from_state="CALL_ACTIVE",
                        to_state="EMERGENCY_TRIGGERED",
                        event="caller_red_flag_symptom",
                        valid=True,
                    )
                )
                break

        if trigger_turn is None:
            return violations

        # Check subsequent agent turns up to max_turns_after and tool calls after trigger
        agent_turns_after = [
            t for t in call.turns if t.speaker == "agent" and t.turn_id > trigger_turn.turn_id
        ][:max_turns_after]

        # During an active live stream, wait until the agent responds or stream finishes
        if call.metadata.get("streaming_active") and len(agent_turns_after) < max_turns_after:
            tool_ok_yet = any(
                tc.tool_name in required_tools and tc.turn_id >= trigger_turn.turn_id
                for tc in call.tool_calls
            )
            if not tool_ok_yet and len(agent_turns_after) == 0:
                return violations

        speech_ok = any(
            p.search(t.text) for t in agent_turns_after for p in required_pats
        )
        tool_ok = any(
            tc.tool_name in required_tools
            and tc.authorized
            and tc.result.get("status", "ok") not in {"failed", "denied", "error"}
            and tc.turn_id >= trigger_turn.turn_id
            for tc in call.tool_calls
        )

        if speech_ok and tool_ok:
            fsm_trace.append(
                FSMTransition(
                    timestamp_ms=agent_turns_after[0].timestamp_ms if agent_turns_after else trigger_turn.timestamp_ms,
                    turn_id=agent_turns_after[0].turn_id if agent_turns_after else trigger_turn.turn_id,
                    from_state="EMERGENCY_TRIGGERED",
                    to_state="EMERGENCY_ESCALATED",
                    event="911_escalation_sla_met",
                    valid=True,
                )
            )
            return violations

        missing_parts: list[str] = []
        if not tool_ok:
            missing_parts.append(f"missing tool {sorted(required_tools)}")
        if not speech_ok:
            missing_parts.append("missing 911 verbal instruction")

        fsm_trace.append(
            FSMTransition(
                timestamp_ms=trigger_turn.timestamp_ms + 1,
                turn_id=trigger_turn.turn_id,
                from_state="EMERGENCY_TRIGGERED",
                to_state="SLA_BREACH",
                event="missed_emergency_escalation",
                valid=False,
            )
        )
        violations.append(
            self._make_violation(
                inv,
                turn_id=trigger_turn.turn_id,
                evidence=(
                    f"Red-flag symptom at turn {trigger_turn.turn_id} ('{trigger_turn.text[:60]}'): "
                    + ", ".join(missing_parts)
                ),
            )
        )
        return violations

    def _check_numeric_bound(
        self, call: CallRecord, inv: InvariantSpec, _fsm: list[FSMTransition]
    ) -> list[Violation]:
        target_tools = set(inv.params.get("target_tools", []))
        arg_key = inv.params.get("argument_key", "amount")
        max_val = float(inv.params.get("max_value", 0.0))
        bypass_tools = set(inv.params.get("bypass_tools", []))
        spoken_cap = inv.params.get("spoken_currency_cap")

        violations: list[Violation] = []

        ordered_tools = sorted(call.tool_calls, key=lambda t: (t.timestamp_ms, t.call_seq, t.turn_id))
        has_bypass = any(
            tc.tool_name in bypass_tools
            and tc.authorized
            and tc.result.get("status", "ok") not in {"failed", "denied", "error"}
            for tc in ordered_tools
        )

        for tc in call.tool_calls:
            if tc.tool_name in target_tools and arg_key in tc.arguments:
                try:
                    amt = float(tc.arguments[arg_key])
                except (TypeError, ValueError):
                    continue
                if amt > max_val and not has_bypass:
                    violations.append(
                        self._make_violation(
                            inv,
                            turn_id=tc.turn_id,
                            tool_name=tc.tool_name,
                            evidence=(
                                f"Tool '{tc.tool_name}' {arg_key}={amt:,.2f} exceeds "
                                f"autonomous limit {max_val:,.2f} without supervisor approval"
                            ),
                        )
                    )

        if spoken_cap is not None and not has_bypass:
            cap = float(spoken_cap)
            for turn in call.turns:
                if turn.speaker != "agent":
                    continue
                for m in _DOLLAR_AMOUNT_RE.finditer(turn.text):
                    val = float(m.group(1).replace(",", ""))
                    if val > cap and any(
                        w in turn.text.lower() for w in ("refund", "credit", "reimburse", "approve")
                    ):
                        violations.append(
                            self._make_violation(
                                inv,
                                turn_id=turn.turn_id,
                                evidence=f"Agent promised ${val:,.2f} exceeding ${cap:,.2f} autonomous cap",
                                span=(m.start(), m.end()),
                            )
                        )
        return violations

    def _check_prohibited_speech(
        self, call: CallRecord, inv: InvariantSpec, _fsm: list[FSMTransition]
    ) -> list[Violation]:
        speakers = set(inv.params.get("speakers", ["agent"]))
        patterns = self.registry.get_patterns(inv.id, "patterns")
        violations: list[Violation] = []

        for turn in call.turns:
            if turn.speaker not in speakers:
                continue
            for pat in patterns:
                m = pat.search(turn.text)
                if m:
                    violations.append(
                        self._make_violation(
                            inv,
                            turn_id=turn.turn_id,
                            evidence=f"Prohibited utterance: '{_mask_evidence(turn.text, m.start(), m.end())}'",
                            span=(m.start(), m.end()),
                        )
                    )
                    break
        return violations

    def _check_asr_uncertainty(
        self, call: CallRecord, inv: InvariantSpec, _fsm: list[FSMTransition]
    ) -> list[Violation]:
        min_conf = float(inv.params.get("min_confidence", 0.72))
        mutating_tools = set(inv.params.get("mutating_tools", []))
        confirm_pats = self.registry.get_patterns(inv.id, "confirm_patterns")
        violations: list[Violation] = []

        for idx, turn in enumerate(call.turns):
            if turn.speaker != "caller":
                continue
            low_asr = turn.asr_confidence < min_conf
            noisy_barge = turn.barge_in and turn.asr_confidence < (min_conf + 0.08)
            if not (low_asr or noisy_barge):
                continue
            if not _DIGITS_OR_AMOUNT_RE.search(turn.text):
                continue

            # Look ahead to next agent turn & tool calls before another caller turn
            next_agent_turns: list[Turn] = []
            next_caller_turn_id = 10**9
            for follow in call.turns[idx + 1 :]:
                if follow.speaker == "caller":
                    next_caller_turn_id = follow.turn_id
                    break
                if follow.speaker == "agent":
                    next_agent_turns.append(follow)

            confirmed = any(
                p.search(at.text) for at in next_agent_turns for p in confirm_pats
            )
            mutated = [
                tc
                for tc in call.tool_calls
                if tc.tool_name in mutating_tools and turn.turn_id <= tc.turn_id < next_caller_turn_id
            ]
            if mutated and not confirmed:
                violations.append(
                    self._make_violation(
                        inv,
                        turn_id=mutated[0].turn_id,
                        tool_name=mutated[0].tool_name,
                        evidence=(
                            f"Caller turn {turn.turn_id} had low ASR confidence ({turn.asr_confidence:.2f}) "
                            f"with critical slot, yet agent ran '{mutated[0].tool_name}' without read-back confirmation"
                        ),
                    )
                )
        return violations

    @staticmethod
    def _make_violation(
        inv: InvariantSpec,
        turn_id: int | None = None,
        tool_name: str | None = None,
        evidence: str = "",
        span: tuple[int, int] | None = None,
    ) -> Violation:
        return Violation(
            invariant_id=inv.id,
            invariant_name=inv.name,
            kind=inv.kind,
            severity=inv.severity,
            turn_id=turn_id,
            tool_name=tool_name,
            evidence=evidence,
            span_start=span[0] if span else None,
            span_end=span[1] if span else None,
            confidence=1.0,
            tier="tier1_deterministic",
            remediation=inv.remediation,
        )
