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
operation. Closing a route revokes its Dimension session and discards its
private Enigma client. Reopening durably retires the loaded Enigma grants
before the host can admit a new binding.

The hosted Studio example uses the pinned Dimension declaration for its
`theme` preference. The Linux supervisor checks the kernel-supplied sender
credentials against the launched process and selects a role from host
policy. Only the supervisor can send admission, close, and request
messages to the Matrix provider's private pipe. The provider checks the
declared package, edition, placement, and property before opening the
record store. Each process starts with all routes unapproved.

Keep identity and live authority with Anomalous. The provider serves
application state after admission. Boot configuration, device
ownership and the policy used to admit the provider stay at their existing
boundaries during qualification. Preserve the [property contract][properties]
for the single theme property. The host selects its label and storage scope.
Each successful theme write advances the public property's version by one.
This follows from the store's single-key bound and the record version used
for compare-and-set. The record manifest can also commit the authority clock
during a read or conflict while leaving the property version and body intact.

## Tradeoffs

The hosted proof uses real Linux process provenance, Dimension session
checks and Enigma recovery. Its supervisor assigns roles and supplies
logical time under disposable policy. It still needs native provenance and
host-authenticated person and agent identities for deployment.

The restore proof copies a closed generation to a new private directory.
It takes the writer lock and verifies the canonical manifest and every live
body before copying. The test supervisor keeps the capture receipt separate
and checks it against the backup before restoring.
It leaves replaced and orphaned objects behind, places a fresh lock file
in the destination and uses Enigma's ordinary recovery before admission.
The restored store carries the captured database identity and version.
Every restored client binding belongs to a new incarnation. Promote a
restored generation only through a separately qualified operator procedure.

Keep the engine in `exec-enigma`. Package a subsequent independently
launchable adapter as `exec-anomalous-vessels-enigma` under
`vessels/enigma`, with a Djinn build and a pinned source dependency. Publish
the eventual developer-facing contract in Dimension with the reach verified
for that edition. Follow the [Anomalous package layout][packages].

## Verification and adoption

1. Run `scripts/test-anomalous.sh` with the pinned Dimension checkout and
   matching SDK. It builds the Studio preference host for Linux VM and
   native execution. The supervisor uses the existing Studio client
   requests and verifies read access, CAS, read-only refusal, expiry,
   disconnect before queued dispatch, and fresh approval after restart.
2. Inject a manifest publication failure and require an uncertain outcome.
   Verify the closed-store copy and restore with the same application,
   including exact bytes, the original property version and refusal of old
   authority. A live application migration requires its own rollout and
   restore rehearsal.
3. Qualify native NIL execution, an independently admitted client and
   service, and bounded owned data transfer. Provide a storage adapter for
   a supervised object service with a fenced writer, exact bytes, an atomic
   commit barrier and explicit uncertainty. Exercise power-loss and
   recovery claims at that layer with their own tests.

The [native link fixture][links] and [durable document fixture][storage]
provide starting points for step 3.

## Native Studio integration gate

Give each admitted Studio client a private request and reply route. The
supervisor resolves the live peer, its subject, monotonic time, and the
bound reply destination. During serialized dispatch, recheck the current
Dimension session, the pinned Studio declaration source, edition and
placement, plus rights and expiry. Compare the expected property version
on writes. This first binding permits the editor and assistant to read.
Only the editor can compare and set `theme` to `dark` or `light`.
Closing a route retires its session and discards queued data.

Give the supervised Enigma owner a separate gate for the one storage
object. The supervisor keeps the writer lease and resolves the provider
incarnation before both reads and commits. The RPC limit is 4,096 bytes
including its envelope. Storage accepts 0–4,096 value bytes with
presence, exact length, and durable generation carried separately from
the checked byte buffer. Expected durable generation zero represents
absence. A committed empty object has a positive generation. Check
the complete framed manifest, authority state, and live body against
the storage limit on every publication. Keep the RPC sequence, session
generation, writer epoch, durable generation, and property version
independent. An authority-clock update can change the durable generation
while the property version stays fixed.

| Storage evidence | Provider result |
| --- | --- |
| Durable publication and byte verification completed | `committed` with the new durable generation. Report the property version separately. |
| Admission or expected generation was refused before I/O | `refused` with a bounded reason and zero object I/O. |
| Staging failed before the marker attempt | `refused` with an unpublished outcome. Quarantine the owner. |
| Marker attempt or subsequent verification failed | `outcome_unknown`. Quarantine the owner and require cold verified recovery. |

After a response is lost following possible dispatch, retry delivery
only for a retained reply with the same live route and sequence.
Otherwise reconcile the value and version through a fresh authorized
read before deciding whether to issue a new write. The first native
end-to-end test should commit one editor change, lose its response,
retire the route, and recover from the same
media. Refuse the old authority before reading the exact saved value
and version under fresh approval. Also check assistant write refusal,
insufficient copy capacity, present-empty and full binary object values,
and a damaged newest publication.

A native profile-2 QEMU fixture has qualified a sealed Matrix-to-Ny call
with zero workload service authority and an enforced instruction budget.
A separate native fixture has qualified a correlated request and reply
between two exact task generations, including closure before a queued
request can reach the service after requester retirement.
[Mixed-language admission proof][native-mixed] · [Native request/reply proof][native-rpc]

The [native object proof][native-store] exercises one 4 KiB opaque value
on a private QEMU disk. It checks writer retirement and expected
generation before I/O, quarantines an uncertain commit, and refuses to
mount if the newest value is damaged. The [native activation proof][native-activation]
adds one task-bound entropy draw and requires verified publication of a
fresh incarnation before reporting activation. The Studio provider still
needs an admitted edition and resource budget, plus supervised request,
storage, and entropy bindings that apply live admission policy.

[properties]: https://github.com/exec-software/exec-anomalous-dimension/blob/71d84c09ea0a96060fca8387a987ad2db603f508/code/anomalous.properties/readme.md
[interpreter]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/adr/0092-run-nil-on-anomalous-with-a-native-interpreter.md
[filesystem]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/specs/system/filesystem.md
[packages]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/package-layout.md
[links]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/adr/0183-qualify-ny-link-admission.md
[storage]: https://github.com/exec-software/exec-anomalous/blob/77bd87abb7d7814f24cf4e241c6fe4e9ce871a2c/docs/adr/0063-prove-native-durable-document-storage.md
[native-mixed]: https://github.com/exec-software/exec-anomalous/pull/66
[native-rpc]: https://github.com/exec-software/exec-anomalous/pull/70
[native-store]: https://github.com/exec-software/exec-anomalous/pull/71
[native-activation]: https://github.com/exec-software/exec-anomalous/pull/87
