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

The archive includes the working source tree, tests, examples, extracted base and Space Age technology, the studio's local icons, design revisions, older runs, maps, blueprints, exported saves and selected offline galleries. It omits the remote environment, game executable, compiler binaries, caches, logs, temporary optimization experiments and repository metadata. Keep this copy private. The optional `Factorio-EDA-experiments.tar.gz` holds the remaining optimization studies and generated results. Extract it in the same parent directory as the main archive to combine the two. Repack later with `python tools/package-project.py` while the studio is idle. Add `--experiments` to generate the supplemental archive.

Choose **Nauvis** or **Vulcanus** when creating a factory, or switch planets from **Map** or **Planning**. Each planet has its own stage history within the design. Studio uses Factorio 2.1.25. Planning, routing and blueprint export use the extracted technology data. The first placement compiles the native C++ kernel. Generating maps, reading saves and testing production use the installed game in temporary directories.

Choose **Import a world** to search your local saves, or drag a ZIP into Studio. **Factorio installation** lets you choose a different app or saves folder. Studio reads these locations and works on private copies. In **Map**, click an unloaded chunk to add it, or Shift-drag and choose **Load selected**. Imported world data lives in `.factorio-eda/worlds/` and is excluded from the transfer archive. Keep your original saves if you want to explore more land or test those designs after moving computers.

The default engine lookup checks Steam and the [standard macOS installation](https://wiki.factorio.com/Application_directory) before the local Linux launcher. For another location, use `ENGINE="/path/to/factorio.app" ./start-macos.command`. Run `make technology` with the same engine to refresh the recipe libraries. Use `EDA_TEST_ENGINE=.tools/factorio python -m pytest` in the project environment to include live game checks.
