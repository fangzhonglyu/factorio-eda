# Inspect and verify a checkpoint

Run the examples below from the repository root with the `factorio-eda`
environment active. `make verify` rebuilds the libraries, runs the unit tests,
generates fixtures and performs the in-game checks. Its last command writes a
standalone viewer (`build/viewer.html`). Open the file directly in a browser.

## Inspect alternatives

Select a checkpoint at the top. **Layout** shows terrain, tile footprints, terminal
diamonds and oriented equipment. For unplaced snapshots it shows only the map and
terminals. **Flow** shows operation-level rates. Before mapping, material pools
represent unresolved assignments. After mapping, each line aggregates the transfers
of one material and grade between two operations. Toggle **Instances** to see the
individual machines and their assigned transfers.

- Drag the drawing to pan, use the wheel or zoom buttons, press **F** to fit,
  and press **Esc** to clear the selection and material filter.
- Select a machine, patch or group. **Hierarchy** searches by object ID, material
  or prototype. When two layouts share the same surface and dimensions, switching
  checkpoints keeps the camera and matching group or entity selection.
- Select a material in the legend to limit visible connections. **Transfers**
  searches endpoints and materials. The inspector reports the exact transfer rate
  and a path when present. Group totals include only edges crossing the boundary.
- Curved layout lines are unrouted requirements. Routed connections follow the
  sequence of physical channels. A dashed route uses underground transport.
  The drawing represents connectivity, without simulating individual belt items.

Bundle your own snapshots with a matching library. Add `--simulate` to run a
placement check on each layout and a throughput test on each routed design.
Earlier snapshots receive no in-game result.

```bash
library=build/technology/base/library.json
python -m factorio_eda view "$library" build/checkpoints/shared.json \
    build/checkpoints/local.json --output build/comparison.html
```

## Import into Factorio

The inspector's **Blueprint** button lets you copy or save the string. Placement
studies are labeled explicitly. CLI export requires a routed checkpoint unless
you pass `--layout-only`. Omitting `--output` prints the string to standard output.

```bash
python -m factorio_eda blueprint "$library" build/checkpoints/smelter.json \
    --output build/smelter.txt
python -m factorio_eda blueprint "$library" build/checkpoints/shared.json \
    --layout-only --output build/shared-placement.txt
```

The exporter uses resolved world coordinates, clockwise Factorio 2.x directions,
machine and recipe quality, module requests, underground endpoint roles and copper wires. The
[import string](https://wiki.factorio.com/Blueprint_string_format) contains the
equipment. Align it with the ore, provide external electricity and keep the output
clear. It does not recreate terrain, resources or the test power source.

## Run the headless harness

```bash
python -m factorio_eda simulate "$library" build/checkpoints/shared.json --layout-only
python -m factorio_eda simulate "$library" build/checkpoints/smelter.json \
    --warmup 1200 --window 3600 --windows 3
```

The Python driver creates a private mod directory and temporary save. The
[Lua fixture](../../factorio_eda/verification/control.lua) imports the actual string,
probes the cursor offset, seeds the specified ore rectangles and builds the
blueprint at the expected map coordinates. It checks the entity count, prototype
names, positions, assembler recipes, directional transport entities and underground
roles. See the engine's [blueprint stack API](https://lua-api.factorio.com/latest/classes/LuaItemStack.html).
The fixture uses level terrain. Blocked rectangles are enforced by the database
before export. No player save or personal mod configuration is used.

Throughput tests currently cover Nauvis, basic solid-resource patches and item
outputs at belts or chests. The fixture enables recipes without granting research
bonuses, unlocks the configured quality tiers, installs requested modules,
checks exact inserter filters and connects external power at an accessible pole.
It meters each external item input onto its reserved belt lane at the design's
draw rate, limits credit during backpressure,
and drains the specified quality at each terminal on every tick, including warmup. It records deliveries
and ore depletion separately for each measurement window. Ore is seeded densely.
The supply ceiling is checked against measured depletion rather than enforced by
throttling the drills.

Durations are in ticks at 60 ticks per game second. The default 20-second warmup
is followed by three 60-second windows. For every terminal and every patch, the
aggregate rate must meet its bound. Within a single window a deviation of less
than one unit is permitted to accommodate discrete item counts. Exit code 0 means
the requested checks passed, 1 means a measured rate missed its bound, and 2
indicates invalid input or an engine error. A placement-only result makes no rate
claim. Short runs cannot rule out long-term starvation or inventory buildup.
