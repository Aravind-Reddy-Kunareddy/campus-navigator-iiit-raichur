"""Data agent: reads any campus dataset into a Campus object.

Accepted inputs:
  * a GeoPackage (.gpkg)
  * a .zip that contains a .gpkg
  * a .zip of GeoJSON files named after the layers (see DATA_FORMAT in README)
"""
import io
import json
import os
import sqlite3
import tempfile
import zipfile

from pyproj import CRS, Transformer
from shapely import wkb
from shapely.geometry import shape
from shapely.ops import transform          # works on every Shapely 2.x

from .models import Campus

# logical layer -> accepted names, best first
LAYER_ALIASES = {
    "buildings": ["buildings", "building_polygons"],
    "entrances": ["entrances", "entries", "doors"],
    "paths": ["paths", "outdoor_paths", "roads", "walkways"],
    "indoor_paths": ["indoor_paths", "corridors"],
    "rooms": ["all_rooms_complete", "rooms"],
    "stairs": ["vertical_transport_fixed", "vertical_transport", "stairs"],
    "floor_connections": ["floor_connections"],
    "pois": ["pois", "points_of_interest"],
}
REQUIRED = ["paths"]


def _gpkg_geometry(blob):
    """A GeoPackage geometry is a small header followed by standard WKB."""
    envelope = (blob[3] >> 1) & 7
    header = 8 + [0, 32, 48, 48, 64][envelope]
    return wkb.loads(bytes(blob[header:]))


