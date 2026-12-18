"""Exercise both planets through Studio's regular stage, history and export APIs."""

import base64
import json
import zlib

import pytest

from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog
from factorio_eda.visualization.server import Workspace
from factorio_eda.vulcanus import stages


def blank(surface):
    return dict(
        surface=surface,
        seed=78,
        peaceful=True,
        radius=128,
        blank=True,
        water=[],
        cliffs=[],
        nests=[],
        resources={},
    )


@pytest.fixture
def project(tmp_path, monkeypatch, libraries):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    items = catalog(tech)

    def run(**kwargs):
        key = staged.create(kwargs, items, tech=tech)
        staged.run(staged.directory(key), None)
        result = staged.status(key)
        assert result["state"] in ("complete", "paused"), result.get("message")
        return result

    return run


def test_shared_project_independent_planet_revisions_and_copy(project, tmp_path):
    n = project(
        until="planning",
        settings=dict(
            map={"terrain": blank("nauvis")},
            planning=dict(targets={"iron-gear-wheel": 120}, inputs={"iron-plate": None}),
        ),
    )
    v = project(
        parent=n["id"],
        until="planning",
        settings=dict(map=dict(surface="vulcanus", terrain=blank("vulcanus"))),
    )
    assert n["design"] == v["design"]
    assert v["settings"]["planning"]["inputs"] == {}
    assert v["results"]["planning"]["targets"] == {"metallurgic-science-pack": 60}
    assert v["settings"]["synthesis"]["transport"] == "belts"
    n2 = project(parent=n["id"], stage="synthesis")
    assert n2["settings"]["planning"]["targets"] == {"iron-gear-wheel": 120}
    assert n2["planets"] == {"nauvis": n2["id"], "vulcanus": v["id"]}
    assert [r["id"] for r in n2["revisions"]] == [n2["id"], n["id"]]
    [design] = staged.history()
    assert design["revisionCount"] == 3
    assert design["planetTargets"]["vulcanus"] == {"metallurgic-science-pack": 60}
    copied = staged.status(staged.save_as(n2["id"], "Two planets"))
    assert copied["design"] != n["design"] and copied["name"] == "Two planets"
    assert copied["planets"]["vulcanus"] != v["id"]
    assert staged.status(copied["planets"]["vulcanus"])["results"] == v["results"]
    app = Workspace(tmp_path)
    assert len(app.config()["designs"]) == 2
    assert app.config()["vulcanus"]["products"]["metallurgic-science-pack"]
    assert app.design(v["id"])["planets"] == n2["planets"]


def test_floorplan_replay_and_blueprint_checkpoint(project, libraries, tmp_path):
    tech = libraries["space-age"]
    synth = project(
        until="synthesis",
        settings=dict(
            map=dict(surface="vulcanus", terrain=blank("vulcanus")), planning=dict(center=[38, -31])
        ),
    )
    assert len(synth["results"]["synthesis"]["cells"]) == 6
    for step in ("bounds", "discovery"):
        preview = project(stage="floorplan", parent=synth["id"], previewStep=step)
        assert preview["stage"] == "synthesis" and preview["state"] == "paused"
        assert preview["preview"][-1] == ["substage", {"id": step, "state": "complete"}]
        synth = preview
    f = project(stage="floorplan", parent=synth["id"])
    plan = f["results"]["floorplan"]
    assert plan["center"] == [38, -31]
    assert plan["extraction"] and plan["pins"]["stone"]
    refined = project(stage="placement", until="refinement", parent=f["id"])
    physical = refined["results"]["refinement"]
    assert physical["transport"] == "belts"
    assert physical["stats"]["area"] < 1500
    assert physical["stats"]["belts"] > 0
    assert physical["routing"]["pickups"]["metallurgic-science-pack"]
    events = physical["trace"]["events"]
    assert {"block", "route", "pipes", "power"} <= {e["kind"] for e in events}
    assert sum(len(e["add"]) for e in events) == physical["stats"]["entities"]
    done = project(stage="export", parent=refined["id"])
    folder = staged.directory(done["id"])
    encoded = (folder / "blueprint.txt").read_text()
    entities = json.loads(zlib.decompress(base64.b64decode(encoded[1:])))["blueprint"]["entities"]
    assert len(entities) == physical["stats"]["entities"]
    assert all(
        tech.entities[e["name"]]["type"] not in ("logistic-container", "roboport") for e in entities
    )
    assert not list(folder.glob("*.zip"))
    [history] = staged.history()
    assert history["stage"] == "export" and not history["macroVersions"]
    doc = json.loads(staged.download(done["id"], "export", tech))
    doc["artifacts"]["blueprint.txt"] = base64.b64encode(b"wrong").decode()
    imported = staged.upload(doc, tech, catalog(tech))
    assert (staged.directory(imported) / "blueprint.txt").read_text() == encoded
    assert staged.status(imported)["surface"] == "vulcanus"
    assert Workspace(tmp_path).design(done["id"])["results"]["refinement"] == physical


