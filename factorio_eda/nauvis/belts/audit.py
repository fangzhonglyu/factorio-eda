"""Trace the realized belt topology independently of the allocator's branch intervals."""

import base64
import json
import zlib
from collections import Counter, defaultdict
from math import floor

import networkx as nx

from ...optimization import footprint, module_bill
from .plan import RAW, SCIENCES, items
from .routes import BELT, SPLIT, UG

DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))


def check_export(plan, blueprint):
    bp = json.loads(zlib.decompress(base64.b64decode(blueprint[1:])))["blueprint"]
    entities = bp["entities"]
    if (
        any(
            e["name"]
            in {
                "roboport",
                "logistic-robot",
                "passive-provider-chest",
                "requester-chest",
                "active-provider-chest",
                "buffer-chest",
                "storage-chest",
            }
            for e in entities
        )
        or plan["robots"]
    ):
        raise ValueError("Robot logistics forbidden in the belt design")

    def key(e):
        position = e.get("position", e)
        return (
            e["name"],
            position["x"],
            position["y"],
            e.get("direction", 0),
            e.get("underground", e.get("type")),
            e.get("input_priority"),
            e.get("output_priority"),
        )

    if Counter(map(key, plan["entities"])) != Counter(map(key, entities)):
        raise ValueError("Exported entity position, direction, type or splitter priority changed")
    # A quota synthesizes its own control. Explicit belt readers and
    # inserter conditions must survive serialization field for field.
    controls = {key(e): e["control_behavior"] for e in plan["entities"] if "control_behavior" in e}
    for e in entities:
        if key(e) in controls and e.get("control_behavior") != controls[key(e)]:
            raise ValueError("Changed circuit control in export")
    if sum(
        "quota" in e or e.get("control_behavior", {}).get("circuit_enabled", False)
        for e in plan["entities"]
    ) != sum(e.get("control_behavior", {}).get("circuit_enabled", False) for e in entities):
        raise ValueError("Missing belt control in export")
    expected = {
        (e["x"], e["y"]): module_bill([e])
        for e in plan["entities"]
        if e.get("modules") or e.get("productivity")
    }
    for e in entities:
        position = e["position"]
        installed = Counter()
        for item in e.get("items", []):
            installed[item["id"]["name"]] += sum(
                s.get("count", 1) for s in item["items"]["in_inventory"]
            )
        if installed != expected.get((position["x"], position["y"]), {}):
            raise ValueError(f"Exported module mix differs at {position}")
    return len(entities)


def oil_connectivity(tech, entities, *, production=None, required=0):
    """Check the built, buried network in the direction of actual pump flow."""
    pipes = {}
    pumps = []
    wells = set()
    intakes = set()
    for e in entities:
        kind = e["name"]
        x, y = floor(e["x"]), floor(e["y"])
        if e.get("inlet") and e.get("fluid") == "crude-oil":
            wells.add((x, y))
        if kind == "pumpjack":
            # The compact compiler places north-facing jacks and south-facing refineries.
            wells.add((x + 1, y - 2))
        elif kind == "oil-refinery":
            intakes.add((x - 1, y - 3))
        elif e.get("fluid") == "crude-oil":
            d = e["direction"] // 4
            if kind == "pump":
                dx, dy = DIRECTIONS[d]
                pumps.append(
                    (
                        (floor(e["x"] - 1.5 * dx), floor(e["y"] - 1.5 * dy)),
                        (floor(e["x"] + 1.5 * dx), floor(e["y"] + 1.5 * dy)),
                    )
                )
            else:
                pipes[x, y] = d if kind == "pipe-to-ground" else None
    if not intakes:
        return
    reach = tech.entities["pipe-to-ground"]["fluid_box"]["pipe_connections"][1][
        "max_underground_distance"
    ]
    graph = nx.Graph()
    graph.add_nodes_from(pipes)
    for (x, y), face in pipes.items():
        for d, (dx, dy) in enumerate(DIRECTIONS):
            neighbour = x + dx, y + dy
            if face in (None, d) and pipes.get(neighbour, -1) in (None, (d + 2) % 4):
                graph.add_edge((x, y), neighbour)
        if face is not None:
            dx, dy = DIRECTIONS[face]
            for offset in range(1, reach + 1):
                end = x - offset * dx, y - offset * dy
                if pipes.get(end) == (face + 2) % 4:
                    graph.add_edge((x, y), end)
                    break
            else:
                raise ValueError(f"Unpaired underground oil pipe at {(x, y)}")
    for component in nx.connected_components(graph):
        xs, ys = zip(*component, strict=True)
        if max(max(xs) - min(xs), max(ys) - min(ys)) >= 320:
            raise ValueError("Oil segment exceeds the 320-tile pipeline extent")
    if not wells or not (intakes | wells).issubset(pipes):
        raise ValueError("Missing crude oil pipe at a well or refinery")
    directed = graph.to_directed()
    for start, stop in pumps:
        if start not in pipes or stop not in pipes:
            raise ValueError(f"Missing oil pump connection between {start} and {stop}")
        directed.add_edge(start, stop)
    if production and required and pumps:
        # Collapse bidirectional pipe segments. The directed edges between them
        # are physical pumps, and parallel capacities add at the same cut.
        component = {p: i for i, group in enumerate(nx.connected_components(graph)) for p in group}
        flow = nx.DiGraph()

        def add(a, b, q):
            previous = flow.get_edge_data(a, b, {}).get("capacity", 0)
            flow.add_edge(a, b, capacity=previous + q)

        for a, b in pumps:
            add(component[a], component[b], 3600 * tech.entities["pump"]["pumping_speed"])
        for outlet in intakes:
            add(component[outlet], "refinery", required)
        for site in production:
            if site["key"] == "crude-oil":
                add("field", component[(site["x"] + 1, site["y"] - 2)], site["capacity"])
        maximum = nx.maximum_flow_value(flow, "field", "refinery")
        if maximum + 1e-6 < required:
            raise ValueError(
                f"Routed crude supply delivers at most {maximum:,.0f} of {required:,.0f}/min with reserve"
            )
    if any(not intakes.issubset(nx.descendants(directed, p) | {p}) for p in wells):
        raise ValueError("An oil well cannot reach all refinery inlets")


