# Factorio EDA

Turn a production target into a **Factorio blueprint**. Studio runs locally in your browser. Choose what to make per minute, see which machines and materials you need, then let Studio place the machines and route the belts and pipes. Run the design in Factorio to check what actually reaches the outputs.

[Install](#installation) · [Quick start](#quick-start) · [Try a demo](examples/README.md) · [Studio guide](docs/studio.md) · [All documentation](docs/README.md)

![A row of foundries on Vulcanus with parallel belts, pipes, inserters and power lines](docs/images/vulcanus-foundries.png)

*Part of a metallurgic science factory on Vulcanus, rendered in Studio with local Factorio artwork.*

## What can I build?

- **Plan around a real base.** Import a save or generate a map. Studio reserves existing buildings and accounts for mining equipment already on a patch. Your original saves stay untouched.
- **Reuse a production line.** Build on a blank map, then select an item in another factory’s flow graph to find saved designs that can supply it.
- **Test a design before building it.** Inspect routing conflicts, try cheaper equipment or add solar power. Watch production and delivery in a temporary Factorio world, then replay how the layout came together.

Studio builds normal-quality factories on **Nauvis** and **Vulcanus**. The [Space Age planner](docs/space-age.md) also covers recipes and quality on Fulgora, Gleba, Aquilo and space platforms.

## Installation

Use **Apple silicon macOS** or **x86-64 Linux** with Git, Conda, Make and a C++17 compiler. The project targets **Factorio 2.1.25 with Space Age**. See [setup and troubleshooting](docs/installation.md) for prerequisites and custom installation paths.

```sh
git clone https://github.com/fangzhonglyu/factorio-eda.git
cd factorio-eda
```

**macOS** — Install Factorio with Space Age through Steam or in Applications, then run the launcher. It sets up the Conda environment on first use.

```sh
./start-macos.command
```

**Linux** — Create the environment and install the local headless game once. Skip `make env` if the environment already exists.

```sh
make env
conda activate factorio-eda
make engine
make serve
```

The first launch extracts the recipe libraries. When the server is ready, open **[Studio at 127.0.0.1:8765](http://127.0.0.1:8765/)**. Keep the terminal open and press Ctrl+C to stop. On Linux, future launches need only `conda activate factorio-eda` and `make serve` from the project directory.

## Quick start

Start without a save. Plan for **120 gears per minute** with an external supply of **240 iron plates per minute**.

1. Select **Blank factory → Nauvis → Create factory**. In **Planning**, keep the default gear target and external iron plate input.
2. Choose **Run through**, stop after **Synthesis**, and select **Start run**. Open **Flow** to inspect the recipe and machine choice.
3. In **Floorplan**, run **Production window**, **Extraction discovery** and **Pins and collectors** in order. The workshop imports its plates, so it needs no mines.
4. From **Placement**, use **Run through** and stop after **Refinement**. Inspect the finished line or choose **Render** for a closer look.
5. In **Export**, select **Export blueprint** and download **Blueprint**. Paste the text into Factorio’s **Import string**, connect power and feed the input belt.

You can run **Simulation** after Refinement. Compare **Delivered** with your target. Our workshop delivered **132 gears/min** thanks to its productivity module. For a factory that also consumes its own products, [see how production and delivery differ](examples/README.md#read-the-simulation).

## Demos

Choose **Import a design** in Studio and open a JSON file from `examples/studio/`. Both demos open at Refinement. The text files go directly into Factorio.

| Factory | What to try | Studio design | Blueprint |
| --- | --- | --- | --- |
| [Gear workshop](examples/README.md#gear-workshop) | Reuse a 120 gears/min line in another factory | [JSON](examples/studio/gear-workshop.json) | [Text](examples/studio/gear-workshop.txt) |
| [Tungsten works](examples/README.md#tungsten-works) | Deliver 60/min each of metallurgic science, tungsten plates and carbide while sharing intermediates | [JSON](examples/studio/tungsten-works.json) | [Text](examples/studio/tungsten-works.txt) |

See the [demo walkthroughs and measured rates](examples/README.md) for hookup instructions and results. For scripting and development, start with the [command-line guide](docs/reference/cli.md), [benchmarks](benchmarks/README.md) or [compiler architecture](docs/reference/architecture.md).

*Factorio and its game artwork belong to Wube Software. Factorio EDA is an independent project.*
