"""Unit tests for v3.0.0 SeaweedFS / Object Store live post-warmup readiness probe."""

from __future__ import annotations

from typing import Any

import pytest
from orchestrator import data_plane_metrics, object_store
from orchestrator.settings import Settings, load_settings


def _osettings(**overrides: Any) -> Settings:
    base = load_settings()
    fields = {f.name: getattr(base, f.name) for f in base.__dataclass_fields__.values()}
    fields.update(
        {
            "object_storage_enabled": True,
            "object_storage_endpoint": "http://seaweedfs:8333",
            "object_storage_access_key": "ak",
            "object_storage_secret_key": "sk",
            "object_storage_bucket": "mission-audit-artifacts",
            "object_storage_region": "us-east-1",
            "object_storage_require_tls": False,
        }
    )
    fields.update(overrides)
    return Settings(**fields)


def test_object_storage_ready_reprobes_after_cache_warmup_and_recovers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    object_store._BUCKET_CACHE.clear()
    object_store._OBJECT_LOCK_STATE.clear()
    state = {"alive": True, "head_calls": 0}

    class _FakeS3:
        def head_bucket(self, *, Bucket: str) -> None:
            _ = Bucket
            state["head_calls"] += 1
            if not state["alive"]:
                raise RuntimeError("seaweedfs unreachable")

        def get_object_lock_configuration(self, *, Bucket: str) -> dict[str, Any]:
            _ = Bucket
            return {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}}

    monkeypatch.setattr(object_store, "_s3_client", lambda _s: _FakeS3())
    settings = _osettings()

    # Initial warmup probe succeeds and populates _BUCKET_CACHE.
    assert object_store.object_storage_ready(settings) is True
    assert state["head_calls"] == 1
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="object_storage")._value.get() == 1

    # Simulate SeaweedFS crash AFTER cache warmup -> live probe MUST fail and evict cache.
    state["alive"] = False
    assert object_store.object_storage_ready(settings) is False
    assert state["head_calls"] == 2
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="object_storage")._value.get() == 0

    # Recovery without restart.
    state["alive"] = True
    assert object_store.object_storage_ready(settings) is True
    assert data_plane_metrics.OPTIONAL_ADAPTER_READY.labels(adapter="object_storage")._value.get() == 1


def test_object_store_put_get_and_presigned_url(monkeypatch: pytest.MonkeyPatch) -> None:
    import io

    stored: dict[str, bytes] = {}

    class _FakeS3:
        def put_object(self, *, Bucket: str, Key: str, Body: bytes, **_kw: Any) -> dict[str, str]:
            _ = Bucket
            stored[Key] = Body
            return {"ETag": '"etag-abc"'}

        def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
            _ = Bucket
            if Key not in stored:
                err = RuntimeError("NoSuchKey")
                err.response = {"Error": {"Code": "NoSuchKey"}}  # type: ignore[attr-defined]
                raise err
            return {"Body": io.BytesIO(stored[Key])}

        def generate_presigned_url(self, _op: str, *, Params: dict[str, str], ExpiresIn: int) -> str:
            return f"http://seaweedfs:8333/{Params['Bucket']}/{Params['Key']}?exp={ExpiresIn}"

    monkeypatch.setattr(object_store, "ensure_bucket", lambda _s: None)
    monkeypatch.setattr(object_store, "_s3_client", lambda _s: _FakeS3())
    settings = _osettings()

    put_res = object_store.put_object(settings, "k/a.bin", b"hello", metadata={"m": "1"})
    assert put_res["etag"] == "etag-abc"
    assert object_store.get_object(settings, "k/a.bin") == b"hello"
    assert object_store.get_object(_osettings(object_storage_enabled=False), "k/a.bin") is None
    assert object_store.get_presigned_url(settings, "k/a.bin", expires_in_seconds=120).endswith("?exp=120")