def _read_gpkg(path):
    """Return {layer_name: (rows, crs_or_None)} for every table in the file."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    layers = {}
    for item in db.execute("select table_name, srs_id from gpkg_contents").fetchall():
        name, srs_id = item["table_name"], item["srs_id"]
        srs = db.execute("select organization, organization_coordsys_id, definition "
                         "from gpkg_spatial_ref_sys where srs_id=?", (srs_id,)).fetchone()
        crs = None
        if srs and str(srs["organization"]).upper() == "EPSG" and srs["organization_coordsys_id"] > 0:
            crs = CRS.from_epsg(srs["organization_coordsys_id"])
        geom_row = db.execute("select column_name from gpkg_geometry_columns "
                              "where table_name=?", (name,)).fetchone()
        rows = []
        quoted = '"' + name.replace('"', '""') + '"'
        for row in db.execute(f"select * from {quoted}"):
            record = dict(row)
            if geom_row:
                blob = record.pop(geom_row[0])
                record["geom"] = _gpkg_geometry(blob) if blob else None
            rows.append(record)
        layers[name] = (rows, crs)
    db.close()
    return layers


def _read_geojson_zip(archive):
    layers = {}
    for member in archive.namelist():
        stem, ext = os.path.splitext(os.path.basename(member))
        if ext.lower() not in (".geojson", ".json"):
            continue
        data = json.loads(archive.read(member).decode("utf-8-sig"))
        rows = []
        for feature in data.get("features", []):
            record = dict(feature.get("properties") or {})
            record["geom"] = shape(feature["geometry"]) if feature.get("geometry") else None
            rows.append(record)
        layers[stem] = (rows, CRS.from_epsg(4326))
    return layers


def read_layers(data: bytes, filename: str):
    """Read an uploaded file into raw layers, without interpreting them."""
    if filename.lower().endswith(".zip"):
        archive = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in archive.infolist()) > 500_000_000:
            raise ValueError("The zip is too large (over 500 MB unpacked).")
        gpkg = [n for n in archive.namelist() if n.lower().endswith(".gpkg")]
        if gpkg:
            return read_layers(archive.read(gpkg[0]), gpkg[0])
        nested = [n for n in archive.namelist() if n.lower().endswith(".zip")]
        layers = _read_geojson_zip(archive)
        if not layers and nested:
            return read_layers(archive.read(nested[0]), nested[0])
        return layers
    if filename.lower().endswith(".gpkg"):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "campus.gpkg")
            with open(path, "wb") as handle:
                handle.write(data)
            return _read_gpkg(path)
    raise ValueError("Upload a .gpkg file or a .zip of GeoJSON layers.")


def detect_mapping(layers):
    """Guess which uploaded layer plays which role."""
    lower = {name.lower(): name for name in layers}
    mapping = {}
    for role, names in LAYER_ALIASES.items():
        mapping[role] = next((lower[n] for n in names if n in lower and layers[lower[n]][0]), None)
    return mapping


def _pick(record, *names, default=""):
    lowered = {k.lower(): v for k, v in record.items()}
    for name in names:
        value = lowered.get(name)
        if value is not None and str(value).strip() != "":
            return value.strip() if isinstance(value, str) else value
    return default


def _floor(record):
    value = _pick(record, "floor_number", "floor", "level", "floor_numebr", default=0)
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _lines(geom):
    parts = getattr(geom, "geoms", [geom])
    return [p for p in parts if p.geom_type == "LineString" and p.length > 0]


def build_campus(layers, mapping=None):
    """Turn raw layers into a Campus with coordinates in metres."""
    mapping = mapping or detect_mapping(layers)
    missing = [role for role in REQUIRED if not mapping.get(role)]
    if missing:
        raise ValueError(f"Missing required layer(s): {', '.join(missing)}")

    rows, source = layers[mapping["paths"]]
    source = source or CRS.from_epsg(4326)
    sample = next(r["geom"] for r in rows if r.get("geom") is not None)
    to_wgs = Transformer.from_crs(source, 4326, always_xy=True)
    lon, lat = to_wgs.transform(*sample.representative_point().coords[0])
    if not (-180 <= lon <= 180 and -84 <= lat <= 84):
        raise ValueError("Coordinates do not look valid. Check the file's coordinate system.")
    # work in the UTM zone of the campus so that distances are true metres
    metric = CRS.from_epsg((32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1)
    forward = Transformer.from_crs(4326, metric, always_xy=True)
    backward = Transformer.from_crs(metric, 4326, always_xy=True)
    campus = Campus(to_xy=forward.transform, to_lonlat=backward.transform)

    def records(role):
        name = mapping.get(role)
        if not name:
            return []
        rows, crs = layers[name]
        convert = None
        if crs is not None and crs != metric:
            convert = Transformer.from_crs(crs, metric, always_xy=True).transform
        out = []
        for row in rows:
            row = dict(row)
            if convert and row.get("geom") is not None:
                row["geom"] = transform(convert, row["geom"])
            out.append(row)
        return out

    def usable(role):
        return [r for r in records(role) if r.get("geom") is not None and not r["geom"].is_empty]

    for i, r in enumerate(usable("buildings")):
        bid = str(_pick(r, "building_id", "id", "fid", default=i))
        name = str(_pick(r, "building_name", "name", default=f"Building {bid}")).replace("_", " ")
        campus.buildings[bid] = {"name": name.title() if name.islower() else name, "geom": r["geom"]}
    for r in usable("paths"):
        campus.outdoor += _lines(r["geom"])
    for r in usable("indoor_paths"):
        bid = str(_pick(r, "building_id"))
        campus.indoor += [(line, bid, _floor(r)) for line in _lines(r["geom"])]
    for i, r in enumerate(usable("entrances")):
        campus.entrances.append({
            "id": str(_pick(r, "entrance_id", "id", default=i)),
            "name": str(_pick(r, "entrance_name", "name", default="Entrance")),
            "building": str(_pick(r, "building_id")),
            "pt": r["geom"].representative_point()})
    for i, r in enumerate(usable("rooms")):
        campus.rooms.append({
            "id": str(_pick(r, "room_id", "id", default=i)),
            "name": str(_pick(r, "room_name", "name", default=f"Room {i}")),
            "type": str(_pick(r, "room_type", "type")),
            "desc": str(_pick(r, "description", "occupant")),
            "building": str(_pick(r, "building_id")),
            "floor": _floor(r), "pt": r["geom"].representative_point()})
    for i, r in enumerate(usable("stairs")):
        campus.stairs.append({
            "id": str(_pick(r, "facility_id", "id", default=i)),
            "building": str(_pick(r, "building_id")),
            "floor": _floor(r), "pt": r["geom"].representative_point()})
    for r in records("floor_connections"):
        a, b = _pick(r, "facility_id", "from_facility_id"), _pick(r, "to_facility_id")
        if a and b:
            campus.links.append((str(a), str(b)))
    for r in usable("pois"):
        campus.pois.append({
            "name": str(_pick(r, "poi_name", "name", default="Point of interest")),
            "category": str(_pick(r, "category")),
            "desc": str(_pick(r, "description")),
            "pt": r["geom"].representative_point()})
    if not campus.outdoor:
        raise ValueError("The outdoor path layer has no line features.")
    return campus


def load_file(path, mapping=None):
    with open(path, "rb") as handle:
        return build_campus(read_layers(handle.read(), path), mapping)
