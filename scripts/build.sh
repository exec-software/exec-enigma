#!/usr/bin/env bash
set -euo pipefail

script_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$script_directory/sdk.sh"
enigma_setup_sdk

for project in nil.project.nildata storage/nil.project.nildata host/nil.project.nildata; do
    "$enigma_sdk_directory/nilbuild" build --project "$enigma_project_root/$project" \
        --sdk "$enigma_sdk_directory" --target all
done
