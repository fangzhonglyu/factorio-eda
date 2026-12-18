# Sequential benchmark for the former fixed bus

This document describes the archived fixed-bus layout. The [current compiler](../../factorio_eda/nauvis/README.md) places and routes local belt connections directly. `make audit-sequential` still compares against the archived layout in build/nauvis-belts.

The immediate goal is a one-way compiler in which each physical pass can be
tested independently. Give competing implementations identical inputs,
materialize their outputs and compare the cost of the finished designs.
No downstream pass changes an earlier decision during a run.

## What the six-science run actually does

There are two placement paths in the repository. The small-map
[floorplanner](../../factorio_eda/floorplan/place.py) seeds macros using their
neighbors and anneals poses using pin distance, obstruction and congestion.
Its [router](../../factorio_eda/floorplan/router.py) searches directed paths and
charges for turns and tunnels. It has restrictions on fanout, fluids and
branch ratios. The seed-77 [belt compiler](../../factorio_eda/nauvis/belts/__init__.py)
uses a different placer and router. Results from one path do not demonstrate
the capabilities of the other.

* **Mapping** builds concrete producer and consumer relationships, with
  rational rates. It folds selected single-input predecessors above a lane
  threshold and partitions demands into banks. It commits to one mapping.
* **Placement** reads these connections to order the banks, enforce spacing
  at takeoffs and prefer finishing a producer's outstanding consumers. It
  fixes two row fronts and a central corridor. For each of 160 orderings it
  scores total vertical span plus five times the northern extent. It gives
  a horizontal run exclusive use of its elevation across the bus even when
  two runs could use disjoint intervals. It reserves a gap for substations
  before any pole sites have been tried. Price, actual horizontal runs,
  underground pairs and the final production area are absent from that score.
* **Track assignment** sees a source and all destinations of each shared
  trunk. The default chooses the closest currently legal column in sequence.
  The experimental alternative also considers moves and pair exchanges
  that reduce the sum of lateral distances. The corridor has 15 columns at
  five-tile pitch. Each fixed mine connection must remain on its column.
* **Detail routing** follows those decisions. A horizontal run has fixed
  endpoints and no freedom to change elevation. Its dynamic program charges
  zero for surface steps and `50 + span` for an underground pair. It tends
  to avoid pairs and shorten excavations. It does not minimize the number
  of surface belts. Vertical trunks, belt branches and the science returns
  are constructed separately.
* **Power** is closed after routing. The normal Nauvis path only selects
  substations. A cheaper 1 × 1 alternative cannot win because this pass
  never sees one. The smaller-map structures pass does search free sites
  inside a footprint for its selected pole prototype.

These decisions explain how a connected and operating factory can still
occupy a great deal of land. Changes to the seed budget alone cannot
change the two row fronts, the corridor topology or the power policy.

## Controlled experiment implemented here

The [track assignment interface](../../factorio_eda/nauvis/belts/channels.py)
exposes immutable producer and consumer taps with coordinates, rates and
fixed mine connections. The two assignment functions only return columns.
The builder checks assignment completeness, the fixed connections and
overlap before constructing belts. This interface describes the current
bus. The general physical netlist below remains proposed work.

The placement screen now sweeps the complete intervals including the
two-tile clearance at the ends. Sampling only the original ends missed
conflicts inside a clearance gap. On the archived survey, seven orderings
previously passed the estimate. Only four fit the actual 15-track budget.
This bound applies to the current topology.

The [benchmark](../../benchmarks/sequential.py) builds both assignments for
each surviving ordering. It checks that the two runs have the same machines,
inserters, beacons, extraction, outputs and cycle rates. It rebuilds control
wiring, fluid connections and power. Its independent trace checks the
realized item paths. It reports separate static and engine-qualified Pareto
frontiers over core area, routed area, belt entities, underground pairs and
splitters. A row is dominated if another row is no worse on all five
measures and strictly better on at least one. Unmeasured designs never enter
the qualified frontier. The original design remains the baseline for this audit.

All runs below use peaceful **map seed 77**. The seeds in the table vary
the placement order only. Total belt entities count each surface belt,
each underground mouth and each splitter once.

| Placement | Track assignment | Surface | Pairs | Splitters | Total | Core tiles | Routed tiles | Lowest packs/min |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 18 | Greedy reference | 8,832 | 299 | 35 | 9,465 | 55,552 | 71,841 | 63 |
| 18 | Shorter laterals | 8,803 | 292 | 35 | 9,422 | 55,552 | 71,841 | 63 |
| 106 | Greedy | 8,996 | 307 | 35 | 9,645 | 56,637 | 72,996 | — |
| 106 | Shorter laterals | 8,946 | 290 | 35 | 9,561 | 56,637 | 72,996 | 57 (failed) |
| 126 | Greedy | 8,730 | 286 | 35 | 9,337 | 56,420 | 73,227 | — |
| 126 | Shorter laterals | 8,720 | 281 | 35 | 9,317 | 56,420 | 73,227 | 62 |
| 131 | Greedy | 9,268 | 327 | 35 | 9,957 | 58,156 | 75,075 | — |
| 131 | Shorter laterals | 9,251 | 330 | 35 | 9,946 | 58,156 | 75,075 | — |

Four observations matter for the redesign.

1. At fixed placement 18, exchanging the gear and transport-belt trunks,
   then the steel and iron trunks, removed 29 surface belts and 7 pairs.
   No production area was saved. This isolates a routing loss.
