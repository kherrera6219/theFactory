"""Comprehensive tests for v3.0.0 protocol-bus-mcp hardening."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from shared_runtime.agent_auth import sign_agent_message

ROOT = Path(__file__).resolve().parents[3]
for _p in (str(ROOT), str(ROOT / "shared_runtime"), str(ROOT / "services" / "protocol-bus-mcp")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

mcp = importlib.import_module("protocol_bus.mcp_server")


def _alpha(correlation_id: str = "corr-v3-1", schema_version: str = "v1") -> dict[str, Any]:
    return {
        "schema_version": schema_version,
        "protocol": "alpha",
        "sender": "AGENT-02-CEO",
        "recipient": "AGENT-12-PODA-MGR",
        "correlation_id": correlation_id,
        "priority": "high",
        "payload": {
            "schema_version": schema_version,
            "priority": "high",
            "target_pod": "podA",
            "directive_type": "ASSIGN",
            "directive": {"mission_id": "m-1"},
        },
    }


class _BusFakeRedis:
    def __init__(self, *, queue_depth: int = 0, fail_xadd: bool = False) -> None:
        self.queue_depth = queue_depth
        self.fail_xadd = fail_xadd
        self.keys: dict[str, str] = {}
        self.deleted: list[str] = []
        self.ping_ok = True
        self.streams: list[tuple[str, dict[str, str]]] = []

    async def ping(self) -> bool:
        return self.ping_ok

    async def xlen(self, _channel: str) -> int:
        return self.queue_depth

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        _ = ex
        if nx and key in self.keys:
            return False
        self.keys[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        count = 0
        for k in keys:
            self.deleted.append(k)
            if self.keys.pop(k, None) is not None:
                count += 1
        return count

    async def xadd(self, stream: str, fields: dict[str, str], **_kwargs: Any) -> str:
        if self.fail_xadd and not stream.startswith("dlq:"):
            raise RuntimeError("redis xadd failed")
        self.streams.append((stream, fields))
        return "1-0"


def test_api_key_and_content_length_enforced_before_body_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mcp, "AGENT_HMAC_SIGNING_ENABLED", False)
    with TestClient(mcp.app) as client:
        # Missing API key rejected with 401 even with huge Content-Length
        r_unauth = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "content-length": "999999999"},
            content=b"{}",
        )
        assert r_unauth.status_code == 401

        # Content-Length exceeding MAX_MESSAGE_BYTES rejected immediately with 413
        monkeypatch.setattr(mcp, "MAX_MESSAGE_BYTES", 32)
        r_big = client.post(
            "/send",
            headers={
                "x-agent-id": "AGENT-02-CEO",
                "x-api-key": mcp.MCP_API_KEY,
            },
            content=b"x" * 64,
        )
        assert r_big.status_code == 413


def test_backpressure_before_replay_and_cleanup_on_publish_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mcp, "AGENT_HMAC_SIGNING_ENABLED", False)
    monkeypatch.setattr(mcp, "BACKPRESSURE_QUEUE_LIMIT", 5)

    # 1. Backpressure 503 does NOT write replay/dedup keys, so retry with same correlation_id succeeds!
    rc = _BusFakeRedis(queue_depth=10)
    with TestClient(mcp.app) as client:
        mcp.app.state.redis = rc
        mcp.app.state.redis_ready = True
        r1 = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-bp-retry"),
        )
        assert r1.status_code == 503
        assert rc.keys == {}

        rc.queue_depth = 0
        r2 = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-bp-retry"),
        )
        assert r2.status_code == 200

    # 2. Publish failure deletes replay/dedup keys so subsequent retry succeeds (not 409)
    rc2 = _BusFakeRedis(fail_xadd=True)
    with TestClient(mcp.app) as client:
        mcp.app.state.redis = rc2
        mcp.app.state.redis_ready = True
        r_fail = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-pub-fail"),
        )
        assert r_fail.status_code == 503
        assert rc2.keys == {}

        rc2.fail_xadd = False
        r_retry = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-pub-fail"),
        )
        assert r_retry.status_code == 200


def test_sticky_503_redis_reconnect_recovery_and_livez(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp, "AGENT_HMAC_SIGNING_ENABLED", False)
    rc = _BusFakeRedis()
    rc.ping_ok = False

    with TestClient(mcp.app) as client:
        assert client.get("/livez").status_code == 200
        mcp.app.state.redis = rc
        mcp.app.state.redis_ready = False

        # While Redis ping fails, returns 503
        r_down = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-down"),
        )
        assert r_down.status_code == 503

        # Once Redis recovers, /send recovers without waiting for /health
        rc.ping_ok = True
        mcp.app.state.redis = rc
        mcp.app.state.redis_ready = False
        r_up = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-up"),
        )
        assert r_up.status_code == 200
        assert mcp.app.state.redis_ready is True


def test_prod_hmac_requirement_routing_bound_mac_and_schema_version_allowlist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Production requires AGENT_HMAC_SIGNING_ENABLED=true
    monkeypatch.setattr(mcp, "ENVIRONMENT", "production")
    monkeypatch.setattr(mcp, "AGENT_HMAC_SIGNING_ENABLED", False)
    with pytest.raises(RuntimeError, match="AGENT_HMAC_SIGNING_ENABLED"):
        mcp._validate_production_security()

    # 2. Unsupported schema_version rejected with 422
    monkeypatch.setattr(mcp, "ENVIRONMENT", "development")
    monkeypatch.setattr(mcp, "AGENT_HMAC_SIGNING_ENABLED", False)
    with TestClient(mcp.app) as client:
        mcp.app.state.redis = _BusFakeRedis()
        mcp.app.state.redis_ready = True
        r_bad_ver = client.post(
            "/send",
            headers={"x-agent-id": "AGENT-02-CEO", "x-api-key": mcp.MCP_API_KEY},
            json=_alpha("corr-v999", schema_version="v999"),
        )
        assert r_bad_ver.status_code == 422

    # 3. Routing-bound v2 HMAC rejects tampered recipient / correlation_id
    secret = "bus-secret-high-entropy-987654"
    monkeypatch.setenv("AGENT_HMAC_SECRET_02_CEO", secret)
    monkeypatch.setattr(mcp, "AGENT_HMAC_SIGNING_ENABLED", True)
    monkeypatch.setattr(mcp, "AGENT_HMAC_STRICT_ENVELOPE", True)
    body = _alpha("corr-signed-1")
    sig_v2 = sign_agent_message(
        "AGENT-02-CEO",
        secret,
        body["payload"],
        recipient=body["recipient"],
        protocol=body["protocol"],
        correlation_id=body["correlation_id"],
        schema_version=body["schema_version"],
        priority=body["priority"],
    )
    with TestClient(mcp.app) as client:
        mcp.app.state.redis = _BusFakeRedis()
        mcp.app.state.redis_ready = True
        ok_resp = client.post(
            "/send",
            headers={
                "x-agent-id": "AGENT-02-CEO",
                "x-api-key": mcp.MCP_API_KEY,
                "x-agent-signature": sig_v2,
            },
            json=body,
        )
        assert ok_resp.status_code == 200

        tampered = dict(body, recipient="broadcast")
        bad_resp = client.post(
            "/send",
            headers={
                "x-agent-id": "AGENT-02-CEO",
                "x-api-key": mcp.MCP_API_KEY,
                "x-agent-signature": sig_v2,
            },
            json=tampered,
        )
        assert bad_resp.status_code == 401


def test_mcp_server_helper_edge_cases_for_100pct_coverage(monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from fastapi import HTTPException
    from protocol_bus import mcp_server as mcp

    # _close_redis_client: sync close and async close fallbacks
    closed: list[str] = []

    class _SyncClose:
        def close(self) -> None:
            closed.append("sync")

    class _AsyncClose:
        async def close(self) -> None:
            closed.append("async")

    asyncio.run(mcp._close_redis_client(_SyncClose()))
    asyncio.run(mcp._close_redis_client(_AsyncClose()))
    assert closed == ["sync", "async"]

    # _get_or_reconnect_redis: close raises + redis module is None
    class _BrokenRedis:
        async def ping(self) -> bool:
            raise RuntimeError("down")

        async def aclose(self) -> None:
            raise RuntimeError("close failed")

    fake_app = SimpleNamespace(state=SimpleNamespace(redis=_BrokenRedis(), redis_ready=False))
    monkeypatch.setattr(mcp, "redis", None)
    assert asyncio.run(mcp._get_or_reconnect_redis(fake_app)) is None

    # _read_bounded_body: invalid Content-Length, empty stream chunk, non-stream body ok & over-limit
    bad_cl_req = SimpleNamespace(headers={"content-length": "not-an-int"})
    with pytest.raises(HTTPException) as exc_cl:
        asyncio.run(mcp._read_bounded_body(bad_cl_req, 100))
    assert exc_cl.value.status_code == 400

    async def _empty_and_data():
        yield b""
        yield b"ok"

    stream_req = SimpleNamespace(headers={}, stream=_empty_and_data)
    assert asyncio.run(mcp._read_bounded_body(stream_req, 100)) == b"ok"

    async def _stream_too_big():
        yield b"x" * 150

    with pytest.raises(HTTPException) as exc_stream_big:
        asyncio.run(mcp._read_bounded_body(SimpleNamespace(headers={}, stream=_stream_too_big), 100))
    assert exc_stream_big.value.status_code == 413

    async def _body_ok() -> bytes:
        return b"abc"

    async def _body_big() -> bytes:
        return b"x" * 200

    assert asyncio.run(mcp._read_bounded_body(SimpleNamespace(headers={}, body=_body_ok), 100)) == b"abc"
    with pytest.raises(HTTPException) as exc_big:
        asyncio.run(mcp._read_bounded_body(SimpleNamespace(headers={}, body=_body_big), 100))
    assert exc_big.value.status_code == 413

    # _parse_send_request > MAX_MESSAGE_BYTES
    with pytest.raises(HTTPException) as exc_parse:
        mcp._parse_send_request(b"x" * (mcp.MAX_MESSAGE_BYTES + 1))
    assert exc_parse.value.status_code == 413

    # _canonical_recipient_for_hmac
    assert mcp._canonical_recipient_for_hmac(None) is None
    assert mcp._canonical_recipient_for_hmac(["b", "a", " "]) == "a,b"
    assert mcp._canonical_recipient_for_hmac(" agent-1 ") == "agent-1"

    # _cleanup_replay_and_dedup: no delete attr + delete raises
    asyncio.run(mcp._cleanup_replay_and_dedup(SimpleNamespace(), "cid-1"))

    class _FailDelete:
        async def delete(self, _key: str) -> int:
            raise RuntimeError("redis err")

    asyncio.run(mcp._cleanup_replay_and_dedup(_FailDelete(), "cid-2"))

    # _publish_to_channels: publish failure + DLQ write failure
    class _FailPublishAndDlq:
        async def xadd(self, *_args: Any, **_kwargs: Any) -> str:
            raise RuntimeError("xadd fail")

    payload = mcp.SendMessageRequest(
        protocol="delta",
        sender="AGENT-02-CEO",
        recipient="AGENT-03-BROKER",
        payload={"k": "v"},
    )
    with pytest.raises(HTTPException) as exc_pub:
        asyncio.run(
            mcp._publish_message(
                _FailPublishAndDlq(),
                ["protocol:delta:AGENT-03-BROKER"],
                "{}",
                payload,
                {"k": "v"},
                {"protocol": "delta"},
                use_pipeline=False,
                correlation_id="",
            )
        )
    assert exc_pub.value.status_code == 503

