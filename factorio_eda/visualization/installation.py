"""Local Factorio discovery. Only the Studio private directory is writable here."""

import json
import os
import stat
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..technology.engine import DEFAULT_ENGINE, available, engine_paths
from . import maps

PREFERENCES = Path(".factorio-eda/installation.json")


def _engine(path):
    # Accept the game directory or .app bundle as well as its executable.
    root = Path(path).expanduser().resolve()
    if root.is_dir():
        for name in ("factorio.app", "Factorio.app"):
            if (root / name).is_dir():
                root = root / name
                break
    return root


def _detect():
    yield DEFAULT_ENGINE
    home = Path.home()
    for folder in (home / ".local/share/Steam", home / ".steam/steam"):
        yield folder / "steamapps/common/Factorio"
    yield Path("/opt/factorio")
    yield home / "factorio"


def configured(engine):
    if engine.resolve() != DEFAULT_ENGINE.resolve():
        return engine, None
    try:
        config = json.loads(PREFERENCES.read_text())
        path = _engine(config["engine"])
        if available(path):
            return path, Path(config["saves"]) if config["saves"] else None
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        pass
    return next((p for p in _detect() if available(p)), engine), None


def _save_dirs(engine, custom):
    if custom:
        yield custom
        return
    home = Path.home()
    if sys.platform == "darwin":
        yield home / "Library/Application Support/factorio/saves"
    elif os.getenv("APPDATA"):
        yield Path(os.environ["APPDATA"]) / "Factorio/saves"
    yield home / ".factorio/saves"
    _, data = engine_paths(engine)
    yield data.parent / "saves"


def _entries(engine, custom):
    visited = set()
    for path in _save_dirs(engine, custom):
        path = path.resolve()
        if path in visited or not path.is_dir():
            continue
        visited.add(path)
        yield path


def _saves(folders):
    for folder in folders:
        try:
            for file in folder.iterdir():
                if file.suffix.lower() != ".zip":
                    continue
                try:
                    info = file.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    key = sha256(os.fsencode(file)).hexdigest()
                    yield key, file, info
        except PermissionError:
            continue


def describe(engine, custom):
    binary, data = engine_paths(engine)
    ready = available(engine)
    root = next((p for p in binary.parents if p.suffix.lower() == ".app"), data.parent)
    folders = list(_entries(engine, custom))
    saves = [
        dict(id=key, name=p.name, size=s.st_size, time=s.st_mtime) for key, p, s in _saves(folders)
    ]
    return dict(
        engine=str(root) if ready else "",
        available=ready,
        version=json.loads((data / "base/info.json").read_text())["version"] if ready else None,
        savesPath=str(custom or ""),
        folders=[str(p) for p in folders],
        saves=sorted(saves, key=lambda item: item["time"], reverse=True),
        maxBytes=maps.MAX_UPLOAD,
    )


def choose(body, version):
    raw, directory = body.get("engine", ""), body.get("savesPath", "")
    if not isinstance(raw, str) or not isinstance(directory, str):
        raise ValueError("Enter a Factorio installation or saves directory")
    root = _engine(raw) if raw else next((p for p in _detect() if available(p)), DEFAULT_ENGINE)
    binary, data = engine_paths(root)
    if (
        not available(root)
        or binary.name.lower() not in ("factorio", "factorio.exe")
        or not os.access(binary, os.X_OK)
    ):
        raise ValueError("Choose the Factorio app or game folder with Space Age installed.")
    try:
        info = json.loads((data / "base/info.json").read_text())
        if info["name"] != "base" or info["version"] != version:
            raise ValueError(f"Select Factorio {version} to match the Studio technology library.")
    except (KeyError, OSError, json.JSONDecodeError) as exc:
        raise ValueError("Could not read Factorio's version.") from exc
    folder = Path(directory).expanduser().resolve() if directory else None
    if folder and (not folder.is_dir() or not os.access(folder, os.R_OK | os.X_OK)):
        raise ValueError("Choose a readable directory containing your Factorio saves.")
    PREFERENCES.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=PREFERENCES.parent, delete=False, mode="w") as output:
        json.dump(dict(engine=str(root.resolve()), saves=str(folder or "")), output)
    Path(output.name).replace(PREFERENCES)
    return root.resolve(), folder


def copy_save(engine, custom, save_id):
    if not available(engine):
        raise ValueError("Select a Factorio installation first.")
    for key, file, info in _saves(_entries(engine, custom)):
        if key != save_id:
            continue
        # Do not follow a file that was replaced with a symlink during selection.
        try:
            fd = os.open(
                file, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            )
            with os.fdopen(fd, "rb") as stream:
                current = os.fstat(fd)
                if not os.path.samestat(info, current) or not stat.S_ISREG(current.st_mode):
                    break
                return dict(id=maps.receive(stream, current.st_size), name=file.name)
        except OSError as exc:
            raise ValueError(
                "Unable to copy this save. Check read access and free disk space."
            ) from exc
    raise ValueError("This save has moved. Refresh the list and select a save.")
