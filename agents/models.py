"""Shared data structures passed between the agents."""
from dataclasses import dataclass, field

OUTDOOR = "out"
FLOOR_NAMES = ["ground", "first", "second", "third", "fourth", "fifth", "sixth",
               "seventh", "eighth", "ninth", "tenth"]


def floor_name(level):
    if level == OUTDOOR:
        return "outdoors"
    if 0 <= level < len(FLOOR_NAMES):
        return f"{FLOOR_NAMES[level]} floor"
    return f"floor {level}"


@dataclass
class Campus:
    """One campus, with every coordinate in metres."""
    buildings: dict = field(default_factory=dict)   # id -> {name, geom}
    entrances: list = field(default_factory=list)   # {id, name, building, pt}
    outdoor: list = field(default_factory=list)     # LineString
    indoor: list = field(default_factory=list)      # (LineString, building, floor)
    rooms: list = field(default_factory=list)       # {id, name, type, desc, building, floor, pt}
    stairs: list = field(default_factory=list)      # {id, building, floor, pt}
    links: list = field(default_factory=list)       # (stair_id, stair_id)
    pois: list = field(default_factory=list)        # {name, category, desc, pt}
    to_xy: object = None                            # (lon, lat) -> (x, y)
    to_lonlat: object = None                        # (x, y) -> (lon, lat)
    warnings: list = field(default_factory=list)


@dataclass
class Place:
    """Anything a user can ask to go to."""
    key: str
    name: str
    kind: str                 # room | building | entrance | poi
    nodes: list               # graph node ids that count as arriving
    building: str = ""
    floor: object = None
    category: str = ""
    desc: str = ""

    def label(self):
        where = ""
        if self.kind == "room":
            where = f" ({self.building}, {floor_name(self.floor)})"
        return f"{self.name}{where}"


@dataclass
class Intent:
    places: list              # candidate destination Places
    origin: list              # candidate origin Places (empty = use live location)
    nearest: bool = False     # any one of the candidates will do
    message: str = ""


@dataclass
class Step:
    text: str                 # full instruction
    action: str               # start | left | right | stairs | enter | exit | arrive ...
    distance: float = 0.0     # metres walked before this action
