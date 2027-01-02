"""Streaming AEAD envelope encryption for full-stack backups (AUD-08, AUD-24).

Binary envelope format (magic ``TFBENV01``) designed for single-pass streaming
encryption with zero plaintext staging and airtight tamper detection:

    [8 bytes]   magic = b"TFBENV01"
    [4 bytes]   header_len (uint32 BE, 1..65536)
    [header_len] canonical UTF-8 JSON header:
                  schema_version, installation_id, backup_ts, artifact_name,
                  chunk_size, base_nonce (b64, 12B), key_id, kdf, wrap_nonce,
                  wrapped_dek
    [N chunks]  for chunk_index in 0..N-1 (N >= 1, empty files emit 1 empty chunk):
                  [4 bytes] ct_len (uint32 BE; ciphertext + 16B GCM tag)
                  [1 byte]  flags (0x00 non-final, 0x01 final)
                  [ct_len]  AES-256-GCM ciphertext+tag
                    nonce = base_nonce[0:8] || (base_nonce[8:12] ^ uint32_BE(chunk_index))
                    aad   = canonical JSON {schema_version, header_sha256,
                            installation_id, backup_ts, artifact_name,
                            chunk_index, is_final, kind="chunk"}
    [trailer]   immediately followed by EOF:
                  [4 bytes] trailer_len (uint32 BE)
                  [trailer_len] AES-256-GCM ciphertext+tag of canonical JSON
                            {artifact_sha256, plaintext_bytes, chunk_count}
                    nonce = base_nonce[0:7] || (base_nonce[7] ^ 0xFF)
                            || (base_nonce[8:12] ^ uint32_BE(chunk_count))
                    aad   = canonical JSON {schema_version, header_sha256,
                            installation_id, backup_ts, artifact_name,
                            chunk_count, is_final=true, kind="trailer"}

Because ``header_sha256`` is bound in every chunk and trailer AAD, and the full
``artifact_sha256`` + ``chunk_count`` are authenticated in the domain-separated
trailer, any tampering, header edit, wrong key, truncation, extension, or chunk
reordering fails verification with :class:`BackupEnvelopeError`.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import stat
import struct
import subprocess
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

ENVELOPE_SCHEMA_VERSION = "backup_envelope.v1"
MIN_ARGON2_MEMORY_KIB = 65536
MIN_ARGON2_ITERATIONS = 3
MIN_ARGON2_LANES = 4

_MAGIC = b"TFBENV01"
_CHUNK_SIZE = 64 * 1024
_NONCE_LEN = 12
_KEY_LEN = 32
_SALT_LEN = 16
_TAG_LEN = 16
_MAX_HEADER_LEN = 65536
_FLAG_NONE = 0x00
_FLAG_FINAL = 0x01
_MAX_CHUNK_INDEX = 0xFFFF_FFFF
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
_REGISTRY_SCHEMA_VERSION = "mission_dek_registry.v1"


class BackupEnvelopeError(RuntimeError):
    """Raised when envelope encryption, decryption, or validation fails."""


def _canonical_json(obj: dict[str, Any]) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(value: Any, *, label: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise BackupEnvelopeError(f"invalid base64 field: {label}")
    try:
        return base64.b64decode(value.encode("ascii"), validate=True)
    except Exception as exc:
        raise BackupEnvelopeError(f"invalid base64 field: {label}") from exc


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = int(getattr(st, "st_file_attributes", 0) or 0)
    return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def _reject_unsafe_path(path: Path, *, label: str) -> None:
    if _is_reparse_or_symlink(path):
        raise BackupEnvelopeError(f"refusing symlink or reparse point for {label}: {path}")


def _open_unique_temp(dest: Path) -> tuple[int, Path]:
    dest.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    for _ in range(16):
        candidate = dest.parent / f".{dest.name}.{secrets.token_hex(8)}.tmp"
        try:
            fd = os.open(candidate, flags, 0o600)
        except FileExistsError:
            continue
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        return fd, candidate
    raise BackupEnvelopeError(f"unable to allocate unique temp file for {dest}")


def _derive_chunk_nonce(base_nonce: bytes, chunk_index: int) -> bytes:
    if chunk_index < 0 or chunk_index > _MAX_CHUNK_INDEX:
        raise BackupEnvelopeError(f"chunk_index out of range: {chunk_index}")
    tail = struct.unpack(">I", base_nonce[8:12])[0] ^ chunk_index
    return base_nonce[:8] + struct.pack(">I", tail)


def _derive_trailer_nonce(base_nonce: bytes, chunk_count: int) -> bytes:
    if chunk_count < 1 or chunk_count > _MAX_CHUNK_INDEX:
        raise BackupEnvelopeError(f"chunk_count out of range: {chunk_count}")
    domain = bytes((base_nonce[7] ^ 0xFF,))
    tail = struct.unpack(">I", base_nonce[8:12])[0] ^ chunk_count
    return base_nonce[:7] + domain + struct.pack(">I", tail)


def _validate_argon2_params(memory_cost: int, iterations: int, lanes: int) -> None:
    if memory_cost < MIN_ARGON2_MEMORY_KIB:
        raise BackupEnvelopeError(
            f"argon2id memory_cost {memory_cost} KiB below minimum {MIN_ARGON2_MEMORY_KIB}"
        )
    if iterations < MIN_ARGON2_ITERATIONS:
        raise BackupEnvelopeError(
            f"argon2id iterations {iterations} below minimum {MIN_ARGON2_ITERATIONS}"
        )
    if lanes < MIN_ARGON2_LANES:
        raise BackupEnvelopeError(f"argon2id lanes {lanes} below minimum {MIN_ARGON2_LANES}")


def _derive_argon2_kek(
    passphrase: str,
    *,
    salt: bytes,
    memory_cost: int,
    iterations: int,
    lanes: int,
) -> bytes:
    if not passphrase:
        raise BackupEnvelopeError("passphrase must not be empty")
    _validate_argon2_params(memory_cost, iterations, lanes)
    if len(salt) < _SALT_LEN:
        raise BackupEnvelopeError(f"argon2id salt must be at least {_SALT_LEN} bytes")
    kdf = Argon2id(
        salt=salt,
        length=_KEY_LEN,
        iterations=iterations,
        lanes=lanes,
        memory_cost=memory_cost,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def _resolve_encrypt_kek(
    *,
    passphrase: str | None,
    kek: bytes | None,
    memory_cost: int = MIN_ARGON2_MEMORY_KIB,
    iterations: int = MIN_ARGON2_ITERATIONS,
    lanes: int = MIN_ARGON2_LANES,
) -> tuple[bytes, dict[str, Any]]:
    if (passphrase is None) == (kek is None):
        raise BackupEnvelopeError("provide exactly one of passphrase or kek")
    if kek is not None:
        if len(kek) != _KEY_LEN:
            raise BackupEnvelopeError(f"kek must be exactly {_KEY_LEN} bytes")
        return kek, {"algorithm": "raw_kek"}
    assert passphrase is not None
    salt = secrets.token_bytes(_SALT_LEN)
    derived = _derive_argon2_kek(
        passphrase,
        salt=salt,
        memory_cost=memory_cost,
        iterations=iterations,
        lanes=lanes,
    )
    kdf_meta: dict[str, Any] = {
        "algorithm": "argon2id",
        "salt": _b64e(salt),
        "memory_cost": memory_cost,
        "iterations": iterations,
        "lanes": lanes,
    }
    return derived, kdf_meta


def _resolve_decrypt_kek(
    kdf_meta: Any, *, passphrase: str | None, kek: bytes | None
) -> bytes:
    if (passphrase is None) == (kek is None):
        raise BackupEnvelopeError("provide exactly one of passphrase or kek")
    if not isinstance(kdf_meta, dict):
        raise BackupEnvelopeError("invalid kdf metadata in envelope header")
    algo = kdf_meta.get("algorithm")
    if algo == "raw_kek":
        if kek is None or len(kek) != _KEY_LEN:
            raise BackupEnvelopeError("envelope requires a 32-byte raw kek")
        return kek
    if algo == "argon2id":
        if passphrase is None:
            raise BackupEnvelopeError("envelope requires a passphrase")
        memory_cost = kdf_meta.get("memory_cost")
        iterations = kdf_meta.get("iterations")
        lanes = kdf_meta.get("lanes")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (memory_cost, iterations, lanes)):
            raise BackupEnvelopeError("invalid argon2id parameters in envelope header")
        salt = _b64d(kdf_meta.get("salt"), label="kdf.salt")
        return _derive_argon2_kek(
            passphrase,
            salt=salt,
            memory_cost=int(memory_cost),  # type: ignore[arg-type]
            iterations=int(iterations),  # type: ignore[arg-type]
            lanes=int(lanes),  # type: ignore[arg-type]
        )
    raise BackupEnvelopeError(f"unsupported kdf algorithm: {algo!r}")


def _wrap_aad(
    *,
    schema_version: str,
    key_id: str,
    installation_id: str,
    backup_ts: str,
    artifact_name: str,
) -> bytes:
    return _canonical_json(
        {
            "artifact_name": artifact_name,
            "backup_ts": backup_ts,
            "installation_id": installation_id,
            "key_id": key_id,
            "kind": "dek_wrap",
            "schema_version": schema_version,
        }
    )


def _chunk_aad(
    header: dict[str, Any], header_sha256: str, chunk_index: int, is_final: bool
) -> bytes:
    return _canonical_json(
        {
            "artifact_name": header["artifact_name"],
            "backup_ts": header["backup_ts"],
            "chunk_index": chunk_index,
            "header_sha256": header_sha256,
            "installation_id": header["installation_id"],
            "is_final": is_final,
            "kind": "chunk",
            "schema_version": header["schema_version"],
        }
    )


def _trailer_aad(header: dict[str, Any], header_sha256: str, chunk_count: int) -> bytes:
    return _canonical_json(
        {
            "artifact_name": header["artifact_name"],
            "backup_ts": header["backup_ts"],
            "chunk_count": chunk_count,
            "header_sha256": header_sha256,
            "installation_id": header["installation_id"],
            "is_final": True,
            "kind": "trailer",
            "schema_version": header["schema_version"],
        }
    )


def _public_kdf_summary(kdf_meta: dict[str, Any]) -> dict[str, Any]:
    if kdf_meta.get("algorithm") == "argon2id":
        return {
            "algorithm": "argon2id",
            "memory_cost": kdf_meta["memory_cost"],
            "iterations": kdf_meta["iterations"],
            "lanes": kdf_meta["lanes"],
        }
    return {"algorithm": str(kdf_meta.get("algorithm", ""))}


def _read_exact(fh: BinaryIO, length: int, *, label: str) -> bytes:
    data = fh.read(length)
    if len(data) != length:
        raise BackupEnvelopeError(f"truncated envelope while reading {label}")
    return data


def _read_and_validate_header(fh: BinaryIO) -> tuple[dict[str, Any], str]:
    magic = _read_exact(fh, len(_MAGIC), label="magic")
    if magic != _MAGIC:
        raise BackupEnvelopeError("invalid envelope magic")
    header_len = struct.unpack(">I", _read_exact(fh, 4, label="header_len"))[0]
    if header_len == 0 or header_len > _MAX_HEADER_LEN:
        raise BackupEnvelopeError(f"invalid envelope header length: {header_len}")
    header_bytes = _read_exact(fh, header_len, label="header")
    try:
        header = json.loads(header_bytes.decode("utf-8"))
    except Exception as exc:
        raise BackupEnvelopeError("invalid envelope header JSON") from exc
    if not isinstance(header, dict):
        raise BackupEnvelopeError("envelope header must be a JSON object")
    if header.get("schema_version") != ENVELOPE_SCHEMA_VERSION:
        raise BackupEnvelopeError(f"unsupported envelope schema: {header.get('schema_version')!r}")
    for field in ("installation_id", "backup_ts", "artifact_name", "key_id"):
        if not isinstance(header.get(field), str) or not header[field]:
            raise BackupEnvelopeError(f"missing or invalid header field: {field}")
    chunk_size = header.get("chunk_size")
    if not isinstance(chunk_size, int) or isinstance(chunk_size, bool) or chunk_size <= 0:
        raise BackupEnvelopeError("invalid chunk_size in envelope header")
    return header, hashlib.sha256(header_bytes).hexdigest()


def _stream_encrypt_chunks(
    src_fh: BinaryIO,
    out_fh: BinaryIO,
    cipher: AESGCM,
    header: dict[str, Any],
    header_sha256: str,
    base_nonce: bytes,
    ct_hasher: Any,
) -> tuple[str, int, int]:
    pt_hasher = hashlib.sha256()
    plaintext_bytes = 0
    chunk_count = 0
    current = src_fh.read(_CHUNK_SIZE)
    while True:
        nxt = src_fh.read(_CHUNK_SIZE)
        is_final = len(nxt) == 0
        pt_hasher.update(current)
        plaintext_bytes += len(current)
        nonce = _derive_chunk_nonce(base_nonce, chunk_count)
        aad = _chunk_aad(header, header_sha256, chunk_count, is_final)
        ct = cipher.encrypt(nonce, current, aad)
        frame = struct.pack(">IB", len(ct), _FLAG_FINAL if is_final else _FLAG_NONE) + ct
        out_fh.write(frame)
        ct_hasher.update(frame)
        chunk_count += 1
        if is_final:
            break
        current = nxt
    return pt_hasher.hexdigest(), plaintext_bytes, chunk_count


def encrypt_file_envelope(
    src: Path,
    dest: Path,
    *,
    installation_id: str,
    backup_ts: str,
    artifact_name: str,
    passphrase: str | None = None,
    kek: bytes | None = None,
    key_id: str = "default",
    dek: bytes | None = None,
) -> dict[str, Any]:
    """Encrypt ``src`` into an authenticated streaming envelope at ``dest``."""
    src_path, dest_path = Path(src), Path(dest)
    _reject_unsafe_path(src_path, label="src")
    _reject_unsafe_path(dest_path, label="dest")
    if not src_path.is_file():
        raise BackupEnvelopeError(f"source file not found: {src_path}")
    for val, name in (
        (installation_id, "installation_id"),
        (backup_ts, "backup_ts"),
        (artifact_name, "artifact_name"),
        (key_id, "key_id"),
    ):
        if not val:
            raise BackupEnvelopeError(f"{name} must not be empty")

    wrap_kek, kdf_meta = _resolve_encrypt_kek(passphrase=passphrase, kek=kek)
    active_dek = AESGCM.generate_key(bit_length=256) if dek is None else dek
    if len(active_dek) != _KEY_LEN:
        raise BackupEnvelopeError(f"dek must be exactly {_KEY_LEN} bytes")

    base_nonce = secrets.token_bytes(_NONCE_LEN)
    wrap_nonce = secrets.token_bytes(_NONCE_LEN)
    wrapped_dek = AESGCM(wrap_kek).encrypt(
        wrap_nonce,
        active_dek,
        _wrap_aad(
            schema_version=ENVELOPE_SCHEMA_VERSION,
            key_id=key_id,
            installation_id=installation_id,
            backup_ts=backup_ts,
            artifact_name=artifact_name,
        ),
    )
    header: dict[str, Any] = {
        "artifact_name": artifact_name,
        "backup_ts": backup_ts,
        "base_nonce": _b64e(base_nonce),
        "chunk_size": _CHUNK_SIZE,
        "installation_id": installation_id,
        "kdf": kdf_meta,
        "key_id": key_id,
        "schema_version": ENVELOPE_SCHEMA_VERSION,
        "wrap_nonce": _b64e(wrap_nonce),
        "wrapped_dek": _b64e(wrapped_dek),
    }
    header_bytes = _canonical_json(header)
    if len(header_bytes) > _MAX_HEADER_LEN:
        raise BackupEnvelopeError("envelope header exceeds maximum allowed size")
    header_sha256 = hashlib.sha256(header_bytes).hexdigest()

    fd, tmp_path = _open_unique_temp(dest_path)
    ct_hasher = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as out_fh, src_path.open("rb") as src_fh:
            prefix = _MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
            out_fh.write(prefix)
            ct_hasher.update(prefix)
            cipher = AESGCM(active_dek)
            artifact_sha256, plaintext_bytes, chunk_count = _stream_encrypt_chunks(
                src_fh, out_fh, cipher, header, header_sha256, base_nonce, ct_hasher
            )
            trailer_plain = _canonical_json(
                {
                    "artifact_sha256": artifact_sha256,
                    "chunk_count": chunk_count,
                    "plaintext_bytes": plaintext_bytes,
                }
            )
            trailer_ct = cipher.encrypt(
                _derive_trailer_nonce(base_nonce, chunk_count),
                trailer_plain,
                _trailer_aad(header, header_sha256, chunk_count),
            )
            trailer_frame = struct.pack(">I", len(trailer_ct)) + trailer_ct
            out_fh.write(trailer_frame)
            ct_hasher.update(trailer_frame)
            out_fh.flush()
            os.fsync(out_fh.fileno())
        ciphertext_bytes = tmp_path.stat().st_size
        os.replace(tmp_path, dest_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return {
        "schema_version": ENVELOPE_SCHEMA_VERSION,
        "installation_id": installation_id,
        "backup_ts": backup_ts,
        "artifact_name": artifact_name,
        "artifact_sha256": artifact_sha256,
        "ciphertext_sha256": ct_hasher.hexdigest(),
        "plaintext_bytes": plaintext_bytes,
        "ciphertext_bytes": ciphertext_bytes,
        "kdf": _public_kdf_summary(kdf_meta),
        "key_id": key_id,
        "chunk_count": chunk_count,
        "chunk_size": _CHUNK_SIZE,
        "header_sha256": header_sha256,
    }


def _decrypt_and_verify_stream(
    in_fh: BinaryIO,
    out_fh: BinaryIO,
    cipher: AESGCM,
    header: dict[str, Any],
    header_sha256: str,
    base_nonce: bytes,
) -> tuple[str, int, int]:
    max_ct_len = int(header["chunk_size"]) + _TAG_LEN
    pt_hasher = hashlib.sha256()
    plaintext_bytes = 0
    chunk_index = 0
    saw_final = False

    while not saw_final:
        meta = _read_exact(in_fh, 5, label="chunk_header")
        ct_len, flags = struct.unpack(">IB", meta)
        if flags not in (_FLAG_NONE, _FLAG_FINAL):
            raise BackupEnvelopeError(f"invalid chunk flags: {flags:#x}")
        if ct_len < _TAG_LEN or ct_len > max_ct_len:
            raise BackupEnvelopeError(f"invalid chunk ciphertext length: {ct_len}")
        is_final = flags == _FLAG_FINAL
        ct = _read_exact(in_fh, ct_len, label="chunk_ciphertext")
        nonce = _derive_chunk_nonce(base_nonce, chunk_index)
        aad = _chunk_aad(header, header_sha256, chunk_index, is_final)
        try:
            pt = cipher.decrypt(nonce, ct, aad)
        except InvalidTag as exc:
            raise BackupEnvelopeError(f"authentication failed for chunk {chunk_index}") from exc
        out_fh.write(pt)
        pt_hasher.update(pt)
        plaintext_bytes += len(pt)
        chunk_index += 1
        saw_final = is_final

    trailer_len = struct.unpack(">I", _read_exact(in_fh, 4, label="trailer_len"))[0]
    if trailer_len < _TAG_LEN or trailer_len > _MAX_HEADER_LEN:
        raise BackupEnvelopeError(f"invalid trailer length: {trailer_len}")
    trailer_ct = _read_exact(in_fh, trailer_len, label="trailer_ciphertext")
    try:
        trailer_raw = cipher.decrypt(
            _derive_trailer_nonce(base_nonce, chunk_index),
            trailer_ct,
            _trailer_aad(header, header_sha256, chunk_index),
        )
    except InvalidTag as exc:
        raise BackupEnvelopeError("authentication failed for envelope trailer") from exc
    if in_fh.read(1) != b"":
        raise BackupEnvelopeError("unexpected trailing bytes after envelope trailer")

    try:
        trailer = json.loads(trailer_raw.decode("utf-8"))
    except Exception as exc:
        raise BackupEnvelopeError("invalid envelope trailer JSON") from exc
    digest = pt_hasher.hexdigest()
    if (
        not isinstance(trailer, dict)
        or trailer.get("artifact_sha256") != digest
        or trailer.get("plaintext_bytes") != plaintext_bytes
        or trailer.get("chunk_count") != chunk_index
    ):
        raise BackupEnvelopeError("envelope trailer integrity mismatch")
    return digest, plaintext_bytes, chunk_index


def decrypt_file_envelope(
    src: Path,
    dest: Path,
    *,
    passphrase: str | None = None,
    kek: bytes | None = None,
) -> dict[str, Any]:
    """Decrypt and fully authenticate an envelope at ``src``, writing atomically to ``dest``."""
    src_path, dest_path = Path(src), Path(dest)
    _reject_unsafe_path(src_path, label="src")
    _reject_unsafe_path(dest_path, label="dest")
    if not src_path.is_file():
        raise BackupEnvelopeError(f"envelope file not found: {src_path}")

    with src_path.open("rb") as in_fh:
        header, header_sha256 = _read_and_validate_header(in_fh)
        base_nonce = _b64d(header.get("base_nonce"), label="base_nonce")
        wrap_nonce = _b64d(header.get("wrap_nonce"), label="wrap_nonce")
        wrapped_dek = _b64d(header.get("wrapped_dek"), label="wrapped_dek")
        if len(base_nonce) != _NONCE_LEN or len(wrap_nonce) != _NONCE_LEN:
            raise BackupEnvelopeError("invalid nonce length in envelope header")

        wrap_kek = _resolve_decrypt_kek(header.get("kdf"), passphrase=passphrase, kek=kek)
        try:
            active_dek = AESGCM(wrap_kek).decrypt(
                wrap_nonce,
                wrapped_dek,
                _wrap_aad(
                    schema_version=header["schema_version"],
                    key_id=header["key_id"],
                    installation_id=header["installation_id"],
                    backup_ts=header["backup_ts"],
                    artifact_name=header["artifact_name"],
                ),
            )
        except InvalidTag as exc:
            raise BackupEnvelopeError("failed to unwrap DEK (wrong key or tampered header)") from exc
        if len(active_dek) != _KEY_LEN:
            raise BackupEnvelopeError("unwrapped DEK has invalid length")

        fd, tmp_path = _open_unique_temp(dest_path)
        try:
            with os.fdopen(fd, "wb") as out_fh:
                artifact_sha256, plaintext_bytes, chunk_count = _decrypt_and_verify_stream(
                    in_fh, out_fh, AESGCM(active_dek), header, header_sha256, base_nonce
                )
                out_fh.flush()
                os.fsync(out_fh.fileno())
            os.replace(tmp_path, dest_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    ciphertext_hash = hashlib.sha256()
    with src_path.open("rb") as ct_fh:
        for block in iter(lambda: ct_fh.read(1024 * 1024), b""):
            ciphertext_hash.update(block)
    return {
        "schema_version": header["schema_version"],
        "installation_id": header["installation_id"],
        "backup_ts": header["backup_ts"],
        "artifact_name": header["artifact_name"],
        "artifact_sha256": artifact_sha256,
        "ciphertext_sha256": ciphertext_hash.hexdigest(),
        "plaintext_bytes": plaintext_bytes,
        "ciphertext_bytes": src_path.stat().st_size,
        "kdf": _public_kdf_summary(header["kdf"]),
        "key_id": header["key_id"],
        "chunk_count": chunk_count,
        "chunk_size": header["chunk_size"],
        "header_sha256": header_sha256,
    }


def _run_supervisor_dpapi(
    supervisor_path: Path, flag: str, payload: bytes, *, timeout: float
) -> bytes:
    exe = Path(supervisor_path)
    if not exe.is_file():
        raise BackupEnvelopeError(f"supervisor executable not found: {exe}")
    in_name, out_name = (
        ("dek.hex", "dek.dpapi") if flag == "--wrap-dek-dpapi" else ("dek.dpapi", "dek.hex")
    )
    with tempfile.TemporaryDirectory(prefix="tf_dpapi_") as tmp_dir:
        in_file = Path(tmp_dir) / in_name
        out_file = Path(tmp_dir) / out_name
        try:
            in_file.write_bytes(payload)
            if hasattr(os, "chmod"):
                os.chmod(in_file, 0o600)
            cmd = [str(exe), flag, str(in_file), str(out_file)]
            try:
                proc = subprocess.run(  # noqa: S603  # nosec B603
                    cmd, capture_output=True, check=False, timeout=timeout, shell=False
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise BackupEnvelopeError(f"supervisor {flag} invocation failed: {exc}") from exc
            if proc.returncode != 0 or not out_file.is_file():
                stderr = proc.stderr.decode("utf-8", errors="replace").strip()[:300]
                raise BackupEnvelopeError(
                    f"supervisor {flag} failed (rc={proc.returncode}): {stderr}"
                )
            return out_file.read_bytes()
        finally:
            in_file.unlink(missing_ok=True)
            out_file.unlink(missing_ok=True)


def dpapi_wrap_dek_via_supervisor(
    dek: bytes, *, supervisor_path: Path, timeout: float = 30.0
) -> bytes:
    """Wrap a 32-byte DEK using the desktop supervisor DPAPI helper."""
    if len(dek) != _KEY_LEN:
        raise BackupEnvelopeError(f"dek must be exactly {_KEY_LEN} bytes")
    return _run_supervisor_dpapi(
        supervisor_path, "--wrap-dek-dpapi", dek.hex().encode("ascii"), timeout=timeout
    )


def dpapi_unwrap_dek_via_supervisor(
    wrapped_dek: bytes, *, supervisor_path: Path, timeout: float = 30.0
) -> bytes:
    """Unwrap a DPAPI-protected DEK using the desktop supervisor helper."""
    if not wrapped_dek:
        raise BackupEnvelopeError("wrapped_dek must not be empty")
    raw_hex = _run_supervisor_dpapi(
        supervisor_path, "--unwrap-dek-dpapi", wrapped_dek, timeout=timeout
    )
    try:
        hex_text = raw_hex.decode("ascii")
    except UnicodeDecodeError as exc:
        raise BackupEnvelopeError("supervisor unwrapped DEK is not valid ASCII hex") from exc
    if len(hex_text) != _KEY_LEN * 2:
        raise BackupEnvelopeError("supervisor unwrapped DEK hex has invalid length")
    try:
        raw = bytes.fromhex(hex_text)
    except ValueError as exc:
        raise BackupEnvelopeError("supervisor unwrapped DEK is not valid hex") from exc
    if len(raw) != _KEY_LEN:
        raise BackupEnvelopeError("supervisor unwrapped DEK has invalid length")
    return raw


class MissionDekRegistry:
    """Per-mission wrapped DEK registry supporting crypto-shredding (AUD-24)."""

    def __init__(self, master_kek: bytes, *, store_path: Path | None = None) -> None:
        if len(master_kek) != _KEY_LEN:
            raise BackupEnvelopeError(f"master_kek must be exactly {_KEY_LEN} bytes")
        self._master_kek = master_kek
        self._store_path = Path(store_path) if store_path is not None else None
        self._lock = threading.Lock()
        self._entries: dict[str, dict[str, Any]] = {}
        self._shredded: dict[str, str] = {}

    @staticmethod
    def _mission_aad(mission_id: str, tenant_id: str, key_id: str) -> bytes:
        return _canonical_json(
            {
                "key_id": key_id,
                "kind": "mission_dek",
                "mission_id": mission_id,
                "schema_version": _REGISTRY_SCHEMA_VERSION,
                "tenant_id": tenant_id,
            }
        )

    def get_or_create_dek(self, mission_id: str, *, tenant_id: str = "default") -> bytes:
        """Return the mission DEK, creating and wrapping a new one if absent."""
        if not mission_id or not tenant_id:
            raise BackupEnvelopeError("mission_id and tenant_id must not be empty")
        with self._lock:
            if mission_id in self._shredded:
                raise BackupEnvelopeError(f"mission {mission_id!r} has been crypto-shredded")
            existing = self._entries.get(mission_id)
            if existing is not None:
                return self._unwrap_entry(mission_id, existing)
            dek = AESGCM.generate_key(bit_length=256)
            nonce = secrets.token_bytes(_NONCE_LEN)
            key_id = f"mission:{mission_id}"
            wrapped = AESGCM(self._master_kek).encrypt(
                nonce, dek, self._mission_aad(mission_id, tenant_id, key_id)
            )
            self._entries[mission_id] = {
                "tenant_id": tenant_id,
                "key_id": key_id,
                "nonce": _b64e(nonce),
                "wrapped_dek": _b64e(wrapped),
                "created_at": datetime.now(UTC).isoformat(),
            }
            self._persist_locked()
            return dek

    def _unwrap_entry(self, mission_id: str, entry: dict[str, Any]) -> bytes:
        nonce = _b64d(entry.get("nonce"), label="mission.nonce")
        wrapped = _b64d(entry.get("wrapped_dek"), label="mission.wrapped_dek")
        tenant_id = str(entry.get("tenant_id", ""))
        key_id = str(entry.get("key_id", ""))
        try:
            dek = AESGCM(self._master_kek).decrypt(
                nonce, wrapped, self._mission_aad(mission_id, tenant_id, key_id)
            )
        except InvalidTag as exc:
            raise BackupEnvelopeError(f"failed to unwrap DEK for mission {mission_id!r}") from exc
        if len(dek) != _KEY_LEN:
            raise BackupEnvelopeError(f"unwrapped DEK length invalid for mission {mission_id!r}")
        return dek

    def get_dek(self, mission_id: str) -> bytes | None:
        """Return the unwrapped DEK for ``mission_id``, or ``None`` if absent/shredded."""
        with self._lock:
            if mission_id in self._shredded:
                return None
            entry = self._entries.get(mission_id)
            return None if entry is None else self._unwrap_entry(mission_id, entry)

    def is_shredded(self, mission_id: str) -> bool:
        """Return ``True`` if ``mission_id`` has been crypto-shredded."""
        with self._lock:
            return mission_id in self._shredded

    def crypto_shred_mission(self, mission_id: str) -> bool:
        """Delete a mission's wrapped DEK so its encrypted backups are unrecoverable."""
        if not mission_id:
            raise BackupEnvelopeError("mission_id must not be empty")
        with self._lock:
            existed = self._entries.pop(mission_id, None) is not None
            self._shredded[mission_id] = datetime.now(UTC).isoformat()
            self._persist_locked()
            return existed

    def _persist_locked(self) -> None:
        if self._store_path is None:
            return
        self._write_to(self._store_path)

    def _write_to(self, path: Path) -> None:
        _reject_unsafe_path(path, label="registry_path")
        payload = json.dumps(
            {
                "schema_version": _REGISTRY_SCHEMA_VERSION,
                "entries": self._entries,
                "shredded": self._shredded,
            },
            indent=2,
            sort_keys=True,
        ) + "\n"
        fd, tmp_path = _open_unique_temp(path)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload.encode("utf-8"))
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def save(self, path: Path | None = None) -> None:
        """Persist the registry atomically to ``path`` or the configured store path."""
        target = Path(path) if path is not None else self._store_path
        if target is None:
            raise BackupEnvelopeError("no store_path configured for MissionDekRegistry")
        with self._lock:
            self._write_to(target)

    @classmethod
    def load(cls, path: Path, master_kek: bytes) -> MissionDekRegistry:
        """Load a persisted mission DEK registry from ``path`` using ``master_kek``."""
        registry_path = Path(path)
        _reject_unsafe_path(registry_path, label="registry_path")
        try:
            data = json.loads(registry_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise BackupEnvelopeError(f"failed to load mission DEK registry: {exc}") from exc
        if not isinstance(data, dict) or data.get("schema_version") != _REGISTRY_SCHEMA_VERSION:
            raise BackupEnvelopeError("invalid mission DEK registry schema")
        reg = cls(master_kek, store_path=registry_path)
        entries = data.get("entries")
        shredded = data.get("shredded")
        if not isinstance(entries, dict) or not isinstance(shredded, dict):
            raise BackupEnvelopeError("invalid mission DEK registry contents")
        reg._entries = dict(entries)
        reg._shredded = {str(k): str(v) for k, v in shredded.items()}
        return reg
