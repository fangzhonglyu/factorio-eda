"""Studio exports remain portable, including with no installation of Factorio."""

import base64
import json
import zlib

import pytest

from factorio_eda.nauvis.belts.audit import check_export
from factorio_eda.nauvis.blueprint import _entity, _meter
from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog


def compile_design(tech, *, blank=False, verify=False, engine=None):
    terrain = dict(
        seed=1, radius=128, peaceful=True, blank=blank, resources={}, water=[], cliffs=[], nests=[]
    )
    order = dict(
        stage="map",
        until="refinement",
        name="Gears",
        settings=dict(
            map=dict(terrain=terrain),
            planning=dict(targets={"iron-gear-wheel": 120}, inputs={"iron-plate": None}),
            placement=dict(iterations=2000),
            refinement=dict(generation=True),
        ),
    )
    products = catalog(tech)
    parent = staged.create(order, products)
    staged.run(staged.directory(parent), None)
    assert staged.status(parent)["state"] == "complete"
    key = staged.create(
        dict(parent=parent, stage="export", settings=dict(export=dict(verify=verify))), products
    )
    folder = staged.directory(key)
    staged.run(folder, engine)
    state = staged.status(key)
    assert state["state"] == "complete", state.get("message")
    assert (folder / "blueprint.txt").is_file() and not list(folder.glob("*.zip"))
    result = state["results"]["export"]
    assert result["blueprint"] and result["native"] and not result["save"]
    return folder, result


@pytest.mark.parametrize("blank", [True, False])
def test_export_without_engine(tmp_path, monkeypatch, libraries, blank):
    tech = libraries["space-age"]
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    for name in ("generate", "survey", "build", "replay"):
        monkeypatch.setattr(staged, name, lambda *a, **kw: pytest.fail("unexpected engine call"))
    folder, result = compile_design(tech, blank=blank)
    assert "verification" not in result and "verificationError" not in result
    record = staged.stage_data(folder, "refinement", True)[0]
    text = (folder / "blueprint.txt").read_text()
    assert text.startswith("0")
    bp = json.loads(zlib.decompress(base64.b64decode(text[1:])))["blueprint"]
    assert bp["label"] == "Gears" and bp["icons"][0]["signal"]["name"] == "iron-gear-wheel"
    assert check_export(dict(record, robots=0), text) == result["entities"]
    assert [e["entity_number"] for e in bp["entities"]] == list(range(1, result["entities"] + 1))
    assert any(e.get("recipe") == "iron-gear-wheel" for e in bp["entities"])
    assert bp["wires"] == [[a, 5, b, 5] for a, b in record["wires"]]
    doc = json.loads(staged.download(folder.name, "export", tech))
    assert set(doc["artifacts"]) == {"blueprint.txt"}
    # Legacy checkpoints remain readable without republishing or copying a world.
    doc["results"]["export"]["save"] = True
    doc["artifacts"]["factory.zip"] = base64.b64encode(b"old world").decode()
    imported = staged.directory(staged.upload(doc, tech, catalog(tech)))
    assert not staged.stage_data(imported, "export")["save"]
    assert not (imported / "factory.zip").exists()
    assert (imported / "blueprint.txt").read_text() == text
    (folder / "factory.zip").write_bytes(b"old world")
    staged.save(staged.data_path(folder, "export"), dict(result, save=True))
    copied = staged.directory(staged.save_as(folder.name, "Fork"))
    assert not staged.stage_data(copied, "export")["save"]
    assert not (copied / "factory.zip").exists()
    assert (copied / "blueprint.txt").read_text() == text
    assert (folder / "factory.zip").read_bytes() == b"old world"
    assert staged.stage_data(folder, "export")["save"]
    assert set(json.loads(staged.download(folder.name, "export", tech))["artifacts"]) == {
        "blueprint.txt"
    }


@pytest.mark.parametrize("failure", [True, False])
def test_opt_in_test_is_disposable_even_on_failure(tmp_path, monkeypatch, libraries, failure):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path / "designs")
    monkeypatch.setattr(staged, "ROOT", tmp_path)
    temporary = []

    def generate(seed, path, engine, radius):
        temporary.append(path)
        (path / "terrain.zip").write_bytes(b"survey")
        return dict(seed=seed, radius=radius, resources={}, water=[], cliffs=[], nests=[])

    def build(path, *, engine, factory, test_inputs):
        assert test_inputs and temporary == [path]
        (path / "Nauvis-Science.zip").write_bytes(b"test")
        staged.save(path / "plan.json", {})
        if failure:
            raise RuntimeError("Test fixture failed")

    monkeypatch.setattr(staged, "generate", generate)
    monkeypatch.setattr(staged, "build", build)
    monkeypatch.setattr(staged, "replay", lambda *_: [dict(second=720)])
    report = dict(outputs=[dict(name="iron-gear-wheel")], passed=True)
    monkeypatch.setattr(staged, "summary", lambda *_: report)
    _, result = compile_design(libraries["space-age"], verify=True, engine=tmp_path)
    assert len(temporary) == 1 and not temporary[0].exists()
    if failure:
        assert result["verificationError"] == "Test fixture failed"
    else:
        assert result["verification"]["passed"]
        assert result["verification"]["inputs"] == {"iron-plate": 240}


def test_module_slots_and_belt_meter(libraries):
    tech = libraries["space-age"]
    for name, inventory in (("beacon", 1), ("electric-mining-drill", 2), ("electric-furnace", 4)):
        e = dict(name=name, x=1, y=2, direction=0, speeds={"speed-module": 1, "speed-module-2": 1})
        entry = _entity(tech, 1, e)
        assert [it["items"]["in_inventory"] for it in entry["items"]] == [
            [dict(inventory=inventory, stack=i)] for i in range(2)
        ]
    belt = dict(entity_number=1)
    positions = {(i + 0.5, 0): dict(entity_number=i + 2) for i in range(3)}
    wires = []
    _meter(dict(counter=[0, 0], item="iron-plate", quota=120), belt, positions, wires)
    assert belt["control_behavior"]["circuit_enabled"]
    assert [3, 4, 3, 2] in wires and [3, 4, 1, 2] in wires and len(wires) == 6
    for entry, operation, value in zip(positions.values(), ["*", "-"], [3600, 120], strict=False):
        arithmetic = entry["control_behavior"]["arithmetic_conditions"]
        assert (arithmetic["operation"], arithmetic["second_constant"]) == (operation, value)
    condition = positions[2.5, 0]["control_behavior"]["decider_conditions"]["conditions"][0]
    assert condition["constant"] == -120 * 240 - 10800
    _meter(
        dict(counter=[0, 0], item="iron-gear-wheel", quota=1, quota_scale=2), belt, positions, []
    )
    mul = positions[0.5, 0]["control_behavior"]["arithmetic_conditions"]
    condition = positions[2.5, 0]["control_behavior"]["decider_conditions"]["conditions"][0]
    assert mul["second_constant"] == 7200
    assert condition["constant"] == -240 - 21600
