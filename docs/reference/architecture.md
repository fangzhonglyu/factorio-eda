# Factory compiler architecture

The compiler accepts a supply map, output locations and required rates. Its eventual
deliverables are one importable blueprint per build area, a bill of materials,
operating assumptions and a measured throughput report. A multi-surface design
also needs a shipping and startup plan.

**Current boundary.** Phase 1 extracts technology libraries and validates benchmark
inputs. Phase 2 implements single-surface snapshots, exact material accounting,
machine assignments, hierarchical geometry and physical connectivity checks.
Phase 3 adds [offline inspection, blueprint export and headless checks](verification.md).
Phase 4 adds [production synthesis and machine mapping](synthesis.md) for a
single surface. Phase 5 [discovers production cells](structures.md) and writes
independent locally routed alternatives bound to the implementation graph.
Phase 6A and 6B [select a local exact cover and stitch its cells](composition.md).
The result can be used in a larger cover. The [floorplanner](floorplan.md)
selects routed groups, places them and the mining equipment on the original
map, and runs detailed belt routing and power connection checks.

The [sequential redesign and benchmark](sequential.md) distinguish the
small-map floorplanner from the seed-77 belt compiler. The immediate work
focuses on independently testable one-way passes. The feedback mechanisms
below are longer-term goals.

## Pass boundaries

| Pass | Reads | Produces | Required invariant |
| --- | --- | --- | --- |
| Extract | Engine dump and enabled mods | Technology library | All source recipes accounted for, product types and machine constraints preserved |
| Import | Technology, map and demand | Problem | Surface, resources, keepouts and terminals agree |
| Synthesize | Problem and technology | Production graph alternatives | Each material balances on each surface, including all byproducts |
| Map | Production graph | Implementation graph alternatives | Assigned machine capacities cover flow |
| Discover structures | Implementation subgraphs | Locally routed structures and abstracts | Legal interfaces, reproducible repetition, enough local throughput |
| Floorplan and place | Alternatives, map and routing estimates | Placed hierarchy | Legal poses, access to resources and feasible pin escape |
| Route | Placement and flow obligations | Physical graph or repair requests | Each transfer has connected, capacity-checked physical paths |
| Verify and export | Physical graph and problem | Blueprint, diagnostics and measurements | Independent checks and a headless run agree with the requested outputs |

Each algorithm implements one pass. The driver owns scheduling, checkpoints, seeds
and budgets. A pass takes a read-only input snapshot, technology handle and run
context. It returns candidate snapshots, metrics and structured diagnostics.
Algorithms may cache derived data privately. A checkpoint must be usable by a
different implementation without reconstructing the first algorithm's internal state.
Configuration names a pass implementation and its parameters. Unrecognized names or
options are errors. Add a second implementation before generalizing a plugin API.

A failure reports the affected stage, object IDs and one of **invalid input**,
**unsupported mechanic**, **proven infeasible**, **search exhausted** or **verification
failed**. A heuristic timeout gives no infeasibility proof. Every result records
engine profile and version, schema revision, problem, algorithm versions, configuration
and seed. Include time and iteration budgets, machine counts, occupied and bounding
areas, transport lengths by type, crossing counts, congested cuts and throughput
per terminal. Record measurements separately from estimates.

## Physical feedback

Keep the aggregate balance, machine assignments and physical layout separate.
A demand for cable does not imply a single cable factory. The mapper may share
producers, duplicate them, or serve part of the demand by direct insertion.
A congested cut can trigger reassignment, a different structure or local resynthesis.
Repair requests name the failing nets, capacity shortfall and spatial region. The
driver invalidates affected dependents, rechecks material conservation and retains
the best verified candidate within budget.

Freeze only the technology rules. Discover repeated structures from the production
graph. A structure can always be expanded back into instances, including residual
machines at the end of a partial row. A single-machine implementation remains
available when an obstacle, nonuniform resource patch or small demand prevents tiling.

## First end-to-end gate

Run the six circuit cases in [the benchmark manifest](../../benchmarks/circuits.json).
Start with plate inputs at test boundaries, then include mining and smelting. With
normal quality, no modules or research bonuses and the conventional copper cable
recipe, 180 circuits/min consume 180 iron plates/min and 540 cable/min, hence
270 copper plates/min. These figures are accounting checks. Leave machine grouping,
orientation and topology open.

The current game test places exported blueprints into isolated worlds, checks for
missing entities and measures deliveries and patch draws in fixed windows.
The two-output case delivered 90/min at **each** sink. The low-iron case
failed material balance at two thirds of the requested rate. Extend signoff to account for changing inventories,
byproduct buildup and persistent failure traces before claiming steady operation.

See [data contracts](intermediate-representations.md) and [algorithm choices](algorithms.md).
