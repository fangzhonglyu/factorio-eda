# Command-line guide

[Setup](../installation.md) · [Development](development.md) · [Benchmarks](../../benchmarks/README.md) · [All guides](../README.md)

Run these commands from the repository root with `factorio-eda` activated.
Run `make technology` once if the libraries are missing. This creates the
base and Space Age libraries in `build/technology/`. Use `python -m factorio_eda --help`
to list commands.

- [Generate a factory](#generate-a-factory-from-a-map)
- [Synthesize and discover cells](#synthesize-and-discover-cells)
- [Query the libraries](#query-the-libraries)
- [Inspect a design](#inspect-a-design)

The command line uses map specifications such as [two outputs](../../examples/two-outputs.json).
To open a Factorio save or an interactive Studio checkpoint, use
[Studio](../studio.md) instead. All `build/` paths below are local outputs.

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
Run `make verify-factories` to reproduce the measured map suite (`build/factory/index.html`).
The [floorplanning guide](floorplan.md) gives the current limits, map
assumptions and commands for working from saved cells and blocks.

Run `make structures` to build the discovered cell catalog (`build/structures/shared/index.html`). The first cell produces electronic circuits from externally
supplied iron and copper plates. Compare it with the
mirrored array (`build/structures/dedicated/index.html`) and the
two-output design (`build/structures/balanced/index.html`). Each includes a
Factorio import string under **Blueprint**. Connect their input belts and power
and leave the output clear. See [structure discovery](structures.md).

The checkpoint viewer (`build/viewer.html`) shows the earlier stages.
It is a self-contained file. Select **North cell** in the inspector, then switch
between **Shared** and **Local** to compare the material crossing that boundary.
Choose **Smelter** to see a routed design and its in-game measurements. Its
blueprint string (`build/smelter.txt`) can be imported into Factorio. Place the
drill over iron ore, connect external power and collect plates at the east end.

Use `make viewer` for a quick rebuild from existing technology files. This
regenerates the examples without simulation and replaces the viewer with an
unmeasured copy. See [inspection and verification](verification.md) for
custom checkpoints, export options and measurement limits.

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
its own switch. Run `make verify-transport` for the ten measured layouts (`build/transport/index.html`)
and [import strings](transport.md), including a four-unit circuit row
that delivers 720 circuits/min. `make transport` builds the examples without
measurements and replaces the local comparison report.

Use `--shared-pickups` to let a filtered fast inserter serve two ingredients
on opposite lanes. The array search also compares mirrored seams and retains
choices that reduce the number of belt connections. Run
`python -m benchmarks.transport --pickups --simulate` after `make technology`
to reproduce the cell study (`build/cell-study/index.html`) and its
[measurements and import strings](transport.md#shared-pickups-and-mirrored-pairs).

Use `discover --tracks` for rows of machines sharing continuous belts.
Open the track viewer (`build/tracks/index.html`) and move the seam slider to
inspect planned lane loads between repeats. Run `make tracks` to generate
the examples or `make verify-tracks` to remeasure all 15 blueprints.
See [production tracks](tracks.md) for setup and measured results.

Use `discover --periodic` to search for repeats in both dimensions, including
reflected rows with different inserter reaches, staggered origins and partial
rows. Inspect the measured layouts (`build/periodic/index.html`) or run
`make verify-periodic` to reproduce the [matched comparison](periodic.md).

Use [`compose`](composition.md) to cover a set of machines and connect
neighboring cells. Run `make verify-blocks` to reproduce the circuit blocks (`build/composition/index.html`)
and five-cell inserter block (`build/inserter-blocks/index.html`). The first
and fifth circuit blueprints both supply two independent 90/min outlets.
One uses three ore feeds and the other uses two.

Open `build/automatic.html` and toggle **Instances** to trace individual machine
transfers. The default plan for 180 circuits/min uses 15 electric drills, 13
electric furnaces and four assembling machine 3s. Use `--objective machines` for
integer machine minimization or `--localize copper-cable` for dedicated cable
producers. Use `map-machines` to change the producer assignments or installed
equipment on a saved plan without solving again. The synthesis result is an unplaced
checkpoint. Discovery uses it to generate standalone cell alternatives in
`build/structures/automatic/index.html`.
These alternatives can overlap in machine membership. The floorplanner selects
compatible cells and fits them around deposits and obstacles.

`make synthesis` also creates the quality viewer (`build/quality.html`). In the
graded cable case, one assembler takes 100 copper plates/min and produces an
expected 180 normal, 18 uncommon and 2 rare cables/min. The rare plate case
recycles off-grade products. See the [synthesis guide](synthesis.md) for
input fields, assumptions, solver choices and quality measurements (`build/quality-measurements.json`).

## Query the libraries

Open **Space Age planner** in the workspace or **Explore production recipes**
on a Flow item. Choose a surface, target rate, machine, grades and modules.
Add a step, then click any outstanding input to find its producers. The
plan balances expected flows by surface and quality and can be downloaded
as JSON. See [Space Age coverage](../space-age.md)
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
The [data contracts](intermediate-representations.md) describe the fields.

| Factorio 2.1.25 | Source recipes | Retained recipes | Resources | Surfaces |
| --- | ---: | ---: | ---: | ---: |
| Base | 217 | 206 | 6 | 1 |
| Space Age with quality, recycler and elevated rails | 662 | 651 | 12 | 6 |

Each profile excludes ten blueprint parameters and one unknown-recipe sentinel.
The counts describe extraction coverage only.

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

The [benchmark builder](../../benchmarks/checkpoints.py) supplies the two layouts explicitly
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

The [checkpoint guide](intermediate-representations.md#phase-2-checkpoints)
explains how algorithms can branch a design, validate a result and reload it.
