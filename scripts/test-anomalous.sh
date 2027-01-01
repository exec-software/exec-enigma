#!/usr/bin/env bash
set -euo pipefail

script_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$script_directory/sdk.sh"

target=all
if [[ $# -eq 2 && "$1" == --target ]]; then
    target=$2
elif [[ $# -ne 0 ]]; then
    printf 'Usage: DIMENSION_DIR=/absolute/checkout ./scripts/test-anomalous.sh [--target vm|native|all]\n' >&2
    exit 2
fi
case "$target" in
    all) routes=vm,native ;;
    vm|native) routes=$target ;;
    *) printf 'Target must be vm, native, or all.\n' >&2; exit 2 ;;
esac
if [[ $(uname -s) != Linux ]]; then
    printf 'Studio provider validation requires Linux process credentials.\n' >&2
    exit 2
fi

dimension_revision=71d84c09ea0a96060fca8387a987ad2db603f508
if [[ ${DIMENSION_DIR:-} != /* || ! -d "$DIMENSION_DIR" ]]; then
    printf 'DIMENSION_DIR must name an existing absolute Dimension checkout.\n' >&2
    exit 2
fi
if ! revision="$(git -C "$DIMENSION_DIR" rev-parse --verify HEAD 2>/dev/null)" ||
    [[ "$revision" != "$dimension_revision" ]]; then
    printf 'DIMENSION_DIR must be checked out at %s.\n' "$dimension_revision" >&2
    exit 2
fi
enigma_setup_sdk
export NIL_SDK="$enigma_sdk_directory"

temporary="$(mktemp -d "${TMPDIR:-/tmp}/enigma-anomalous.XXXXXXXX")"
temporary="$(cd -- "$temporary" && pwd -P)"
trap 'rm -rf -- "$temporary"' EXIT
fixture="$temporary/validation/anomalous"
mkdir -p "$fixture" "$temporary/dimension"
cp -- "$enigma_project_root/validation/anomalous/"{main.matrix,nil.project.nildata} "$fixture/"
ln -s -- "$enigma_project_root/src" "$temporary/src"
ln -s -- "$enigma_project_root/ext" "$temporary/ext"

# Stage the published inputs from the commit, leaving the source checkout alone.
git -C "$DIMENSION_DIR" archive "$dimension_revision" \
    dimension license notice.md code/kit \
    code/anomalous.admission code/anomalous.application code/anomalous.warrant \
    code/examples/studio.nildata code/tests/property_host.py |
    tar -xf - -C "$temporary/dimension"
"$temporary/dimension/dimension" stage "$fixture/dimensions" anomalous.admission

project="$fixture/nil.project.nildata"
"$NIL_SDK/nilbuild" check --project "$project" --sdk "$NIL_SDK"
"$NIL_SDK/nilbuild" build --project "$project" --sdk "$NIL_SDK" --target "$target"
export ENIGMA_ANOMALOUS_PROBE="$temporary/build/anomalous-provider/enigma-studio-provider"
export ENIGMA_DIMENSION_FIXTURE="$temporary/dimension"
export ENIGMA_TEST_TARGETS="$routes"
python3 -I -m unittest discover -s "$enigma_project_root/tests" -p anomalous_backup.py -v
python3 -I -m unittest discover -s "$enigma_project_root/tests" -p test_anomalous.py -v
