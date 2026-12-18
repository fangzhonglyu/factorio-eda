# Move a private workspace to Apple silicon

[Installation](installation.md) · [Studio guide](studio.md) · [All guides](README.md)

For a single design, choose **Checkpoint** in Studio and use **Import a design** on the other computer. To move a whole workspace, including its local history and build results, use a private archive.

## Create the archive

While Studio is idle, run the following from the project root with the `factorio-eda` environment active.

```sh
python tools/package-project.py
```

Transfer `build/migration/Factorio-EDA-macOS-arm64.tar.gz` privately. It can contain designs, maps, exported saves and local game data. The archive includes the working source, docs, tests, examples, extracted technology libraries, design revisions, earlier runs, blueprints and selected offline galleries. The game executable, Conda environment, compiler binaries, caches, logs and Git metadata stay behind.

**Keep your original saves.** Imported worlds in `.factorio-eda/worlds/` and the installation preferences are excluded. On the destination Mac, import the original save again to explore new chunks or run simulations for an imported world.

The optional `python tools/package-project.py --experiments` creates a second archive, `Factorio-EDA-experiments.tar.gz`, with additional optimization studies and generated results.

## Open it on the Mac

Follow the [Mac prerequisites](installation.md#before-you-start). Use a new directory to keep the transferred projects separate from any existing workspace.

```sh
mkdir -p ~/Projects/transferred-factories
cd ~/Projects/transferred-factories
tar -xzf ~/Downloads/Factorio-EDA-macOS-arm64.tar.gz
cd factorio-eda
./start-macos.command
```

If you also transferred the experiments archive, extract it in `~/Projects/transferred-factories` alongside the main archive. Both unpack under `factorio-eda/`.

Open [Studio](http://127.0.0.1:8765/) and check **Recent designs**. Use **Factorio installation** to choose the game and saves folder. See [Mac startup](installation.md#apple-silicon-macos) for a custom game path and [troubleshooting](installation.md#troubleshooting) for port and environment issues.
