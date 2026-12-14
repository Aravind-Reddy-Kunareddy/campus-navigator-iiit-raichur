"""Coordinator agent: runs the other agents in order and returns one answer."""
from dataclasses import dataclass, field

from .direction_agent import DirectionAgent
from .graph_agent import build_network
from .intent_agent import IntentAgent
from .location_agent import LocationAgent
from .map_agent import MapAgent
from .route_agent import find_route
from .voice_agent import VoiceAgent


@dataclass
class Answer:
    message: str = ""
    destination: object = None
    route: object = None
    steps: list = field(default_factory=list)
    speech: dict = None


class Coordinator:
    def __init__(self, campus, max_outdoor_gap=40.0):
        self.campus = campus
        self.net = build_network(campus, max_outdoor_gap=max_outdoor_gap)
        self.intent = IntentAgent(self.net.places)
        self.location = LocationAgent(campus, self.net)
        self.directions = DirectionAgent(campus, self.net)
        self.voice = VoiceAgent()
        self.map = MapAgent(campus, self.net)
        self.by_key = {p.key: p for p in self.net.places}

    def navigate(self, candidates, fix):
        """Route from a location fix to the closest of the candidate places."""
        if fix is None:
            return Answer("Share your location or choose a starting point.")
        if not fix.on_campus:
            return Answer(f"You seem to be {fix.off_path:.0f} m from the campus paths. "
                          "Choose a starting point manually.")
        goals = {node: place for place in candidates for node in place.nodes}
        route = find_route(self.net, fix.sources, goals)
        if route is None:
            return Answer("There is no connected path to that place from here. "
                          "See 'Data check' below.")
        place = goals[route.goal]
        start = self.net._index.get((round(route.points[0][0], 1), round(route.points[0][1], 1),
                                     route.levels[0]))
        if start in fix.entry:      # walk from the user to the path, then along it
            route.points.insert(0, fix.entry[start])
            route.levels.insert(0, fix.level)
            route.kinds.insert(1, "outdoor" if fix.level == "out" else "corridor")
        steps = self.directions.steps(route, place.name, fix.xy)
        return Answer("", place, route, steps,
                      self.voice.announce(steps, route.length, place.name))
