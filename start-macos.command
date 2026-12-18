#!/bin/bash
# Launch from Finder or a native arm64 terminal, without changing the active Conda environment.
set -euo pipefail
cd "$(dirname "$0")"
if [[ $(uname -sm) != "Darwin arm64" ]]; then
    echo "Open a native Apple silicon terminal (disable Rosetta for Terminal)." >&2
    exit 1
fi
for prefix in "$HOME/miniforge3" "$HOME/miniconda3" /opt/homebrew /opt/miniconda3 /opt/anaconda3; do
    if ! command -v conda >/dev/null && [[ -x "$prefix/bin/conda" ]]; then
        export PATH="$prefix/bin:$PATH"
    fi
done
command -v conda >/dev/null || { echo "Install Miniforge for Apple silicon first. See MACOS.md."; exit 1; }
xcode-select -p >/dev/null || { echo "Run xcode-select --install and relaunch after installation."; exit 1; }
if ! conda env list | grep -Eq '^factorio-eda[[:space:]]'; then
    ./tools/create-env.sh
fi
export CXX="${CXX:-clang++}" PYTHONNOUSERSITE=1
export PORT="${PORT:-8765}"
echo "Open http://127.0.0.1:$PORT/ once the server starts. Press Control-C to stop."
exec conda run --no-capture-output --name factorio-eda python -m factorio_eda.visualization.server \
    --port "$PORT" --engine "${ENGINE:-.tools/factorio}"
