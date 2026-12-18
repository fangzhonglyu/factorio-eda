# Factorio EDA

**An automated factory compiler and EDA tool for Factorio**

## Studio

Studio designs a factory to fit your map. You set the production rates and choose where the factory connects to your base. The compiler lays out the mines, machines, belts and pipes. You can test the blueprint in Factorio without changing your save.

![Completed belt and pipe routes for a six-science factory on Nauvis](docs/images/studio/nauvis-routing.png)

**Nauvis · Six science packs at 60/min each** · [Build this factory](#build-the-six-science-factory) · [Blueprint gallery](examples/README.md#blueprint-gallery)

<table>
<tr>
<td width="50%" valign="top">
<a href="docs/images/studio/planning.png"><img src="docs/images/studio/planning.png" alt="Recipe graph for six science packs"></a>
<strong>Planning · Reuse a factory</strong><br>
The recipe graph matches ingredients to your saved factories. A gear workshop can feed a science line and send spare gears to a separate output belt.
</td>
<td width="50%" valign="top">
<a href="docs/images/studio/synthesis.png"><img src="docs/images/studio/synthesis.png" alt="Module settings and the production cell for utility science"></a>
<strong>Synthesis · Choose equipment by recipe</strong><br>
Limit the design to your current research. Set machine and module defaults for the factory, then make exceptions for individual recipes.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/placement.png"><img src="docs/images/studio/placement.png" alt="Production rows, their connections and the placement cost curve"></a>
<strong>Placement · Leave room for belts</strong><br>
The tightest layout can leave too little room for belts. Studio can compare several layouts and spread rows apart where it expects congestion.
</td>
<td valign="top">
<a href="docs/images/studio/routing.png"><img src="docs/images/studio/routing.png" alt="Heat map of belt congestion"></a>
<strong>Routing · Connect to your base</strong><br>
Move an output to line up with your main bus. Studio can reroute the belts and pipes while keeping every production row in place.
</td>
</tr>
<tr>
<td valign="top">
<a href="docs/images/studio/replay.png"><img src="docs/images/studio/replay.png" alt="Replay paused during belt routing"></a>
<strong>Replay · Trace a detour</strong><br>
When two belts need the same tile, one has to move. Rewind the routing pass to see which connection forced the detour.
</td>
<td valign="top">
<a href="docs/images/studio/simulation.png"><img src="docs/images/studio/simulation.png" alt="Live delivery rates and benchmark results for six science packs"></a>
<strong>Simulation · Benchmark in Factorio</strong><br>
One run tests all six science lines. Studio builds the factory in a temporary world and measures how many packs reach each output. You can watch the rates live.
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

1. On the start page, choose **Import a design**. Open [`examples/studio/gear-workshop.json`](examples/studio/gear-workshop.json) from the repository.
2. Open **Simulation** in the top bar. Keep the eight-minute warm-up and four-minute test, then select **Run simulation**. Studio starts Factorio and supplies the iron plates.
3. The test passes if the workshop delivers at least **120 gears in each measured minute**. Compare **Produced** with **Delivered** to see how many gears the assembler made and how many reached the end of the belt.

<details>
<summary>Build the gear workshop from scratch</summary>

1. Choose **Blank factory → Nauvis → Create factory**. Keep the default gear target and iron plate input.
2. Choose **Run through → Synthesis**, then run each **Floorplan** step.
3. In **Placement**, choose **Run through → Refinement**. The workshop is ready to benchmark or reuse in another design.

</details>

<details>
<summary>Use the workshop to make automation science</summary>

1. On the start page, choose **Blank factory → Nauvis → Create factory**.
2. In **Planning**, replace the gear target with **60 automation science packs/min**. Keep iron plates as an input and add copper plates.
3. In **Flow**, select the iron gear wheel. Choose **Gear workshop** from the list of saved factories that make gears.

The plan allocates 60 of the workshop’s 120 gears/min to science and sends the other 60 to an output belt. Raise the target to 150 packs/min and Studio adds an input for the missing 30 gears/min.

</details>

#### Build the six-science factory

1. On the start page, choose **Generate a map**, select **Nauvis** and enter seed `78`.
2. In **Planning**, keep all six science packs at 60/min each. Choose **Run through** and set **Synthesis** as the last stage.
3. Open **Floorplan**. Run each of the three steps in the top bar. Keep the default center and pin positions.
4. In **Placement**, set **Candidates** to `2` so the compiler tries two layouts. Run **Placement**, then **Routing**.
5. In **Refinement**, enable **Clean up connections** and **Downgrade equipment**. Run **Refinement**.
6. Choose **Simulation → Run simulation** to test all six outputs.
7. Choose **Export → Export blueprint**. In Factorio, open **Import string** and paste the contents of the downloaded file.

<details>
<summary>Adapt the layout to your base</summary>

| Goal | Where to make the change |
| --- | --- |
| Use the machines you have unlocked | In **Synthesis → Technology tree**, lock the technologies you haven’t researched. |
| Change modules for one recipe | In **Synthesis → Flow**, select the product. Choose a building and fill its module slots. |
| Give belts more room | Enable **Reduce routing congestion** in **Placement** and rerun placement and routing. |
| Move an output without moving machines | In **Floorplan → Pins and collectors**, move the output pin and choose **Apply pins and reroute**. |
| Inspect a detour | Open **Replay**, choose **Routing** and use the arrow keys to step through the passes. |

Use [History](docs/studio.md#checkpoints-and-reruns) to reopen an earlier layout.

</details>

[Studio guide](docs/studio.md) · [More examples](examples/README.md) · [Command line](docs/reference/cli.md)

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
