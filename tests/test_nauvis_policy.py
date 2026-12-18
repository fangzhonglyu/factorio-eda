"""Production technology must survive both a checkpoint and local repricing."""

import json
from collections import Counter
from copy import deepcopy

import pytest

from factorio_eda.nauvis import checkpoint, policy
from factorio_eda.nauvis.belts.economy import optimize
from factorio_eda.nauvis.belts.mosaic import bank_width
from factorio_eda.nauvis.belts.path import Net
from factorio_eda.nauvis.belts.trim import clean_routes
from factorio_eda.nauvis.plan import Factory
from factorio_eda.optimization import module_bill


def factory(tech, item, rate):
    terrain = dict(radius=384, water=[], cliffs=[], nests=[], resources={})
    return Factory(tech, terrain, 60, targets={item: rate})


def test_technology_closure_controls_emitted_rows(libraries):
    f = factory(libraries["space-age"], "automation-science-pack", 120)
    result = policy.synthesize(
        f,
        dict(
            locked=["automation-3", "speed-module-2", "effect-transmission"],
            productivity=1,
        ),
    )
    assert result["effective"] == {
        "speed": "speed-module",
        "productivity": "productivity-module",
        "beacons": "off",
    }
    assert set(result["buildings"]) == {"electric-furnace", "assembling-machine-2"}
    assert "automation-2" in result["technologies"]
    resumed = checkpoint.restore(json.loads(json.dumps(checkpoint.dump(f))), f.tech, f.terrain)
    rows = [
        e
        for bank in resumed.banks.values()
        if bank.n
        for e in policy.realize_row(resumed, bank)
        if e.get("recipe") or e["name"] == "beacon"
    ]
    assert Counter(e["name"] for e in rows) == result["buildings"]
    assert module_bill(rows) == result["modules"]
    assert set(module_bill(rows)) <= {"speed-module", "productivity-module"}
    resumed.entities = rows
    optimize(resumed)
    assert not any(e["name"] == "beacon" for e in rows)
    assert set(module_bill(rows)) <= {"speed-module", "productivity-module"}


def test_module_free_loads_partition_and_recipe_limits(libraries):
    tech = libraries["space-age"]
    f = factory(tech, "iron-plate", 1500)
    result = policy.synthesize(f, dict(speed=0, productivity=0))
    assert not result["modules"] and "beacon" not in result["buildings"]
    rows = [b for b in f.banks.values() if b.key == "iron-plate"]
    assert len(rows) >= 2 and sum(b.rate for b in rows) == 1500
    assert max(map(bank_width, rows)) <= 116

    f = factory(tech, "processing-unit", 10)
    with pytest.raises(ValueError, match="processing-unit requires locked research"):
        policy.synthesize(f, dict(locked=["processing-unit"]))
    with pytest.raises(ValueError, match="higher assembler tier"):
        policy.synthesize(f, dict(assembler=1))
    result = policy.synthesize(f, dict(speed=0, productivity=0))
    assert result["buildings"]["oil-refinery"] > 0
    assert not result["modules"]


def test_frozen_macro_and_route_cleanup(libraries):
    f = factory(libraries["space-age"], "iron-plate", 60)
    f.place("electric-furnace", 30, 0, recipe="iron-plate", modules=2, macro="fixed")
    before = deepcopy(f.entities)
    optimize(f)
    assert f.entities == before

    net = Net("iron-plate", (0, 0, 1), (5, 0, 1))
    path = ((0, 0, 1, None), (1, 0, 1, "input"), (4, 0, 1, "output"), (5, 0, 1, None))
    (cleaned,) = clean_routes(f, [net], [path])
    assert cleaned == tuple((i, 0, 1, None) for i in range(6))
    assert f.cleanup["pairsRemoved"] == 1 and f.cleanup["costSaved"] > 0
    f.blocked.add((3, 0))
    assert clean_routes(f, [net], [path]) == [path]
