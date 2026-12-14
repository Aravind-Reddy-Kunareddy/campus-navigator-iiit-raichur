"""Live-location agent: starts the route at the user's own GPS position.

GPS cannot tell which floor you are on, so the floor comes from the user.
"""
import math
from dataclasses import dataclass, field

from shapely.geometry import LineString, Point

from .models import OUTDOOR

MAX_OFF_PATH = 150.0     # metres; beyond this the user is treated as off campus
ON_PATH = 10.0           # metres: closer than this, the user is treated as being on that path
SEARCH_EXTRA = 20.0      # off the paths, also consider ones this much farther than the nearest


@dataclass
class Fix:
    sources: dict          # {graph node: metres from the user}
    xy: tuple              # where the user is
    level: object
    off_path: float        # metres between the user and the nearest path
    on_campus: bool
    building: str = ""     # building the GPS point falls inside, if any
    entry: dict = field(default_factory=dict)   # node -> point where the user joins the path


def _closest(p, a, b):
    segment = LineString([a, b])
    point = segment.interpolate(segment.project(Point(p)))
    return (point.x, point.y)


class LocationAgent:
    def __init__(self, campus, net):
        self.campus, self.net = campus, net

    def building_at(self, lat, lon):
        point = Point(self.campus.to_xy(lon, lat))
        for b in self.campus.buildings.values():
            if b["geom"].contains(point):
                return b["name"]
        return ""

    def _walkable(self, p, q):
        """False if walking straight from p to q would go through a building."""
        line = LineString([p, q])
        return not any(b["geom"].intersects(line) and not b["geom"].contains(Point(p))
                       for b in self.campus.buildings.values())

    def locate(self, lat, lon, level=OUTDOOR):
        p = self.campus.to_xy(lon, lat)
        hit = self.net.nearest_edge(p, level)
        if hit is None:
            return None
        gap, nearest_q, na, nb, _, _ = hit
        options = [(nearest_q, na, nb)]
        if level == OUTDOOR and gap > ON_PATH:     # let the search choose the best place to join a path
            options = []
            for a, b, _, _ in self.net.edges(level):
                q = _closest(p, self.net.xy[a], self.net.xy[b])
                if math.dist(p, q) <= gap + SEARCH_EXTRA and self._walkable(p, q):
                    options.append((q, a, b))
            options = options or [(nearest_q, na, nb)]
        sources, entry = {}, {}
        for q, a, b in options:
            for node in (a, b):
                cost = math.dist(p, q) + math.dist(q, self.net.xy[node])
                if cost < sources.get(node, math.inf):
                    sources[node], entry[node] = cost, q
        return Fix(sources, p, level, gap, gap <= MAX_OFF_PATH, self.building_at(lat, lon), entry)

    def from_place(self, place):
        node = place.nodes[0]
        return Fix({node: 0.0}, self.net.xy[node], self.net.level[node], 0.0, True, place.building)
