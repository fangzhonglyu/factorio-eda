import json
import subprocess
import sys

import pytest

from factorio_eda.technology.library import Technology


def test_defaults_alternatives_and_round_trip(sample, tmp_path):
    sample["recipe"]["alternate"] = {
        "type": "recipe",
        "name": "alternate",
        "ingredients": {},
        "results": [{"type": "item", "name": "sheet", "amount": 1, "probability": 0.5}],
        "surface_conditions": [{"property": "pressure", "min": 1100}],
    }
    tech = Technology.from_dump(sample, "base", "test")
    assert tech.recipes["sheet"]["energy_required"] == 0.5
    assert tech.items["sheet"]["type"] == "tool"
    assert tech.producers("sheet") == ["alternate", "sheet"]
    assert tech.machines_for("alternate") == ["mill"]
    assert tech.machines_for("alternate", "nauvis") == []
    assert tech.recipes["alternate"]["ingredients"] == []
    assert tech.coverage()["raw_recipes"] == 4
    assert tech.drills_for("ore") == ["drill"]
    tech.write(tmp_path / "library.json")
    other = Technology.load(tmp_path / "library.json")
    assert other == tech
    other.write(tmp_path / "other.json")
    assert (tmp_path / "other.json").read_bytes() == (tmp_path / "library.json").read_bytes()


@pytest.mark.parametrize(
    "field, value",
    [
        ("amount", -1),
        ("amount", float("nan")),
        ("name", "unknown"),
        ("type", "fluid"),
        ("probability", 1.2),
    ],
)
def test_reject_bad_flow(sample, field, value):
    sample["recipe"]["sheet"]["results"][0][field] = value
    with pytest.raises(ValueError, match="sheet"):
        Technology.from_dump(sample, "base", "test")


def test_missing_product_is_not_a_placeholder(sample):
    sample["recipe"]["sheet"]["results"] = {}
    with pytest.raises(ValueError, match="nonempty"):
        Technology.from_dump(sample, "base", "test")


def test_profile_mismatch(sample):
    with pytest.raises(ValueError, match="profile"):
        Technology.from_dump(sample, "space-age", "test")


def test_offline_extraction(sample, tmp_path):
    source = tmp_path / "sample.json"
    source.write_text(json.dumps(sample))
    command = [
        sys.executable,
        "-m",
        "factorio_eda",
        "extract",
        "--dump",
        str(source),
        "--profile",
        "base",
        "--version",
        "test",
        "--output",
        str(tmp_path),
    ]
    subprocess.run(command, check=True)
    assert Technology.load(tmp_path / "base/library.json").version == "test"
    assert (tmp_path / "base/prototypes.json").read_bytes() == source.read_bytes()
    bad = subprocess.run(command[:8], capture_output=True, text=True)
    assert bad.returncode == 2
    assert "--dump and --version must be supplied together" in bad.stderr


def test_pinned_profile_coverage(libraries):
    for name, total, recipes, resources in (("base", 217, 206, 6), ("space-age", 659, 648, 12)):
        tech = libraries[name]
        coverage = tech.coverage()
        assert tech.version == "2.0.77"
        assert coverage["raw_recipes"] == total
        assert coverage["recipes"] == recipes
        assert coverage["resources"] == resources
        assert not coverage["without_machine_category"]
        assert not coverage["without_drill"]
        assert set(tech.excluded.values()) == {"parameter", "unknown sentinel"}
        assert tech.entities["underground-belt"]["max_distance"] == 5
        assert tech.entities["assembling-machine-2"]["fluid_boxes"][0]["pipe_connections"][0][
            "position"
        ] == [0, -1]
        assert "burner-mining-drill" not in tech.drills_for("uranium-ore")
        assert tech.resources["uranium-ore"]["minable"]["required_fluid"] == "sulfuric-acid"
        assert tech.producers("petroleum-gas", "fluid")
        assert tech.recipes["basic-oil-processing"]["ingredients"][0]["fluidbox_index"] == 2
        assert len(tech.recipes["advanced-oil-processing"]["results"]) == 3
        assert tech.recipes["uranium-processing"]["results"][0]["probability"] == pytest.approx(
            0.007
        )


def test_space_age_semantics(libraries):
    base, sa = libraries["base"], libraries["space-age"]
    assert "electromagnetic-plant" not in base.machines_for("electronic-circuit")
    assert "electromagnetic-plant" in sa.machines_for("electronic-circuit")
    assert sa.machines_for("electromagnetic-science-pack", "fulgora") == ["electromagnetic-plant"]
    assert not sa.machines_for("electromagnetic-science-pack", "nauvis")
    assert sa.machines_for("space-science-pack", "space-platform")
    assert not sa.machines_for("space-science-pack", "nauvis")
    assert sa.drills_for("tungsten-ore") == ["big-mining-drill"]
    assert sa.surfaces["aquilo"]["heating"]
    assert sa.items["bioflux"]["spoil_ticks"] > 0
    assert sa.recipes["copper-cable-recycling"]["hidden"]
    assert len(sa.recipes["scrap-recycling"]["results"]) == 12
    assert sa.recipes["pentapod-egg"]["results"][0]["ignored_by_productivity"] == 1
    assert sa.entities["foundry"]["effect_receiver"]["base_effect"]["productivity"] == 0.5
