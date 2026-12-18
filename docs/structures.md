# Discover production cells

A production cell is a local layout with a contract for every input and output.
The discovery pass reads the machines and transfers of a mapped checkpoint.
It can return several ways to implement the same part of the graph. A cell can
be inspected, exported or simulated on its own before choosing its global position.

The default search uses fast inserters and straight surface tracks. The
[extended search](transport.md) adds two-lane assignment, long-handed
access and underground crossings across repeated cells.
The [track search](tracks.md) chooses longitudinal belts and the reach of
each row's inserters together, then distributes demand across repeated units.
The [periodic search](periodic.md) considers partial grids, changes of
inserter reach across seams and alternate row offsets before physical routing.
The [composition pass](composition.md) reads any of these catalogs together
with its parent checkpoint. It retains the machine coordinates inside each
child while rebuilding the connections at its boundary.

## Reproduce the circuit comparison

```bash
conda activate factorio-eda
make structures
```

Run `make verify` to include in-game measurements for the first shared,
dedicated and separate-output candidates. The following results use the benchmark's assembling
machine 2 restriction. The search sees the actual instances and their rates.
It contains no item-specific arrangement, machine ratio or circuit layout.

| Selected candidate | Shared producers | Dedicated producers |
| --- | ---: | ---: |
| Unit composition | 3 cable, 2 circuit | 2 cable, 1 circuit |
| Repetitions | 1 | 2, mirrored |
| Footprint in tiles | 11 × 11 | 15 × 13 |
| Fast inserters for direct insertion | 6 | 8 |
| Belt tiles | 20 | 26 |
| Medium poles | 4 | 6 |
| Mean machine load | 100% | 83.33% |
| Circuits/min measured in three windows | 180, 180, 180 | 180, 180, 180 |
| Local layout | [Inspector](../build/structures/shared/index.html) | [Inspector](../build/structures/dedicated/index.html) |
| Factorio import string | [Shared](../build/structures/shared/first.txt) | [Dedicated](../build/structures/dedicated/first.txt) |

Both cells need external power, 270 copper plates/min and 180 iron plates/min.
Use the colored terminals in the inspector to distribute the plates across
the individual belts. The shared layout takes copper from the north and iron
from both sides. The circuit output runs west along the bottom. Each cell
aggregates two outgoing transfers on a single belt. Reaching the two original
90/min sinks independently from either cell still requires global distribution.

### Keeping two outputs independent

The [separate-output cell](../build/structures/balanced/index.html) uses
assembling machine 3s and includes four iron smelters. It needs 270 copper
plates, 144 iron ore and 36 additional iron plates per minute, split evenly
between its two halves. Each half has its own input belts. Its
[blueprint](../build/structures/balanced/first.txt) exposes two 90/min outputs.

In the first shared-feed trial a pair of nominally identical branches delivered
93 and 87 circuits/min. A saturated upstream inserter can take items before the
next machine gets a turn. The search now detects input lanes shared across units
with different output belts, tries independent feeds, and can widen the pitch
to make room. It also checks units with a shared output when spare crafting
capacity lets one unit take extra material and strand a second ingredient on
another unit's belt. It favors fewer contested feeds at equal internal flow and
machine count. This is a ranking heuristic. The headless check still measures
each terminal separately.

## Run the pass

```bash
library=build/technology/base/library.json
python -m factorio_eda discover "$library" build/checkpoints/synthesized.json \
    --output build/structures/shared --simulate-first
python -m factorio_eda simulate "$library" build/structures/shared/cell-001.json \
    --warmup 1800 --window 3600 --windows 3
```

Use a dedicated output directory for each run. Open `index.html` to compare
the alternatives, click the port markers to inspect their parent transfer IDs,
and use **Blueprint** to copy the selected candidate. Only the first candidate
is measured by `--simulate-first`. The other candidates pass static checks.
The CLI saves measurements before returning status 1 for a throughput miss.
Rebuilding without simulation produces an unmeasured viewer.

| Option | Default | Meaning |
| --- | ---: | --- |
| `--max-machines` | 5 | Maximum machines in one connected unit |
| `--max-copies` | 8 | Upper bound on disjoint instances used in an array |
| `--budget` | 600 | Connected subsets considered beyond single machines |
| `--beam` | 80 | Partial geometric arrangements retained per placement step |
| `--variants` | 3 | Alternatives retained per motif and copy count |
| `--arm-rate` | 120 | Assumed items/min per fast inserter, adjustable downwards |
| `--belt` | transport-belt | Prototype for local surface transport |
| `--tracks` | off | Search one or two rows along continuous belts, with parallel copies at saturation |
| `--periodic` | off | Search a finite patch of a periodic layout. Mutually exclusive with `--tracks` |
| `--periodic-budget` | 480 | Maximum patch proposals per motif and copy count in periodic search |
| `--long-handed` | off | Include two-tile reach for machine-to-belt transfers in either direction |
| `--dual-lane` | off | Allow two independent streams per track and assign exact pickup filters |
| `--shared-pickups` | off | Enable dual lanes and try one filtered fast arm for two compatible inputs |
| `--underground` | off | Try the selected belt's underground counterpart under equipment and crossings |
| `--advanced` | off | Enable all three extended transport options together |
| `--separate-outputs` | off | Exclude candidates that combine transfers for different parent targets on the same output belt |

