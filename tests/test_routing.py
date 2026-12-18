"""Small hand-wired connectivity records exercise validation without relying on a router."""

from dataclasses import replace

import pytest

from benchmarks.checkpoints import smelter as smelter_case
from factorio_eda.database import (
    Channel,
    Design,
    DesignError,
    Implementation,
    Layout,
    Machine,
    Material,
    Mining,
    PassInfo,
    Placement,
    Pose,
    Production,
    Route,
    Routing,
    Transfer,
    Wire,
)
from factorio_eda.problem import Patch, Problem, Rect, Target

INFO = PassInfo("fixture", "1")


@pytest.fixture
def smelter(libraries):
    tech = libraries["base"]
    return smelter_case(tech), tech


def test_route_roundtrip(smelter, tmp_path):
    d, tech = smelter
    path = tmp_path / "routed.json"
    d.write(path, tech)
    restored = Design.load(path, tech)
    assert restored == d
    assert restored.validate(tech).channel_loads["first"] == 30
    assert restored.with_stage(d.layout, INFO).routing is None
    assert restored.with_stage(d.implementation, INFO).layout is None


def test_split_accounting(smelter):
    d, tech = smelter
    raw, finished = d.routing.paths
    parts = (raw, replace(finished, per_minute=10), replace(finished, per_minute=20))
    split = replace(d.routing, paths=parts)
    assert d.with_stage(split, INFO).validate(tech).channel_loads["arm"] == 30
    arm, *others = d.routing.channels
    with pytest.raises(DesignError, match="over capacity"):
        d.with_stage(
            replace(split, channels=(replace(arm, capacity_per_minute=29), *others)), INFO
        ).validate(tech)


def test_bad_accounting(smelter):
    d, tech = smelter
    raw, finished = d.routing.paths
    arm, belt, *others = d.routing.channels
    cases = [
        ({"paths": (finished,)}, "routed 0/min"),
        ({"paths": (raw, raw, finished)}, "routed 60/min"),
        ({"paths": (replace(raw, transfer="lost"), finished)}, "unknown transfer"),
        ({"paths": (raw, replace(finished, channels=("missing",)))}, "unknown channel"),
        ({"channels": (*d.routing.channels, replace(belt, id="clone"))}, "duplicate physical"),
        ({"channels": (arm, replace(belt, capacity_per_minute=451), *others)}, "lane speed"),
        ({"channels": (arm, replace(belt, kind="pipe"), *others)}, "needs a lane"),
        ({"wires": (Wire("p1", "d"),)}, "two poles"),
        ({"wires": (Wire("p1", "p2"), Wire("p2", "p1"))}, "duplicate wire"),
    ]
    for changes, msg in cases:
        with pytest.raises(DesignError, match=msg):
            d.with_stage(replace(d.routing, **changes), INFO).validate(tech)


@pytest.mark.parametrize(
    "name,pose,message",
    [
        ("d", Pose.tile(2, 3, 2), "output misses"),
        ("hand", Pose.tile(7, 3, 1), "pickup or drop"),
        ("first", Pose.tile(8, 3, 0), "does not point"),
        ("out", Pose.tile(13, 3, 3), "no underground partner"),
        ("last", Pose.tile(14, 4, 1), "does not point"),
        ("p1", Pose.tile(0, 1), "exceeds reach"),
    ],
)
def test_geometric_discontinuity(smelter, name, pose, message):
    d, tech = smelter
    places = tuple(replace(p, pose=pose) if p.id == name else p for p in d.layout.placements)
    branch = d.with_stage(Layout(places), INFO).with_stage(d.routing, INFO)
    with pytest.raises(DesignError, match=message):
        branch.validate(tech)


def test_intervening_underground(smelter):
    d, tech = smelter
    extra = Placement(
        "intercept", Pose.tile(11, 3, 1), prototype="underground-belt", underground="output"
    )
    other = d.with_stage(Layout((*d.layout.placements, extra)), INFO)
    with pytest.raises(DesignError, match="incorrect underground partner"):
        other.with_stage(d.routing, INFO).validate(tech)


def test_pipe_port_and_gap(libraries):
    tech = libraries["base"]
    patch = Patch("crude-oil", Rect(3, 5, 1, 1), 100)
    problem = Problem(
        "nauvis", 10, 10, (), (patch,), (Target("oil", "fluid", "crude-oil", 100, (4, 2)),)
    )
    d = Design.start(problem, tech)
    stages = (
        Production(mining=(Mining("extract", patch.id, 10),)),
        Implementation(
            (Machine("pump", "extract", "pumpjack", 10),),
            (Transfer("send", "pump", "oil", Material("crude-oil", "fluid"), 100),),
        ),
        Layout(
            (
                Placement("pump", Pose.tile(3, 5)),
                Placement("a", Pose.tile(4, 3), prototype="pipe"),
                Placement("b", Pose.tile(4, 2), prototype="pipe"),
            )
        ),
        Routing(
            (Channel("pipe1", "a", "pipe", 200), Channel("pipe2", "b", "pipe", 200)),
            (Route("send", 100, ("pipe1", "pipe2")),),
        ),
    )
    for stage in stages:
        d = d.with_stage(stage, INFO)
    assert d.validate(tech).channel_loads["pipe1"] == 100
    pump, a, b = d.layout.placements
    gap = Layout((pump, a, replace(b, pose=Pose.tile(4, 1))))
    with pytest.raises(DesignError, match="disconnected"):
        d.with_stage(gap, INFO).with_stage(d.routing, INFO).validate(tech)
    wrong = Layout((replace(pump, pose=Pose.tile(3, 5, 1)), a, b))
    with pytest.raises(DesignError, match="pipe misses"):
        d.with_stage(wrong, INFO).with_stage(d.routing, INFO).validate(tech)
