# Compare local transport choices

With the technology library built, generate candidates from any mapped
checkpoint. Select the switches separately to isolate an effect, or use
`--advanced` for all three.

```bash
conda activate factorio-eda
python -m factorio_eda discover build/technology/base/library.json \
    build/checkpoints/synthesized.json --advanced --variants 8 \
    --output build/advanced
```

The [transport comparison](../build/transport/index.html) includes ten
automatically generated layouts. Pick a checkpoint to inspect its connections
and copy its import string. The examples require external power, metered inputs
and clear outputs. The footprint includes the local power poles and transport
entities. It excludes the external feed, collection and power generation systems.

- `make transport` builds the ten checkpoints, strings and an unmeasured viewer.
- `make verify-transport` rebuilds them and runs each blueprint in a clean
  Factorio world. It measures three one-minute windows after a one-minute
  warmup and records [the complete results](../build/transport/comparison.json).
- `make verify` runs the main suite independently, including static tests of
  the extended search. It does not repeat these ten longer simulations.

## Results on Factorio 2.0.77

All cases use normal-quality assembling machine 2s with no modules or research
bonuses. The [benchmark](../benchmarks/transport.py) supplies only the requested
production graph, equipment constraints and feature settings. It keeps candidates
covering the entire graph, so a partial solution cannot win by using fewer tiles.

| Import string | Footprint | Tiles | Long arms | Tunnel pairs | Mixed belts | Output/min in each window |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Science, surface](../build/transport/surface.txt) | 5 × 7 | 35 | 0 | 0 | 0 | 9 |
| [Science, long reach](../build/transport/long.txt) | 3 × 8 | 24 | 1 | 0 | 0 | 9 |
| [Science, two input lanes](../build/transport/dual.txt) | 3 × 7 | 21 | 0 | 0 | 1 | 9 |
| [Science, compact](../build/transport/compact.txt) | 3 × 6 | 18 | 2 | 0 | 1 | 9 |
| [Four assemblers, surface](../build/transport/array-surface.txt) | 25 × 5 | 125 | 0 | 0 | 0 | 36 |
| [Four assemblers, crossings](../build/transport/array-tunnels.txt) | 13 × 9 | 117 | 0 | 2 | 0 | 36 |
| [Four assemblers, compact](../build/transport/array-compact.txt) | 6 × 12 | 72 | 8 | 0 | 2 | 18 + 18 |
| [Circuits, compact](../build/transport/circuits-compact.txt) | 9 × 11 | 99 | 0 | 0 | 1 | 180 |
| [Circuits, all three features](../build/transport/circuits-combined.txt) | 13 × 9 | 117 | 2 | 2 | 2 | 90 + 90 |
| [Four circuit units, express belts](../build/transport/circuits-row.txt) | 36 × 11 | 396 | 0 | 0 | 1 | 720 |

The combined circuit candidate is selected specifically to exercise all three
features. The smaller circuit candidate has one output. Each delivers the same
total rate. A floorplanner can prefer two exits if the downstream consumers
are far apart.

## Shared pickups and mirrored pairs

Run `python -m benchmarks.transport --pickups --simulate` with both technology
libraries installed. The [viewer](../build/cell-study/index.html) and
[measurements](../build/cell-study/comparison.json) cover the eight additional
cases below. Each output rate was measured in three successive one-minute
windows after a one-minute warmup on Factorio 2.0.77. The test fixture meters
inputs at the cell boundary and empties the output belts. Rows use normal
quality unless marked rare.

| Import string | Footprint | Tiles | Belt terminal tiles | Output/min in each window |
| --- | ---: | ---: | ---: | ---: |
| [One shared pickup](../build/cell-study/shared.txt) | 3 × 5 | 15 | 2 | 9 packs |
| [Mirrored pair](../build/cell-study/pair.txt) | 9 × 3 | 27 | 2 | 18 packs |
| [Four straight copies](../build/cell-study/inline.txt) | 20 × 3 | 60 | 8 | 36 packs |
| [Two mirrored pairs](../build/cell-study/folded.txt) | 18 × 3 | 54 | 4 | 36 packs |
| [Opposing inputs](../build/cell-study/opposed.txt) | 13 × 6 | 78 | 3 | 36 packs |
| [Continuous input and output belts](../build/cell-study/through.txt) | 12 × 7 | 84 | 2 | 36 packs |
| [Fast circuit row](../build/cell-study/fast-row.txt) | 36 × 11 | 396 | 3 | 720 circuits |
| [Two mirrored pairs, Space Age](../build/cell-study/rare-pair-row.txt) | 18 × 3 | 54 | 4 | 36 rare packs |

