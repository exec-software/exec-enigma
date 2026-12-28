# ENI-0014 — Share sharded evidence checkpoints between hosts

Status — Implemented

## Context

The Python host began publishing `enigma.shards.v1` manifests with
content-addressed files. The Matrix host still opened only
`checkpoint.json`. Python recovery could mistake a missing referenced
shard for an absent manifest and read an older legacy checkpoint.

## Decision

The manifest is authoritative whenever present. The hosts validate its digest,
shape, bounded byte counts, and every referenced file before decoding the
evidence payload. Missing, unsafe, and corrupt referenced files fail recovery.
A legacy checkpoint is eligible only in the absence of a manifest.

Keep the evidence payload and sharded manifest schemas. The Python host
creates sharded stores and converts legacy stores on commit. The Matrix host
creates legacy stores and retains the layout of an existing store. Its
bounded evidence payload fits in one shard at the existing default shard cap.
It accepts ordered multi-shard payloads and validates UTF-8 after reassembly.

Each host stages and syncs private shard files, syncs the shard directory, then
atomically publishes and syncs the manifest under the writer lock. Orphan
cleanup follows durable publication. Recovery commits a fresh incarnation and
retires loaded grants before returning `ready`.

## Tradeoffs

The hosts share disk state while retaining different creation defaults. A
Matrix sharded publication reclaims the previous manifest's shards and
any superseded private checkpoint when possible.
The Python host also scans for unreferenced shard names left by earlier
interruptions. Both hosts require trusted storage ancestry. The Matrix host
uses path-based NIL I/O. The Python host pins directory descriptors.

## Verification

Run `sh scripts/djinn.sh test` with a complete SDK. The host tests cover
shard and manifest publication faults, legacy conversion, reopening across
hosts, unchanged database identity, and rejection of a missing shard even
when a valid older checkpoint remains.

The storage unit suite allows 90 seconds per test for the combined full-history
fixture. It exercises 1,024 writes, codec round trips, and compaction in a
single test. The host request deadline stays at 30 seconds.
