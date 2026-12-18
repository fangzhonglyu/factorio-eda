"""Route directed item transfers on a tile grid with negotiated congestion."""

from collections import defaultdict
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from math import floor

from .routes import BELT, SPLIT, UG, belt

STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0))


@dataclass(frozen=True)
class Net:
    """Free first/last tiles and their exit headings (N, E, S, W = 0, 1, 2, 3)."""

    item: str
    start: tuple[int, int, int]
    end: tuple[int, int, int]
    group: str | None = None
    straight_end: bool = False
    allow_sideload: bool = False
    tunnel_start: bool = False
    tunnel_end: bool = False
    flexible_start: bool = False


def _existing(f, reach):
    """Find exposed outputs and existing same-tier tunnel spans."""
    belts = {}
    for e in f.entities:
        name = e["name"]
        if name not in (BELT, SPLIT, UG):
            continue
        x, y = floor(e["x"]), floor(e["y"])
        d = e["direction"] // 4
        desc = (d, e.get("underground"), e.get("item"), name)
        belts[x, y] = desc
        if name == SPLIT:
            belts[x - 1 + d % 2, y - d % 2] = desc
    incoming = defaultdict(list)
    buried = set()
    for (x, y), desc in belts.items():
        d, role, *_ = desc
        dx, dy = STEPS[d]
        if role == "input":
            for n in range(reach + 1):
                p = x + n * dx, y + n * dy
                buried.add((*p, d % 2))
                if belts.get(p, ())[:2] == (d, "output"):
                    break
        else:
            incoming[x + dx, y + dy].append(desc)
    return belts, incoming, buried