The optional `--shared-pickups` search tries two incoming materials at the same
site. They must share a machine, direction and pickup tile. The fast inserter
needs two filter slots and enough capacity for the sum of both rates. The
blueprint carries both exact item and quality filters. Each science assembler
reserves 18 items/min on its input arm and 9 on its output arm. A 3 × 3
assembler, an adjacent arm and a belt require at least 3 × 5 tiles in this
model. Sharing the input arm frees space for a pole within that bound.

In the 18 × 3 row, the assembler origins are at x = 0, 6, 9 and 15. Two
machines face a common input, pole and output. The next pair touches the
backs of the first. Supply northbound belts at x = 4 and 13 along the bottom
edge, counting from zero. Each needs 18 copper plates/min on the west lane
and 18 gears/min on the east lane. Collect 18 packs/min at each top outlet.
The rare case uses rare ingredients with normal machines. It tests quality
preservation without upgrading the ingredients.

The 54-tile choice requires two mixed feeds and two outlets. If the map
offers only one mixed feed and one outlet, the 84-tile option meets those
constraints at the same rate. The footprint excludes upstream mixing, splitting,
power generation and downstream collection. Choosing among these cells still
requires routing the external connections on the actual map.

## Why dedicated arms require 18 tiles for one science assembler

Consider one 3 × 3 assembler, a dedicated arm for each of its two ingredients
and its product, belt terminals and at least one in-cell power pole. One
dimension must accommodate the assembler, an arm and a belt, hence at least five
tiles. The other dimension must be at least three. The only possible rectangle
below 18 tiles is therefore 3 × 5, up to rotation.

In that rectangle all arms must be on one face. Only adjacent, short arms can
reach an external belt within the remaining two rows. The three bases use all
three positions on the adjacent row and their three distinct contact tiles fill
the next row. No tile remains for a pole. The generated 3 × 6 cell attains the
lower bound. An externally powered neighboring cell, one arm serving multiple
ingredients, or another machine choice would change this argument.

In the compact example, feed nine copper plates/min on the **right** lane of
the eastbound top belt. Collect science packs from its **left** lane. Feed
nine iron gears/min on the short westbound belt below. The two long arms reach
the upper belt. The separate dual-input example uses the left lane for gears
and the right lane for copper on the same eastbound input belt.

## How the search works

- `--long-handed` adds two-tile pickup and drop positions for external taps.
  The base remains beside the machine. Intervening tiles can carry a live belt.
  The search reserves at most 60 items/min per long arm and 120 per fast arm.
  Lowering `--arm-rate` also caps long-arm reservations. These are planning
  assumptions. Actual throughput depends on the handoff geometry.
- `--dual-lane` assigns a material and quality to each reserved lane of a run.
  Perpendicular drops constrain the far lane. Input pickups can use either
  lane and receive exact item and quality filters on mixed runs. A run may
  carry an ingredient and product in the same direction on opposite lanes.
  Shared tiles have explicit lane assignments in the checkpoint and catalog.
- `--underground` uses the chosen belt's matching tunnel tier. The router
  checks both ways to cross a conflicting track, skips obstructed intervals,
  and reserves both mouths. Its conservative model keeps terminals and arm
  access on ordinary belt tiles. Opposing ports cannot split one machine's
  parallel arms into two copies of the same demand.
- Repetition transforms arm reach and facing, then the router resolves lanes,
  crossings, power and capacity on the entire finite array. The express row
  has a nine-tile pitch. Supply 1,080 copper plates/min on the upper belt and
  720 iron plates/min on the left lane of the lower eastbound belt. Collect
  720 circuits/min on its right lane. The express layout uses a single copper
  lane. The fast layout supplies 540 plates/min on each of two lanes at the
  same tile. Each fast lane has capacity for 900 unstacked items/min.
  The router groups parallel arms by machine and tries the lighter lane first,
  backtracking over up to 1,024 distinct load states. The internal lane
  reservations describe planned flow. Inserters can pick the same material
  from either lane in play, so the engine measurements cover boundary rates.

The search is bounded. It explores straight local runs and alternative
crossings with a finite routing budget. Mixed-tier weaving, arbitrary internal
turns, splitter networks, shared direct-insertion arms and unbounded periodic
optimization remain outside this search. Apart from the stated lower bound,
the measurements demonstrate feasible designs, without certifying global
optimality.
