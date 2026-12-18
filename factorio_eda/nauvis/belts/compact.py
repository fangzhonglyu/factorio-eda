"""Choose a compact layout by comparing realized point-to-point routes."""

from dataclasses import asdict, dataclass

from ...optimization import measure
from ..area import regions
from .audit import trace
from .economy import raw_cost
from .generation import Generation
from .mosaic import finish, pins, prepare
from .path import route
from .placing import anneal
from .raw import raw_bill
from .spacing import spacing


@dataclass(frozen=True)
class Search:
    seed: int
    width: int = 124
    gap: int = 4
    vertical: int = 0
    balance: float = 0
    iterations: int = 80000
    east: int = 34
    bottom: int = -15
    share: bool = True
    paired: bool = False


DEFAULTS = (
    Search(45, 116, 4, balance=0.18, paired=True),
    Search(39, 121, 4, balance=0.08, paired=True),
    Search(38, 118, 5, balance=0.15, paired=True),
    Search(32),
)


def largest_gap(occupied, box):
    """Largest empty rectangle, measured with a monotone histogram stack."""
    width = box["width"]
    heights = [0] * (width + 1)
    largest = 0
    for y in range(box["y"], box["y"] + box["height"]):
        stack = []
        for i in range(width + 1):
            if i < width:
                heights[i] = 0 if (box["x"] + i, y) in occupied else heights[i] + 1
            start = i
            while stack and stack[-1][0] > heights[i]:
                height, start = stack.pop()
                largest = max(largest, height * (i - start))
            stack.append((heights[i], start))
    return largest


def path_length(path):
    """Count surface and buried travel in tiles, including endpoints."""
    return len(path) + sum(
        abs(x - u) + abs(y - v) - 1
        for (x, y, _, role), (u, v, _, _) in zip(path, path[1:], strict=False)
        if role == "input"
    )


def cost(f):
    boxes = regions(
        f.tech, f.entities, core_bounds=getattr(f, "extraction", {}).get("interfaceBounds")
    )
    items = measure(f.tech, f.entities, 0)
    physical = trace(f)
    travel = sum(path_length(p) for _, p in f.connections)
    gap = largest_gap(f.occupied, boxes["core"])
    area = boxes["core"]["area"]
    voids = spacing(f, boxes["core"])
    raw = raw_bill(f.tech, items["bill"])
    materials = raw_cost(raw)
    # Measure actual empty sites and separation between process bodies.
    # A crossing belt cannot conceal the latter. Material cost includes oil.
    score = (
        area
        + gap * 5
        + 0.25 * boxes["routed"]["area"]
        + travel
        + 3 * physical["belt_entities"]
        + 8 * physical["underground_pairs"]
        + materials / 200
        + voids["sparse_tiles"]
        + voids["separation"] * 0.04
    )
    return dict(
        score=round(score, 3),
        area=area,
        gap=gap,
        routed=boxes["routed"]["area"],
        travel=travel,
        belt_entities=physical["belt_entities"],
        tunnels=physical["underground_pairs"],
        build_items=items["build_items"],
        estimated_solids=items["solids"],
        raw_cost=materials,
        raw_inputs=raw,
        **voids,
    )


def ranked(
    tech,
    data,
    rate=60,
    *,
    searches=DEFAULTS,
    placer=anneal,
    router=route,
    objective="balanced",
    record_generation=False,
    targets=None,
    progress=None,
    auto_width=False,
):
    if not data.get("peaceful"):
        raise ValueError("Expected a peaceful Nauvis map")
    if objective not in ("balanced", "materials", "area"):
        raise ValueError(f"Unknown objective {objective}")
    candidates = []
    trials = []
    survey = None
    for cfg in searches:
        record = {"settings": asdict(cfg)}
        trials.append(record)
        try:
            if progress:
                progress("candidate", record["settings"])
            f, bs, mines = prepare(
                tech,
                data,
                rate,
                share=cfg.share,
                paired=cfg.paired,
                targets=targets,
                survey=survey,
                window=(cfg.east - cfg.width, cfg.bottom, cfg.width, cfg.gap),
                auto_width=auto_width,
            )
            vertical = max(cfg.vertical, int(f.external_refinery))
            record["settings"].update(width=f.window_width, gap=f.window_gap, vertical=vertical)
            observer = Generation(f, progress) if record_generation or progress else None
            survey = f.survey
            west, bottom = f.origin
            sites = placer(
                f,
                bs,
                mines,
                west=west,
                width=f.window_width,
                bottom=bottom,
                gap=f.window_gap,
                vertical=vertical,
                seed=cfg.seed,
                iterations=cfg.iterations,
                balance=cfg.balance,
                **({"observer": observer} if observer is not None else {}),
            )
            if observer is not None:
                observer.legalize(sites)
            nets = pins(f, bs, mines, sites, west, observer=observer)
            if observer is not None:
                observer.data["resources"] = list(f.discovery)
                if progress:
                    progress("resources", f.discovery)
                observer.connections(f, bs, nets)
            finish(f, bs, sites, nets, cfg.seed, router=router, observer=observer)
            if observer is not None:
                f.generation = observer.data
            record.update(cost(f))
            record["resources"] = f.discovery
            if observer is not None:
                record["annealing"] = observer.data["annealing"][-1]
            record["origin"] = f.origin
            if progress:
                points = [(e["x"], e["y"]) for e in f.entities]
                progress(
                    "geometry",
                    dict(
                        regions=regions(f.tech, f.entities),
                        entities=len(points),
                        wires=[[*points[a - 1], *points[b - 1]] for a, b in f.wires],
                    ),
                )
        except ValueError as err:
            record["rejected"] = str(err)
            if progress:
                progress("trial", record)
            continue
        if progress:
            progress("trial", record)
        price = record[{"materials": "raw_cost", "area": "area", "balanced": "score"}[objective]]
        candidates.append(((price, record["score"]), f, sites))
    if not candidates:
        raise ValueError(f"Unable to route the bounded search: {trials}")
    for _, f, sites in sorted(candidates, key=lambda candidate: candidate[0]):
        f.sites = sites
        f.placement = dict(
            algorithm="annealed-rows",
            objective=objective,
            candidates=trials,
            seed=f.seed,
            sites={k: asdict(p) for k, p in sites.items()},
        )
        yield f


def layout(tech, data, rate=60, **options):
    """Return the best physical estimate. Engine qualification is separate."""
    return next(ranked(tech, data, rate, **options))
