# Factorio EDA

**A place-and-route compiler for Factorio.** It borrows algorithms from chip design to turn a map and a production spec into a blueprint, then runs the factory in-game to count what comes off each belt.

[Install](#installation) · [Quick start](#quick-start) · [Blueprints](examples/README.md#blueprint-gallery) · [Studio guide](docs/studio.md) · [Compiler internals](docs/reference/architecture.md)

![Compiler replay on Nauvis. Production rows move into place, the router clears conflicts, and Factorio measures six science belts.](docs/images/six-science.gif)

*The goal was one science pack per second on each of six belts. This animation replays the compiler trace for Nauvis seed 77 and 24 game minutes of belt counts from Factorio 2.1.25.*

[Factory blueprint](examples/blueprints/six-science.txt) · [Map exchange string](examples/blueprints/nauvis-77-map.txt) · [Minute-by-minute deliveries](examples/blueprints/six-science.csv)

## Six sciences, no bots

How do you fit **38 recipes** between the ore patches and six fixed output belts? The compiler used simulated annealing to try four layouts. Two had belt crossings it couldn’t resolve. A third left no room for a power pole near one of the rows.

The first attempt to route the surviving layout’s **81 belt connections** produced **183 conflicts**. Each red dot in the replay marks a contested tile or underground crossing. The router tears out competing paths, raises the cost of using those tiles and tries again. The finished blueprint has **7,599 entities**, including 40 mining drills and 221 pairs of underground belts.

Then the factory failed its first test.

After an eight-minute warm-up, purple science averaged **63.75 packs/min** against a target of 60. The individual counts were **54, 66, 63 and 72**. The verifier checks every minute on every belt, and minute nine came up six packs short. In a longer replay of the same build, all six belts beat the target for the next 15 minutes straight.

[Run the benchmark](examples/README.md#six-sciences-on-nauvis) · [How placement works](factorio_eda/nauvis/README.md#how-to-read-the-numbers) · [How the router handles congestion](docs/reference/routability.md)

## Two ways to make 180 green circuits a minute

The compiler can also discover small, repeatable layouts. Here it searched for ways to pass **540 copper cables per minute** directly from assembler to assembler, keeping every cable off the belts.

![Two generated circuit factories at the same scale. The shared design has three cable assemblers feeding two circuit assemblers. The dedicated design uses four.](docs/images/circuit-layouts.png)

The middle cable assembler on the left feeds **both** circuit assemblers. That layout uses one fewer machine and **38% less space**. Both designs delivered **180 circuits/min** for three consecutive minutes in Factorio.

[Shared blueprint](examples/blueprints/circuits-shared.txt) · [Dedicated blueprint](examples/blueprints/circuits-dedicated.txt) · [How the compiler finds cells](docs/reference/structures.md#what-the-search-does)

## Keeping the science line fed on Vulcanus

<table>
<tr>
<td width="49%">

<img src="docs/images/vulcanus-foundries.png" alt="Foundries, belts and pipes in a Vulcanus science factory rendered by Studio">

</td>
<td>

The [Tungsten works](examples/README.md#tungsten-works) exports plates and carbide while consuming both to make metallurgic science.

The science line needs **80 plates/min**. Another **60/min** must reach the export belt. The compiler puts circuit-controlled inserters on the shared line to limit how many plates the foundries take.

[Editable design](examples/studio/tungsten-works.json) · [Blueprint](examples/studio/tungsten-works.txt)

</td>
</tr>
</table>

![Tungsten plate rates measured in Factorio. Over the last four minutes, the factory made 144 per minute, used 80 internally and delivered 60.](docs/images/tungsten-rates.svg)

## Working in Studio

- **Build around an existing base.** [Import a save](docs/studio.md#import-or-generate-a-map) and click unexplored chunks to load more land. Existing buildings reserve space and working drills claim the ore beneath them. Studio works on a private copy.
- **Reuse a factory as a component.** Click a product in the recipe graph to find [saved factories that make it](docs/studio.md#macros-and-external-inputs-on-nauvis). Surplus becomes an output. A shortfall gets an input port.
- **Steer the search.** Pin the factory center and belt endpoints, choose modules per recipe or let the placer [move rows away from congestion](docs/reference/routability.md#repacking-from-the-forecast). After routing, try cheaper equipment and add solar power.
- **Explore Space Age.** Studio builds normal-quality factories on Nauvis and Vulcanus. The [recipe planner](docs/space-age.md#recipe-planner) models quality, productivity and recycling across all five planets and space platforms.

## Installation

Use **Factorio 2.1.25 with Space Age**, Git, Conda, Make and a C++17 compiler. See the [installation guide](docs/installation.md) for prerequisites, custom game paths and troubleshooting.

```sh
git clone https://github.com/fangzhonglyu/factorio-eda.git
cd factorio-eda
```

**Apple silicon macOS** — Install the game through Steam or in Applications. The launcher creates the Conda environment on first use.

```sh
./start-macos.command
```

**Linux x86-64** — The first run needs the environment and the headless game. Skip `make env` if the environment already exists.

```sh
make env
conda activate factorio-eda
make engine
make serve
```

Open **[Studio on localhost](http://127.0.0.1:8765/)** once the game libraries finish extracting. Keep the terminal open. Ctrl+C stops the server.

## Quick start

**Explore a finished factory.** Choose **Import a design** and open `examples/studio/tungsten-works.json`. Use **Replay** to step through construction or **Simulation → Run simulation** to reproduce the tungsten chart above.

**Build a gear workshop from scratch.**

1. Choose **Blank factory → Nauvis → Create factory**. In **Planning**, keep the default of 120 gears/min supplied by an external iron plate belt.
2. Select **Run through → Synthesis → Start run**. Click a product in **Flow** to inspect its building and modules.
3. In **Floorplan**, run **Production window**, **Extraction discovery** and **Pins and collectors** in order.
4. From **Placement**, use **Run through** and stop after **Refinement**. Open **Render** to inspect the line.
5. Select **Export → Export blueprint**. Download **Blueprint**, paste the text into Factorio’s **Import string**, then connect power and supply 240 iron plates/min.

[All demos](examples/README.md) · [Documentation](docs/README.md) · [Command line](docs/reference/cli.md) · [Benchmarks](benchmarks/README.md) · [Development](docs/reference/development.md)

*Factorio EDA is an independent project. Factorio and its game artwork belong to Wube Software.*
