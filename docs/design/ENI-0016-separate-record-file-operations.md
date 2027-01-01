# ENI-0016 — Separate record file operations from recovery

Status — Implemented for the POSIX record store

## Context

Enigma's record owner verifies application bodies, tracks authority, and
commits recovery before returning a usable handle. It also directly managed
POSIX paths, file locks, and publication. Anomalous can run admitted NIL in
native tasks and has demonstrated a scoped durable object. Its setup
fixture accepts 444 opaque bytes per object. Even the empty hosted Studio
manifest envelope exceeds that limit. [Admitted NIL execution][native-nil] · [Durable setup state][durable-setup]

## Decision

Put POSIX storage operations for records in `enigma.records.file_storage`.
It opens and checks the writer lock, reads bounded manifest and body byte
arrays, stages new bodies without clobbering an existing object, and
publishes the manifest. Initial publication also synchronizes the store's
parent directory. The record owner closes an acquired lock on both open
failure and normal shutdown.

Validate the envelope from a complete byte array using the same parser
and digest check that the file reader uses. The record owner verifies the
manifest schema, the declared scope and storage limits, and every live
body's size, digest and UTF-8. It retires the old grants, installs a fresh
incarnation and commits it before reporting ready. An operation that
advances only the authority clock can still publish the manifest.

Stage a body durably before attempting manifest publication. A failed
stage poisons the owner with a known absence of the logical write. A failed
manifest publication poisons the owner with an uncertain outcome. Reopen
validates the canonical generation before granting new authority.

Keep the record index page width and framing arithmetic in
`enigma.records.framing`. The record index imports both functions for
the existing paged JSON representation. A bounded provider can import
the same arithmetic in a standalone NIL edition without loading the
record index or standard library.

## Tradeoffs

The current record session selects the file implementation directly.
Application constructors, file layout and receipts continue to use the
existing contract. The separation gives a future native implementation
bounded byte operations to match and keeps scope and recovery policy in
one place.

The native storage service needs a separately admitted object, a writer
fence enforced on publication, a committed byte budget sufficient for
the full profile being offered, and an observable durability barrier.
Native Enigma also needs fresh incarnation entropy and an independently
admitted request/reply route. Qualify the bounded service on its actual
medium before issuing durable receipts from the native provider.

The [native object proof][native-store] qualifies one 4 KiB opaque value
on a private QEMU disk with boot-local writer fencing and cold recovery.
The largest observed Studio snapshot in the hosted single-preference
fixture was 1,187 bytes with a 12-byte length frame, including its
canonical manifest and the sole live body. A supervised storage
adapter still needs to publish and validate the provider's data and
authority state together within its declared limits.

## Verification

- Run `./scripts/test-records.sh` on the NIL VM and as a Linux native
  executable. Check exact bytes, body-first publication, failure receipts,
  and recovery with fresh authority. The suite also compiles the shared
  framing module without the standard library and verifies the 33-row
  result of 38 framing bytes.
- Run `./scripts/test-anomalous.sh` with the pinned SDK and Dimension
  checkout. Check Studio admission and exact restart and restore.
- Run Djinn check, build, and package to verify the common source layout.

[native-nil]: https://github.com/exec-software/exec-anomalous/blob/e3b0e64b6f4c682c688a007e9667862237d03198/docs/adr/0215-run-an-admitted-nil-edition-in-a-native-task.md
[durable-setup]: https://github.com/exec-software/exec-anomalous/blob/e3b0e64b6f4c682c688a007e9667862237d03198/docs/adr/0219-qualify-durable-native-antimatter-setup.md
[native-store]: https://github.com/exec-software/exec-anomalous/pull/71
