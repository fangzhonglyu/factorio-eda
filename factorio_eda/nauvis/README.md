# Nauvis · Six sciences

Use Factorio 2.1.25 with Space Age enabled. Copy **Nauvis-Science.zip**
intact to the saves directory and load it. The factory starts empty with
research unlocked and external electricity. Six counters collect finished
science at the original eastbound belt endpoints. The speed buttons help
during startup. The collection script supplies no items.

## Belt factory

Open **index.html** beside **site.png** if the render is available. Select a
smelting row, then a furnace bar to inspect its pickup, crafting and output
conditions. Use **Plastic and petroleum** to inspect the shared chemical
header. The graphics toggle switches between the schematic and render.
**Flow** shows the direction of travel on each belt and dashed lines
between paired underground ends. **Gaps** colors tiles farther than
three tiles from a production machine, even across belts and poles.
Select a beacon to highlight its receivers. Its marginal speed is the
sum of changes in their speed bonuses if that beacon were removed,
accounting for overlap. A machine in range may be idle or blocked,
so this figure describes potential speed only.

Select a connection in **Local belt routes** to follow it between banks.
The default benchmark uses normal-quality equipment and speed modules,
turbo belts, underground crossings, splitters, long arms, bulk inserters and
direct transfers. The drill positions come from the surveyed ore and the
required belt loads. Copper wire feeds circuit machines directly. Some
copper plates feed wire machines directly and iron furnaces feed steel
furnaces directly. Neighboring chemical plants share headers and parallel
belt runs. Underground pipes cross the solid feeds.

The map is peaceful seed 77 with 3× frequency, size and richness on the
four solid resources. Oil has 3× frequency and size and 6× richness.
Trees and rocks are cleared at construction. The unbuilt world and map
exchange string accompany the save. For a blueprint-only build, align the
offshore pump at (73.5, -31.5) and the pumpjacks with the oil field.
Supply electricity and drain all six belts. The test power source and the
collection script are outside the blueprint. No logistic fleet is needed.

## Extraction and floorplanning

**Floorplan** can pin the factory center to an integer world tile. An even-size
window uses its eastern or southern central tile. Moving this center translates
automatic output pins. Inputs default to the west of the production window.
Explicit `inputPins` and `pins` keep their absolute coordinates. Each input
reserves five tiles along its eastbound approach and one tile on each side.
Studio checks the site in the first Floorplan preview. If terrain or a
reserved approach blocks it, Studio uses the nearest clear center by default
and displays the adjustment. Disable **Use nearest clear center if blocked**
to require the exact tile.

Existing miners reserve all compatible ore tiles in reach, including across
chunk boundaries. Pumpjacks reserve their wells. Discovery compares the
remaining drill and well capacity with demand including 18% reserve, before
assigning collectors. A shortage can be addressed with more land or an
external supply in Planning.

**Floorplan** measures each patch before considering demand or the production
window. Its drill previews are provisional. **Placement** uses the cached
tracks to reassign mining rows around the actual production equipment,
splitters, pipe headers and output approaches. Feasible assignments remain
stable unless a substantial reduction in feeder cost is available. Width
and height are tile counts. Density is a target used to size the window
and adjust row spacing. Its default is 80%.

To inspect a survey independently of any requested products, run this from
the repository root, substituting the path to your survey as needed.

```sh
python -m factorio_eda.nauvis.belts.extraction build/map-survey/78/terrain.json \
    --output build/extraction-78.json
```

Use `--resource iron-ore` to restrict the report to a mineral. The report
groups eight-connected tiles by mineral, excludes water, cliff and enemy
keepouts, and rejects foreign ore anywhere in a drill's mining reach.

**Mixed** is the staged default. Two interval dynamic programs maximize
nominal throughput within the following family of layouts.

1. Along each possible belt centerline, a run uses facing pairs of one
   drill type, the fastest allowed modules and three launch tiles. The
   number of pairs is capped by the throughput of one belt lane. For each
   prefix, the solver either leaves its last tile empty or ends one legal
   run there and adds the best preceding prefix, leaving a one-tile gap.
   An 11-tile strip can combine big and electric runs on the same centerline.
   A 7-tile strip holds electric runs.
