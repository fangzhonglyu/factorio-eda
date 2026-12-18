"""Isolate placement clearance, legal channel assignment and observed route cost."""

from fractions import Fraction

import pytest

from factorio_eda.nauvis.belts.channels import Net, Tap, greedy, peak, shorten, validate


def net(key, lo, hi, x, *ends, fixed=False):
    return Net(
        Tap(key, x, hi, Fraction(len(ends))),
        tuple(Tap(f"{key}.{i}", dst, lo, Fraction(1)) for i, dst in enumerate(ends)),
        fixed,
    )


def test_peak_checks_clearance_between_intervals():
    # Neither unpadded start is at the conflict. A third track is
    # needed at y=14 and y=15, where the clearance overlaps the first run.
    assert peak([(10, 15), (16, 20), (0, 30)]) == 3
    assert peak([(10, 15), (17, 20)]) == 2
    assert peak([(10, 15), (18, 20)]) == 1
    assert peak([]) == 0


def test_fixed_taps_and_track_reuse():
    nets = (net("ore", 10, 15, 0, 20, fixed=True), net("a", 18, 24, -5, -5))
    assert greedy(nets, (0,)) == {"ore": 0, "a": 0}
    assert shorten(nets, (0, 10)) == {"ore": 0, "a": 0}
    with pytest.raises(ValueError, match="Invalid track"):
        validate(nets, (0, 10), {"ore": 10, "a": 0})
    with pytest.raises(ValueError, match="Incomplete"):
        validate(nets, (0, 10), {"ore": 0})
    crowded = (nets[0], net("b", 17, 24, -5, -5))
    assert shorten(crowded, (0,)) is None
    with pytest.raises(ValueError, match="conflict"):
        validate(crowded, (0,), {"ore": 0, "b": 0})


def test_exchange_accounts_for_all_sinks_and_preserves_input():
    flexible = net("a", 1, 14, -5, 15)
    left = net("b", 3, 12, -5, -5, -5)
    nets = (flexible, left)
    columns = (0, 10)
    baseline = greedy(nets, columns)
    improved = shorten(nets, columns)
    assert baseline == {"a": 0, "b": 10}
    assert improved == {"a": 10, "b": 0}
    validate(nets, columns, improved)
    assert greedy(nets, columns) == baseline
    # Flipping only the destination coordinates changes the route choice.
    assert shorten((flexible, net("b", 3, 12, -5, 15, 15)), columns) == baseline


def test_swap_cannot_displace_two_overlapping_runs():
    nets = (net("a", 12, 22, -5, 15), net("b", 0, 9, -5, 15), net("c", 4, 20, -5, -5))
    # c spans both a and b. A two-net exchange may not displace both.
    validate(nets, (0, 10), shorten(nets, (0, 10)))


def test_assignment_comparison_keeps_production_fixed(libraries):
    import json
    from pathlib import Path

    from benchmarks.sequential import fixed_entities, metrics
    from factorio_eda.nauvis.belts import layout

    survey = Path("build/nauvis-belts/terrain.json")
    if not survey.is_file():
        pytest.skip("Run make verify-nauvis to generate the survey")
    terrain = json.loads(survey.read_text())
    tech = libraries["space-age"]
    reference = layout(tech, terrain)
    alternative = layout(tech, terrain, router=shorten, seeds=(reference.seed,))
    assert fixed_entities(reference) == fixed_entities(alternative)
    assert reference.sinks == alternative.sinks
    original, revised = metrics(reference), metrics(alternative)
    assert revised["core_area"] == original["core_area"]
    assert revised["routed_area"] == original["routed_area"]
    assert revised["surface_belts"] < original["surface_belts"]
    assert revised["underground_pairs"] < original["underground_pairs"]
    for result in (original, revised):
        assert result["belt_entities"] == (
            result["surface_belts"] + 2 * result["underground_pairs"] + result["splitters"]
        )
