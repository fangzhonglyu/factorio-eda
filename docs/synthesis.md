# Production synthesis and quality

Run `make synthesis` after technology extraction to reproduce the circuit and quality
examples. The compiler stops at machine assignment. This is a steady-state model
on one surface. It says how much each machine should produce and where each
item should go. Placement, belts, filters and startup inventories are separate
decisions.

## Choose a plan

```bash
base=build/technology/base/library.json
python -m factorio_eda synthesize "$base" examples/two-outputs.json \
    --machines electric-mining-drill electric-furnace assembling-machine-2 \
    --output build/checkpoints/synthesized.json
python -m factorio_eda map-machines "$base" build/checkpoints/synthesized.json \
    --localize copper-cable --output build/checkpoints/dedicated.json
python -m factorio_eda view "$base" build/checkpoints/synthesized.json \
    build/checkpoints/dedicated.json --output build/compare.html
```

In **Flow**, select **Instances** and filter by copper cable. The shared design
uses three cable assemblers, one of which feeds both circuit assemblers. The
dedicated design uses four cable assemblers, each feeding one consumer. Both
plans reserve 90 circuits/min at each terminal. The equipment restriction makes
this comparison reproducible. Without it the base-game solver can choose faster
assemblers.

`map-machines` reads any checkpoint at or beyond production. It reuses the
production graph, discards downstream decisions and writes a new candidate.
It inherits the original synthesis equipment list and grade unless you specify
`--machines` or `--machine-quality`. It does not rerun HiGHS. Changing intrinsic
productivity, recipe grades or quality module counts changes material yields
and requires another synthesis run.

| Option | Effect |
| --- | --- |
| `--production-only` | Save aggregate operations before mapping |
| `--recipes NAME ...` | Allow only these crafting recipes. Include any required recycling recipes. |
| `--machines NAME ...` | Allow only these machine and drill prototypes |
| `--objective work` | Default. Minimize summed fractional machine loads plus 0.000001 times total source draw |
| `--objective resources` | Minimize source draw plus 0.000001 times fractional machine loads. Each unit of item or fluid has equal weight. |
| `--objective machines` | Minimize whole machines with mixed-integer programming, then refine the continuous rates within those counts. A 30-second search limit reports an error if optimality is unresolved. |
| `--localize ITEM ...` | Dedicate producers to individual consumers after sizing. This may increase the count. Requires acyclic, single-output intermediate steps with one internal producer process per selected grade. |
| `--machine-quality GRADE` | Use this installed equipment grade for all machine instances. Defaults to normal. |
| `--quality-module NAME` | Use a specific quality module prototype, `none` to disable upgrades, or `auto` for the highest available module tier when any output requests elevated quality |
| `--module-quality GRADE` | Set the grade of installed modules independently of the machine and recipe. Defaults to normal. |

## Specify quality and supplies

The [cable map](../examples/space-age/graded-cable.json) has one external supply,
three output terminals and a rare quality cap. Each target and optional supply has
an exact item `quality` defaulting to `normal`. A supply's `per_minute` is an upper
bound. A target's is an exact expected delivery rate. Fluids are ungraded.
Map-level `quality_cap` limits the unlocked chain for recipes and equipment. Omit
it for the full chain in the selected library. The base profile only has normal
quality.

```bash
space=build/technology/space-age/library.json
python -m factorio_eda synthesize "$space" examples/space-age/graded-cable.json \
    --recipes copper-cable --machines assembling-machine-3 \
    --output build/checkpoints/graded-cable.json
python -m factorio_eda synthesize "$space" examples/space-age/rare-plates.json \
    --recipes iron-plate iron-plate-recycling iron-ore-recycling \
    --output build/checkpoints/rare-plates.json
```

Every item ingredient in a craft must match the recipe grade. The machine's own
grade changes crafting speed independently. An upgraded drill does not gain
mining speed from its grade. Patch limits constrain delivered material, without
a deposit lifetime model. Quality modules occupy slots and reduce speed. Each
module's positive effect is scaled and truncated independently. The first
promotion uses their combined chance, then the model follows the technology
library's `next` and `chain_probability` fields until the configured cap. The
legendary level of 5 affects bonuses without adding another promotion step.
See the [Factorio quality rules](https://wiki.factorio.com/Quality).

Four normal quality module 3s provide a 10% promotion chance and reduce crafting
speed by 20%. With rare as the highest tier, the cable example expects 90%
normal, 9% uncommon and 1% rare. For 100 plates/min the corresponding expected
cable outputs are 180, 18 and 2 per minute. Rates can fluctuate substantially in
a short window. The solver cannot silently discard off-grade products. Include
outlets or allow recipes that consume the residual, as in the rare plate case.

To measure the distribution independently of logistics, run
`python -m benchmarks.quality .tools/factorio` after `make synthesis`. The
[fixture](../benchmarks/quality.lua) reads the exported module requests, supplies
100 copies of the selected assembler with plates and samples the output inventory
in an isolated world. It checks proportions using six standard deviations with
one roll per two cables, and records counts in
[quality-measurements.json](../build/quality-measurements.json). This is a
statistical check of the recipe and equipment. It does not test physical sorting
or the throughput of an automatically generated layout.

## Model and diagnostics

1. Enumerate available extractions, external supply ports, reachable recipes,
   intrinsic productivity variants, recipe grades and each legal count of the
   selected quality module. Keep the fastest eligible machine for otherwise
   equivalent activities. Remove unreachable input combinations before solving.
2. Build sparse rows for net production of each material and grade. Preserve
   gross inputs and outputs for catalysts and coproducts. Different variants
   drawing from one patch share its ceiling.
3. Solve with HiGHS through SciPy. Reconstruct the active rates with rational
   elimination and recheck balances and ceilings. If reconstruction fails, stop
   with a numerical error. A capacity shortage triggers a second LP that
   maximizes the common fraction of the requested product mix. The low-iron
   example is limited to two thirds. A failed run leaves existing checkpoints
   unchanged.
4. Divide each load over enough machines, optionally partition selected
   producers by consumer, and connect gross ports deterministically. Validate
   each machine and terminal separately before saving the checkpoint.

Recipes and installed equipment are assumed available within the selected
profile and restrictions. Electricity is external. Burner recipes and machines
with unmodeled fuel, scripted production and unsupported hidden recipes are
excluded. Only quality modules and intrinsic productivity are modeled. There is
no beacon, research bonus, spoilage, interplanetary transport, or geographic
capacity model yet. Reachability removes source-free cycles, but a selected
recycling or catalyst loop can still require startup stock. The [structure
pass](structures.md) can route external item supplies onto local surface belts
and the game fixture can replenish them. Whole-factory routing remains pending.
