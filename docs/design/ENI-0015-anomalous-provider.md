# ENI-0015 — Enigma as an Anomalous database provider

Status — Proposed provider architecture

## Context

Enigma is the intended primary database provider for Anomalous. Start with
application records, where a consumer can read a value and replace it against
an expected version. Enigma already has a Matrix record engine, a bounded
embedded profile and durable recovery on Linux. Anomalous has a
[hosted property contract][properties] backed by live Dimension admission
sessions. Those are independently versioned components.

Anomalous selects a [native NIL interpreter][interpreter] for running NIL
programs. Its [filesystem direction][filesystem] describes authority over
opaque objects and versions. Its existing native durable-document proof
covers one bounded document on a disposable device extent. Enigma's current
Linux build requires owner-only files, a single-writer lock, private durable
publication and entropy for a fresh incarnation.

## Decision

Qualify a single Linux-hosted record scope first. The provider owns the
record owner, grants and trusted clock. Before each read or write, it
resolves the live Dimension subject and provider generation in the same
serialized turn as the database operation. An independent provider rule
selects the scope, key and rights. A bound application supplies the requested
operation, value and expected version. A database row supplies data.

Use the current record profile for the proof. One fixture binds a person
with read and write rights and an agent with read rights to the same
provider-selected key. Every allowed operation uses an Enigma grant with
the corresponding rights, fresh context and a bounded byte budget.
Provider denial returns no value or version and runs before any database
operation. Closing a route ends its binding. Reopening retires loaded
Enigma grants before a host can admit a new binding.

Keep identity and live authority with Anomalous. The first provider will
serve application state after admission. Boot configuration, device
ownership and the policy used to admit the provider stay at their existing
boundaries during qualification. Preserve the [property contract][properties]
for a settings consumer, including its type, label and per-property version
semantics. An Enigma version is an opaque concurrency token at that boundary.

## Tradeoffs

The hosted proof exercises the real Dimension session checks and Enigma
recovery with synthetic policy. Its clock and subjects come from the fixture.
It leaves native scheduling, authentication, and channel provenance to the
Anomalous integration. It also leaves the current record schema unchanged.

Keep the engine in `exec-enigma`. Package a subsequent independently
launchable adapter as `exec-anomalous-vessels-enigma` under
`vessels/enigma`, with a Djinn build and a pinned source dependency. Publish
the eventual developer-facing contract in Dimension with the reach verified
for that edition. Follow the [Anomalous package layout][packages].

## Verification and adoption

1. Run `scripts/test-anomalous.sh` with the pinned Dimension checkout and
   matching SDK. Check read access, an authorized CAS, stale CAS, revoked or
   mismatched admission, and identical durable data after a process restart.
   The fixture exercises the same local owner on Linux VM and native routes.
2. Connect one disposable hosted application using verified sender
   provenance and externally supplied policy. Qualify disconnect, stale
   bindings, uncertain publication and reopening, then verify backup and
   restore before moving a live application.
3. Qualify native NIL execution, an independently admitted client and
   service, and bounded owned data transfer. Provide a storage adapter for
   a supervised object service with a fenced writer, exact bytes, an atomic
   commit barrier and explicit uncertainty. Exercise power-loss and
   recovery claims at that layer with their own tests.

The [native link fixture][links] and [durable document fixture][storage]
provide starting points for step 3. The first native end-to-end gate should
commit one record, destroy the owner, restart from the same test media and
require new authority before reading the exact persisted value.

[properties]: https://github.com/exec-software/exec-anomalous-dimension/blob/71d84c09ea0a96060fca8387a987ad2db603f508/code/anomalous.properties/readme.md
[interpreter]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/adr/0092-run-nil-on-anomalous-with-a-native-interpreter.md
[filesystem]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/specs/system/filesystem.md
[packages]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/package-layout.md
[links]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/adr/0183-qualify-ny-link-admission.md
[storage]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/adr/0063-prove-native-durable-document-storage.md
