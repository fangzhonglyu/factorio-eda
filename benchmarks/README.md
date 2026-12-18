# Benchmarks and offline viewers

[Studio demos](../examples/README.md) · [Command-line guide](../docs/reference/cli.md) · [All guides](../docs/README.md)

Use these experiments to compare layouts, inspect the compiler or reproduce
measurements. For editable factories, start with the [Studio demos](../examples/README.md).

[Set up the environment](../docs/installation.md) and run `make technology` from
the repository root first. Paths under `build/` refer to files generated locally.
Historical results in the linked studies use the game version stated in each study.

| Experiment | Build | Run in Factorio | Notes |
| --- | --- | --- | --- |
| Shared and local circuit cells | `make viewer` | `make verify` | [Checkpoints](../docs/reference/cli.md#inspect-a-design) |
| Belts, inserters and local layouts | `make transport` | `make verify-transport` | [Transport](../docs/reference/transport.md) |
| Linear rows | `make tracks` | `make verify-tracks` | [Tracks](../docs/reference/tracks.md) |
| Repeating cells | `make periodic` | `make verify-periodic` | [Periodic layouts](../docs/reference/periodic.md) |
| Connected production blocks | `make blocks` | `make verify-blocks` | [Composition](../docs/reference/composition.md) |
| Resource-constrained maps | `make factories` | `make verify-factories` | [Floorplanning](../docs/reference/floorplan.md) |
| Three science packs | `make science` | `make verify-science` | [Science map](../examples/multi-science.json) |
| Six science packs | `make nauvis` | `make verify-nauvis` | [Nauvis scenario](../factorio_eda/nauvis/README.md) |

## Benchmark inputs

Start with [open terrain](../examples/open.json). All six maps use aggregate ore
supply limits and output tiles. The [benchmark](circuits.json) fixes
the four conventional recipes for a reference material-balance check. A test
uses HiGHS to check the required rates against each map, including the
deliberately undersupplied case. Physical feasibility and delivery in the game
remain separate future checks. See [algorithm choices](../docs/reference/algorithms.md).

## Six sciences on a generated Nauvis map

Run `make verify-nauvis` with the Space Age library and a C++17 compiler
(`g++`, or set `CXX`). The default compiler places production banks by simulated
annealing, routes local belts between actual machine contacts and inserts
medium electric poles in the remaining gaps. The seed-77 benchmark keeps
the original six belt endpoints, oil field and ore collectors.

The default ranks finished layouts by footprint, gaps, routing and
construction resources. Run `make optimize-nauvis` for the
lowest construction cost (`build/nauvis-materials/index.html`) among the
routed candidates. This counts mined solids and crude oil at nominal
recipe yields. The bill lists water separately.

Open the interactive map (`build/nauvis-resource/index.html`) to trace any
item path, inspect a beacon's receivers or toggle **Flow** and **Gaps**. The factory kit (`build/nauvis-resource/Nauvis-kit.zip`)
contains the save, blueprint, plan and throughput measurements.
The [scenario guide](../factorio_eda/nauvis/README.md) covers the geometry,
rate model and limitations. `make nauvis` runs a short startup check.

For the optional renderer, run `tools/fetch-nauvis-art.sh` once (1.38 GB
download) and `make render-nauvis` with Firefox installed. Open the
production area (`build/nauvis-resource/core.png`) or whole site (`build/nauvis-resource/site.png`).
The [sequential audit](../docs/reference/sequential.md) retains the older fixed-bus
compiler as a reference.

## Offline visualization dashboard

Run `make dashboard` to index local build outputs, then open
`build/index.html` directly in a browser. The **Library**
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
