# Production tracks

A track repeats a group of machines and inserters at a fixed pitch. Belts
cross the boundaries between repeats. The local router reserves a material,
quality and direction for each active lane, computes its changing load and
fits the pole network over the entire run. A machine group can include direct
transfers, such as three cable assemblers feeding two circuit assemblers.

The analogy to a standard cell row is useful for geometry. The difference
is that an extra copy changes the required flow on existing belts. The
floorplanner needs the cross-section, the number of repeats, and the
remaining capacity on every lane.

## Reproduce the 24-furnace example

With the project environment, technology libraries and headless engine installed, run

```bash
conda activate factorio-eda
lib=build/technology/base/library.json
python -m factorio_eda synthesize "$lib" examples/tracks/iron.json \
    --recipes iron-plate --machines electric-furnace --output build/iron-mapped.json
python -m factorio_eda discover "$lib" build/iron-mapped.json \
    --tracks --dual-lane --long-handed --max-copies 32 --output build/iron-tracks
```

The first import string is in `build/iron-tracks/first.txt`. Add
`--simulate-first` to run it. For the [24-furnace blueprint](../build/tracks/iron24.txt),
connect power and feed the lower of the two central eastbound belts from
the west with 450 iron ore/min on **each** lane. Collect plates from the
upper belt at the east edge. Both rows use the same two belts. The upper
row reaches over the plate belt to take ore, and the lower row reaches
over the ore belt to drop plates.

## Measured designs

`make verify-tracks` generates all 15 cases, runs them in isolated Factorio
2.0.77 worlds and writes the [viewer](../build/tracks/index.html) and
[individual measurements](../build/tracks/comparison.json). A run has a
120-second warmup and three 120-second measurement windows. Each target
is checked separately. The table gives the total delivered rate in each
window. `make tracks` replaces the local report with unmeasured designs.

| Blueprint | Dimensions | Tiles | Belt terminal tiles | Output/min |
| --- | ---: | ---: | ---: | ---: |
| [12 independent furnaces](../build/tracks/iron12-local.txt) | 60 × 3 | 180 | 24 | 450 plates |
| [12 furnaces, separate belts](../build/tracks/iron12-separate.txt) | 36 × 7 | 252 | 2 | 450 plates |
| [12 furnaces, one mixed belt](../build/tracks/iron12.txt) | 36 × 5 | 180 | 2 | 450 plates |
| [12 furnaces, two facing rows](../build/tracks/iron12-two.txt) | 18 × 10 | 180 | 2 | 450 plates |
| [13 furnaces, partial repeat](../build/tracks/iron13.txt) | 21 × 10 | 210 | 2 | 487.5 plates |
| [24 furnaces, both lanes full](../build/tracks/iron24.txt) | 36 × 10 | 360 | 2 | 900 plates |
| [25 furnaces, three tracks](../build/tracks/iron25.txt) | 27 × 15 | 405 | 6 | 937.5 plates |
| [25 furnaces, two paired tracks](../build/tracks/iron25-pairs.txt) | 21 × 20 | 420 | 4 | 937.5 plates |
| [Science, short arms](../build/tracks/science4-short.txt) | 12 × 7 | 84 | 2 | 36 packs |
| [Science, single row](../build/tracks/science4-single.txt) | 12 × 6 | 72 | 2 | 36 packs |
| [Science, facing rows](../build/tracks/science4.txt) | 6 × 10 | 60 | 2 | 36 packs |
| [One circuit unit](../build/tracks/circuits1.txt) | 9 × 11 | 99 | 3 | 180 circuits |
| [Two circuit units](../build/tracks/circuits2.txt) | 18 × 11 | 198 | 3 | 360 circuits |
| [Three circuit units](../build/tracks/circuits3.txt) | 27 × 11 | 297 | 3 | 540 circuits |
| [Four circuit units](../build/tracks/circuits4.txt) | 36 × 11 | 396 | 3 | 720 circuits |

All use normal quality and no modules. Iron uses electric furnaces. The
science and circuit examples use assembling machine 2s. Science takes gears
and copper plates on opposite lanes. Circuits take iron and copper plates.
The three- and four-unit circuit examples use fast belts. The others use
yellow belts. A terminal counts one physical tile even when both lanes
have independent supply contracts. Each input is metered at its specified
rate. Extra input on a mixed supply and collection belt can reach its far end.

## How to read a track

The [search](../factorio_eda/structures/tracks.py) takes isomorphic graph
occurrences, enumerates machine contacts and assigns exterior taps to near
or far rails. Two facing rows reverse the required reach for the second row.
Each arm must still reach its machine and fit its throughput budget.
Enable `--shared-pickups` to try two filtered ingredients on one arm,
including long arms if `--long-handed` is enabled.

The track inspector shows **planned** flow after each repeat. At seam 0
the belts carry the requested input. At the last seam they carry the product.
The engine measures the external terminals. An inserter can take the same
ingredient from either lane, so actual interior lane splits can vary.

Each candidate's `track` field records its per-track height, horizontal
period, rows per track, number of parallel tracks, units per track, empty
slots and exact lane reservations at every seam. The full-period capacity
bound only applies to the given cross-section. The search checks discrete
lane assignments, recomputes power, and keeps alternatives with different
areas and terminal counts. It can miss legal designs due to placement and
beam limits. Power poles can vary between repeats.

Tracks use straight, eastbound surface belts. Parallel tracks expose
independent terminals. The footprint includes all local belts, inserters
and poles. Joining those tracks to a common supply or sink, providing
electricity and fitting them to the original map remain external work.
