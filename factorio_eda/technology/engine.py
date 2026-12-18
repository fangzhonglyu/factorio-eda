"""Run headless Factorio with private config, mod, save and output directories."""

import json
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

PROFILES = {
    "base": ("base",),
    "space-age": ("base", "elevated-rails", "recycler", "quality", "space-age"),
}
DEFAULT_ENGINE = Path(".tools/factorio")


@dataclass(frozen=True)
class Engine:
    path: Path
    version: str
    command: tuple

    def run(self, *args: str) -> str:
        run = subprocess.run(
            [*self.command, *args],
            cwd=self.path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=900 if args[0] == "--benchmark" else 180,
        )
        if run.returncode:
            raise RuntimeError(f"Factorio {args[0]} failed.\n{run.stdout[-2400:]}")
        return run.stdout


def engine_paths(root: Path) -> tuple[Path, Path]:
    """Resolve a headless installation or a read-only macOS app bundle."""
    root = root.expanduser().resolve()
    # A workspace may still contain a Linux launcher from an older checkout.
    # Prefer the installed Mac game, unless the caller supplied a different root.
    if sys.platform == "darwin" and root == DEFAULT_ENGINE.resolve():
        steam = Path.home() / "Library/Application Support/Steam/steamapps/common/Factorio"
        for parent in (steam, Path("/Applications"), Path.home() / "Applications"):
            for name in ("factorio.app", "Factorio.app"):
                if (parent / name).is_dir():
                    binary, data = engine_paths(parent / name)
                    if binary.is_file() and (data / "base/info.json").is_file():
                        return binary, data
    if root.is_file():
        binary = root
        root = root.parent.parent
        if root.name == "bin":
            root = root.parent
    elif root.suffix.lower() == ".app" or root.name == "Contents":
        if root.name != "Contents":
            root /= "Contents"
        binary = root / "MacOS/factorio"
        if not binary.is_file() and (root / "MacOS/Factorio").is_file():
            binary = root / "MacOS/Factorio"
    else:
        binary = root / "bin/x64/factorio"
    data = root / "data"
    if not data.is_dir() and (root / "Resources/data").is_dir():
        data = root / "Resources/data"
    return binary, data


def available(root: Path, profile="space-age"):
    binary, data = engine_paths(root)
    return binary.is_file() and all(
        (data / mod / "info.json").is_file() for mod in PROFILES[profile]
    )


@contextmanager
def isolated(root: Path, profile: str, *, extra_mod: str | None = None):
    binary, data = engine_paths(root)
    if not binary.is_file():
        raise ValueError(
            f"Missing {binary}. Set ENGINE to your Factorio app or headless directory."
        )
    for mod in PROFILES[profile]:
        if not (data / mod / "info.json").is_file():
            raise ValueError(f"Engine has no {mod} mod at {data}.")
    version = json.loads((data / "base/info.json").read_text())["version"]
    runtime = data.parent / "runtime"
    loader = runtime / "ld-linux-x86-64.so.2"
    command = [loader, "--library-path", runtime, binary] if loader.exists() else [binary]
    with TemporaryDirectory(prefix="factorio-eda-") as work:
        path = Path(work)
        config = path / "config.ini"
        config.write_text(f"[path]\nread-data={data}\nwrite-data={path}\n")
        mods = path / "mods"
        mods.mkdir()
        entries = [
            {"name": name, "enabled": name in PROFILES[profile]} for name in PROFILES["space-age"]
        ]
        if extra_mod:
            entries.append({"name": extra_mod, "enabled": True})
        (mods / "mod-list.json").write_text(json.dumps({"mods": entries}))
        yield Engine(path, version, (*command, "-c", config, "--mod-directory", mods))


def dump(root: Path, profile: str) -> tuple[str, bytes]:
    with isolated(root, profile) as engine:
        log = engine.run("--dump-data")
        output = engine.path / "script-output/data-raw-dump.json"
        if not output.is_file():
            raise RuntimeError(f"Factorio dump failed for {profile}.\n{log[-2000:]}")
        return engine.version, output.read_bytes()
