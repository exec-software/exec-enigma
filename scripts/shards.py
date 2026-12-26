#!/usr/bin/env python3
"""Sharded full-database storage for Enigma.

Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.

One logical payload, stored as an ordered sequence of shards, each capped so
that the whole database can live in version control.  The manifest is the only
authority: a shard on its own is an unlabelled fragment.

Properties this module is responsible for, each of which is tested:

* **Reassembly is exact.**  Shards hold raw bytes of the UTF-8 encoding and are
  concatenated before decoding, so a multi-byte character split across a shard
  boundary survives.  Splitting decoded text would corrupt it.
* **Shards are content addressed.**  A shard's name is the hex SHA-256 of its
  bytes, so writing a new generation never overwrites a shard a live manifest
  still points at.  Identical content across generations is stored once.
* **The manifest rename is the commit point.**  Until it lands, the previous
  manifest and every shard it names are intact and the store reads as it did
  before.  A crash mid-write leaves unreferenced shards, never a torn database.
* **Every byte is verified twice.**  Each shard against its own digest, then the
  reassembled payload against the whole-payload digest.  A shard swapped between
  two valid manifests fails the second check.

Error codes are fixed strings.  They never carry a path or a host diagnostic.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat as _stat
from typing import Callable


# Ten megabytes, decimal.  Chosen against the version-control threshold rather
# than against a page size: GitHub warns at 50 MiB and refuses at 100 MiB, and
# a 10 MB shard leaves room for the envelope, for a worse-behaved forge, and for
# a shard to be committed alongside others in one push.
SHARD_CAP = 10_000_000

# A ceiling on reassembly.  The engine's payload is one in-memory string, so the
# real limit is host memory; this bound exists so a corrupt manifest cannot ask
# the host to read forever.  Streaming reassembly is separate work.
#
# This is the FORMAT's ceiling.  The host applies a smaller one of its own
# (store.MAX_PAYLOAD), because reassembly builds the whole payload in memory.
# Do not read 1024 * SHARD_CAP as a supported database size.
MAX_SHARDS = 1024

MANIFEST = "manifest.json"
SHARD_DIR = "shards"
MANIFEST_FORMAT = "enigma.shards.v1"
SHARD_SUFFIX = ".shard"
DIGEST = re.compile(r"[0-9a-f]{64}\Z")


class ShardError(Exception):
    """A fixed public error code, never a path or underlying host diagnostic."""


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: object) -> bytes:
    """Deterministic JSON: sorted keys, no incidental whitespace, UTF-8."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def split(payload: str, cap: int = SHARD_CAP) -> list[bytes]:
    """Split a payload into shard bodies of at most `cap` bytes each.

    The split is on the ENCODED bytes.  An empty payload is one empty shard, so
    that the shard count is never zero and "no shards" always means "no store".
    """
    if cap < 1:
        raise ShardError("bad_cap")
    encoded = payload.encode("utf-8")
    if not encoded:
        return [b""]
    pieces = [encoded[at:at + cap] for at in range(0, len(encoded), cap)]
    if len(pieces) > MAX_SHARDS:
        raise ShardError("too_large")
    return pieces


def build_manifest(payload: str, cap: int = SHARD_CAP) -> tuple[list[bytes], bytes]:
    """Return the shard bodies and the manifest file's exact bytes."""
    pieces = split(payload, cap)
    encoded = payload.encode("utf-8")
    body = {
        "payload_sha256": _digest(encoded),
        "payload_bytes": len(encoded),
        "cap": cap,
        "shards": [{"sha256": _digest(piece), "bytes": len(piece)} for piece in pieces],
    }
    text = _canonical(body).decode("utf-8")
    envelope = {"format": MANIFEST_FORMAT, "payload": text, "sha256": _digest(text.encode("utf-8"))}
    return pieces, _canonical(envelope)


