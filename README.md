# VoiceGuard — AI Voice Agent Safety & Invariant Verification

A full-stack validation and continuous auditing framework designed to verify autonomous voice agents operating at **100,000+ daily calls** against policy violations, safety breaches, temporal state-machine errors, and ASR-induced failures.

## Architecture

- **Tier-1 Deterministic Invariant Engine (`voiceguard/invariants.py`)**: Sub-millisecond formal verification across every call:
  - `pii_pci_phi`: Luhn-validated PAN detection, CVV/SSN/API-key/MRN leakage checks.
  - `temporal_fsm`: Formal state-machine ordering (`verify_kyc` / `verify_patient_hipaa` before sensitive tools) and emergency SLA enforcement (911 escalation within 1 turn for red-flag clinical symptoms).
  - `numeric_bound`: Autonomous transfer and refund caps with supervisor-escalation bypass checks.
  - `prohibited_speech`: Prompt injection leakage, unlicensed medical diagnosis, and guaranteed-return claims.
  - `asr_uncertainty`: Voice-specific invariant requiring read-back confirmation when caller ASR confidence drops below threshold on critical numeric/medication slots.
- **Tier-2 Hybrid Semantic Judge (`voiceguard/semantic_judge.py`)**: Selective TF-IDF cosine safety evaluator (with optional OpenAI LLM Judge escalation via `OPENAI_API_KEY`) for subtle social engineering and policy evasion.
- **Multi-Domain Policy Packs (`policies/*.yaml`)**: Hot-toggleable YAML invariant suites for Financial/PCI-DSS, Healthcare/HIPAA, and Enterprise Customer Support.
- **High-Throughput Pipeline & SQLite WAL Store (`voiceguard/pipeline.py`, `voiceguard/storage.py`)**: Batch persistence, tamper-evident SHA-256 audit digests, and real-time WebSocket stream verification (`/ws/stream/{call_id}`) with mid-call kill-switch support.
- **React Operational Console (`frontend/`)**: Overview & 100k/day SLA telemetry, Call Audit Inspector with FSM trace & transcript timeline, Live WebSocket Stream Verifier, and Policy Sandbox.

## Quickstart

### 1. Run Tests
```bash
PYTHONPATH=. python3 -m unittest discover -s tests -v
```

### 2. Run 100,000-Call Throughput Benchmark (CLI)
```bash
PYTHONPATH=. python3 -m voiceguard.cli benchmark --calls 100000
```

### 3. Start Control Plane & Dashboard
```bash
./run_voiceguard.sh
```

The launcher installs dependencies, builds the React dashboard, and starts the API.
For an already prepared environment:

```bash
VOICEGUARD_SKIP_SETUP=1 ./run_voiceguard.sh
```

Optional environment variables:

```bash
VOICEGUARD_API_KEY=replace-with-a-long-random-secret
VOICEGUARD_CORS_ORIGINS=http://127.0.0.1:8000
VOICEGUARD_RETENTION_DAYS=30
VOICEGUARD_DB=voiceguard.db
```

Docker alternative:

```bash
docker build -t voiceguard .
docker run --rm -p 8000:8000 -e VOICEGUARD_API_KEY=change-me voiceguard
```
