#!/usr/bin/env python3
"""Sharded full-database tests.

Copyright MMVIII - MMXXVI Execute Software.  All rights reserved.

Every case here is run against the real filesystem, not a mock, because the
properties being claimed are about rename, fsync and crash order.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import shards                                                    # noqa: E402
from store import PosixIO                                        # noqa: E402


FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok    {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILURES.append(name)


def raises(name: str, code: str, action) -> None:
    try:
        action()
    except shards.ShardError as error:
        check(name, str(error) == code, f"(got {error!s}, wanted {code})")
    except Exception as error:                                   # noqa: BLE001
        check(name, False, f"(raised {type(error).__name__}: {error})")
    else:
        check(name, False, "(did not raise)")


def opened(path: Path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    return descriptor, shards.ShardStore(descriptor, PosixIO(), cap=64)


class ShardManifestTests(unittest.TestCase):
    def test_malformed_manifest_errors_are_normalized(self):
        _, manifest = shards.build_manifest("payload")
        envelope = json.loads(manifest)
        repeated_format = manifest.replace(b'"format":', b'"format":"enigma.shards.v1","format":', 1)
        malformed = (
            json.dumps({**envelope, "sha256": "é"}).encode(),
            json.dumps({**envelope, "payload": "\ud800"}).encode(),
            repeated_format,
        )
        for raw in malformed:
            with self.subTest(raw=raw), self.assertRaisesRegex(shards.ShardError, "^corrupt$"):
                shards.parse_manifest(raw)

    def test_manifest_byte_limit_is_checked_before_opening_shards(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            descriptor, store = opened(path)
            try:
                store.commit("x" * 129)
                store.max_payload_bytes = 128
                with mock.patch.object(store, "_open_shard_dir") as open_shards:
                    with self.assertRaisesRegex(shards.ShardError, "^corrupt$"):
                        store.load()
                    open_shards.assert_not_called()
            finally:
                store.close()
                os.close(descriptor)


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="enigma-shards-"))
    try:
        print("pure format")
        # A payload bigger than the cap must split, and the split must be on
        # encoded bytes -- a multi-byte character across a boundary is the case
        # that would silently corrupt if text were split instead.
        multibyte = "\u00e9" * 100                   # 200 bytes, 100 characters
        pieces = shards.split(multibyte, 64)
        check("splits past the cap", len(pieces) == 4, f"(got {len(pieces)})")
        check("every shard within cap", all(len(p) <= 64 for p in pieces))
        check("reassembles exactly", b"".join(pieces).decode("utf-8") == multibyte)

        # An ODD cap forces a boundary mid-character.  With an even cap and a
        # two-byte character none is ever split, so the even case proves nothing
        # about the property that matters.
        odd = shards.split(multibyte, 65)
        check("an odd cap splits a character across a boundary",
              odd[0][-1:] == b"\xc3", f"(ends {odd[0][-1:]!r})")
        check("a split character still reassembles",
              b"".join(odd).decode("utf-8") == multibyte)
        raises("a lone half-character does not decode on its own", "corrupt",
               lambda: shards.reassemble(
                   {"shards": [{"sha256": shards._digest(odd[0]),
                                "bytes": len(odd[0])}],
                    "payload_bytes": len(odd[0]),
                    "payload_sha256": shards._digest(odd[0])},
                   lambda _d, _n: odd[0]))
        check("empty payload is one empty shard", shards.split("", 64) == [b""])
        raises("a zero cap is refused", "bad_cap", lambda: shards.split("x", 0))

        _pieces, manifest = shards.build_manifest(multibyte, 64)
        body = shards.parse_manifest(manifest)
        check("manifest round-trips", body["payload_bytes"] == 200)
        check("cap is recorded", body["cap"] == 64)

        print("manifest validation")
        raises("rejects non-JSON", "corrupt",
               lambda: shards.parse_manifest(b"not json"))
        raises("rejects a foreign format", "corrupt",
               lambda: shards.parse_manifest(manifest.replace(
                   b"enigma.shards.v1", b"someone.else.v1")))
        check("the body is embedded as an escaped JSON string",
              b'\\"payload_bytes\\":200' in manifest,
              "(embedding changed; the tamper case below would be vacuous)")
        tampered = manifest.replace(b'\\"payload_bytes\\":200',
                                    b'\\"payload_bytes\\":201')
        check("the tamper actually changed the bytes", tampered != manifest)
        raises("rejects a failed envelope digest", "corrupt",
               lambda: shards.parse_manifest(tampered))

        print("round trip on disk")
        store_path = root / "db"
        store_path.mkdir(mode=0o700)
        descriptor, store = opened(store_path)
        payload = '{"records":[' + ",".join(f'"{n:04d}"' for n in range(200)) + "]}"
        store.commit(payload)
        check("load returns what commit wrote", store.load() == payload)
        census = store.census()
        check("census counts shards", census["shards"] == (len(payload) + 63) // 64,
              f"(got {census['shards']})")
        check("census finds no orphans", census["orphans"] == [], str(census["orphans"]))
        check("census finds nothing missing", census["missing"] == [])
        check("every shard file is within the cap",
              all(os.stat(store_path / "shards" / n).st_size <= 64
                  for n in os.listdir(store_path / "shards")))
        check("shard files are private 0600",
              all(oct(os.stat(store_path / "shards" / n).st_mode)[-3:] == "600"
                  for n in os.listdir(store_path / "shards")))

        print("second generation")
        before = set(os.listdir(store_path / "shards"))
        store.commit(payload)
        check("an identical commit writes no new shard",
              set(os.listdir(store_path / "shards")) == before)
        grown = payload + "x" * 500
        store.commit(grown)
        check("load returns the new generation", store.load() == grown)
        check("the old generation's unique shards are collected",
              len(os.listdir(store_path / "shards")) == store.census()["unique"],
              f"({len(os.listdir(store_path / 'shards'))} files, "
              f"{store.census()['unique']} live)")

        print("crash safety")
        # A shard written with no manifest landing must leave the live database
        # exactly as it was.  This is the crash-between-steps case.
        live = store.load()
        stray = shards._digest(b"never referenced")
        (store_path / "shards" / (stray + ".shard")).write_bytes(b"never referenced")
        os.chmod(store_path / "shards" / (stray + ".shard"), 0o600)
        check("an unreferenced shard does not affect the read", store.load() == live)
        check("census reports it as an orphan", store.census()["orphans"] == [stray])
        store.commit(live)
        check("the next commit collects it",
              not (store_path / "shards" / (stray + ".shard")).exists())

        print("tamper detection")
        names = sorted(os.listdir(store_path / "shards"))
        victim = store_path / "shards" / names[0]
        original = victim.read_bytes()
        victim.write_bytes(b"z" * len(original))
        os.chmod(victim, 0o600)
        raises("a damaged shard is refused", "corrupt", store.load)
        victim.write_bytes(original)
        os.chmod(victim, 0o600)
        check("restoring the shard restores the read", store.load() == live)

        # A shard that is internally valid but belongs to another generation:
        # its own digest checks out, the whole-payload digest does not.
        other = root / "other"
        other.mkdir(mode=0o700)
        other_fd, other_store = opened(other)
        other_store.commit("a completely different payload, long enough to shard" * 4)
        swapped = sorted(os.listdir(other / "shards"))[0]
        shutil.copy(other / "shards" / swapped, store_path / "shards" / swapped)
        os.chmod(store_path / "shards" / swapped, 0o600)
        check("a foreign but valid shard does not break an unrelated read",
              store.load() == live)
        manifest_bytes = (store_path / "manifest.json").read_bytes()
        hijacked = shards.parse_manifest(manifest_bytes)
        hijacked_name = hijacked["shards"][0]["sha256"]
        shutil.copy(other / "shards" / swapped,
                    store_path / "shards" / (hijacked_name + ".shard"))
        os.chmod(store_path / "shards" / (hijacked_name + ".shard"), 0o600)
        raises("a substituted shard is refused", "corrupt", store.load)
        os.close(other_fd)

        # The case above is caught by the PER-SHARD digest, so it says nothing
        # about the whole-payload digest.  Falsifying the harness proved that:
        # with the payload check deleted, every test still passed.  Reordering
        # shards is the case that reaches it -- every shard is individually
        # valid and present, and only the concatenation is wrong.
        print("shard order")
        reordered = root / "reordered"
        reordered.mkdir(mode=0o700)
        order_fd, order_store = opened(reordered)
        order_store.commit("A" * 64 + "B" * 64 + "C" * 20)
        good = shards.parse_manifest((reordered / "manifest.json").read_bytes())
        check("the fixture really has several shards", len(good["shards"]) == 3,
              f"(got {len(good['shards'])})")
        swapped_body = dict(good)
        swapped_body["shards"] = [good["shards"][1], good["shards"][0],
                                  good["shards"][2]]
        text = shards._canonical(swapped_body).decode("utf-8")
        envelope = {"format": shards.MANIFEST_FORMAT, "payload": text,
                    "sha256": shards._digest(text.encode("utf-8"))}
        (reordered / "manifest.json").write_bytes(shards._canonical(envelope))
        os.chmod(reordered / "manifest.json", 0o600)
        check("a reordered manifest still parses",
              len(shards.parse_manifest(
                  (reordered / "manifest.json").read_bytes())["shards"]) == 3)
        raises("reordered shards are refused by the payload digest", "corrupt",
               order_store.load)
        os.close(order_fd)

        print("absent store")
        empty = root / "empty"
        empty.mkdir(mode=0o700)
        empty_fd, empty_store = opened(empty)
        raises("an unwritten store reports absent", "absent", empty_store.load)
        os.close(empty_fd)

        os.close(descriptor)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print()
    if FAILURES:
        print(f"FAILED: {len(FAILURES)} -> {', '.join(FAILURES)}")
        return 1
    print("all shard tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
