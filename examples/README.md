# Factory demos

[Install Studio](../docs/installation.md) · [Build from scratch](../README.md#quick-start) · [Studio guide](../docs/studio.md)

The [blueprint gallery](#blueprint-gallery) has import strings for Factorio. The [gear workshop](#gear-workshop) and [Tungsten works](#tungsten-works) also include editable Studio projects. Both projects start on blank land and use **Factorio 2.1.25 with Space Age**.

- **To edit a design**, choose **Import a design** on the Studio start page and select its JSON file from `examples/studio/`. Each opens at Refinement. Go back to any stage to see its settings, or use **Replay** to watch the build.
- **To build in Factorio**, copy the full line from the matching text file and paste it into **Import string**. On GitHub, use the file’s **Raw** view to copy the string or **Download raw file** to save the JSON.
- **To check the rates**, open **Simulation** and select **Run simulation**. The Studio demos use eight game minutes of warm-up and report averages over the next four minutes.

## Gear workshop

**Nauvis** · [Studio design](studio/gear-workshop.json) · [Blueprint](studio/gear-workshop.txt) · [Build it step by step](../README.md#quick-start)

A 10 × 7 workshop takes iron plates from the west and sends gears east. Connect external power, feed the input belt and keep the output clear. The plan allocates 240 plates/min for 120 gears/min. The assembler’s productivity module lifted delivery to **132 gears/min** in the test.

### Turn the workshop into a reusable line

1. Import the workshop. A refined factory that takes all its materials through external inputs and exports items can act as a **macro**.
2. Start another blank Nauvis factory. In **Planning**, set the output to 60 automation science packs/min. Supply copper plates and iron plates as external inputs.
3. Click the **iron gear wheel** in **Flow** and select **Gear workshop** from its matching macros. Inspect the ports before running the plan.

At the saved design rates, science uses 60 of the 120 gears each minute. The remaining 60 become an output. Try raising science demand to 150/min. Studio adds an input for the missing 30 gears/min. See [macros and external inputs](../docs/studio.md#macros-and-external-inputs-on-nauvis) for placement rules.

## Tungsten works

**Vulcanus** · [Studio design](studio/tungsten-works.json) · [Blueprint](studio/tungsten-works.txt) · [Vulcanus guide](../docs/space-age.md#vulcanus-in-studio) · [Studio screenshot](../docs/images/studio/vulcanus.png) · [Foundry close-up](../docs/images/vulcanus-foundries.png)

Nine foundries share a line that exports metallurgic science packs, tungsten plates and tungsten carbide. Each output has a target of **60/min**. Belts and pipes handle transport. Solar panels and accumulators supply power.

### Connect the factory

Supply tungsten ore, calcite and coal on the labeled belts. Connect lava and sulfuric acid to the fluid inputs. Use **Floorplan → Pins and collectors** to locate them. **Export** provides extraction units to place at your own deposits. Connect those sites to the factory and keep the stone outlet moving. A full stone belt can stop production.

| Supply per minute | Tungsten ore | Calcite | Coal | Lava | Sulfuric acid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Planned rate, rounded up | 733.4 | 23.9 | 360 | 11,911.2 | 5,400 |

### Read the simulation

Select **Produced** to see what the machines make. Switch to **Delivered** to see what crosses the output ports. Science consumes plates and carbide before they reach those ports.

![Tungsten plates during the 12-minute run. Delivery reaches 60 per minute while production rises to 144 and internal consumption to 80.](../docs/images/tungsten-rates.svg)

| Product | Planned production/min | Produced/min | Used inside/min | Delivered/min | Delivery target/min |
| --- | ---: | ---: | ---: | ---: | ---: |
| Metallurgic science pack | 60 | 60 | 0 | 60.5 | 60 |
| Tungsten plate | 140 | 144 | 80 | 60 | 60 |
| Tungsten carbide | 180 | 180 | 120 | 60 | 60 |

For plates, the plan needs 80/min for science plus 60/min to export. The test made 144/min and delivered 60/min. The extra four plates per minute accumulated inside the factory during measurement. Belts and buffers also explain why a short window can show slightly more science delivered than produced.

The [Vulcanus test](../factorio_eda/vulcanus/verify.py) checks average production and average delivery. Both must meet the export target. The test supplies inputs at the factory ports. In your own save, check the supply routes, power and stone outlet if delivery falls short.

## Blueprint gallery

Each blueprint is a single line of text. Copy it into **Import string** in Factorio. The map exchange string goes into the map generator.

| Build | Blueprint | What it needs |
| --- | --- | --- |
| Six sciences on Nauvis | [7,599 entities](blueprints/six-science.txt) | [Seed 77 map settings](blueprints/nauvis-77-map.txt), external power and room to drain six belts |
| Green circuits, shared cable | [11 × 11](blueprints/circuits-shared.txt) | Copper plates from the north, iron plates on both sides and power |
| Green circuits, dedicated cable | [15 × 13](blueprints/circuits-dedicated.txt) | Copper plates on the sides, iron plates from the north and south, and power |
| [Gear workshop](#gear-workshop) | [10 × 7](studio/gear-workshop.txt) | Iron plates and power |
| [Tungsten works](#tungsten-works) | [Vulcanus factory](studio/tungsten-works.txt) | Tungsten ore, coal, calcite, lava, sulfuric acid and a stone outlet |

### Six sciences on Nauvis

The [seed 77 compiler replay](../docs/images/six-science.gif) shows the production area. The copper mines, pumpjacks and some of the iron mines are outside the frame. The full factory spans **386 × 222 tiles**, including extraction. Its production core measures **119 × 113 tiles**.

Use the [map exchange string](blueprints/nauvis-77-map.txt) with Factorio 2.1.25 and Space Age. Seed 77 alone will give different resources. The benchmark uses peaceful mode, richer and more frequent resource patches, unlocked research and external electricity. It clears trees and rocks during construction. Align the blueprint’s offshore pump at `(54.5, -4.5)` and check the three pumpjacks against the oil field before building.

[Download all 24 minutes of belt counts](blueprints/six-science.csv). The default test scores minutes 9–12. Each output must deliver at least 60 packs in **each** measured minute. Production science delivered 54 in minute 9, so the default test failed. Replaying the same save for 24 minutes reproduced the first 12 counts on all six belts. Every belt exceeded 60 packs in every minute from 10 through 24.

To run the same search, activate the [project environment](../docs/installation.md) and run these commands from the repository root.

```sh
make technology
python -m factorio_eda.nauvis.run --verify --output build/six-science
```

The command writes the [offline inspector](../factorio_eda/nauvis/README.md), blueprint, generation trace and report to `build/six-science/`. A missed target returns a nonzero exit status after writing the report. Search results can vary with the native compiler. The published layout used placement seed 39.

<details>
<summary>Repeat the longer measurement on your generated save</summary>

Run this from the same directory. Each row lists the minute followed by automation, logistic, military, chemical, production and utility science packs delivered.

```sh
python - <<'PY'
from pathlib import Path
from shutil import copyfile

from factorio_eda.nauvis.run import replay

run = Path("build/six-science/extended")
run.mkdir(exist_ok=True)
copyfile(run.parent / "Nauvis-Science.zip", run / "Nauvis-Science.zip")
for sample in replay(run, ticks=24 * 3600):
    if sample["second"] % 60 == 0:
        print(sample["second"] // 60, *sample["totals"])
PY
```

</details>

### Comparing green circuit layouts

![Shared and dedicated cable production drawn at the same scale](../docs/images/circuit-layouts.png)

Both layouts take **270 copper plates/min** and **180 iron plates/min** and export **180 electronic circuits/min** on the west side. In the shared layout, split iron evenly between the two inputs. In the dedicated layout, split the copper into two 67.5/min feeds on the left and one 135/min feed on the right. Each iron feed takes 90/min.

Run `make structures CHECK_CELLS=--simulate-first` with the game libraries installed to reproduce the [cell search](../docs/reference/structures.md#reproduce-the-circuit-comparison). The two searches returned 87 and 75 candidate layouts, respectively. The gallery shows the first candidate from each search, tested in Factorio 2.1.25 with the base profile.

## Command-line examples

These JSON files describe input problems for the [command-line tools](../docs/reference/cli.md). Only the JSON files inside `studio/` are Studio checkpoints.

| Example | What to explore |
| --- | --- |
| [Two outputs](two-outputs.json) | [Generate a complete factory](../docs/reference/cli.md#generate-a-factory-from-a-map) with drills and two output belts. |
| [Open terrain](open.json), [obstacles](obstacles.json), [valley](valley.json), [separated](separated.json) and [limited iron](low-iron.json) | Compare placement, routing and resource limits across maps. |
| [Three science packs](multi-science.json) | Run `make science` for a larger layout. |
| [Graded cable](space-age/graded-cable.json), [rare circuits](space-age/rare-circuits.json) and [rare plates](space-age/rare-plates.json) | Study [quality and recycling](../docs/reference/synthesis.md). |
| [Iron track](tracks/iron.json), [inserter](composition/inserter.json) and [merge](composition/merge.json) | Inspect repeated production rows and connected cells with the [benchmark suite](../benchmarks/README.md). |
