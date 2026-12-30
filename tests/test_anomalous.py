"""Studio's credentialed Linux peers against the staged Enigma provider."""

from __future__ import annotations

from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import tempfile
import unittest

from anomalous_backup import capture_backup, restore_backup
from test_records import manifest


PROBE = os.environ.get("ENIGMA_ANOMALOUS_PROBE")
DIMENSION = os.environ.get("ENIGMA_DIMENSION_FIXTURE")
ROUTES = os.environ.get("ENIGMA_TEST_TARGETS", "vm,native").split(",")
KEY = "settings/theme"


@unittest.skipUnless(PROBE and DIMENSION, "run scripts/test-anomalous.sh to build the hosted provider")
class AnomalousProviderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        fixture = Path(DIMENSION) / "code"
        cls.declaration = fixture / "examples/studio.nildata"
        spec = importlib.util.spec_from_file_location("dimension_property_host", fixture / "tests/property_host.py")
        cls.dimension = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.dimension)

    def provider_command(self, route: str) -> list[str]:
        artifact = Path(PROBE)
        if route == "vm":
            interpreter = Path(os.environ["NIL_SDK"]) / "nilinterpreter"
            return [str(interpreter), "--no-ai", "--strict-bounds", str(artifact.with_suffix(".nil")), "--"]
        return [str(artifact)]

    @contextmanager
    def provider(self, route: str, mode: str, store: Path, *, exit_status: int = 0):
        with subprocess.Popen(
            [*self.provider_command(route), mode, str(store), str(self.declaration)],
            cwd=store.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0,
        ) as host:
            try:
                self.assertEqual(self.dimension.exchange(host, secrets.token_hex(16).encode()), b"ready")
                yield host
                host.stdin.close()
                self.assertEqual(host.wait(timeout=10), exit_status)
                self.assertEqual(host.stdout.read(1), b"")
                self.assertEqual(host.stderr.read(), b"")
            finally:
                if host.poll() is None:
                    host.kill()

    def action(self, host, role: str, tick: int, packet: bytes) -> bytes:
        return self.dimension.exchange(host, f"{role} {tick} ".encode() + packet)

    def turns(self, host, store: Path, peers, dialogue) -> None:
        approved = set()
        for role, tick, _, expected in dialogue:
            channel, child = peers[role]
            packet = self.dimension.request(channel, child)
            self.assertEqual(packet is None, expected is self.dimension.BLOCKED, (role, tick))
            before, old_state, old_rows = manifest(store)
            if packet is None:
                channel.sendall(b"denied")
                self.assertEqual((store / "manifest.json").read_bytes(), before)
                continue
            if role not in approved:
                self.assertEqual(self.action(host, role, tick, packet), b"denied")
                self.assertEqual((store / "manifest.json").read_bytes(), before)
                self.assertEqual(self.action(host, role, tick, b"admit"), b"admitted")
                approved.add(role)
            if expected is None:
                # Authenticate the queued write, then observe peer exit and close its binding.
                self.assertEqual(channel.recv(1), b"")
                self.assertEqual(child.wait(timeout=5), 0)
                self.assertEqual(self.action(host, role, tick, b"close"), b"closed")
                self.assertEqual(self.action(host, role, tick, packet), b"denied")
                self.assertEqual(self.action(host, role, tick, b"admit"), b"denied")
            else:
                reply = self.action(host, role, tick, packet)
                channel.sendall(reply)
                self.assertEqual(reply, expected, (role, tick))
            after, state, rows = manifest(store)
            if expected in (b"ok 1 dark", b"ok 2 light") and packet.startswith(b"set "):
                self.assertEqual(state["sequence"], old_state["sequence"] + 1)
            else:
                self.assertEqual(state["sequence"], old_state["sequence"])
                self.assertEqual(rows, old_rows)
            if expected is None or expected == b"denied":
                self.assertEqual(after, before)

    def assert_unrecognized_sender(self, store: Path, child: subprocess.Popen) -> None:
        before = (store / "manifest.json").read_bytes()
        channel, sender = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        with channel, sender:
            channel.setsockopt(socket.SOL_SOCKET, socket.SO_PASSCRED, 1)
            channel.settimeout(5)
            # The real sender is this process, outside the expected peer process.
            sender.sendall(b"read")
            with self.assertRaisesRegex(RuntimeError, "Unrecognized client process"):
                self.dimension.request(channel, child)
        self.assertEqual((store / "manifest.json").read_bytes(), before)

    def assert_bad_declaration(self, route: str, store: Path) -> None:
        declaration = store.parent / "wrong-studio.nildata"
        declaration.write_bytes(self.declaration.read_bytes().replace(b"example.studio", b"example.other"))
        before = manifest(store)
        refused = subprocess.run(
            [*self.provider_command(route), "open", str(store), str(declaration)],
            cwd=store.parent, input=secrets.token_hex(16).encode() + b"\n",
            capture_output=True, timeout=10,
        )
        self.assertEqual((refused.returncode, refused.stdout, refused.stderr), (2, b"", b""))
        self.assertEqual(manifest(store), before)

    def reopen(self, assistant, providers) -> None:
        channel, child = assistant
        for role, tick, _, expected in self.dimension.SECOND:
            packet = self.dimension.request(channel, child)
            self.assertEqual(packet, b"read")
            for host, store in providers:
                before = (store / "manifest.json").read_bytes()
                if expected == b"ok 2 light":
                    self.assertEqual(self.action(host, role, tick, b"admit"), b"admitted")
                self.assertEqual(self.action(host, role, tick, packet), expected)
                if expected == b"denied":
                    self.assertEqual((store / "manifest.json").read_bytes(), before)
            channel.sendall(expected)

    def verify_recovery(self, previous: dict, reopened: dict) -> None:
        self.assertEqual(reopened["database_id"], previous["database_id"])
        self.assertNotEqual(reopened["incarnation"], previous["incarnation"])
        self.assertGreater(reopened["generation"], previous["generation"])
        self.assertEqual(reopened["sequence"], previous["sequence"])
        authority = reopened["authority"]
        self.assertEqual(authority["retired_through"], previous["authority"]["next_grant_id"] - 1)
        self.assertGreater(authority["clock_floor"], previous["authority"]["clock_floor"])
        self.assertEqual(
            [(row["id"], row["entity"], row["actions"]) for row in authority["grants"]],
            [(previous["authority"]["next_grant_id"], "assistant", 1)],
        )

    def assert_publication_uncertain(self, route: str, store: Path) -> None:
        canonical = store / "manifest.json"
        saved = store.parent / "hidden-manifest.json"
        with self.provider(route, "open", store, exit_status=4) as host:
            self.assertEqual(self.action(host, "editor", 1, b"admit"), b"admitted")
            raw, state, rows = manifest(store)
            inventory = set((store / "objects").iterdir())
            canonical.rename(saved)
            canonical.mkdir(mode=0o700)
            try:
                self.assertEqual(self.action(host, "editor", 2, b"set dark 2"), b"outcome_unknown")
                self.assertEqual(host.wait(timeout=10), 4)
            finally:
                canonical.rmdir()
                saved.rename(canonical)
        self.assertEqual(manifest(store), (raw, state, rows))
        candidates = set((store / "objects").iterdir()) - inventory
        self.assertEqual([candidate.read_bytes() for candidate in candidates], [b"dark"])

    def exercise(self, route: str, root: Path) -> None:
        store = root / "studio"
        backup = root / "studio-backup"
        restored = root / "studio-restored"
        with self.dimension.peer("editor") as editor, self.dimension.peer("assistant") as assistant:
            with self.provider(route, "create", store) as host:
                self.assert_unrecognized_sender(store, assistant[1])
                self.turns(host, store, {"editor": editor, "assistant": assistant}, self.dimension.FIRST)
            raw, first, rows = manifest(store)
            self.assertEqual(first["scope"], "anomalous.studio.personal.v1")
            self.assertEqual(first["sequence"], 2)
            self.assertEqual(list(rows), [KEY])
            self.assertEqual(rows[KEY][:2], (2, len(b"light")))
            self.assertEqual(rows[KEY][2].read_bytes(), b"light")
            bodies = sorted(body.read_bytes() for body in (store / "objects").iterdir())
            self.assertEqual(bodies, [b"dark", b"light"])
            self.assert_bad_declaration(route, store)
            receipt = capture_backup(store, backup)
            self.assertEqual((store / "manifest.json").read_bytes(), raw)
            restore_backup(backup, restored, receipt)
            self.assertEqual((restored / "manifest.json").read_bytes(), raw)
            self.assertEqual([body.read_bytes() for body in (restored / "objects").iterdir()], [b"light"])
            with self.provider(route, "open", store) as source_host, self.provider(route, "open", restored) as restored_host:
                self.reopen(assistant, ((source_host, store), (restored_host, restored)))

        _, second, recovered_rows = manifest(store)
        self.verify_recovery(first, second)
        self.assertEqual(recovered_rows, rows)
        self.assertEqual(sorted(body.read_bytes() for body in (store / "objects").iterdir()), bodies)
        _, restored_state, restored_rows = manifest(restored)
        self.verify_recovery(first, restored_state)
        self.assertNotEqual(restored_state["incarnation"], second["incarnation"])
        self.assertEqual(restored_rows[KEY][2].read_bytes(), b"light")
        self.assert_publication_uncertain(route, store)

    def test_credentialed_studio_round_trip(self) -> None:
        for route in ROUTES:
            with self.subTest(route=route), tempfile.TemporaryDirectory(prefix="enigma-studio-") as temporary:
                original_handler = signal.signal(signal.SIGALRM, self.dimension.timeout)
                signal.alarm(90)
                try:
                    self.exercise(route, Path(temporary))
                finally:
                    signal.alarm(0)
                    signal.signal(signal.SIGALRM, original_handler)
