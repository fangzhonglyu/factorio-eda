#!/usr/bin/env python3
"""Bundle the working tree and private design data, without the host toolchain."""

import argparse
import os
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = (
    ".gitignore README.md MACOS.md Makefile start-macos.command environment.yml "
    "requirements.lock conda-linux-64.lock pyproject.toml tools docs benchmarks examples "
    "tests factorio_eda"
).split()
WORKSPACE = (
    "designs runs checkpoints map-survey technology nauvis-resource nauvis-materials "
    "nauvis-belts nauvis-dense structures blocks science factory transport tracks "
    "periodic composition multi-science studio-previews"
).split()
SKIP = {
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".DS_Store",
    "pause",
    ".git",
    ".aws",
    ".codex",
    ".agents",
    ".env",
    ".venv",
}


def files(root):
    if root.is_symlink() or root.name in SKIP:
        return
    if root.is_dir():
        for entry in sorted(root.iterdir()):
            yield from files(entry)
    elif root.is_file() and root.suffix not in (".pyc", ".log", ".part", ".so", ".o"):
        yield root


def package(experiments=False):
    os.chdir(ROOT)
    name = "experiments" if experiments else "macOS-arm64"
    output = Path(f"build/migration/Factorio-EDA-{name}.tar.gz")
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(".part")
    roots = [Path(p) for p in SOURCE] + [Path("build") / name for name in WORKSPACE]
    roots.extend(p for p in Path("build").glob("*.html"))
    roots.append(Path(".tools/demo-art/factorio/data/base/graphics/icons"))
    if experiments:
        # Keep older optimization studies separate from the working studio.
        roots = [
            p
            for p in Path("build").iterdir()
            if p.name not in {*WORKSPACE, "tools", "migration"}
            and p.suffix != ".html"
            and not p.name.startswith(".")
        ]
    with tarfile.open(tmp, "w:gz", compresslevel=2, dereference=False) as archive:
        for root in roots:
            for path in files(root):
                # Include only regular files. tarfile preserves hard-linked stage snapshots.
                archive.add(path, arcname=Path("factorio-eda") / path, recursive=False)
    tmp.replace(output)
    print(f"{output} ({output.stat().st_size / 2**20:.1f} MiB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--experiments", action="store_true", help="Package remaining build results separately"
    )
    package(parser.parse_args().experiments)
