#!/bin/sh
set -eu
project_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$project_root"
export VIRTUAL_ENV="$project_root/.venv"
export PATH="$VIRTUAL_ENV/bin:$PATH"
export UV_CACHE_DIR="${UV_CACHE_DIR:-${TMPDIR:-/tmp}/market-genesis-uv-cache}"
export MPLCONFIGDIR="$project_root/.mplconfig"
exec "$@"
