#!/usr/bin/env bash
# Run the black-box session contract and cross-host recovery checks.
set -euo pipefail

script_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$script_directory/sdk.sh"
enigma_setup_sdk

run_python_recovery_tests=1
if [[ "${1:-}" == "--skip-python-recovery-tests" ]]; then
    run_python_recovery_tests=0
    shift
fi

target="all"
if [[ $# -eq 2 && "$1" == "--target" ]]; then
    target="$2"
elif [[ $# -ne 0 ]]; then
    printf 'Usage: ./scripts/test-matrix-host.sh [--skip-python-recovery-tests] [--target vm|native|all]\n' >&2
    exit 2
fi
case "$target" in
    all) routes=(vm native) ;;
    vm|native) routes=("$target") ;;
    *) printf 'Target must be vm, native, or all.\n' >&2; exit 2 ;;
esac

"$enigma_sdk_directory/nilbuild" check \
    --project "$enigma_project_root/host/nil.project.nildata" --sdk "$enigma_sdk_directory"
"$enigma_sdk_directory/nilbuild" build \
    --project "$enigma_project_root/host/nil.project.nildata" --sdk "$enigma_sdk_directory" \
    --target "$target"
# Candidate validation and payload identity are Matrix logic now, so they are
# tested in Matrix beside the implementation rather than from a Python seam.
"$enigma_sdk_directory/nilbuild" test \
    --project "$enigma_project_root/host/nil.project.nildata" --sdk "$enigma_sdk_directory" \
    --target "$target" --filter enigma.host > /dev/null
printf 'PASS matrix host logic %s\n' "$target"

# The worker is still built, because the Python host spawns it and the
# comparison run below has to exercise the path that is still qualified.
"$script_directory/build-storage.sh" --target "$target"

run_suite() {
    local label="$1" filename="$2" route="$3" host_command
    shift 3
    printf -v host_command '%q ' "$@"
    ENIGMA_TEST_TARGETS="$route" ENIGMA_HOST_FAULT_TARGET="$route" \
        NIL_SDK="$enigma_sdk_directory" ENIGMA_HOST_COMMAND="$host_command" \
        python3 -I -m unittest discover -s "$enigma_project_root/tests" -p "$filename"
    printf 'PASS %s\n' "$label"
}

python_host=(python3 "$enigma_project_root/scripts/store.py")
for route in "${routes[@]}"; do
    if [[ "$route" == "vm" ]]; then
        matrix_host=("$enigma_sdk_directory/nilinterpreter" "$enigma_project_root/build/host/enigma-durable-host.nil")
    else
        matrix_host=("$enigma_project_root/build/host/enigma-durable-host")
    fi
    run_suite "session contract matrix-host $route" test_storage_recovery.py "$route" "${matrix_host[@]}"
    run_suite "storage faults matrix-host $route" test_host_faults.py "$route" "${matrix_host[@]}"
    if [[ "$run_python_recovery_tests" == 1 ]]; then
        run_suite "session contract python-host $route" test_storage_recovery.py "$route" "${python_host[@]}"
    fi
    run_suite "storage faults python-host $route" test_host_faults.py "$route" "${python_host[@]}"
done

interop_routes="$(IFS=,; printf '%s' "${routes[*]}")"
ENIGMA_TEST_MATRIX_INTEROP=1 ENIGMA_TEST_TARGETS="$interop_routes" NIL_SDK="$enigma_sdk_directory" \
    python3 -I -m unittest discover -s "$enigma_project_root/tests" -p 'test_matrix_host_interop.py' -v