2. Across the patch, the same recurrence chooses the best set of parallel
   strips of either width with a shared one-tile gap. The solver compares
   both axes and keeps the higher throughput.

Each recurrence covers every possible final interval in its prefix, giving
an exact maximum for these strips given earlier patch reservations. For
example, an unobstructed 11×30 strip with ore under every drill fits four
big pairs, a gap and one electric pair. At full speed this yields 3,750/min
across two runs, compared with 3,600/min using only big drills. Different
patches are processed sequentially, so nearby patches can affect one another.
Arbitrary mixed orientations and a mix of drill sizes on one continuous
run are outside this model. Actual delivery depends on routing, downstream
demand, power and depletion.

**Electric only** restricts the assignment. **Mixed** can combine both
sizes. If a mixed layout cannot supply an individual feed, the planner
also checks single-type alternatives. Research and module caps apply to
both peak calculations and the active subset. Earlier checkpoints retain
their big-only or automatic comparison settings.

The JSON retains the big-only layout at the top of each patch and includes
`electricLayout` and `mixedLayout` with their respective capacities. Positions
use `[x, y, direction]` with quarter turns clockwise from north. Mixed drill
positions append a footprint width of 3 or 5, as do mixed track records.
`coverage` is the share of the initial ore quantity within reach, counted
once per tile even when mining areas overlap.
Full-layout costs count drills, speed modules and collector
belts. The selected cost includes splitters and undergrounds where installed.
Power distribution and routes to consumers are priced later.

**Maximum capacity** prioritizes fewer installed drills. **Resource
efficiency** compares module combinations and construction inputs, including
the cost of extra drills and an estimate of the belts needed to reach
production. An extra lightly boosted drill can cost less than buying higher
tiers of modules for a shorter row. Both modes reserve 18% headroom.

The assignment matches individual demands to disjoint, variable-length
segments of the peak layouts. A pair of consumers can share a splitter or
take independently supplied rows. For each mineral the search enumerates
all splitter choices for up to eight two-way feeds. With more feeds it
compares fully shared, fully separated and single-split variants. The
checkpoint marks these bounded cases with `boundedAssignment`. Oil wells
and water intakes attach during fluid routing.

## Studio refinement

Every refinement run starts from the routed checkpoint. The final layout
passes the material connectivity checks before it is priced and saved.

* **Clean up connections** trims unused belts and pipes while preserving
  required endpoints, fixed equipment and ports. It also groups equal-length
  paths toward the production core and neighboring runs. The belt alignment
  pass preserves terminal headings and tunnel locations and rejects extra turns.
* **Downgrade equipment** compares unlocked assembler and speed module
  tiers on eligible single-consumer rows. Each changed machine must meet
  its share of planned output with the sizing margin, and the row must
  still meet its total requirement. Productivity modules, fixed modules,
  directly coupled rows and beaconed smelters keep their existing constraints.
  The compiler uses normal-quality items. The rate check uses calculated
  capacity, so use the in-game test to check actual delivery.
* **Solar + storage** adds a solar field and accumulators within
  the loaded area and includes them in the construction bill and blueprint.
  A solar build uses its own grid during testing. With generation off,
  the test save supplies external electricity and the blueprint needs
  a connection to a live grid.

