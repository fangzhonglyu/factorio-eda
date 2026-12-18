#!/usr/bin/env bash
# Local Linux headless install. Never modifies the user's Factorio mods or OS libraries.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $(uname -sm) != 'Linux x86_64' ]]; then
    echo 'The headless bootstrap supports Linux x86-64. Supply a prototype dump instead.' >&2
    exit 1
fi
version=2.0.77
dest=.tools/factorio
mkdir -p .tools
if [[ ! -e $dest ]]; then
    archive=${FACTORIO_ARCHIVE:-.tools/factorio-$version.tar.xz}
    if [[ ! -f $archive ]]; then
        curl --fail --location --show-error --retry 2 \
          "https://factorio.com/get-download/$version/headless/linux64" -o "$archive.part"
        mv "$archive.part" "$archive"
    fi
    staging=$(mktemp -d .tools/unpack.XXXXXXXX)
    tar -xJf "$archive" -C "$staging" --no-same-owner
    mv "$staging/factorio" "$dest"
    rmdir "$staging"
fi
exe=$dest/bin/x64/factorio
if ! "$exe" --version >/dev/null 2>&1; then
    # Older systems such as RHEL 8 lack the required glibc symbols. Only the
    # headless subprocess uses this private loader, never Conda or the shell.
    runtime=$dest/runtime
    package=libc6_2.36-9+deb12u14_amd64.deb
    deb=${LIBC_DEB:-.tools/$package}
    if [[ ! -x $runtime/ld-linux-x86-64.so.2 ]]; then
        if [[ ! -f $deb ]]; then
            curl --fail --location --show-error --retry 2 \
              "https://deb.debian.org/debian/pool/main/g/glibc/$package" -o "$deb.part"
            mv "$deb.part" "$deb"
        fi
        mkdir -p "$runtime"
        ar p "$deb" data.tar.xz | tar -xJf - --no-same-owner -C "$runtime" --strip-components=3 \
            ./lib/x86_64-linux-gnu/{ld-linux-x86-64.so.2,libc.so.6,libdl.so.2,libm.so.6,libpthread.so.0,libresolv.so.2,librt.so.1}
    fi
    "$runtime/ld-linux-x86-64.so.2" --library-path "$runtime" "$exe" --version
else
    "$exe" --version
fi