def test_cargo_and_explicit_robot_selection(project):
    cargo = project(
        until="refinement",
        settings=dict(
            map=dict(surface="vulcanus", terrain=blank("vulcanus")),
            planning=dict(targets={"turbo-transport-belt": 60}, inputs={"tungsten-plate": None}),
        ),
    )
    assert cargo["results"]["planning"]["inputs"]["express-transport-belt"] == 40
    assert cargo["results"]["planning"]["inputs"]["tungsten-plate"] > 0
    bill = cargo["results"]["refinement"]["bill"]
    assert bill["cargo-landing-pad"] == 1 and "roboport" not in bill
    robots = project(
        stage="synthesis",
        parent=cargo["id"],
        until="refinement",
        settings=dict(synthesis=dict(transport="robots")),
    )
    assert robots["results"]["refinement"]["bill"]["roboport"] > 0
    belts = project(
        stage="synthesis",
        parent=robots["id"],
        until="export",
        settings=dict(synthesis=dict(transport="belts")),
    )
    assert "roboport" not in belts["results"]["refinement"]["bill"]


def test_reject_unavailable_planet_or_implicit_transport(libraries):
    tech = libraries["space-age"]
    items = catalog(tech)
    with pytest.raises(ValueError, match="Nauvis or Vulcanus"):
        staged.create(dict(settings=dict(map=dict(surface="gleba"))), items)
    with pytest.raises(ValueError, match="transport"):
        staged.create(
            dict(settings=dict(map=dict(surface="vulcanus"), synthesis=dict(transport=True))), items
        )
    with pytest.raises(ValueError, match="match the selected planet"):
        staged.valid_map(blank("nauvis"), "vulcanus")
    with pytest.raises(ValueError, match="lava"):
        stages.terrain(
            dict(
                blank("vulcanus"),
                blank=False,
                obstacles=dict(lava=[[0, 0, 100000]], cliffs=[], territory=[]),
            )
        )


def test_surveyed_export_uses_actual_world_site(tmp_path, monkeypatch, libraries):
    import os
    from pathlib import Path

    if not os.environ.get("EDA_TEST_ENGINE"):
        pytest.skip("Requires Factorio Space Age")
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    options = dict(
        map=dict(surface="vulcanus", seed=78),
        planning=dict(targets={"metallurgic-science-pack": 60}, center=[88, 183]),
        export=dict(verify=True),
    )
    key = staged.create(dict(settings=options, until="export"), catalog(tech), tech=tech)
    staged.run(staged.directory(key), Path(os.environ["EDA_TEST_ENGINE"]))
    job = staged.status(key)
    assert job["stage"] == "export", job.get("message")
    export = job["results"]["export"]
    assert "verificationError" not in export, export.get("verificationError")
    report = export["verification"]
    assert report["passed"] and report["robots"] == 0
    assert report["center"] == [88, 183] and report["seed"] == 78
    assert report["built"] == job["results"]["refinement"]["stats"]["entities"]
