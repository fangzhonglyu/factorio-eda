# Factorio EDA documentation

[Home](../README.md) · [Install Studio](installation.md) · [Build your first factory](../README.md#quick-start) · [Open a demo](../examples/README.md)

## Working in Studio

| I want to… | Start here |
| --- | --- |
| Open an existing save, generate terrain or start blank | [Maps, chunks and existing buildings](studio.md#import-or-generate-a-map) |
| Understand what each step does | [Design stages](studio.md#design-stages) |
| Select machines, modules, research or beacons | [Synthesis and equipment](studio.md#synthesis-and-equipment) |
| Connect two designs or extend a factory | [Macros and external inputs](studio.md#macros-and-external-inputs-on-nauvis) |
| Move the factory center, snap pins or reduce congestion | [Placement and routing](studio.md#placement-and-routing-on-nauvis) |
| Remove extra connections, downgrade equipment or add power | [Refinement](studio.md#refinement) |
| Compare production with delivered rates | [Simulation](studio.md#simulation) and [measured example](../examples/README.md#tungsten-works) |
| Save, share or replay a design | [Checkpoints and reruns](studio.md#checkpoints-and-reruns) |
| Build on Vulcanus or explore quality on other planets | [Space Age coverage](space-age.md) |
| Transfer a private project archive to a Mac | [Workspace transfer](workspace-transfer.md) |

## Command line and development

- [Command-line guide](reference/cli.md) covers generating a factory from a map file, looking up recipes and inspecting a design.
- [Benchmarks](../benchmarks/README.md) lists reproducible experiments, offline viewers and larger science factories.
- [Development and verification](reference/development.md) explains the toolchain, dependencies, tests and data extraction.

## Compiler reference

Read [architecture](reference/architecture.md) for the pipeline, [data formats](reference/intermediate-representations.md) for the files each pass exchanges and [algorithm choices](reference/algorithms.md) for the reasoning behind the searches.

| Topic | Guides |
| --- | --- |
| Recipes and production cells | [Synthesis and quality](reference/synthesis.md) · [Cell discovery](reference/structures.md) · [Composition](reference/composition.md) |
| Moving materials | [Local transport](reference/transport.md) · [Production tracks](reference/tracks.md) · [Periodic layouts](reference/periodic.md) |
| Placement and routing | [Floorplanning](reference/floorplan.md) · [Routability and repair](reference/routability.md) |
| Measuring layouts | [Verification](reference/verification.md) · [Nauvis six-science scenario](../factorio_eda/nauvis/README.md) |
| Historical studies | [Construction and footprint optimization](reference/optimization.md) · [Fixed-bus comparison](reference/sequential.md) |

The experiments refer to local files under `build/`. Use the commands in each guide to generate those files. Some historical measurements use earlier Factorio versions.