class _Grid:
    """Surface, north/south tunnels and east/west tunnels are separate resources."""

    def __init__(self, f, nets, margin):
        self.reach = f.tech.entities[UG]["max_distance"]
        pins = [p for net in nets for p in (net.start, net.end)]
        self.left = min(p[0] for p in pins) - margin - 1
        self.top = min(p[1] for p in pins) - margin - 1
        self.width = max(p[0] for p in pins) - self.left + margin + 2
        self.height = max(p[1] for p in pins) - self.top + margin + 2
        self.size = self.width * self.height
        self.step = (-self.width, 1, self.width, -1)
        coverage = getattr(f, "coverage", None)
        if coverage:
            for net in nets:
                a, b = net.start[:2], net.end[:2]
                coverage.require(f"The {net.item} belt start", *a)
                coverage.require(f"The {net.item} belt end", *b)
                if not coverage.connected(a, b):
                    raise ValueError(
                        f"No directed path for {net.item} from {a} to {b}. "
                        "Load connecting chunks or move the pins."
                    )
            # Unknown terrain and existing structures exclude all three
            # layers, including both underground directions.
            usable = coverage.window(self.left, self.top, self.width, self.height)
            self.hard = bytearray((~usable).tobytes()) * 3
        else:
            self.hard = bytearray(self.size * 3)
        self.usage = [0] * (self.size * 3)
        self.history = [0] * (self.size * 3)
        belts, incoming, buried = _existing(f, self.reach)
        occupied = f.occupied | f.blocked
        for j in range(self.height):
            for i in range(self.width):
                pos = (i + self.left, j + self.top)
                if (
                    i in (0, self.width - 1)
                    or j in (0, self.height - 1)
                    or pos in occupied
                    or pos in incoming
                ):
                    self.hard[j * self.width + i] = 1
        for x, y, axis in buried:
            if self.left <= x < self.left + self.width and self.top <= y < self.top + self.height:
                self.hard[self.index(x, y) + self.size * (1 + axis)] = 1

        reserved = set()
        exits = {}
        for net in nets:
            if any(d not in range(4) for d in (net.start[2], net.end[2])):
                raise ValueError(f"Bad heading in {net}")
            a, b = net.start[:2], net.end[:2]
            if {a, b} & reserved or a in occupied or b in occupied:
                raise ValueError(f"Blocked or duplicate pin in {net}")
            reserved.update((a, b))

            for p in (a, b):
                self.hard[self.index(*p)] = 1
            d = net.end[2]
            dx, dy = STEPS[d]
            next_tile = b[0] + dx, b[1] + dy
            target = belts.get(next_tile)
            if next_tile in exits and not (net.allow_sideload and exits[next_tile].allow_sideload):
                raise ValueError(f"Duplicate receiver at {next_tile}")
            exits[next_tile] = net
            if next_tile not in f.occupied:
                self.hard[self.index(*next_tile)] = 1
            if b in incoming and b != a:
                raise ValueError(f"Incoming side feed at {b} in {net}")
            if not net.allow_sideload:
                if len(incoming[a]) > 1 or any(
                    direction == (net.start[2] + 2) % 4 for direction, *_ in incoming[a]
                ):
                    raise ValueError(f"Incompatible incoming belt at {a}")
                if target and (
                    incoming[next_tile]
                    or target[1] == "output"
                    or (target[0] - d) % 4 == 2
                    or (target[3] != BELT and target[0] != d)
                ):
                    raise ValueError(f"Incompatible outgoing belt at {next_tile} for {net.item}")
                for _, _, item, _ in [*incoming[a], *([target] if target else [])]:
                    if (
                        item
                        and item != net.item
                        and not (isinstance(item, list) and net.item in item)
                    ):
                        raise ValueError(f"Material conflict at pin of {net}")
        if collision := reserved.intersection(exits):
            raise ValueError(f"Outlet points into a reserved pin at {min(collision)}")
        self.incoming = incoming

    def index(self, x, y):
        return (y - self.top) * self.width + x - self.left

    def xy(self, p):
        y, x = divmod(p, self.width)
        return self.left + x, self.top + y

    def find(self, net, penalty, margin, excluded=frozenset(), *, budget=None, ceiling=None):
        """A* over tile and arrival direction. A tunnel has two straight mouths."""
        sx, sy, sd = net.start
        tx, ty, td = net.end
        start, goal = self.index(sx, sy), self.index(tx, ty)
        if start == goal:
            if sd != td and (not net.flexible_start or net.straight_end or (sd - td) % 2 == 0):
                return None
            return [(goal, td, 0)]
        width = self.width
        steps = self.step
        size = self.size
        hard, usage, history = self.hard, self.usage, self.history
        minx, maxx = sorted((sx - self.left, tx - self.left))
        miny, maxy = sorted((sy - self.top, ty - self.top))
        minx -= margin
        maxx += margin
        miny -= margin
        maxy += margin
        gx, gy = tx - self.left, ty - self.top
        initial = 4 * start + sd
        todo = [(0, 0, initial)]
        best = {initial: 0}
        parent = {}
        allow_start = net.tunnel_start and all(q[0] == sd for q in self.incoming[sx, sy])
        finish = -1
        while todo:
            if budget is not None:
                if budget[0] <= 0:
                    return None
                budget[0] -= 1
            _, cost, state = heappop(todo)
            if best[state] != cost:
                continue
            if state == finish:
                pieces = []
                while state != initial:
                    state, p, d, n = parent[state]
                    pieces.append((p, d, n))
                pieces.reverse()
                resources = self.resources(pieces)
                if len(resources) == len(set(resources)):
                    return pieces
                # Heading-only search can revisit a tunnel mouth after a
                # hairpin. Exclude the incoming edge of the repeated resource.
                if len(excluded) >= 8:
                    return None
                seen = set()
                for i, piece in enumerate(pieces):
                    rs = self.resources([piece])
                    if not seen.isdisjoint(rs):
                        previous = pieces[max(0, i - 1)]
                        edge = piece if piece[2] else previous
                        return self.find(
                            net, penalty, margin, excluded | {edge}, budget=budget, ceiling=ceiling
                        )
                    seen.update(rs)
            p, heading = divmod(state, 4)
            if p == goal:
                if heading == td or (not net.straight_end and (td - heading) % 2):
                    v = cost + 10 + 4 * (heading != td)
                    if v < best.get(finish, 10**9):
                        best[finish] = v
                        parent[finish] = state, p, td, 0
                        heappush(todo, (v, v, finish))
                continue

            def push(q, d, n, v, state=state, p=p):
                if excluded and (p, d, n) in excluded:
                    return
                key = 4 * q + d
                if v >= best.get(key, 10**9):
                    return
                y, x = divmod(q, width)
                if not (minx <= x <= maxx and miny <= y <= maxy):
                    return
                distance = abs(x - gx) + abs(y - gy)
                if ceiling is not None and v + 10 * (distance + 1) >= ceiling:
                    return
                best[key] = v
                parent[key] = state, p, d, n
                heappush(todo, (v + 11 * distance, v, key))

            v = cost + 10 + history[p] + penalty * usage[p]
            for d in (
                (heading,)
                if p == start and not net.flexible_start
                else (heading, (heading + 1) % 4, (heading - 1) % 4)
            ):
                if (
                    p == start
                    and net.flexible_start
                    and any((d - e[0]) % 4 == 2 for e in self.incoming[sx, sy])
                ):
                    continue
                q = p + steps[d]
                if not hard[q] or q == goal:
                    push(q, d, 0, v + 4 * (d != heading))
            if p == start and not allow_start:
                continue
            offset = size * (1 + heading % 2)
            if hard[offset + p]:
                continue
            delta = steps[heading]
            crossing = False
            price = history[offset + p] + penalty * usage[offset + p]
            t = p
            for span in range(1, self.reach + 1):
                t += delta
                if t <= width or t >= size - width or t % width in (0, width - 1):
                    break
                slot = offset + t
                if hard[slot]:
                    break
                price += history[slot] + penalty * usage[slot]
                if crossing and span >= 2:
                    jump = v + 10 * span + 24 + price + history[t] + penalty * usage[t]
                    if (
                        t == goal
                        and net.tunnel_end
                        and heading == td
                        and (p, heading, span) not in excluded
                        and jump < best.get(finish, 10**9)
                    ):
                        best[finish] = jump
                        parent[finish] = state, p, heading, span
                        heappush(todo, (jump, jump, finish))
                    elif not hard[t] and (not hard[t + delta] or t + delta == goal):
                        push(t + delta, heading, span, jump)
                if hard[t] or usage[t] or history[t]:
                    crossing = True
        return None

    def resources(self, pieces):
        used = []
        for p, d, span in pieces:
            used.append(p)
            if span:
                delta = self.step[d]
                used.append(p + span * delta)
                offset = self.size * (1 + d % 2)
                used.extend(offset + p + i * delta for i in range(span + 1))
        return used

    def tiles(self, pieces):
        for p, d, span in pieces:
            if span:
                yield (*self.xy(p), d, "input")
                yield (*self.xy(p + span * self.step[d]), d, "output")
            else:
                yield (*self.xy(p), d, None)


