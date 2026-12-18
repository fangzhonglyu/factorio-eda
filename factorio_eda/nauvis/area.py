"""Post-route tile measurements. Regions use half-open world coordinates."""

from ..optimization import footprint


def regions(tech, entities, *, core_bounds=None):
    """Use the same masks for the original and compact floorplans.

    Recipe groups own their machines, chests, arms, local utility strips and
    pipe headers. The outlet runs are separable because their pins are fixed.
    Infrastructure placed globally can contribute to fill but cannot move
    the production boundary. The site measurement always includes everything.
    """
    recipes = {e["recipe"] for e in entities if e.get("recipe")}
    # A beacon added after routing is still part of production if it
    # supplies a process. Mine-only transmitters belong to extraction.
    load_tiles = set()
    for e in entities:
        if e.get("recipe"):
            w, h = footprint(tech, e["name"], e["direction"])
            x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
            load_tiles.update((x + i, y + j) for i in range(w) for j in range(h))
    boxes = []
    core = []
    routed = []
    for e in entities:
        w, h = footprint(tech, e["name"], e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        rect = (x, y, x + w, y + h)
        boxes.append(rect)
        local = e.get("group") in recipes
        if e["name"] == "beacon" and not local:
            reach = int(tech.entities["beacon"]["supply_area_distance"])
            local = any(
                (i, j) in load_tiles
                for i in range(x - reach, x + w + reach)
                for j in range(y - reach, y + h + reach)
            )
        if local:
            routed.append(rect)
            if e["name"] not in {
                "transport-belt",
                "turbo-transport-belt",
                "turbo-underground-belt",
                "turbo-splitter",
            }:
                core.append(rect)

    def region(rects):
        left, top, right, bottom = zip(*rects, strict=True)
        x, y, u, v = min(left), min(top), max(right), max(bottom)
        # Plans have already passed collision checks. Clip multi-tile objects
        # at the boundary so even a partially enclosed drill counts correctly.
        occupied = sum(
            max(0, min(c, u) - max(a, x)) * max(0, min(d, v) - max(b, y)) for a, b, c, d in boxes
        )
        area = (u - x) * (v - y)
        return dict(
            x=x, y=y, width=u - x, height=v - y, area=area, occupied=occupied, fill=occupied / area
        )

    if core_bounds:
        # A snapped interface includes the service lanes and pickup rails.
        # Do not resize it as later passes add belts or change their tiers.
        x, y = core_bounds["x"], core_bounds["y"]
        core = [(x, y, x + core_bounds["width"], y + core_bounds["height"])]
    return dict(core=region(core or boxes), routed=region(routed or boxes), site=region(boxes))
