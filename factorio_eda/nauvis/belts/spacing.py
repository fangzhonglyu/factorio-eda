"""Clear space and sparse service areas inside the built production envelope."""

import numpy as np
from scipy.ndimage import distance_transform_cdt

from ...optimization import footprint


def spacing(f, box):
    """Ignore wiring, belts, pipes and poles when measuring separation of machines.

    Three tiles at the edge of a machine allow a handoff, belt and
    through route. Beyond those, penalize every extra tile quadratically.
    """
    x0, y0 = box["x"], box["y"]
    mask = np.ones((box["height"], box["width"]), dtype=bool)
    for e in f.entities:
        if not (e.get("recipe") or e.get("terminal")):
            continue
        w, h = footprint(f.tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2) - x0, int(e["y"] - h / 2) - y0
        mask[y : y + h, x : x + w] = False
    dist = distance_transform_cdt(mask, metric="chessboard")
    extra = np.maximum(dist - 3, 0)
    return {
        "sparse_tiles": int((extra > 0).sum()),
        "max_distance": int(dist.max()),
        "separation": int((extra**2).sum()),
    }