def _cost(path):
    return sum(10 * (n + 1) + 24 * bool(n) for _, _, n in path) + 4 * sum(
        a[1] != b[1] for a, b in zip(path, path[1:], strict=False)
    )


def _splice(grid, net, pieces, disputed, margin):
    """Reroute only the disputed interval, preserving both unchanged tails.

    Endpoints inside the route retain the heading of the incoming or outgoing
    piece. A tunnel is one indivisible piece, so a cut cannot orphan a mouth.
    The existing route must already be counted in grid.usage.
    """
    hits = [j for j, p in enumerate(pieces) if not disputed.isdisjoint(grid.resources([p]))]
    if not hits or hits[-1] - hits[0] > 20:
        return
    for pad in (3, 7):
        lo, hi = max(0, hits[0] - pad), min(len(pieces), hits[-1] + pad + 1)
        while hi < len(pieces) and pieces[hi - 1][2]:
            hi += 1
        start = (*grid.xy(pieces[lo][0]), pieces[lo - 1][1]) if lo else net.start
        last, direction, _ = pieces[hi - 1]
        end = net.end if hi == len(pieces) else (*grid.xy(last), direction)
        local = replace(
            net,
            start=start,
            end=end,
            flexible_start=net.flexible_start if not lo else True,
            tunnel_start=net.tunnel_start if not lo else True,
            straight_end=net.straight_end if hi == len(pieces) else False,
            tunnel_end=net.tunnel_end if hi == len(pieces) else True,
        )
        old = grid.resources(pieces[lo:hi])
        for k in old:
            grid.usage[k] -= 1
        try:
            new = grid.find(local, 10**6, min(pad, margin), budget=[4096])
            if not new or any(grid.usage[k] for k in grid.resources(new)):
                continue
            result = pieces[:lo] + new + pieces[hi:]
            used = grid.resources(result)
            if len(set(used)) == len(used):
                return result
        finally:
            for k in old:
                grid.usage[k] += 1


