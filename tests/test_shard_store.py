#!/usr/bin/env python3
"""Store integration: sharded commits and legacy conversion.

Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import shards                                                    # noqa: E402
from store import CHECKPOINT, FORMAT, Store, StoreError          # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    print(("  ok    " if condition else "  FAIL  ") + name + (f" {detail}" if not condition else ""))
    if not condition:
        FAILURES.append(name)


def worker(_envelope: dict) -> dict:
    raise AssertionError("the worker must not be reached by load or commit")


def engine_payload(**extra) -> str:
    """A payload that satisfies _metadata: hex ids and an integer generation."""
    body = {"database_id": "a" * 32, "incarnation": "b" * 32, "generation": 1}
    body.update(extra)
    return json.dumps(body, sort_keys=True, separators=(",", ":"))


def legacy_bytes(payload: str) -> bytes:
    envelope = {"format": FORMAT, "payload": payload,
                "sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest()}
    return json.dumps(envelope, sort_keys=True, separators=(",", ":")).encode("utf-8")


class ShardRecoveryTests(unittest.TestCase):
    def test_missing_referenced_data_does_not_restore_stale_legacy_state(self):
        for missing in ("directory", "shard"):
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                path = root / "store"
                with Store(str(path), worker, create=True, shard_cap=100) as store:
                    store.commit(engine_payload(which="current"))
                manifest = path / shards.MANIFEST
                manifest_bytes = manifest.read_bytes()
                stale = path / CHECKPOINT
                stale_bytes = legacy_bytes(engine_payload(which="stale"))
                stale.write_bytes(stale_bytes)
                stale.chmod(0o600)
                shard_directory = path / shards.SHARD_DIR
                victim = shard_directory if missing == "directory" else next(shard_directory.iterdir())
                victim.rename(root / "unavailable")

                with Store(str(path), worker) as store:
                    with self.assertRaisesRegex(StoreError, "^corrupt$"):
                        store.recover()
                self.assertEqual(manifest.read_bytes(), manifest_bytes)
                self.assertEqual(stale.read_bytes(), stale_bytes)

    def test_hardlinked_manifest_and_shards_are_refused(self):
        for entry in ("manifest", "shard"):
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                path = root / "store"
                payload = engine_payload(which="current")
                with Store(str(path), worker, create=True, shard_cap=100) as store:
                    store.commit(payload)
                manifest = path / shards.MANIFEST
                manifest_bytes = manifest.read_bytes()
                victim = manifest if entry == "manifest" else next((path / shards.SHARD_DIR).iterdir())
                os.link(victim, root / "alias")

                with Store(str(path), worker, shard_cap=100) as store:
                    with self.assertRaisesRegex(StoreError, "^corrupt$"):
                        store.load()
                    if entry == "shard":
                        with self.assertRaisesRegex(StoreError, "^storage_error$"):
                            store.commit(payload)
                self.assertEqual(manifest.read_bytes(), manifest_bytes)

    def test_moved_shard_directory_cannot_publish_using_pinned_descriptor(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "store"
            with Store(str(path), worker, create=True) as store:
                store.commit(engine_payload(which="current"))
                manifest = path / shards.MANIFEST
                manifest_bytes = manifest.read_bytes()
                shard_directory = path / shards.SHARD_DIR
                shard_directory.rename(root / "previous")
                shard_directory.mkdir(mode=0o700)

                with self.assertRaisesRegex(StoreError, "^storage_error$"):
                    store.commit(engine_payload(which="next"))
                self.assertEqual(manifest.read_bytes(), manifest_bytes)


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="enigma-shard-store-"))
    try:
        print("sharded round trip through Store")
        one = root / "one"
        with Store(str(one), worker, create=True, shard_cap=100) as store:
            payload = engine_payload(rows=[f"row-{n}" for n in range(200)])
            store.commit(payload)
            check("commit then load round-trips", store.load() == payload)
            check("a manifest was written", (one / "manifest.json").exists())
            check("shards were written", (one / "shards").is_dir())
            count = len(os.listdir(one / "shards"))
            check("more than one shard at a 100 byte cap", count > 1, f"(got {count})")
            check("no legacy checkpoint is left", not (one / CHECKPOINT).exists())

        print("legacy conversion")
        two = root / "two"
        with Store(str(two), worker, create=True, shard_cap=100) as store:
            legacy = engine_payload(legacy=True, rows=list(range(50)))
            path = two / CHECKPOINT
            path.write_bytes(legacy_bytes(legacy))
            os.chmod(path, 0o600)
            check("a legacy checkpoint is read", store.load() == legacy)
            check("reading it does not convert it", not (two / "manifest.json").exists())
            store.commit(legacy)
            check("the first commit converts to shards",
                  (two / "manifest.json").exists() and (two / "shards").is_dir())
            check("the legacy checkpoint is removed", not path.exists())
            check("the converted store reads back", store.load() == legacy)

        print("a manifest beats a stale checkpoint")
        three = root / "three"
        with Store(str(three), worker, create=True, shard_cap=100) as store:
            real = engine_payload(which="real")
            store.commit(real)
            stale = three / CHECKPOINT
            stale.write_bytes(legacy_bytes(engine_payload(which="stale")))
            os.chmod(stale, 0o600)
            check("the manifest is the authority", store.load() == real)

        print("corruption surfaces as a store error")
        four = root / "four"
        with Store(str(four), worker, create=True, shard_cap=100) as store:
            store.commit(engine_payload(which="damage"))
            victim = four / "shards" / sorted(os.listdir(four / "shards"))[0]
            victim.write_bytes(b"damaged")
            os.chmod(victim, 0o600)
            try:
                store.load()
            except StoreError as error:
                check("a damaged shard is a StoreError", str(error) == "corrupt",
                      f"(got {error!s})")
            else:
                check("a damaged shard is a StoreError", False, "(did not raise)")

        print("the writer lock still holds")
        five = root / "five"
        with Store(str(five), worker, create=True, shard_cap=100) as store:
            store.commit(engine_payload(which="locked"))
            try:
                Store(str(five), worker)
            except StoreError as error:
                check("a second writer is refused", str(error) == "busy", f"(got {error!s})")
            else:
                check("a second writer is refused", False, "(did not raise)")

        print("an empty store is still absent")
        six = root / "six"
        with Store(str(six), worker, create=True, shard_cap=100) as store:
            try:
                store.load()
            except StoreError as error:
                check("an unwritten store raises", str(error) in {"corrupt", "absent"},
                      f"(got {error!s})")
            else:
                check("an unwritten store raises", False, "(did not raise)")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("all shard store tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
