# Build and package Enigma with Djinn

Djinn is the project entry point for checking, building, testing and
packaging Enigma. NIL supplies the Matrix compiler and runtime.

Use Git, Python 3.9 or later and an x86-64 Linux host. From the project root,
fetch the [pinned Execute kit](https://github.com/exec-software/exec/tree/9b098a2906b07c1103a6d83a22af14e8c53c7604)
once into the user cache. For offline use, set `DJINN_KIT` to the absolute path
of a clean checkout at that revision and skip setup.

```sh
sh scripts/djinn.sh setup
sh scripts/djinn.sh check
export NIL_SDK=/absolute/path/to/exec-nilf/sdk
sh scripts/djinn.sh build
sh scripts/djinn.sh test
```

The launcher verifies the kit before each action. Djinn audits the checkout
before running the declared recipes. Select a complete SDK outside the checkout
with `NIL_SDK`. See the [SDK setup guide](development.md#get-the-sdk).

- `check` validates the Djinn manifest and source selection.
- `build` compiles the Enigma CLI, the Python host's Matrix worker, and the
  standalone Matrix host for VM and native. Their output paths start at
  `build/enigma`, `build/storage/enigma-storage-worker`, and
  `build/host/enigma-durable-host`. VM files use the `.nil` extension.
- `test` runs the Matrix, CLI and Python recovery checks on VM and native,
  then exercises the Matrix host and cross-host recovery.

## Package the sources

The package contains the Matrix record APIs, storage adapter, project
manifests, documentation and validation fixtures. Review the selection in
[`djinn.enigma.nildata`](../djinn.enigma.nildata). Stage intentional changes
to selected files before packaging because Djinn compares them with the Git
index.

```sh
sh scripts/djinn.sh package
```

Find the local archive at
`.execute/djinn-void/packages/enigma-v0.1.0-dev.tar.gz`.
Its top directory is `enigma-v0.1.0-dev/`.

With a compatible NIL SDK, you can also run `./scripts/test-records.sh` from
the extracted archive. Run the Djinn packaging steps from a Git checkout.

## Before distribution

Run durability tests against disposable fixtures before adopting a storage
change.

See the [packaging decision](design/ENI-0013-djinn-source-package.md).
