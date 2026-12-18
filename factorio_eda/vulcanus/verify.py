"""Import a compiled Vulcanus blueprint into a disposable Factorio benchmark."""

from collections import Counter
from math import isclose
from pathlib import Path

from ..technology.engine import DEFAULT_ENGINE
from ..technology.library import Technology
from ..verification import run_fixture
from .plan import production_targets

_WINDOW = (9, 10, 11, 12)


def _shared_rates(result):
    """Only meter exports which also feed a consumer inside the factory."""
    internal = {name for step in result["steps"] for name in step["inputs"]}
    exports = result["surplus"] | result["targets"]
    return {name: rate for name, rate in exports.items() if name in internal}


def _supplies(result):
    """Meter each belt inlet separately without replicating the available resources."""
    ports = result["supplies"]
    if result.get("transport") == "robots":
        return ports
    totals = Counter()
    counts = Counter(p["name"] for p in ports)
    feeds = result["local"]
    metered = []
    for port in ports:
        name = port["name"]
        if name not in feeds:
            raise ValueError(f"Unexpected Vulcanus belt input for {name}")
        rate = port.get("rate", feeds[name] / counts[name])
        if rate <= 0:
            raise ValueError(f"Invalid Vulcanus belt input for {name}")
        totals[name] += rate
        metered.append(dict(port, rate=rate))
    for name, total in totals.items():
        if not isclose(total, feeds[name]):
            raise ValueError(f"Vulcanus belt rates do not match planned supply for {name}")
    return metered


def _report(result, measured, tech, window=_WINDOW):
    if (
        measured.get("surface") != "vulcanus"
        or not measured.get("built")
        or measured["built"] != len(result["entities"])
    ):
        raise RuntimeError("Factorio did not place the full blueprint on Vulcanus")
    # Factorio serializes an empty Lua table as either {} or [].
    samples = [row or {} for row in measured.get("samples") or []]
    if samples and len(samples) != len(window):
        raise RuntimeError("Incomplete Vulcanus production measurements")
    production = measured.get("production") or {}
    consumption = measured.get("consumption") or {}
    gross = production_targets(result)
    outputs = []
    for name, target in result["targets"].items():
        counts = [row.get(name, 0) for row in samples]
        tolerance = min(0.01, target * 1e-4) if name in tech.fluids else 0
        average = sum(counts) / len(counts) if counts else 0
        produced = production.get(name, 0)
        outputs.append(
            dict(
                name=name,
                target=target,
                productionTarget=gross[name],
                counts=counts,
                average=average,
                produced=produced,
                consumed=consumption.get(name, 0),
                passed=bool(counts) and min(average, produced) + tolerance >= target,
            )
        )
    return dict(
        passed=bool(outputs) and all(o["passed"] for o in outputs),
        engine=tech.version,
        minutes=list(window) if samples else [],
        outputs=outputs,
        explanation=(
            "Production includes items used inside the factory. Delivery counts only material "
            "collected at the outlets. Both averages must meet the delivery target."
            + (
                " Solar tests start at noon with empty accumulators and run off-grid."
                if measured.get("power", {}).get("mode") == "solar"
                else ""
            )
        )
        if samples
        else "Factorio returned no per-minute measurements.",
        **dict(measured, samples=samples, production=production, consumption=consumption),
    )


def verify(
    result,
    engine=DEFAULT_ENGINE,
    *,
    tech=None,
    terrain=None,
    world=None,
    warmup=8,
    minutes=4,
    on_sample=None,
):
    """Test on the selected site, using flat ground for unsurveyed factories."""
    if tech is None:
        tech = Technology.load(Path("build/technology/space-age/library.json"))
    spec = {
        "blueprint": result["blueprint"],
        "imported": world is not None,
        "robots": result.get("transport") == "robots",
        "pad": next((e for e in result["entities"] if e["name"] == "cargo-landing-pad"), None),
        "targets": result["targets"],
        "imports": result["imports"],
        "feeds": result["local"],
        "ports": result["ports"],
        "supplies": _supplies(result),
        "outputs": result["outputs"],
        "shared": _shared_rates(result),
        "start": warmup,
        "finish": warmup + minutes,
        "live": on_sample is not None,
    }
    if terrain and not terrain.get("blank"):
        spec.update(
            map_seed=terrain["seed"],
            site=dict(center=result["floorplan"]["center"], surfaceSeed=terrain.get("surfaceSeed")),
        )
    measured = run_fixture(
        tech,
        engine,
        Path(__file__).with_suffix(".lua"),
        spec,
        spec["finish"] * 3600 + 2,
        world=world,
        on_sample=on_sample,
    )
    return _report(result, measured, tech, range(warmup + 1, warmup + minutes + 1))
