PYTHON ?= python
ENGINE ?= .tools/factorio
PORT ?= 8765
export PYTHONNOUSERSITE := 1

LIBRARY := build/technology/base/library.json
EXPANSION := build/technology/space-age/library.json
CASES := $(addprefix build/checkpoints/,shared.json local.json smelter.json obstacles.json synthesized.json dedicated.json)
EQUIPMENT := --machines electric-mining-drill electric-furnace assembling-machine-2

.PHONY: help env engine technology synthesis checkpoints viewer test lint verify transport verify-transport tracks verify-tracks periodic verify-periodic

help:
	@echo "Studio  |  See README.md for setup and examples/README.md for demos"
	@echo "make env          create the factorio-eda Conda environment, then activate it"
	@echo "make engine       install the local headless engine on Linux x86-64"
	@echo "make serve        start Studio on localhost (PORT=8765), extracting game data on first use"
	@echo "make technology   refresh the base and Space Age libraries from Factorio"
	@echo ""
	@echo "Command line, benchmarks and development  |  See docs/README.md"
	@echo "make synthesis    solve the circuit and Space Age quality examples"
	@echo "make structures   discover and inspect locally routed cells from synthesized graphs"
	@echo "make transport    compare local transport strategies using existing technology"
	@echo "make verify-transport  run the ten transport comparisons in Factorio"
	@echo "make tracks       generate linear production tracks and inspect belt loads"
	@echo "make verify-tracks  measure the track comparisons in Factorio"
	@echo "make periodic     compare three searches on identical machine graphs"
	@echo "make verify-periodic  measure the selected periodic blueprints in Factorio"
	@echo "make blocks       select and stitch production cells into local blocks"
	@echo "make verify-blocks  measure the best block from each routed cover"
	@echo "make factories    place and route the end-to-end benchmark suite"
	@echo "make verify-factories  run engine measurements and compare placement seeds"
	@echo "make science      compile the three-science factory and standalone save"
	@echo "make verify-science  test the large blueprint in Factorio for 42 game minutes"
	@echo "make nauvis       generate a peaceful six-science Space Age save on seed 77"
	@echo "make verify-nauvis  run the six-science save and check each output"
	@echo "make compact-nauvis  place and route compact production banks"
	@echo "make render-nauvis  render the selected factory with local game art"
	@echo "make optimize-nauvis  minimize nominal mining inputs and replay the selected build"
	@echo "make audit-sequential  compare placements and track assignments against the verified factory"
	@echo "make verify-sequential  also replay the fixed-row test and the static frontier"
	@echo "make checkpoints  build example design checkpoints"
	@echo "make viewer       generate build/viewer.html without running the engine"
	@echo "make dashboard    build the offline replay and visualization index at build/index.html"
	@echo "make test         run offline tests and any available integration tests"
	@echo "make verify       rebuild both libraries, check maps, lint and run tests"

env:
	tools/create-env.sh

engine:
	tools/fetch-engine.sh

technology $(EXPANSION):
	$(PYTHON) -m factorio_eda extract --engine "$(ENGINE)"

synthesis:
	$(PYTHON) -m factorio_eda synthesize $(LIBRARY) examples/two-outputs.json $(EQUIPMENT) --output build/checkpoints/synthesized.json
	$(PYTHON) -m factorio_eda map-machines $(LIBRARY) build/checkpoints/synthesized.json --localize copper-cable --output build/checkpoints/dedicated.json
	$(PYTHON) -m factorio_eda synthesize $(EXPANSION) examples/space-age/graded-cable.json --recipes copper-cable --machines assembling-machine-3 --output build/checkpoints/graded-cable.json
	$(PYTHON) -m factorio_eda synthesize $(EXPANSION) examples/space-age/rare-plates.json --recipes iron-plate iron-plate-recycling iron-ore-recycling --output build/checkpoints/rare-plates.json
	$(PYTHON) -m factorio_eda view $(EXPANSION) build/checkpoints/graded-cable.json build/checkpoints/rare-plates.json --output build/quality.html

checkpoints: synthesis
	$(PYTHON) -m benchmarks.checkpoints
	$(PYTHON) -m factorio_eda new-design $(LIBRARY) examples/obstacles.json --output build/checkpoints/obstacles.json
	$(PYTHON) -m factorio_eda blueprint $(LIBRARY) build/checkpoints/smelter.json --output build/smelter.txt

viewer: checkpoints
	$(PYTHON) -m factorio_eda view $(LIBRARY) $(CASES)

.PHONY: dashboard serve
dashboard:
	$(PYTHON) -m factorio_eda.visualization.dashboard

serve: $(EXPANSION)
	$(PYTHON) -m factorio_eda.visualization.server --port "$(PORT)" --engine "$(ENGINE)"

transport:
	$(PYTHON) -m benchmarks.transport

verify-transport:
	$(PYTHON) -m benchmarks.transport --engine "$(ENGINE)" --simulate

tracks:
	$(PYTHON) -m benchmarks.tracks

verify-tracks:
	$(PYTHON) -m benchmarks.tracks --engine "$(ENGINE)" --simulate

periodic:
	$(PYTHON) -m benchmarks.periodic

verify-periodic:
	$(PYTHON) -m benchmarks.periodic --engine "$(ENGINE)" --simulate

