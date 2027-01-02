"""Tests for contracts/runtime/v1/runtime-ipc.schema.json and scripts/gen_runtime_contract.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "contracts" / "runtime" / "v1" / "runtime-ipc.schema.json"
GEN_SCRIPT = REPO_ROOT / "scripts" / "gen_runtime_contract.py"
GEN_TS_PATH = REPO_ROOT / "apps" / "mission-control" / "app" / "lib" / "types" / "runtime.gen.ts"

EXPECTED_VERBS = [
    "probe",
    "install",
    "start",
    "status",
    "stop",
    "repair",
    "remove",
    "cancel",
]

PAYLOAD_DEFS = [
    "ProbePayload",
    "StatusPayload",
    "InstallPayload",
    "StartPayload",
    "StopPayload",
    "RepairPayload",
    "RemovePayload",
    "CancelPayload",
]

EXPECTED_ERROR_CODES = [
    "none",
    "unsupported_protocol_version",
    "invalid_request",
    "payload_too_large",
    "unauthorized_caller",
    "ownership_lock_conflict",
    "stale_fencing_epoch",
    "virtualization_disabled",
    "policy_denied",
    "installation_mismatch",
    "port_conflict",
    "disk_exhausted",
    "digest_mismatch",
    "retry_budget_exhausted",
    "internal_error",
]


def _load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def test_schema_is_valid_draft_2020_12() -> None:
    schema = _load_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)


def test_verbs_and_fail_closed_additional_properties() -> None:
    schema = _load_schema()
    defs = schema["$defs"]

    assert defs["Verb"]["enum"] == EXPECTED_VERBS
    assert defs["RuntimeRequest"]["additionalProperties"] is False
    assert defs["RuntimeResponse"]["additionalProperties"] is False

    for payload_def in PAYLOAD_DEFS:
        assert defs[payload_def]["additionalProperties"] is False, (
            f"{payload_def} must set additionalProperties: false"
        )


def test_protocol_constants_and_error_codes() -> None:
    schema = _load_schema()
    protocol = schema["x-protocol"]

    assert protocol["major"] == 1
    assert protocol["minor"] == 0
    assert protocol["supported_versions"] == ["1.0"]
    assert protocol["max_frame_bytes"] == 1048576
    assert protocol["pipe_prefix"] == r"\\.\pipe\thefactory-runtime-"

    error_codes = schema["$defs"]["ErrorCode"]["enum"]
    assert len(error_codes) == 15
    assert error_codes == EXPECTED_ERROR_CODES


def test_schema_rejects_unknown_fields_and_non_loopback_urls() -> None:
    schema = _load_schema()
    validator = Draft202012Validator(schema)

    valid_request = {
        "protocol_major": 1,
        "protocol_minor": 0,
        "installation_id": "inst-01",
        "request_id": "req-01",
        "deadline_ms": 5000,
        "fencing_epoch": 1,
        "verb": "stop",
        "payload": {"drain_timeout_ms": 5000},
    }
    assert validator.is_valid(valid_request)

    unknown_field_request = {
        **valid_request,
        "payload": {"drain_timeout_ms": 5000, "unexpected": True},
    }
    assert not validator.is_valid(unknown_field_request)

    non_loopback_response = {
        "protocol_major": 1,
        "protocol_minor": 0,
        "request_id": "req-01",
        "installation_id": "inst-01",
        "fencing_epoch": 1,
        "status": "ok",
        "state": "running",
        "retryable": False,
        "error_code": "none",
        "diagnostics": [],
        "endpoints": {
            "api_gateway_url": "http://0.0.0.0:8000",
            "orchestrator_url": "http://127.0.0.1:8001",
            "protocol_bus_url": "http://127.0.0.1:8002",
            "embedded_ui_url": "http://127.0.0.1:3000",
            "live_preview_ephemeral_base": "http://127.0.0.1:9000",
        },
    }
    assert not validator.is_valid(non_loopback_response)


def test_gen_runtime_contract_check_passes() -> None:
    assert GEN_TS_PATH.exists()
    result = subprocess.run(
        [sys.executable, str(GEN_SCRIPT), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_gen_runtime_contract_detects_drift(tmp_path: Path) -> None:
    drifted_file = tmp_path / "runtime.gen.ts"
    drifted_file.write_bytes(GEN_TS_PATH.read_bytes() + b"\n// drift\n")

    result = subprocess.run(
        [sys.executable, str(GEN_SCRIPT), "--output", str(drifted_file), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "drift" in result.stderr.lower()