Solar sizing estimates simultaneous active draw, including inserter motion,
module consumption and beacon effects. The planner reserves 10% extra
capacity, budgets 70% of peak panel output over a full day and stores
71 seconds of peak production for dusk through dawn. These assumptions
use the [normal Nauvis day and solar cycle](https://wiki.factorio.com/Solar_panel).
Clear land and unlocked solar and accumulator research are required.

## How to read the numbers

Each bank contains one recipe or a pair linked by direct insertion. The
placer uses simulated annealing over ordered groups of rows, swapping
and relocating banks, moving rows, reflecting dry banks and shifting them
within available space. It scores both input and output coordinates, travel
distance, item rates, bend penalties and space. The refinery shares a
reserved corner of the production rectangle with the other fluid rows.
Splitters take off directly from output belts.

Each consumer is matched to a producer tap by minimum-cost assignment.
A direction-aware router then allocates the actual tiles. Contested
connections are ripped up and rerouted using the accumulated congestion
cost of surface tiles and buried spans. An underground exit must pair with
the correct entrance within turbo belt reach. Rows use local gaps for
medium poles. The power pass connects them with copper wire and adds
relays only where necessary.

The planner enumerates beacon positions and speed-module tiers for
single-sided smelters. It allows shared beacons between directly inserting
pairs, prices the modules in the receivers and keeps a full nominal belt
budget when taking credit for productivity in the receiving bank. After
routing, it checks free 3 × 3 sites. An additional beacon must lower net
material cost and reduce local module costs on at least two receivers.

**construction.json** contains the equipment and installed modules.
The raw inputs expand conventional recipes using fractional batches
and no productivity bonuses in the construction supply chain. Heavy
oil, light oil and petroleum gas are priced together through advanced
oil processing and cracking. The cost metric weights one unit of each
mined solid and one unit of crude equally. Water is itemized separately.
This excludes electricity, running inputs, imports between planets
and infrastructure used to manufacture the construction kit.

The default balanced score in **flows.json** adds production area,
five times the largest empty rectangle, one quarter of routed area,
interbank travel in tiles including buried spans, three times belt
entities, eight times underground pairs and raw cost divided by 200.
It also counts each tile beyond three tiles from a machine and adds
0.04 times its squared excess distance in tiles. Distance uses the
larger horizontal or vertical offset to the nearest machine footprint.
The production rectangle includes beacons serving production machines.
Mine-only coverage counts in the whole-site footprint.

Use `--objective materials` to rank on raw cost alone or `--objective area`
to rank on production area. Balanced score breaks ties. All three use
the same bounded placement and route search. With `--verify` the compiler replays designs in rank order until one
meets the required rates. The replay log in **flows.json** records rejected
choices. Lower static cost does not establish throughput.

The mine collectors load both lanes. A single-sided output row places on
one lane, so its unstacked turbo capacity is 1,800 items/min even though a
whole belt carries 3,600. The smelter search applies the game's beacon
profile to each furnace. Other arm capacities are estimates. The sizing
pass uses nominal ingredient flows and only adds productivity modules in
available slots where the projected yield covers the assigned demand.
Throughput measurements include actual bonuses. Nominal branch rates
may therefore exceed the steady demand for some inputs.

Splitters can send too much material to the nearest branch while long
belts fill. On shared intermediate lines a pulse-reading takeoff belt and
three local combinators limit the branch to its budget. One scales item
pulses by 3,600 ticks/min. An accumulator subtracts the rate allocation
each tick. A decider bounds idle credit. On two-way splits the large branch can take
remaining supply. Meters require room for three adjacent combinators. All of these devices and their wiring are physical
blueprint entities. The Lua harness observes the machinery and drains
only the final outputs.

**flows.json** records transport demands, direct links, tunnel counts
and the six beaconed smelting rows. The first furnace is at the feed end.
Each furnace entry includes actual completed crafts per minute and the
fraction of observations with an empty pickup, missing ingredients or a
full output. These conditions differ because machines hold inventory.
Input consumption and output production use completed crafts multiplied
by recipe quantities. They are distinct from the six terminal counts in
**report.json**, which are items actually collected from belts.

For signoff every science must reach 60/min in every one of minutes
9–12. This is a finite cold-start test. The search uses site-specific
bank windows and resource corridors. It does not establish minimum area,
arbitrary-seed support or indefinite supply.

## Reproduce

Run `make technology` and `make verify-nauvis` with a C++17 compiler installed.
The placement kernel is built locally using g++ or CXX.
The shorter `make nauvis` checks startup only. To render with Firefox, use
`tools/fetch-nauvis-art.sh` once and `make render-nauvis`. The static render
uses sampled terrain, prototype offsets, [Wube demo sprites](https://www.factorio.com/download)
and a [wiki illustration of the big mining drill](https://wiki.factorio.com/Big_mining_drill).
Express art represents the turbo belt family. Wire detail, animation states
and terrain transitions are approximate. Use the save to see moving items.
Run `make optimize-nauvis` for the construction objective and use
`make render-nauvis NAUVIS_PLAN=build/nauvis-materials` for its render.

Older robot-based runs are available only through the legacy Make targets.
Those archives need the logistic robots listed in their own reports.
