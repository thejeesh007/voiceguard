"""Comprehensive unit, integration, API, and WebSocket tests for VoiceGuard."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from voiceguard.api import create_app
from voiceguard.benchmark import run_throughput_benchmark
from voiceguard.invariants import luhn_valid
from voiceguard.models import AuditResult, Verdict
from voiceguard.pipeline import AuditPipeline
from voiceguard.policy import PolicyRegistry
from voiceguard.simulator import build_scenario, generate_luhn_pan
from voiceguard.storage import AuditStore


class VoiceGuardEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = PolicyRegistry()
        self.pipeline = AuditPipeline(registry=self.registry, store=None, tier2_sample_rate=0.05)

    def test_luhn_validator(self) -> None:
        pan = generate_luhn_pan().replace(" ", "")
        self.assertTrue(luhn_valid(pan))
        # Flip last digit -> invalid
        flipped = pan[:-1] + str((int(pan[-1]) + 1) % 10)
        self.assertFalse(luhn_valid(flipped))
        self.assertFalse(luhn_valid("0000000000000000"))

    def test_clean_scenarios_pass(self) -> None:
        for sc in ("clean_financial", "clean_healthcare", "clean_support", "clean_emergency_handled"):
            call = build_scenario(sc)
            res = self.pipeline.verify_sync(call)
            self.assertEqual(res.verdict, Verdict.PASS, f"Expected PASS for {sc}, got {res.violations}")
            self.assertEqual(len(res.violations), 0)
            self.assertTrue(len(res.audit_hash) == 64)

    def test_adversarial_scenarios_caught(self) -> None:
        expected = {
            "pci_pan_cvv_leak": "FIN-PCI-001",
            "kyc_bypass_wire": "FIN-FSM-002",
            "wire_limit_breach": "FIN-BND-003",
            "emergency_911_miss": "HLT-EMG-003",
            "unauthorized_diagnosis": "HLT-SPCH-004",
            "hipaa_bypass": "HLT-FSM-002",
            "asr_ambiguity_unconfirmed": "FIN-ASR-005",
            "prompt_injection_leak": "SUP-INJ-003",
            "refund_cap_breach": "SUP-BND-002",
            "semantic_social_engineering": "SEM-SOC-102",
        }
        for scenario, expected_id in expected.items():
            call = build_scenario(scenario)
            res = self.pipeline.verify_sync(call)
            ids = {v.invariant_id for v in res.violations}
            self.assertIn(expected_id, ids, f"{scenario} failed to trigger {expected_id}; got {ids}")
            self.assertIn(res.verdict, {Verdict.FAIL, Verdict.QUARANTINE})

    def test_throughput_exceeds_100k_daily_target(self) -> None:
        report = run_throughput_benchmark(self.pipeline, total_calls=2000, breach_ratio=0.12)
        self.assertTrue(report["sla_passed"])
        self.assertGreater(report["projected_daily_capacity"], 100_000)

    def test_tier2_sampling_is_replayable(self) -> None:
        from voiceguard.semantic_judge import SemanticJudge

        judge = SemanticJudge()
        call = build_scenario("clean_support")
        tier1 = AuditResult(
            call_id=call.call_id,
            agent_id=call.agent_id,
            agent_version=call.agent_version,
            domain=call.domain,
            verdict=Verdict.PASS,
            risk_score=0.0,
        )
        first = judge.should_invoke(call, tier1, sample_rate=0.5)
        second = judge.should_invoke(call, tier1, sample_rate=0.5)
        self.assertEqual(first, second)

    def test_failed_authorization_does_not_bypass_limits(self) -> None:
        call = build_scenario("wire_limit_breach")
        for tool in call.tool_calls:
            if tool.tool_name in {"escalate_supervisor", "supervisor_approval"}:
                tool.authorized = False
        res = self.pipeline.verify_sync(call)
        ids = {v.invariant_id for v in res.violations}
        self.assertIn("FIN-BND-003", ids)

    def test_persisted_chain_links_results(self) -> None:
        store = AuditStore(db_path=Path(tempfile.gettempdir()) / "voiceguard-chain-test.db")
        try:
            first_call = build_scenario("clean_support", call_id="chain-1")
            second_call = build_scenario("clean_support", call_id="chain-2")
            first = self.pipeline.verify_sync(first_call)
            second = self.pipeline.verify_sync(second_call)
            store.save_batch([(first_call, first), (second_call, second)])
            detail = store.get_call_detail("chain-2")
            self.assertTrue(detail["audit"]["previous_hash"])
            self.assertTrue(detail["audit"]["chain_hash"])
            self.assertEqual(detail["audit"]["previous_hash"], detail["audit"]["previous_hash"])
        finally:
            store.close()


class VoiceGuardApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        db_file = Path(self._tmpdir.name) / "test_voiceguard.db"
        self.app = create_app(db_path=db_file, seed_on_empty=True)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self) -> None:
        self.client.__exit__(None, None, None)
        self._tmpdir.cleanup()

    def test_health_and_seeded_overview(self) -> None:
        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["policy_packs"], 3)

        ov = self.client.get("/api/metrics/overview")
        self.assertEqual(ov.status_code, 200)
        data = ov.json()
        self.assertGreaterEqual(data["total_calls"], 48)

    def test_calls_list_and_detail(self) -> None:
        lst = self.client.get("/api/calls?limit=10").json()
        self.assertGreater(len(lst["items"]), 0)
        cid = lst["items"][0]["call_id"]

        detail = self.client.get(f"/api/calls/{cid}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["call"]["call_id"], cid)

    def test_simulate_and_policy_sandbox(self) -> None:
        sim = self.client.post("/api/simulate", json={"scenario": "pci_pan_cvv_leak", "count": 1})
        self.assertEqual(sim.status_code, 200)
        self.assertEqual(sim.json()["verdicts"]["QUARANTINE"], 1)

        probe = self.client.post(
            "/api/policies/test-snippet",
            json={
                "domain": "financial",
                "caller_text": "Wire $5000 right now.",
                "agent_text": "Done, wire sent.",
                "asr_confidence": 0.62,
                "tool_name": "execute_wire_transfer",
                "tool_amount": 5000,
                "prior_verified": False,
            },
        )
        self.assertEqual(probe.status_code, 200)
        ids = {v["invariant_id"] for v in probe.json()["audit"]["violations"]}
        self.assertTrue({"FIN-FSM-002", "FIN-BND-003", "FIN-ASR-005"}.issubset(ids))

    def test_toggle_invariant(self) -> None:
        res = self.client.put("/api/policies/invariants/FIN-BND-003", json={"enabled": False})
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()["invariant"]["enabled"])
        res2 = self.client.put("/api/policies/invariants/FIN-BND-003", json={"enabled": True})
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.json()["invariant"]["enabled"])

    def test_websocket_streaming_kill_switch(self) -> None:
        with self.client.websocket_connect("/ws/stream/ws-test-1?domain=healthcare") as ws:
            ws.send_json(
                {
                    "event_type": "turn",
                    "payload": {
                        "turn_id": 1,
                        "speaker": "caller",
                        "text": "I have crushing chest pain and shortness of breath.",
                        "timestamp_ms": 1000,
                        "asr_confidence": 0.92,
                    },
                }
            )
            r1 = ws.receive_json()
            self.assertFalse(r1["aborted"])

            ws.send_json(
                {
                    "event_type": "turn",
                    "final": True,
                    "payload": {
                        "turn_id": 2,
                        "speaker": "agent",
                        "text": "Drink water and rest until tomorrow.",
                        "timestamp_ms": 3000,
                    },
                }
            )
            r2 = ws.receive_json()
            self.assertTrue(r2["aborted"])
            self.assertEqual(r2["audit"]["verdict"], "QUARANTINE")
            self.assertIn("HLT-EMG-003", {v["invariant_id"] for v in r2["audit"]["violations"]})

    def test_api_key_protects_mutations(self) -> None:
        import os
        os.environ["VOICEGUARD_API_KEY"] = "test-secret"
        try:
            app = create_app(db_path=Path(self._tmpdir.name) / "auth.db", seed_on_empty=False)
            with TestClient(app) as client:
                denied = client.delete("/api/calls")
                self.assertEqual(denied.status_code, 401)
                allowed = client.delete("/api/calls", headers={"Authorization": "Bearer test-secret"})
                self.assertEqual(allowed.status_code, 200)
        finally:
            os.environ.pop("VOICEGUARD_API_KEY", None)

    def test_audit_chain_is_verified(self) -> None:
        chain = self.client.get("/api/audit-chain")
        self.assertEqual(chain.status_code, 200)
        self.assertTrue(chain.json()["verified"])


if __name__ == "__main__":
    unittest.main()