## What the search does

1. [Group discovery](../factorio_eda/structures/groups.py) grows connected subsets,
   prioritizing heavier transfers. A producer that serves an internal consumer
   must bring its other consumers along. This avoids relying on an uncontrolled
   split between direct insertion and a belt. Graph matching preserves operation,
   grade, load, prototype, directed transfer rates and the material at each external
   port. External transfer IDs can differ between occurrences.
2. [Geometric search](../factorio_eda/structures/search.py) enumerates contacts
   along opposing faces. The required overlap is the ceiling of the assigned
   rate divided by the inserter reservation. It prunes partial placements by area
   and alignment, then assigns remaining item ports to reachable faces. A bounded
   search tries up to twelve face assignments per geometry. Different group sizes
   and underfilled ratios arise from the supplied mapping. Use `map-machines`
   to explore other producer counts.
3. Disjoint matches provide repetitions. The enumerator tries rows, columns,
   rectangular grids and alternating reflections. It tests a bounded subset of
   copy counts, including the available maximum, smaller groups and individual
   units. It transforms inserter locations and pickup directions and rebuilds shared
   belts and power for each aggregate. A pair of bare machine backs can touch
   while the opposite faces share a service aisle. For variable spacing,
   `pitch` has a null entry on that axis. `unit_origins` gives the exact
   machine group origins in tiles, in the same order as `units`.
4. [Physical realization](../factorio_eda/structures/physical.py) tries both
   directions for straight tracks and can split a track to expose ports at
   opposite ends. Ports use distinct perimeter tiles or explicit lanes of
   the same tile. A lane may accept a
   perpendicular connection at its first tile. Shared tracks conservatively
   reserve at most one unstacked lane of aggregate capacity in the default mode.
   Dual-lane mode checks each lane separately. Each machine center
   and arm must be covered by the locally connected pole network. The greedy
   pole search and bounded geometry search can miss legal solutions.
5. The pass compares area, port count, belt length and pole count among compatible
   interfaces. Among repeated layouts with the fewest contested feeds it
   reserves slots for alternatives that trade more area for fewer terminal
   tiles. Remaining slots favor different shapes and reflections. Two input
   lanes on the same tile count as two logical ports and one `terminal_tiles`
   entry. `shared_pickups` counts physical arms serving two input materials.
   The first candidate maximizes internalized item rate among the retained
   choices, then favors more machines, fewer contested inputs, smaller area
   and less infrastructure.
   Ranking gives the floorplanner a starting point. It proves no global optimum.

## Catalog contract and limits

`catalog.json` schema 1 lists relative checkpoint filenames, the engine profile,
options, search counts, a fallback table and per-candidate metrics. The manifest
is authoritative for the current run. Each `cell-NNN.json` is a standard design
checkpoint with its own local origin, real machine IDs and fresh external
terminals. `units` names the chosen copies, and `occurrences` records other
isomorphic matches in corresponding machine order. A parent machine can occur
in several mutually exclusive choices. The floorplanner must assign it only once.

Internal transfer IDs remain unchanged. Each port lists its side, material,
grade, exact rate, tile, direction and bindings from local transfer IDs to the
original edges. Directions use clockwise quarter turns from north. The port
direction follows the item as it crosses the boundary. Belt direction describes
the conveyor on the boundary tile. They may differ at an input bend.
`first.txt` contains the first candidate's blueprint when candidates exist.

Mining drills remain tied to map deposits. Fluid connections, fixed-drop
machines and self-feedback are left for separate placement and routing.
The search reports unmatched singleton IDs under `fallback`. A missing
candidate or a limited search budget does not establish infeasibility. No
choice in this catalog commits the original checkpoint to a physical location.

The [graded cable example](../build/structures/quality/index.html) uses exact
whitelist filters for normal, uncommon and rare cable. The headless fixture
checks filters after building the blueprint and drains each terminal by grade.
Run the following to see strict per-window counts. A random quality yield can
miss its expected rate in an individual minute even when sorting is correct.
The separate [distribution benchmark](synthesis.md) tests the proportions over
a much larger sample.

```bash
python -m factorio_eda discover build/technology/space-age/library.json \
    build/checkpoints/graded-cable.json --output build/structures/quality --simulate-first
```
