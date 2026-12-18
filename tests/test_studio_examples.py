"""The downloadable Studio demos should export their companion blueprints."""

import base64
import json
import zlib
from pathlib import Path

import pytest

from factorio_eda.visualization import staged
from factorio_eda.visualization.design import catalog


def blueprint(path):
    # Compare the game data even if the local zlib encodes it differently.
    text = path.read_text().strip()
    assert text.startswith("0")
    return json.loads(zlib.decompress(base64.b64decode(text[1:], validate=True)))["blueprint"]


@pytest.mark.parametrize("name", ["gear-workshop", "tungsten-works"])
def test_studio_example(name, tmp_path, monkeypatch, libraries):
    monkeypatch.setattr(staged, "DESIGNS", tmp_path)
    tech = libraries["space-age"]
    items = catalog(tech)
    example = Path("examples/studio") / name
    key = staged.upload(json.loads(example.with_suffix(".json").read_text()), tech, items)
    assert staged.status(key)["stage"] == "refinement"

    export = staged.create(dict(parent=key, stage="export"), items, tech=tech)
    folder = staged.directory(export)
    staged.run(folder, None)
    status = staged.status(export)
    assert status["state"] == "complete", status.get("message")
    assert blueprint(folder / "blueprint.txt") == blueprint(example.with_suffix(".txt"))
