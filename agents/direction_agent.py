"""Direction agent: turns a route into "walk 25 metres, then turn right"."""
import math

from shapely.geometry import LineString

from .models import OUTDOOR, Step, floor_name

COMPASS = ["north", "north-east", "east", "south-east", "south", "south-west", "west",
           "north-west"]


def metres(d):
    d = d if d < 10 else 5 * round(d / 5)
    d = max(1, int(round(d)))
    return f"{d} metre" if d == 1 else f"{d} metres"


def _bearing(a, b):
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def _turn(before, after):
    return (after - before + 180) % 360 - 180      # positive = clockwise = right


def _turn_words(angle):
    side = "right" if angle > 0 else "left"
    size = abs(angle)
    if size < 30:
        return None, ""
    if size > 160:
        return "back", "turn around"
    if size < 60:
        return side, f"bear {side}"
    return side, f"turn {side}" if size <= 135 else f"take a sharp {side}"


def _legs(points, tolerance):
    """Straighten survey wiggles so that only real turns remain."""
    if len(points) < 2:
        return []
    pts = list(LineString(points).simplify(tolerance).coords)
    while len(pts) > 2:
        lengths = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
        i = min(range(len(lengths)), key=lengths.__getitem__)
        if lengths[i] >= 2.5:
            break
        del pts[i + 1 if i + 1 < len(pts) - 1 else i]
    return [(math.dist(a, b), _bearing(a, b)) for a, b in zip(pts, pts[1:]) if a != b]


class DirectionAgent:
    def __init__(self, campus, net):
        self.campus, self.net = campus, net

    def _building_near(self, xy):
        from shapely.geometry import Point
        if not self.campus.buildings:
            return "the building"
        b = min(self.campus.buildings.values(), key=lambda b: b["geom"].distance(Point(xy)))
        return b["name"]

    def _sections(self, route, start_xy):
        """Split the route into walking sections and staircases."""
        points, levels, kinds = list(route.points), list(route.levels), list(route.kinds)
        if start_xy and math.dist(start_xy, points[0]) > 0.5:
            points.insert(0, start_xy)
            levels.insert(0, levels[0])
            kinds.insert(1, "corridor")
        sections = []
        for i in range(1, len(points)):
            if kinds[i] == "stairs":
                mode = "stairs"
            elif levels[i] == OUTDOOR or levels[i - 1] == OUTDOOR:
                mode = "outdoor"
            else:
                mode = "indoor"
            if sections and sections[-1]["mode"] == mode:
                sections[-1]["points"].append(points[i])
                sections[-1]["end"] = levels[i]
            else:
                sections.append({"mode": mode, "points": [points[i - 1], points[i]],
                                 "start": levels[i - 1], "end": levels[i]})
        return sections

    def steps(self, route, destination, start_xy=None):
        sections = self._sections(route, start_xy)
        steps, walked, heading, first = [], 0.0, None, True

        def add(action, phrase):
            nonlocal walked, first
            lead = ""
            if first and heading is not None:
                lead = f"Head {COMPASS[int((start_heading + 22.5) // 45) % 8]}. "
            if walked >= 1:
                text = f"{lead}Walk {metres(walked)}, then {phrase}."
            else:
                text = f"{lead}{phrase[0].upper()}{phrase[1:]}."
            steps.append(Step(text, action, walked))
            walked, first = 0.0, False

        start_heading = 0
        for n, section in enumerate(sections):
            if section["mode"] == "stairs":
                way = "up" if section["end"] > section["start"] else "down"
                add("stairs", f"take the stairs {way} to the {floor_name(section['end'])}")
                heading = None          # facing direction is unknown after stairs
                continue
            previous = sections[n - 1]["mode"] if n else None
            if previous == "indoor" and section["mode"] == "outdoor":
                add("exit", f"exit {self._building_near(section['points'][0])}")
            elif previous == "outdoor" and section["mode"] == "indoor":
                add("enter", f"enter {self._building_near(section['points'][0])}")
            legs = _legs(section["points"], 1.5 if section["mode"] == "indoor" else 3.0)
            for i, (length, bearing) in enumerate(legs):
                if heading is None and first:
                    start_heading = bearing
                if heading is not None:
                    action, words = _turn_words(_turn(heading, bearing))
                    last = n == len(sections) - 1 and i == len(legs) - 1
                    if action and last and length < 8 and action in ("left", "right"):
                        lead = f"Walk {metres(walked)}. " if walked >= 1 else ""
                        steps.append(Step(f"{lead}{destination} is {metres(length)} to your {action}.",
                                          "arrive", walked))
                        return steps
                    if action:
                        add(action, words)
                heading = bearing
                walked += length
        lead = ""
        if first and heading is not None:
            lead = f"Head {COMPASS[int((start_heading + 22.5) // 45) % 8]}. "
        end = f"Walk {metres(walked)} and you will reach {destination}." if walked >= 1 \
            else f"You have arrived at {destination}."
        steps.append(Step(lead + end, "arrive", walked))
        return steps