def pipe_graph(f, pipes):
    """Surface adjacency and matched buried pairs, before adding directed pumps."""
    reach = f.tech.entities["pipe-to-ground"]["fluid_box"]["pipe_connections"][1][
        "max_underground_distance"
    ]
    graph = nx.Graph()
    graph.add_nodes_from(pipes)
    for (x, y), (fluid, face) in pipes.items():
        for d, (dx, dy) in enumerate(DIRECTIONS):
            if face is not None and d != face:
                continue
            p = x + dx, y + dy
            if p in pipes and pipes[p][1] in (None, (d + 2) % 4):
                if pipes[p][0] != fluid:
                    raise ValueError(f"{fluid} touches {pipes[p][0]} at {(x, y)}")
                graph.add_edge((x, y), p)
        if face is not None:
            dx, dy = DIRECTIONS[face]
            for offset in range(1, reach + 1):
                end = x - offset * dx, y - offset * dy
                if getattr(f, "coverage", None):
                    f.coverage.require("Underground pipe", *end)
                if end in pipes and pipes[end][1] == (face + 2) % 4:
                    if pipes[end][0] != fluid:
                        raise ValueError(
                            f"Underground {fluid} connects to {pipes[end][0]} at {end}"
                        )
                    graph.add_edge((x, y), end)
                    break
            else:
                raise ValueError(f"Unpaired underground {fluid} at {(x, y)}")
    for component in nx.connected_components(graph):
        xs, ys = zip(*component, strict=True)
        if max(max(xs) - min(xs), max(ys) - min(ys)) >= 320:
            raise ValueError(f"{pipes[next(iter(component))][0]} exceeds the pipeline extent")
    return graph


