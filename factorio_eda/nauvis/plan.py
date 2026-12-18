"""Size production from the technology graph and bind drills to surveyed resources."""

from dataclasses import InitVar, dataclass, replace
from fractions import Fraction
from math import ceil

from ..coverage import Coverage, drill_tiles, existing_claims
from ..database import Material, production_ports
from ..database.flows import Operation
from ..optimization import footprint
from ..problem import Problem, Rect, Target
from ..structures.search import tiles
from ..synthesis import Infeasible, Options, solve, synthesize
from ..synthesis.candidates import Activity, activities, select_machine

SCIENCES = (
    "automation-science-pack",
    "logistic-science-pack",
    "military-science-pack",
    "chemical-science-pack",
    "production-science-pack",
    "utility-science-pack",
)
OUTLET_X = 48
OUTLET_Y = tuple(-34 + 13 * i for i in range(len(SCIENCES)))
RAW = ("iron-ore", "copper-ore", "coal", "stone")


OIL_PRODUCTS = ("heavy-oil", "light-oil", "petroleum-gas")
FLUID_OUTPUTS = ("water", "crude-oil", *OIL_PRODUCTS, "lubricant", "sulfuric-acid")


def _balance(tech, problem, options):
    """Find unavoidable refinery co-products, then include real outlet loads for them."""
    try:
        return synthesize(problem, tech, options, production_only=True), problem
    except Infeasible:
        if not any(t.kind == "fluid" for t in problem.targets):
            raise
    # An optional withdrawal column is priced per unit. Keep the selected
    # withdrawals as explicit targets in the final exact material balance.
    columns = activities(tech, problem, options)
    first = len(columns)
    for key in OIL_PRODUCTS:
        op = Operation(((Material(key, "fluid"), Fraction(1)),), (), Fraction(1), ())
        columns.append(Activity(None, op, Fraction(1)))
    amounts = solve(problem, columns, "work")
    ports = list(problem.targets)
    for index, key in enumerate(OIL_PRODUCTS, first):
        if q := amounts.get(index):
            ports.append(Target("surplus-" + key, "fluid", key, q, (problem.width - 2, len(ports))))
    adjusted = replace(problem, targets=tuple(ports))
    return synthesize(adjusted, tech, options, production_only=True), adjusted


def fluid_products(tech, cycles, raw):
    net = {key: raw.get(key, 0) for key in FLUID_OUTPUTS}
    for name, rate in cycles.items():
        for role, sign in (("ingredients", -1), ("results", 1)):
            for p in tech.recipes[name][role]:
                if p["name"] in net:
                    net[p["name"]] += sign * rate * Fraction(str(p["amount"]))
    return {k: q for k, q in net.items() if q > 0}


