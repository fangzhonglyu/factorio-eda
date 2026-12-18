# Composing production cells

`compose` selects a set of cells whose machines cover the requested part of
a mapped design exactly once. It then searches for a local arrangement and
replaces matched boundary terminals with direct inserters or shared belts.
The result is a routed design checkpoint, a blueprint and a catalog with
the same terminal binding format as the input cells.

## Run the examples

After `make technology`, run `make verify-blocks` in the project environment.
It regenerates the inputs and measures the highest-ranked block for each
cover that routed successfully. `make blocks` builds the same examples
without simulations and replaces the reports. In the circuit viewer (`build/composition/index.html`),
select a child to inspect its machines, or select a material under
**Internal connections** to trace it. A measurement belongs only to the
selected layout.

| Blueprint | Cells | Dimensions | Terminal tiles | Measured output/min |
| --- | ---: | ---: | ---: | ---: |
| Circuits, direct cable transfer (`build/composition/block-001.txt`) | 3 | 21 × 23 | 5 | 90 + 90 circuits |
| Circuits, belted cable (`build/composition/block-005.txt`) | 4 | 37 × 14 | 4 | 90 + 90 circuits |
| Inserters (`build/inserter-blocks/block-001.txt`) | 5 | 17 × 5 | 4 | 5 inserters |

These are normal-quality Factorio 2.0.77 runs with a 120-second warmup and three
120-second windows. Each circuit outlet delivered 180 items per window. The
test fixture provides power and metered inputs and empties the outputs.
The circuit catalog (`build/composition/catalog.json`) records the four
partitions tried, the two that routed within budget, and the measured
layouts. The inserter example (`build/inserter-blocks/index.html`) starts
from five single-machine candidates and uses two direct joins and two belts.

### Connect the circuit blueprints

Positions are relative to the upper left of the block, starting at zero.
Use the left lane relative to belt travel for the ore feeds. Supply external
power to the medium poles and keep both output belts clear.

| Block | Iron ore/min | Copper ore/min | Circuit collection |
| --- | --- | --- | --- |
| 001 | 180 eastbound at (0, 4) | 135 westbound at (20, 10) and 135 northbound at (9, 22) | West at (0, 6), east at (20, 6) |
| 005 | 180 eastbound at (0, 7) | 270 eastbound at (0, 12) | West at (0, 1), east at (36, 1) |

The smaller circuit block saves 35 tiles. The wider block accepts a single
copper feed. That difference matters when the surrounding factory has
limited routing space. Both blocks cover all 13 furnaces and five assemblers
of the [two-output example](../../examples/two-outputs.json). The 15 drills
remain bound to deposits outside the block. The two local output terminals
retain the parent destination IDs north and south. The subsequent
[floorplan pass](floorplan.md) can route to those exact map locations.

## Reopen a partial block

With the inputs from `make blocks`, run the following commands. The first
creates a block with iron smelting and circuit assembly. It still consumes
copper plates. The second reads that saved block alongside the leaf catalog
and adds the copper furnaces.

```bash
lib=build/technology/base/library.json
d=build/checkpoints/synthesized.json
python -m factorio_eda compose "$lib" "$d" build/structures/shared \
  --operations iron-plate copper-cable electronic-circuit \
  --max-cells 2 --beam 3 --output build/composition-parts --simulate-first
python -m factorio_eda compose "$lib" "$d" build/composition-parts build/structures/shared \
  --max-cells 2 --beam 3 --output build/composition-reused --simulate-first
```

Each catalog must refer to the same mapped parent. Without `--operations`
the scope is all machines eligible for item cell discovery. The manifest
records the exact set and every machine outside it. Use `--belt` and
`--arm-rate` to select local equipment reservations. The default uses
yellow belts, fast inserters up to 120/min and long inserters up to 60/min.
These are planning assumptions. Use the engine to check a selected layout.

## What the passes decide

1. [Interface extraction](../../factorio_eda/composition/interface.py) checks the
   machine, recipe, quality, rate and original transfer IDs against the parent.
   It recovers the fixed machinery and direct links, the actual terminal
   lane loads and the external access tile. Existing straight internal joins
   are reconstructed from the child checkpoint.
2. [Cover selection](../../factorio_eda/composition/cover.py) uses OR-Tools CP-SAT
   with one Boolean variable per distinct set of machine IDs. An isomorphic
   occurrence may reuse a unit after its internal and external flows match.
   Exactly one selected set contains each requested machine. The initial
   cost is the sum of the best footprint plus two tiles per terminal for
   each set. The solver excludes each partition in turn to retain alternatives.
   Its default limits are four partitions and two to five cells per partition.
3. [Stitching](../../factorio_eda/composition/stitch.py) grows a connected block.
   It tries orientations, aligned machine faces, parallel inserters, alternate
   contact positions and both directions along common belt lines. A logical
   net can use several hands, but its rate and ID must survive. The router
   counts the sum of physical reservations on every belt segment and lane.
   It rebuilds external belts and power for the combined footprint. Distinct
   parent output destinations must retain separate outlets.
4. [Selection](../../factorio_eda/composition/__init__.py) ranks completed layouts
   by area, terminal count, belts and poles. The default search retains up
   to three variants per membership set, tries up to 600 relative placements
   per pair, stops at two feasible joins per pair and keeps four partial
   placements per connected subset. Adjust `--variants`, `--budget`, `--beam`,
   `--covers` and `--max-cells` to change that search.

The internal connection search supports a direct handoff or straight shared
belt for a one-way cut. Each affected machine must contribute its entire
boundary rate for that material. Partial fanout across several unjoined
children, arbitrary turns, splitter trees, mixed-material internal joins
and global obstacles can require another partition or a later router.
External tracks can use underground crossings. A failed bounded stitch
does not establish that a graph has no feasible factory layout.
