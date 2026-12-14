"""Builds a small example dataset that other colleges can copy and edit."""
import io
import json
import zipfile

LAT, LON = 12.97000, 77.59000


def _at(x, y):
    """Metres east/north of the template origin -> [lon, lat]."""
    return [round(LON + x / 108470, 7), round(LAT + y / 110600, 7)]


def _feature(kind, coords, **properties):
    return {"type": "Feature", "properties": properties,
            "geometry": {"type": kind, "coordinates": coords}}


def layers():
    box = [[_at(0, 20), _at(40, 20), _at(40, 50), _at(0, 50), _at(0, 20)]]
    rooms = [("R1", "Library", "Library", "Central library", 0, (5, 40)),
             ("R2", "CS101", "Lecture Hall", "Lecture hall 101", 0, (35, 40)),
             ("R3", "CS201", "Lecture Hall", "Lecture hall 201", 1, (35, 40))]
    return {
        "buildings": [_feature("Polygon", box, building_id="01", building_name="Main Block")],
        "entrances": [_feature("Point", _at(20, 20), entrance_id="E1",
                               entrance_name="Main Block Entrance", building_id="01")],
        "paths": [_feature("LineString", [_at(-30, 0), _at(20, 0)]),
                  _feature("LineString", [_at(20, 0), _at(20, 19)])],
        "indoor_paths": [_feature("LineString", line, building_id="01", floor_number=f)
                         for f in (0, 1) for line in
                         ([_at(20, 21), _at(20, 35)], [_at(5, 35), _at(35, 35)])],
        "rooms": [_feature("Point", _at(*xy), room_id=i, room_name=n, room_type=t,
                           description=d, building_id="01", floor_number=f)
                  for i, n, t, d, f, xy in rooms],
        "stairs": [_feature("Point", _at(10, 37), facility_id=f"S{f}", building_id="01",
                            floor_number=f) for f in (0, 1)],
        "floor_connections": [{"type": "Feature", "geometry": None,
                               "properties": {"facility_id": "S0", "to_facility_id": "S1"}}],
        "pois": [_feature("Point", _at(-30, 1), poi_name="Main Gate", category="Gate")],
    }


def template_zip():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, features in layers().items():
            archive.writestr(f"{name}.geojson", json.dumps(
                {"type": "FeatureCollection", "features": features}, indent=1))
    return buffer.getvalue()
