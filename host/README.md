# The Matrix durable host

`enigma-durable-host` is the Matrix implementation of the persistence host
ENI-0002 described and [ENI-0003](../docs/design/ENI-0003-matrix-durable-host.md)
decided to port. It presents the same command surface as `scripts/store.py`:

```sh
enigma-durable-host init <directory> --scope <scope>
enigma-durable-host serve <directory>
```

`--target` is accepted and ignored. It selected a worker route for the Python
host; staging is in process now.

Build and exercise this host with a compatible SDK and the pinned Djinn kit:

```sh
sh scripts/djinn.sh build
sh scripts/djinn.sh test
```

The test recipe runs the Matrix checks, recovery and storage-fault contracts
on both routes, and cross-host reopen tests. Use `./scripts/test-matrix-host.sh`
for a focused host run.

Candidate validation and payload identity are tested in Matrix, in the
`enigma.host.candidate` suite beside the code they exercise, because that logic
moved here when the worker process went away. What stays in Python is the
external-oracle layer: real restarts and `SIGKILL`, lock contention, injected
storage faults, and byte-identity against the other encoder. A program cannot
witness its own death, and it cannot be the only witness to whether its bytes
reached the disk. [ENI-0003](../docs/design/ENI-0003-matrix-durable-host.md)
records the full division.

## What the collapse changed

The host/worker split was a language boundary, not an isolation boundary, and
it is gone: staging calls `stage_request_typed` in process instead of spawning a
worker. The request envelope is still serialized and re-parsed on the way in,
deliberately, so the worker's strict validation stays exactly as qualified
rather than gaining a second, looser entry point.

The reply stays typed so a checkpoint and full discovery result do not need to
fit together inside one NILData value. Candidate validation is unchanged; the
external worker encodes the same bounded JSON packet from checked component
fragments. [ENI-0006](../docs/design/ENI-0006-bounded-evidence-discovery.md)
defines this framing boundary.

A fresh worker process per dispatch used to make retained authority
structurally impossible. In one process that becomes a code invariant, so every
dispatch re-derives its identity from the committed payload, and
`check_candidate` keeps every check the Python host performed on a worker
reply. Those checks are the only remaining verification that a staged candidate
is a legitimate successor to committed state, and they run before publication.

## Checkpoint layouts

The Matrix host creates a single-file checkpoint. It can also open and commit
Python-created sharded stores. A present sharded manifest governs recovery
and each shard it names must validate. Both hosts hold the same writer lock
and retire loaded grants before emitting `ready`.
[ENI-0014](../docs/design/ENI-0014-sharded-host-recovery.md)

## One difference worth knowing

The Python host opens the database directory once and performs every later
operation relative to that descriptor, so a swapped directory cannot redirect
it mid-session. NIL's file operations are path-based with no-follow on the
final component only, and place parent-directory containment outside their
contract. ENI-0002 already assumes a trusted owner of the storage directory and
its ancestry, so this is not a regression against the stated guarantee, but it
is weaker than what `store.py` actually does. A directory-relative surface
would close it.