def verify_fluids(f):
    """Check the physical pipe ports, tunnel pairing and pump direction after burial."""
    from .fluids import _ports

    pipes = {}
    terminals = {}
    pumps = []
    sources = defaultdict(set)
    for e in f.entities:
        x, y = floor(e["x"]), floor(e["y"])
        d = e["direction"] // 4
        dx, dy = DIRECTIONS[d]
        name = e["name"]
        if name in ("pipe", "pipe-to-ground"):
            pipes[x, y] = e["fluid"], d if name == "pipe-to-ground" else None
            if e.get("inlet"):
                sources[e["fluid"]].add((x, y))
            if e.get("terminal"):
                terminals[e["fluid"]] = x, y
        elif name == "pump":
            pumps.append(
                (
                    e["fluid"],
                    (floor(e["x"] - 1.5 * dx), floor(e["y"] - 1.5 * dy)),
                    (floor(e["x"] + 1.5 * dx), floor(e["y"] + 1.5 * dy)),
                )
            )
        elif name == "offshore-pump":
            sources["water"].add((x - dx, y - dy))
        elif name == "pumpjack":
            sources["crude-oil"].add((x + 1, y - 2))
        elif e.get("recipe") and f.fluid(e["recipe"]):
            outputs = {
                p["name"] for p in f.tech.recipes[e["recipe"]]["results"] if p["type"] == "fluid"
            }
            for material, u, v, _ in _ports(f, e["recipe"], e["name"]):
                if material in outputs:
                    sources[material].add((x - u, y - v) if d == 2 else (x + u, y + v))
    if not pipes:
        return
    graph = pipe_graph(f, pipes)
    flow = graph.to_directed()
    for fluid, a, b in pumps:
        if any(p not in pipes or pipes[p][0] != fluid for p in (a, b)):
            raise ValueError(f"Disconnected {fluid} pump at {a}")
        flow.add_edge(a, b)
    for key, point in f.inlets.items():
        if key not in f.tech.fluids:
            continue
        if point not in flow:
            raise ValueError(f"Missing external {key} at {point}")
        for e in f.entities:
            recipe = e.get("recipe")
            if not recipe or not any(
                t["name"] == key for t in f.tech.recipes[recipe]["ingredients"]
            ):
                continue
            sign = -1 if e["direction"] == 8 else 1
            for material, dx, dy, _ in _ports(f, recipe, e["name"]):
                if material != key:
                    continue
                dest = (floor(e["x"]) + sign * dx, floor(e["y"]) + sign * dy)
                if dest not in flow or not nx.has_path(flow, point, dest):
                    raise ValueError(f"Missing {key} connection to {recipe} at {dest}")
    for m in getattr(f, "macros", []):
        for key, point in m["inlets"].items():
            if key in f.tech.fluids and not any(
                p in flow and tuple(point) in flow and nx.has_path(flow, p, tuple(point))
                for p in sources[key]
            ):
                raise ValueError(f"Missing {key} connection to fixed module at {point}")
    for key in f.fluid_outputs:
        dest = terminals.get(key)
        if dest != f.outlets[key] or not any(
            p in flow and nx.has_path(flow, p, dest) for p in sources[key]
        ):
            raise ValueError(f"No pipe route from {key} production to {f.outlets[key]}")


