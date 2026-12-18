# Construction and footprint optimization

The current [belt benchmark](../factorio_eda/nauvis/README.md) requires physical routes. The historical seed-77 experiments below use logistic robots. Their footprint numbers do not establish belt-routing feasibility.

Use the [comparison viewer](../build/nauvis-opt/index.html) to rank the measured
Nauvis layouts by build materials, item count or space. Select a row for the
save, map and blueprint. The [data](../build/nauvis-opt/comparison.json) includes
the tuning parameters, full bill and individual delivery windows for every
attempt, including failures.

## Scope and acceptance

The reference is the peaceful seed 77 Space Age factory. It starts empty
with power, logistic robots and research available. There is no scripted item
supply. On every run Factorio 2.0.77 imports the layout into a copy of the
surveyed map, exports a blueprint and saves the world. The optimizer reopens
the save in a fresh engine. Each of the six outputs must deliver at least 60
packs in **each** of minutes 9–12. All logistics chests must be covered by
the same network. The comparison uses the requested floor of 60, so producing
more packs earns no credit. This test measures a finite interval.

## Interleaved production cells

Run `make legacy-robot-compact` after `make verify-nauvis`. To use the previously
verified packed rows for the [comparison](../build/nauvis-rows/index.html),
run `make legacy-robot-compact NAUVIS_REFERENCE=build/nauvis-compact/packed`.

The earlier 18 × 14 repeat scheduled a four-tile utility strip and two
two-tile material handling strips around twelve 3 × 3 machines. The
[cell solver](../factorio_eda/nauvis/cell.py) searches for a mirror-symmetric
packing on a tile grid with CP-SAT. It chooses machine centers, two disjoint
arm/chest pairs per machine, a covering pair of beacons and a substation.
The smaller repeat occupies 178 of 180 tiles. A 12-tile-high repeat includes
a roboport. The solver enforces beacon coverage and tile exclusion within a
repeat. The full terrain and engine checks still decide whether a factory works.

The interleaved trial repeats bands of heights 10, 12 and 10. The other trial
uses 12 throughout. Both reduce the fluid utility gap to two tiles and add
charging positions in available space. To discourage long output runs the
search charges four tiles of area per additional southbound belt tile before
ranking finished designs by measured area. Requests cover 25 and 32 seconds
of nominal demand respectively, with a minimum of eight items and two crafts.
These are benchmark choices, and the cell solver searches a restricted
family of layouts. A smaller feasible design may exist.

| Metric | Packed | Interleaved |
| --- | ---: | ---: |
| Production rectangle | 139 × 114 | 135 × 94 |
| Occupied share | 56.8% | 70.4% |
| Production with output belts | 21,316 | 18,460 |
| Whole site | 65,919 | 65,919 |
| Build items including robots | 8,900 | 8,909 |
| Minimum of 24 samples, packs/min | 63 | 72 |

For the static [production render](../build/nauvis-rows/interlock/core.png)
and [full site](../build/nauvis-rows/interlock/site.png), install Firefox,
run `tools/fetch-nauvis-art.sh` once and then `make render-nauvis`.
The script streams the 1.38 GB official Linux demo and retains the needed
sprite directories under .tools. It also downloads the wiki illustration of
the Space Age drill. The renderer reads the 2.0.77 graphics offsets from
the prototype dump and the locations from the verified plan. It uses static
frames and sampled terrain. It does not run the graphical client.
To render a detail at 32 pixels per tile, use
`python -m factorio_eda.nauvis.render build/nauvis-rows/interlock --rect -69 -26 36 22 --scale 32 --out build/detail.png`.

## Earlier compact production on the same terrain

The [same-scale comparison](../build/nauvis-compact/index.html) compares the
previous Footprint trim result with the new packed result. Both have the
same 446 production machines, 58 drills, seven pumpjacks, lake intake and
six output positions. Both start with empty belts. The packed result uses
3,683 robots and 127 roboports, down from 4,466 and 154.

| Measure | Footprint trim | Packed |
| --- | ---: | ---: |
| Production rows | 233 × 231 | 139 × 114 |
| Area of production rows | 53,823 | 15,846 |
| Occupied share inside that rectangle | 23.5% | 56.8% |
| Rows and output belts | 54,516 | 21,316 |
| Entire site | 70,735 | 65,919 |
| Occupied tiles across site | 13,402 | 12,096 |
| Belt tiles | 138 | 417 |
| Build items | 10,410 | 8,900 |
| Lowest measured packs/min | 72 | 63 |

