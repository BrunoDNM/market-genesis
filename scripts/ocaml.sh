#!/bin/sh
set -eu
project_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_root/ocaml"
# The task-local installation takes precedence only when it exists.
local_tools="$project_root/../.ocaml-toolchain"
if [ -x "$local_tools/bin/opam" ] && [ -d "$local_tools/opam/migration" ]; then
    export OPAMROOT="$local_tools/opam"
    export PATH="$local_tools/bin:$PATH"
    exec "$local_tools/bin/opam" exec --switch=migration -- "$@"
fi
exec opam exec -- "$@"
