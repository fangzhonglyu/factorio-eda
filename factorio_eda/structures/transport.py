"""Local two-lane routing and orthogonal crossings on a complete array footprint."""

from collections import Counter, defaultdict

from .search import step, track


def streams(taps):
    groups = defaultdict(list)
    for t in taps:
        groups[t.side, t.material].append(t)
    return groups


def terminal_streams(taps, assigned):
    """A feeder meters one lane. A collection terminal can drain both lanes."""
    groups = defaultdict(list)
    for t in taps:
        groups[t.side, t.material, assigned[t] if t.side == "in" else None].append(t)
    return groups


def _balance_feed(taps, capacity):
    """Keep all parallel arms at one machine on the same source binding."""
    owners = Counter()
    for t in taps:
        owners[t.owner] += t.rate
    if sum(owners.values()) > 2 * capacity:
        return None
    # Try the lighter lane first. Backtrack over unequal demands when greedy
    # allocation fails, merging symmetric states and bounding pathological nets.
    pending = owners.most_common()
    seen = set()
    stack = [(0, 0, {})]
    while stack and len(seen) < 1024:
        left, right, lanes = stack.pop()
        if len(lanes) == len(pending):
            return {t: lanes[t.owner] for t in taps}
        state = len(lanes), min(left, right)
        if state in seen:
            continue
        seen.add(state)
        owner, rate = pending[len(lanes)]
        choices = [(left, "left"), (right, "right")]
        for load, lane in sorted(choices, reverse=True):
            if load + rate <= capacity:
                stack.append(
                    (
                        left + (rate if lane == "left" else 0),
                        right + (rate if lane == "right" else 0),
                        lanes | {owner: lane},
                    )
                )
    return None


def assign_lanes(taps, turns, lane_rate=None):
    """Output arms fix the drop lane. Inputs can take the remaining lane."""
    result, occupied = {}, {}
    groups = streams(taps)
    if (
        lane_rate
        and len(groups) == 1
        and taps[0].side == "in"
        and sum(t.rate for t in taps) > lane_rate
    ):
        return _balance_feed(taps, lane_rate)
    for key, group in groups.items():
        if key[0] == "out":
            for tap in group:
                lane = "left" if (turns - tap.face) % 4 == 1 else "right"
                if occupied.setdefault(lane, key) != key:
                    return None
                result[tap] = lane
    for key, group in groups.items():
        if key[0] == "in":
            lane = next((v for v in ("left", "right") if v not in occupied), None)
            if lane is None:
                return None
            occupied[lane] = key
            for tap in group:
                result[tap] = lane
    return result


def tunnel_path(path, blocked, stops, reach):
    """Replace blocked intervals by the shortest legal pairs, keeping all taps exposed.

    Keep both terminal tiles as ordinary belts. Intervals with only one free
    tile between them must be crossed with a single pair of undergrounds.
    """
    holes = [i for i, p in enumerate(path) if p in blocked]
    if not holes:
        return path, {}
    if not reach or holes[0] < 2 or holes[-1] >= len(path) - 2:
        return None
    endpoints, surface = {}, []
    cursor = 0
    i = 0
    while i < len(holes):
        start = holes[i] - 1
        while i + 1 < len(holes) and holes[i + 1] - holes[i] <= 2:
            i += 1
        end = holes[i] + 1
        if end - start > reach or stops.intersection(path[start : end + 1]):
            return None
        surface.extend(path[cursor : start + 1])
        endpoints[path[start]] = "input"
        endpoints[path[end]] = "output"
        cursor = end
        i += 1
    surface.extend(path[cursor:])
    return surface, endpoints


