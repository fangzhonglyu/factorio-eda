"""Integration checks for the shared stages, stage ownership and browser controls."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from factorio_eda.visualization import staged, studio
from factorio_eda.visualization.design import catalog


@pytest.mark.parametrize("surface", ["nauvis", "vulcanus"])
def test_center_is_a_floorplan_edit(tmp_path, monkeypatch, libraries, surface):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    items = catalog(tech)
    terrain = dict(
        seed=1,
        surface=surface,
        radius=384,
        peaceful=True,
        blank=True,
        resources={},
        nests=[],
        water=[],
        cliffs=[],
    )
    planning = (
        {}
        if surface == "vulcanus"
        else dict(targets={"iron-gear-wheel": 120}, inputs={"iron-plate": None})
    )
    first = staged.create(
        dict(
            until="synthesis",
            settings=dict(map=dict(surface=surface, terrain=terrain), planning=planning),
        ),
        items,
        tech=tech,
    )
    staged.run(staged.directory(first), None)
    before = staged.status(first)
    assert before["state"] == "complete", before.get("message")
    child = staged.create(
        dict(parent=first, stage="floorplan", settings={"floorplan": {"center": [32, -18]}}),
        items,
        tech=tech,
    )
    staged.run(staged.directory(child), None)
    after = staged.status(child)
    assert after["state"] == "complete", after.get("message")
    assert after["settings"]["floorplan"]["center"] == [32, -18]
    assert "center" not in after["settings"]["planning"]
    assert after["results"]["synthesis"] == before["results"]["synthesis"]
    assert after["results"]["floorplan"]["center"] == [32, -18]


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_workspace_controls_in_node(tmp_path):
    page = studio.workspace_page({}).decode()
    scripts = [s.split("</script>")[0] for s in page.split("<script>")[1:]]
    script = Path(__file__).resolve().with_name("workspace.cjs")
    subprocess.run(
        ["node", str(script)], input=json.dumps(scripts), text=True, check=True, cwd=tmp_path
    )


def test_first_preview_resolves_blocked_center_and_preserves_it_through_placement(
    tmp_path, monkeypatch, libraries
):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    items = catalog(tech)
    # The northern service margin must clear the cliff and its joint keepout.
    terrain = dict(
        seed=42,
        radius=384,
        peaceful=True,
        resources={},
        nests=[],
        water=[],
        cliffs=[[-59, -336, -57, -331], [-60, -332, -57, -329]],
    )
    requested = [-72, -251]
    settings = dict(
        map=dict(terrain=terrain),
        planning=dict(targets={"iron-gear-wheel": 60}, inputs={"iron-plate": None}),
        floorplan=dict(
            width=128,
            height=165,
            center=requested,
            snap=True,
            inputPins={"iron-plate": [-170, -260]},
        ),
        placement=dict(iterations=1000),
    )

    def compile(**order):
        key = staged.create(order, items, tech=tech)
        staged.run(staged.directory(key), None)
        return staged.status(key)

    base = compile(until="synthesis", settings=settings)
    assert base["state"] == "complete", base.get("message")
    strict = compile(
        parent=base["id"],
        stage="floorplan",
        previewStep="bounds",
        settings={"floorplan": {"nearest": False}},
    )
    assert strict["state"] == "error"
    assert "Nearest clear center is (-72, -245)" in strict["message"]
    prior = base
    for step in ("bounds", "discovery"):
        prior = compile(parent=prior["id"], stage="floorplan", previewStep=step)
        assert prior["state"] == "paused", prior.get("message")
        window = next(value for kind, value in prior["preview"] if kind == "window")
        assert window["requestedCenter"] == requested
        assert window["center"] == [-72, -245]
        assert window["shiftReason"] == "cliffs"
        assert window["bounds"]["y"] == -327
    built = compile(parent=prior["id"], stage="floorplan", until="placement")
    assert built["state"] == "complete", built.get("message")
    assert built["settings"]["floorplan"]["center"] == requested
    for result in (built["results"]["floorplan"], built["results"]["placement"]["extraction"]):
        assert result["center"] == window["center"]
        assert result["bounds"] == window["bounds"]
        assert result["inputPins"]["iron-plate"] == [-170, -260]
        assert result["pinnedCenter"]
