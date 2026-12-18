# Place and route a factory

The [offline viewer](../build/factory/index.html) shows seven complete
layouts. Select **Valley** to inspect a narrow passage or **Two outputs**
to trace deliveries to two independently measured sinks. Use **Production
groups** to inspect a placed group and **Blueprint** to get the import
string. The inspector lists both an initial routing cost and the cost
of the selected layout. Lower is better.

## Start with JSON

Use the project Conda environment and run `make technology` once. The
following command reproduces the two-output benchmark from its map.

```bash
lib=build/technology/base/library.json
python -m factorio_eda floorplan "$lib" examples/two-outputs.json --from-map \
    --machines electric-mining-drill electric-furnace assembling-machine-2 \
    --output build/my-factory --simulate
```

The output directory holds `mapped.json`, `factory.json`, `blueprint.txt`,
`index.html` and `report.json`. Omit `--simulate` to skip the game run.
Omit `--machines` to let synthesis select equipment. That can change the
machine graph, the exact covers and the layout. When automatic discovery
cannot route a multi-output map, the driver retries with separate outputs
in cell discovery. A failed bounded search leaves a diagnostic report.

## Start with a hierarchy

Pass the mapped checkpoint and one or more catalogs generated for that
mapping. With no catalogs the compiler discovers cells automatically.
The following example uses the [composition examples](composition.md),
including the saved iron and circuit block. It also leaves standalone
cells and fully composed blocks available to the selector.

```bash
python -m factorio_eda floorplan "$lib" build/checkpoints/synthesized.json \
    build/composition build/composition-parts build/structures/shared \
    --covers 2 --max-cells 2 --variants 5 --output build/factory/hierarchy --simulate
```

The [hierarchical example](../build/factory/hierarchy/index.html) uses
two mining groups, a copper smelter array and a ten-machine block. It
delivered 90 circuits/min at each outlet. The placement group transforms
retain each child's local coordinate system and the original machine IDs.

## Measurements

`make verify-factories` runs [the suite](../benchmarks/factory.py) using
Factorio 2.0.77. It rebuilds the measured viewer and writes a
[comparison report](../build/factory/comparison.json). `make factories`
builds layouts only and replaces those local results. The five circuit
cases below use normal quality, no modules, 15 drills, 13 electric
furnaces and five assembling machine 2s. Every measured window used
180 iron ore/min and 270 copper ore/min. There were no item imports.

| Blueprint | Surface belts | Underground pairs | Splitters | Circuits/min |
| --- | ---: | ---: | ---: | ---: |
| [Open](../build/factory/open/blueprint.txt) | 234 | 2 | 2 | 180 |
| [Separated deposits](../build/factory/separated/blueprint.txt) | 241 | 3 | 2 | 180 |
| [Valley](../build/factory/valley/blueprint.txt) | 249 | 5 | 2 | 180 |
| [Obstacles](../build/factory/obstacles/blueprint.txt) | 281 | 3 | 2 | 180 |
| [Two outputs](../build/factory/two-outputs/blueprint.txt) | 273 | 4 | 3 | 90 + 90 |

Seed 7 was tested in the engine after a 180-second warmup, in three
120-second windows. Each individual outlet met its rate in every window.
The [low-iron case](../build/factory/low-iron/report.json) is rejected
during synthesis. Its iron supply covers only 120 of 180 ore/min.
The [merger test](../build/factory/merge/blueprint.txt) converted two
external 15 ore/min supplies into 30 plates/min. The [Space Age test](../build/factory/rare/blueprint.txt)
used rare plate inputs to produce 90 rare circuits/min at each outlet.

For the five mining maps and seeds 7, 13 and 29, the initial greedy
placements yielded complete static routes in 11 of 15 searches. With
annealing and retries, all 15 searches found a route. This comparison
includes additional routing attempts during annealing. Seeds 13 and 29
were checked statically. Use `--iterations 0` to keep only the greedy
initialization and `--seed` to choose a repeatable random stream.

The engine fixture supplies electricity, creates rich patches on clear
ground, meters any fixed imports and continuously drains the output
tiles. Obstacles are enforced by the compiler. A blueprint carries the
entities, not the map or ore. In a save, line up the drills with the
matching deposits, connect power and keep the output belts clear.

## Search boundaries

1. [Binding](../factorio_eda/floorplan/model.py) maps parent transfers to
   physical pins. Each machine must occur once. The driver uses exact
   covers and explores several combinations of rigid cell and block
   variants. One mining group per deposit uses facing electric drills,
   a central collector and local poles. Its full rectangle must fit inside
   the deposit. Large or irregular mines can require a different generator.
2. [Placement](../factorio_eda/floorplan/place.py) samples legal starting
   poses near connected groups and fixed terminals. Annealing tries
   translations, quarter turns and swaps. The estimate penalizes long
   connections, obstructed elbows, crowded directional bins and blocked
   pin approaches. Detailed route failures can restart the search from
   another legal pose. Cover changes happen between annealing runs.
3. [Routing](../factorio_eda/floorplan/router.py) uses directional A* and
   retries blocked connections earlier in the routing order. Left and right
   lanes persist around isolated turns. Underground crossings reserve both
   mouths and the entire span on that axis. Cross-axis spans may overlap.
   New tunnels cannot run beneath keepouts or placed groups. The router
   supports equal per-lane splits and two-input merges with one splitter
   per junction. Unequal splits, arbitrary splitter trees, side loading,
   fluids and logistics robots remain outside this pass.
4. [Assembly](../factorio_eda/floorplan/build.py) remaps local paths to
   original transfers, joins pole networks with legal relay sites and
   validates the routed checkpoint. Final ranking uses the sum of group
   areas, 10 per local belt tile or external tile of travel, 5 per charged
   bend, 23 extra per tunnel crossing, 30 extra per splitter and 15 per
   pole. This is a ranking heuristic. No optimality claim follows.

By default the driver considers three covers of up to five production
groups, four combinations per cover and 1,600 annealing steps per
combination. `--placements` controls detailed probes beyond the seed,
`--retries` controls routing attempts and `--surface-only` disables new
underground belts. Existing local belts retain their original tiers.
