"""Validated pass boundaries and derived, disposable indices for a single build area."""

import json
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..problem import Problem
from ..technology.library import Technology
from . import codec
from .checks import DesignError
from .flows import Connectivity, Ports, check_transfers, machine_ports, production_ports
from .geometry import SpatialIndex
from .records import Implementation, Layout, Production, Routing
from .routing import check_routing

SCHEMA = 3
STAGES = ("problem", "production", "implementation", "layout", "routing")


def _upgrade(data):
    """Old checkpoints used normal quality (v1) or whole-tile terminals (v1 and v2)."""
    if (
        not isinstance(data, dict)
        or type(data.get("schema")) is not int
        or data["schema"] not in (1, 2)
    ):
        return data

    def add(row, **fields):
        if not isinstance(row, dict) or fields.keys() & row.keys():
            raise DesignError("schema", "design", "invalid legacy record")
        row.update(fields)

    try:
        problem = data["problem"]
        for terminal in (*problem["targets"], *problem.get("supplies", ())):
            add(terminal, lane=None)
        if data["schema"] == 2:
            data["schema"] = SCHEMA
            return data
        add(problem, supplies=[], quality_cap=None)
        for target in problem["targets"]:
            add(target, quality="normal")
        if prod := data.get("production"):
            add(prod, imports=[])
            for row in prod["processes"]:
                add(row, quality="normal", modules=None)
            for row in prod["mining"]:
                add(row, modules=None)
        if impl := data.get("implementation"):
            for machine in impl["machines"]:
                add(machine, quality="normal")
        data["schema"] = SCHEMA
    except (KeyError, TypeError) as exc:
        raise DesignError("schema", "design", "malformed legacy checkpoint") from exc
    return data


@dataclass(frozen=True, slots=True)
class LibraryRef:
    profile: str
    version: str
    schema: int

    @classmethod
    def of(cls, tech: Technology):
        return cls(tech.profile, tech.version, tech.schema)


@dataclass(frozen=True, slots=True)
class PassInfo:
    algorithm: str
    version: str
    options: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Design:
    schema: int
    technology: LibraryRef
    problem: Problem
    seed: int = 0
    production: Production | None = None
    implementation: Implementation | None = None
    layout: Layout | None = None
    routing: Routing | None = None
    history: tuple[tuple[str, PassInfo], ...] = ()

    @classmethod
    def start(cls, problem: Problem, tech: Technology, seed: int = 0) -> "Design":
        design = cls(SCHEMA, LibraryRef.of(tech), problem, seed)
        design.validate(tech)
        return design

    @property
    def stage(self):
        return next(s for s in reversed(STAGES) if getattr(self, s) is not None)

    def with_stage(
        self, result: Production | Implementation | Layout | Routing, info: PassInfo
    ) -> "Design":
        """Fork a candidate. Replacing upstream work drops all dependent stages and metadata."""
        stage = {
            Production: "production",
            Implementation: "implementation",
            Layout: "layout",
            Routing: "routing",
        }[type(result)]
        i = STAGES.index(stage)
        if getattr(self, STAGES[i - 1]) is None:
            raise DesignError(stage, info.algorithm, f"requires {STAGES[i - 1]}")
        changes = {s: None for s in STAGES[i + 1 :]}
        changes[stage] = result
        return replace(self, **changes, history=self.history[: i - 1] + ((stage, info),))

    def _check(self, tech: Technology) -> "Analysis":
        if self.schema != SCHEMA:
            raise DesignError("schema", "design", f"unsupported checkpoint version {self.schema}")
        if self.technology != LibraryRef.of(tech):
            raise DesignError("schema", "technology", f"checkpoint requires {self.technology}")
        stages = STAGES[1 : STAGES.index(self.stage) + 1]
        if (
            any(getattr(self, s) is None for s in stages)
            or tuple(s for s, _ in self.history) != stages
        ):
            raise DesignError("schema", "history", "stages and provenance must be contiguous")
        for stage, info in self.history:
            if (
                not info.algorithm.strip()
                or not info.version.strip()
                or len(dict(info.options)) != len(info.options)
            ):
                raise DesignError("schema", stage, "invalid pass metadata")
        self.problem.validate(tech)
        analysis = Analysis(self)
        if self.production is None:
            return analysis
        ops, analysis.production_ports = production_ports(tech, self.problem, self.production)
        if self.implementation is None:
            return analysis
        analysis.machine_ports = machine_ports(
            tech, self.problem, self.production, self.implementation.machines, ops
        )
        check_transfers(self.implementation, analysis.machine_ports)
        analysis.connectivity = Connectivity(self.implementation)
        if self.layout is None:
            return analysis
        analysis.space = SpatialIndex(
            tech, self.problem, self.production, self.implementation, self.layout
        )
        if self.routing is not None:
            analysis.channel_loads = check_routing(
                tech, self.problem, self.implementation, analysis.space, self.routing
            )
        return analysis

    def validate(self, tech: Technology) -> "Analysis":
        codec.encode(self)  # Check Python-built records as strictly as decoded checkpoints.
        return self._check(tech)

    def write(self, path: Path, tech: Technology):
        payload = codec.encode(self)
        self._check(tech)
        # Keep the previous checkpoint readable if a long pass is interrupted.
        with NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as stream:
            temp = Path(stream.name)
            try:
                json.dump(payload, stream, indent=2, sort_keys=True)
                stream.write("\n")
                stream.close()
                temp.replace(path)
            finally:
                temp.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path, tech: Technology) -> "Design":
        return cls.inspect(path, tech).design

    @classmethod
    def inspect(cls, path: Path, tech: Technology) -> "Analysis":
        return codec.decode(cls, path.read_text(encoding="utf-8"), upgrade=_upgrade)._check(tech)


