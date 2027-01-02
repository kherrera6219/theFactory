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

## Job VM Contract (`04.1`)

`contracts/runtime/v1/job-contract.schema.json` (JSON Schema Draft 2020-12) defines the fail-closed contract for ephemeral sibling-VM job execution (`GAP-24`, `GAP-26`, `AUD-16`). It mirrors `runtime/crates/runtime-core/src/job_contract.rs` and enforces:

- Strictly `topology: "sibling_vm"` (nested virtualization forbidden).
- Pinned toolchain digests (`sha256:<64 lowercase hex>`), opaque IDs, and read-only relative snapshot/deps paths (blocking drive mounts, UNC, traversal, ADS, and credential files).
- VM isolation parity floors (`uid/gid 65534`, `swap_mb: 0`, `pids_max: 1..=256`, `nofile: 1024/2048`, `nproc: 512`, `core_bytes: 0`, `fsize_mb: 1..=64`, `tmp_mb: 1..=64` with `tmp_exec: true`, `vcpus: 1..=4`, `memory_mb: 64..=3072`, `timeout_seconds: 1..=60`, `max_output_bytes: 1..=4194304`).
- `AUD-16` deny-by-default networking (`zero_nics` for `single_service`; `internal_isolated_vswitch` with no default gateway, no NAT, no external DNS, and explicit deny list covering RFC 1918, ULA, loopback, link-local, cloud IMDS, and multicast for `multi_service`).
- `GAP-26` optional `live_preview` strictly over `vsock_loopback` (`guest_port: 1024..=65535`, `ttl_seconds: 1..=900`) only when `network.mode == "zero_nics"`.

## Migration State Contract (`05.3`)

`contracts/runtime/v1/migration-state.schema.json` (JSON Schema Draft 2020-12) defines the fail-closed contract for reversible v3-to-v4 migration state checkpoints and workspace fencing locks (`AUD-21`, `AUD-35`, `AUD-40`, `GAP-28`). It mirrors `runtime/crates/runtime-core/src/migration_state.rs` and enforces:

- Strict migration state machine phases (`inventoried -> exported -> verified -> restoring -> reconciling -> committed`, any pre-commit phase `-> aborted`; no transition out of `committed` or `aborted`).
- `AUD-21` / `GAP-28` consistency gate forbidding `crash_consistent` snapshots from committing or executing a live cutover.
- `AUD-40` point-of-no-return invariant requiring `cutover_committed_at` when `phase == "committed"` and forbidding it before commit.
- `archive_manifest_sha256` 64-character lowercase hex idempotency lock and optional v3 terminal sequence/hash checkpoint fields.
- `AUD-35` `WorkspaceFenceLock` record binding exclusive `v3` or `v4` ownership to a monotonic `cutover_epoch` and `archive_manifest_sha256`.
