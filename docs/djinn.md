# Package Enigma with Djinn

The package contains the Matrix record APIs, storage adapter, project
manifests, documentation and validation fixtures.

Use Git, Python 3.9 or later and an x86-64 Linux host. From the project root,
fetch the [pinned Execute kit](https://github.com/exec-software/exec/tree/9b098a2906b07c1103a6d83a22af14e8c53c7604)
once into the user cache. For offline use, set `DJINN_KIT` to the absolute path
of a clean checkout at that revision and skip setup.

```sh
sh scripts/djinn.sh setup
sh scripts/djinn.sh inspect
sh scripts/djinn.sh check
sh scripts/djinn.sh package
```

The launcher verifies the kit before each action. Inspection and validation
scan the checkout. Packaging compares selected files with the Git index,
so stage intentional changes to those files first. Review the selection in
[`djinn.enigma.nildata`](../djinn.enigma.nildata). No application code runs during these steps.

Find the local archive at
`.execute/djinn-void/packages/enigma-v0.1.0-dev.tar.gz`.
Its top directory is `enigma-v0.1.0-dev/`. The command does not publish a release.

## Run project checks

Run these actions separately after provisioning the project dependencies.

- `sh scripts/djinn.sh test` runs `scripts/nil.sh check`.

With a compatible NIL SDK, you can also run `./scripts/test-records.sh` from
the extracted archive. Run the Djinn packaging steps from a Git checkout.

## Before distribution

Run durability tests against disposable fixtures before adopting a storage
change.

See the [packaging decision](design/ENI-0013-djinn-source-package.md).