@dataclass
class Analysis:
    """Per-candidate query results, excluded from serialization."""

    design: Design
    production_ports: Ports | None = None
    machine_ports: Ports | None = None
    connectivity: Connectivity | None = None
    space: SpatialIndex | None = None
    channel_loads: Counter | None = None

    def group_summary(self, name: str) -> dict:
        """Expose the transfers a global router must see across this boundary."""
        if self.space is None or name not in self.space.groups:
            raise DesignError("layout", name, "unknown group")
        members = self.space.members[name]
        box = self.space.bounds(name)
        boundary = []
        for edge in self.connectivity.cut(members):
            boundary.append(
                {
                    "transfer": edge.id,
                    "side": "out" if edge.source in members else "in",
                    "source": edge.source,
                    "destination": edge.destination,
                    "material": codec.encode(edge.material),
                    "per_minute": str(edge.per_minute),
                }
            )
        return {
            "id": name,
            "bounds": codec.encode(box),
            "members": sorted(members),
            "boundary": boundary,
        }

    def summary(self) -> dict:
        d = self.design
        result = {
            "stage": d.stage,
            "profile": d.technology.profile,
            "version": d.technology.version,
            "surface": d.problem.surface,
            "seed": d.seed,
            "target_qualities": {t.id: t.quality for t in d.problem.targets},
            "targets_per_minute": {t.id: str(t.per_minute) for t in d.problem.targets},
        }
        if d.production:
            result["operations"] = len(d.production.processes) + len(d.production.mining)
            result["imports_per_minute"] = {r.port: str(r.per_minute) for r in d.production.imports}
            result["cycles_per_minute"] = {
                r.id: str(r.cycles_per_minute)
                for r in (*d.production.mining, *d.production.processes)
            }
            result["quality_rolls"] = any(
                r.modules is not None for r in (*d.production.mining, *d.production.processes)
            )
        if d.implementation:
            result["machines"] = Counter(m.prototype for m in d.implementation.machines)
            result["transfers"] = len(d.implementation.transfers)
            result["machine_qualities"] = Counter(m.quality for m in d.implementation.machines)
            modules = {
                r.id: r.modules
                for r in (*d.production.mining, *d.production.processes)
                if r.modules
            }
            inventory = Counter()
            for m in d.implementation.machines:
                if mod := modules.get(m.operation):
                    inventory[f"{mod.quality} {mod.name}"] += mod.count
            result["quality_modules"] = inventory
        if self.space:
            box = self.space.bounds()
            result["occupied_tiles"] = len(self.space.occupancy)
            result["bounding_area"] = box.width * box.height
            result["groups"] = len(self.space.groups)
        if d.routing:
            result["paths"] = len(d.routing.paths)
            result["wires"] = len(d.routing.wires)
            result["channel_loads_per_minute"] = {k: str(v) for k, v in self.channel_loads.items()}
        return result
