import base64
import json
import re
import subprocess
import sys
import zlib
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from benchmarks.checkpoints import circuit_cases, smelter
from factorio_eda.blueprint import blueprint, encode, version_number
from factorio_eda.database import Design, PassInfo
from factorio_eda.verification import _measure, simulate
from factorio_eda.visualization import bundle, render, scene


def unpack(string):
    assert string.startswith("0")
    return json.loads(zlib.decompress(base64.b64decode(string[1:], validate=True)))["blueprint"]


@pytest.mark.parametrize(
    "version, expected", [("2.0.77", 0x00020000004D0000), ("2.1.25", 0x0002000100190000)]
)
def test_blueprint_release_versions(version, expected):
    assert version_number(version) == expected


def test_smelter_blueprint(libraries):
    tech = libraries["base"]
    d = smelter(tech)
    data = blueprint(d.validate(tech), tech)
    bp = unpack(encode(data))
    assert bp["version"] == version_number(tech.version)
    assert [e["entity_number"] for e in bp["entities"]] == list(range(1, 10))
    poles = {e["entity_number"] for e in bp["entities"] if e["name"] == "medium-electric-pole"}
    a, src, b, dst = bp["wires"][0]
    assert src == dst == 5 and {a, b} == poles
    ends = [e for e in bp["entities"] if e["name"] == "underground-belt"]
    assert {e["type"] for e in ends} == {"input", "output"}
    assert all(e["direction"] == 4 for e in ends)
    assert next(e for e in bp["entities"] if e["name"] == "fast-inserter")["direction"] == 12
    assert all("recipe" not in e for e in bp["entities"])
    shuffled = replace(d, layout=replace(d.layout, placements=d.layout.placements[::-1]))
    assert encode(blueprint(shuffled.validate(tech), tech)) == encode(data)


def test_unrouted_requires_explicit_export(libraries):
    tech = libraries["base"]
    local = dict(circuit_cases(tech))["local"]
    analysis = local.validate(tech)
    with pytest.raises(ValueError, match="unrouted"):
        blueprint(analysis, tech)
    data = unpack(encode(blueprint(analysis, tech, layout_only=True)))
    assert "placement only" in data["label"]
    assemblers = [e for e in data["entities"] if "recipe" in e]
    assert len(assemblers) == 6
    assert any(
        e["recipe"] == "electronic-circuit"
        and e["position"] == {"x": 62.5, "y": 55.5}
        and e["direction"] == 8
        for e in assemblers
    )
    with pytest.raises(ValueError, match="placed layout"):
        blueprint(Design.start(local.problem, tech).validate(tech), tech, layout_only=True)
    with pytest.raises(ValueError):
        version_number("1.1.110")


def test_projected_hierarchy_and_flow(libraries):
    t = libraries["base"]
    local = dict(circuit_cases(t))["local"]
    view = scene(local.validate(t), t, "case")
    north = next(g for g in view["groups"] if g["id"] == "north-cell")
    assert north["members"] == ["cable-0", "cable-1", "circuit-north"]
    assert len(view["entities"]) == 34
    assert len(view["transfers"]) == 46
    assert view["paths"] == []
    links = view["flow"]["links"]
    cable = next(e for e in links if e["material"]["name"] == "copper-cable")
    assert cable["per_minute"] == "540"
    assert {e["destination"] for e in links if e["material"]["name"] == "electronic-circuit"} == {
        "north",
        "south",
    }
    assert any(e.get("patch") == "iron-ore@8,6" for e in view["entities"])


def test_offline_projection_all_stages(libraries, tmp_path):
    t = libraries["base"]
    d = smelter(t)
    initial = Design.start(d.problem, t)
    prod = initial.with_stage(d.production, PassInfo("balance", "1"))
    mapped = prod.with_stage(d.implementation, PassInfo("fixture", "1"))
    paths = []
    for design in initial, prod, mapped, d:
        f = tmp_path / (design.stage + ".json")
        design.write(f, t)
        paths.append(f)
    out = tmp_path / "offline.html"
    assert render(t, paths, out) == []
    html = out.read_text()
    assert "<script src=" not in html
    data = json.loads(
        re.search(r'<script id="scenes" type="application/json">(.*?)</script>', html, re.S)[1]
    )
    assert [s["summary"]["stage"] for s in data] == [
        "problem",
        "production",
        "implementation",
        "routing",
    ]
    assert "flow" not in data[0]
    assert any(n["kind"] == "pool" for n in data[1]["flow"]["nodes"])
    assert "blueprint" not in data[2] and not data[2]["entities"]
    assert data[3]["paths"][1]["via"] == ["hand", "first", "in", "out", "last"]
    assert data[3]["wires"] == [{"a": "p1", "b": "p2"}]
    assert unpack(data[3]["blueprint"]) == blueprint(d.validate(t), t)["blueprint"]


def test_html_escapes_untrusted_identifiers():
    hostile = "</script><script>window.unwanted=true</script>"
    html = bundle([{"name": hostile}])
    assert hostile not in html
    assert (
        json.loads(
            re.search(r'<script id="scenes" type="application/json">(.*?)</script>', html, re.S)[1]
        )[0]["name"]
        == hostile
    )


def test_counts_are_checked_per_terminal_and_per_window():
    limits = [("north", Fraction(30)), ("south", Fraction(30))]
    rows = _measure([[60, 0], [60, 0]], limits, 3600, 2)
    assert [r["passed"] for r in rows] == [True, False]
    assert not _measure([[29], [31]], limits[:1], 3600, 2)[0]["passed"]
    assert _measure([[1], [2]], [("t", Fraction(3, 2))], 3600, 2)[0]["passed"]
    assert not _measure([[1], [1]], [("t", Fraction(3, 2))], 3600, 2)[0]["passed"]
    assert not _measure([[31]], limits[:1], 3600, 1, ceiling=True)[0]["passed"]
    with pytest.raises(RuntimeError, match="Incomplete"):
        _measure([[30]], limits, 3600, 1)


def test_simulator_rejects_invalid_inputs_before_launch(libraries, tmp_path):
    tech = libraries["base"]
    d = smelter(tech)
    with pytest.raises(ValueError, match="positive window"):
        simulate(d.validate(tech), tech, tmp_path, window=0)
    with pytest.raises(ValueError, match="unrouted"):
        simulate(dict(circuit_cases(tech))["shared"].validate(tech), tech, tmp_path)


def test_blueprint_cli(libraries, tmp_path):
    t = libraries["base"]
    d = smelter(t)
    checkpoint = tmp_path / "smelter.json"
    d.write(checkpoint, t)
    library = Path("build/technology/base/library.json")
    command = [sys.executable, "-m", "factorio_eda", "blueprint", str(library), str(checkpoint)]
    result = subprocess.run(command, capture_output=True, check=True, text=True)
    assert unpack(result.stdout.strip()) == blueprint(d.validate(t), t)["blueprint"]
    before = checkpoint.read_bytes()
    error = subprocess.run([*command, "--output", str(checkpoint)], capture_output=True, text=True)
    assert error.returncode == 2 and checkpoint.read_bytes() == before