def requirements(tech, rate, region, *, targets=None, progress=None, inputs=()):
    # Solve at the mine and pump interfaces. The placement pass binds all
    # six raw demands to surveyed resources before any entity is created.
    recipes = {"advanced-oil-processing", "heavy-oil-cracking", "light-oil-cracking", "lubricant"}

    recipes.difference_update(inputs)

    def visit(key):
        if (
            key in inputs
            or key in recipes
            or key in RAW
            or key in {"water", "crude-oil", *OIL_PRODUCTS}
        ):
            return
        recipes.add(key)
        if progress:
            progress(
                "dependency",
                dict(key=key, inputs=[p["name"] for p in tech.recipes[key]["ingredients"]]),
            )
        for part in tech.recipes[key]["ingredients"]:
            visit(part["name"])

    targets = targets or dict.fromkeys(SCIENCES, rate)
    for key in targets:
        visit(key)
    problem = Problem(
        "nauvis",
        2 * region,
        2 * region,
        (),
        (),
        tuple(
            Target(
                "output-" + key if key in tech.fluids or key in inputs or key in RAW else key,
                "fluid" if key in tech.fluids else "item",
                key,
                amount,
                (2 * region - 1, i),
            )
            for i, (key, amount) in enumerate(targets.items())
        ),
        tuple(
            Target(name, "fluid" if name in tech.fluids else "item", name, 1000000, (0, i))
            for i, name in enumerate(dict.fromkeys((*RAW, "water", "crude-oil", *inputs)))
        ),
    )
    if progress:
        progress("stage", "Solving the material balance")
    options = Options(
        recipes=tuple(sorted(recipes)),
        machines=(
            "big-mining-drill",
            "electric-furnace",
            "assembling-machine-3",
            "oil-refinery",
            "chemical-plant",
        ),
    )
    # Physical row sizing below supersedes generic per-instance expansion.
    # Ask for the production graph only, using the same machine selector.
    plan, problem = _balance(tech, problem, options)
    ops, _ = production_ports(tech, problem, plan.production)
    cycles = {p.recipe: p.cycles_per_minute for p in plan.production.processes}
    raw = {imp.port: imp.per_minute for imp in plan.production.imports}
    if progress:
        progress("demand", {k: float(v) for k, v in raw.items()})
        progress("stage", "Sizing machines and input flows")
    types = {
        name: select_machine(tech, op, options.machine_quality, options.machines)[1]
        for name, op in ops.items()
    }
    counts = {}
    for process in plan.production.processes:
        k = process.recipe
        proto = types[process.id]
        r = tech.recipes[k]
        load = cycles[k]
        speed = Fraction(str(tech.entities[proto]["crafting_speed"]))
        input_size = sum(i["amount"] for i in r["ingredients"] if i["type"] == "item")
        output_size = sum(i["amount"] for i in r["results"] if i["type"] == "item")
        capacity = load * Fraction(str(r["energy_required"])) / (60 * speed)
        handling = load * max(input_size, output_size) / 240
        counts[k] = ceil(max(capacity, handling) * Fraction(6, 5))
        if progress:
            outputs = {i["name"]: float(load * i["amount"]) for i in r["results"]}
            progress(
                "recipe",
                dict(
                    key=k,
                    rate=outputs.get(k, float(load)),
                    crafts=float(load),
                    machine=proto,
                    machines=counts[k],
                    inputs={i["name"]: float(load * i["amount"]) for i in r["ingredients"]},
                    outputs=outputs,
                ),
            )
    return cycles, raw, counts, {p.recipe: types[p.id] for p in plan.production.processes}


def terrain_keepouts(terrain):
    """Conservative blocked world tiles shared by the factory and survey passes."""
    blocked = set(map(tuple, terrain["water"]))
    for x, y, r, b in terrain["cliffs"]:
        # Cliff segments have additional collision at joints beyond the
        # surveyed bounding box. Keep adjacent surface tiles clear.
        blocked.update(tiles(Rect(x - 1, y - 1, r - x + 2, b - y + 2)))
    for x, y in terrain["nests"]:
        blocked.update(tiles(Rect(x - 8, y - 8, 17, 17)))
    return blocked


