"""Independent process and disk checks for the hosted Anomalous provider."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_records import manifest


PROBE = os.environ.get("ENIGMA_ANOMALOUS_PROBE")
ROUTES = os.environ.get("ENIGMA_TEST_TARGETS", "vm,native").split(",")
KEY = "settings/theme"
VALUE = "dark: café".encode()


@unittest.skipUnless(PROBE, "run scripts/test-anomalous.sh to build the hosted probe")
class AnomalousProviderTests(unittest.TestCase):
    def run_probe(self, route: str, phase: str, directory: Path) -> None:
        artifact = Path(PROBE)
        command = [str(artifact)]
        if route == "vm":
            interpreter = Path(os.environ["NIL_SDK"]) / "nilinterpreter"
            command = [str(interpreter), "--no-ai", "--strict-bounds", str(artifact.with_suffix(".nil"))]
        completed = subprocess.run(
            [*command, phase, str(directory)],
            cwd=directory.parent, stdin=subprocess.DEVNULL,
            capture_output=True, check=False, timeout=90,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr.decode("utf-8", "replace"))
        self.assertEqual(completed.stderr, b"")
        self.assertEqual(completed.stdout, f"anomalous provider {phase} ok\n".encode())

    def test_hosted_admission_and_record_recovery(self) -> None:
        for route in ROUTES:
            with self.subTest(route=route), tempfile.TemporaryDirectory(prefix="enigma-anomalous-db-") as temporary:
                path = Path(temporary) / "store"
                self.run_probe(route, "seed", path)
                _, before, rows = manifest(path)
                self.assertEqual(before["scope"], "anomalous.provider.test")
                self.assertEqual(before["sequence"], 2)
                self.assertEqual(before["generation"], 4)
                self.assertEqual(list(rows), [KEY])
                self.assertEqual(rows[KEY][:2], (2, len(VALUE)))
                self.assertEqual(rows[KEY][2].read_bytes(), VALUE)
                bodies = sorted(body.read_bytes() for body in (path / "objects").iterdir())
                self.assertEqual(bodies, [VALUE, b"light"])
                authority = before["authority"]
                self.assertEqual(authority["clock_floor"], 1)
                self.assertEqual(authority["retired_through"], 0)
                self.assertEqual(authority["next_grant_id"], 3)
                self.assertEqual(
                    [(row["id"], row["entity"], row["session"], row["actions"])
                     for row in authority["grants"]],
                    [(1, "anomalous:person", 1, 3), (2, "anomalous:agent", 2, 1)],
                )

                for tick in (2, 3):
                    self.run_probe(route, "reopen", path)
                    _, after, reopened_rows = manifest(path)
                    self.assertEqual(after["database_id"], before["database_id"])
                    self.assertNotEqual(after["incarnation"], before["incarnation"])
                    self.assertEqual(after["generation"], before["generation"] + 2)
                    self.assertEqual(after["sequence"], before["sequence"])
                    self.assertEqual(reopened_rows, rows)
                    self.assertEqual(sorted(body.read_bytes() for body in (path / "objects").iterdir()), bodies)
                    authority = after["authority"]
                    self.assertEqual(authority["clock_floor"], tick)
                    self.assertEqual(authority["retired_through"], tick)
                    self.assertEqual(authority["next_grant_id"], tick + 2)
                    self.assertEqual(
                        [(row["id"], row["entity"], row["session"], row["actions"])
                         for row in authority["grants"]],
                        [(tick + 1, "anomalous:agent", tick + 1, 1)],
                    )
                    before = after