def parse_manifest(content: bytes) -> dict:
    """Validate a manifest file's bytes and return its body.

    Rejects a wrong format, a failed digest, a bad shard count, a malformed
    digest, and a declared size that disagrees with the shards -- before any
    shard is opened, so a foreign or damaged manifest never starts a read.
    """
    try:
        envelope = json.loads(content.decode("utf-8"))
    except (ValueError, UnicodeError) as error:
        raise ShardError("corrupt") from error
    if (not isinstance(envelope, dict)
            or set(envelope) != {"format", "payload", "sha256"}
            or envelope["format"] != MANIFEST_FORMAT
            or not isinstance(envelope["payload"], str)
            or not isinstance(envelope["sha256"], str)):
        raise ShardError("corrupt")
    text = envelope["payload"]
    if not secrets.compare_digest(envelope["sha256"], _digest(text.encode("utf-8"))):
        raise ShardError("corrupt")
    try:
        body = json.loads(text)
    except ValueError as error:
        raise ShardError("corrupt") from error
    if (not isinstance(body, dict)
            or set(body) != {"payload_sha256", "payload_bytes", "cap", "shards"}
            or not isinstance(body["payload_sha256"], str)
            or not DIGEST.match(body["payload_sha256"])
            or not isinstance(body["payload_bytes"], int)
            or isinstance(body["payload_bytes"], bool)
            or body["payload_bytes"] < 0
            or not isinstance(body["cap"], int)
            or isinstance(body["cap"], bool)
            or body["cap"] < 1
            or not isinstance(body["shards"], list)
            or not 1 <= len(body["shards"]) <= MAX_SHARDS):
        raise ShardError("corrupt")
    total = 0
    for entry in body["shards"]:
        if (not isinstance(entry, dict)
                or set(entry) != {"sha256", "bytes"}
                or not isinstance(entry["sha256"], str)
                or not DIGEST.match(entry["sha256"])
                or not isinstance(entry["bytes"], int)
                or isinstance(entry["bytes"], bool)
                or not 0 <= entry["bytes"] <= body["cap"]):
            raise ShardError("corrupt")
        total += entry["bytes"]
    if total != body["payload_bytes"]:
        raise ShardError("corrupt")
    return body


def shard_name(digest: str) -> str:
    if not DIGEST.match(digest):
        raise ShardError("corrupt")
    return digest + SHARD_SUFFIX


def reassemble(body: dict, read_shard: Callable[[str, int], bytes]) -> str:
    """Rebuild the payload, verifying every shard and then the whole.

    `read_shard` takes a digest and an expected length and returns the bytes.
    Checking each shard against its own digest catches a damaged shard; checking
    the concatenation against `payload_sha256` catches a shard that is valid in
    itself but belongs to a different generation.
    """
    pieces = []
    for entry in body["shards"]:
        piece = read_shard(entry["sha256"], entry["bytes"])
        if len(piece) != entry["bytes"]:
            raise ShardError("corrupt")
        if not secrets.compare_digest(_digest(piece), entry["sha256"]):
            raise ShardError("corrupt")
        pieces.append(piece)
    encoded = b"".join(pieces)
    if len(encoded) != body["payload_bytes"]:
        raise ShardError("corrupt")
    if not secrets.compare_digest(_digest(encoded), body["payload_sha256"]):
        raise ShardError("corrupt")
    try:
        return encoded.decode("utf-8")
    except UnicodeError as error:
        raise ShardError("corrupt") from error


def referenced(body: dict) -> set[str]:
    """Every shard digest a manifest body names."""
    return {entry["sha256"] for entry in body["shards"]}


# ---------------------------------------------------------------------------
# The POSIX layer.  Everything above is pure and testable without a filesystem;
# everything below owns directory handles, atomic rename and fsync, and keeps
# the same posture as the checkpoint host: O_NOFOLLOW everywhere, 0600 files,
# 0700 directories, no path in an error.
# ---------------------------------------------------------------------------


def _private_regular(descriptor: int) -> os.stat_result:
    current = os.fstat(descriptor)
    if (not _stat.S_ISREG(current.st_mode)
            or current.st_uid != os.geteuid()
            or _stat.S_IMODE(current.st_mode) != 0o600):
        raise ShardError("unsafe_file")
    return current