The [packer](../factorio_eda/nauvis/compact.py) measures each fluid row,
including its pipe headers and utility aisle. It tries both orders of the
rows, aligns their outline with eight or nine bands of mirrored 18 × 14
cells and enumerates ordered science rows. Each available site has a
minimum width at which it clears the fluid rows. Sorting these widths gives
the smallest rectangle for that arrangement with enough sites. The search
allows extra width when the fluid bank hits an obstacle. Belt length breaks
area ties. The final placement gets new oil and water feeds and a connected
charging and power network. Pipe crossings use the installed underground
reach. The result is a heuristic for the seed 77 benchmark.

The two trials use different southern limits. The first keeps the rows
north of the map origin. Allowing them to extend toward the last output
saved 24 belt tiles but gave only 54 and 48 utility packs in minutes 9
and 10. Enable **Include failed replays** to inspect this candidate.
The engine measurements are in [comparison.json](../build/nauvis-compact/comparison.json).

## Earlier construction sweep

Eight of 15 new candidates passed. The reference also passed. The following table lists the reference and four alternatives from that run. All numbers exclude the external power
source and test harness.

| Layout | Estimated solid inputs | Items to deploy | Entities | Occupied tiles | Bounds | Lowest packs/min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Reference](../build/nauvis-science/index.html) | 5,390,830 | 16,947 | 6,703 | 19,307 | 301 × 288 | 64 |
| [Shared](../build/nauvis-opt/shared/index.html) | 1,179,304 | 11,404 | 5,224 | 14,783 | 301 × 252 | 60 |
| [Economical trim](../build/nauvis-opt/economical-trim/index.html) | 830,329 | 11,707 | 5,878 | 16,546 | 301 × 266 | 60 |
| [Small](../build/nauvis-opt/small/index.html) | 2,237,010 | 11,786 | 5,124 | 14,496 | 301 × 252 | 69 |
| [Footprint trim](../build/nauvis-opt/footprint-trim/index.html) | 3,526,032 | 10,410 | 4,846 | 13,402 | 301 × 235 | 72 |

## Metrics

* **Solids** sums solid input quantities after recursively expanding the
  conventional same-name, single-output recipes for the bill. The estimate
  uses nominal yields, fractional batches and no productivity bonuses.
  Fluid inputs such as petroleum gas and heavy oil are listed separately.
  The measure gives one unit of weight to each solid. It excludes transport,
  energy, time, operating consumption and the relative scarcity of materials.
* **Build items** counts placed entities plus installed modules and robots.
  Each counts once regardless of tier. **Entities** counts just placements.
* **Occupied** sums integer placement footprints. **Envelope** is the area
  of the smallest axis-aligned rectangle containing those placements, including
  unused space between the distant well field and the lake.
* **Production area** (`core`) measures the enclosing rectangle of every
  recipe group, including local arms, chests, beacons, poles, charging
  stations and pipe headers. **Rows and output belts** adds all six runs
  to the fixed pins. Global utilities, remote extraction and external feed
  pipes are included in the whole site. Filling a gap inside a rectangle
  increases its occupied share. The calculation clips all entity footprints
  to the rectangle, including any extraction equipment inside it.
* The **balanced** score averages four ratios to the original layout, one
  each for solids, build items, occupied tiles and envelope. The entity count
  already contributes to build items. Only layouts that meet all constraints
  enter the ranking. An alternative is dominated when another feasible layout
  matches or improves all six metrics and improves at least one.

## Reproduce

These legacy targets use an archived robot reference in build/nauvis-science. The directly generated reference has different dimensions from Footprint trim.
The two compact trials appear first in the CLI. `make legacy-robot-optimize` runs the larger sweep
and reuses matching runs. Omit `--resume` to force fresh engine measurements.

```bash
python -m factorio_eda.nauvis.optimize --trials 3 --objective occupied
python -m factorio_eda.nauvis.optimize --trials 16 --refine --resume
```

The [search](../factorio_eda/nauvis/optimize.py) has two interleaved cell profiles, two earlier compact placement profiles, nine equipment profiles
and three additional grid-alignment searches. It sizes machine counts using
installed module speed, beacon coverage, arm load and a capacity reserve.
Two reflected rows share beacons and a charging aisle. Long pipe spans
can go underground when no side branch needs access. For the last three
profiles, five row offsets are scored before selecting one per profile to
simulate. With `--refine`, the search takes the best balanced, occupied and
solid-input layouts, adds 15% to the observed peak number of busy robots
and rounds up to a uniform count per roboport. It reruns any resulting
smaller fleet. The Shared layout failed when trimmed to 4,048 robots, even
though it passed with 4,928.

The regular `floorplan` command accepts `--optimize solids`, `build_items`,
`entities`, `occupied` or `envelope` to rank complete routed candidates.
Its default remains `routing`. This changes the final ranking and reports
the static tradeoffs in `report.json`. It does not change the annealing
proposal distribution or verify every candidate in the game. Use
`--simulate` for the selected placement. The site-specific fleet and
equipment search is a separate backend. Neither search proves optimality.
