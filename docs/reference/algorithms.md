# Algorithm choices and experiments

These are starting hypotheses. Judge each replacement on the same problems, seeds,
iteration budgets and independent checks.

## Material balance and mapping

Use HiGHS to solve a sparse material balance. For every material and surface,
net process output plus imports and local supply must equal terminal demand,
exports and explicitly handled surplus. Bound extraction by the map. Couple crafts
per minute to integer machine counts, speed and effects. Enumerate alternatives
with different transport costs and resource constraints. Return the material graph
without forcing all instances of a recipe into one block. Expected yields support
planning for stochastic recipes. Catalytic loops need startup feasibility checks,
and surplus must have a realizable sink.

## Structure discovery

The [current pass](structures.md) uses bounded geometric enumeration on mapped
machine subgraphs. Different mappings supply the full-load and underfilled
ratios. Its local router tries both belt directions and keeps ports accessible
at the perimeter. The following steps also describe the planned broader search.

1. Select connected candidate groups using flow, fanout and potential savings from direct transfers.
2. Enumerate bounded integer production ratios and nearby underfilled alternatives.
3. Search small layouts using CP-SAT or geometric enumeration, including inserters,
   lane access, power and local routing. Reject inaccessible ports.
4. Test translations and legal reflections for repeated cells. Check neighboring
   copies together, including competition for shared infrastructure and belt saturation.
5. Keep a bounded set of alternatives by area, shape, external ports, throughput,
   utilization and internal transport. Preserve the option to split or expand an array.

## Phase 5B — periodic layout synthesis

The [periodic search](periodic.md) builds finite arrays of machine groups
before testing belt access and power. It searches orthogonal translation
vectors with a small repeating basis, including staggered and reflected
positions whose inserter reach can change across seams.

The [extended transport search](transport.md) implements these choices for
finite repeated arrays with straight tracks, two inserter reaches and matched
underground pairs. The broader search below still calls for arbitrary repeat
vectors, lane-changing junctions and mixed-tier weaving.

Search machine positions, repetition vectors, inserter types and transport
paths together. Keep alternatives that save space at a seam even if they cost
more in isolation. Derive legal moves from the selected technology library.

- **Belts.** Track both lanes relative to travel direction on every segment.
  Record material, quality and load before and after pickups, drops, merges and
  splits. Allow two ingredients on one belt, or a supply lane alongside a
  product lane. Recompute lane assignments after reflection and check turns,
  side loading, splitter filters and priorities.
- **Inserters.** Enumerate bases and orientations using each prototype's
  rotated pickup and drop offsets. A long-handed arm can reach over a near
  belt to a parallel belt. Its drop must also land inside the intended
  receiver. Reserve the base, leave intervening tiles usable and check power,
  filters and drop lane. Calibrate sustained rates against the engine by
  prototype, quality, research and pickup/drop geometry.
- **Undergrounds.** Reserve both endpoints, tier and facing. Check the
  prototype's distance limit and terrain restrictions. Allow surface equipment
  above the span, perpendicular crossings and compatible
  [belt weaving](https://wiki.factorio.com/Belt_transport_system#Braiding).
  Preserve both lanes through the tunnel. Model the accessible part of each
  endpoint for side loading. Only exposed tiles can serve inserters.
- **Cell boundaries.** Include feed-through lanes, arm reaches and underground
  spans in the interface. Expand enough neighboring copies to cover the
  longest relevant reach, even when that spans several repeats. Recompute
  actual endpoint pairings and reject unintended reconnections. Count shared
  infrastructure once.

## Phase 5C — finite arrays and acceptance tests

The [production track pass](tracks.md) handles continuous distribution and
collection, opposed rows, partial repeats and parallel tracks. It checks
the following circuit sizes in the engine. The floorplanner supports
balanced splits and two-input merges between groups. Replenishing a belt
partway along a row remains open.

Size each array with its input distribution, output collection and any
intermediate replenishment. Compare total footprint per delivered item/min,
marginal area per additional repeat and transport cost at equal output rates.
Check each terminal independently.

Use the circuit benchmark at one through four repetitions. One unit consumes
270 copper plates/min and 180 iron plates/min. With one unstacked yellow belt
lane per material, two units would demand 540 copper plates/min on a 450/min
lane even though aggregate demand equals total belt capacity. Require a new
feed arrangement or a bottleneck diagnostic.

Also test a long-handed arm reaching over a live belt, a tunnel crossing a
repeat boundary, an intervening endpoint that breaks the intended pair and
a mirrored layout that changes the drop lane. Verify the resulting arrays
in headless Factorio with metered inputs and per-terminal measurements.

## Placement and routing

The [implemented pass](floorplan.md) searches several hierarchies and
uses translation, rotation and swaps within each hierarchy. It recomputes
the placement score on each trial. The broader design below includes
additional moves, incremental updates and congestion negotiation.

Seed a hierarchical annealer from connectivity and fixed deposits. Moves include
translation, swap, rotation, reshape, split, merge, port reassignment and adding
channel space. Topology changes call the mapper to repair capacity and conservation.
Update affected nets and congestion bins incrementally, periodically checking the
incremental score against a full recomputation. Legalize remaining overlaps before
detailed routing.

Estimate directional demand across coarse cuts in transport tracks. Penalize
overflow, inaccessible ports, expected crossings, area and broken regularity.
Do not count the same local transport twice. Model underground connections as
bounded edges with legal endpoints, pairing and interference rules. They do not
provide continuous independent routing layers. Negotiate congested resources,
then use detailed search with rip-up and reroute. Check lane direction, junctions,
splitters, throughput, incompatible fluids and wire reach explicitly.

Compare a fixed topology and a topology-changing run on the two-output map.
Compare unconstrained and congestion-aware placement on the valley. Report
completion rate across seeds before comparing area or runtime of successful runs.
