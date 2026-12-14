"""Route agent: A* and Dijkstra shortest-path search, written from scratch."""
import heapq
import math
from dataclasses import dataclass


@dataclass
class Route:
    points: list        # [(x, y), ...]
    levels: list        # level of each point
    kinds: list         # kind of the edge that leads to each point (first is "start")
    length: float       # metres
    goal: int           # node reached
    expanded: int       # nodes explored, for comparing algorithms
    algorithm: str


def find_route(net, sources, goals, algorithm="astar"):
    """sources: {node: initial cost}. goals: set of nodes. Returns Route or None."""
    goals = set(goals)
    targets = [net.xy[g] for g in goals]

    def heuristic(n):
        if algorithm == "dijkstra":
            return 0.0
        x, y = net.xy[n]
        # straight-line distance never overestimates, so A* stays optimal
        return min(math.hypot(x - gx, y - gy) for gx, gy in targets)

    best = dict(sources)
    parent = {n: None for n in sources}
    queue = [(cost + heuristic(n), cost, n) for n, cost in sources.items()]
    heapq.heapify(queue)
    done = set()
    while queue:
        _, cost, node = heapq.heappop(queue)
        if node in done:
            continue
        done.add(node)
        if node in goals:
            path = []
            while node is not None:
                path.append(node)
                node = parent[node]
            path.reverse()
            kinds = ["start"] + [net.adj[a][b][1] for a, b in zip(path, path[1:])]
            # walking distance: the search cost also contains door penalties
            length = sources[path[0]] + sum(
                net.adj[a][b][0] if net.adj[a][b][1] == "stairs"
                else math.dist(net.xy[a], net.xy[b]) for a, b in zip(path, path[1:]))
            return Route([net.xy[n] for n in path], [net.level[n] for n in path],
                         kinds, length, path[-1], len(done), algorithm)
        for nbr, (step, _, _) in net.adj[node].items():
            new = cost + step
            if new < best.get(nbr, math.inf):
                best[nbr] = new
                parent[nbr] = node
                heapq.heappush(queue, (new + heuristic(nbr), new, nbr))
    return None