.PHONY: blocks verify-blocks
blocks:
	$(PYTHON) -m factorio_eda synthesize $(LIBRARY) examples/two-outputs.json $(EQUIPMENT) --output build/checkpoints/synthesized.json
	$(PYTHON) -m factorio_eda discover $(LIBRARY) build/checkpoints/synthesized.json --output build/structures/shared
	$(PYTHON) -m factorio_eda compose $(LIBRARY) build/checkpoints/synthesized.json build/structures/shared --output build/composition $(CHECK_BLOCKS) --engine "$(ENGINE)"
	$(PYTHON) -m factorio_eda synthesize $(LIBRARY) examples/composition/inserter.json --recipes copper-plate copper-cable electronic-circuit iron-gear-wheel inserter --machines electric-furnace assembling-machine-2 --output build/checkpoints/inserter.json
	$(PYTHON) -m factorio_eda discover $(LIBRARY) build/checkpoints/inserter.json --max-machines 1 --output build/structures/inserter
	$(PYTHON) -m factorio_eda compose $(LIBRARY) build/checkpoints/inserter.json build/structures/inserter --beam 2 --variants 2 --budget 200 --output build/inserter-blocks $(CHECK_BLOCKS) --engine "$(ENGINE)"

verify-blocks:
	$(MAKE) blocks CHECK_BLOCKS=--simulate-covers

.PHONY: factories verify-factories
factories:
	$(PYTHON) -m benchmarks.factory

verify-factories:
	$(PYTHON) -m benchmarks.factory --engine "$(ENGINE)" --simulate --additional-seeds 13 29

.PHONY: science verify-science
science:
	$(PYTHON) -m factorio_eda floorplan $(LIBRARY) examples/multi-science.json --from-map --strategy bus $(EQUIPMENT) --demo-save --engine "$(ENGINE)" --output build/multi-science $(CHECK_SCIENCE)

verify-science:
	$(MAKE) science CHECK_SCIENCE=--simulate

.PHONY: nauvis verify-nauvis
nauvis:
	$(PYTHON) -m factorio_eda.nauvis.run --engine "$(ENGINE)" --output build/nauvis-startup
	$(MAKE) dashboard

verify-nauvis:
	$(PYTHON) -m factorio_eda.nauvis.run --engine "$(ENGINE)" --verify
	$(MAKE) dashboard

.PHONY: compact-nauvis optimize-nauvis render-nauvis
# Placement, local routing and physical ranking share one bounded run.
compact-nauvis: verify-nauvis
optimize-nauvis:
	$(PYTHON) -m factorio_eda.nauvis.run --engine "$(ENGINE)" --objective materials --verify
	$(MAKE) dashboard

.PHONY: audit-sequential verify-sequential verify-bus-reference
verify-bus-reference:
	$(PYTHON) -m factorio_eda.nauvis.run --bus-reference --output build/nauvis-belts --engine "$(ENGINE)" --verify

audit-sequential:
	$(PYTHON) -m benchmarks.sequential

verify-sequential:
	$(PYTHON) -m benchmarks.sequential --verify --engine "$(ENGINE)"

.PHONY: legacy-robot-compact legacy-robot-optimize
NAUVIS_REFERENCE ?= build/nauvis-science
legacy-robot-compact:
	$(PYTHON) -m factorio_eda.nauvis.optimize --engine "$(ENGINE)" --reference "$(NAUVIS_REFERENCE)" --objective core --trials 2 --output build/nauvis-rows --resume

NAUVIS_PLAN ?= build/nauvis-resource
render-nauvis:
	$(PYTHON) -m factorio_eda.nauvis.render "$(NAUVIS_PLAN)" --region core --scale 24
	$(PYTHON) -m factorio_eda.nauvis.render "$(NAUVIS_PLAN)" --region site --scale 16
	$(MAKE) dashboard

legacy-robot-optimize:
	$(PYTHON) -m factorio_eda.nauvis.optimize --engine "$(ENGINE)" --trials 16 --resume --refine

test:
	$(PYTHON) -m pytest -q -rs

lint:
	$(PYTHON) -m ruff check factorio_eda benchmarks tests
	$(PYTHON) -m ruff format --check factorio_eda benchmarks tests

verify: technology lint
	$(PYTHON) -m pip --no-cache-dir check
	$(PYTHON) -m factorio_eda check-maps build/technology/base/library.json examples/*.json
	$(PYTHON) -m factorio_eda check-maps $(EXPANSION) examples/space-age/*.json
	$(MAKE) checkpoints structures CHECK_CELLS=--simulate-first
	$(PYTHON) -m pytest -q -rs
	$(PYTHON) -m factorio_eda view $(LIBRARY) $(CASES) --engine "$(ENGINE)" --simulate
	$(PYTHON) -m benchmarks.quality "$(ENGINE)"

.PHONY: structures
structures: synthesis
	$(PYTHON) -m factorio_eda synthesize $(LIBRARY) examples/two-outputs.json --output build/checkpoints/balanced.json
	$(PYTHON) -m factorio_eda discover $(LIBRARY) build/checkpoints/balanced.json --separate-outputs --output build/structures/balanced $(CHECK_CELLS) --engine "$(ENGINE)"
	$(PYTHON) -m factorio_eda discover $(LIBRARY) build/checkpoints/synthesized.json --output build/structures/shared $(CHECK_CELLS) --engine "$(ENGINE)"
	$(PYTHON) -m factorio_eda discover $(LIBRARY) build/checkpoints/dedicated.json --output build/structures/dedicated $(CHECK_CELLS) --engine "$(ENGINE)"
	$(PYTHON) -m factorio_eda discover $(EXPANSION) build/checkpoints/graded-cable.json --output build/structures/quality