2. The placer ranks 18 ahead of 126 by 4,168 to 4,181. The latter can save
   further belts at the expense of land. An explicit area budget or
   construction preference is needed to choose between them.
3. At placement 131, reducing lateral distance **increased** tunnel count.
   Keep that case as a test against mistaking a proxy improvement for an
   improvement on every objective.
4. Placement 106 with shorter laterals reached the static frontier. It
   delivered 57 production science packs in minute 9. The four-minute average
   of 66.75 would have concealed the failure. The verified frontier therefore
   contains only the fixed-row reroute (`build/sequential-audit/fixed-rows/index.html`)
   and placement 126 (`build/sequential-audit/shorten-126/index.html`).

Use `make verify-bus-reference` to regenerate the measured reference. `make audit-sequential` evaluates the eight routes and checks
existing measurements against reconstructed plans. `make verify-sequential`
also runs Factorio on the fixed-placement alternative and static frontier.
The threshold is 60 packs/min on each of six belts in **each** of minutes
9–12. See the machine-readable comparison (`build/sequential-audit/comparison.json`).
A failed exploratory replay is recorded and excluded. Verification requires
a passing fixed-row reroute. The search is bounded and establishes no global optimum.

## Proposed pass contracts

One pass may evaluate many candidates internally. Its output is a frozen
checkpoint. A bounded set of distinct checkpoints may proceed in parallel
through the remaining passes. Ranking completed runs requires no rerouting
callback into placement. Keep the current verified generator as a control
until replacements pass the same tests.

| Pass | Decisions it owns | What the next pass receives |
|---|---|---|
| Balance | Recipe flows, byproducts, quality, resource budgets | Per-material production and consumption with exact units, map, keepouts and fixed terminals |
| Map the netlist | Shared versus local intermediates, splitting high loads, direct-insertion groups | Alternative connected groups and multi-terminal nets with a rate per sink, including fluid ports and fixed extraction obligations |
| Generate cells and arrays | Integer machine counts, beacons, arm reach, lane sharing, pipe drops, local power and repetition | Legal variants with exact tile masks, orientation and seam rules, accessible pin alternatives, internal routes, bill and capacity |
| Place | Select compatible variants, orient and locate groups, pack neighbors, reserve only justified routing space | A frozen placement and transformed pins for every net, including usable approach sides and remaining lane demand |
| Route | Branch topology, track assignment, lane use, crossings, splitters and external power connections | Explicit physical paths, equipment and cost, or a failure identifying blocked nets and resource limits |
| Check and rank | Validate and measure the realized design | Feasible alternatives ranked by declared physical objectives, with measured delivery windows separate from predictions |

Reuse the existing [Design checkpoints](intermediate-representations.md),
[structure search](structures.md), [repetition checks](periodic.md) and
[cover selection](composition.md) where they express these contracts.
Extend the adapters for the large map's fluids, beacon coverage, unequal
fanout and site-bound extraction. Do not silently approximate unsupported
objects as empty tiles, unlimited-capacity nets or bounding rectangles that
make legal shared seams inaccessible.

## Implementation order and acceptance tests

1. **Give placement a complete netlist.** Hold the current machine counts,
   interfaces, mine geometry and endpoints fixed. Represent each source
   once with its sink rates, quality, direction, lane options and actual pin
   coordinates. Include the oil and water connections and the six returns.
   Seed neighboring groups by connectivity and try translation, rotation where
   legal, swaps and compaction. Charge a shared path once until it branches.
   Estimate trunk and approach lengths, directional cut demand, crossing
   pressure and the enclosing rectangle. On a crossed-neighbor fixture,
   changing only the sink bindings must change the preferred placement.
   Compare estimated and realized costs across all candidates, including
   failures. Keep the two-sided bus as one placement family.
2. **Make cell cost real before placement.** Try small and medium poles in
   free inserter sites, plus substations when they can amortize their cost.
   Check power coverage, wire reach, the neighboring repeat and the sites
   needed for belt and pipe escape before accepting a tighter pitch. Charge
   a shared beacon, header or pole once. Test a dry array that can close power
   without a gap, a case in which the gap is necessary, and a mixed-fluid
   array with compatible shared headers. Compare complete arrays at equal
   delivered rate, including boundary and utility tiles.
3. **Replace the distance-only routing objective.** With placement frozen,
   compare local branches, shared trunks and direct runs. Allocate capacity
   per directed lane and test the full underground pairing. Allow unrelated
   connections on disjoint portions of the same row. Rank physically
   realized alternatives by surface belts, pairs and splitters. Track turns,
   pole bridges and control devices separately. Use small exhaustively
   enumerable channel cases to measure optimality gaps. Preserve the
   placement-131 counterexample and require a Pareto comparison on the real
   map before replacing the reference.
4. **Expand synthesis alternatives.** Run shared, local and partially
   duplicated production through the same frozen downstream passes. Compare
   copper cable delivered on belts with local direct insertion at the same
   science output. Reject a design if it strands an input, overloads a lane,
   breaks a fluid connection or fails a delivery window.

Every comparison must identify the input checkpoint, variable pass,
algorithm, seed, search budget, rejection stage and physical measures.
Use production and routed bounding areas alongside the entire site and a
construction bill. Occupied share is diagnostic. Adding unnecessary equipment
can increase it. Only consider feedback between passes once these individual
experiments show where one-way decisions are still causing losses.
