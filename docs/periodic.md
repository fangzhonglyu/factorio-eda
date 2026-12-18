# Periodic production layouts

The periodic search treats a layout as a finite part of a repeating pattern.
It can change contacts across a seam and stop one row before its neighbor.
Use the [viewer](../build/periodic/index.html) to select **Iron25 split**.
The A and B controls highlight the 13 upper and 12 lower furnace positions.
The ore pickup reaches one tile from the upper row and two from the lower
row. The plate inserters do the reverse.

## Reproduce

With the environment active and both technology libraries available, run
`make verify-periodic` to regenerate the catalogs, blueprint strings and
measurements. `make periodic` skips the engine and replaces the local viewer
and comparison with unmeasured versions.

For a single mapped graph, use the following commands.

```bash
lib=build/technology/base/library.json
python -m factorio_eda synthesize "$lib" examples/tracks/iron.json \
    --recipes iron-plate --machines electric-furnace --output build/iron-mapped.json
python -m factorio_eda discover "$lib" build/iron-mapped.json \
    --periodic --shared-pickups --long-handed --max-copies 32 --variants 5 \
    --output build/periodic/catalog
```

Add `--simulate-first` to measure the first candidate. The example above
requires 24 furnaces. The default `--max-copies 8` would only cover a subset.
The standalone layouts have new local terminals. They still need placement,
external power and routing to the original map.

## Matched comparison

The [benchmark](../benchmarks/periodic.py) runs each backend on the same
mapped graph with the same equipment, copy cap, beam and retained variant
count. It keeps only candidates covering every machine. Search budgets
are algorithm specific. The figures below compare the **smallest retained
footprint in tiles under a common terminal limit**. A terminal counts a
physical belt tile once even when both lanes carry distinct imports.
An empty result means the bounded search returned no match.

| Graph | Terminal limit | Cell search | Track search | Periodic search |
| --- | ---: | ---: | ---: | ---: |
| 12 furnaces | 2 | 180 | 180 | 180 |
| 13 furnaces | 2 | — | 210 | 210 |
| 24 furnaces | 2 | — | 360 | 360 |
| 25 furnaces | 4 | — | 420 | 390 |
| 25 furnaces | 10 | 375 | 405 | 375 |
| 4 science assemblers | 2 | 84 | 60 | 60 |
| 4 science assemblers | 4 | 54 | 60 | 54 |
| 2 circuit groups | 3 | 198 | 198 | 198 |

The [search results](../build/periodic/searches.json) record all retained
full-graph costs for these cases. The comparison includes different port
locations and directions. External belt costs can change the winner.

## Engine measurements

Factorio 2.0.77 imported each of the following periodic blueprints into
a clean world. The harness metered every input, waited 120 seconds, then
checked each outlet in three 120-second windows. The rates were the same
in all three windows. The [report](../build/periodic/comparison.json)
includes counts by terminal and lane bindings. These runs use normal
equipment and normal items. The test suite separately checks rare input
filters and bindings on Space Age data.

| Import string | Footprint | Belt terminals | Output/min |
| --- | ---: | ---: | ---: |
| [12 furnaces](../build/periodic/iron12.txt) | 18 × 10 | 2 | 450 plates |
| [13 furnaces](../build/periodic/iron13.txt) | 21 × 10 | 2 | 487.5 plates |
| [24 furnaces](../build/periodic/iron24.txt) | 36 × 10 | 2 | 900 plates |
| [25 furnaces, opposed feeds](../build/periodic/iron25-split.txt) | 39 × 10 | 4 | 937.5 plates |
| [25 furnaces, dense grid](../build/periodic/iron25-dense.txt) | 15 × 25 | 10 | 937.5 plates |
| [Science, two terminals](../build/periodic/science-two.txt) | 10 × 6 | 2 | 36 packs |
| [Science, four terminals](../build/periodic/science-four.txt) | 18 × 3 | 4 | 36 packs |
| [Science, staggered](../build/periodic/science-shift.txt) | 11 × 6 | 4 | 36 packs |
| [Two circuit groups](../build/periodic/circuits.txt) | 11 × 18 | 3 | 360 circuits |

In the 39 × 10 furnace layout, feed the upper of the two central belts
from both ends. From the west supply 450 ore/min. From the east supply
262.5 ore/min on the left lane relative to travel and 225 on the right.
Collect 450 plates/min to the west and 487.5 to the east from the lower
belt. The two ends serve disjoint sets of furnaces. An upstream splitter
or a downstream merger is outside this footprint.

## Search and limitations

1. The [search](../factorio_eda/structures/periodic.py) enumerates machine
   positions from graph contacts. Internal direct insertion reserves sites
   on those machines. A bounded beam retains alternative assignments of
   external contacts, including parallel arms and two filtered inputs on
   one arm. A standalone power or routing solution is never required.
2. Contact distances define possible gaps on each axis. For a shared belt
   the gap equals the sum of its distances beyond the two machine edges
   minus one. The search tries separate lines, coincident lines and adjusted
   inserter reach for reflected neighbors. It distributes copies over row
   counts from one to the available maximum, with row lengths differing by
   at most one. Alternate rows can shift one tile in either direction.
3. A projection estimates the footprint, lane conflicts and terminal count.
   The router receives a mixture of small layouts, low-terminal layouts and
   different symmetries. It checks actual tile occupancy, belts, lane loads,
   inserters, undergrounds when enabled, and power across the entire patch.
   When a straight line needs two separate runs the router prefers a split
   with lower peak demand at either end.
4. `catalog.json` records `periodic_stats` for proposals, feasible routings
   before ranking and batches that hit the proposal cap. Each periodic
   candidate records its translation vectors, basis offsets, row lengths,
   stagger and changes in reach. `unit_origins` gives actual coordinates.
   The vectors describe machine and arm positions. Power poles, endpoints
   and belt lengths are recomputed for the finite layout.

The backend considers a singleton and the largest disjoint set allowed by
the copy cap. Geometry, contact and proposal pruning can miss useful designs.
Arbitrary skew vectors, longer phase cycles, belts with arbitrary turns,
splitter trees and global map routing remain open. A legal finite patch
does not establish that repeating its entire blueprint is safe.
