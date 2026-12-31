"""Phase 1 H-05 & H-07 remediation tests: key isolation and vault fail-closed checks."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
ORCH = ROOT / "services" / "orchestrator"
if str(ORCH) not in sys.path:
    sys.path.insert(0, str(ORCH))

from orchestrator import dependency_provisioner, sandbox_runner  # noqa: E402
from orchestrator.dependency_provisioner_api import (  # noqa: E402
    _authorize as provisioner_authorize,
)
from orchestrator.dependency_provisioner_api import (  # noqa: E402
    _expected_service_key,
)
from orchestrator.settings import load_settings  # noqa: E402

from shared_runtime import mission_vault  # noqa: E402


class _MemRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = ex

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def expire(self, key: str, seconds: int) -> None:
        self.ttls[key] = seconds


@pytest.mark.parametrize("env_name", ["production", "prod", "staging"])
def test_sandbox_runner_disallows_internal_key_fallback_in_strict_env(
    monkeypatch: pytest.MonkeyPatch, env_name: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", env_name)
    monkeypatch.delenv("SANDBOX_RUNNER_API_KEY", raising=False)
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "internal-only-secret-key")

    assert sandbox_runner._expected_key() == ""
    with pytest.raises(HTTPException) as exc:
        sandbox_runner._authorize("Bearer internal-only-secret-key")
    assert exc.value.status_code == 503

    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "CHANGE_ME_placeholder")
    assert sandbox_runner._expected_key() == ""

    monkeypatch.setenv("SANDBOX_RUNNER_API_KEY", "dedicated-runner-secret-key")
    assert sandbox_runner._expected_key() == "dedicated-runner-secret-key"
    with pytest.raises(HTTPException) as denied:
        sandbox_runner._authorize("Bearer internal-only-secret-key")
    assert denied.value.status_code == 401
    sandbox_runner._authorize("Bearer dedicated-runner-secret-key")


@pytest.mark.parametrize("env_name", ["production", "prod", "staging"])
def test_dependency_provisioner_requires_dedicated_key_in_strict_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, env_name: str
) -> None:
    monkeypatch.setenv("ENVIRONMENT", env_name)
    monkeypatch.delenv("DEPENDENCY_PROVISIONER_API_KEY", raising=False)
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "internal-only-secret-key")

    assert _expected_service_key() == ""
    with pytest.raises(HTTPException) as exc:
        provisioner_authorize("Bearer internal-only-secret-key")
    assert exc.value.status_code == 503

    monkeypatch.setenv("DEPENDENCY_PROVISIONER_URL", "http://dependency-provisioner:8025")
    with pytest.raises(RuntimeError, match="DEPENDENCY_PROVISIONER_API_KEY"):
        asyncio.run(
            dependency_provisioner.request_workspace_provisioning(
                tmp_path, mission_id="m-strict-prov", language="python"
            )
        )

    monkeypatch.setenv("DEPENDENCY_PROVISIONER_API_KEY", "CHANGE_ME_bad_key")
    assert _expected_service_key() == ""

    monkeypatch.setenv("DEPENDENCY_PROVISIONER_API_KEY", "dedicated-provisioner-key")
    assert _expected_service_key() == "dedicated-provisioner-key"
    with pytest.raises(HTTPException) as denied:
        provisioner_authorize("Bearer internal-only-secret-key")
    assert denied.value.status_code == 401
    provisioner_authorize("Bearer dedicated-provisioner-key")


def test_provisioner_endpoint_and_client_use_dedicated_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("INTERNAL_SERVICE_API_KEY", "dev-internal-key")
    monkeypatch.setenv("DEPENDENCY_PROVISIONER_API_KEY", "dev-dedicated-prov-key")
    monkeypatch.setenv("DEP_CACHE_ROOT", str(tmp_path / "cache"))
    (tmp_path / "requirements.txt").write_text("pytest==8.3.0\n", encoding="utf-8")

    client = TestClient(dependency_provisioner.app)
    wrong = client.post(
        "/internal/provision",
        json={"workspace_dir": str(tmp_path), "mission_id": "m-key-check"},
        headers={"Authorization": "Bearer dev-internal-key"},
    )
    assert wrong.status_code == 401

    ok = client.post(
        "/internal/provision",
        json={"workspace_dir": str(tmp_path), "mission_id": "m-key-check", "language": "python"},
        headers={"Authorization": "Bearer dev-dedicated-prov-key"},
    )
    assert ok.status_code == 200

    # Settings object exposes dependency_provisioner_api_key and takes precedence on client calls.
    settings_obj = load_settings()
    assert settings_obj.dependency_provisioner_api_key == "dev-dedicated-prov-key"

    captured_headers: dict[str, str] = {}

    class _Resp:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"schema_version": "provisioning_manifest.v1", "ok": True}

    class _Client:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def post(self, _url: str, *, json: dict[str, object], headers: dict[str, str]) -> _Resp:
            _ = json
            captured_headers.update(headers)
            return _Resp()

    monkeypatch.setenv("DEPENDENCY_PROVISIONER_API_KEY", "")
    monkeypatch.setattr(dependency_provisioner.httpx, "AsyncClient", _Client)
    custom_settings = SimpleNamespace(
        environment="production",
        dependency_provisioner_url="http://dependency-provisioner:8025",
        dependency_provisioner_api_key="settings-provisioner-key",
    )
    asyncio.run(
        dependency_provisioner.request_workspace_provisioning(
            tmp_path, mission_id="m-settings-key", settings=custom_settings
        )
    )
    assert captured_headers["Authorization"] == "Bearer settings-provisioner-key"


def test_mission_vault_fail_closed_in_strict_env_and_preserves_dev_compat(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = _MemRedis()
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.delenv("MISSION_VAULT_ENCRYPTION_KEY", raising=False)
    assert asyncio.run(mission_vault.store_vault(redis, "m-dev", {"openai_api_key": "dev-k"}))
    assert not redis.data[mission_vault.vault_key("m-dev")].startswith("enc:v1:")
    assert asyncio.run(mission_vault.load_vault(redis, "m-dev")) == {"openai_api_key": "dev-k"}

    for env_name in ("production", "prod", "staging"):
        monkeypatch.setenv("ENVIRONMENT", env_name)
        monkeypatch.delenv("MISSION_VAULT_ENCRYPTION_KEY", raising=False)
        with pytest.raises(RuntimeError, match="MISSION_VAULT_ENCRYPTION_KEY"):
            asyncio.run(mission_vault.store_vault(redis, "m-prod", {"openai_api_key": "k"}))
        with pytest.raises(RuntimeError, match="MISSION_VAULT_ENCRYPTION_KEY"):
            asyncio.run(mission_vault.load_vault(redis, "m-prod"))

        # Even with key configured, unencrypted plaintext payload must be refused without TTL bump.
        monkeypatch.setenv("MISSION_VAULT_ENCRYPTION_KEY", "b" * 64)
        redis.data[mission_vault.vault_key("m-legacy")] = json.dumps({"openai_api_key": "plain"})
        redis.ttls.pop(mission_vault.vault_key("m-legacy"), None)
        with pytest.raises(RuntimeError, match="unencrypted"):
            asyncio.run(mission_vault.load_vault(redis, "m-legacy"))
        assert mission_vault.vault_key("m-legacy") not in redis.ttls

        # Encrypted round-trip succeeds.
        assert asyncio.run(mission_vault.store_vault(redis, "m-enc", {"openai_api_key": "enc-k"}))
        assert redis.data[mission_vault.vault_key("m-enc")].startswith("enc:v1:")
        assert asyncio.run(mission_vault.load_vault(redis, "m-enc")) == {"openai_api_key": "enc-k"}


def test_mission_vault_strict_load_missing_key_raises_even_on_empty_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis = _MemRedis()
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.delenv("MISSION_VAULT_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError, match="MISSION_VAULT_ENCRYPTION_KEY"):
        asyncio.run(mission_vault.load_vault(redis, "nonexistent-mission"))


def test_mission_vault_redis_error_still_returns_empty_without_leaking_secret(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class _BoomRedis:
        async def get(self, _key: str) -> str:
            raise RuntimeError("boom-secret-999")

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("MISSION_VAULT_ENCRYPTION_KEY", "c" * 64)
    assert asyncio.run(mission_vault.load_vault(_BoomRedis(), "m-err")) == {}
    assert "boom-secret-999" not in caplog.text
