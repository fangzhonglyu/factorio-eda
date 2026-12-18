#!/usr/bin/env bash
# Select a native interpreter and share the project's pinned Python dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# == 0 ]]; then
    target=(--name factorio-eda)
elif [[ $# == 2 && $1 == --prefix ]]; then
    target=("$@")
else
    echo "Usage: $0 [--prefix /absolute/path/to/new/environment]" >&2
    exit 2
fi
export PYTHONNOUSERSITE=1
# Never replace a named environment or an existing prefix.
if [[ ${target[0]} == --prefix ]]; then
    [[ ${target[1]} == /* && ! -e ${target[1]} ]] || {
        echo "Supply a fresh absolute prefix." >&2; exit 1;
    }
elif conda env list | grep -Eq '^factorio-eda[[:space:]]'; then
    echo "factorio-eda already exists. Run 'conda activate factorio-eda'." >&2
    exit 1
fi
requirements=(-r requirements.lock)
case "$(uname -sm)" in
    "Linux x86_64")
        conda create "${target[@]}" --no-default-packages --yes --file conda-linux-64.lock ;;
    "Darwin arm64")
        CONDA_SUBDIR=osx-arm64 conda create "${target[@]}" --no-default-packages --yes \
            --override-channels -c conda-forge python=3.11 pip
        requirements+=(packaging==26.4) ;;
    *)
        echo "Use a native Apple silicon terminal on macOS or Linux x86-64." >&2
        exit 1 ;;
esac
conda env config vars set "${target[@]}" PYTHONNOUSERSITE=1
conda run "${target[@]}" python -s -m pip install --only-binary=:all: "${requirements[@]}"
conda run "${target[@]}" python -s -m pip check