def _options(area, lane, taps, eq, isolate, through=False):
    """Enumerate full runs, boundary bends and opposed, disjoint segments."""
    axis, offset = lane
    path = track(area, lane)
    ordered = sorted(taps, key=lambda t: t.belt[axis])

    def run(group, low, bend=False):
        groups = streams(group)
        if len(groups) > 1 + eq.dual_lane:
            return None
        if isolate and len({isolate[t.owner] for t in group if t.side == "in"}) > 1:
            return None
        entry = any(t.side == "in" for t in group)
        exit_ = any(t.side == "out" for t in group)
        turns = (axis + 1 + (0 if low == entry else 2)) % 4
        assigned = assign_lanes(group, turns, eq.lane_rate if eq.dual_lane else None)
        if not assigned:
            return None
        loads = Counter()
        for t in group:
            loads[assigned[t]] += t.rate
        if max(loads.values()) > eq.lane_rate or (
            not eq.dual_lane and sum(loads.values()) > eq.lane_rate
        ):
            return None
        first = path.index(group[0].belt)
        last = path.index(group[-1].belt)
        if through or (entry and exit_):
            # Both ends are live. Never terminate either stream at an interior tap.
            line = path[:]
        elif bend:
            line = path[max(0, first - 1) : last + 1] if low else path[first : last + 2]
        else:
            line = path[: last + 1] if low else path[first:]
        if low != entry:
            line.reverse()
        return line, group, turns, assigned

    if through:
        # Standard track boundaries. One continuous, increasing-coordinate
        # belt per rail, including the unused distance past the last tap.
        if option := run(ordered, any(t.side == "in" for t in taps)):
            yield (option,)
        return
    for low in (True, False):
        if option := run(ordered, low):
            yield (option,)
        outer = ((area.y, area.y + area.height - 1), (area.x, area.x + area.width - 1))[axis]
        if offset in outer and all(t.side == "in" for t in taps):
            if option := run(ordered, low, True):
                yield (option,)
    for i in range(1, len(ordered)):
        if ordered[i].belt[axis] - ordered[i - 1].belt[axis] < 2:
            continue
        # A machine port can use parallel arms. Its complete parent binding
        # belongs to exactly one local terminal.
        if {(t.owner, t.side, t.material) for t in ordered[:i]}.intersection(
            (t.owner, t.side, t.material) for t in ordered[i:]
        ):
            continue
        left, right = run(ordered[:i], True), run(ordered[i:], False)
        if left and right and set(left[0]).isdisjoint(right[0]):
            yield left, right


def route_tracks(
    area,
    lanes,
    occupied,
    eq,
    reach,
    isolate,
    power,
    budget=300,
    *,
    through=False,
    balance_ends=False,
    internal=frozenset(),
    guards=frozenset(),
    sinks=None,
):
    """Try both over/under assignments at each conflict, including repeat seams."""

    def rank(parts):
        # When a trunk has to be split, prefer a cut that spreads demand
        # evenly across the two ends before breaking ties by belt length.
        load = 0
        if balance_ends and len(parts) > 1:
            load = max(sum(t.rate for t in taps) for _, taps, _, _ in parts)
        return len(parts), load, sum(len(p[0]) for p in parts)

    choices = []
    blocked = occupied | guards
    for lane, taps in sorted(lanes.items()):
        options = []
        for parts in _options(area, lane, taps, eq, isolate, through):
            if sinks is not None and any(
                len(
                    {
                        sink
                        for t in group
                        if t.side == "out"
                        for sink in sinks.get((t.owner, t.material), ())
                    }
                )
                > 1
                for _, group, _, _ in parts
            ):
                continue
            if all(
                step(path[-1], turns) not in internal
                and tunnel_path(path, blocked, {t.belt for t in group}, reach)
                for path, group, turns, _ in parts
            ):
                options.append(parts)
        if not options:
            return None
        choices.append(sorted(options, key=rank))
    choices.sort(key=len)

    # State is local to a trial. Adding a new crossing can reroute an earlier
    # track. A buried span reserves only its two mouths on the surface.
    def search(i, lines, forced):
        nonlocal budget
        budget -= 1
        if budget < 0:
            return None
        used, ends, resolved = {}, {}, []
        guards = {step(path[-1], turns) for path, _, turns, _ in lines}
        for j, (path, taps, turns, _) in enumerate(lines):
            routed = tunnel_path(path, blocked | guards | forced[j], {t.belt for t in taps}, reach)
            if routed is None:
                return None
            surface, pairs = routed
            for pos in surface:
                if pos in used:
                    if reach:
                        for k in (j, used[pos]):
                            avoid = forced.copy()
                            avoid[k] = avoid[k] | {pos}
                            if solution := search(i, lines, avoid):
                                return solution
                    return None
                used[pos] = j
            ends.update(pairs)
            resolved.append((surface, taps, turns))
        if i == len(choices):
            poles = power(set(used))
            if poles:
                assignments = {t: lane for _, _, _, a in lines for t, lane in a.items()}
                return tuple(resolved), ends, poles, assignments
            return None
        for parts in choices[i]:
            if budget <= 0:
                break
            if solution := search(i + 1, lines + parts, forced + [set() for _ in parts]):
                return solution
        return None

    return search(0, (), [])
