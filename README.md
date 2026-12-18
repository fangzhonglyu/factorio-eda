# Factorio EDA

**An automated factory compiler and EDA tool for Factorio**

## Studio

Pick a site on Nauvis and ask for six kinds of science at **60 packs per minute each**. Studio plans the mines, places the machines and routes the belts and pipes. Run the factory in Factorio to check all six outputs before you paste the blueprint into your save.

![Completed belt and pipe routes for a six-science factory on Nauvis](docs/images/studio/nauvis-routing.png)

[Build this six-science factory](#build-the-six-science-factory) · [Try a blueprint](examples/README.md#blueprint-gallery) · [Read the Studio guide](docs/studio.md)

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/studio/planning.png"><img src="docs/images/studio/planning.png" alt="Recipe graph for six science packs"></a>
<strong>Planning</strong><br>
Choose what to make on site. Click the gear icon in the recipe graph to reuse a saved gear workshop, or supply gears from your base by belt.
</td>
<td width="50%" valign="top">
<a href="docs/images/studio/synthesis.png"><img src="docs/images/studio/synthesis.png" alt="Module settings and the production cell for utility science"></a>
<strong>Synthesis</strong><br>
Choose the research you’ve unlocked. Set defaults for the whole factory, then click a product to change its machines or modules.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/placement.png"><img src="docs/images/studio/placement.png" alt="Production rows, their connections and the placement cost curve"></a>
<strong>Placement</strong><br>
Try several layouts on the same site. Turn on <strong>Reduce routing congestion</strong> to leave more space between rows where many belts need to pass.
</td>
<td valign="top">
<a href="docs/images/studio/routing.png"><img src="docs/images/studio/routing.png" alt="Heat map of belt congestion"></a>
<strong>Routing</strong><br>
Line up the outputs with your existing belts. Move a pin in <strong>Floorplan</strong> and choose <strong>Apply pins and reroute</strong> to keep the machines in place.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/replay.png"><img src="docs/images/studio/replay.png" alt="Replay paused during belt routing"></a>
<strong>Replay</strong><br>
Find out why a belt takes a detour. Step through the routing passes to see which belts competed for the same tile and which one moved.
</td>
<td valign="top">
<a href="docs/images/studio/simulation.png"><img src="docs/images/studio/simulation.png" alt="Live delivery rates and benchmark results for six science packs"></a>
<strong>Simulation</strong><br>
Click <strong>Run simulation</strong> to benchmark the design in Factorio. Studio builds it in a temporary world and plots live delivery rates against your targets.
</td>
</tr>
</table>

## Installation

Studio uses **Factorio 2.1.25 with Space Age**. You’ll need Git, Conda, Make and a C++17 compiler. The [installation guide](docs/installation.md) covers build tools and custom game locations.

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

`make engine` downloads the headless game into the project directory.

```sh
make env
conda activate factorio-eda
make engine
make serve
```

Run `make env` and `make engine` once. On later runs, activate the environment and run `make serve`.

### Quick start

Open [Studio](http://127.0.0.1:8765/) when the terminal prints the address. Leave the terminal open while you work.

#### Benchmark the gear workshop

1. Choose **Import a design** and open [`examples/studio/gear-workshop.json`](examples/studio/gear-workshop.json). The workshop is ready to test.
2. Select **Simulation → Run simulation**. Studio supplies the iron plates and counts the gears that leave the factory.
3. Check **Delivered** against the target of **120 gears/min**. The workshop passes if it delivers at least 120 gears in each minute after warm-up.

#### Build the six-science factory

1. Choose **Generate a map → Nauvis** and enter seed `78`.
2. In **Planning**, keep the target of 60 packs/min for each of the six sciences. Select **Run through** and stop after **Synthesis**.
3. Run the three **Floorplan** steps. Keep the default center and pin positions.
4. In **Placement**, set **Candidates** to `2`. Run **Placement** and **Routing**.
5. Enable **Clean up connections** and **Downgrade equipment**. Run **Refinement**.
6. Select **Simulation → Run simulation** to check all six outputs.
7. Choose **Export → Export blueprint**. Paste the downloaded text into Factorio’s **Import string**.

<details>
<summary>Build the gear workshop from scratch</summary>

1. Choose **Blank factory → Nauvis → Create factory**. Keep the default gear target and iron plate input.
2. Run through **Synthesis**, then run each **Floorplan** step.
3. From **Placement**, run through **Refinement**.
4. Export the blueprint. In Factorio, connect power and supply 240 iron plates/min.

To [reuse the workshop](examples/README.md#turn-the-workshop-into-a-reusable-line) in a science factory, click the iron gear wheel in **Planning → Flow** and select the workshop from the list of macros.

</details>

## How Studio works with Factorio

### Recipes and maps

On first launch, Studio runs Factorio with `--dump-data` to read the game’s recipes, machines and technologies. It builds [separate libraries](factorio_eda/technology/engine.py) for the base game and Space Age. Run `make technology` to rebuild them.

**Generate a map** passes your seed and map settings to Factorio’s `--create` command. **Import a world** reads the level data from a save ZIP. Studio [works on a private copy](factorio_eda/visualization/world.py) and leaves your saves and game directory untouched. It skips custom scripts and third-party mods, so modded worlds may be incomplete.

A [Lua script](factorio_eda/visualization/world.lua) reads terrain, buildings and resources. Studio keeps new machines clear of existing buildings and counts only the ore outside the reach of existing drills. If a patch can’t supply the factory, click nearby chunks to search for more ore or add an external ore input in **Planning**.

### Benchmarking a design

Once **Refinement** finishes, you can test the factory without exporting a blueprint or loading a save. Studio runs Factorio with `--benchmark`, supplies the external inputs and [samples the outputs](factorio_eda/verification/live.py) every five game seconds.

By default, the factory runs for eight game minutes to fill the belts and buffers. Studio then measures delivery for four minutes. On Nauvis, [each output must meet its target every minute](factorio_eda/nauvis/view.py). Increase the warm-up if long supply lines are still filling when measurement starts.

If **Delivered** falls short, check **Produced** and **Used here** before adding machines. A line that makes 120 gears/min and feeds 60 to science has only 60 left to export. If it makes enough for both, check the output belt for a bottleneck. Rerun the test after each change. You can reopen earlier layouts in [History](docs/studio.md#checkpoints-and-reruns).

## VLSI algorithms for factory layout

In chip design, a **netlist** tells the layout tool which pins to connect. Factorio EDA uses a netlist to connect groups of machines. Each connection specifies a material and a rate, so the compiler can size the belts and pipes that carry it.

### Synthesis and cell discovery

The [solver](factorio_eda/synthesis/solver.py) works back from the requested outputs. It uses linear programming to balance production and consumption for every ingredient. Once the compiler knows how many machines it needs, it searches for compact groups of machines, belts and inserters called **cells**.

Two assemblers making 180 green circuits/min need 540 copper cables/min. With a separate pair of cable assemblers for each, that takes six machines. The [cell search](docs/reference/structures.md#what-the-search-does) found a way to share the middle cable assembler. The smaller cell uses five machines and **38% less space**. [Both designs](examples/README.md#comparing-green-circuit-layouts) delivered 180 circuits/min in Factorio.

![The shared layout uses three cable assemblers on 11 × 11 tiles. The dedicated layout uses four on 15 × 13 tiles.](docs/images/circuit-layouts.png)

### Placement and routing

**Floorplanning** fixes the production area and the input and output pins. The [mining planner](factorio_eda/nauvis/belts/extraction.py) uses dynamic programming to fit drill rows on each patch. It tries both orientations and keeps the one that supplies more ore.

**Placement** uses [simulated annealing](factorio_eda/nauvis/belts/place.cpp) to move, swap and flip rows. Packing rows close together shortens the belts but can leave too little room to route them. The [congestion forecast](docs/reference/routability.md) lets the placer try wider gaps before it commits to a layout.

**Routing** starts with a [minimum-cost assignment](factorio_eda/nauvis/belts/mosaic.py) of suppliers to consumers. The [router](factorio_eda/nauvis/belts/path.py) tracks belt direction and underground crossings. When two routes claim the same tile, it raises the cost of that tile and reroutes the belts.

**Refinement** removes unused belts and pipes. It brings parallel runs together when it can preserve their length and avoid extra turns. If a slower belt can carry the full load, the compiler can switch to the cheaper tier. Run the [benchmark](#benchmarking-a-design) again to check that the change preserved throughput.

[Routing replay](docs/images/six-science.gif) · [Compiler architecture](docs/reference/architecture.md) · [Benchmarks](benchmarks/README.md) · [All guides](docs/README.md)

*Factorio and its artwork belong to Wube Software. Factorio EDA is an independent project.*
