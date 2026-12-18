"""Index local stock art by prototype name without copying or embedding PNGs."""

import json
import re
from pathlib import Path

from ..technology.engine import DEFAULT_ENGINE, PROFILES, engine_paths
from ..technology.library import Technology

_ICON_FOLDERS = (
    "icons",
    "icons/fluid",
    "icons/fluid/barreling",
    "icons/parameter",
    "icons/signal",
    "icons/shortcut-toolbar/mip",
    "icons/mip",
)
_VALVES = ("one-way-valve", "overflow-valve", "top-up-valve")
_ALIASES = {
    "barrel": "empty-barrel",
    "heat-exchanger": "heat-boiler",
    "raw-fish": "fish",
    "space-platform": "space-platform-surface",
    "stone-wall": "wall",
}
_RECIPE_ALIASES = {
    "molten-copper": "copper-ore-melting",
    "molten-iron": "iron-ore-melting",
    "pentapod-egg": "pentapod-egg-3",
}


def data_roots(engine):
    home = Path.home()
    steam = home / "Library/Application Support/Steam/steamapps/common/Factorio"
    candidates = (
        Path(engine) if engine else DEFAULT_ENGINE,
        home / "Applications/Factorio.app",
        Path("/Applications/Factorio.app"),
        steam / "factorio.app",
        DEFAULT_ENGINE,
        Path(".tools/demo-art/factorio"),
    )
    return dict.fromkeys(engine_paths(root)[1].resolve() for root in candidates)


def _stock(profile, engine):
    # Only index these stock directories. Prototype references are lookup keys,
    # never filesystem paths. Reject symlinks to files or entire subdirectories.
    mods = (*PROFILES[profile], "core")
    paths, stems = {}, {}
    for root in data_roots(engine):
        for mod in mods:
            graphics = root / mod / "graphics"
            if not graphics.is_dir():
                continue
            folders = {sub: "*.png" for sub in _ICON_FOLDERS}
            if mod == "base":
                # These three prototypes use entity art for their icons.
                folders.update({f"entity/{key}": f"{key}-east.png" for key in _VALVES})
            for sub, pattern in folders.items():
                folder = graphics / sub
                if not folder.is_dir() or folder.resolve() != folder:
                    continue
                for png in folder.glob(pattern):
                    if png.is_symlink() or not png.is_file():
                        continue
                    paths.setdefault(f"__{mod}__/graphics/{sub}/{png.name}", png)
                    stems.setdefault(png.stem, png)
    return paths, stems


def _prototype_icons(profile):
    # Technology is a compact projection and normally omits the icon fields.
    try:
        dump = Path("build/technology") / profile / "prototypes.json"
        raw = json.loads(dump.read_bytes())
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def icons(tech: Technology, engine: Path) -> dict[str, Path]:
    """Return only available icons, keeping recipe and material keys distinct."""
    if tech.profile not in PROFILES:
        return {}
    paths, stems = _stock(tech.profile, engine)
    if not paths:
        return {}
    raw = _prototype_icons(tech.profile)
    result = {}

    def lookup(kind, name):
        tables = raw.get(kind)
        row = tables.get(name) if isinstance(tables, dict) else None
        if not isinstance(row, dict):
            return None
        ref = row.get("icon")
        layers = row.get("icons")
        if not ref and isinstance(layers, list) and layers and isinstance(layers[0], dict):
            # Stock composites use their base layer before tints and masks.
            ref = layers[0].get("icon")
        return paths.get(ref) if isinstance(ref, str) else None

    for kind, table in (
        ("item", tech.items),
        ("fluid", tech.fluids),
        ("entity", tech.entities),
        ("resource", tech.resources),
        ("planet", tech.surfaces),
        ("quality", tech.qualities),
    ):
        for name, record in table.items():
            if name in result or not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
                continue
            icon = lookup(record.get("type", kind), name)
            if kind == "planet" and not icon:
                icon = lookup("surface", name)
            alias = "quality-" + name if kind == "quality" else _ALIASES.get(name)
            if path := icon or stems.get(name) or stems.get(alias):
                result[name] = path

    for name, recipe in tech.recipes.items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", name):
            continue
        # The central layer identifies the material in composite recycling icons.
        path = result.get(name.removesuffix("-recycling")) if name.endswith("-recycling") else None
        products = recipe.get("results", [])
        product = recipe.get("main_product") or (
            products[0]["name"] if len(products) == 1 else None
        )
        path = path or lookup("recipe", name) or stems.get(_RECIPE_ALIASES.get(name, name))
        if path := path or result.get(product):
            result[f"recipe/{name}"] = path
    return result
