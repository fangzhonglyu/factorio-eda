# Move a private workspace to Apple silicon

Use a native arm64 Terminal. Install [Miniforge for macOS arm64](https://github.com/conda-forge/miniforge#download) if you do not already have an arm64 Conda installation. Run `xcode-select --install` once if you need Apple's command line tools for the C++ placer. Open a new terminal after installing Conda.

Extract into a **new directory** so the saved revisions stay together.

```sh
mkdir -p ~/Projects
cd ~/Projects
tar -xzf ~/Downloads/Factorio-EDA-macOS-arm64.tar.gz
cd factorio-eda
./start-macos.command
```

Visit [the local studio](http://127.0.0.1:8765/). Leave Terminal running. Control-C stops it. Subsequent launches use the same command. The launcher creates the named Conda environment once, using Python 3.11 and the pinned wheels in `requirements.lock`. It reuses any environment named `factorio-eda`. If a previous installation was interrupted, run `conda run -n factorio-eda python -m pip install --only-binary=:all: -r requirements.lock`. Manual startup is `make env`, then `conda activate factorio-eda`, then `make serve`. Set `PORT=8766` if needed.

## What travels with the workspace

The archive includes the working source tree, tests, examples, extracted base and Space Age technology, the studio's local icons, design revisions, older runs, surveys, blueprints, exported saves and selected offline galleries. It omits the remote environment, game executable, compiler binaries, caches, logs, temporary optimization experiments and repository metadata. Keep this copy private. The optional `Factorio-EDA-experiments.tar.gz` holds the remaining optimization studies and generated results. Extract it in the same parent directory as the main archive to combine the two. Repack later with `python tools/package-project.py` while the studio is idle. Add `--experiments` to generate the supplemental archive.

Select an existing design, or start on a cached survey such as seed 78. Planning through refinement uses the bundled technology data. The first placement compiles the native C++ kernel. A fresh map or a new game export requires your own Factorio + Space Age installation. This workspace was built with 2.0.77. Use that version for matching maps and prototypes. A different game version can change the terrain or rules.

The studio looks for the [standard or Steam installation](https://wiki.factorio.com/Application_directory). For another location, use `ENGINE="/path/to/factorio.app" ./start-macos.command`. The tool uses temporary mod and save directories. The Linux headless downloader is unnecessary on macOS. For a different game version, back up the workspace before replacing the technology library with `make technology ENGINE="/path/to/factorio.app"`. Old checkpoints require their original technology version.