def trace(f, *, unused=None):
    """Trace material reachability, optionally collecting idle cell belts before pipe burial."""
    if unused is None and hasattr(f, "discovery"):
        oil_connectivity(
            f.tech,
            f.entities,
            production=f.discovery,
            required=1.18 * float(f.raw.get("crude-oil", 0)),
        )
        if (
            f.fluid_outputs
            or any(k in f.tech.fluids for k in f.inlets)
            or any(e.get("macro_inlet") and e.get("fluid") for e in f.entities)
        ):
            verify_fluids(f)
    cells = {}
    belts = {}
    arms = []
    machines = {}
    emitters = defaultdict(list)
    pickups = defaultdict(list)
    direct = Counter()
    graph = nx.DiGraph()
    for i, e in enumerate(f.entities):
        name = e["name"]
        if name in (BELT, UG, SPLIT):
            belts[i] = e
            graph.add_node(i)
            if e.get("inlet"):
                emitters[e["item"]].append(i)
            # Idle outputs stop at their original terminals, including in a
            # nested module. They are never added to factory deliveries.
            if e.get("macro") and e.get("idle_outlet"):
                pickups[e["item"]].append(i)
        if name.endswith("-inserter"):
            arms.append(e)
        if "recipe" in e:
            machines[i] = e["recipe"]
        w, h = footprint(f.tech, name, e["direction"])
        x, y = int(e["x"] - w / 2), int(e["y"] - h / 2)
        for u in range(x, x + w):
            for v in range(y, y + h):
                cells[u, v] = i

    for (x, y), i in cells.items():
        e = f.entities[i]
        d = e["direction"]
        dx, dy = DIRECTIONS[d // 4]
        if e["name"] in {"big-mining-drill", "electric-mining-drill"}:
            if (x, y) == (floor(e["x"]), floor(e["y"])):
                drop = footprint(f.tech, e["name"], e["direction"])[0] // 2 + 1
                destination = cells.get((x + drop * dx, y + drop * dy))
                if destination not in belts:
                    raise ValueError(f"No collector belt for {e['name']} at {(x, y)}")
                emitters[e["group"]].append(destination)
        if i not in belts:
            continue
        if e.get("underground") == "input":
            for length in range(1, f.tech.entities[UG]["max_distance"] + 1):
                if getattr(f, "coverage", None):
                    f.coverage.require("Underground belt", x + dx * length, y + dy * length)
                j = cells.get((x + dx * length, y + dy * length))
                if (
                    j in belts
                    and belts[j].get("underground") == "output"
                    and belts[j]["direction"] == d
                ):
                    graph.add_edge(i, j)
                    break
            else:
                raise ValueError(f"Missing tunnel exit at {(x, y)}")
        else:
            j = cells.get((x + dx, y + dy))
            if j in belts and belts[j].get("underground") != "output":
                graph.add_edge(i, j)

    contacts = defaultdict(list)
    for e in arms:
        x, y = floor(e["x"]), floor(e["y"])
        length = 2 if e["name"] == "long-handed-inserter" else 1
        dx, dy = DIRECTIONS[e["direction"] // 4]
        src = cells.get((x + dx * length, y + dy * length))
        dst = cells.get((x - dx * length, y - dy * length))
        if src in machines:
            item = next(iter(items(f, machines[src], "results")))
            if dst in machines:
                contacts[dst].append(item)
                direct[item] += 1
            elif dst in belts:
                emitters[item].append(dst)
            else:
                raise ValueError(f"Unconnected drop at {(x, y)}")
        elif src is not None and f.entities[src]["name"] == "cargo-landing-pad" and dst in belts:
            filters = e.get("filters", [])
            if not e.get("use_filters") or len(filters) != 1 or e.get("filter_mode") == "blacklist":
                raise ValueError(f"Unfiltered cargo landing pad at {(x, y)}")
            emitters[filters[0]["name"]].append(dst)
        elif dst in machines and src in belts:
            m = belts[src]["item"]
            for item in m if isinstance(m, list) else [m]:
                pickups[item].append(src)
                contacts[dst].append(item)
        else:
            raise ValueError(f"Unconnected inserter at {(x, y)}")
    for i, k in machines.items():
        if set(contacts[i]) != set(items(f, k)):
            raise ValueError(f"Missing input to {k}")
    for p in f.sinks:
        index = cells[p["x"], p["y"]]
        if p.get("kind") == "fluid":
            if not f.entities[index].get("terminal") or f.entities[index].get("fluid") != p["name"]:
                raise ValueError(f"Missing {p['name']} outlet")
        else:
            pickups[p["name"]].append(index)
    # Propagate actual material sources through every tunnel, turn and split.
    material = defaultdict(set)
    for item, starts in emitters.items():
        for i in starts:
            material[i].add(item)
    for i in nx.topological_sort(graph):
        e = belts[i]
        want = e["item"]
        if material[i] and material[i] != set(want if isinstance(want, list) else [want]):
            raise ValueError(f"Unexpected material {material[i]} at {e}")
        for j in graph.successors(i):
            material[j].update(material[i])
    for item, taps in pickups.items():
        if any(item not in material[j] for j in taps):
            raise ValueError(f"Disconnected {item}")
    destinations = defaultdict(set)
    for k, taps in pickups.items():
        for tap in taps:
            destinations[tap].add(k)
    for i in reversed(list(nx.topological_sort(graph))):
        for j in graph.successors(i):
            destinations[i].update(destinations[j])
    for k, starts in emitters.items():
        if any(k not in destinations[i] for i in starts):
            raise ValueError(f"Stranded producer of {k}")
    if unused is not None:
        # This pass runs before branch meters, probes and copper wire IDs are assigned.
        # Keep routed walks intact, along with every public contact and fixed macro.
        routed = {p[:2] for _, path in f.connections for p in path}
        for i, e in belts.items():
            if (
                e["name"] == BELT
                and (not material[i] or not destinations[i])
                and not (e.get("macro") or e.get("inlet") or e.get("counter"))
                and (floor(e["x"]), floor(e["y"])) not in routed
            ):
                unused.add(i)
    return dict(
        direct_inserters=dict(direct),
        belt_entities=len(belts),
        underground_pairs=sum(e.get("underground") == "input" for e in belts.values()),
        recipes=len(set(machines.values())),
        pickups={k: len(v) for k, v in pickups.items()},
    )


def measured_rows(f, records):
    """Read actual crafts and sampled conditions, ordered inlet to tail."""
    from .economy import broadcast, speed_gain
    from .economy import coverage as covers
    from .rates import lane_rate

    seconds = {r["second"]: r for r in records}
    if 480 not in seconds or 720 not in seconds:
        return {}
    results = {}
    for row in f.probes:
        k = row["bank"]
        b = f.banks[k]
        start = seconds[480]["banks"][k]
        end = seconds[720]["banks"][k]
        machines = []
        base = (
            f.tech.entities["electric-furnace"]["crafting_speed"]
            * 60
            / f.tech.recipes[b.key]["energy_required"]
        )
        for index, (a, z, hit, ref) in enumerate(zip(start, end, b.hits, row["ids"], strict=True)):
            e = f.entities[ref - 1]
            coverage = [u for u in f.entities if u["name"] == "beacon" and covers(f.tech, e, u)]
            if len(coverage) != hit:
                raise ValueError(f"Beacon incidence mismatch at {k}/{index}")
            mult = 1 + speed_gain(f.tech, e) + broadcast(f.tech, coverage)
            if abs(mult - 1 - z["bonus"]) > 0.005:
                raise ValueError(f"Engine speed disagrees at {k}/{index}")
            samples = z["observations"] - a["observations"]

            def mean(metric, a=a, z=z, samples=samples):
                return (z[metric] - a[metric]) / samples

            machines.append(
                dict(
                    x=e["x"],
                    y=e["y"],
                    beacons=hit,
                    nominal=base * mult,
                    engine_bonus=z["bonus"],
                    crafts_per_min=(z["crafts"] - a["crafts"]) / 4,
                    observations=samples,
                    empty=mean("empty"),
                    output_blocked=mean("blocked"),
                    input_starved=mean("short"),
                    mean_input_lane_contents=[mean("left"), mean("right")],
                )
            )
        # The new layout may feed a bank from either end.
        if hasattr(f, "connections"):
            net = next(n for n, _ in f.connections if f.branches[n][1] == k)
            if net.end[2] == 3:
                machines.reverse()
        total = sum(m["crafts_per_min"] for m in machines)
        per = float(items(f, b.key)[row["material"]])
        production = float(items(f, b.key, "results")[b.key])
        nominal = sum(m["nominal"] for m in machines)
        results[k] = dict(
            ingredient=row["material"],
            target=float(b.rate),
            input_capacity=float(2 * lane_rate(f.tech)),
            output_capacity=float(lane_rate(f.tech)),
            input_at_full_speed=nominal * per,
            output_at_full_speed=nominal * production,
            consumed_per_min=total * per,
            produced_per_min=total * production,
            machines=machines,
        )
    return results


def report(f, folder, records):
    from ...optimization import measure
    from .rates import lane_rate

    data = json.loads((folder / "plan.json").read_text())
    if data["entities"] != f.entities or data["sinks"] != f.sinks:
        raise ValueError("Replay doesn't match generated layout")
    proof = trace(f)
    proof["exported_entities"] = check_export(data, (folder / "blueprint.txt").read_text())
    traffic = {}
    for b in f.banks.values():
        if b.key not in b.rails:
            continue
        cap = lane_rate(f.tech) * (2 if b.key in RAW else 1)
        if b.rate > cap:
            raise ValueError(f"Overloaded belt {b.id}")
        traffic[b.id] = dict(
            demand=float(b.rate),
            capacity=float(cap),
            trunk_x=None if b.key in SCIENCES or hasattr(f, "connections") else b.col,
            coupled=b.coupled,
            branches={k: float(q) for k, q in b.consumers.items()},
        )
    proof.update(
        placement_seed=f.seed, units="items/min", belts=traffic, smelting=measured_rows(f, records)
    )
    if hasattr(f, "connections"):
        from .compact import path_length

        proof["routing"] = "point-to-point"
        proof["connections"] = []
        for net, path in f.connections:
            src, dst, index = f.branches[net]
            length = path_length(path)
            proof["connections"].append(
                dict(
                    item=net.item,
                    source=src,
                    consumer=dst,
                    branch=index,
                    rate=float(f.banks[src].consumers[dst]),
                    length=length,
                    tiles=path,
                )
            )
        proof["length"] = sum(c["length"] for c in proof["connections"])
        proof["placement"] = getattr(f, "placement", {})
    (folder / "flows.json").write_text(json.dumps(proof, indent=2) + "\n")
    from .economy import raw_cost, utilization
    from .raw import raw_bill

    bill = measure(f.tech, f.entities, 0)
    bill["raw_inputs"] = raw_bill(f.tech, bill["bill"])
    bill["raw_cost"] = raw_cost(bill["raw_inputs"])
    bill["beacon_coverage"] = utilization(f.tech, f.entities)
    (folder / "construction.json").write_text(json.dumps(bill, indent=2) + "\n")
    return proof
