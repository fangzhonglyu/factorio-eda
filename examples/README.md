# Factory demos

[Install Studio](../docs/installation.md) · [Build from scratch](../README.md#quick-start) · [Studio guide](../docs/studio.md)

Both factories use **Factorio 2.1.25 with Space Age**. They start on blank land, so you can inspect or change them without importing a world.

- **To edit a design**, choose **Import a design** on the Studio start page and select its JSON file from `examples/studio/`. Each opens at Refinement. Go back to any stage to see its settings, or use **Replay** to watch the build.
- **To build in Factorio**, copy the full line from the matching text file and paste it into **Import string**. On GitHub, use the file’s **Raw** view to copy the string or **Download raw file** to save the JSON.
- **To check the rates**, open **Simulation** and select **Run simulation**. The results below use the defaults of eight game minutes of warm-up followed by four minutes of measurement. Each figure is an average for that window from a single run.

## Gear workshop

**Nauvis** · [Studio design](studio/gear-workshop.json) · [Blueprint](studio/gear-workshop.txt) · [Build it step by step](../README.md#quick-start)

A 10 × 7 workshop takes iron plates from the west and sends gears east. Connect external power, feed the input belt and keep the output clear. The plan allocates 240 plates/min for 120 gears/min. The assembler’s productivity module lifted delivery to **132 gears/min** in the test.

### Turn the workshop into a reusable line

1. Import the workshop. A refined factory that takes all its materials through external inputs and exports items can act as a **macro**.
2. Start another blank Nauvis factory. In **Planning**, set the output to 60 automation science packs/min. Supply copper plates and iron plates as external inputs.
3. Click the **iron gear wheel** in **Flow** and select **Gear workshop** from its matching macros. Inspect the ports before running the plan.

At the saved design rates, science uses 60 of the 120 gears each minute. The remaining 60 become an output. Try raising science demand to 150/min. Studio adds an input for the missing 30 gears/min. See [macros and external inputs](../docs/studio.md#macros-and-external-inputs-on-nauvis) for placement rules.

## Tungsten works

**Vulcanus** · [Studio design](studio/tungsten-works.json) · [Blueprint](studio/tungsten-works.txt) · [Vulcanus guide](../docs/space-age.md#vulcanus-in-studio)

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

Simulation supplies inputs and collects outputs in a temporary game. In your save, check the supply routes, available power and room for byproducts if delivery falls short.

## Command-line examples

These JSON files describe input problems for the [command-line tools](../docs/reference/cli.md). Only the JSON files inside `studio/` are Studio checkpoints.

| Example | What to explore |
| --- | --- |
| [Two outputs](two-outputs.json) | [Generate a complete factory](../docs/reference/cli.md#generate-a-factory-from-a-map) with drills and two output belts. |
| [Open terrain](open.json), [obstacles](obstacles.json), [valley](valley.json), [separated](separated.json) and [limited iron](low-iron.json) | Compare placement, routing and resource limits across maps. |
| [Three science packs](multi-science.json) | Run `make science` for a larger layout. |
| [Graded cable](space-age/graded-cable.json), [rare circuits](space-age/rare-circuits.json) and [rare plates](space-age/rare-plates.json) | Study [quality and recycling](../docs/reference/synthesis.md). |
| [Iron track](tracks/iron.json), [inserter](composition/inserter.json) and [merge](composition/merge.json) | Inspect repeated production rows and connected cells with the [benchmark suite](../benchmarks/README.md). |
