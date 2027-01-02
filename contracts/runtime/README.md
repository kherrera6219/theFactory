# Runtime IPC Contract (`AUD-29`)

`contracts/runtime/v1/runtime-ipc.schema.json` (JSON Schema Draft 2020-12) is the single source of truth for the Phase 02 local runtime IPC protocol shared between the Rust runtime service and the Mission Control TypeScript client.

## Versioning and SemVer Negotiation

- Supported protocol versions are declared in `x-protocol.supported_versions` (currently `["1.0"]`).
- Callers send `protocol_major` and `protocol_minor` on every `RuntimeRequest`.
- The runtime service **must reject** any unsupported `protocol_major` (returning `status: "rejected_version"` and `error_code: "unsupported_protocol_version"`) **before** performing any state mutation.
- Backward-compatible additions within the same major version increment `protocol_minor`; breaking changes require a new `vN/` schema directory and major version bump.

## Framing and Transport Limits

- Transport uses per-installation Windows named pipes prefixed with `\\.\pipe\thefactory-runtime-` (`x-protocol.pipe_prefix`).
- Messages are length-prefixed UTF-8 JSON frames capped at **1 MiB** (`1048576` bytes, `x-protocol.max_frame_bytes`).
- Frames exceeding `max_frame_bytes` must be rejected with `error_code: "payload_too_large"` before full deserialization.

## Fail-Closed Validation

- `RuntimeRequest`, `RuntimeResponse`, and all 8 verb payload schemas (`probe`, `install`, `start`, `status`, `stop`, `repair`, `remove`, `cancel`) set `"additionalProperties": false`.
- Unknown fields on any envelope or mutating request payload fail closed with `error_code: "invalid_request"`.
- `RuntimeEndpoints` fields are constrained to `127.0.0.1` loopback URLs.
- `diagnostics` entries must contain only redacted, caller-safe text.

## Regenerating TypeScript Types

Generate `apps/mission-control/app/lib/types/runtime.gen.ts` from the schema:

```powershell
.venv\Scripts\python.exe scripts/gen_runtime_contract.py
```

Verify there is no drift between the schema and generated TypeScript bindings (used in tests and CI):

```powershell
.venv\Scripts\python.exe scripts/gen_runtime_contract.py --check
```
