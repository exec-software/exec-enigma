#!/usr/bin/env bash
set -euo pipefail

script_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
"$script_directory/test.sh"
exec "$script_directory/test-matrix-host.sh" --skip-python-recovery-tests
