# Routability and local repair

After placement, the compiler knows the actual transport pins, material assignments,
obstacles, local belts, underground spans and electrical footprints. It records a
forecast before running detailed belt routing. Changing a floorplan or moving an
output invalidates that forecast.

## Reading the forecast

- **Forecast** runs a bounded first routing pass in actual pin order, with
  direction, pole reservations, surface obstacles and same-axis tunnel conflicts.
  Expensive nets fall back to a search across 8 × 8 tile regions. The inspector
  reports how many nets were probed in detail. This estimate is used for placement
  ranking and can miss conflicts involving approximated routes.
- **Actual** counts each exposed belt and every buried tile between tunnel
  mouths, including both ends, once for each current route. Capacity counts
  open surface tiles plus blocked tiles that can be crossed by each underground
  axis within the belt's reach. Counts are divided by bin pitch for display.
  A load ratio above one indicates local pressure against this estimate.
- **Difference** shows actual load minus forecast. **Conflicts** keeps the
  history of contested positions across rounds, even after the overlapping routes
  have been fixed. Each reroute replaces the old path in the actual view.
- **Travel** in the forecast includes endpoints and ignores detours. The final
  travel measurement includes turns and underground travel.
- **Power** checks every electric footprint against the supply radius of a
  medium pole. Tight loads have at most one row's worth of free sites. Protected
  tiles are shared candidate pole locations for constrained beacons and drills.
  The power pass can select different locations once the belts are known.
- **Pins** are checked for obstruction, duplicate locations, direction,
  incompatible adjacent materials and local escape or landing space.

Congestion is a ranking signal. A hotspot may resolve through a longer route,
and a clear forecast can still hide a directional conflict. Forecasts describe
geometric routing demand in tracks. They do not predict item delivery rates,
power production or a connected pole network.

## Repacking from the forecast

Enable **Reduce routing congestion** in Placement to try up to three more
annealing runs for each seed. The solver charges for covering the twelve most
contested or overloaded regions with rows and terminal columns. It first tries
the configured spacing, then tests one extra tile between shelves and finally
one extra tile in both directions. Each trial starts at the same floorplan,
keeps all interface pins fixed, rebinds extraction and computes a fresh forecast.

The chosen trial must improve forecast pressure without increasing overloaded
regions, contested positions, peak demand, blocked terminals or uncovered loads.
It must also probe at least as many connections in detail. When no eligible
improvement is found, the original placement is retained. The inspector shows
the changes for the selected candidate.

## Bounded edits

The first placement legalizer can move a dry row by up to three tiles inside
its placement window. Provisional drill sites influence wirelength while
terrain and pinned outlets are fixed. Once extraction has selected the actual
drill positions, a second pass uses the physical row emitter on a scratch grid.
That pass checks machine footprints, splitters, paired lanes, beacon sockets
and terminal escapes. It can reverse a feed or output, reflect a row or slide
it along the same shelf, with at most three passes. Wet banks stay aligned to
their headers and user output coordinates remain fixed. The compiler checks
every pin for double booking before accepting the placement checkpoint.

With routing repair enabled the compiler rejects blocked pins and stranded
electrical loads before detailed search. It protects scarce power sites and can
exchange compatible output taps on one producer when an initial path fails.
If congestion stalls, a local search can lift a disputed interval and splice
in a new route with both tails fixed. The local search protects neighbours'
surface tiles and tunnel spans. Each candidate gets at most 28 splice attempts.
When two routes keep competing, the router can also lift one neighbouring belt
and reroute all three connections in priority order. It only keeps this edit
if the full group reconnects without conflicts.
The routing retry setting limits congestion rounds after the initial pass.
With repair enabled, 30 rounds without fewer conflicts end the search early.

Refinement works on a copy of the routed checkpoint. It shortens routes and
checks actual surface occupancy again. For a load with no pole site, it first
tries a short underground pair on a straight belt. It can then try a small
detour that avoids the desired pole location. Refinement permits up to 32
site repairs and six detour attempts. The compiler then adds branch controls,
optimizes equipment, chooses poles and connects the grid. A rejected refinement
leaves the original routing checkpoint available for another attempt.

A rejected candidate means that the bounded search did not produce a legal
solution. Try different placement seeds, more clearance near the highlighted
locations or a different output pin. If you need to compare the effect of
repairs, rerun routing or refinement from the same upstream checkpoint with
its repair option changed.
