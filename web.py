"""Campus Navigator as a full website.  Run:  python web.py

Uses only Python's built-in web server, plus the same agents as the Streamlit app.
"""
import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from agents.coordinator_agent import Coordinator
from agents.data_agent import build_campus, load_file, read_layers
from agents.models import OUTDOOR, floor_name

HERE = Path(__file__).parent
PORT = 8000
MAX_UPLOAD = 100_000_000
QUICK = [("🚻 Washroom", "nearest washroom"), ("💧 Water", "nearest water point"),
         ("📚 Library", "library"), ("🍽️ Canteen", "canteen")]

state = {"co": Coordinator(load_file(str(HERE / "data" / "sample_campus.gpkg")))}
lock = threading.Lock()


def latlon(co, xy):
    lon, lat = co.campus.to_lonlat(xy[0], xy[1])
    return [round(lat, 7), round(lon, 7)]


def campus_data(co):
    """Everything the page needs to draw the map."""
    buildings = []
    for b in co.campus.buildings.values():
        for part in getattr(b["geom"], "geoms", [b["geom"]]):
            if part.geom_type == "Polygon":
                buildings.append({"name": b["name"],
                                  "shape": [latlon(co, c) for c in part.exterior.coords]})
    places = [{"key": p.key, "label": p.label(), "name": p.name, "kind": p.kind,
               "floor": p.floor, "at": latlon(co, co.net.xy[p.nodes[0]])} for p in co.net.places]
    floors = sorted({f for _, _, f in co.campus.indoor} |
                    {p.floor for p in co.net.places if p.floor is not None})
    return {"buildings": buildings,
            "outdoor": [[latlon(co, c) for c in line.coords] for line in co.campus.outdoor],
            "indoor": [{"floor": f, "line": [latlon(co, c) for c in line.coords]}
                       for line, _, f in co.campus.indoor],
            "places": places,
            "floors": [{"value": f, "name": floor_name(f).replace(" floor", "").title()}
                       for f in floors],
            "quick": [{"label": a, "query": q} for a, q in QUICK if co.intent.match(q)[0]]}


def navigate(co, ask):
    keys, origin, note = ask.get("keys") or [], ask.get("origin"), ""
    if ask.get("query"):
        intent = co.intent.parse(ask["query"])
        note = intent.message
        keys = [p.key for p in intent.places]
        origin = intent.origin[0].key if intent.origin else None
        if keys and not intent.nearest:
            return {"choices": [{"key": p.key, "label": p.label()} for p in intent.places[:8]]}
    candidates = [co.by_key[k] for k in keys if k in co.by_key]
    if not candidates:
        return {"message": note or "Tell me where you want to go."}

    position, start_name = ask.get("position"), None
    if origin in co.by_key:
        fix = co.location.from_place(co.by_key[origin])
        start_name = co.by_key[origin].label()
    elif position:
        level = ask.get("level", OUTDOOR)
        fix = co.location.locate(float(position["lat"]), float(position["lon"]), level)
    else:                                   # no location yet: start at the main gate
        start = next((p for p in co.net.places if p.kind == "poi"), None) or co.net.places[0]
        fix = co.location.from_place(start)
        start_name = start.label()

    answer = co.navigate(candidates, fix)
    if not answer.route:
        return {"message": answer.message, "keys": keys, "origin": origin}
    route, place = answer.route, answer.destination
    points = [latlon(co, fix.xy)] + [latlon(co, p) for p in route.points]
    levels = [fix.level] + list(route.levels)
    where = f"{place.building}, {floor_name(place.floor)}" if place.kind == "room" else ""
    return {"keys": keys, "origin": origin, "note": note, "start": start_name,
            "destination": {"name": place.name, "where": where, "floor": place.floor},
            "length": round(route.length),
            "minutes": max(1, round(route.length / 75)),
            "path": [{"at": p, "level": l} for p, l in zip(points, levels)],
            "steps": [{"text": s.text, "action": s.action} for s in answer.steps],
            "speech": answer.speech}


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, kind="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            self.reply((HERE / "web" / "index.html").read_bytes(), "text/html")
        elif path == "/api/campus":
            self.reply(campus_data(state["co"]))
        else:
            self.reply({"message": "Not found"}, status=404)

    def do_POST(self):
        url = urlparse(self.path)
        # other websites cannot add this header without permission, so they cannot post here
        if self.headers.get("X-Campus") != "1":
            return self.reply({"message": "Not allowed"}, status=403)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if size > MAX_UPLOAD:
                return self.reply({"message": "That file is too large."}, status=413)
            body = self.rfile.read(size)
            if url.path == "/api/navigate":
                with lock:
                    self.reply(navigate(state["co"], json.loads(body)))
            elif url.path == "/api/upload":
                name = parse_qs(url.query).get("name", ["campus.zip"])[0]
                fresh = Coordinator(build_campus(read_layers(body, name)))
                with lock:
                    state["co"] = fresh
                self.reply({"message": "Loaded"})
            else:
                self.reply({"message": "Not found"}, status=404)
        except Exception as error:          # show the reason instead of dropping the request
            self.reply({"message": f"Something went wrong: {error}"}, status=400)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Campus Navigator is running at http://localhost:{PORT}   (Ctrl+C to stop)")
    threading.Timer(1, webbrowser.open, [f"http://localhost:{PORT}"]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
