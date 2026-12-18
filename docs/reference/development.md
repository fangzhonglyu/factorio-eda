# Development and verification

[All guides](../README.md) · [Command-line guide](cli.md) · [Benchmarks](../../benchmarks/README.md)

This compiler turns a map and exact output demands into a material balance,
machine counts and a transfer graph. It models base-game and Space Age recipes,
including item quality, quality modules, built-in productivity and recycling.
It searches the transfer graph for repeated production cells, places equipment
within each candidate and routes local transfers. The composition pass selects
compatible cells and stitches them into larger, reusable blocks. The inspector
exports blueprints and runs selected designs in a temporary Factorio world.
The [floorplanner](floorplan.md) places a hierarchy on the original map,
connects drills to the production cells, and routes belts to fixed outputs.
See the [architecture](architecture.md).

## Run the checks

Follow [installation](../installation.md) to create and activate the Conda
environment and locate the game. Run these targets from the repository root.

| Command | What it checks |
| --- | --- |
| `make test` | Python tests. Tests needing libraries or a live game can skip if prerequisites are absent. |
| `make lint` | Ruff lint and format checks. |
| `make verify` | Extract both libraries, check dependencies and sample maps, run tests and build the example viewers with game measurements. |
| `EDA_TEST_ENGINE=.tools/factorio python -m pytest` | Include tests that launch Factorio. Use the path to your app or game directory for a custom install. |

Use `conda run -n factorio-eda make verify` if shell activation is unavailable.
See [the benchmark guide](../../benchmarks/README.md) for larger experiments.
An environment and game already installed locally can run the checks offline.

## Linux prerequisites

The locked setup expects Git, Bash, Make, a C++17 compiler, curl, tar, xz and, on older glibc hosts,
`ar` from binutils. If missing on RHEL, these are the corresponding packages
for an administrator to install with `dnf install git bash make gcc-c++ curl tar xz binutils`.

## Reproduce the toolchain

- On Linux, `make env` uses the explicit package URLs in `conda-linux-64.lock`
  and exact Python package versions in `requirements.lock`. It isolates the
  environment from packages in `~/.local`. To test a second copy, run
  `tools/create-env.sh --prefix /absolute/path/to/a/new/environment`.
- `environment.yml` is a solver-based alternative. Run
  `PYTHONNOUSERSITE=1 conda env create -f environment.yml` from the repository root.
  Package builds may vary when solving. Other platforms are untested.
- `make engine` downloads [Factorio headless 2.1.25](https://factorio.com/get-download/2.1.25/headless/linux64)
  into the ignored directory `.tools/`. On older glibc hosts it can extract
  [Debian's libc6 runtime](https://deb.debian.org/debian/pool/main/g/glibc/) there
  for the engine subprocess only. It never modifies system libraries. To install
  offline, supply `FACTORIO_ARCHIVE` and, if required, `LIBC_DEB` as absolute
  paths to the two archives named in [the bootstrap script](../../tools/fetch-engine.sh).
- With an existing headless installation, skip `make engine` and use
  `make verify ENGINE=/path/to/factorio`. The root must contain `bin/x64/factorio`
  and `data/`. The engine uses fresh temporary config, mod and output directories.
  Integration test counts target the pinned release. Generated files stay in
  `build/` and can be regenerated independently of user saves and mods.

To process an already exported stock profile without running Factorio, provide the
source version and matching mod profile. Use a separate output directory for
experiments with other releases.

```bash
python -m factorio_eda extract --profile space-age --version 2.1.25 \
    --dump /path/to/data-raw-dump.json --output build/imported
```