def _swap_pins(grid, f, nets, i, paths, paths_used, margin, observer):
    """Exchange two outputs of the same item bank. No receiver or outlet moves."""
    failed = nets[i]
    src, dst, pin = f.branches[failed]
    for j, peer in enumerate(nets):
        if j == i or peer.item != failed.item or f.branches[peer][0] != src:
            continue
        _, other, socket = f.branches[peer]
        # The overflow lane is physically selected on the splitter. Swapping
        # it with an internal branch would give public exports first claim.
        if "sink" in (dst, other) and getattr(f, "links", {}).get(src, {}).get("overflow"):
            continue
        a = replace(failed, start=peer.start)
        b = replace(peer, start=failed.start)
        first = grid.find(a, 18, margin, budget=[8000])
        if not first:
            continue
        second = grid.find(b, 18, margin, budget=[8000])
        if not second:
            continue
        del f.branches[failed], f.branches[peer]
        f.branches[a], f.branches[b] = (src, dst, socket), (src, other, pin)
        nets[i], nets[j] = a, b
        if observer is not None:
            observer.connections(f, f.banks, nets)
        if paths[j] is not None:
            for k in paths_used[j]:
                grid.usage[k] -= 1
            paths[j], paths_used[j] = second, grid.resources(second)
            for k in paths_used[j]:
                grid.usage[k] += 1
            if observer is not None:
                observer.path(j, tuple(grid.tiles(second)), 0, "reroute")
        x, y, _ = failed.start
        f.repairs.append(
            dict(
                kind="pin",
                x=x,
                y=y,
                nets=[i, j],
                detail=f"Swapped two {failed.item} output taps on {src}",
            )
        )
        return first


def _release_neighbour(grid, nets, paths, paths_used, conflicts, margin):
    """Break a small congestion cycle by rerouting a third, otherwise frozen net."""
    claimants = [i for i, used in enumerate(paths_used) if not conflicts.isdisjoint(used)]
    if len(claimants) != 2:
        return []
    neighbours = {}
    for conflict in conflicts:
        x, y = grid.xy(conflict % grid.size)
        for dx in range(-5, 6):
            for dy in range(-5, 6):
                distance = abs(dx) + abs(dy)
                if distance > 5:
                    continue
                p = grid.index(x + dx, y + dy)
                for layer in range(3):
                    key = p + layer * grid.size
                    neighbours[key] = min(distance, neighbours.get(key, 6))
    order = []
    for i, used in enumerate(paths_used):
        if i in claimants:
            continue
        nearest = min((neighbours[k] for k in used if k in neighbours), default=6)
        if nearest <= 5:
            order.append((nearest, len(paths[i]), i))
    # Never rip up the whole neighbourhood. All three replacements must
    # succeed together or the previous usage counters are restored.
    for _, _, extra in sorted(order)[:10]:
        for lead in (claimants, claimants[::-1]):
            group = [*lead, extra]
            replacements = {}
            for i in group:
                for k in paths_used[i]:
                    grid.usage[k] -= 1
            for i in group:
                new = grid.find(nets[i], 10**6, min(18, margin), budget=[8192])
                if not new:
                    break
                used = grid.resources(new)
                if any(grid.usage[k] for k in used):
                    break
                for k in used:
                    grid.usage[k] += 1
                replacements[i] = new, used
            else:
                for i, (pieces, used) in replacements.items():
                    paths[i], paths_used[i] = pieces, used
                return group
            for _, used in replacements.values():
                for k in used:
                    grid.usage[k] -= 1
            for i in group:
                for k in paths_used[i]:
                    grid.usage[k] += 1
    return []


