#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

version=$(uv version --short)
release="ptool-$version"
destination="stage/$release"

if [[ -e "$destination" || -L "$destination" ]]; then
    printf 'Staging directory already exists: %s\n' "$destination" >&2
    exit 1
fi

mkdir -p stage
temporary=$(mktemp -d stage/.ptool-build.XXXXXX)
trap 'rm -rf -- "$temporary"' EXIT
mkdir -- "$temporary/$release"

tar --exclude=__pycache__ --exclude='*.py[co]' -cf - \
    pyproject.toml uv.lock .python-version README.md src config \
    | tar -xf - -C "$temporary/$release"

mv -- "$temporary/$release" stage/
printf 'Staged %s\n' "$destination"
