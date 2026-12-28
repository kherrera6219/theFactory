"""Tests for v3.0.0 audit-worker caching, fail-closed signing, evidence checks, and ACK safety."""

from __future__ import annotations

import asyncio
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "audit-worker")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

audit_main = importlib.import_module("audit_worker.main")


def test_audit_worker_livez_and_evidence_based_verdicts() -> None:
    assert asyncio.run(audit_main.livez())["alive"] is True

    # Missing evidence does NOT rubber-stamp PASS
    verdict_none, _, rep_none = audit_main._evaluate_verified_evidence({"mission_id": "m-1"})
    assert verdict_none == "WARN"
    assert rep_none["evidence_verified"] is False

    # Explicit passing evidence -> PASS
    verdict_ok, _, rep_ok = audit_main._evaluate_verified_evidence(
        {"mission_id": "m-1", "runtime_qc_verdict": "PASS", "checks": ["rqca", "security"]}
    )
    assert verdict_ok == "PASS"
    assert rep_ok["evidence_verified"] is True

    # Failing/blocked evidence -> FAIL
    verdict_fail, _, rep_fail = audit_main._evaluate_verified_evidence(
        {"mission_id": "m-1", "blocked": True, "failed_gates": ["security_qc"]}
    )
    assert verdict_fail == "FAIL"
    assert rep_fail["failed_gates"] == ["security_qc"]


def test_audit_worker_caches_signing_key_and_fails_closed_in_strict_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key_path = tmp_path / "audit.key"
    monkeypatch.setenv("ARTIFACT_SIGNING_KEY_PATH", str(key_path))
    audit_main._SIGNING_KEY_CACHE.update({"path": None, "mtime": None, "key": None})

    loads = {"count": 0}
    import shared_runtime.crypto_keystore as ck

    real_load = ck.load_or_create_signing_key

    def _counting_load(path: Any, **kwargs: Any) -> Any:
        loads["count"] += 1
        return real_load(path, allow_plaintext_fallback=True, **kwargs)

    monkeypatch.setattr(ck, "load_or_create_signing_key", _counting_load)
    k1 = audit_main._load_cached_signing_key()
    k2 = audit_main._load_cached_signing_key()
    assert k1 is k2
    assert loads["count"] == 1

    # Fail closed in production when signing raises
    import shared_runtime.crypto_signing as cs

    monkeypatch.setattr(audit_main, "ENVIRONMENT", "production")
    monkeypatch.setattr(cs, "sign_payload", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("kms down")))
    assert audit_main._build_signed_report_payload("summary", {"result": "PASS"}) is None
    assert asyncio.run(audit_main._post_audit("m-1", "PASS", "summary", {})) is False


def test_audit_worker_does_not_xack_when_post_audit_returns_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _AuditRedis:
        def __init__(self, deliveries: int = 1) -> None:
            self.deliveries = deliveries
            self.acked: list[str] = []
            self.dlq: list[dict[str, Any]] = []

        async def xpending_range(self, **_kwargs: Any) -> list[dict[str, Any]]:
            return [{"message_id": "1-0", "times_delivered": self.deliveries}]

        async def xadd(self, _stream: str, fields: dict[str, Any], **_kwargs: Any) -> str:
            self.dlq.append(fields)
            return "1-0"

        async def xack(self, _stream: str, _group: str, entry_id: str) -> int:
            self.acked.append(entry_id)
            return 1

    monkeypatch.setattr(audit_main, "_validate_envelope", lambda _e: None)

    async def _fail_post(*_args: Any, **_kwargs: Any) -> bool:
        return False

    monkeypatch.setattr(audit_main, "_post_audit", _fail_post)
    entry = {
        "envelope": json.dumps({"topic": "artifact.rir.verified"}),
        "payload": json.dumps(
            {"event_type": "MISSION_VERIFIED", "mission_id": "m-unack", "runtime_qc_verdict": "PASS"}
        ),
        "traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
    }
    app = SimpleNamespace(state=SimpleNamespace(processed=0, errors=0))

    rc1 = _AuditRedis(deliveries=1)
    assert asyncio.run(audit_main._process_state_entry(rc1, app, "1-0", entry)) is False
    assert rc1.acked == []
    assert rc1.dlq == []

    # After reaching max deliveries, DLQ + ACK
    rc5 = _AuditRedis(deliveries=5)
    assert asyncio.run(audit_main._process_state_entry(rc5, app, "1-0", entry)) is True
    assert rc5.acked == ["1-0"]
    assert len(rc5.dlq) == 1
