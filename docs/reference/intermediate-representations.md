# Intermediate representations

## Phase 1 files

A technology directory is scoped to one engine version and profile. The original
`prototypes.json` is the complete Factorio data-stage dump. Keep it available to
extend the projection without downloading the engine again. The smaller
`library.json` uses schema version 1. It holds named tables for items (including
item subclasses), fluids, recipes, resources, entities, surface properties,
qualities and research. Source fields retain engine units. Recipe time is seconds
per craft at speed one. Material quantities are per craft. A missing recipe category
means crafting, and omitted energy_required means 0.5 seconds.

Preserve ingredient and result order, explicit fluid box indexes, temperatures,
productivity exclusions, probabilities and fractional yields. Keep hidden recycling
recipes. Record parameter placeholders and the unknown-recipe sentinel separately.
`coverage.json` reports counts and missing machine matches. A category match is
an initial candidate. A later mapper must check research, effects, availability,
fuel, actual port compatibility, startup inputs and operating conditions.

Each example JSON map uses integer tile coordinates from its northwest corner,
with x east and y south. Rectangles are [x, y, width, height] with exclusive upper
bounds. A patch's per-minute limit is an aggregate supply ceiling. Mine coverage,
depletion and transport can lower deliverable supply. Targets have distinct IDs
even when their items match. The input format is intentionally small. A future save
adapter should convert an exported region into the same problem representation.

## Phase 2 checkpoints

A `Design` owns one problem, a technology reference, a seed and the completed
prefix of the sequence `production → implementation → layout → routing`. Each
stage carries a `PassInfo` record with algorithm, version and string option pairs.
The reference binds library schema, game version and mod profile. A checkpoint
embeds its problem so moving the source map will not break a run.

The frozen records live in [database/records.py](../../factorio_eda/database/records.py).
Construct a candidate with `with_stage`. This retains upstream records by reference,
replaces the specified result and drops later stages and their provenance.
Validate at the pass boundary. A failed candidate leaves its parent untouched.

```python
from pathlib import Path
from factorio_eda.database import Design, PassInfo
from factorio_eda.technology.library import Technology

tech = Technology.load(Path("build/technology/base/library.json"))
report = Design.inspect(Path("build/checkpoints/local.json"), tech)
print(report.group_summary("north-cell"))

parent = report.design
branch = parent.with_stage(parent.implementation, PassInfo("replay", "1"))
assert branch.layout is None and parent.layout is not None
branch.validate(tech)
branch.write(Path("build/checkpoints/remap.json"), tech)
assert Design.load(Path("build/checkpoints/remap.json"), tech) == branch
```

Checkpoint schema 3 encodes tuples as arrays and rational values as strings such as
`"90"` or `"135/4"`. Use integers or Python `Fraction` values when constructing
rates. Unknown fields, duplicate keys, malformed types and skipped stages are errors.
Saving validates the design before replacing the destination file. Derived
indices are rebuilt on load. Use `Design.inspect` to retrieve the indices directly.
The reader upgrades schema 1 snapshots with normal quality, no modules and no
external supplies. Both schema 1 and 2 snapshots get whole-tile terminals.
Map and technology input versions remain at 1. An item terminal can include
an optional `lane` of `left` or `right`, relative to the direction of belt travel.
Two terminals can occupy a tile if both specify distinct lanes. The validator
checks each terminal against the first or last channel of every assigned path.

### Accounting and connectivity

- A production operation is a craft or mining process. The library defines its
  gross inputs and outputs. Rates are **cycles per minute**. A patch is referenced
  by `resource@x,y` using its top-left corner. Draw is charged against the sum of
  its expected outputs across all operations assigned to it.
