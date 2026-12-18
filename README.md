# Factorio EDA

**An automated factory compiler and EDA tool for Factorio**

## Studio

![Studio’s routing diagram for six science packs on Nauvis. The belts run from 40 production blocks to six outputs on the right.](docs/images/studio/nauvis-routing.png)

This factory makes six kinds of science packs on Nauvis. Each output belt has a target of **60 packs a minute**. All six met it in every minute of the four-minute test.

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/studio/planning.png"><img src="docs/images/studio/planning.png" alt="Recipe graph for six science packs"></a>
<strong>Planning</strong><br>
The graph shows all 38 recipes. Click an item to see which factories can supply it.
</td>
<td width="50%" valign="top">
<a href="docs/images/studio/synthesis.png"><img src="docs/images/studio/synthesis.png" alt="Utility science assemblers, belts and inserters"></a>
<strong>Synthesis</strong><br>
Choose machines, modules and beacons. This row uses three assemblers to make utility science.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/placement.png"><img src="docs/images/studio/placement.png" alt="Production rows, their connections and the placement cost curve"></a>
<strong>Placement</strong><br>
The compiler moves rows to shorten belt runs. The graph shows the current cost and the best cost so far.
</td>
<td valign="top">
<a href="docs/images/studio/routing.png"><img src="docs/images/studio/routing.png" alt="Heat map of belt congestion"></a>
<strong>Routing</strong><br>
The heat map shows where belts compete for space. The router cleared 152 conflicts across 81 connections.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/replay.png"><img src="docs/images/studio/replay.png" alt="Routing round seven in the replay"></a>
<strong>Replay</strong><br>
Step through the routing passes. After seven passes, six tiles still had competing routes.
</td>
<td valign="top">
<a href="docs/images/studio/simulation.png"><img src="docs/images/studio/simulation.png" alt="Delivery rates for six science packs over 12 game minutes"></a>
<strong>Simulation</strong><br>
Each line tracks one belt. The lowest count after warm-up was 62 packs in one minute.
</td>
</tr>
</table>

[Studio guide](docs/studio.md) · [Demos and blueprints](examples/README.md) · [Space Age planner](docs/space-age.md#recipe-planner)

## Installation

Use **Factorio 2.1.25 with Space Age**. Install Git, Conda, Make and a C++17 compiler.

```sh
git clone https://github.com/fangzhonglyu/factorio-eda.git
cd factorio-eda
```

### macOS on Apple silicon

Install Factorio through Steam or put it in Applications. The launcher creates the Conda environment on the first run.

```sh
./start-macos.command
```

### Linux x86-64

Create the Conda environment and install the headless game.

```sh
make env
conda activate factorio-eda
make engine
make serve
```

For later runs, use `conda activate factorio-eda` and `make serve`.

### Quick start

Open [Studio](http://127.0.0.1:8765/) when the terminal prints the address. Keep the terminal open. Press Ctrl+C to stop the server.

To build the six-science factory, use the same map and settings.

1. Choose **Generate a map**, select **Nauvis** and enter seed `78`.
2. In **Planning**, keep all six science packs at 60/min. Select **Run through** and stop after **Synthesis**.
3. Run each **Floorplan** step. Keep the default center and pin positions.
4. In **Placement**, set **Candidates** to `2`. Run **Placement** and **Routing**.
5. Select **Clean up connections** and **Downgrade equipment**. Run **Refinement**.
6. Open **Simulation** to test the factory or **Export** to download the blueprint.

<details>
<summary>Build a small gear factory on a blank map</summary>

1. Choose **Blank factory → Nauvis → Create factory**. Keep the target of 120 gears/min.
2. Run through **Synthesis**, then run each **Floorplan** step.
3. From **Placement**, run through **Refinement**.
4. Export the blueprint and paste it into Factorio’s **Import string**. Connect power and supply 240 iron plates/min.

You can [reuse this factory](examples/README.md#turn-the-workshop-into-a-reusable-line) anywhere you need gears.

</details>

[Installation and troubleshooting](docs/installation.md) · [Command line](docs/reference/cli.md)

## How Studio works with Factorio

### Game data

On the first run, Studio calls Factorio with `--dump-data`. It reads recipes, machines, fluids and technologies from the game. It builds [separate libraries](factorio_eda/technology/engine.py) for the base game and Space Age. Run `make technology` to update them.

### Maps and saves

To generate a map, Studio passes the seed and map settings to Factorio’s `--create` command. To open a save, it [copies the level data](factorio_eda/visualization/world.py) from the ZIP. Studio never writes to your saves or game directory. The copy leaves out custom scripts and third-party mods.

A [Lua script](factorio_eda/visualization/world.lua) reads the terrain, buildings and ore patches. The compiler avoids existing buildings and excludes ore that drills already cover. Click a chunk to load another 32 × 32 tiles. Shift-drag to select several chunks.

### Simulation

Studio builds the factory in a temporary world and runs Factorio with `--benchmark`. A Lua script supplies external inputs and counts what leaves each output. Studio [reads the counts](factorio_eda/verification/live.py) every five game seconds.

**Produced** counts what the machines make. **Delivered** counts what reaches the output. If a factory makes 120 gears a minute and uses 60 for science, it has 60 left to export.

By default, Studio lets the belts fill for eight game minutes. It then measures four minutes. On Nauvis, [every output must meet its target](factorio_eda/nauvis/view.py) in each of those four minutes.

## VLSI algorithms for factory layout

Chip designers place cells and route wires between their pins. Factorio EDA does the same with groups of machines. Belts and pipes carry the materials. Each connection has a direction and a required rate.

### Synthesis and cell discovery

The [solver](factorio_eda/synthesis/solver.py) uses linear programming to find how often each recipe must run. The compiler assigns that work to machines. It records each supplier, consumer, material and rate in a **netlist**.

Take green circuits. To make 180 a minute, two assemblers need 540 copper cables a minute. The [cell search](docs/reference/structures.md#what-the-search-does) tries layouts where inserters pass the cable straight from one machine to the next.

![Two circuit layouts at the same scale. The left layout shares a cable assembler. The right layout gives each circuit assembler its own pair.](docs/images/circuit-layouts.png)

On the left, the middle cable assembler feeds both circuit assemblers. That saves one machine and **38% of the space**. [Both layouts](examples/README.md#comparing-green-circuit-layouts) made 180 circuits a minute in Factorio.

### Placement and routing

**Floorplanning** sets the factory bounds and the input and output pins. The [mining planner](factorio_eda/nauvis/belts/extraction.py) uses dynamic programming to fit rows of drills on each patch. It tests both directions and keeps the one that yields more ore.

**Placement** uses [simulated annealing](factorio_eda/nauvis/belts/place.cpp). The compiler moves, swaps and flips rows. Early in the search it can accept a worse layout to escape a local minimum. Later it favors short connections and tight rows. The [congestion forecast](docs/reference/routability.md) shows where the belts need more room.

**Routing** [matches suppliers to consumers](factorio_eda/nauvis/belts/mosaic.py) at minimum cost. The [router](factorio_eda/nauvis/belts/path.py) checks belt direction and underground crossings. When two belts need the same tile, it raises the cost of that tile and tries new paths.

**Refinement** cuts dead ends from belts and pipes. It moves parallel runs together when it can keep the same length and avoid extra turns. It tries cheaper equipment, checks capacity and connects the power poles.

[Routing replay](docs/images/six-science.gif) · [Compiler architecture](docs/reference/architecture.md) · [Benchmarks](benchmarks/README.md) · [All guides](docs/README.md)

*Factorio and its artwork belong to Wube Software. Factorio EDA is an independent project.*