@dataclass
class Factory:
    tech: object
    terrain: dict
    rate: int
    tuning: object = None
    targets: dict | None = None

    solution: InitVar[tuple | None] = None

    def __post_init__(self, solution):
        if self.targets is None:
            self.targets = dict.fromkeys(SCIENCES, self.rate)
        if not self.targets or any(v <= 0 for v in self.targets.values()):
            raise ValueError("Choose at least one output with a positive rate")
        self.cycles, self.raw, self.count, self.types = solution or requirements(
            self.tech, self.rate, self.terrain["radius"], targets=self.targets
        )
        self.fluid_outputs = fluid_products(self.tech, self.cycles, self.raw)
        keys = list(dict.fromkeys([*self.targets, *self.fluid_outputs]))
        pitch = min(13, max(1, (2 * self.terrain["radius"] - 4) // max(1, len(keys) - 1)))
        y0 = -34 if len(keys) <= 6 else -(pitch * (len(keys) - 1) // 2)
        self.outlets = {k: (OUTLET_X, y0 + i * pitch) for i, k in enumerate(keys)}
        if self.tuning:
            self.tuning.size(self)
        self.policy = None
        self.loadouts = {}
        self.inputs = {}
        self.inlets = {}
        self.external = {}
        self.links = {}
        self.macros = []
        self.receivers = {}
        self.entities = []
        self.coverage = Coverage(self.terrain)
        self.blocked = terrain_keepouts(self.terrain)
        self.occupied = set()
        self.claims = existing_claims(self.tech, self.terrain)
        self.claimed_ore = {
            p
            for key, cells in self.claims.items()
            if self.tech.resources.get(key, {}).get("category") != "basic-fluid"
            for p in cells
        }
        self.resources = {}
        for k, rows in self.terrain["resources"].items():
            taken = self.claims.get(k, ())
            self.resources[k] = {(x, y): q for x, y, q in rows if (x, y) not in taken}
        self.group = "site"
        self.wires = []
        self.sinks = []

    def free(self, x, y, w=1, h=1):
        if self.coverage and not self.coverage.contains(x, y, w, h):
            return False
        return all(
            p not in self.blocked and p not in self.occupied for p in tiles(Rect(x, y, w, h))
        )

    def check_extraction(self, name, x, y):
        """Keep cached or manually placed drills off existing miners' deposits."""
        if not self.claims:
            return
        proto = self.tech.entities[name]
        if proto.get("type") == "mining-drill":
            for key, claimed in self.claims.items():
                category = self.tech.resources.get(key, {}).get("category")
                if category in proto["resource_categories"] and not claimed.isdisjoint(
                    drill_tiles(proto, x, y)
                ):
                    raise ValueError(
                        f"{name} would tap {key} already in use. Run Floor plan again to "
                        "find unclaimed deposits."
                    )

    def place(self, name, x, y, d=0, **attributes):
        recipe = attributes.get("recipe")
        if recipe in self.loadouts:
            from ..equipment import fixed_equipment

            attributes.update(fixed_equipment(dict(loadout=self.loadouts[recipe])))
        elif self.policy and (attributes.get("modules") or attributes.get("productivity")):
            from .policy import productivity_module, speed_module

            if attributes.get("modules") and not attributes.get("speeds"):
                attributes.setdefault("module", speed_module(self))
            if attributes.get("productivity"):
                attributes.setdefault("productivity_module", productivity_module(self))
        if self.policy and recipe in self.policy.get("overrides", {}):
            attributes["fixed_equipment"] = True
        w, h = footprint(self.tech, name, d * 4)
        rect = Rect(x - w // 2, y - h // 2, w, h)
        if self.coverage:
            self.coverage.require(name, x - w // 2, y - h // 2, w, h)
        self.check_extraction(name, x + 0.5 * (w % 2), y + 0.5 * (h % 2))
        for pos in tiles(rect):
            if pos in self.occupied or pos in self.blocked:
                raise ValueError(f"{name} overlaps at {pos} in {self.group}")
            self.occupied.add(pos)
        row = dict(
            name=name,
            x=x + 0.5 * (w % 2),
            y=y + 0.5 * (h % 2),
            direction=d * 4,
            group=self.group,
            **attributes,
        )
        self.entities.append(row)
        return len(self.entities)

    def machine(self, key, x, y, access):
        r = self.tech.recipes[key]
        config = {"modules": 0 if key in SCIENCES else 2}
        if self.tuning and key not in SCIENCES:
            config = self.tuning.modules(self.tuning.wet if self.fluid(key) else self.tuning.local)
        self.place(self.types[key], x, y, recipe=key, **config)

        def arm(role):
            if self.tuning:
                flow = sum(i["amount"] for i in r[role] if i["type"] == "item")
                if flow * self.cycles[key] <= self.count[key] * self.tuning.fast_limit:
                    return "fast-inserter"
            return "bulk-inserter"

        def hand(offset, role):
            dx, dy = offset
            toward = {(0, -1): 0, (1, 0): 1, (0, 1): 2, (-1, 0): 3}
            ux, uy = int(dx / 3), int(dy / 3)
            d = (toward[ux, uy] + (2 if role == "results" else 0)) % 4
            self.place(arm(role), x + dx - ux, y + dy - uy, d)

        south = access == "south"
        dy = 1 if south else -1
        per_minute = self.cycles[key] / self.count[key]
        if self.tuning and self.tuning.buffer_seconds != 60:
            # Buffer a few crafts plus the planned freight in flight.
            stock = max(2, per_minute * self.tuning.buffer_seconds / 60)
            minimum = 8
        else:
            stock = max(3, 24 / r["energy_required"], per_minute)
            minimum = 16
        req = {
            i["name"]: max(minimum, ceil(i["amount"] * stock))
            for i in r["ingredients"]
            if i["type"] == "item"
        }
        if req:
            # One chest may supply every solid ingredient in the recipe.
            if isinstance(access, tuple):
                a, b = access[0]
                self.place("requester-chest", x + a, y + b, requests=req)
                hand(access[0], "ingredients")
            elif access == "side":
                self.place("requester-chest", x - 3, y, requests=req)
                self.place(arm("ingredients"), x - 2, y, 3)
            else:
                self.place("requester-chest", x - 1, y + dy * 3, requests=req)
                self.place(arm("ingredients"), x - 1, y + dy * 2, 2 if south else 0)
            # The output buffer controls the input arm. Stop feeding a
            # backed-up machine while letting its output arm drain it.
            input_arm = len(self.entities)
        if not any(o["type"] == "item" for o in r["results"]):
            return
        if isinstance(access, tuple):
            a, b = access[1]
            hand(access[1], "results")
            self.place("passive-provider-chest", x + a, y + b)
        elif access == "side":
            self.place(arm("results"), x + 2, y, 3)
            self.place("passive-provider-chest", x + 3, y)
        elif access == "belt":
            self.place("fast-inserter", x + 1, y + 2, 0)
        else:
            self.place(arm("results"), x + 1, y + dy * 2, 0 if south else 2)
            self.place("passive-provider-chest", x + 1, y + dy * 3)
        if access != "belt" and req:
            item = next(i["name"] for i in r["results"] if i["type"] == "item")
            demand = self.cycles[key] * r["results"][0]["amount"] / self.count[key]
            self.entities[-1]["regulator"] = {
                "arm": input_arm,
                "item": item,
                "limit": max(4, ceil(demand / 4)),
            }

    def mines(self):
        # Select whole drill footprints by the amount of the requested resource
        # in reach. Reject every site whose collection radius mixes resources.
        for key in RAW:
            self.group = key
            ore = self.resources[key]
            mixed = set().union(
                self.claimed_ore,
                *(
                    set(self.resources[k])
                    for k in (*RAW, "uranium-ore")
                    if k != key and k in self.resources
                )
            )
            candidates = []
            for x, y in sorted(ore):
                distance = abs(x + 72) + abs(y - 18)
                if distance > 176:
                    continue
                square = list(tiles(Rect(x - 6, y - 6, 13, 13)))
                if any(p in mixed for p in square):
                    continue
                score = sum(ore.get(p, 0) for p in square)
                candidates.append((distance - score / 25000, x, y))
            count = ceil(self.raw[key] / 245)
            placed = 0
            for _, x, y in sorted(candidates):
                for d, dx, dy in ((0, 0, -3), (2, 0, 3), (1, 3, 0), (3, -3, 0)):
                    if self.free(x - 2, y - 2, 5, 5) and self.free(x + dx, y + dy):
                        config = (
                            self.tuning.modules(self.tuning.drill, 3)
                            if self.tuning
                            else {"modules": 3}
                        )
                        self.place("big-mining-drill", x, y, d, **config)
                        self.place("passive-provider-chest", x + dx, y + dy)
                        placed += 1
                        break
                if placed == count:
                    break
            if placed != count:
                raise ValueError(f"Insufficient clean mining sites for {key}: {placed}/{count}")

    def sciences(self):
        for i, key in enumerate(SCIENCES):
            self.group = key
            n = self.count[key]
            y = OUTLET_Y[i] - 3
            x = OUTLET_X - 1 - 3 * n
            for j in range(n):
                self.machine(key, x + 3 * j, y, "belt")
            for u in range(x, OUTLET_X + 1):
                self.place("transport-belt", u, y + 3, 1)
            self.sinks.append(dict(name=key, x=OUTLET_X, y=y + 3))

    def solids(self):
        if self.tuning:
            self.tuning.pack(self)
            return
        # Fill the free 18 by 16 production sites closest to the resource field.
        candidates = []
        for x in range(-215, 29, 18):
            for y in range(-56, 153, 16):
                if not self.free(x, y, 18, 16):
                    continue
                score = abs(x + 9 + 75) + abs(y + 8 - 3)
                candidates.append((score, x, y))
        candidates.sort(reverse=True)
        recipes = sorted(
            (k for k in self.count if k not in SCIENCES and not self.fluid(k)),
            key=lambda k: (-self.count[k], k),
        )
        slots = []
        for key in recipes:
            self.group = key
            for _ in range(self.count[key]):
                if not slots:
                    while candidates:
                        _, x, y = candidates.pop()
                        if self.free(x, y, 18, 16):
                            break
                    else:
                        raise ValueError("Out of production sites")
                    self.place("substation", x + 9, y + 8)
                    for delta in (3, 15):
                        self.place("roboport", x + delta, y + 8)
                    slots = [(x + 1 + i * 3, y + j) for j in (14, 3) for i in range(6)]
                self.machine(key, *slots.pop(), "row")

    def fluid(self, k):
        r = self.tech.recipes[k]
        return any(i["type"] == "fluid" for i in (*r["ingredients"], *r["results"]))