- A machine names one operation and reserves part of its cycle rate. Machine
  capacity is speed times 60 divided by cycle time. A process declares the
  intrinsic productivity required from its machine. A quality module loadout
  belongs to the operation so its expected outputs are defined before mapping.
  Machine grade belongs to the instance. Extraction uses nominal yields and the declared patch
  ceiling. Mining fluid uses the stock [ten-operation convention](https://wiki.factorio.com/Uranium_ore).
- A transfer moves a positive material rate from one machine or external supply
  to one machine or target. A draw reserves part of the corresponding supply
  ceiling. The port key is owner ID, side and material. Input and output quantities
  are checked independently, including catalysts. For every byproduct provide a
  consumer or a separate output terminal. Probabilities give expected yields.
  The reader recovers simple probability fractions within one floating-point
  step of the engine value. Exact balancing follows this conversion.
- A material carries its prototype, item or fluid kind, quality and optional
  temperature. The problem supplies the surface and optional quality cap. Items
  keep their exact grade. Fluids use normal as an internal sentinel. A fluid
  sink without a temperature accepts any output temperature.
  Freshness, heat exchange, startup inventory, cross-surface shipping, fuel and
  research feasibility still need operating models.

### Geometry and routing

`Pose(x2, y2, turns)` uses **half tiles** for an entity center or group origin.
Turns are clockwise quarter turns starting at north, with y increasing south.
`Pose.tile(x, y)` selects the center of a tile. Group poses are relative to their
parent and placements reuse machine IDs. Only infrastructure placements declare
their own prototype. The spatial index composes the hierarchy, checks grid parity,
keepouts, overlap and drill reach, and exposes a tile-to-entity map. Static
rectangles use explicit prototype tile dimensions where available and otherwise
round the collision span up. Special collision masks and rails need separate rules.

`Analysis.group_summary` shows member IDs, world bounds and every transfer crossing
the boundary. The original edges remain available through `connectivity.incoming`,
`connectivity.outgoing` and `connectivity.cut`. Repeated structures can share the
same relative positions under different group poses. The [structure catalog](structures.md)
maps the local terminals of discovered designs back to their parent transfers.
Each candidate reuses the checkpoint format with local coordinates and a fresh
problem describing its external material obligations.

A route assigns part of a transfer to an ordered list of channel IDs. Multiple
paths may split a transfer or share a channel. Each belt lane, inserter or surface
pipe has one capacity record. Direct drill output may use an empty path. A terminal
ends on its declared belt or pipe tile, or a receiving chest for a direct drop.
The validator checks declared capacities, the [unstacked belt speed limit](https://lua-api.factorio.com/latest/prototypes/TransportBeltConnectablePrototype.html),
basic belt direction, underground endpoint pairing, inserter reach, pipe continuity
and individual copper wire spans. Inserter and pipe capacities are supplied by the
caller. Splitters, lane behavior at junctions, fluid dynamics, pole coverage and
power sufficiency require later validation. A routed snapshot is a connectivity
record and carries no in-game throughput guarantee.

## Full compiler contracts

All IDs are stable within a design lineage. Versions and units are explicit at
the serialization boundary. Use exact rational quantities for deterministic recipe
arithmetic and record solver tolerances. Coordinates for entity origins can be in
half tiles. Keep collision geometry and port offsets at prototype precision.

| Representation | Records | Deliberately open decisions |
| --- | --- | --- |
| Problem | Surface-specific build area, supply limits, obstacles, fixed connections, terminal demands, permitted technologies | Production and layout |
| Production graph | Process hyperedges with input and output vectors, execution rates, sources, sinks and inter-surface transfers | Number of sites and assignment to consumers |
| Implementation graph | Machine recipe, load, effects, instance counts, many-to-many transfers with reserved rates | Location, grouping, mode of transport when feasible |
| Structure abstract | Local hierarchy, legal transformations, footprint, occupied geometry, exposed ports, internal capacity, repetition offsets | Global pose, neighbor and external routing |
| Physical graph | Entity prototypes, poses, settings, oriented ports, lane segments, transfers, pipe systems and power edges | Only changes that pass verification |

A material key includes surface, item or fluid type, prototype, quality and applicable
temperature constraints. Track freshness and startup inventory when relevant.
A transfer owns an amount per unit time and references its source and destination
ports. Every realization must account for that amount exactly once. Aggregating a
structure hides its internals from global routing while retaining a reversible mapping
for repair and validation. A shared belt or pole has one physical owner.

An algorithm may propose several candidates per logical object. Compare cost vectors
only among compatible external interfaces. Retain alternatives with distinct shapes
and pin locations. Cache keys include technology version, effects, flow requirements,
access constraints and allowed transformations. A reflected structure must be
checked again for lane and port direction.