def _widen_detour(grid, nets, paths, paths_used, conflicts, margin):
    """Permit one contested route to move beyond its pin rectangle's local budget.

    Long shared obstructions can force both claimants onto the last legal
    track inside their individual windows. Keep the global board boundary
    and every other path fixed, and allow one additional tunnel-length turn.
    """
    extra = grid.reach + 3
    candidates = [i for i, used in enumerate(paths_used) if not conflicts.isdisjoint(used)]
    for i in candidates[:4]:
        for k in paths_used[i]:
            grid.usage[k] -= 1
        new = grid.find(nets[i], 10**6, margin + extra, budget=[45000])
        if new:
            used = grid.resources(new)
            if not any(grid.usage[k] for k in used):
                paths[i], paths_used[i] = new, used
                for k in used:
                    grid.usage[k] += 1
                return [i]
        for k in paths_used[i]:
            grid.usage[k] += 1
    return []


def route(f, nets, *, margin=42, retries=25, commit=True, observer=None, repair=False):
    """Route a batch in Factorio tile space, placing only after full success.

    Try local windows first. Widen each difficult net's window independently
    up to margin tiles beyond its pin rectangle. Occupied surface tiles and
    axially conflicting tunnel spans are hard obstacles. Other nets in this
    batch compete for those resources through increasing congestion prices.
    """
    if not isinstance(nets, list):
        nets = tuple(nets)
    if margin < 0 or retries < 0:
        raise ValueError("Negative router budget")
    if not nets:
        return []
    grid = _Grid(f, nets, margin)
    if repair and not hasattr(f, "repairs"):
        f.repairs = []
    patches_left = 28 if repair else 0
    paths = [None] * len(nets)
    paths_used = [[] for _ in nets]
    windows = [min(12, margin)] * len(nets)
    pending = list(range(len(nets)))
    previous = set()
    repeated = 0
    stats = getattr(f, "routing_stats", {})
    lowest, last_gain = float("inf"), 0
    for iteration in range(retries + 1):
        stats["rounds"] = iteration + 1
        for i in pending:
            for k in paths_used[i]:
                grid.usage[k] -= 1
            if iteration:
                windows[i] = min(margin, windows[i] + 3)
            while True:
                pieces = grid.find(nets[i], 18 + iteration * 18, windows[i])
                if pieces is not None:
                    break
                if windows[i] >= margin:
                    # A failed detour does not invalidate a previously legal
                    # path. Keep its congestion visible for the next round.
                    if paths[i] is not None:
                        pieces = paths[i]
                        break
                    if repair and isinstance(nets, list) and hasattr(f, "branches"):
                        pieces = _swap_pins(grid, f, nets, i, paths, paths_used, margin, observer)
                        if pieces:
                            break
                    raise ValueError(f"No directed path for #{i} {nets[i]}")
                windows[i] = min(margin, windows[i] * 2)

            if observer is not None and paths[i] != pieces:
                observer.path(i, tuple(grid.tiles(pieces)), iteration)
            paths[i] = pieces
            used = grid.resources(pieces)
            paths_used[i] = used
            for k in used:
                grid.usage[k] += 1
        conflicts = {k for k, n in enumerate(grid.usage) if n > 1}
        if iteration == 0:
            stats["initial_conflicts"] = len(conflicts)
        if observer is not None and conflicts:
            observer.conflicts(
                iteration, [(*grid.xy(k % grid.size), k // grid.size) for k in sorted(conflicts)]
            )
        # When prices stall, freeze the rest of the design. Small, bounded
        # splices avoid another expensive global search for a single crossing.
        if (
            patches_left
            and 0 < len(conflicts) <= 8
            and (iteration == retries or (iteration >= 4 and conflicts == previous))
        ):
            for i in pending:
                hit = conflicts.intersection(paths_used[i])
                if not hit or not patches_left:
                    continue
                patches_left -= 1
                new = _splice(grid, nets[i], paths[i], hit, margin)
                if not new:
                    continue
                for k in paths_used[i]:
                    grid.usage[k] -= 1
                paths[i], paths_used[i] = new, grid.resources(new)
                for k in paths_used[i]:
                    grid.usage[k] += 1
                x, y = grid.xy(min(hit) % grid.size)
                f.repairs.append(
                    dict(
                        kind="crossing",
                        x=x,
                        y=y,
                        net=i,
                        detail=f"Detoured {nets[i].item} around a contested span",
                    )
                )
                if observer is not None:
                    observer.path(i, tuple(grid.tiles(new)), iteration, "reroute")
                conflicts = {k for k in conflicts if grid.usage[k] > 1}
        if repair and 0 < len(conflicts) <= 3 and iteration - last_gain in (5, 6, 15, 16, 29, 30):
            # Historical penalties encourage the same dead-end even after
            # unlocking a detour. Restore history if the transaction fails.
            saved_history = grid.history
            grid.history = [0] * len(saved_history)
            try:
                changed = _release_neighbour(grid, nets, paths, paths_used, conflicts, margin)
                if not changed and iteration - last_gain in (5, 15, 29):
                    changed = _widen_detour(grid, nets, paths, paths_used, conflicts, margin)
            finally:
                grid.history = saved_history
            if changed:
                x, y = grid.xy(min(conflicts) % grid.size)
                f.repairs.append(
                    dict(
                        kind="crossing",
                        x=x,
                        y=y,
                        nets=changed,
                        detail=(
                            "Reopened a blocked routing window for a local detour"
                            if len(changed) == 1
                            else "Rerouted two claimants and a nearby belt together"
                        ),
                    )
                )
                if observer is not None:
                    for i in changed:
                        observer.path(i, tuple(grid.tiles(paths[i])), iteration, "reroute")
                conflicts = {k for k in conflicts if grid.usage[k] > 1}
        stats["remaining_conflicts"] = len(conflicts)
        if len(conflicts) < lowest:
            lowest, last_gain = len(conflicts), iteration
        elif repair and iteration - last_gain >= 30:
            raise ValueError(
                f"Routing stalled for 30 rounds with {len(conflicts)} conflicts. "
                "Increase the row gap or try another placement."
            )
        if not conflicts:
            # Prices used during negotiation may have sent both belts
            # underground at a single crossing. Sweep once with all other
            # paths locked to reclaim redundant tunnels and detours.
            if iteration:
                grid.history = [0] * len(grid.history)
                for i, old in enumerate(paths):
                    if not any(n for _, _, n in old):
                        continue
                    for k in paths_used[i]:
                        grid.usage[k] -= 1
                    # A refinement cannot pay for a detour more expensive than
                    # the incumbent. Include one possible turn at the source.
                    new = grid.find(nets[i], 10**6, margin, ceiling=_cost(old) + 4)
                    if new and _cost(new) < _cost(old):
                        used = grid.resources(new)
                        if not any(grid.usage[k] for k in used):
                            paths[i] = new
                            paths_used[i] = used
                            if observer is not None:
                                observer.path(i, tuple(grid.tiles(new)), iteration, "sweep")
                    for k in paths_used[i]:
                        grid.usage[k] += 1
            result = [tuple(grid.tiles(p)) for p in paths]
            if commit:
                saved = f.group
                for net, path in zip(nets, result, strict=True):
                    f.group = net.group or net.item
                    for x, y, d, role in path:
                        belt(f, x, y, d, net.item, role)
                f.group = saved
            return result
        for k in conflicts:
            grid.history[k] += 26
        repeated = repeated + 1 if conflicts == previous else 0
        previous = conflicts
        affected = conflicts
        if repeated >= 3 and len(conflicts) <= 8:
            # Negotiating only the claimants can leave every detour occupied by
            # frozen neighbours. Release routes on all layers near the deadlock.
            affected = set(conflicts)
            radius = min(5, 1 + repeated // 3)
            for conflict in conflicts:
                x, y = grid.xy(conflict % grid.size)
                for i in range(-radius, radius + 1):
                    for j in range(-radius, radius + 1):
                        tile = grid.index(x + i, y + j)
                        affected.update(tile + grid.size * k for k in range(3))
            for i in pending:
                windows[i] = margin
        pending = [i for i, used in enumerate(paths_used) if not affected.isdisjoint(used)]
        if iteration % 2 == 0:
            pending.reverse()
    raise ValueError(f"{len(conflicts)} unresolved crossings on nets {pending}")
