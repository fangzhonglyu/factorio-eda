# Space Age in Studio

[Studio guide](studio.md) · [Tungsten works demo](../examples/README.md#tungsten-works) · [All guides](README.md)

Studio uses the installed Factorio 2.1.25 game for the recipe library, artwork, terrain generation and in-game tests. Run `make technology` to regenerate the stock base and Space Age data. On macOS the default engine lookup prefers the Steam game over a local Linux launcher. An explicit `ENGINE=/path/to/factorio.app` selects a different installation.

## Vulcanus in Studio

Choose **Vulcanus** when creating a design or use **Planet** in **Map** or **Planning**. Each planet has its own map, order, equipment, checkpoints and blueprint. When adding a planet, run **Map** to create its first checkpoint. Switching back restores the other planet's progress. Recent designs shows one project with both planets' output rates. **Save as** copies the completed stages of both planets. A downloaded stage checkpoint covers the selected planet.

1. **Map** lets you select a local save, import a Factorio save ZIP, generate [Vulcanus](https://wiki.factorio.com/Vulcanus) from a seed or start blank. An imported or generated map opens on a 448 × 448 tile region around the origin. Inspect buildings, lava, cliffs, demolisher territory, ore and acid geysers. Click an unloaded chunk to load it immediately, or Shift-drag a rectangle and choose **Load selected** to extend the map.
2. **Planning** starts with 60 metallurgic science packs per minute. Inspect the flow graph, change targets or choose solid intermediates to import. Ingredients without a local recipe arrive as shipments. The cargo landing pad receives the listed rates. The physical planner supports 37 normal-quality products, including the seven Vulcanus-exclusive recipes.
3. **Synthesis** assigns machines and accounts for the [foundry productivity bonus](https://wiki.factorio.com/Foundry). Click a product in **Flow** to customize its building and modules. Item transport defaults to belts. Robots require an explicit selection. If the belt router cannot find a layout, Studio reports the problem and keeps the previous checkpoint.
4. **Floorplan** lets you place the factory center, sizes the production window, calculates remote extraction requirements and locates the actual input and output tiles. Automatic siting avoids lava and cliffs and prefers unclaimed land. A specified center stays fixed unless a cargo landing pad requires a one-tile adjustment to its two-tile grid. Move or clear the center if the site is blocked. Remove ordinary rocks and vegetation before building.
5. **Placement**, **Routing** and **Refinement** show the production rows, trace the belts, add the pipes and check the wired power grid. Choose cleanup, downgrades and **Solar + storage** together in Refinement. Connect external power if solar is off. Keep the stone outlet clear so the foundries can run.
6. **Export** provides the Factorio blueprint and repeatable extraction units.
7. **Simulation** runs the refined factory in a temporary game at the planned coordinates. A blank map uses level ground. The test clears removable rocks and trees and leaves the lava and cliffs intact. It uses the factory’s solar grid when enabled and feeds items, fluids and cargo at the planned rates after startup buffering. Watch production and delivery curves during the selected warm-up and measurement periods. The default measures minutes 9–12. The test uses inserter capacity research and no production research bonuses. Only explicitly robot-based layouts receive logistics robots.
8. **Replay** shows the construction sequence. For a still image with local artwork, choose **Render** in Refinement or Export.

An output can also feed a recipe inside the factory. For example, 60 metallurgic science packs/min require 80 tungsten plates and 120 tungsten carbide/min at standard foundry productivity. To deliver 60 of each item as well, the production plan calls for 140 plates and 180 carbide/min. When unrestricted consumer pickups would put an export at risk, the belt layout uses circuit-controlled inserters to limit those pickups to their planned rate.

A factory with shipments includes one [cargo landing pad](https://wiki.factorio.com/Cargo_landing_pad) with filtered unloaders in belt mode. Factorio limits a planet to one pad. If a pad already exists, plan its location before placing the blueprint. Supply shipments separately.

Place the supplied extraction units on matching deposits, acid geysers and lava shores, then connect the belts, power and pipes to the factory. Drill counts assume continuous mining without modules or research. Pumpjack counts assume 100% well yield. The factory blueprint and verification fixture cover the core and its input and output connections. The map lists free sites and excludes ore and geysers already covered by compatible miners or pumpjacks. The routes from remote resource patches remain manual.

## Recipe planner

Open **Space Age planner** from the workspace or select a material in **Planning → Flow** and choose **Explore production recipes**. Pick a surface, product and quality. The result shows gross inputs, expected output by grade, crafts per minute, machine count and utilization. **Add to plan** saves a step. Click a remaining input to find a producer. **JSON** downloads the plan and **Recipe data** downloads the catalog.

The ledger balances products only on the same surface and at the same quality. For example, producing 60 normal gears/min on Nauvis and consuming 45 there leaves 15 gears/min. Moving consumption to Gleba leaves 60 gears/min on Nauvis and a demand for 45 on Gleba. The draft is local to the browser.

Expected yields include probabilistic products, quality promotion, catalyst returns and machine productivity. Fuel, spoilage, heat, power, research bonuses, shipping and physical space are separate checks. **Craftable here** checks the recipe and machine surface conditions. A recipe may still require unlocks or imported ingredients.

## Stock data

Of 662 recipe records, 651 are production recipes, including hidden recycling processes. Ten blueprint parameters and one unknown placeholder are excluded. The stock data includes 342 items, 33 fluids, 277 technologies, 12 resource prototypes, six surfaces and nine travel connections. The planner lists 17 crafting machine types and five playable quality levels. The counts below overlap because some recipes run on multiple surfaces.

| Surface | Recipes with an eligible machine | Physical support |
| --- | ---: | --- |
| Nauvis | 608 | Normal-quality layouts and blank-map macros |
| Vulcanus | 612 | Normal-quality production chains, maps, extraction units and blueprints |
| Fulgora | 610 | Recipe planning |
| Gleba | 616 | Recipe planning |
| Aquilo | 610 | Recipe planning |
| Space platform | 620 | Recipe planning |

The engine dump supplies quantities, multiple crafting categories, shared and independent roll probabilities, fractional recycling amounts and quality progression. Studio serves installed PNGs by known prototype names. Composite icons may use only their main layer. See [Wube's stock data](https://github.com/wube/factorio-data), [quality mechanics](https://wiki.factorio.com/Quality) and [surface conditions](https://lua-api.factorio.com/latest/types/SurfaceCondition.html).

## Current limits and planned work

- Connect Vulcanus extraction sites to the chosen factory footprint and verify the supply routes. Automate stone disposal and size utilities for the remote extraction equipment.
- Extend placement, item filters, macro ports and game measurements to mixed-quality production and recycling.
- Implement Fulgora scrap recovery, sorting and lightning protection, then Aquilo heating and cryogenic production. Keep using landing-pad supply assumptions.
- Defer Gleba, platforms and shipping. Gleba will require timed spoilage, nutrient flow and restart checks.
