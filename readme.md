# Enigma

Enigma is an embedded database engine written in
[Matrix](https://github.com/exec-software/exec-nilf).
It gives applications two ways to store information. An **evidence ledger**
preserves competing reports and their sources over time. A **record store**
keeps versioned UTF-8 documents and supports conditional updates.

For example, two inspections can disagree about whether a shipment arrived.
The ledger can show both reports, who submitted them and what was known at an
earlier revision. The record store can hold the shipment manifest and reject
an update based on a stale copy.

[Application guide](docs/applications.md) · [Storage and recovery](docs/persistence.md) ·
[Development](docs/development.md) · [Security boundaries](SECURITY.md) ·
[Support Execute Software on Ko-fi](https://ko-fi.com/execsoftware)

## Run the evidence demo

Use Bash and a complete NIL SDK. The [SDK setup guide](docs/development.md#get-the-sdk)
identifies the compiler and runtime revision required by the durable session
APIs. Set `NIL_SDK` to the directory containing `nilbuild` and `nilcompiler`,
or put the SDK at `../exec-nilf/sdk`.

```sh
export NIL_SDK=/path/to/exec-nilf/sdk
sh scripts/djinn.sh setup
sh scripts/djinn.sh build
NIL_STRICT_BOUNDS=1 ./build/enigma --demo
```

The demo uses synthetic data in memory. It adds an opposing report, withdraws
it, then reads the earlier revision and tests two access limits.

```text
Enigma evidence demo (synthetic, in memory)
initial: supported
after opposition: contested
after withdrawal: supported
historical revision 2: contested
budget 1: incomplete
after revocation: denied
```

A proposition consists of a subject, relation and object. Its status describes
the available evidence. A result of `incomplete` means the engine could not
finish the requested scan. A result of `denied` means the caller lacked
authority to perform the operation.

## Choose an integration

| Application need | Matrix package |
| --- | --- |
| Query and update evidence for the lifetime of a process | [enigma.client](ext/enigma-client/README.md) |
| Keep evidence, grants and revision history across restarts | [enigma.durable](ext/enigma-durable/README.md) |
| Store documents by key and check the version before replacing them | [enigma.records](ext/enigma-records/README.md) |
| Save local settings in the record format with smaller limits | [Enigma Lite](ext/enigma-lite/README.md) |
| Record a handoff and check whether its inputs have changed | [enigma.work](ext/enigma-work/README.md) |

Evidence and application records have separate formats and capacity limits.
The [evidence profile](docs/design/ENI-0008-bounded-capacity.md) retains up to
1,024 events, reserves a slot for withdrawal and returns at most 128 evidence
items per read. The [record profile](docs/design/ENI-0009-application-records.md)
accepts UTF-8 bodies up to 4 MiB. Version zero requests creation only.

## Open a persistent evidence store

The Python 3 host requires a POSIX system. Use a new directory on a local
filesystem that supports advisory locks, atomic replacement and file and
directory synchronization. Building both targets also requires an LLVM-enabled
SDK and a C++ linker.

```sh
sh scripts/djinn.sh build
mkdir -p data
python3 scripts/store.py init data/example --scope work
python3 scripts/store.py serve data/example
```

The host accepts requests on standard input. It holds an exclusive writer
lock and confirms updates after synchronizing the checkpoint and directory.
Reopening a store retires prior session grants. The host must admit callers
again and issue fresh grants. See the [protocol examples](docs/persistence.md)
for request formats and how to handle an unconfirmed write.

**Use synthetic data during development.** The embedding application supplies
identity and logical time. Enigma trusts code in its process and stores data
without encryption. It has no network listener or authentication service.
The current build is unqualified for sensitive or production data.

## Build and test

```sh
sh scripts/djinn.sh check
sh scripts/djinn.sh build
sh scripts/djinn.sh test
```

Djinn builds and tests both VM and native artifacts. Set
`NIL_STRICT_BOUNDS=1` when launching generated binaries yourself. The
[development guide](docs/development.md) covers VM-only commands and
additional suites for record storage, guarded writes and recovery.

[Design decisions](docs/design/README.md) · [Validation](docs/validation.md) ·
[Contributing](CONTRIBUTING.md) · [Contributors](contributors.md) · [MIT License](LICENSE)

## Source package

[Package Enigma with Djinn](docs/djinn.md).
