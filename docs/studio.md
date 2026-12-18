# Using Factorio EDA Studio

[Install Studio](installation.md) · [Open a demo](../examples/README.md) · [Space Age](space-age.md) · [All guides](README.md)

Start Studio and open [the workspace](http://127.0.0.1:8765/).
For a first build, try the [gear workshop](../examples/README.md#gear-workshop).
This guide covers the full workflow, from picking a site to measuring delivery.

- [Start from a save, seed or blank map](#import-or-generate-a-map)
- [Follow the design stages](#design-stages)
- [Save, rerun and replay](#checkpoints-and-reruns)
- [Place production and route connections](#placement-and-routing-on-nauvis)
- [Refine the layout](#refinement) and [measure delivery](#simulation)
- [Choose equipment](#synthesis-and-equipment) or [reuse a factory](#macros-and-external-inputs-on-nauvis)
- [Connect the outputs](#output-ports-on-nauvis)

Choose **Nauvis** or **Vulcanus** when starting a factory. The **Planet**
dropdown in **Map** and **Planning** switches between their stage histories.
Targets, settings, terrain, previews and exported blueprints belong to the
selected planet. **Recent designs** groups both under one name. **Save as**
copies both planets. You can also open a cached Nauvis map or import a
stage checkpoint.

## Import or generate a map

Choose **Import a world** to search local Factorio saves by name, or drop a
save ZIP on the workspace. Studio detects the game and standard saves folder.
Use **Factorio installation** or **Change folders** to specify different paths.
Studio only reads those folders. It stores your preferences and a private
copy of the selected world under `.factorio-eda/`.

Choose **Generate a map** to start from a seed, or **Blank factory** for an
empty canvas. In an existing design, use **Map → Import** or **Map → Generate**,
then run Map to replace that planet's map.

Studio loads the area around the origin automatically. The starting area is
768 × 768 tiles on Nauvis and 448 × 448 on Vulcanus. In **Map**, click an
unloaded 32 × 32 tile chunk to load it immediately. To add a larger area,
Shift-drag a rectangle and choose **Load selected**. Drag to pan. Each request
can add up to 256 chunks within tiles −1024 to 1023 on either axis.
Loading land preserves the factory, completed stages and blueprint. Use
**Floorplan** to center the layout in the expanded area. Load connecting
chunks wherever belts, pipes or power must cross a gap.

Studio reserves the footprints of existing buildings and excludes unloaded
tiles. The Map inspector separates free resource tiles from those in reach
of existing drills and pumpjacks. A partially mined patch may still have
usable ground. **Extraction discovery** checks how many new drills fit and
what they can supply. If the available rate is too low, **View map** lets
you load more land. **Add as inputs** returns to Planning and switches the
affected resources to external feeds for their full demand.

A local Factorio installation with Space Age reads the save and generates missing
chunks in a temporary copy. If the planet has never been visited, Factorio
creates it in that copy. Studio accepts saves up to 512 MiB and keeps only
game data in `.factorio-eda/worlds/`. The original save stays unchanged.
Custom scripts and third-party mods are excluded, so modded worlds can be
incomplete or fail to load.

[Vulcanus](space-age.md) uses belts, inserters and pipes by default.
Select robots explicitly in **Synthesis** to use them. Imported solid
ingredients arrive at the cargo landing pad. The factory and individual
extraction blueprints are available from **Export**.

## Design stages

Choose **Blank factory** on Nauvis to design a reusable macro. Once the
libraries have been extracted, this works offline. The empty map has no
ore, oil or water. Planning starts with 120 gears per minute supplied by
an external iron plate input.
Change the requested output and supply its ingredients through external
ports. Refine the design to make an eligible macro available to other factories.

| Stage | Controls and results |
| --- | --- |
| Map | Import a world, generate a map or start blank. Explore more chunks and inspect buildings, ore, water, cliffs and enemy structures. |
| Planning | Select outputs, optional external inputs and reusable macros. Inspect recipe flows and material demand. |
| Synthesis | Choose research, buildings and modules. Click a product in **Flow** to customize its equipment. Browse the cell library and inspect mapped rows. |
| Floorplan | Set the factory center on the map or enter coordinates. Size the production window, discover extraction sites and snap interface pins to the edges. |
| Placement | Tune the search and optionally repack to reduce congestion. Follow placement progress, current and best loss, and accepted moves. |
| Routing | Control negotiation retries and local detours. Track routed connections, conflicts and congestion. |
| Refinement | Choose connection cleanup, equipment downgrades and solar power in one run. Inspect changes, construction costs and the rendered factory. |
| Export | Download the blueprint on any map. |
| Simulation | Run the refined factory in Factorio. Compare live production and deliveries with target rates. |
| Replay | Play the physical build or jump to a phase. Available after Placement. |

## Checkpoints and reruns

Use **Run** for one stage or **Run through** to batch stages up to the next
interactive sequence. Floorplan steps expand under the top bar.
**Pause after stage** lets the current stage finish and saves its result.
Cancel stops the worker immediately and preserves earlier completed stages.
Reopen the design to resume from the next step. New designs get a unique
name such as **Factory 1**. Click the name to change it. The workspace and
**Recent designs** show output icons with the requested rates per minute.
Each factory appears once in the list. A rerun keeps earlier checkpoints
and replaces downstream results in a new revision of that factory. Use
**History** to reopen any revision. **Save as** copies completed stages
to an independent design and keeps pending edits open in the copy.

Select any completed stage and choose **Checkpoint** to download a portable
JSON design containing its settings, loaded terrain, results and the physical state
needed to continue. **Import a design** restores the saved stages with the
matching Space Age technology version. Checkpoints omit the save ZIP. On
another computer you can keep designing on loaded ground and export blueprints.
Import the original save to explore new chunks or run a production test.

The line below the preview tracks the current compiler operation and elapsed
stage time. Open the final **Replay** stage to revisit the map, production
plan, synthesis summary and floorplan, then step through the physical build.
Choose a phase, drag the timeline, use the arrow keys or press Space to play
and pause. **Open full replay** opens the detailed trace in a separate tab.

In Refinement and Export, **Render** draws the refined factory using local
game art where available. Missing sprites appear as schematic symbols.
Use **Save PNG** to download the current view. On a Mac, pan with two
fingers and zoom by pinching or holding Control or Command while scrolling.

The server runs one compiler worker at a time. Closing a browser tab leaves
it running while the server stays up. Stage records and exports live under
`build/designs/<id>/`. Generated Nauvis maps are cached in
`build/map-survey/<seed>/`. **Map** links to the original unbuilt world when
it exists in the cache. Blueprint export works offline.
A local game installation supplies artwork. For the optional offline renderer,
see the [Nauvis benchmark](../benchmarks/README.md#six-sciences-on-a-generated-nauvis-map).

## Placement and routing on Nauvis

Generated maps default to seed 78. Studio starts with normal-quality
equipment and external electricity. Choose a center in Floorplan to position the production rows.
The first preview checks the window and pin approaches. **Use nearest clear
center if blocked** is on by default on Nauvis. The inspector shows the
requested and chosen tiles and explains any shift. Clear the checkbox to
require an exact match. Manually positioned pins stay fixed.
Extraction, pipes and outgoing belts can extend past the window. **Snap to
edges** resets manual positions and places all inputs against the west edge
and outputs against the east edge. The core includes space for pipe headers,
splitters and pumps. The highlighted terminal tiles touch the outside of
the outline. You can override individual positions after snapping. Use
**Apply pins and reroute** after a pin-only edit to keep the production rows
in place. **Clear all** restores automatic placement.

Run each Floorplan step and inspect its preview. Select **Continue** or the
next step in the top bar. You can revisit completed steps. The last step
commits the floorplan.

**Extraction discovery** checks pumpjack sites and drill tracks. **Mixed**
allows both drill sizes on separate runs. **Electric only** restricts the
installed drills. The **Mixed max** and **Electric max** views show full-patch
capacity before depletion. Floorplan selects enough tracks for the order.
Placement rechecks consumers, footprints and pipe access. Use **Mines** to
see the final assignment. See [extraction and floorplanning](../factorio_eda/nauvis/README.md#extraction-and-floorplanning)
for the standalone patch report and modeling assumptions.

**Reduce routing congestion** uses the [placement forecast](reference/routability.md)
to try up to three additional placements per candidate. The search penalizes
rows in contested areas and can widen each gap by one tile. The inspector
compares overloads, projected conflicts and peak demand. The original
placement survives if no trial improves the forecast without worsening these
measures. Detailed routing can still find conflicts.

## Refinement

Select any combination of [refinement options](../factorio_eda/nauvis/README.md#studio-refinement)
and run Refinement once. **Clean up connections** removes unused belts and
pipes and groups equal-length routes toward the core while limiting turns.
**Downgrade equipment** uses lower tiers where capacity still meets demand.
The inspector shows cleanup counts and substitutions. **Solar + storage**
adds panels and accumulators. With solar off, connect the poles to external power.

## Simulation

Open **Simulation** as soon as Refinement finishes. Choose a warm-up of 0–30
game minutes and a measurement window of 1–30 minutes. The defaults are 8
and 4 minutes. The engine supplies external inputs in a temporary world.
Blank designs use level ground. **Delivered** shows what reaches the outputs.
**Produced** compares machine output with total demand, including ingredients
used by the factory itself. Both plot rolling rates every five game seconds.
The table shows measured production, internal use and delivery alongside the
plan. Buffers can fill or empty during the measurement window. Hover over a
sample to inspect it. A missed target leaves the blueprint available.
See the [Tungsten works results](../examples/README.md#read-the-simulation) for an example.

## Synthesis and equipment

Open **Cell library** from any stage to browse the available layouts, even
before running Synthesis. Each discovery catalog under `build/` has its own
tab. Inspect its cells, inputs and outputs or open **Catalog & blueprints**
when the standalone viewer is available. The **Nauvis** tab groups examples
by physical layout and lists recipes that use each template. It also shows
paired rows and the shared oil bank with example loads.

In **Synthesis**, select an icon in **Technology tree** to inspect its
prerequisites and unlocks. Locking research blocks its dependents. Unlocking
it enables its prerequisites. Set assembler and module limits, then choose
shared or dedicated beacons, or clear **Use beacons** to disable them.
Click a product in **Flow** to choose a compatible building and fill its
module slots. **Apply to all** clears individual choices and restores the
current defaults across the design. Nauvis keeps the planned material supply
when productivity improves. Vulcanus recalculates ingredient demand.
The policy applies to production recipes, machines, modules and drills. The
router assumes compatible belts, inserters and medium poles are available.
**Mapped rows** shows the current order before mirroring, routing and final
beacon substitutions. Rerun Synthesis to generate these rows for older
designs. Use Refinement for the final construction bill.

## Macros and external inputs on Nauvis

In Planning, adding an input cuts off local production of that ingredient.
The optional rate is a supply ceiling. Leave it blank to size the feed from
demand. Large imports split into parallel ports marked `#2`, `#3` and so on.
Inputs can be items or water, crude oil, petroleum gas, lubricant and sulfuric
acid. The blueprint requires a real upstream supply at
each input. No items are created at a port.

Refine a factory with one or more item outputs supplied entirely through
external belt or pipe inputs. It automatically becomes a macro. **Download
macro** saves a portable checkpoint with its layout, ports and rates.
Use **Import a design** to add it to a different workspace.
On the **Flow** graph in Planning or Synthesis, click any item, including
a final output, to see matching macros beside it. A plus sign marks items
with saved suppliers. Each match shows its inputs, capacity and whether
it can meet the current demand. Select a
compatible macro to replace local production or an external input. On
a generated or imported map, click to set its upper-left tile. On a blank map the studio
places it automatically and you can move it in Planning. Rebuild from Planning
to apply the change. The macro runs at its saved rates subject to input limits.
Priority splitters serve local consumers first and send the remainder to
public output pins. When demand exceeds production, an additional input
pin supplies the difference. Requested and surplus exports of the same item
share one pin. A design can consist entirely of macros.

Use **Extend factory** on a finished design. For reusable designs this opens
a new blank project in Planning with the saved production machinery fixed.
Connections can reroute terminal belts and relocate obstructing solar panels.
For a factory that depends on the original terrain or has fluid outputs,
the action copies the project and opens Planning on the same map. Compiling
the copy can move equipment. The original project is preserved.

The parent can synthesize the inputs itself, or expose them as
external ports. One instance per supplied product is supported. The entire
module and its approach must fit on land outside the movable production
window. Reusable modules currently require item outputs and no local extraction.

For example, the [gear workshop](../examples/README.md#gear-workshop)
takes 240 iron plates per minute at its planned rate of 120 gears/min. With 60 gears/min consumed by automation science, the output pin
gets the remaining 60 gears/min. Raising science demand to 150/min instead
adds an input for 30 gears/min. These are design rates. Use
**Simulation** to check delivery.

## Output ports on Nauvis

Use **Add output** and **×** in Planning.
Each eastbound belt port supports up to 1,500 requested items per minute.
The supported fluid outputs are water, crude oil, heavy oil, light oil,
petroleum gas, lubricant and sulfuric acid. Each fluid port has an east-facing
pump and a dedicated pipe at the pinned tile, with a per-port limit of 72,000
fluid units per minute. Leave room for the pump and its inlet to the west.
Oil refining can require a co-product outlet or a larger flow at an existing
outlet. Drain the reported surplus to prevent backpressure. The simulation
collects it automatically. Long oil lines use parallel pumps sized to the
total required flow, including the extraction reserve.
