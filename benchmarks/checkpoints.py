"""Build two explicit, unrouted fixtures for the same circuit production graph.

The placements below are test vectors for the database. No compiler pass imports
this package or assumes these counts, ratios or positions.
"""

from collections import defaultdict, deque
from fractions import Fraction
from pathlib import Path

from factorio_eda.database import (
    Channel,
    Design,
    Group,
    Implementation,
    Layout,
    Machine,
    Material,
    Mining,
    PassInfo,
    Placement,
    Pose,
    Process,
    Production,
    Route,
    Routing,
    Transfer,
    Wire,
    machine_ports,
    production_ports,
)
from factorio_eda.problem import Patch, Problem, Rect, Target
from factorio_eda.technology.library import Technology


def _assign(ports):
    """Fill consumer ports in fixture order, splitting transfers at producer boundaries."""
    available = defaultdict(deque)
    for (owner, side, material), rate in ports.items():
        if side == "out":
            available[material].append((owner, rate))
    edges = []
    for (consumer, side, material), demand in ports.items():
        if side == "in":
            while demand:
                source, supply = available[material].popleft()
                rate = min(demand, supply)
                edges.append(Transfer(f"net-{len(edges)}", source, consumer, material, rate))
                demand -= rate
                if supply > rate:
                    available[material].appendleft((source, supply - rate))
    return tuple(edges)


def circuit_cases(tech: Technology):
    problem = Problem.load(Path(__file__).parent.parent / "examples/two-outputs.json", tech)
    production = Production(
        processes=(
            Process("iron", "iron-plate", 180),
            Process("copper", "copper-plate", 270),
            Process("cable", "copper-cable", 270),
            Process("circuits", "electronic-circuit", 180),
        ),
        mining=tuple(
            Mining(f"mine-{p.resource}", p.id, rate)
            for p, rate in zip(problem.patches, (180, 270), strict=True)
        ),
    )
    base = Design.start(problem, tech).with_stage(production, PassInfo("reference-balance", "1"))
    ops, _ = production_ports(tech, problem, production)
    groups = [
        Group("factory", Pose(0, 0)),
        Group("north-cell", Pose.tile(62, 8), "factory"),
        Group("south-cell", Pose.tile(62, 55, 2), "factory"),
    ]
    machines, places = [], []
    for patch, count in zip(problem.patches, (6, 9), strict=True):
        for i in range(count):
            name = f"{patch.resource}-{i}"
            machines.append(Machine(name, f"mine-{patch.resource}", "electric-mining-drill", 30))
            places.append(
                Placement(
                    name,
                    Pose.tile(patch.area.x + 2 + 4 * (i % 3), patch.area.y + 2 + 4 * (i // 3)),
                    "factory",
                )
            )
    for metal, count, rate, y in (("iron", 5, 180, 5), ("copper", 8, 270, 35)):
        for i in range(count):
            name = f"{metal}-{i}"
            machines.append(Machine(name, metal, "electric-furnace", Fraction(rate, count)))
            places.append(Placement(name, Pose.tile(31 + 4 * (i % 4), y + 4 * (i // 4)), "factory"))
    for side in ("north", "south"):
        machines.append(Machine(f"circuit-{side}", "circuits", "assembling-machine-2", 90))
        places.append(Placement(f"circuit-{side}", Pose(0, 0), f"{side}-cell"))

    for label, count in (("shared", 3), ("local", 4)):
        population, locations, hierarchy = machines.copy(), places.copy(), groups.copy()
        if label == "shared":
            hierarchy.append(Group("cable-bank", Pose.tile(52, 27), "factory"))
        for i in range(count):
            name = f"cable-{i}"
            population.append(Machine(name, "cable", "assembling-machine-2", Fraction(270, count)))
            if label == "shared":
                locations.append(Placement(name, Pose(0, 8 * i), "cable-bank"))
            else:
                parent = "north-cell" if i < 2 else "south-cell"
                locations.append(Placement(name, Pose(-8 * (1 + i % 2), 0), parent))
        population = tuple(population)
        ports = machine_ports(tech, problem, production, population, ops)
        candidate = base.with_stage(
            Implementation(population, _assign(ports)), PassInfo(f"{label}-mapping", "1")
        )
        yield (
            label,
            candidate.with_stage(
                Layout(tuple(locations), tuple(hierarchy)), PassInfo("fixture", "1")
            ),
        )


def smelter(tech: Technology):
    """Direct ore delivery, a furnace and a belt passing underground to a terminal."""
    info = PassInfo("smelter-fixture", "1")
    patch = Patch("iron-ore", Rect(1, 2, 3, 3), 30)
    problem = Problem(
        "nauvis", 16, 8, (), (patch,), (Target("sink", "item", "iron-plate", 30, (14, 3)),)
    )
    d = Design.start(problem, tech)
    production = Production((Process("smelt", "iron-plate", 30),), (Mining("mine", patch.id, 30),))
    impl = Implementation(
        (
            Machine("d", "mine", "electric-mining-drill", 30),
            Machine("f", "smelt", "electric-furnace", 30),
        ),
        (
            Transfer("raw", "d", "f", Material("iron-ore"), 30),
            Transfer("finished", "f", "sink", Material("iron-plate"), 30),
        ),
    )
    layout = Layout(
        (
            Placement("d", Pose.tile(2, 3, 1)),
            Placement("f", Pose.tile(5, 3)),
            Placement("hand", Pose.tile(7, 3, 3), prototype="fast-inserter"),
            Placement("first", Pose.tile(8, 3, 1), prototype="transport-belt"),
            Placement("in", Pose.tile(9, 3, 1), prototype="underground-belt", underground="input"),
            Placement(
                "out", Pose.tile(13, 3, 1), prototype="underground-belt", underground="output"
            ),
            Placement("last", Pose.tile(14, 3, 1), prototype="transport-belt"),
            Placement("p1", Pose.tile(5, 1), prototype="medium-electric-pole"),
            Placement("p2", Pose.tile(13, 1), prototype="medium-electric-pole"),
        )
    )
    channels = (Channel("arm", "hand", "inserter", 60),) + tuple(
        Channel(name, name, "left", 450) for name in ("first", "in", "out", "last")
    )
    paths = (Route("raw", 30, ()), Route("finished", 30, tuple(c.id for c in channels)))
    routing = Routing(channels, paths, (Wire("p1", "p2"),))
    for stage in production, impl, layout, routing:
        d = d.with_stage(stage, info)
    return d


if __name__ == "__main__":
    library = Technology.load(Path("build/technology/base/library.json"))
    out = Path("build/checkpoints")
    out.mkdir(parents=True, exist_ok=True)
    for label, design in circuit_cases(library):
        dest = out / f"{label}.json"
        design.write(dest, library)
        print(dest)
    smelter(library).write(out / "smelter.json", library)
