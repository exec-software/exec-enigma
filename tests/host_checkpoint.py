"""Independent filesystem fixtures for legacy and sharded host checkpoints."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


LEGACY_CHECKPOINT = "checkpoint.json"
SHARD_MANIFEST = "manifest.json"
LEGACY_FORMAT = "enigma.checkpoint.v1"
SHARD_FORMAT = "enigma.shards.v1"


def canonical_path(database: Path) -> Path:
    manifest = database / SHARD_MANIFEST
    try:
        manifest.lstat()
    except FileNotFoundError:
        return database / LEGACY_CHECKPOINT
    return manifest


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _envelope_bytes(format_name: str, payload: bytes) -> bytes:
    return _json_bytes({"format": format_name, "payload": payload.decode("utf-8"),
                        "sha256": _digest(payload)})


def legacy_checkpoint(payload: bytes) -> bytes:
    return _envelope_bytes(LEGACY_FORMAT, payload)


def _read_envelope(content: bytes, expected_format: str) -> bytes:
    envelope = json.loads(content)
    assert set(envelope) == {"format", "payload", "sha256"}
    assert envelope["format"] == expected_format
    payload = envelope["payload"].encode("utf-8")
    assert envelope["sha256"] == _digest(payload)
    return payload


def _shard_name(digest: str) -> str:
    assert len(digest) == 64 and all(character in "0123456789abcdef" for character in digest)
    return f"shards/{digest}.shard"


def capture_checkpoint(database: Path) -> tuple[dict[str, bytes], bytes]:
    """Return the canonical file, then its shards, with the verified payload."""
    canonical = canonical_path(database)
    content = canonical.read_bytes()
    files = {canonical.name: content}
    if canonical.name == LEGACY_CHECKPOINT:
        return files, _read_envelope(content, LEGACY_FORMAT)
    manifest = json.loads(_read_envelope(content, SHARD_FORMAT))
    pieces = []
    for entry in manifest["shards"]:
        name = _shard_name(entry["sha256"])
        if name not in files:
            files[name] = (database / name).read_bytes()
        piece = files[name]
        assert len(piece) == entry["bytes"]
        assert _digest(piece) == entry["sha256"]
        pieces.append(piece)
    payload = b"".join(pieces)
    assert len(payload) == manifest["payload_bytes"]
    assert _digest(payload) == manifest["payload_sha256"]
    return files, payload


def checkpoint(database: Path) -> tuple[bytes, dict]:
    files, payload = capture_checkpoint(database)
    canonical = SHARD_MANIFEST if SHARD_MANIFEST in files else LEGACY_CHECKPOINT
    return files[canonical], json.loads(payload)


def restore_checkpoint(database: Path, files: dict[str, bytes]) -> None:
    """Place fixture files with the canonical file last."""
    database.mkdir(mode=0o700, exist_ok=True)
    for name, content in reversed(files.items()):
        target = database / name
        target.parent.mkdir(mode=0o700, exist_ok=True)
        target.write_bytes(content)
        target.chmod(0o600)


def write_state(database: Path, state: dict, *, shard_cap: int | None = None) -> None:
    """Encode synthetic state, optionally forcing sharding at a test byte cap."""
    canonical = canonical_path(database)
    payload = _json_bytes(state)
    if shard_cap is None and canonical.name == LEGACY_CHECKPOINT:
        restore_checkpoint(database, {canonical.name: legacy_checkpoint(payload)})
        return
    cap = (shard_cap if shard_cap is not None else
           json.loads(_read_envelope(canonical.read_bytes(), SHARD_FORMAT))["cap"])
    assert cap > 0
    entries = []
    files = {}
    for offset in range(0, len(payload), cap):
        piece = payload[offset:offset + cap]
        digest = _digest(piece)
        entries.append({"bytes": len(piece), "sha256": digest})
        files[_shard_name(digest)] = piece
    manifest = {"cap": cap, "payload_bytes": len(payload), "payload_sha256": _digest(payload),
                "shards": entries}
    restore_checkpoint(database, {SHARD_MANIFEST: _envelope_bytes(SHARD_FORMAT, _json_bytes(manifest)),
                                  **files})
