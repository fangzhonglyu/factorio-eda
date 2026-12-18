"""Exercise the actual Studio compile and native blueprint path without a game process."""

import base64
import json
import zlib

import pytest

from factorio_eda.blueprint import encode, version_number
from factorio_eda.nauvis.belts.audit import check_export
from factorio_eda.vulcanus.layout import compile_factory
from factorio_eda.vulcanus.plan import catalog


def unpack(result):
    data = zlib.decompress(base64.b64decode(result["blueprint"][1:], validate=True))
    return json.loads(data)["blueprint"]


def test_build_every_product(libraries):
    tech = libraries["space-age"]
    for name in catalog(tech):
        result = compile_factory(tech, {name: 1})
        bp = unpack(result)
        assert bp["version"] == version_number(tech.version)
        assert len(bp["entities"]) == sum(result["bill"].values())
        assert result["bill"].get("cargo-landing-pad", 0) == bool(result["imports"])
        assert {p["name"] for p in result["ports"] if p["kind"] == "input"} == result[
            "local"
        ].keys() & tech.fluids.keys()
        assert {p["name"] for p in result["supplies"]} == result["local"].keys() & tech.items.keys()
        assert {p["name"] for p in result["ports"] if p["kind"] == "output"} == {
            name
        } & tech.fluids.keys()
        assert result["transport"] == "belts"
        assert check_export(dict(robots=0, entities=result["entities"]), result["blueprint"])
        bounds = result["bounds"]
        west = bounds["x"] + 0.5
        east = west + bounds["width"] - 1
        assert all(port["x"] == west for port in result["ports"])
        positions = {(e["x"], e["y"]): e for e in result["entities"]}
        for e in result["entities"]:
            if e["name"] == "cargo-landing-pad":
                assert e["x"] % 2 == 0 and e["y"] % 2 == 0
        for port in result["supplies"] + result["outputs"]:
            assert port["x"] == east
            endpoint = positions[port["x"], port["y"]]
            assert endpoint["name"] == "turbo-transport-belt"
            assert endpoint["item"] == port["name"]
        for a, _, b, _ in bp["wires"]:
            x, y = (bp["entities"][i - 1]["position"] for i in (a, b))
            assert (x["x"] - y["x"]) ** 2 + (x["y"] - y["y"]) ** 2 <= 18**2


def test_shipments_and_material_controls(libraries):
    tech = libraries["space-age"]
    p = compile_factory(
        tech, {"metallurgic-science-pack": 60}, ["tungsten-carbide", "tungsten-plate"]
    )
    assert p["imports"] == {"tungsten-carbide": 120, "tungsten-plate": 80}
    assert p["bill"]["cargo-landing-pad"] == 1
    assert p["local"].keys() == {"lava", "calcite"}
    bp = unpack(p)
    unloaded = {
        item["name"] for e in bp["entities"] if e.get("use_filters") for item in e["filters"]
    }
    assert unloaded == p["imports"].keys()
    assert [e["recipe"] for e in bp["entities"] if "recipe" in e].count(
        "metallurgic-science-pack"
    ) == 2


def test_robot_network_requires_an_explicit_choice(libraries):
    tech = libraries["space-age"]
    with pytest.raises(ValueError, match="belts or robots"):
        compile_factory(tech, {"foundry": 1}, transport="auto")
    p = compile_factory(tech, {"foundry": 1}, transport="robots")
    assert p["bill"]["roboport"] and p["bill"]["requester-chest"]
    bp = unpack(p)
    assert any(e.get("control_behavior") for e in bp["entities"] if e["name"] == "bulk-inserter")
    assert any(wire[1] == 1 for wire in bp["wires"])


def test_compact_science_uses_shared_headers_and_belt_rows(libraries):
    tech = libraries["space-age"]
    p = compile_factory(tech, {"metallurgic-science-pack": 60})
    assert p["bounds"]["width"] * p["bounds"]["height"] <= 1200
    assert p["power"]["poles"] == p["bill"]["medium-electric-pole"]
    assert {port["name"] for port in p["outputs"]} == {"stone", "metallurgic-science-pack"}
    lines = {e["item"] for e in p["entities"] if e["name"] == "turbo-transport-belt"}
    assert lines == {
        "carbon",
        "coal",
        "tungsten-ore",
        "tungsten-carbide",
        "tungsten-plate",
        "calcite",
        "metallurgic-science-pack",
        "stone",
    }
    assert p["bill"]["turbo-underground-belt"] % 2 == 0
    assert p["bill"]["turbo-underground-belt"] > 0
    assert not p["imports"]


def test_buffer_limits_are_single_consumer_and_survive_export(libraries):
    result = compile_factory(libraries["space-age"], {"foundry": 1})
    entities = result["entities"]
    controlled = {
        entities[a - 1]["item"]: entities[b - 1]
        for a, src, b, dst in result["wires"]
        if src == dst == 1
    }
    assert "steel-plate" not in controlled  # Both the final foundry and refined concrete need it.
    assert controlled["iron-stick"]["control_behavior"]["circuit_contents_read_mode"] == 2
    bp = unpack(result)
    altered = next(e for e in bp["entities"] if "control_behavior" in e)
    del altered["control_behavior"]
    with pytest.raises(ValueError, match="circuit control"):
        check_export(dict(robots=0, entities=entities), encode(dict(blueprint=bp)))


def test_mac_defaults_to_native_install_over_old_linux_launcher(tmp_path, monkeypatch):
    from factorio_eda.technology import engine

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(engine.sys, "platform", "darwin")
    monkeypatch.setattr(engine.Path, "home", classmethod(lambda cls: tmp_path))
    (tmp_path / ".tools/factorio/bin/x64").mkdir(parents=True)
    (tmp_path / ".tools/factorio/bin/x64/factorio").touch()
    root = tmp_path / "Library/Application Support/Steam/steamapps/common/Factorio/factorio.app"
    exe = root / "Contents/MacOS/factorio"
    exe.parent.mkdir(parents=True)
    exe.touch()
    data = root / "Contents/data"
    for mod in engine.PROFILES["space-age"]:
        (data / mod).mkdir(parents=True)
        (data / mod / "info.json").write_text('{"version":"2.1.25"}')
    assert engine.engine_paths(engine.DEFAULT_ENGINE) == (exe, data)
    assert engine.available(engine.DEFAULT_ENGINE)
    with engine.isolated(engine.DEFAULT_ENGINE, "space-age") as game:
        assert game.command[0] == exe
        assert game.version == "2.1.25"
        mods = json.loads((game.path / "mods/mod-list.json").read_text())["mods"]
        assert dict((m["name"], m["enabled"]) for m in mods)["recycler"]
