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

The workspace opens on **Start a factory**. Generate peaceful Nauvis from a
seed, open a cached survey, load a Factorio EDA `terrain.json` survey or
import a saved design checkpoint. **Archive** opens the earlier compiler,
its visualization library and the original runs.

| Stage | Controls and results |
| --- | --- |
| Map | Choose the world seed. Inspect ore, water, cliffs and enemy structures. |
| Planning | Select outputs, optional external inputs and reusable macros. Use **Set center** and click the map or enter world coordinates. Inspect recipe flows and material demand. |
| Synthesis | Limit research, assembler tier, beacons and speed and productivity modules. Review equipment counts and browse the generated cell library. |
| Floorplan | Set width, height, target density, drill type and extraction objective. Select an input or output icon and click the map to pin its belt or pipe, or enter tile coordinates. |
| Placement | Choose the annealing seed, candidate count, iteration budget, row gaps and balance weight. Inspect cost, estimated congestion and power access before routing. |
| Routing | Control negotiation retries and local detours. Review belt travel, underground pairs and disputed crossings. |
| Refinement | Rank the surviving candidates by area, construction inputs or the balanced objective. Clean up detours and tunnels, then inspect repairs, poles, beacon sharing and the bill of materials. |
| Export | Build the selected design in Factorio and download the blueprint and save. Export does not start a sustained production benchmark. |

### Checkpoints and reruns

Use **Run** for one stage or **Run through** to choose a stopping stage.
**Pause after stage** lets the current stage finish and saves its result.
Cancel stops the worker immediately and preserves earlier completed stages.
Reopen the design to resume from the next step. A rerun creates a child
revision, reuses the earlier stages and discards downstream results in that
revision. **Parent** returns to the previous version.

Select any completed stage and choose **Checkpoint** to download a portable
JSON design containing its settings, survey, results and the physical state
needed to continue. **Import a design** restores the saved stages with the
matching Space Age technology version. **Replay** opens a detailed,
scrubbable view from placement onward.

The server runs one compiler worker at a time. Closing a browser tab leaves
it running while the server stays up. Stage records and exports live under
`build/designs/<id>/`. New surveys use headless Factorio and are cached in
`build/map-survey/<seed>/`. An imported survey can be used for design without
the game. Export requires the matching world, regenerated from its seed or
supplied as a matching `terrain.json` and `terrain.zip` pair in the survey cache.
The GUI imports survey JSON and design checkpoints. Native Factorio saves
are available as exports only. Use `tools/fetch-nauvis-art.sh` to install the optional local
item art on a fresh machine.

### Reading the optimization results

The staged flow defaults to seed 78, normal-quality equipment and external
electricity. Planning accepts an optional fixed center in world tiles. The server reports a nearby legal center if the requested window is obstructed. Belt pins are fixed eastbound tiles. Pipe inputs accept supply from the west. The floorplan bounds
cover the production rows. Extraction, pipes and outgoing belts may extend
outside them. Density controls the packing target and spacing. It does not
guarantee a particular final fill percentage.

**Mixed max**, **Big max** and **Electric max** show full-patch candidates.
Mixed is the default. Each run has facing pairs of one drill type, and the
dynamic program can combine runs of different sizes. Its throughput optimum
is limited to the parallel strips on each patch, with earlier reservations fixed.
Floorplan selects a subset for demand. Placement rechecks the rows against
actual consumers, terminals and block footprints. Use **Mines** to see the
final assignment. See [extraction and floorplanning](factorio_eda/nauvis/README.md#extraction-and-floorplanning)
for the standalone patch report command and modeling assumptions.

[Congestion and power estimates](docs/routability.md) describe the placed
design before detailed routing. Repairs search a bounded neighborhood and
can still fail. The planner can split heavy production loads into parallel
rows. Extraction estimates describe initial rates before depletion and
downstream bottlenecks. The compiler samples the annealing cost every 1,000
proposals and can stop on a plateau.

### Synthesis and reusable designs

Use **Synthesis** to cap the assembler, speed module and productivity module
tiers. Choose shared beacons, row beacons or no beacons. Locked technologies
also block their dependents. The policy applies to production recipes,
machines, modules and drills. The router assumes normal-quality turbo
belts, compatible inserters and medium poles are available. The **Cell
library** shows the actual synthesized row layouts and shared process bank
before mirroring, connection routing and any final beacon substitutions.
The equipment count at this stage excludes extraction and global infrastructure.
Use Refinement for the final construction bill. Older saved revisions can be
opened as-is. Rerun Synthesis from Planning to see their cell library.

In Planning, adding an input cuts off local production of that ingredient.
The optional rate is a supply ceiling. Leave it blank to size the feed from
demand. Large imports split into parallel ports marked `#2`, `#3` and so on.
Inputs can be items or water, crude oil, petroleum gas, lubricant and sulfuric
acid. The blueprint and exported save require a real upstream supply at
each input. No items are created at a port.

Refine a single-output item design supplied entirely through belt inputs to
make it available as a macro. In another design, select that macro in Planning
and click the map to set its upper-left tile. The parent scales its ingredient
demand to actual consumption and routes both sides, preserving the internal
hardware. The parent can synthesize the inputs itself, or expose them as
external ports. One instance per supplied product is supported. The entire
module and its approach must fit on land outside the movable production
window. A module that needs a mine or fluid header remains site-specific.

For example, the bundled **Module · 120 gears/min** takes 240 iron plates
per minute at capacity. **Automation science · fixed gear module** uses half
of it, mines 120 iron ore and 60 copper ore per minute at nominal recipe
yields, and connects its smelters to the module. **Six sciences · mixed
mining · seed 78** shows the larger flow. These are design rates. Export
checks construction and connectivity without a timed production run.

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

| Pinned 2.0.77 profile | Source recipes | Retained recipes | Resources | Surfaces |
| --- | ---: | ---: | ---: | ---: |
| Base | 217 | 206 | 6 | 1 |
| Space Age with quality and elevated rails | 659 | 648 | 12 | 6 |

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
- `make engine` downloads [Factorio headless 2.0.77](https://factorio.com/get-download/2.0.77/headless/linux64)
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
python -m factorio_eda extract --profile space-age --version 2.0.77 \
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