class ShardStore:
    """Reads and writes one sharded payload inside an open directory.

    Holds no lock and no session.  The normal-mode host wraps it with its
    writer lock, generation and recovery; lite mode uses it directly.  Both get
    byte-identical on-disk results, which is what makes the mode a deployment
    choice rather than a format choice.
    """

    def __init__(self, directory: int, io: object, *, cap: int = SHARD_CAP):
        self.directory = directory
        self.io = io
        self.cap = cap
        self.shards = -1

    def _open_shard_dir(self, *, create: bool) -> int:
        if self.shards >= 0:
            return self.shards
        try:
            if create:
                try:
                    os.mkdir(SHARD_DIR, 0o700, dir_fd=self.directory)
                    os.sync()
                except FileExistsError:
                    pass
            self.shards = os.open(SHARD_DIR, os.O_RDONLY | os.O_DIRECTORY |
                                  os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=self.directory)
        except FileNotFoundError as error:
            raise ShardError("absent") from error
        except OSError as error:
            raise ShardError("storage_error") from error
        current = os.fstat(self.shards)
        if (current.st_uid != os.geteuid()
                or _stat.S_IMODE(current.st_mode) != 0o700):
            raise ShardError("unsafe_directory")
        return self.shards

    def close(self) -> None:
        if self.shards >= 0:
            descriptor, self.shards = self.shards, -1
            try:
                os.close(descriptor)
            except OSError:
                pass

    def _read_file(self, name: str, limit: int, where: int) -> bytes:
        descriptor = -1
        try:
            descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC |
                                 os.O_NONBLOCK, dir_fd=where)
            before = _private_regular(descriptor)
            if before.st_size > limit:
                raise ShardError("corrupt")
            chunks = []
            remaining = limit + 1
            while remaining > 0:
                chunk = os.read(descriptor, min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            content = b"".join(chunks)
            after = os.fstat(descriptor)
            # The same read-then-recheck the checkpoint host uses: a file that
            # changed under us is reported corrupt rather than returned.
            if (len(content) != before.st_size
                    or (before.st_size, before.st_mtime_ns, before.st_ctime_ns)
                    != (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                raise ShardError("corrupt")
            return content
        except FileNotFoundError as error:
            raise ShardError("absent") from error
        except ShardError:
            raise
        except OSError as error:
            raise ShardError("storage_error") from error
        finally:
            if descriptor >= 0:
                os.close(descriptor)

    def _write_file(self, name: str, content: bytes, where: int) -> None:
        temporary = ".tmp-" + secrets.token_hex(16)
        descriptor = -1
        try:
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                                 os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=where)
            os.fchmod(descriptor, 0o600)
            offset = 0
            while offset < len(content):
                written = self.io.write(descriptor, content[offset:])
                if written <= 0 or written > len(content) - offset:
                    raise OSError("short write")
                offset += written
            self.io.sync(descriptor)
            os.close(descriptor)
            descriptor = -1
            self.io.replace(temporary, name, where)
            self.io.sync(where)
        except (OSError, ShardError) as error:
            raise ShardError("storage_error") from error
        finally:
            if descriptor >= 0:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
            try:
                os.unlink(temporary, dir_fd=where)
            except OSError:
                pass

    def load(self) -> str:
        """Read the full database back out of its shards."""
        body = parse_manifest(self._read_file(MANIFEST, 1 << 20, self.directory))
        where = self._open_shard_dir(create=False)
        cap = body["cap"]

        def read_shard(digest: str, _length: int) -> bytes:
            return self._read_file(shard_name(digest), cap, where)

        return reassemble(body, read_shard)

    def commit(self, payload: str) -> None:
        """Write the full database as shards, then land the manifest.

        Order is load-bearing.  Shards first, each content addressed so nothing
        live is overwritten; the manifest last, by atomic rename, which is the
        instant the new generation exists.  Orphans are collected only after the
        manifest has landed, so a crash never collects a shard the live manifest
        still needs.
        """
        pieces, manifest = build_manifest(payload, self.cap)
        where = self._open_shard_dir(create=True)

        # Everything already on disk, not merely what the previous manifest
        # named.  A shard no manifest ever referenced -- left by a crash between
        # the shard writes and the manifest rename -- is still an orphan, and an
        # orphan that is never collected is a fragment that stays in version
        # control forever.  Collecting against the directory rather than against
        # the old manifest is what makes the store self-healing.
        try:
            previous = {name[: -len(SHARD_SUFFIX)] for name in os.listdir(where)
                        if name.endswith(SHARD_SUFFIX)
                        and DIGEST.match(name[: -len(SHARD_SUFFIX)])}
        except OSError as error:
            raise ShardError("storage_error") from error

        written = []
        for piece in pieces:
            digest = _digest(piece)
            name = shard_name(digest)
            written.append(digest)
            try:
                existing = self._read_file(name, self.cap, where)
                if secrets.compare_digest(_digest(existing), digest):
                    continue        # already present, byte for byte: reuse it
            except ShardError:
                pass
            self._write_file(name, piece, where)

        self._write_file(MANIFEST, manifest, self.directory)   # the commit point

        for digest in previous - set(written):
            try:
                os.unlink(shard_name(digest), dir_fd=where)
            except OSError:
                pass            # an orphan that will not unlink is harmless
        try:
            self.io.sync(where)
        except OSError:
            pass

    def census(self) -> dict:
        """What is on disk: shard count, bytes, orphans.  Reads nothing twice."""
        body = parse_manifest(self._read_file(MANIFEST, 1 << 20, self.directory))
        where = self._open_shard_dir(create=False)
        live = referenced(body)
        present = {name[:-len(SHARD_SUFFIX)] for name in os.listdir(where)
                   if name.endswith(SHARD_SUFFIX) and DIGEST.match(name[:-len(SHARD_SUFFIX)])}
        return {
            "shards": len(body["shards"]),
            "unique": len(live),
            "bytes": body["payload_bytes"],
            "cap": body["cap"],
            "missing": sorted(live - present),
            "orphans": sorted(present - live),
        }
