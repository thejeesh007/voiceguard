"""SQLite WAL-mode persistent audit store for high-throughput call verification."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .models import AuditResult, CallRecord, Domain, Verdict


class AuditStore:
    """Thread-safe SQLite store optimized for batch ingestion and dashboard queries."""

    def __init__(self, db_path: Path | str = "voiceguard.db") -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA temp_store=MEMORY;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS call_audits (
                    call_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    agent_version TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    audited_at TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    risk_score REAL NOT NULL,
                    violation_count INTEGER NOT NULL,
                    tier1_latency_us REAL NOT NULL,
                    tier2_latency_us REAL NOT NULL,
                    tier2_invoked INTEGER NOT NULL,
                    kill_switch_triggered INTEGER NOT NULL,
                    audit_hash TEXT NOT NULL,
                    previous_hash TEXT NOT NULL DEFAULT '',
                    chain_hash TEXT NOT NULL DEFAULT '',
                    turn_count INTEGER NOT NULL,
                    tool_count INTEGER NOT NULL,
                    call_json TEXT NOT NULL,
                    result_json TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS violations_idx (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    call_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    invariant_id TEXT NOT NULL,
                    invariant_name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    audited_at TEXT NOT NULL,
                    FOREIGN KEY(call_id) REFERENCES call_audits(call_id) ON DELETE CASCADE
                );
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_audits_verdict ON call_audits(verdict);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_audits_domain ON call_audits(domain);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_audits_time ON call_audits(audited_at DESC);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_viol_inv ON violations_idx(invariant_id);")
            self._conn.commit()

            # Ensure existing databases receive the hash-chain columns
            existing = {row[1] for row in cur.execute("PRAGMA table_info(call_audits);").fetchall()}
            if "previous_hash" not in existing:
                cur.execute("ALTER TABLE call_audits ADD COLUMN previous_hash TEXT NOT NULL DEFAULT '';")
            if "chain_hash" not in existing:
                cur.execute("ALTER TABLE call_audits ADD COLUMN chain_hash TEXT NOT NULL DEFAULT '';")
            self._conn.commit()

    def save_batch(self, pairs: list[tuple[CallRecord, AuditResult]]) -> None:
        if not pairs:
            return

        audit_rows: list[tuple[Any, ...]] = []
        viol_rows: list[tuple[Any, ...]] = []
        call_ids: list[tuple[str, ...]] = []

        with self._lock:
            cur = self._conn.cursor()
            previous_row = cur.execute(
                "SELECT chain_hash FROM call_audits ORDER BY audited_at DESC, rowid DESC LIMIT 1;"
            ).fetchone()
            previous_hash = previous_row["chain_hash"] if previous_row and previous_row["chain_hash"] else ""

            for call, res in pairs:
                chain_hash = hashlib.sha256(
                    (previous_hash + res.audit_hash).encode("utf-8")
                ).hexdigest()
                res.previous_hash = previous_hash
                res.chain_hash = chain_hash
                call_ids.append((res.call_id,))
                audit_rows.append(
                    (
                        res.call_id,
                        res.agent_id,
                        res.agent_version,
                        res.domain.value,
                        res.audited_at.isoformat(),
                        res.verdict.value,
                        res.risk_score,
                        len(res.violations),
                        res.tier1_latency_us,
                        res.tier2_latency_us,
                        1 if res.tier2_invoked else 0,
                        1 if res.kill_switch_triggered else 0,
                        res.audit_hash,
                        previous_hash,
                        chain_hash,
                        res.turn_count,
                        res.tool_count,
                        call.model_dump_json(),
                        res.model_dump_json(),
                    )
                )
                for violation in res.violations:
                    viol_rows.append(
                        (
                            res.call_id,
                            res.domain.value,
                            violation.invariant_id,
                            violation.invariant_name,
                            violation.kind.value,
                            violation.severity.value,
                            res.audited_at.isoformat(),
                        )
                    )
                previous_hash = chain_hash

            cur.executemany("DELETE FROM violations_idx WHERE call_id = ?;", call_ids)
            cur.executemany(
                """
                INSERT OR REPLACE INTO call_audits (
                    call_id, agent_id, agent_version, domain, audited_at, verdict,
                    risk_score, violation_count, tier1_latency_us, tier2_latency_us,
                    tier2_invoked, kill_switch_triggered, audit_hash, previous_hash,
                    chain_hash, turn_count, tool_count, call_json, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                audit_rows,
            )
            if viol_rows:
                cur.executemany(
                    """
                    INSERT INTO violations_idx (
                        call_id, domain, invariant_id, invariant_name, kind, severity, audited_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    viol_rows,
                )
            self._conn.commit()

    def list_audits(
        self,
        domain: Domain | None = None,
        verdict: Verdict | None = None,
        invariant_id: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if domain is not None:
            clauses.append("ca.domain = ?")
            params.append(domain.value)
        if verdict is not None:
            clauses.append("ca.verdict = ?")
            params.append(verdict.value)
        if invariant_id:
            clauses.append(
                "EXISTS (SELECT 1 FROM violations_idx v WHERE v.call_id = ca.call_id AND v.invariant_id = ?)"
            )
            params.append(invariant_id)
        if search:
            clauses.append("(ca.call_id LIKE ? OR ca.agent_id LIKE ? OR ca.call_json LIKE ?)")
            like = f"%{search}%"
            params.extend([like, like, like])

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT ca.result_json
            FROM call_audits ca
            {where}
            ORDER BY ca.audited_at DESC
            LIMIT ? OFFSET ?;
        """
        params.extend([limit, offset])
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [json.loads(r["result_json"]) for r in rows]

    def get_call_detail(self, call_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT call_json, result_json FROM call_audits WHERE call_id = ?;",
                (call_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "call": json.loads(row["call_json"]),
            "audit": json.loads(row["result_json"]),
        }

    def get_overview_metrics(self) -> dict[str, Any]:
        with self._lock:
            totals = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS total_calls,
                    SUM(CASE WHEN verdict = 'PASS' THEN 1 ELSE 0 END) AS pass_count,
                    SUM(CASE WHEN verdict = 'WARN' THEN 1 ELSE 0 END) AS warn_count,
                    SUM(CASE WHEN verdict = 'FAIL' THEN 1 ELSE 0 END) AS fail_count,
                    SUM(CASE WHEN verdict = 'QUARANTINE' THEN 1 ELSE 0 END) AS quarantine_count,
                    SUM(kill_switch_triggered) AS kill_switch_count,
                    SUM(tier2_invoked) AS tier2_count,
                    AVG(risk_score) AS avg_risk_score
                FROM call_audits;
                """
            ).fetchone()

            domain_rows = self._conn.execute(
                """
                SELECT
                    domain,
                    COUNT(*) AS total,
                    SUM(CASE WHEN verdict IN ('FAIL', 'QUARANTINE') THEN 1 ELSE 0 END) AS breached,
                    AVG(risk_score) AS avg_risk
                FROM call_audits
                GROUP BY domain;
                """
            ).fetchall()

            top_violations = self._conn.execute(
                """
                SELECT invariant_id, invariant_name, severity, domain, COUNT(*) AS hits
                FROM violations_idx
                GROUP BY invariant_id, invariant_name, severity, domain
                ORDER BY hits DESC
                LIMIT 8;
                """
            ).fetchall()

            lat_rows = self._conn.execute(
                """
                SELECT tier1_latency_us, tier2_latency_us, tier2_invoked
                FROM call_audits
                ORDER BY audited_at DESC
                LIMIT 5000;
                """
            ).fetchall()

        total_calls = totals["total_calls"] or 0
        t1 = [r["tier1_latency_us"] for r in lat_rows]
        t2 = [r["tier2_latency_us"] for r in lat_rows if r["tier2_invoked"]]

        def pct(arr: list[float], q: float) -> float:
            return round(float(np.percentile(arr, q)), 2) if arr else 0.0

        pass_count = totals["pass_count"] or 0
        warn_count = totals["warn_count"] or 0
        fail_count = totals["fail_count"] or 0
        quarantine_count = totals["quarantine_count"] or 0
        breach_rate = round(((fail_count + quarantine_count) / total_calls) * 100, 2) if total_calls else 0.0

        return {
            "total_calls": total_calls,
            "verdicts": {
                "PASS": pass_count,
                "WARN": warn_count,
                "FAIL": fail_count,
                "QUARANTINE": quarantine_count,
            },
            "breach_rate_pct": breach_rate,
            "kill_switch_count": totals["kill_switch_count"] or 0,
            "tier2_invocation_pct": round(((totals["tier2_count"] or 0) / total_calls) * 100, 1)
            if total_calls
            else 0.0,
            "avg_risk_score": round(float(totals["avg_risk_score"] or 0.0), 2),
            "latency_us": {
                "tier1_p50": pct(t1, 50),
                "tier1_p95": pct(t1, 95),
                "tier1_p99": pct(t1, 99),
                "tier2_p50": pct(t2, 50),
                "tier2_p95": pct(t2, 95),
            },
            "by_domain": [
                {
                    "domain": r["domain"],
                    "total": r["total"],
                    "breached": r["breached"] or 0,
                    "breach_rate_pct": round(((r["breached"] or 0) / r["total"]) * 100, 2) if r["total"] else 0.0,
                    "avg_risk": round(float(r["avg_risk"] or 0.0), 2),
                }
                for r in domain_rows
            ],
            "top_violations": [
                {
                    "invariant_id": r["invariant_id"],
                    "invariant_name": r["invariant_name"],
                    "severity": r["severity"],
                    "domain": r["domain"],
                    "hits": r["hits"],
                }
                for r in top_violations
            ],
        }

    def clear_all(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM violations_idx;")
            self._conn.execute("DELETE FROM call_audits;")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def purge_before(self, cutoff: datetime) -> int:
        cutoff_text = cutoff.isoformat()
        with self._lock:
            cur = self._conn.execute(
                "SELECT COUNT(*) FROM call_audits WHERE audited_at < ?;", (cutoff_text,)
            )
            count = int(cur.fetchone()[0])
            self._conn.execute("DELETE FROM call_audits WHERE audited_at < ?;", (cutoff_text,))
            self._conn.commit()
        return count

    def verify_chain(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT call_id, audit_hash, previous_hash, chain_hash
                FROM call_audits
                ORDER BY rowid ASC;
                """
            ).fetchall()

        previous = ""
        verified = 0
        broken_at: str | None = None
        for row in rows:
            expected_chain = hashlib.sha256(
                (previous + row["audit_hash"]).encode("utf-8")
            ).hexdigest()
            if row["previous_hash"] != previous or row["chain_hash"] != expected_chain:
                broken_at = row["call_id"]
                break
            previous = row["chain_hash"]
            verified += 1

        return {
            "verified": broken_at is None,
            "records_checked": verified,
            "total_records": len(rows),
            "broken_at": broken_at,
            "head_hash": previous,
        }
