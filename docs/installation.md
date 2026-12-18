# Installing Studio

[Home](../README.md) · [Quick start](../README.md#quick-start) · [Demo files](../examples/README.md) · [All guides](README.md)

Studio is a local web app. The Python process runs the compiler and serves the interface at [127.0.0.1:8765](http://127.0.0.1:8765/). You open that address in your browser.

## Before you start

| | Apple silicon Mac | Linux x86-64 |
| --- | --- | --- |
| Python environment | Native arm64 Conda, such as [Miniforge](https://github.com/conda-forge/miniforge#download) | Conda for Linux x86-64 |
| Build tools | Xcode Command Line Tools for Git, Make and Clang | Git, Bash, Make, C++17 compiler, curl, tar and xz. Older glibc systems may need `ar` from binutils. |
| Game data | Factorio 2.1.25 with Space Age installed locally | `make engine` downloads the 2.1.25 headless distribution. An existing installation with Space Age also works. |

The setup scripts support these two platforms. They install Python and the project dependencies into a Conda environment named `factorio-eda`. Use a terminal where `conda --version` works. On Mac, use a native terminal with Rosetta disabled. If you need the command line tools, run `xcode-select --install` first.

## Get the project

```sh
git clone https://github.com/fangzhonglyu/factorio-eda.git
cd factorio-eda
```

Run all commands from this directory. If you received a private workspace archive, follow [workspace transfer](workspace-transfer.md) instead of cloning.

## Apple silicon macOS

Install the game in Steam, `/Applications` or `~/Applications`. Start Studio with the same command each time.

```sh
./start-macos.command
```

The launcher creates the environment on first use and reuses it afterward. For a game installed elsewhere, pass the full path to the app bundle.

```sh
ENGINE="/Volumes/Games/Factorio.app" ./start-macos.command
```

To run the steps manually, use `make env` once, then `conda activate factorio-eda` and `make serve`. The launcher uses `clang++` unless you set `CXX`.

## Linux x86-64

```sh
make env
conda activate factorio-eda
make engine
make serve
```

Skip `make env` if the named environment already exists. `make engine` installs the game in `.tools/factorio/` inside the project. If you already have an installation, skip that step and use `make serve ENGINE=/opt/factorio`, replacing the path with the directory containing `bin/x64/factorio` and `data/`.

On subsequent launches, activate the environment and run `make serve` again. Keep the `ENGINE` setting if you used a custom path.

## Open the workspace

The first launch reads recipes from the game and creates the base and Space Age libraries under `build/technology/`. Wait for the terminal to print the workspace address. Open [Studio](http://127.0.0.1:8765/) and try the [gear workshop](../README.md#quick-start). The first placement compiles a small C++ program.

Leave the terminal running. Press Ctrl+C there to stop Studio. Closing a browser tab leaves the server running. For a remote machine, forward the port over SSH or through your editor. The server listens on loopback.

### Where your files go

| Location | Contents |
| --- | --- |
| `build/designs/` | Your revisions, simulation results and blueprint exports. Back this up before clearing build outputs. |
| `build/map-survey/` | Locally generated map data |
| `build/technology/` | Extracted recipe and prototype libraries |
| `.factorio-eda/` | Installation preferences and private copies of imported worlds |

Studio treats your game installation and saves folder as read-only. To find saves stored elsewhere, open **Factorio installation** on the start page and choose the folders. Keep your original save ZIP. A downloaded design checkpoint includes the loaded terrain but omits the save itself.

Once the libraries exist, blank-map design and blueprint export work offline. Map generation, save import, exploring new chunks and simulation still need the matching game. A full installation supplies artwork for renders. Missing artwork falls back to schematic symbols.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| `factorio-eda already exists` | Activate it with `conda activate factorio-eda`. If activation is unavailable, use `conda run --no-capture-output -n factorio-eda make serve`. |
| Missing game or Space Age data | Verify the game version and expansion, then supply `ENGINE` as shown above. On Linux, run `make engine` if you need a local copy. |
| Missing library or changed game data | With the environment active, run `make technology` to refresh both profiles. Supply the same `ENGINE` path as for startup. Restart Studio afterward. |
| Address already in use | Run `make serve PORT=8766` or `PORT=8766 ./start-macos.command` and open [port 8766](http://127.0.0.1:8766/). |
| Placement cannot find a compiler | Install a C++17 toolchain and run `make serve CXX=clang++` or `make serve CXX=g++`. |
| A demo fails to import | Use **Import a design** with the JSON under `examples/studio/`. Check that the library is Space Age 2.1.25. The text files are Factorio blueprint strings. |

For pinned dependencies, offline archives and test commands, see [development and verification](reference/development.md).
