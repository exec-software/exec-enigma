"""A closed-store copy oracle for disposable Anomalous record fixtures."""

from __future__ import annotations

from contextlib import contextmanager, ExitStack
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unittest


MANIFEST = "manifest.json"
READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
MANIFEST_LIMIT = 1024 * 1024
FIXTURE_BODY_LIMIT = 1024 * 1024
BackupReceipt = tuple[tuple[str, str], ...]


class BackupRefused(Exception):
    """The disposable snapshot could not be verified or placed exclusively."""


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _private(info: os.stat_result, *, directory: bool = False) -> None:
    private_directory = stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700
    private_file = (stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                    and info.st_nlink == 1)
    if info.st_uid != os.geteuid() or not (private_directory if directory else private_file):
        raise BackupRefused("unsafe fixture entry")


def _read_private(directory: int, name: str, limit: int) -> bytes:
    descriptor = os.open(name, READ_FLAGS, dir_fd=directory)
    with os.fdopen(descriptor, "rb") as source:
        before = os.fstat(descriptor)
        _private(before)
        if before.st_size > limit:
            raise BackupRefused("fixture entry exceeds its bound")
        content = source.read(limit + 1)
        after = os.fstat(descriptor)
        _private(after)
        if (len(content) > limit or len(content) != before.st_size or
                (before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
                (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
            raise BackupRefused("fixture entry changed during capture")
        return content


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise BackupRefused("duplicate manifest field")
    return fields


def _record_files(directory: int, objects: int) -> dict[str, bytes]:
    raw = _read_private(directory, MANIFEST, MANIFEST_LIMIT)
    envelope = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields)
    if (not isinstance(envelope, dict) or set(envelope) != {"format", "payload", "sha256"} or
            envelope["format"] != "enigma.checkpoint.v1" or
            not isinstance(envelope["payload"], str) or
            _digest(envelope["payload"].encode("utf-8")) != envelope["sha256"]):
        raise BackupRefused("invalid manifest envelope")
    state = json.loads(envelope["payload"], object_pairs_hook=_unique_fields)
    if (not isinstance(state, dict) or state.get("schema") != "enigma.records.v1" or
            not isinstance(state.get("index"), list) or
            type(state.get("live_bytes")) is not int or
            not 0 <= state["live_bytes"] <= FIXTURE_BODY_LIMIT):
        raise BackupRefused("invalid record fixture")
    files = {MANIFEST: raw}
    previous = b""
    remaining = state["live_bytes"]
    for page in state["index"]:
        if not isinstance(page, list):
            raise BackupRefused("invalid record index page")
        for row in page:
            if not isinstance(row, list) or len(row) != 5:
                raise BackupRefused("invalid record index row")
            key, version, length, body_id, digest = row
            if (not isinstance(key, str) or key.encode("utf-8") <= previous or
                    type(version) is not int or version < 1 or
                    type(length) is not int or not 0 <= length <= remaining or
                    not isinstance(body_id, str) or not re.fullmatch(r"[0-9a-f]{32}", body_id)):
                raise BackupRefused("invalid record index fields")
            name = "objects/" + body_id
            if name in files:
                raise BackupRefused("duplicate object")
            content = _read_private(objects, body_id, length)
            if len(content) != length or _digest(content) != digest:
                raise BackupRefused("object bytes differ from manifest")
            files[name] = content
            previous = key.encode("utf-8")
            remaining -= length
    if remaining:
        raise BackupRefused("record sizes differ from manifest")
    return files


@contextmanager
def _closed_snapshot(path: Path):
    with ExitStack() as handles:
        directory = os.open(path, READ_FLAGS | os.O_DIRECTORY)
        handles.callback(os.close, directory)
        _private(os.fstat(directory), directory=True)
        lock = os.open(".lock", os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                       dir_fd=directory)
        handles.callback(os.close, lock)
        _private(os.fstat(lock))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held = os.fstat(lock)
        if not os.path.samestat(held, os.stat(".lock", dir_fd=directory, follow_symlinks=False)):
            raise BackupRefused("fixture lock changed")
        objects = os.open("objects", READ_FLAGS | os.O_DIRECTORY, dir_fd=directory)
        handles.callback(os.close, objects)
        _private(os.fstat(objects), directory=True)
        yield _record_files(directory, objects)


def _write_private(path: Path, content: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as target:
        os.fchmod(descriptor, 0o600)
        target.write(content)
        target.flush()
        os.fsync(descriptor)


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, READ_FLAGS | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _place_snapshot(destination: Path, files: dict[str, bytes]) -> None:
    destination.mkdir(mode=0o700, exist_ok=False)
    objects = destination / "objects"
    objects.mkdir(mode=0o700)
    _write_private(destination / ".lock", b"")
    for name, content in files.items():
        if name != MANIFEST:
            _write_private(destination / name, content)
    _sync_directory(objects)
    _write_private(destination / MANIFEST, files[MANIFEST])
    _sync_directory(destination)
    _sync_directory(destination.parent)


def _copy_snapshot(source: Path, destination: Path, expected: BackupReceipt | None) -> BackupReceipt:
    try:
        if destination.resolve().is_relative_to(source.resolve()):
            raise BackupRefused("destination overlaps source")
        with _closed_snapshot(source) as files:
            receipt = tuple((name, _digest(content)) for name, content in sorted(files.items()))
            if expected is not None and receipt != expected:
                raise BackupRefused("backup bytes differ from capture")
            _place_snapshot(destination, files)
            with _closed_snapshot(destination) as placed:
                if placed != files:
                    raise BackupRefused("copied bytes differ from source")
            return receipt
    except (OSError, ValueError, RecursionError) as error:
        raise BackupRefused("could not read or place the verified fixture") from error


def capture_backup(source: Path, backup: Path) -> BackupReceipt:
    """Copy a closed fixture's manifest and live bodies under its writer lock."""
    return _copy_snapshot(source, backup, None)


def restore_backup(backup: Path, destination: Path, receipt: BackupReceipt) -> None:
    """Verify a trusted capture receipt and place a new cold-reopen fixture."""
    if receipt is None:
        raise BackupRefused("capture receipt required")
    _copy_snapshot(backup, destination, receipt)


class BackupFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="enigma-anomalous-backup-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source"
        self.backup = self.root / "backup"
        self.restored = self.root / "restored"
        self.body = "objects/" + "9" * 32
        self.content = "thème".encode("utf-8")
        self.raw = self.envelope(version=2)
        _place_snapshot(self.source, {MANIFEST: self.raw, self.body: self.content})
        self.orphan = self.source / "objects" / ("8" * 32)
        _write_private(self.orphan, b"old body")

    def envelope(self, *, version: int) -> bytes:
        payload = json.dumps({
            "schema": "enigma.records.v1", "live_bytes": len(self.content),
            "index": [[["settings/theme", version, len(self.content), "9" * 32, _digest(self.content)]]],
        })
        return json.dumps({
            "format": "enigma.checkpoint.v1", "payload": payload, "sha256": _digest(payload.encode()),
        }).encode()

    def test_copies_only_live_files_with_a_new_lock_inode(self) -> None:
        receipt = capture_backup(self.source, self.backup)
        restore_backup(self.backup, self.restored, receipt)
        for path in (self.backup, self.restored):
            self.assertEqual((path / MANIFEST).read_bytes(), self.raw)
            self.assertEqual((path / self.body).read_bytes(), self.content)
            self.assertEqual(list((path / "objects").iterdir()), [path / self.body])
        locks = [(path / ".lock").stat() for path in (self.source, self.backup, self.restored)]
        self.assertEqual(len({(info.st_dev, info.st_ino) for info in locks}), 3)
        self.assertEqual(self.orphan.read_bytes(), b"old body")

    def test_busy_source_and_occupied_destination_refuse_without_changes(self) -> None:
        with (self.source / ".lock").open("rb") as locked:
            fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BackupRefused):
                capture_backup(self.source, self.backup)
            self.assertFalse(self.backup.exists())
        receipt = capture_backup(self.source, self.backup)
        self.restored.mkdir()
        marker = self.restored / "marker"
        marker.write_bytes(b"keep")
        with self.assertRaises(BackupRefused):
            restore_backup(self.backup, self.restored, receipt)
        self.assertEqual(list(self.restored.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"keep")
        with self.assertRaises(BackupRefused):
            capture_backup(self.source, self.source / "nested")
        self.assertFalse((self.source / "nested").exists())

    def test_bad_backup_refuses_before_destination_is_created(self) -> None:
        for defect in ("truncated", "missing", "changed", "rewritten-manifest", "linked"):
            with self.subTest(defect=defect):
                backup = self.root / defect
                receipt = capture_backup(self.source, backup)
                if defect == "truncated":
                    (backup / self.body).write_bytes(b"")
                elif defect == "missing":
                    (backup / self.body).unlink()
                elif defect == "changed":
                    (backup / self.body).write_bytes(b"x" * len(self.content))
                elif defect == "rewritten-manifest":
                    (backup / MANIFEST).write_bytes(self.envelope(version=1))
                else:
                    (backup / self.body).unlink()
                    (backup / self.body).symlink_to(self.source / self.body)
                with self.assertRaises(BackupRefused):
                    restore_backup(backup, self.restored, receipt)
                self.assertFalse(self.restored.exists())
