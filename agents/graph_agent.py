"""Graph agent: turns paths, rooms, entrances and stairs into one walkable network.

Survey data usually has small gaps, so this agent also repairs them and records
every link it had to assume in `notes`.
"""
import math

from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

from .models import OUTDOOR, Place, floor_name

SNAP = 0.75          # metres: points this close are treated as touching
STAIR_COST = 8.0     # metres of walking that one flight of stairs is worth
DOOR_COST = 25.0     # extra cost of using a door, so routes don't cut through buildings
SHORTCUT = 2.6       # metres: corridor lines this close are one corridor drawn twice


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _project(p, a, b):
    """Closest point to p on the segment a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0 if length == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length))
    return (a[0] + t * dx, a[1] + t * dy)


class Network:
    def __init__(self):
        self.xy = []          # node id -> (x, y)
        self.level = []       # node id -> floor number or OUTDOOR
        self.adj = []         # node id -> {neighbour: (cost, kind, building)}
        self._index = {}
        self.places = []
        self.notes = []

    # ---- basic graph operations ----
    def node(self, p, level):
        key = (round(p[0], 1), round(p[1], 1), level)
        if key not in self._index:
            self._index[key] = len(self.xy)
            self.xy.append((p[0], p[1]))
            self.level.append(level)
            self.adj.append({})
        return self._index[key]

    def link(self, a, b, kind, building="", cost=None):
        if a == b:
            return
        length = _dist(self.xy[a], self.xy[b])
        cost = length if cost is None else max(cost, length)
        if b not in self.adj[a] or cost < self.adj[a][b][0]:
            self.adj[a][b] = (cost, kind, building)
            self.adj[b][a] = (cost, kind, building)

    def edges(self, level, building=None, kinds=("outdoor", "corridor", "bridge")):
        for a, nbrs in enumerate(self.adj):
            if self.level[a] != level:
                continue
            for b, (_, kind, bld) in nbrs.items():
                if a < b and self.level[b] == level and kind in kinds:
                    if building is None or bld == building:
                        yield a, b, kind, bld

    def nearest_edge(self, p, level, building=None):
        best = None
        for a, b, kind, bld in self.edges(level, building):
            q = _project(p, self.xy[a], self.xy[b])
            d = _dist(p, q)
            if best is None or d < best[0]:
                best = (d, q, a, b, kind, bld)
        return best

    def attach(self, p, level, building=None, max_dist=float("inf")):
        """Split the closest path at the point nearest to p; return (node, gap)."""
        hit = self.nearest_edge(p, level, building)
        if hit is None or hit[0] > max_dist:
            return None, None
        d, q, a, b, kind, bld = hit
        m = self.node(q, level)
        if m not in (a, b):
            del self.adj[a][b], self.adj[b][a]
            self.link(a, m, kind, bld)
            self.link(m, b, kind, bld)
        return m, d


def _add_lines(net, lines, level, kind):
    """Add (line, building) pairs, joining them where they cross or nearly touch."""
    segments = []
    for line, building in lines:
        pts = [(c[0], c[1]) for c in line.coords]
        segments += [(a, b, building) for a, b in zip(pts, pts[1:]) if a != b]
    if not segments:
        return
    geoms = [LineString([a, b]) for a, b, _ in segments]
    tree = STRtree(geoms)
    cuts = [[a, b] for a, b, _ in segments]
    joins = []
    for i, (a, b, building) in enumerate(segments):
        for end in (a, b):
            for j in tree.query(Point(end).buffer(SNAP)):
                c, d, _ = segments[j]
                q = _project(end, c, d)
                if j != i and _dist(end, q) <= SNAP:
                    cuts[j].append(q)
                    joins.append((end, q, building))
        for j in tree.query(geoms[i], predicate="intersects"):
            if j > i:
                cross = geoms[i].intersection(geoms[j])
                if cross.geom_type == "Point":
                    cuts[i].append(cross.coords[0])
                    cuts[j].append(cross.coords[0])
    for (a, b, building), points in zip(segments, cuts):
        points.sort(key=lambda p: _dist(a, p))
        ids = [net.node(p, level) for p in points]
        for u, v in zip(ids, ids[1:]):
            net.link(u, v, kind, building)
    for p, q, building in joins:
        net.link(net.node(p, level), net.node(q, level), kind, building)


def _components(net, level):
    seen, groups = set(), []
    for start in range(len(net.xy)):
        if start in seen or net.level[start] != level or not net.adj[start]:
            continue
        stack, group = [start], []
        seen.add(start)
        while stack:
            u = stack.pop()
            group.append(u)
            for v in net.adj[u]:
                if v not in seen and net.level[v] == level:
                    seen.add(v)
                    stack.append(v)
        groups.append(group)
    return groups


def _bridge(net, level, max_gap, same_building_only=False):
    """Join separate pieces of one level, shortest gap first."""
    while True:
        groups = _components(net, level)
        if len(groups) < 2:
            return
        owner = {n: i for i, g in enumerate(groups) for n in g}
        edges = list(net.edges(level))
        best = None
        for n, i in owner.items():
            buildings = {v[2] for v in net.adj[n].values()}
            for a, b, _, bld in edges:
                if owner[a] == i or (same_building_only and bld not in buildings):
                    continue
                q = _project(net.xy[n], net.xy[a], net.xy[b])
                d = _dist(net.xy[n], q)
                if d <= max_gap and (best is None or d < best[0]):
                    best = (d, n, q, a, b, bld)
        if best is None:
            owners = {v[2] for n in owner for v in net.adj[n].values()}
            if same_building_only and len(groups) <= len(owners):
                return              # one piece per building is expected
            net.notes.append(f"{floor_name(level).capitalize()}: {len(groups)} path pieces "
                             f"are still not connected to each other.")
            return
        d, n, q, a, b, bld = best
        m = net.node(q, level)
        if m not in (a, b):
            kind = net.adj[a][b][1]
            del net.adj[a][b], net.adj[b][a]
            net.link(a, m, kind, bld)
            net.link(m, b, kind, bld)
        net.link(n, m, "bridge", bld)
        if d > 1:
            net.notes.append(f"Assumed a {d:.0f} m link to close a gap in paths ({floor_name(level)}).")


def _shortcuts(net, level):
    """Join corridor lines that run side by side but were never connected."""
    added = 0
    for n in range(len(net.xy)):
        if net.level[n] != level or not net.adj[n]:
            continue
        near = {n: 0.0}          # everything already within 12 m on foot
        queue = [n]
        while queue:
            u = queue.pop()
            for v, (cost, _, _) in net.adj[u].items():
                if near[u] + cost <= 12 and near[u] + cost < near.get(v, 1e9):
                    near[v] = near[u] + cost
                    queue.append(v)
        buildings = {v[2] for v in net.adj[n].values()}
        for a, b, kind, bld in list(net.edges(level)):
            if bld not in buildings or n in (a, b) or a in near or b in near:
                continue
            q = _project(net.xy[n], net.xy[a], net.xy[b])
            if _dist(net.xy[n], q) <= SHORTCUT:
                m = net.node(q, level)
                if m not in (a, b):
                    del net.adj[a][b], net.adj[b][a]
                    net.link(a, m, kind, bld)
                    net.link(m, b, kind, bld)
                net.link(n, m, "bridge", bld)
                added += 1
                break
    if added:
        net.notes.append(f"Joined {added} side-by-side corridor lines ({floor_name(level)}).")


def build_network(campus, max_outdoor_gap=40.0, max_indoor_gap=4.0):
    net = Network()
    _add_lines(net, [(line, "") for line in campus.outdoor], OUTDOOR, "outdoor")
    floors = sorted({f for _, _, f in campus.indoor})
    for floor in floors:
        _add_lines(net, [(l, b) for l, b, f in campus.indoor if f == floor], floor, "corridor")
    _bridge(net, OUTDOOR, max_outdoor_gap)
    for floor in floors:
        _bridge(net, floor, max_indoor_gap, same_building_only=True)
        _shortcuts(net, floor)

    building_name = lambda b: campus.buildings.get(b, {}).get("name", b or "campus")

    # entrances join the outdoor paths to the ground-floor corridors
    entrance_nodes = {}
    for e in campus.entrances:
        p = (e["pt"].x, e["pt"].y)
        inside, inside_gap = net.attach(p, 0, e["building"], max_dist=20)
        level = 0 if inside is not None else OUTDOOR
        door = net.node(p, level)
        outside, gap = net.attach(p, OUTDOOR, max_dist=60)
        if inside is not None:
            net.link(door, inside, "entrance", e["building"],
                     cost=_dist(net.xy[door], net.xy[inside]) + DOOR_COST)
        if outside is not None:
            net.link(door, outside, "entrance", e["building"])
            if gap > 5:
                net.notes.append(f"Assumed a {gap:.0f} m walkway from the outdoor path to "
                                 f"{e['name']} ({e['id']}).")
        else:
            net.notes.append(f"{e['name']} ({e['id']}) is too far from any outdoor path.")
        entrance_nodes.setdefault(e["building"], []).append(door)
        net.places.append(Place(f"entrance:{e['id']}", f"{e['name']}", "entrance", [door],
                                building=building_name(e["building"])))

    # stairs
    stair_nodes = {}
    for s in campus.stairs:
        hall, gap = net.attach((s["pt"].x, s["pt"].y), s["floor"], s["building"], max_dist=30)
        if hall is None:
            net.notes.append(f"Staircase {s['id']} has no corridor nearby and was skipped.")
            continue
        top = net.node((s["pt"].x, s["pt"].y), s["floor"])
        net.link(top, hall, "corridor", s["building"])
        stair_nodes[s["id"]] = (top, s)
    links = list(campus.links)
    if not links:   # no table supplied: pair stairs that sit above one another
        for a, (_, s) in stair_nodes.items():
            for b, (_, t) in stair_nodes.items():
                if (s["building"] == t["building"] and t["floor"] == s["floor"] + 1
                        and s["pt"].distance(t["pt"]) < 6):
                    links.append((a, b))
    for a, b in links:
        if a in stair_nodes and b in stair_nodes:
            net.link(stair_nodes[a][0], stair_nodes[b][0], "stairs",
                     stair_nodes[a][1]["building"], cost=STAIR_COST)

    # rooms
    seen = set()
    for r in campus.rooms:
        key = f"room:{r['id']}:{r['floor']}"
        if key in seen:
            continue
        seen.add(key)
        p = (r["pt"].x, r["pt"].y)
        hall, _ = net.attach(p, r["floor"], r["building"], max_dist=40)
        if hall is None:
            net.notes.append(f"{r['name']} has no corridor on its floor and cannot be routed to.")
            continue
        node = net.node(p, r["floor"])
        net.link(node, hall, "room", r["building"])
        net.places.append(Place(key, r["name"], "room", [node], building_name(r["building"]),
                                r["floor"], r["type"].strip(), r["desc"]))

    for bid, b in campus.buildings.items():
        if bid in entrance_nodes:
            net.places.append(Place(f"building:{bid}", b["name"], "building",
                                    entrance_nodes[bid], building=b["name"]))
    for i, poi in enumerate(campus.pois):
        p = (poi["pt"].x, poi["pt"].y)
        hall, gap = net.attach(p, OUTDOOR, max_dist=100)
        if hall is None:
            continue
        node = net.node(p, OUTDOOR)
        net.link(node, hall, "entrance")
        net.places.append(Place(f"poi:{i}", poi["name"], "poi", [node],
                                category=poi["category"], desc=poi["desc"]))
    return net
