"""Repeatable Vulcanus resource blueprints independent of a specific survey."""

from fractions import Fraction
from math import ceil, floor, isfinite

import numpy as np
from scipy.ndimage import maximum_filter

from ..blueprint import encode, version_number
from ..coverage import Coverage, existing_claims
from ..optimization import footprint
from .plan import LOCAL


def _unit(tech, name, transport):
    """One north-facing extractor and its connection to the factory."""
    if name == "lava":
        machine = "offshore-pump"
        capacity = 3600 * Fraction(str(tech.entities[machine]["pumping_speed"]))
        output = ("pipe", 0, 1)
        placement = (
            "Place on solid ground with lava immediately north. Connect the southern pipe "
            "to the factory lava inlet. This pump needs no electricity."
        )
    else:
        acid = name == "sulfuric-acid"
        resource = "sulfuric-acid-geyser" if acid else name
        machine = "pumpjack" if acid else "big-mining-drill"
        if machine not in tech.drills_for(resource):
            raise ValueError(f"The active library cannot extract {name} with {machine}")
        prototype = tech.entities[machine]
        mining = tech.resources[resource]["minable"]
        cycles = (
            60 * Fraction(str(prototype["mining_speed"])) / Fraction(str(mining["mining_time"]))
        )
        if acid:
            amount = next(p["amount"] for p in mining["results"] if p["name"] == name)
            connection = prototype["output_fluid_box"]["pipe_connections"][0]
            x, y = connection["positions"][0]
            output = ("pipe", x, y - 1)
            placement = (
                "Center on a sulfuric acid geyser. Connect the northern pipe and power pole. "
                "Assumes a 100% yield well without modules or mining research. "
                "Add wells as yield declines."
            )
        else:
            amount = mining.get("count", 1)
            x, y = prototype["vector_to_place_result"]
            if transport == "robots":
                output = ("passive-provider-chest", round(x), round(y))
                placement = (
                    "Place on a single-resource patch within robot coverage. Connect the power pole. "
                    "Assumes constant mining without modules or research and enough robots to empty "
                    "the provider chest."
                )
            else:
                output = ("transport-belt", round(x), round(y))
                placement = (
                    "Place on a single-resource patch. Connect the power pole and route the "
                    f"northbound belt to the factory's {name} inlet. "
                    "Assumes constant mining without modules or research."
                )
        capacity = cycles * Fraction(str(amount))

    entities = [(machine, 0, 0), output]
    if tech.entities[machine]["energy_source"]["type"] == "electric":
        width, _ = footprint(tech, machine, 0)
        entities.append(("medium-electric-pole", width // 2 + 1, 0))
    return machine, capacity, placement, entities


class _Sites:
    """Check room for the repeatable units, without routing or placing them."""

    def __init__(self, tech, terrain, bounds):
        self.tech = tech
        self.resources = terrain.get("resources", {})
        self.claims = existing_claims(tech, terrain)
        self.radius = r = terrain["radius"]
        self.center = (r, r)
        coverage = Coverage(terrain)
        self.blocked = coverage.mask()
        self.lava = np.zeros_like(self.blocked)
        for key, mask in (("lava", self.lava), ("cliffs", self.blocked)):
            for x, y, n in terrain["obstacles"][key]:
                mask[y + r, x + r : x + r + n] = True
        self.blocked |= self.lava
        if bounds:
            x, y = bounds["x"] + r, bounds["y"] + r
            w, h = bounds["width"], bounds["height"]
            self.blocked[y : y + h, x : x + w] = True
            self.center = (x + w // 2, y + h // 2)
        self.ore = np.zeros(self.blocked.shape, dtype=np.int16)
        if coverage.partial:
            self.ore[(coverage.tiles & Coverage.UNKNOWN) != 0] = -1
        self.tags = {}
        for tag, (key, points) in enumerate(self.resources.items(), 1):
            if tech.resources.get(key, {}).get("category") == "basic-fluid":
                continue
            taken = self.claims.get(key, ())
            self.tags[key] = tag
            for x, y, _ in points:
                if coverage.known(x, y):
                    self.ore[y + r, x + r] = -1 if (x, y) in taken else tag

    def candidates(self, key, machine, capacity):
        if key == "sulfuric-acid-geyser":
            normal = self.tech.resources[key]["normal"]
            taken = self.claims.get(key, ())
            return [
                (x + self.radius, y + self.radius, float(capacity * amount / normal))
                for x, y, amount in self.resources.get(key, ())
                if (x, y) not in taken
            ]
        if key == "lava":
            eligible = np.zeros_like(self.blocked)
            eligible[1:] = self.lava[:-1]
        elif key in self.tags:
            proto = self.tech.entities[machine]
            width = footprint(self.tech, machine, 0)[0]
            reach = 2 * floor(proto["resource_searching_radius"]) + 1
            match = self.ore == self.tags[key]
            # Require ore under the drill and no mixed, claimed or unknown
            # deposits anywhere in the larger search square.
            foreign = (self.ore != 0) & ~match
            eligible = maximum_filter(match, size=width, mode="constant")
            eligible &= ~maximum_filter(foreign, size=reach, mode="constant", cval=1)
        else:
            return []
        y, x = np.nonzero(eligible & ~self.blocked)
        return [(u, v, float(capacity)) for u, v in zip(x.tolist(), y.tolist(), strict=True)]

    def assess(self, name, entities, rate, capacity):
        key = "sulfuric-acid-geyser" if name == "sulfuric-acid" else name
        candidates = self.candidates(key, entities[0][0], capacity)
        boxes = []
        for proto, x, y in entities:
            w, h = footprint(self.tech, proto, 0)
            boxes.append((x - w // 2, y - h // 2, w, h))
        cx, cy = self.center
        candidates.sort(key=lambda p: (-p[2], abs(p[0] - cx) + abs(p[1] - cy)))
        sites = []
        total = 0.0
        r = self.radius
        for x, y, output in candidates:
            if any(
                x + i < 0
                or y + j < 0
                or x + i + w > 2 * r
                or y + j + h > 2 * r
                or self.blocked[y + j : y + j + h, x + i : x + i + w].any()
                for i, j, w, h in boxes
            ):
                continue
            for i, j, w, h in boxes:
                self.blocked[y + j : y + j + h, x + i : x + i + w] = True
            sites.append([x - r, y - r, output])
            total += output
            if total >= rate:
                break
        claimed = len(self.claims.get(key, ()))
        points = "1 clear site" if len(sites) == 1 else f"{len(sites)} clear sites"
        note = (
            f" Found {points} on the loaded map with "
            f"{total:,.0f}/min estimated capacity before routing."
        )
        if claimed:
            unit = "well" if name == "sulfuric-acid" else "ore tile"
            note += f" Excluded {claimed:,} {unit}{'s' if claimed != 1 else ''} already in use."
        if total < rate:
            note += " Load more chunks to find additional sites."
        return dict(sites=sites, claimedTiles=claimed, siteCapacity=total), note


def extraction(tech, local, *, transport="belts", terrain=None, bounds=None):
    """Return one tileable unit per material with the number of copies to build."""
    if "vulcanus" not in tech.surfaces:
        raise ValueError("Vulcanus requires a Space Age technology library")
    if transport not in ("belts", "robots"):
        raise ValueError("Choose belts or robots for Vulcanus extraction")
    if not isinstance(local, dict) or local.keys() - set(LOCAL):
        raise ValueError("Choose local Vulcanus resources")
    check = _Sites(tech, terrain, bounds) if terrain and not terrain.get("blank") else None
    result = []
    for name, rate in local.items():
        if type(rate) not in (int, float) or not isfinite(rate) or rate <= 0:
            raise ValueError(f"Choose a positive finite rate for {name}")
        machine, capacity, placement, entities = _unit(tech, name, transport)
        count = ceil(Fraction(str(rate)) / capacity)
        units = "1 unit" if count == 1 else f"{count} units"
        description = f"Build {units} at {float(capacity):g}/min per unit. {placement}"
        details = {}
        if check:
            details, note = check.assess(name, entities, rate, capacity)
            description += note
        blueprint = dict(
            item="blueprint",
            label="Vulcanus · " + name.replace("-", " ").title(),
            description=description,
            icons=[dict(index=1, signal=dict(type="item", name=machine))],
            version=version_number(tech.version),
            entities=[
                dict(entity_number=i, name=proto, position=dict(x=x + 0.5, y=y + 0.5))
                for i, (proto, x, y) in enumerate(entities, 1)
            ],
        )
        result.append(
            dict(
                name=name,
                machine=machine,
                count=count,
                rate=float(rate),
                capacity=float(count * capacity),
                blueprint=encode(dict(blueprint=blueprint)),
                description=description,
                **details,
            )
        )
    return result
