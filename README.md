# Factorio EDA

This compiler turns a map and exact output demands into a material balance,
machine counts and a transfer graph. It models base-game and Space Age recipes,
including item quality, quality modules, built-in productivity and recycling.
It searches the transfer graph for repeated production cells, places equipment
within each candidate and routes local transfers. The composition pass selects
compatible cells and stitches them into larger, reusable blocks. The inspector
exports blueprints and runs selected designs in a temporary Factorio world.
The [floorplanner](docs/floorplan.md) places a hierarchy on the original map,
connects drills to the production cells, and routes belts to fixed outputs.
See the [architecture](docs/architecture.md).

## Design a factory in the browser

For a private Apple silicon migration, see [macOS setup and saved workspace transfer](MACOS.md).

Activate the `factorio-eda` environment and run `make serve` in this repository.
Open [the design workspace](http://127.0.0.1:8765/). The server binds to
loopback. On a remote machine, forward port 8765 with your editor or SSH.
Use `make serve PORT=8000` to reuse an existing forward on port 8000.
Stop any static HTTP server using that port first. See **Run locally**
below to install the compiler, engine and Space Age library on a fresh machine.

Choose **Nauvis** or **Vulcanus** when starting a factory. The **Planet**
dropdown in **Map** and **Planning** switches between their stage histories.
Targets, settings, terrain, previews and exported blueprints belong to the
selected planet. **Recent designs** groups both under one name. **Save as**
copies both planets. You can also open a cached Nauvis map or import a
stage checkpoint.

### Import or generate a map

Choose **Import a world** to search local Factorio saves by name, or drop a
save ZIP on the workspace. Studio detects the game and standard saves folder.
Use **Factorio installation** or **Change folders** to specify different paths.
Studio only reads those folders. It stores your preferences and a private
copy of the selected world under `.factorio-eda/`.

Choose **Generate a map** to start from a seed, or **Blank factory** for an
empty canvas. In an existing design, use **Map → Import** or **Map → Generate**,
then run Map to replace that planet's map.

Studio loads the area around the origin automatically. The starting area is
768 × 768 tiles on Nauvis and 448 × 448 on Vulcanus. In **Map**, click an
unloaded 32 × 32 tile chunk to load it immediately. To add a larger area,
Shift-drag a rectangle and choose **Load selected**. Drag to pan. Each request
can add up to 256 chunks within tiles −1024 to 1023 on either axis.
Loading land preserves the factory, completed stages and blueprint. Use
**Floorplan** to center the layout in the expanded area. Load connecting
chunks wherever belts, pipes or power must cross a gap.

Studio reserves the footprints of existing buildings and excludes unloaded
tiles. The Map inspector separates free resource tiles from those in reach
of existing drills and pumpjacks. A partially mined patch may still have
usable ground. **Extraction discovery** checks how many new drills fit and
what they can supply. If the available rate is too low, **View map** lets
you load more land. **Add as inputs** returns to Planning and switches the
affected resources to external feeds for their full demand.

A local Factorio installation with Space Age reads the save and generates missing
chunks in a temporary copy. If the planet has never been visited, Factorio
creates it in that copy. Studio accepts saves up to 512 MiB and keeps only
game data in `.factorio-eda/worlds/`. The original save stays unchanged.
Custom scripts and third-party mods are excluded, so modded worlds can be
incomplete or fail to load.

[Vulcanus](docs/space-age.md) uses belts, inserters and pipes by default.
Select robots explicitly in **Synthesis** to use them. Imported solid
ingredients arrive at the cargo landing pad. The factory and individual
extraction blueprints are available from **Export**.

### Nauvis stages

Choose **Blank factory** to design a reusable macro without a map or
game installation. The empty map has no ore, oil or water. Planning starts
with 120 iron gears per minute supplied by an external iron plate input.
Change the requested output and supply its ingredients through external
ports. Refine the design to make an eligible macro available to other factories.

| Stage | Controls and results |
| --- | --- |
| Map | Import a world, generate a map or start blank. Explore more chunks and inspect buildings, ore, water, cliffs and enemy structures. |
| Planning | Select outputs, optional external inputs and reusable macros. Inspect recipe flows and material demand. |
| Synthesis | Choose research, buildings and modules. Click a product in **Flow** to customize its equipment. Browse the cell library and inspect mapped rows. |
| Floorplan | Set the factory center on the map or enter coordinates. Size the production window, discover extraction sites and snap interface pins to the edges. |
| Placement | Tune the search and optionally repack to reduce congestion. Follow placement progress, current and best loss, and accepted moves. |
| Routing | Control negotiation retries and local detours. Track routed connections, conflicts and congestion. |
| Refinement | Choose connection cleanup, equipment downgrades and solar power in one run. Inspect changes, construction costs and the rendered factory. |
| Export | Download the blueprint on any map. |
| Simulation | Run the refined factory in Factorio. Compare live production and deliveries with target rates. |
| Replay | Play the physical build or jump to a phase. Available after Placement. |

### Checkpoints and reruns

Use **Run** for one stage or **Run through** to batch stages up to the next
interactive sequence. Floorplan steps expand under the top bar.
**Pause after stage** lets the current stage finish and saves its result.
Cancel stops the worker immediately and preserves earlier completed stages.
Reopen the design to resume from the next step. New designs get a unique
name such as **Factory 1**. Click the name to change it. The workspace and
**Recent designs** show output icons with the requested rates per minute.
Each factory appears once in the list. A rerun keeps earlier checkpoints
and replaces downstream results in a new revision of that factory. Use
**History** to reopen any revision. **Save as** copies completed stages
to an independent design and keeps pending edits open in the copy.

Select any completed stage and choose **Checkpoint** to download a portable
JSON design containing its settings, loaded terrain, results and the physical state
needed to continue. **Import a design** restores the saved stages with the
matching Space Age technology version. Checkpoints omit the save ZIP. On
another computer you can keep designing on loaded ground and export blueprints.
Import the original save to explore new chunks or run a production test.

The line below the preview tracks the current compiler operation and elapsed
stage time. Open the final **Replay** stage to revisit the map, production
plan, synthesis summary and floorplan, then step through the physical build.
Choose a phase, drag the timeline, use the arrow keys or press Space to play
and pause. **Open full replay** opens the detailed trace in a separate tab.

In Refinement and Export, **Render** draws the refined factory using local
game art where available. Missing sprites appear as schematic symbols.
Use **Save PNG** to download the current view. On a Mac, pan with two
fingers and zoom by pinching or holding Control or Command while scrolling.

The server runs one compiler worker at a time. Closing a browser tab leaves
it running while the server stays up. Stage records and exports live under
`build/designs/<id>/`. Generated Nauvis maps are cached in
`build/map-survey/<seed>/`. **Map** links to the original unbuilt world when
it exists in the cache. Blueprint export works offline.
Use `tools/fetch-nauvis-art.sh` to install the optional local
item art on a fresh machine.

### Reading the optimization results

The staged flow defaults to seed 78, normal-quality equipment and external
electricity. Choose a center in Floorplan to position the production rows.
The first preview checks the window and pin approaches. **Use nearest clear
center if blocked** is on by default on Nauvis. The inspector shows the
requested and chosen tiles and explains any shift. Clear the checkbox to
require an exact match. Manually positioned pins stay fixed.
Extraction, pipes and outgoing belts can extend past the window. **Snap to
edges** resets manual positions and places all inputs against the west edge
and outputs against the east edge. The core includes space for pipe headers,
splitters and pumps. The highlighted terminal tiles touch the outside of
the outline. You can override individual positions after snapping. Use
**Apply pins and reroute** after a pin-only edit to keep the production rows
in place. **Clear all** restores automatic placement.

Run each Floorplan step and inspect its preview. Select **Continue** or the
next step in the top bar. You can revisit completed steps. The last step
commits the floorplan.

**Extraction discovery** checks pumpjack sites and drill tracks. **Mixed**
allows both drill sizes on separate runs. **Electric only** restricts the
installed drills. The **Mixed max** and **Electric max** views show full-patch
capacity before depletion. Floorplan selects enough tracks for the order.
Placement rechecks consumers, footprints and pipe access. Use **Mines** to
see the final assignment. See [extraction and floorplanning](factorio_eda/nauvis/README.md#extraction-and-floorplanning)
for the standalone patch report and modeling assumptions.

**Reduce routing congestion** uses the [placement forecast](docs/routability.md)
to try up to three additional placements per candidate. The search penalizes
rows in contested areas and can widen each gap by one tile. The inspector
compares overloads, projected conflicts and peak demand. The original
placement survives if no trial improves the forecast without worsening these
measures. Detailed routing can still find conflicts.

Select any combination of [refinement options](factorio_eda/nauvis/README.md#studio-refinement)
and run Refinement once. **Clean up connections** removes unused belts and
pipes and groups equal-length routes toward the core while limiting turns.
**Downgrade equipment** uses lower tiers where capacity still meets demand.
The inspector shows cleanup counts and substitutions. **Solar + storage**
adds panels and accumulators. With solar off, connect the poles to external power.

Open **Simulation** as soon as Refinement finishes. Choose a warm-up of 0–30
game minutes and a measurement window of 1–30 minutes. The defaults are 8
and 4 minutes. The engine supplies external inputs in a temporary world.
Blank designs use level ground. **Delivered** shows what reaches the outputs.
**Produced** compares machine output with total demand, including ingredients
used by the factory itself. Both plot rolling rates every five game seconds.
The table shows measured production, internal use and delivery alongside the
plan. Buffers can fill or empty during the measurement window. Hover over a
sample to inspect it. A missed target leaves the blueprint available.

### Synthesis and reusable designs

Open **Cell library** from any stage to browse the available layouts, even
before running Synthesis. Each discovery catalog under `build/` has its own
tab. Inspect its cells, inputs and outputs or open **Catalog & blueprints**
when the standalone viewer is available. The **Nauvis** tab groups examples
by physical layout and lists recipes that use each template. It also shows
paired rows and the shared oil bank with example loads.

In **Synthesis**, select an icon in **Technology tree** to inspect its
prerequisites and unlocks. Locking research blocks its dependents. Unlocking
it enables its prerequisites. Set assembler and module limits, then choose
shared or dedicated beacons, or clear **Use beacons** to disable them.
Click a product in **Flow** to choose a compatible building and fill its
module slots. **Apply to all** clears individual choices and restores the
current defaults across the design. Nauvis keeps the planned material supply
when productivity improves. Vulcanus recalculates ingredient demand.
The policy applies to production recipes, machines, modules and drills. The
router assumes compatible belts, inserters and medium poles are available.
**Mapped rows** shows the current order before mirroring, routing and final
beacon substitutions. Rerun Synthesis to generate these rows for older
designs. Use Refinement for the final construction bill.

In Planning, adding an input cuts off local production of that ingredient.
The optional rate is a supply ceiling. Leave it blank to size the feed from
demand. Large imports split into parallel ports marked `#2`, `#3` and so on.
Inputs can be items or water, crude oil, petroleum gas, lubricant and sulfuric
acid. The blueprint requires a real upstream supply at
each input. No items are created at a port.

Refine a factory with one or more item outputs supplied entirely through
external belt or pipe inputs. It automatically becomes a macro. **Download
macro** saves a portable checkpoint with its layout, ports and rates.
Use **Import a design** to add it to a different workspace.
On the **Flow** graph in Planning or Synthesis, click any item, including
a final output, to see matching macros beside it. A plus sign marks items
with saved suppliers. Each match shows its inputs, capacity and whether
it can meet the current demand. Select a
compatible macro to replace local production or an external input. On
a generated or imported map, click to set its upper-left tile. On a blank map the studio
places it automatically and you can move it in Planning. Rebuild from Planning
to apply the change. The macro runs at its saved rates subject to input limits.
Priority splitters serve local consumers first and send the remainder to
public output pins. When demand exceeds production, an additional input
pin supplies the difference. Requested and surplus exports of the same item
share one pin. A design can consist entirely of macros.

Use **Extend factory** on a finished design. For reusable designs this opens
a new blank project in Planning with the saved production machinery fixed.
Connections can reroute terminal belts and relocate obstructing solar panels.
For a factory that depends on the original terrain or has fluid outputs,
the action copies the project and opens Planning on the same map. Compiling
the copy can move equipment. The original project is preserved.

The parent can synthesize the inputs itself, or expose them as
external ports. One instance per supplied product is supported. The entire
module and its approach must fit on land outside the movable production
window. Reusable modules currently require item outputs and no local extraction.

For example, a 120 gear/min module takes 240 iron plates per minute at
capacity. With 60 gears/min consumed by automation science, the output pin
gets the remaining 60 gears/min. Raising science demand to 150/min instead
adds an input for 30 gears/min. **Six sciences · mixed
mining · seed 78** shows the larger flow. These are design rates. Use
**Simulation** to check delivery.

### Output ports

Use **Add output** and **×** in Planning. The old six-product limit is gone.
Each eastbound belt port supports up to 1,500 requested items per minute.
The supported fluid outputs are water, crude oil, heavy oil, light oil,
petroleum gas, lubricant and sulfuric acid. Each fluid port has an east-facing
pump and a dedicated pipe at the pinned tile, with a per-port limit of 72,000
fluid units per minute. Leave room for the pump and its inlet to the west.
Oil refining can require a co-product outlet or a larger flow at an existing
outlet. Drain the reported surplus to prevent backpressure. The generated save
collects it automatically. Long oil lines use parallel pumps sized to the
total required flow, including the extraction reserve.

## Offline visualization dashboard

Open [build/index.html](build/index.html) directly in a browser. Run
`make dashboard` to refresh it from local build outputs. The **Library**
links to available inspectors, renders, studies, blueprints and saves.
**Compare** shows footprint, construction cost, beacon use and measured
science output. The Nauvis make targets refresh the dashboard automatically.

**Replay** opens on a belt connection. Press **Start** and **Play** to
watch from the initial placement, or click a phase to skip ahead. Search
the event log for an item, click a block or belt, then use **Follow** to
zoom in. **Net history** jumps between revisions of one connection. Orange
marks the current path, red marks its previous path and dashed orange spans
are underground. **Final render** toggles the finished factory at the same
position when a current site render is available.

Use Space to play or pause, the arrow keys to step, and Home or End to
jump to either end. Drag to pan and scroll to zoom. A link ending in
`#replay/354/focus` opens step 354 in Follow mode.

The belt compiler saves `generation.json` for the selected candidate.
Playback shows improvements to the best placement, block construction,
route changes, conflicts and utility passes in compiler order. Playback
speed is independent of compiler time and in-game production. For older
annealed builds the dashboard can reconstruct the winning search from the
saved terrain and settings. It only uses the replay if the result matches
the published factory and belt paths. To choose another build, run
`python -m factorio_eda.visualization.dashboard --run nauvis-materials`.

## Six sciences on a generated Nauvis map

Run `make verify-nauvis` with the Space Age library and a C++17 compiler
(`g++`, or set `CXX`). The default compiler places production banks by simulated
annealing, routes local belts between actual machine contacts and inserts
medium electric poles in the remaining gaps. The seed-77 benchmark keeps
the original six belt endpoints, oil field and ore collectors.

The default ranks finished layouts by footprint, gaps, routing and
construction resources. Run `make optimize-nauvis` for the
[lowest construction cost](build/nauvis-materials/index.html) among the
routed candidates. This counts mined solids and crude oil at nominal
recipe yields. The bill lists water separately.

Open the [interactive map](build/nauvis-resource/index.html) to trace any
item path, inspect a beacon's receivers or toggle **Flow** and **Gaps**. The [factory kit](build/nauvis-resource/Nauvis-kit.zip)
contains the save, blueprint, plan and throughput measurements.
The [scenario guide](factorio_eda/nauvis/README.md) covers the geometry,
rate model and limitations. `make nauvis` runs a short startup check.

For the optional renderer, run `tools/fetch-nauvis-art.sh` once (1.38 GB
download) and `make render-nauvis` with Firefox installed. Open the
[production area](build/nauvis-resource/core.png) or [whole site](build/nauvis-resource/site.png).
The [sequential audit](docs/sequential.md) retains the older fixed-bus
compiler as a reference.

## Run locally

From the repository root, with Conda on Linux x86-64, run the following once.
Skip the first line if the named environment already exists.

```bash
make env
conda activate factorio-eda
make engine
make verify
```

Use `conda run -n factorio-eda make verify` if shell activation is unavailable.
After setup, verification works offline. `make test` alone runs the engine-independent
tests and skips profile tests if the generated libraries are absent.

## Generate a factory from a map

```bash
python -m factorio_eda floorplan build/technology/base/library.json \
    examples/two-outputs.json --from-map \
    --machines electric-mining-drill electric-furnace assembling-machine-2 \
    --output build/my-factory --simulate
```

Open `build/my-factory/index.html` to inspect the layout and copy the import
string. This example places all 33 machines, including the drills. Supply
electricity, align the drills with the two ore patches and drain both outputs.
Run `make verify-factories` to reproduce the [measured map suite](build/factory/index.html).
The [floorplanning guide](docs/floorplan.md) gives the current limits, map
assumptions and commands for working from saved cells and blocks.

**Open the [discovered cell catalog](build/structures/shared/index.html) after
verification.** The first cell produces electronic circuits from externally
supplied iron and copper plates. Compare it with the
[mirrored array](build/structures/dedicated/index.html) and the
[two-output design](build/structures/balanced/index.html). Each includes a
Factorio import string under **Blueprint**. Connect their input belts and power
and leave the output clear. See [structure discovery](docs/structures.md).

The [checkpoint viewer](build/viewer.html) shows the earlier stages.
It is a self-contained file. Select **North cell** in the inspector, then switch
between **Shared** and **Local** to compare the material crossing that boundary.
Choose **Smelter** to see a routed design and its in-game measurements. Its
[blueprint string](build/smelter.txt) can be imported into Factorio. Place the
drill over iron ore, connect external power and collect plates at the east end.

Use `make viewer` for a quick rebuild from existing technology files. This
regenerates the examples without simulation and replaces the viewer with an
unmeasured copy. See [inspection and verification](docs/verification.md) for
custom checkpoints, export options and measurement limits.

The locked setup expects Bash, Make, curl, tar, xz and, on older glibc hosts,
`ar` from binutils. If missing on RHEL, these are the corresponding packages
for an administrator to install with `dnf install bash make curl tar xz binutils`.
The compiler uses Python and its solver libraries. No semiconductor design tools,
license servers, separate Lua interpreter or global Python installs are required.

## Synthesize and discover cells

```bash
conda activate factorio-eda
library=build/technology/base/library.json
python -m factorio_eda synthesize "$library" examples/open.json \
    --output build/checkpoints/automatic.json
python -m factorio_eda view "$library" build/checkpoints/automatic.json \
    --output build/automatic.html
python -m factorio_eda discover "$library" build/checkpoints/automatic.json \
    --output build/structures/automatic
```

Add `--advanced` to `discover` to search for long-handed inserters,
two-material belts and underground crossings together. Each feature also has
its own switch. Run `make verify-transport` for the [ten measured layouts](build/transport/index.html)
and [import strings](docs/transport.md), including a four-unit circuit row
that delivers 720 circuits/min. `make transport` builds the examples without
measurements and replaces the local comparison report.

Use `--shared-pickups` to let a filtered fast inserter serve two ingredients
on opposite lanes. The array search also compares mirrored seams and retains
choices that reduce the number of belt connections. Run
`python -m benchmarks.transport --pickups --simulate` after `make technology`
to reproduce the [cell study](build/cell-study/index.html) and its
[measurements and import strings](docs/transport.md#shared-pickups-and-mirrored-pairs).

Use `discover --tracks` for rows of machines sharing continuous belts.
Open the [track viewer](build/tracks/index.html) and move the seam slider to
inspect planned lane loads between repeats. Run `make tracks` to generate
the examples or `make verify-tracks` to remeasure all 15 blueprints.
See [production tracks](docs/tracks.md) for setup and measured results.

Use `discover --periodic` to search for repeats in both dimensions, including
reflected rows with different inserter reaches, staggered origins and partial
rows. [Inspect the measured layouts](build/periodic/index.html) or run
`make verify-periodic` to reproduce the [matched comparison](docs/periodic.md).

Use [`compose`](docs/composition.md) to cover a set of machines and connect
neighboring cells. Run `make verify-blocks` to reproduce the [circuit blocks](build/composition/index.html)
and [five-cell inserter block](build/inserter-blocks/index.html). The first
and fifth circuit blueprints both supply two independent 90/min outlets.
One uses three ore feeds and the other uses two.

Open `build/automatic.html` and toggle **Instances** to trace individual machine
transfers. The default plan for 180 circuits/min uses 15 electric drills, 13
electric furnaces and four assembling machine 3s. Use `--objective machines` for
integer machine minimization or `--localize copper-cable` for dedicated cable
producers. Use `map-machines` to change the producer assignments or installed
equipment on a saved plan without solving again. The synthesis result is an unplaced
checkpoint. Discovery uses it to generate standalone cell alternatives in
[build/structures/automatic/index.html](build/structures/automatic/index.html).
These alternatives can overlap in machine membership. The floorplanner selects
compatible cells and fits them around deposits and obstacles.

`make synthesis` also creates [the quality viewer](build/quality.html). In the
graded cable case, one assembler takes 100 copper plates/min and produces an
expected 180 normal, 18 uncommon and 2 rare cables/min. The rare plate case
recycles off-grade products. See the [synthesis guide](docs/synthesis.md) for
input fields, assumptions, solver choices and [quality measurements](build/quality-measurements.json).

## Query the libraries

Open **Space Age planner** in the workspace or **Explore production recipes**
on a Flow item. Choose a surface, target rate, machine, grades and modules.
Add a step, then click any outstanding input to find its producers. The
plan balances expected flows by surface and quality and can be downloaded
as JSON. See [Space Age coverage and implementation plan](docs/space-age.md)
for what the planner measures and what remains for physical compilation.

```bash
python -m factorio_eda inspect build/technology/base/library.json
python -m factorio_eda inspect build/technology/space-age/library.json \
    --recipe electromagnetic-science-pack --surface fulgora
python -m factorio_eda check-maps build/technology/base/library.json examples/*.json
```

Each generated directory contains a complete original `prototypes.json`, a
normalized `library.json` and a `coverage.json` listing omissions and unmatched
categories. Machine queries check categories, fixed recipes and the requested
surface. Remaining checks such as research, fuel and detailed fluid connectivity
belong to technology mapping. The library retains hidden and probabilistic recipes.
The [data contracts](docs/intermediate-representations.md) describe the fields.

| Factorio 2.1.25 | Source recipes | Retained recipes | Resources | Surfaces |
| --- | ---: | ---: | ---: | ---: |
| Base | 217 | 206 | 6 | 1 |
| Space Age with quality, recycler and elevated rails | 662 | 651 | 12 | 6 |

Each profile excludes ten blueprint parameters and one unknown-recipe sentinel.
The counts describe extraction coverage only.

## Reproduce the toolchain

- `make env` uses the explicit Linux package URLs in `conda-linux-64.lock`
  and exact Python package versions in `requirements.lock`. It isolates the
  environment from packages in `~/.local`. To test a second copy, run
  `tools/create-env.sh --prefix /absolute/path/to/a/new/environment`.
- `environment.yml` is a solver-based alternative. Run
  `PYTHONNOUSERSITE=1 conda env create -f environment.yml` from this directory.
  Package builds may vary when solving. Other platforms are untested.
- `make engine` downloads [Factorio headless 2.1.25](https://factorio.com/get-download/2.1.25/headless/linux64)
  into the ignored directory `.tools/`. On this RHEL 8 host it also extracts
  [Debian's libc6 runtime](https://deb.debian.org/debian/pool/main/g/glibc/) there
  for the engine subprocess only. It never modifies system libraries. To install
  offline, supply `FACTORIO_ARCHIVE` and, if required, `LIBC_DEB` as absolute
  paths to the two archives named in [the bootstrap script](tools/fetch-engine.sh).
- With an existing headless installation, skip `make engine` and use
  `make verify ENGINE=/path/to/factorio`. The root must contain `bin/x64/factorio`
  and `data/`. The engine uses fresh temporary config, mod and output directories.
  Integration test counts target the pinned release. Generated files stay in
  `build/` and can be regenerated independently of user saves and mods.

To process an already exported stock profile without running Factorio, provide the
source version and matching mod profile. Use a separate output directory for
experiments with other releases.

```bash
python -m factorio_eda extract --profile space-age --version 2.1.25 \
    --dump /path/to/data-raw-dump.json --output build/imported
```

## Benchmark inputs

Start with [open terrain](examples/open.json). All six maps use aggregate ore
supply limits and output tiles. The [benchmark](benchmarks/circuits.json) fixes
the four conventional recipes for a reference material-balance check. A test
uses HiGHS to check the required rates against each map, including the
deliberately undersupplied case. Physical feasibility and delivery in the game
remain separate future checks. See [algorithm choices](docs/algorithms.md).

## Inspect a design

After `make verify`, compare two example layouts for the same 180 circuits/min.
Run `make checkpoints` to regenerate them from an existing base library.

```bash
library=build/technology/base/library.json
python -m factorio_eda check-design "$library" build/checkpoints/shared.json
python -m factorio_eda check-design "$library" build/checkpoints/local.json --group north-cell
```

| Test layout | Cable assemblers | Input to each circuit cell, plus 90 iron plates/min |
| --- | ---: | --- |
| Shared cable bank | 3 | 270 copper cables/min |
| Local cable production | 4 | 135 copper plates/min |

The [benchmark builder](benchmarks/checkpoints.py) supplies the two layouts explicitly
to exercise the database. Both reserve 90 circuits/min for each terminal.
Verification builds both in the game for placement checks. They remain unrouted,
so their throughput is untested. The **Synthesized** and **Dedicated** checkpoints
solve the same demand automatically with the same equipment restrictions.
Their **Flow** views support instance-level inspection before placement.

To start a checkpoint at the problem stage, use any valid map.

```bash
python -m factorio_eda new-design "$library" examples/valley.json \
    --output build/checkpoints/valley.json --seed 42
python -m factorio_eda check-design "$library" build/checkpoints/valley.json
```

The [checkpoint guide](docs/intermediate-representations.md#phase-2-checkpoints)
explains how algorithms can branch a design, validate a result and reload it.
