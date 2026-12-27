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
Use the shorter GitHub repository addresses for NIL. Retain the existing SDK
revisions and local checkout paths.

Keep `NIL_SDK` and the local `.sdk` first in discovery. Prefer an adjacent
`exec-nilf/sdk` over its legacy checkout name when both are installed.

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
