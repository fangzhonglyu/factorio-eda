"""Versioned projection of a Factorio data-stage dump. Keep recipe flows many-to-many."""

import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from .engine import PROFILES

Record = dict[str, Any]
Table = dict[str, Record]
SCHEMA = 1
CRAFTING = {"assembling-machine", "furnace", "rocket-silo"}

# Project fields used for design. The original dump remains available for new passes.
ENTITY_TYPES = CRAFTING | set(
    """
mining-drill offshore-pump agricultural-tower asteroid-collector inserter
transport-belt underground-belt splitter loader loader-1x1 lane-splitter
pipe pipe-to-ground pump valve storage-tank heat-pipe container logistic-container
electric-pole decider-combinator arithmetic-combinator roboport logistic-robot beacon accumulator solar-panel generator
reactor boiler lab train-stop locomotive cargo-wagon fluid-wagon rail-signal
rail-chain-signal straight-rail curved-rail-a curved-rail-b half-diagonal-rail
elevated-straight-rail elevated-curved-rail-a elevated-curved-rail-b
elevated-half-diagonal-rail rail-ramp rail-support cargo-landing-pad cargo-bay
space-platform-hub thruster lightning-attractor fusion-generator fusion-reactor
""".split()
)
ENTITY_FIELDS = """
type collision_box selection_box tile_width tile_height collision_mask
surface_conditions flags crafting_speed crafting_categories fixed_recipe
energy_source energy_usage active_energy_usage production heating_energy allowed_effects module_slots effect_receiver
source_inventory_size result_inventory_size ingredient_count fluid_boxes_off_when_no_fluid_recipe
resource_categories mining_speed resource_searching_radius resource_drain_rate_percent
vector_to_place_result drops_full_belt_stacks pumping_speed fluid_source_offset
pickup_position insert_position rotation_speed extension_speed bulk stack_size_bonus filter_count
hand_size max_belt_stack_size wait_for_full_hand filter_count energy_per_movement
energy_per_rotation speed max_distance related_underground_belt underground_collision_mask
maximum_wire_distance supply_area_distance distribution_effectivity profile distribution_effectivity_profile
logistics_radius construction_radius charging_energy charging_station_count inventory_size
max_payload_size energy_per_move energy_per_tick rocket_parts_required
""".split()
ITEM_FIELDS = """
type stack_size weight hidden parameter place_result plant_result fuel_category fuel_value
spoil_ticks spoil_result burnt_result category effect tier default_import_location
""".split()
RECIPE_FIELDS = """
category energy_required ingredients results surface_conditions main_product hidden enabled
allow_productivity allow_quality reset_freshness_on_craft preserve_products_in_machine_output
maximum_productivity
""".split()
FLUID_FIELDS = """
production_type filter minimum_temperature maximum_temperature pipe_connections
volume base_area base_level height max_pipeline_extent
""".split()


def select(row: Record, fields: list[str]) -> Record:
    return {k: row[k] for k in fields if k in row}


def entity_record(row: Record) -> Record:
    entity = select(row, ENTITY_FIELDS)
    if "fluid_boxes" in row:
        entity["fluid_boxes"] = [select(box, FLUID_FIELDS) for box in row["fluid_boxes"]]
    for key in (
        "fluid_box",
        "input_fluid_box",
        "output_fluid_box",
        "fuel_fluid_box",
        "oxidizer_fluid_box",
    ):
        if key in row:
            entity[key] = select(row[key], FLUID_FIELDS)
    return entity


def _endpoint(value):
    # Lua computes some cumulative endpoints by repeated addition. Recover
    # a simpler ratio only within the two-ulp drift seen in the stock dump.
    exact = Fraction(str(value))
    simple = exact.limit_denominator(1_000_000)
    return simple if abs(value - float(simple)) <= 2 * math.ulp(value) else exact


def product_record(row: Record) -> Record:
    """Project the marginal yield of one product, keeping the original roll metadata."""
    result = dict(row)
    if "independent_probability" in row:
        result["probability"] = row["independent_probability"]
    elif "shared_probability" in row:
        # Intervals share a single roll. Subtract decimal endpoints so e.g.
        # 0.27 - 0.20 stays exactly 0.07 in the material balance.
        interval = row["shared_probability"]
        low, high = interval["min"], interval["max"]
        if not 0 <= low <= high <= 1:
            raise ValueError(f"Invalid shared probability {interval}.")
        result["probability"] = float(_endpoint(high) - _endpoint(low))
    # Recycling in 2.1 splits its yield into an integer and a chance for one
    # extra item. The compiler expects the total mean quantity before rolls.
    if row.get("extra_count_fraction") and isinstance(row.get("amount"), int):
        result["amount"] += row["extra_count_fraction"]
    return result


