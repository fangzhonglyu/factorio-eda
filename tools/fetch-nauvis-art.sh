#!/usr/bin/env bash
# The headless package omits sprites. Keep only the entity folders and
# terrain used by the seed-77 renderer from the official Linux demo.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .tools/nauvis-art .tools/demo-art
drill=.tools/nauvis-art/Big_mining_drill.gif
if [[ ! -s "$drill" ]]; then
    curl --fail --location --silent --show-error --retry 2 \
        https://wiki.factorio.com/images/Big_mining_drill_entity_anim.gif -o "$drill.part"
    mv "$drill.part" "$drill"
fi
base=factorio/data/base/graphics
if [[ ! -s ".tools/demo-art/$base/entity/roboport/roboport-base.png" ||
      ! -s ".tools/demo-art/$base/terrain/water/water1.png" ]]; then
    folders=(medium-electric-pole express-splitter express-transport-belt express-underground-belt combinator assembling-machine-3 beacon bulk-inserter chemical-plant coal copper-ore
        crude-oil electric-furnace fast-inserter iron-ore logistic-chest offshore-pump
        oil-refinery pipe pipe-to-ground pumpjack roboport stone substation transport-belt)
    patterns=("$base/terrain/*")
    for folder in "${folders[@]}"; do
        patterns+=("$base/entity/$folder/*")
    done
    curl --fail --silent --show-error --location \
        https://factorio.com/get-download/2.0.77/demo/linux64 |
        tar -xJf - --no-same-owner -C .tools/demo-art --wildcards "${patterns[@]}"
fi
