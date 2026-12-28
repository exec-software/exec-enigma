"""Recovery between the Python and Matrix hosts using disposable databases."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from host_checkpoint import (LEGACY_CHECKPOINT, SHARD_MANIFEST, capture_checkpoint,
                             restore_checkpoint, write_state)


ROOT = Path(__file__).resolve().parents[1]
PYTHON_HOST = [sys.executable, str(ROOT / "scripts" / "store.py")]
TARGETS = os.environ.get("ENIGMA_TEST_TARGETS", "vm").split(",")
SCOPE = "work:café"


@unittest.skipUnless(os.environ.get("ENIGMA_TEST_MATRIX_INTEROP") == "1",
                     "run scripts/test-matrix-host.sh to build both hosts")
class MatrixHostInteropTests(unittest.TestCase):
    def matrix_host(self, route: str) -> list[str]:
        artifact = ROOT / "build" / "host" / "enigma-durable-host"
        if route == "vm":
            return [str(Path(os.environ["NIL_SDK"]) / "nilinterpreter"), str(artifact.with_suffix(".nil"))]
        self.assertEqual(route, "native")
        return [str(artifact)]

    def call_host(self, host: list[str], route: str, action: str, database: Path,
                  *options: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run([*host, action, str(database), "--target", route, *options],
                              input=b"", capture_output=True, timeout=60, check=False)

    def initialize(self, host: list[str], route: str, database: Path) -> dict:
        result = self.call_host(host, route, "init", database, "--scope", SCOPE)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        created = json.loads(result.stdout)
        self.assertEqual(created["code"], "created")
        return created

    def reopen(self, host: list[str], route: str, database: Path, previous: dict) -> dict:
        result = self.call_host(host, route, "serve", database)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        ready = json.loads(result.stdout)
        self.assertEqual(ready["code"], "ready")
        self.assertEqual(ready["database_id"], previous["database_id"])
        self.assertEqual(ready["generation"], previous["generation"] + 1)
        self.assertNotEqual(ready["instance"], previous["instance"])
        _, payload = capture_checkpoint(database)
        persisted = json.loads(payload)
        self.assertEqual(persisted["database_id"], ready["database_id"])
        self.assertEqual(persisted["generation"], ready["generation"])
        self.assertEqual(persisted["incarnation"], ready["instance"])
        self.assertEqual(persisted["scope"], SCOPE)
        return ready

    def test_recovery_rotates_incarnations_across_both_hosts(self):
        marker = "é".encode()
        for route in TARGETS:
            with self.subTest(route=route), tempfile.TemporaryDirectory() as directory:
                matrix = self.matrix_host(route)
                database = Path(directory) / "store"
                created = self.initialize(matrix, route, database)
                legacy = (database / LEGACY_CHECKPOINT).read_bytes()
                converted = self.reopen(PYTHON_HOST, route, database, created)
                self.assertFalse((database / LEGACY_CHECKPOINT).exists())

                _, payload = capture_checkpoint(database)
                state = json.loads(payload)
                encoded = json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                write_state(database, state, shard_cap=encoded.index(marker) + 1)
                files, _ = capture_checkpoint(database)
                manifest = json.loads(json.loads(files[SHARD_MANIFEST])["payload"])
                first, second = manifest["shards"][:2]
                self.assertTrue(files[f'shards/{first["sha256"]}.shard'].endswith(marker[:1]))
                self.assertTrue(files[f'shards/{second["sha256"]}.shard'].startswith(marker[1:]))
                restore_checkpoint(database, {**files, LEGACY_CHECKPOINT: legacy})

                matrix_ready = self.reopen(matrix, route, database, converted)
                self.assertTrue((database / SHARD_MANIFEST).is_file())
                self.assertFalse((database / LEGACY_CHECKPOINT).exists())
                self.reopen(PYTHON_HOST, route, database, matrix_ready)

    def test_damaged_shards_never_revive_a_stale_checkpoint(self):
        for route in TARGETS:
            with self.subTest(route=route), tempfile.TemporaryDirectory() as directory:
                matrix = self.matrix_host(route)
                database = Path(directory) / "store"
                created = self.initialize(matrix, route, database)
                legacy = (database / LEGACY_CHECKPOINT).read_bytes()
                self.reopen(PYTHON_HOST, route, database, created)
                files, _ = capture_checkpoint(database)
                shard = database / next(name for name in files if name.startswith("shards/"))
                for fault in ("missing", "changed"):
                    for name, host in (("matrix", matrix), ("python", PYTHON_HOST)):
                        with self.subTest(route=route, host=name, fault=fault):
                            restore_checkpoint(database, {**files, LEGACY_CHECKPOINT: legacy})
                            if fault == "missing":
                                shard.unlink()
                            else:
                                original = shard.read_bytes()
                                shard.write_bytes(bytes([original[0] ^ 1]) + original[1:])
                            result = self.call_host(host, route, "serve", database)
                            self.assertNotEqual(result.returncode, 0)
                            self.assertEqual(result.stdout, b"")
                            self.assertIn(b"corrupt", result.stderr)
                            self.assertEqual((database / SHARD_MANIFEST).read_bytes(), files[SHARD_MANIFEST])
                            self.assertEqual((database / LEGACY_CHECKPOINT).read_bytes(), legacy)
