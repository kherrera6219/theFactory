"""Tests for streaming AEAD backup envelope encryption (AUD-08, AUD-24)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from shared_runtime import backup_encryption as be


def _read_envelope_parts(path: Path) -> tuple[bytes, dict[str, object], list[tuple[int, int, bytes]], bytes]:
    raw = path.read_bytes()
    assert raw[:8] == b"TFBENV01"
    header_len = struct.unpack(">I", raw[8:12])[0]
    header_bytes = raw[12 : 12 + header_len]
    header = json.loads(header_bytes.decode("utf-8"))
    pos = 12 + header_len
    chunks: list[tuple[int, int, bytes]] = []
    while True:
        ct_len, flags = struct.unpack(">IB", raw[pos : pos + 5])
        pos += 5
        ct = raw[pos : pos + ct_len]
        pos += ct_len
        chunks.append((ct_len, flags, ct))
        if flags & 0x01:
            break
    trailer = raw[pos:]
    return header_bytes, header, chunks, trailer


def _write_envelope_parts(
    path: Path, header_bytes: bytes, chunks: list[tuple[int, int, bytes]], trailer: bytes
) -> None:
    buf = bytearray(b"TFBENV01")
    buf.extend(struct.pack(">I", len(header_bytes)))
    buf.extend(header_bytes)
    for ct_len, flags, ct in chunks:
        buf.extend(struct.pack(">IB", ct_len, flags))
        buf.extend(ct)
    buf.extend(trailer)
    path.write_bytes(bytes(buf))


def _assert_no_partial_or_tmp(directory: Path, dest: Path) -> None:
    assert not dest.exists()
    leftovers = [p for p in directory.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []


def test_public_contract_constants() -> None:
    assert be.ENVELOPE_SCHEMA_VERSION == "backup_envelope.v1"
    assert be.MIN_ARGON2_MEMORY_KIB == 65536
    assert be.MIN_ARGON2_ITERATIONS == 3
    assert be.MIN_ARGON2_LANES == 4
    assert issubclass(be.BackupEnvelopeError, RuntimeError)


@pytest.mark.parametrize("payload_len", [0, 17, 65536, 170 * 1024 + 37])
def test_roundtrip_kek_empty_small_and_multichunk(tmp_path: Path, payload_len: int) -> None:
    kek = os.urandom(32)
    payload = os.urandom(payload_len)
    src = tmp_path / f"in_{payload_len}.bin"
    enc = tmp_path / f"in_{payload_len}.bin.enc"
    out = tmp_path / f"out_{payload_len}.bin"
    src.write_bytes(payload)

    enc_meta = be.encrypt_file_envelope(
        src,
        enc,
        installation_id="inst-alpha",
        backup_ts="20270102_000000",
        artifact_name=src.name,
        kek=kek,
        key_id="kek-v1",
    )
    dec_meta = be.decrypt_file_envelope(enc, out, kek=kek)

    expected_sha = hashlib.sha256(payload).hexdigest()
    assert out.read_bytes() == payload
    assert enc_meta["schema_version"] == "backup_envelope.v1"
    assert enc_meta["installation_id"] == "inst-alpha"
    assert enc_meta["backup_ts"] == "20270102_000000"
    assert enc_meta["artifact_name"] == src.name
    assert enc_meta["artifact_sha256"] == expected_sha
    assert enc_meta["plaintext_bytes"] == payload_len
    assert enc_meta["ciphertext_bytes"] == enc.stat().st_size
    assert enc_meta["ciphertext_sha256"] == hashlib.sha256(enc.read_bytes()).hexdigest()
    assert enc_meta["kdf"] == {"algorithm": "raw_kek"}
    assert enc_meta["key_id"] == "kek-v1"
    assert enc_meta["chunk_count"] >= 1
    if payload_len > 150 * 1024:
        assert enc_meta["chunk_count"] >= 3
    assert dec_meta["artifact_sha256"] == expected_sha
    assert dec_meta["chunk_count"] == enc_meta["chunk_count"]


def test_roundtrip_real_argon2id_64mib(tmp_path: Path) -> None:
    payload = b"theFactory real argon2id envelope check " * 512
    src = tmp_path / "argon_in.bin"
    enc = tmp_path / "argon.enc"
    out = tmp_path / "argon_out.bin"
    src.write_bytes(payload)

    enc_meta = be.encrypt_file_envelope(
        src,
        enc,
        installation_id="inst-a2",
        backup_ts="20270102_010203",
        artifact_name="argon_in.bin",
        passphrase="correct horse battery staple",
    )
    assert enc_meta["kdf"] == {
        "algorithm": "argon2id",
        "memory_cost": 65536,
        "iterations": 3,
        "lanes": 4,
    }
    dec_meta = be.decrypt_file_envelope(enc, out, passphrase="correct horse battery staple")
    assert out.read_bytes() == payload
    assert dec_meta["artifact_sha256"] == enc_meta["artifact_sha256"]

    bad_out = tmp_path / "argon_bad.bin"
    with pytest.raises(be.BackupEnvelopeError, match="unwrap DEK"):
        be.decrypt_file_envelope(enc, bad_out, passphrase="wrong passphrase")
    _assert_no_partial_or_tmp(tmp_path, bad_out)


def test_tamper_detection_leaves_no_partial_dest(tmp_path: Path) -> None:
    kek = os.urandom(32)
    payload = os.urandom(180 * 1024)
    src = tmp_path / "multi.bin"
    enc = tmp_path / "multi.bin.enc"
    src.write_bytes(payload)
    be.encrypt_file_envelope(
        src,
        enc,
        installation_id="inst-1",
        backup_ts="20270102_000000",
        artifact_name="multi.bin",
        kek=kek,
    )
    header_bytes, header, chunks, trailer = _read_envelope_parts(enc)
    assert len(chunks) >= 3

    # 1. Flipped ciphertext byte in chunk 0
    bad1 = tmp_path / "flip_ct.enc"
    ct0 = bytearray(chunks[0][2])
    ct0[5] ^= 0x01
    _write_envelope_parts(bad1, header_bytes, [(chunks[0][0], chunks[0][1], bytes(ct0)), *chunks[1:]], trailer)
    out1 = tmp_path / "out1.bin"
    with pytest.raises(be.BackupEnvelopeError, match="chunk 0"):
        be.decrypt_file_envelope(bad1, out1, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out1)

    # 2. Flipped header byte (mutates artifact_name)
    bad2 = tmp_path / "flip_hdr.enc"
    mut_header = dict(header, artifact_name="other.bin")
    _write_envelope_parts(bad2, json.dumps(mut_header, sort_keys=True, separators=(",", ":")).encode("utf-8"), chunks, trailer)
    out2 = tmp_path / "out2.bin"
    with pytest.raises(be.BackupEnvelopeError):
        be.decrypt_file_envelope(bad2, out2, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out2)

    # 3. Truncated chunk
    bad3 = tmp_path / "trunc.enc"
    bad3.write_bytes(enc.read_bytes()[:-10])
    out3 = tmp_path / "out3.bin"
    with pytest.raises(be.BackupEnvelopeError):
        be.decrypt_file_envelope(bad3, out3, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out3)

    # 4. Appended trailing byte
    bad4 = tmp_path / "append.enc"
    bad4.write_bytes(enc.read_bytes() + b"\x00")
    out4 = tmp_path / "out4.bin"
    with pytest.raises(be.BackupEnvelopeError, match="trailing bytes"):
        be.decrypt_file_envelope(bad4, out4, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out4)

    # 5. Swapped chunks (chunk 0 <-> chunk 1)
    bad5 = tmp_path / "swap.enc"
    _write_envelope_parts(bad5, header_bytes, [chunks[1], chunks[0], *chunks[2:]], trailer)
    out5 = tmp_path / "out5.bin"
    with pytest.raises(be.BackupEnvelopeError, match="chunk 0"):
        be.decrypt_file_envelope(bad5, out5, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out5)

    # 6. Flipped trailer byte
    bad6 = tmp_path / "trailer.enc"
    tr = bytearray(trailer)
    tr[-1] ^= 0x80
    _write_envelope_parts(bad6, header_bytes, chunks, bytes(tr))
    out6 = tmp_path / "out6.bin"
    with pytest.raises(be.BackupEnvelopeError, match="trailer"):
        be.decrypt_file_envelope(bad6, out6, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out6)

    # 7. Wrong KEK
    out7 = tmp_path / "out7.bin"
    with pytest.raises(be.BackupEnvelopeError, match="unwrap DEK"):
        be.decrypt_file_envelope(enc, out7, kek=os.urandom(32))
    _assert_no_partial_or_tmp(tmp_path, out7)


def test_rejects_weak_argon2_params_and_invalid_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "s.bin"
    src.write_bytes(b"data")
    enc = tmp_path / "s.enc"
    out = tmp_path / "out.bin"

    # Empty passphrase rejected
    with pytest.raises(be.BackupEnvelopeError, match="empty"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="s.bin", passphrase=""
        )

    # Both or neither key material rejected
    with pytest.raises(be.BackupEnvelopeError, match="exactly one"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="s.bin"
        )
    with pytest.raises(be.BackupEnvelopeError, match="exactly one"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="s.bin",
            passphrase="pw", kek=os.urandom(32),
        )

    # Bad KEK/DEK lengths rejected
    with pytest.raises(be.BackupEnvelopeError, match="32 bytes"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="s.bin", kek=b"short"
        )
    with pytest.raises(be.BackupEnvelopeError, match="32 bytes"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="s.bin",
            kek=os.urandom(32), dek=b"short",
        )

    # Crafted envelope header with weak Argon2id params rejected on decrypt
    weak_header = {
        "artifact_name": "s.bin",
        "backup_ts": "t",
        "base_nonce": base64.b64encode(b"\x00" * 12).decode("ascii"),
        "chunk_size": 65536,
        "installation_id": "i",
        "kdf": {
            "algorithm": "argon2id",
            "salt": base64.b64encode(b"\x01" * 16).decode("ascii"),
            "memory_cost": 1024,
            "iterations": 1,
            "lanes": 1,
        },
        "key_id": "default",
        "schema_version": be.ENVELOPE_SCHEMA_VERSION,
        "wrap_nonce": base64.b64encode(b"\x02" * 12).decode("ascii"),
        "wrapped_dek": base64.b64encode(b"\x03" * 48).decode("ascii"),
    }
    weak_enc = tmp_path / "weak.enc"
    _write_envelope_parts(
        weak_enc,
        json.dumps(weak_header, sort_keys=True, separators=(",", ":")).encode("utf-8"),
        [],
        b"",
    )
    with pytest.raises(be.BackupEnvelopeError, match="below minimum"):
        be.decrypt_file_envelope(weak_enc, out, passphrase="pw")
    _assert_no_partial_or_tmp(tmp_path, out)

    # Symlink / reparse point rejected
    monkeypatch.setattr(be, "_is_reparse_or_symlink", lambda p: p == src)
    with pytest.raises(be.BackupEnvelopeError, match="symlink or reparse"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="s.bin", kek=os.urandom(32)
        )


def test_supervisor_dpapi_helpers_use_list_argv_no_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sup = tmp_path / "supervisor.exe"
    fake_sup.write_bytes(b"stub")
    dek = os.urandom(32)
    seen: list[tuple[list[str], dict[str, object]]] = []
    wrap_inputs: list[bytes] = []

    def fake_run(cmd: list[str], **kwargs: object) -> MagicMock:
        seen.append((cmd, kwargs))
        assert len(cmd) == 4
        assert "--input" not in cmd
        assert "--output" not in cmd
        in_path = Path(cmd[2])
        out_path = Path(cmd[3])
        raw = in_path.read_bytes()
        if cmd[1] == "--wrap-dek-dpapi":
            wrap_inputs.append(raw)
            out_path.write_bytes(b"DPAPI:" + raw)
        else:
            out_path.write_bytes(raw.removeprefix(b"DPAPI:"))
        return MagicMock(returncode=0, stderr=b"")

    monkeypatch.setattr(be.subprocess, "run", fake_run)
    wrapped = be.dpapi_wrap_dek_via_supervisor(dek, supervisor_path=fake_sup)
    unwrapped = be.dpapi_unwrap_dek_via_supervisor(wrapped, supervisor_path=fake_sup)
    assert unwrapped == dek
    assert wrap_inputs == [dek.hex().encode("ascii")]
    assert len(seen) == 2
    for cmd, kwargs in seen:
        assert isinstance(cmd, list)
        assert kwargs["shell"] is False
        assert kwargs["timeout"] == 30.0
        # Temp dir cleaned up immediately after invocation
        assert not Path(cmd[2]).exists()
        assert not Path(cmd[3]).exists()

    # Reject malformed unwrapped hex outputs (wrong length, non-hex, non-ASCII)
    for bad_output, match in [
        (b"ab" * 16, "length"),
        (b"zz" * 32, "hex"),
        (b"\xff" * 64, "ASCII"),
        (b"aa" * 31 + b"  ", "length"),
    ]:

        def fake_bad_run(
            cmd: list[str], _out: bytes = bad_output, **kwargs: object
        ) -> MagicMock:
            Path(cmd[3]).write_bytes(_out)
            return MagicMock(returncode=0, stderr=b"")

        monkeypatch.setattr(be.subprocess, "run", fake_bad_run)
        with pytest.raises(be.BackupEnvelopeError, match=match):
            be.dpapi_unwrap_dek_via_supervisor(b"cipher", supervisor_path=fake_sup)


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI supervisor helper is Windows-only")
def test_supervisor_dpapi_live_roundtrip() -> None:
    supervisor_bin = (
        Path(__file__).resolve().parents[2]
        / "runtime"
        / "target"
        / "debug"
        / "thefactory-supervisor.exe"
    )
    if not supervisor_bin.is_file():
        pytest.skip(f"supervisor binary not present: {supervisor_bin}")

    dek = os.urandom(32)
    wrapped = be.dpapi_wrap_dek_via_supervisor(dek, supervisor_path=supervisor_bin)
    assert wrapped != dek
    assert wrapped != dek.hex().encode("ascii")
    assert len(wrapped) > 32
    unwrapped = be.dpapi_unwrap_dek_via_supervisor(wrapped, supervisor_path=supervisor_bin)
    assert unwrapped == dek


def test_mission_dek_registry_crypto_shred(tmp_path: Path) -> None:
    master = os.urandom(32)
    store = tmp_path / "mission_deks.json"
    reg = be.MissionDekRegistry(master, store_path=store)

    m_dek = reg.get_or_create_dek("mission-42", tenant_id="tenant-a")
    assert reg.get_or_create_dek("mission-42", tenant_id="tenant-a") == m_dek

    src = tmp_path / "mission.bin"
    enc = tmp_path / "mission.enc"
    src.write_bytes(b"sensitive mission payload")
    be.encrypt_file_envelope(
        src,
        enc,
        installation_id="inst-1",
        backup_ts="20270102_000000",
        artifact_name="mission.bin",
        kek=m_dek,
        key_id="mission:mission-42",
    )

    # Reload from disk and verify intact before shredding
    reloaded = be.MissionDekRegistry.load(store, master)
    assert reloaded.get_dek("mission-42") == m_dek
    assert reloaded.is_shredded("mission-42") is False

    # Crypto-shred deletes wrapped DEK so historical backup is unrecoverable
    assert reloaded.crypto_shred_mission("mission-42") is True
    assert reloaded.crypto_shred_mission("mission-42") is False
    assert reloaded.is_shredded("mission-42") is True
    assert reloaded.get_dek("mission-42") is None
    with pytest.raises(be.BackupEnvelopeError, match="crypto-shredded"):
        reloaded.get_or_create_dek("mission-42", tenant_id="tenant-a")

    # Persisted file no longer holds mission-42 wrapped DEK
    persisted = json.loads(store.read_text(encoding="utf-8"))
    assert "mission-42" not in persisted["entries"]
    assert "mission-42" in persisted["shredded"]

    # Attempting to decrypt with wrong/new key fails
    out = tmp_path / "recovered.bin"
    with pytest.raises(be.BackupEnvelopeError):
        be.decrypt_file_envelope(enc, out, kek=os.urandom(32))
    _assert_no_partial_or_tmp(tmp_path, out)


def test_argon2_dos_upper_bounds_ratio_salt_and_error_wrapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "dos.bin"
    src.write_bytes(b"payload")
    out = tmp_path / "dos.out"

    def _make_enc(name: str, kdf_overrides: dict[str, object]) -> Path:
        kdf = {
            "algorithm": "argon2id",
            "salt": base64.b64encode(b"\x01" * 16).decode("ascii"),
            "memory_cost": be.MIN_ARGON2_MEMORY_KIB,
            "iterations": be.MIN_ARGON2_ITERATIONS,
            "lanes": be.MIN_ARGON2_LANES,
            **kdf_overrides,
        }
        hdr = {
            "artifact_name": "dos.bin",
            "backup_ts": "t",
            "base_nonce": base64.b64encode(b"\x00" * 12).decode("ascii"),
            "chunk_size": 65536,
            "installation_id": "i",
            "kdf": kdf,
            "key_id": "default",
            "schema_version": be.ENVELOPE_SCHEMA_VERSION,
            "wrap_nonce": base64.b64encode(b"\x02" * 12).decode("ascii"),
            "wrapped_dek": base64.b64encode(b"\x03" * 48).decode("ascii"),
        }
        path = tmp_path / name
        _write_envelope_parts(
            path,
            json.dumps(hdr, sort_keys=True, separators=(",", ":")).encode("utf-8"),
            [],
            b"",
        )
        return path

    for idx, (overrides, match) in enumerate(
        [
            ({"memory_cost": be.MAX_ARGON2_MEMORY_KIB + 1}, "exceeds maximum"),
            ({"iterations": be.MAX_ARGON2_ITERATIONS + 1}, "exceeds maximum"),
            ({"lanes": be.MAX_ARGON2_LANES + 1}, "exceeds maximum"),
            ({"salt": base64.b64encode(b"\x01" * 8).decode("ascii")}, "salt must be between"),
            ({"salt": base64.b64encode(b"\x01" * 65).decode("ascii")}, "salt must be between"),
        ]
    ):
        with pytest.raises(be.BackupEnvelopeError, match=match):
            be.decrypt_file_envelope(_make_enc(f"dos_{idx}.enc", overrides), out, passphrase="pw")

    # memory_cost < 8 * lanes check
    monkeypatch.setattr(be, "MIN_ARGON2_MEMORY_KIB", 16)
    with pytest.raises(be.BackupEnvelopeError, match="8 \\* lanes"):
        be._validate_argon2_params(16, be.MIN_ARGON2_ITERATIONS, be.MIN_ARGON2_LANES)
    monkeypatch.setattr(be, "MIN_ARGON2_MEMORY_KIB", 65536)

    # Argon2id MemoryError / OverflowError / ValueError wrapped in BackupEnvelopeError
    for exc_cls in (ValueError, OverflowError, MemoryError):
        def _boom(*a: object, _e: type[Exception] = exc_cls, **kw: object) -> object:
            raise _e("boom")

        monkeypatch.setattr(be, "Argon2id", _boom)
        with pytest.raises(be.BackupEnvelopeError, match="key derivation failed"):
            be._derive_argon2_kek(
                "secret-pw",
                salt=b"\x01" * 16,
                memory_cost=be.MIN_ARGON2_MEMORY_KIB,
                iterations=be.MIN_ARGON2_ITERATIONS,
                lanes=be.MIN_ARGON2_LANES,
            )


def test_chunk_size_upper_cap_and_passphrase_key_id_validation(tmp_path: Path) -> None:
    src = tmp_path / "p.bin"
    src.write_bytes(b"abc")
    enc = tmp_path / "p.enc"
    out = tmp_path / "p.out"

    with pytest.raises(be.BackupEnvelopeError, match="whitespace"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="p.bin", passphrase="   \t"
        )
    for bad_key_id in ("bad id", "bad/id", "foo:bar", "mission:", "a" * 65, "../key"):
        with pytest.raises(be.BackupEnvelopeError, match="invalid key_id"):
            be.encrypt_file_envelope(
                src, enc, installation_id="i", backup_ts="t", artifact_name="p.bin",
                kek=os.urandom(32), key_id=bad_key_id,
            )

    hdr = {
        "artifact_name": "p.bin",
        "backup_ts": "t",
        "base_nonce": base64.b64encode(b"\x00" * 12).decode("ascii"),
        "chunk_size": be._MAX_CHUNK_SIZE + 1,
        "installation_id": "i",
        "kdf": {"algorithm": "raw_kek"},
        "key_id": "default",
        "schema_version": be.ENVELOPE_SCHEMA_VERSION,
        "wrap_nonce": base64.b64encode(b"\x02" * 12).decode("ascii"),
        "wrapped_dek": base64.b64encode(b"\x03" * 48).decode("ascii"),
    }
    bad_chunk = tmp_path / "big_chunk.enc"
    _write_envelope_parts(
        bad_chunk, json.dumps(hdr, sort_keys=True, separators=(",", ":")).encode("utf-8"), [], b""
    )
    with pytest.raises(be.BackupEnvelopeError, match="chunk_size"):
        be.decrypt_file_envelope(bad_chunk, out, kek=os.urandom(32))


def test_ancestor_symlink_hardlink_and_single_pass_decrypt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = tmp_path / "parent"
    sub.mkdir()
    src = sub / "f.bin"
    src.write_bytes(b"hello world" * 100)
    enc = sub / "f.enc"
    out = sub / "f.out"
    kek = os.urandom(32)

    # Ancestor directory flagged as symlink/reparse point is rejected
    real_check = be._is_reparse_or_symlink
    monkeypatch.setattr(be, "_is_reparse_or_symlink", lambda p: p == sub)
    with pytest.raises(be.BackupEnvelopeError, match="symlink or reparse"):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="f.bin", kek=kek
        )
    monkeypatch.setattr(be, "_is_reparse_or_symlink", real_check)

    # Hardlinked source file rejected
    hardlink = sub / "f_link.bin"
    os.link(src, hardlink)
    try:
        with pytest.raises(be.BackupEnvelopeError, match="hardlinked"):
            be.encrypt_file_envelope(
                hardlink, enc, installation_id="i", backup_ts="t", artifact_name="f.bin", kek=kek
            )
    finally:
        hardlink.unlink(missing_ok=True)

    # Single-pass decrypt does not reopen src path a second time
    enc_meta = be.encrypt_file_envelope(
        src, enc, installation_id="i", backup_ts="t", artifact_name="f.bin", kek=kek
    )
    open_calls: list[Path] = []
    real_open = be._open_regular_readonly

    def tracking_open(path: Path, *, label: str):
        open_calls.append(path)
        return real_open(path, label=label)

    monkeypatch.setattr(be, "_open_regular_readonly", tracking_open)
    dec_meta = be.decrypt_file_envelope(enc, out, kek=kek)
    assert open_calls == [enc]
    assert dec_meta["ciphertext_sha256"] == enc_meta["ciphertext_sha256"]
    assert dec_meta["ciphertext_bytes"] == enc_meta["ciphertext_bytes"]


def test_supervisor_dpapi_output_cap_and_stderr_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sup = tmp_path / "sup.exe"
    fake_sup.write_bytes(b"stub")

    def fake_big_out(cmd: list[str], **kwargs: object) -> MagicMock:
        Path(cmd[3]).write_bytes(b"A" * (be._MAX_DPAPI_OUTPUT_BYTES + 10))
        return MagicMock(returncode=0, stderr=b"")

    monkeypatch.setattr(be.subprocess, "run", fake_big_out)
    with pytest.raises(be.BackupEnvelopeError, match="exceeds maximum size"):
        be.dpapi_wrap_dek_via_supervisor(os.urandom(32), supervisor_path=fake_sup)

    secret_hex = "ab" * 32
    def fake_err(cmd: list[str], **kwargs: object) -> MagicMock:
        return MagicMock(returncode=1, stderr=f"bad key\n{secret_hex}".encode("utf-8"))

    monkeypatch.setattr(be.subprocess, "run", fake_err)
    with pytest.raises(be.BackupEnvelopeError) as exc_info:
        be.dpapi_wrap_dek_via_supervisor(os.urandom(32), supervisor_path=fake_sup)
    assert secret_hex not in str(exc_info.value)
    assert "<redacted>" in str(exc_info.value)


def test_mission_registry_tenant_isolation_rollback_and_load_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    master = os.urandom(32)
    store = tmp_path / "reg.json"
    reg = be.MissionDekRegistry(master, store_path=store)

    reg.get_or_create_dek("m1", tenant_id="tenant-a")
    with pytest.raises(be.BackupEnvelopeError, match="tenant mismatch"):
        reg.get_or_create_dek("m1", tenant_id="tenant-b")

    # Persist failure does not mutate in-memory state on create or shred
    def _fail_write(*a: object, **kw: object) -> None:
        raise be.BackupEnvelopeError("disk full")

    monkeypatch.setattr(reg, "_write_to", _fail_write)
    with pytest.raises(be.BackupEnvelopeError, match="disk full"):
        reg.get_or_create_dek("m2", tenant_id="tenant-a")
    assert reg.get_dek("m2") is None

    with pytest.raises(be.BackupEnvelopeError, match="disk full"):
        reg.crypto_shred_mission("m1")
    assert reg.is_shredded("m1") is False
    assert reg.get_dek("m1") is not None

    monkeypatch.undo()
    assert reg.crypto_shred_mission("m1") is True
    first_ts = json.loads(store.read_text(encoding="utf-8"))["shredded"]["m1"]
    assert reg.crypto_shred_mission("m1") is False
    second_ts = json.loads(store.read_text(encoding="utf-8"))["shredded"]["m1"]
    assert second_ts == first_ts

    # Load rejects overlap, bad entry shape, and oversized file
    overlap = tmp_path / "overlap.json"
    overlap.write_text(
        json.dumps(
            {
                "schema_version": "mission_dek_registry.v1",
                "entries": {"m1": {"tenant_id": "t", "key_id": "k", "nonce": "n", "wrapped_dek": "w"}},
                "shredded": {"m1": "2027-01-01T00:00:00+00:00"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(be.BackupEnvelopeError, match="overlap"):
        be.MissionDekRegistry.load(overlap, master)

    bad_entry = tmp_path / "bad_entry.json"
    bad_entry.write_text(
        json.dumps(
            {
                "schema_version": "mission_dek_registry.v1",
                "entries": {"m1": {"tenant_id": 123, "key_id": "k", "nonce": "n", "wrapped_dek": "w"}},
                "shredded": {},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(be.BackupEnvelopeError, match="invalid entry field"):
        be.MissionDekRegistry.load(bad_entry, master)

    monkeypatch.setattr(be, "_MAX_REGISTRY_BYTES", 32)
    with pytest.raises(be.BackupEnvelopeError, match="maximum allowed size"):
        be.MissionDekRegistry.load(store, master)


def test_base_exception_cleans_up_temp_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src.bin"
    src.write_bytes(b"secret")
    enc = tmp_path / "dst.enc"
    out = tmp_path / "dst.out"
    kek = os.urandom(32)

    def _interrupt(*a: object, **kw: object) -> None:
        raise KeyboardInterrupt("stop")

    monkeypatch.setattr(be, "_stream_encrypt_chunks", _interrupt)
    with pytest.raises(KeyboardInterrupt):
        be.encrypt_file_envelope(
            src, enc, installation_id="i", backup_ts="t", artifact_name="src.bin", kek=kek
        )
    _assert_no_partial_or_tmp(tmp_path, enc)

    monkeypatch.undo()
    be.encrypt_file_envelope(
        src, enc, installation_id="i", backup_ts="t", artifact_name="src.bin", kek=kek
    )
    monkeypatch.setattr(be, "_decrypt_and_verify_stream", _interrupt)
    with pytest.raises(KeyboardInterrupt):
        be.decrypt_file_envelope(enc, out, kek=kek)
    _assert_no_partial_or_tmp(tmp_path, out)

    reg_path = tmp_path / "reg_int.json"
    reg = be.MissionDekRegistry(kek, store_path=reg_path)
    monkeypatch.setattr(be.os, "replace", _interrupt)
    with pytest.raises(KeyboardInterrupt):
        reg.save()
    _assert_no_partial_or_tmp(tmp_path, reg_path)
