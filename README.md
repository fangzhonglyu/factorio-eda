# Factorio EDA

**An automated factory compiler and EDA tool for Factorio**

## Inside Studio

![Studio’s Refinement stage rendering a Vulcanus foundry line with belts, pipework, solar panels and accumulators](docs/images/studio/vulcanus.png)

*[Tungsten works](examples/README.md#tungsten-works) on Vulcanus. Nine foundries, their supply lines and a solar grid fit into 72 × 77 tiles. The inspector shows the power budget and how many belts the compiler removed or moved.*

Follow a **Nauvis** factory from the recipe graph to an in-game test. The goal is **one science pack per second on each of six belts**. Click a screenshot to enlarge it.

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/studio/planning.png"><img src="docs/images/studio/planning.png" alt="Planning graph connecting raw materials to six science packs through 38 recipes"></a>
<strong>Planning</strong> · Trace an ingredient through 38 recipes. Select an item to see which saved factories can supply it.
</td>
<td width="50%" valign="top">
<a href="docs/images/studio/synthesis.png"><img src="docs/images/studio/synthesis.png" alt="Synthesis view with module controls, three assemblers and the belts and inserters for utility science"></a>
<strong>Synthesis</strong> · Pick machines, modules and beacons. Inspect the three assemblers that make utility science in this 9 × 9 cell.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/placement.png"><img src="docs/images/studio/placement.png" alt="Placement view showing connections between production rows and a falling placement cost curve"></a>
<strong>Placement</strong> · Watch the rows move and the cost fall. The inspector flags four regions likely to run out of belt space.
</td>
<td valign="top">
<a href="docs/images/studio/routing.png"><img src="docs/images/studio/routing.png" alt="Routing heat map comparing predicted and actual belt congestion with zero conflicts remaining"></a>
<strong>Routing</strong> · Compare the forecast with actual belt paths. The router connected 81 pairs of endpoints and cleared 152 initial conflicts.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/replay.png"><img src="docs/images/studio/replay.png" alt="Replay paused at routing round seven with six contested tiles remaining"></a>
<strong>Replay</strong> · Step backward through the build. Here, six tiles are still contested in routing round seven.
</td>
<td valign="top">
<a href="docs/images/studio/simulation.png"><img src="docs/images/studio/simulation.png" alt="Factorio delivery curves for all six science packs over 12 game minutes"></a>
<strong>Simulation</strong> · Compare production with delivery. All six belts beat the target. The lowest one-minute count was 62 packs.
</td>
</tr>
</table>

[Studio guide](docs/studio.md) · [Editable demos and blueprints](examples/README.md) · [Space Age planner](docs/space-age.md#recipe-planner)

## Installation

You’ll need Git, Conda, Make and a C++17 compiler. The project targets **Factorio 2.1.25 with Space Age**. See the [installation guide](docs/installation.md) for custom game paths and troubleshooting.

```sh
git clone https://github.com/fangzhonglyu/factorio-eda.git
cd factorio-eda
```

**Apple silicon macOS** — Install Factorio with Space Age through Steam or in Applications. The launcher creates the Conda environment on first use.

```sh
./start-macos.command
```

**Linux x86-64** — Create the environment and download the headless game once. Skip `make env` if the environment already exists.

```sh
make env
conda activate factorio-eda
make engine
make serve
```

Once the first launch finishes extracting game data, open **[Studio at 127.0.0.1:8765](http://127.0.0.1:8765/)**. Leave the terminal running. Ctrl+C stops the server.

### Quick start

- **Open the Vulcanus factory above.** Choose **Import a design** and select [`examples/studio/tungsten-works.json`](examples/studio/tungsten-works.json). Choose **Refinement → Render** to see the foundries or **Simulation → Run simulation** to test all three outputs.
- **Recreate the Nauvis tour.** Choose **Generate a map → Nauvis**, use seed `78` and keep the six science targets at 60/min each. In **Placement**, set **Candidates** to `2`. Enable **Clean up connections** and **Downgrade equipment** in **Refinement**.

<details>
<summary>Build a 120 gears/min workshop from scratch</summary>

1. Choose **Blank factory → Nauvis → Create factory**. Keep the default gear target and external iron plate input.
2. In **Planning**, select **Run through**, stop after **Synthesis** and choose **Start run**.
3. Run the three **Floorplan** steps in order. The workshop imports plates, so it needs no mines.
4. From **Placement**, use **Run through** and stop after **Refinement**.
5. Select **Export → Export blueprint**. Download **Blueprint**, paste the text into Factorio’s **Import string**, connect power and feed the belt 240 iron plates/min.

Select gears in another factory’s flow graph to [reuse the workshop as a macro](examples/README.md#turn-the-workshop-into-a-reusable-line).

</details>

## How Studio works with Factorio

### Game data and map generation

On first launch, Studio runs Factorio with `--dump-data` to read the game’s recipes, machines, fluids and technologies. It uses [separate mod configurations](factorio_eda/technology/engine.py) for the base game and Space Age. Run `make technology` to refresh both libraries.

**Generate a map** runs Factorio with `--create`, a seed and map settings. **Import a world** [copies the level data](factorio_eda/visualization/world.py) from a save ZIP into a private workspace. Studio leaves your saves and installation untouched. The copy excludes custom scripts and third-party mods, so modded worlds may be incomplete.

A [Lua map reader](factorio_eda/visualization/world.lua) queries the game for terrain, resources and buildings. Studio reserves occupied tiles and marks ore already covered by drills. Click a **32 × 32** chunk to load more land, or Shift-drag to select several. In **Floorplan**, set the factory center and pin the inputs and outputs.

### Measuring production and delivery

**Export** gives you a blueprint string. **Simulation** builds the layout in a temporary world and runs Factorio in `--benchmark` mode. A Lua script feeds external inputs, collects outputs and [streams counts](factorio_eda/verification/live.py) every five game seconds. By default, the factory warms up for eight game minutes before the four-minute test begins.

**Produced** counts everything the machines make. **Delivered** counts what reaches the output ports. In the [Vulcanus demo](examples/README.md#read-the-simulation), the foundries made 144 tungsten plates/min. Science consumed 80, the export belt delivered 60 and the remaining four per minute accumulated in buffers.

| Planet | How the test decides whether a factory passes |
| --- | --- |
| [Nauvis](factorio_eda/nauvis/view.py) | Every requested output must meet its target in every measured minute. |
| [Vulcanus](factorio_eda/vulcanus/verify.py) | Both average production and average delivery must reach the requested export rate. The test feeds the factory at its ports. Players connect remote mines, geysers and lava pumps in their own worlds. |

## VLSI algorithms for factory layout

In very-large-scale integration (VLSI), electronic design automation tools place cells on a chip and route wires between their pins. In Factorio, the cells are groups of machines and the pins are belt and pipe endpoints. A belt can reach the right assembler and still starve it if an upstream inserter takes too much.

### Synthesis and cell discovery

The [production solver](factorio_eda/synthesis/solver.py) uses linear programming to balance recipe rates, supplies, demand and byproducts. Technology mapping assigns those rates to machines. The resulting **netlist** records which machine supplies each consumer, what it sends and how much must arrive per minute.

For **180 green circuits/min**, the circuit assemblers need **540 copper cables/min**. The [cell search](docs/reference/structures.md#what-the-search-does) looks for groups that can pass cable directly between machines. It tries different orientations and checks whether enough inserters fit along the shared edges.

![Two layouts at the same scale. Sharing the middle cable assembler reduces the footprint from 15 × 13 to 11 × 11 tiles.](docs/images/circuit-layouts.png)

The middle cable assembler on the left feeds both circuit assemblers. Sharing it saves one machine and **38% of the footprint**. [Both layouts](examples/README.md#comparing-green-circuit-layouts) delivered 180 circuits/min for three consecutive minutes in Factorio.

### Floorplanning, placement and routing

1. **Floorplanning** sets the production area and reserves access to the pins. The [mining planner](factorio_eda/nauvis/belts/extraction.py) uses dynamic programming to fit parallel drill rows along both axes of a patch and picks the higher-throughput arrangement.
2. **Placement** uses [simulated annealing](factorio_eda/nauvis/belts/place.cpp) to swap, shift and mirror rows. Early moves can temporarily raise the cost to escape a poor arrangement. As the search cools, it favors shorter connections and tighter packing. A [congestion forecast](docs/reference/routability.md) can trigger another attempt with more room for belts.
3. **Routing** starts with a [minimum-cost assignment](factorio_eda/nauvis/belts/mosaic.py) between producer taps and consumers. The [belt router](factorio_eda/nauvis/belts/path.py) tracks direction and underground spans. When paths compete for a tile, it raises the cost of that tile and reroutes the competing belts.
4. **Refinement** trims unused belts and pipes, groups equal-length runs without adding belt turns, and tests whether cheaper machines still have enough capacity. The power pass places and connects poles, with optional solar panels and storage.

[Watch a placement and routing replay](docs/images/six-science.gif) · [Compiler architecture](docs/reference/architecture.md) · [Benchmarks](benchmarks/README.md) · [Command line](docs/reference/cli.md) · [All guides](docs/README.md)

*Factorio and its artwork belong to Wube Software. Factorio EDA is an independent project.*
