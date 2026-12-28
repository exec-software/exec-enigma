# ENI-0013 — Package Enigma sources with Djinn

Status — Proposed

## Context

Reviewers need a repeatable selection of the Matrix record APIs, storage adapter
and checked-in project manifest. Copying an entire worktree can include files
that do not belong in a distributable archive.

## Decision

Use the Execute project driver and an explicit selection in
`djinn.enigma.nildata`. Keep the existing project structure and native tooling.
Include the fixtures that the bundled validation scripts load and the guides
that document those scripts and the storage contracts.
Verify the external kit revision before invoking it.
Use the canonical GitHub repository address for NIL and retain the existing
SDK revisions.

Keep `NIL_SDK` and the local `.sdk` first in discovery. Prefer an adjacent
`exec-nilf/sdk` over its legacy checkout name when both are installed. Use that
order for both the Bash build scripts and the Python VM storage host so a
renamed sibling checkout works for building and reopening a store.

## Tradeoffs

The kit can be shared across checkouts. Offline development requires a
preloaded copy. Adding a new source directory may require a manifest update.
A reproducible source archive alone gives no runtime compatibility guarantee.

## Verification

Follow the [Djinn guide](../djinn.md) in a fresh checkout. Run the package
command twice and compare the archive hashes. Check the member list and
confirm that changing a selected file without staging it fails packaging.

Extract the archive and run `./scripts/test-records.sh` with a compatible NIL
SDK to verify that it contains the required validation fixtures.

Run the Python host's SDK-discovery test with only the renamed and legacy
sibling candidates available. The host must select the renamed sibling first
and fall back to the legacy one if the renamed interpreter is unusable.

```sh
python3 -m unittest discover -s tests -p test_durable_host.py -k prefers_renamed
```
