"""Survey coverage and existing player structures in world tile coordinates."""

from functools import cached_property
from math import ceil, floor

import numpy as np


def drill_tiles(proto, x, y):
    """Resource tile centers inside a drill's search square at its world position."""
    radius = proto["resource_searching_radius"]
    for u in range(ceil(x - radius - 0.5), floor(x + radius - 0.5) + 1):
        for v in range(ceil(y - radius - 0.5), floor(y + radius - 0.5) + 1):
            yield u, v


def existing_claims(tech, terrain, *, drills=()):
    """Reserve just the ore and wells in reach of compatible, existing miners.

    Older maps have only building boxes. Fresh imports also give exact drill
    centers outside the loaded chunks whose reach crosses their boundary.
    """
    resources = terrain.get("resources", {})
    claims = {}
    for key, cells in terrain.get("occupiedResources", {}).items():
        claimed = set(map(tuple, cells))
        claimed.intersection_update((x, y) for x, y, _ in resources.get(key, ()))
        if claimed:
            claims[key] = claimed
    machines = set(map(tuple, drills))
    if "occupiedResources" not in terrain:
        for x, y, w, h, *names in terrain.get("buildings", ()):
            if names and tech.entities.get(names[0], {}).get("type") == "mining-drill":
                machines.add((names[0], x + w / 2, y + h / 2))
    if machines:
        deposits = {(x, y): key for key, rows in resources.items() for x, y, _ in rows}
        for name, x, y in machines:
            proto = tech.entities.get(name, {})
            if proto.get("type") != "mining-drill":
                continue
            for tile in drill_tiles(proto, x, y):
                key = deposits.get(tile)
                if (
                    key
                    and tech.resources.get(key, {}).get("category") in proto["resource_categories"]
                ):
                    claims.setdefault(key, set()).add(tile)
    return claims


class Coverage:
    """Known tiles form the initial square plus any individually acquired chunks.

    Keep the two kinds of exclusions distinct so a failed center can tell
    the user to survey missing chunks or move away from an existing building.
    Dense scans use one byte per tile rather than a set of all unknown tiles.
    """

    UNKNOWN = 1
    BUILDING = 2

    def __init__(self, terrain):
        r = self.radius = terrain["radius"]
        initial = terrain.get("initialRadius", r)
        self.partial = initial < r
        self.tiles = None
        if self.partial:
            self.tiles = np.full((2 * r, 2 * r), self.UNKNOWN, dtype=np.uint8)
            self.tiles[r - initial : r + initial, r - initial : r + initial] = 0
            for cx, cy in terrain.get("chunks", ()):
                self._paint(cx * 32, cy * 32, 32, 32, 0)
        if terrain.get("buildings"):
            if self.tiles is None:
                self.tiles = np.zeros((2 * r, 2 * r), dtype=np.uint8)
            for x, y, w, h, *_ in terrain["buildings"]:
                self._paint(x, y, w, h, self.BUILDING)
        if self.tiles is not None:
            self.tiles.flags.writeable = False

    def _paint(self, x, y, w, h, flag):
        r = self.radius
        region = self.tiles[max(0, y + r) : max(0, y + h + r), max(0, x + r) : max(0, x + w + r)]
        if flag:
            region |= flag
        else:
            region.fill(0)

    def known(self, x, y):
        r = self.radius
        return (
            -r <= x < r
            and -r <= y < r
            and (not self.partial or not (self.tiles[y + r, x + r] & self.UNKNOWN))
        )

    def blocked(self, x, y):
        r = self.radius
        return (
            x < -r
            or y < -r
            or x >= r
            or y >= r
            or (self.tiles is not None and bool(self.tiles[y + r, x + r]))
        )

    def contains(self, x, y, width=1, height=1):
        """True only when the full half-open box is known and free of buildings."""
        if width == height == 1:
            return not self.blocked(x, y)
        r = self.radius
        if x < -r or y < -r or x + width > r or y + height > r:
            return False
        return (
            self.tiles is None
            or not self.tiles[y + r : y + r + height, x + r : x + r + width].any()
        )

    def mask(self):
        """A writable copy of all placement exclusions for raster-based searches."""
        if self.tiles is None:
            return np.zeros((2 * self.radius, 2 * self.radius), dtype=bool)
        return self.tiles.astype(bool)

    def window(self, x, y, width, height):
        """Usable tile mask for a local routing window, including out-of-map margins."""
        r = self.radius
        left, top = max(-r, x), max(-r, y)
        right, bottom = min(r, x + width), min(r, y + height)
        usable = np.zeros((height, width), dtype=bool)
        if left < right and top < bottom:
            usable[top - y : bottom - y, left - x : right - x] = (
                True
                if self.tiles is None
                else self.tiles[top + r : bottom + r, left + r : right + r] == 0
            )
        return usable

    @cached_property
    def _islands(self):
        # Ground paths, pipes and underground belts cannot cross an
        # unsampled gap. Label the loaded components only on demand.
        from scipy.ndimage import label

        return label(self.tiles == 0)[0]

    def connected(self, a, b):
        if self.blocked(*a) or self.blocked(*b):
            return False
        if self.tiles is None:
            return True
        r = self.radius
        return bool(self._islands[a[1] + r, a[0] + r] == self._islands[b[1] + r, b[0] + r])

    def require(self, subject, x, y, width=1, height=1):
        """Explain the first unknown tile or construction collision in a requested box."""
        if self.contains(x, y, width, height):
            return
        r = self.radius
        if x < -r or y < -r or x + width > r or y + height > r:
            raise ValueError(
                f"{subject} extends beyond the map. Expand the map or move the design."
            )
        box = self.tiles[y + r : y + r + height, x + r : x + r + width]
        j, i = divmod(int((box != 0).argmax()), width)
        if box[j, i] & self.UNKNOWN:
            chunk = ((x + i) // 32, (y + j) // 32)
            raise ValueError(
                f"{subject} reaches uncharted terrain. Load chunk {chunk} or move the design."
            )
        raise ValueError(f"{subject} overlaps an existing building at {(x + i, y + j)}.")


def unavailable(factory, x, y):
    """Include coverage on physical boards. Local synthesis canvases have none."""
    coverage = getattr(factory, "coverage", None)
    return coverage is not None and coverage.blocked(x, y)