def recipe_record(row: Record) -> Record:
    recipe = select(row, RECIPE_FIELDS)
    categories = row.get("categories", [row.get("category", "crafting")])
    if (
        not isinstance(categories, list)
        or not categories
        or not all(isinstance(c, str) and c for c in categories)
    ):
        raise ValueError(f"Invalid categories for {row['name']}.")
    recipe["categories"] = categories
    recipe["category"] = categories[0]
    recipe.setdefault("energy_required", 0.5)
    # Factorio serializes empty Lua arrays as {}. Nonempty maps are invalid here.
    for field in ("ingredients", "results"):
        if recipe.get(field) == {}:
            recipe[field] = []
    if isinstance(recipe.get("results"), list):
        recipe["results"] = [product_record(p) for p in recipe["results"]]
    return recipe


def matches(conditions: list[Record], surface: Record) -> bool:
    return all(
        c.get("min", -math.inf) <= surface[c["property"]] <= c.get("max", math.inf)
        for c in conditions
    )


def positive(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


@dataclass
class Technology:
    schema: int
    profile: str
    version: str
    items: Table
    fluids: Table
    recipes: Table
    excluded: dict[str, str]
    entities: Table
    resources: Table
    surfaces: Table
    qualities: Table
    research: Table

    @classmethod
    def from_dump(cls, raw: dict[str, Table], profile: str, version: str) -> "Technology":
        if not isinstance(raw, dict):
            raise ValueError("Expected Factorio data-raw-dump.json.")
        for table in (
            "recipe",
            "resource",
            "item",
            "fluid",
            "planet",
            "assembling-machine",
            "mining-drill",
            "surface-property",
            "technology",
            "quality",
        ):
            if not isinstance(raw.get(table), dict) or not raw[table]:
                raise ValueError(f"Missing prototype table {table!r}.")
        items = {}
        entities = {}
        for kind, table in raw.items():
            if not isinstance(table, dict):
                raise ValueError(f"Expected a named prototype table at {kind}.")
            for name, row in table.items():
                if not isinstance(row, dict) or row.get("name") != name or row.get("type") != kind:
                    raise ValueError(f"Prototype identity mismatch at {kind}/{name}.")
                if "stack_size" in row:
                    items[name] = select(row, ITEM_FIELDS)
                if kind in ENTITY_TYPES:
                    if name in entities:
                        raise ValueError(f"Duplicate entity {name}.")
                    entities[name] = entity_record(row)
        recipes, excluded = {}, {}
        for name, row in raw["recipe"].items():
            if row.get("parameter"):
                excluded[name] = "parameter"
            elif name == "recipe-unknown" and not row.get("results"):
                excluded[name] = "unknown sentinel"
            else:
                recipes[name] = recipe_record(row)
        defaults = {k: r["default_value"] for k, r in raw["surface-property"].items()}
        surfaces = {
            k: {
                "properties": defaults | r.get("surface_properties", {}),
                "heating": r.get("entities_require_heating", False),
            }
            for k, r in (raw["planet"] | raw.get("surface", {})).items()
        }
        lib = cls(
            schema=SCHEMA,
            profile=profile,
            version=version,
            items=items,
            recipes=recipes,
            excluded=excluded,
            entities=entities,
            surfaces=surfaces,
            fluids={
                k: select(
                    r,
                    [
                        "default_temperature",
                        "max_temperature",
                        "heat_capacity",
                        "fuel_value",
                        "hidden",
                    ],
                )
                for k, r in raw["fluid"].items()
            },
            resources={
                k: {
                    "category": r.get("category", "basic-solid"),
                    **select(
                        r,
                        [
                            "minable",
                            "infinite",
                            "minimum",
                            "normal",
                            "infinite_depletion_amount",
                            "collision_box",
                        ],
                    ),
                }
                for k, r in raw["resource"].items()
            },
            qualities={
                k: select(
                    r,
                    [
                        "level",
                        "next",
                        "next_probability",
                        "chain_probability",
                        "hidden",
                        "mining_drill_resource_drain_multiplier",
                    ],
                )
                for k, r in raw["quality"].items()
            },
            research={
                k: select(
                    r,
                    [
                        "prerequisites",
                        "effects",
                        "research_trigger",
                        "unit",
                        "hidden",
                        "enabled",
                        "max_level",
                    ],
                )
                for k, r in raw["technology"].items()
            },
        )
        lib.validate()
        return lib

    @classmethod
    def load(cls, path: Path) -> "Technology":
        data = json.loads(path.read_text())
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError(f"Expected technology schema {SCHEMA} in {path}.")
        try:
            lib = cls(**data)
            lib.validate()
        except (TypeError, KeyError, AttributeError) as exc:
            raise ValueError(f"Malformed technology library {path} ({exc})") from exc
        return lib

    def write(self, path: Path) -> None:
        self.validate()
        path.write_text(json.dumps(asdict(self), sort_keys=True, allow_nan=False, indent=2) + "\n")

    def producers(self, name: str, kind: str = "item") -> list[str]:
        """Include alternate recipes, co-products, catalysts and hidden recycling."""
        return sorted(
            k
            for k, r in self.recipes.items()
            if any(p["type"] == kind and p["name"] == name for p in r["results"])
        )

    def machines_for(self, recipe: str, surface: str | None = None) -> list[str]:
        """Category, fixed recipe and surface filter. Port and research checks come later."""
        r = self.recipes[recipe]
        props = self.surfaces[surface]["properties"] if surface is not None else None
        if props is not None and not matches(r.get("surface_conditions", []), props):
            return []
        categories = set(r.get("categories", [r["category"]]))
        return sorted(
            name
            for name, e in self.entities.items()
            if not categories.isdisjoint(e.get("crafting_categories", ()))
            and e.get("fixed_recipe", recipe) == recipe
            and (props is None or matches(e.get("surface_conditions", []), props))
        )

    def drills_for(self, resource: str) -> list[str]:
        r = self.resources[resource]
        return sorted(
            name
            for name, e in self.entities.items()
            if r["category"] in e.get("resource_categories", ())
            and ("required_fluid" not in r["minable"] or "input_fluid_box" in e)
        )

    def _check_material(self, source: str, p: Record) -> None:
        table = {"item": self.items, "fluid": self.fluids}.get(p.get("type"))
        if table is None or p.get("name") not in table:
            raise ValueError(f"{source} references unknown material {p}.")
        if "amount" in p:
            valid = positive(p["amount"])
        else:
            low, high = p.get("amount_min"), p.get("amount_max")
            valid = positive(high) and isinstance(low, (int, float)) and 0 <= low <= high
        if not valid or not 0 <= p.get("probability", 1) <= 1:
            raise ValueError(f"{source} invalid quantity or probability {p}.")

    def validate(self) -> None:
        if self.schema != SCHEMA or self.profile not in PROFILES or not self.version:
            raise ValueError("Invalid schema, profile or version.")
        expansion = "space-platform" in self.surfaces
        if expansion != (self.profile == "space-age") or "nauvis" not in self.surfaces:
            raise ValueError(f"Surface data does not match {self.profile} profile.")
        if not self.recipes or self.recipes.keys() & self.excluded.keys():
            raise ValueError("Empty or ambiguous recipe catalog.")
        for name, r in self.recipes.items():
            if not positive(r.get("energy_required")) or not r.get("category"):
                raise ValueError(f"{name} requires a positive craft time and a category.")
            if (
                not isinstance(r.get("ingredients"), list)
                or not isinstance(r.get("results"), list)
                or not r["results"]
            ):
                raise ValueError(f"{name} needs ingredient and nonempty result lists.")
            for p in r["ingredients"] + r["results"]:
                self._check_material(name, p)
        for name, r in self.resources.items():
            mining = r.get("minable", {})
            if not positive(mining.get("mining_time")):
                raise ValueError(f"{name} has no valid mining time.")
            if "required_fluid" in mining and (
                mining["required_fluid"] not in self.fluids
                or not positive(mining.get("fluid_amount"))
            ):
                raise ValueError(f"{name} has invalid mining fluid.")
            products = mining.get("results") or [
                {"name": mining.get("result"), "type": "item", "amount": mining.get("count", 1)}
            ]
            for p in products:
                self._check_material(name, p)
        for name, e in self.entities.items():
            if e["type"] in CRAFTING:
                if not positive(e.get("crafting_speed")) or not e.get("crafting_categories"):
                    raise ValueError(f"Invalid crafting machine {name}.")
                if "fixed_recipe" in e and e["fixed_recipe"] not in self.recipes:
                    raise ValueError(f"{name} has an unknown fixed recipe.")
            if e["type"] == "mining-drill" and not positive(e.get("mining_speed")):
                raise ValueError(f"Invalid mining speed for {name}.")
        for table in (self.recipes, self.entities):
            for name, obj in table.items():
                for cond in obj.get("surface_conditions", []):
                    if cond["property"] not in self.surfaces["nauvis"]["properties"]:
                        raise ValueError(f"{name} references unknown surface property {cond}.")

    def coverage(self) -> Record:
        return {
            "version": self.version,
            "profile": self.profile,
            "mods": PROFILES[self.profile],
            "raw_recipes": len(self.recipes) + len(self.excluded),
            "excluded": self.excluded,
            "recipes": len(self.recipes),
            "hidden_recipes": sum(r.get("hidden", False) for r in self.recipes.values()),
            "categories": Counter(r["category"] for r in self.recipes.values()),
            "without_machine_category": sorted(k for k in self.recipes if not self.machines_for(k)),
            "without_drill": sorted(k for k in self.resources if not self.drills_for(k)),
            "items": len(self.items),
            "fluids": len(self.fluids),
            "resources": len(self.resources),
            "entities": Counter(e["type"] for e in self.entities.values()),
            "surfaces": sorted(self.surfaces),
            "qualities": len(self.qualities),
            "research": len(self.research),
        }
