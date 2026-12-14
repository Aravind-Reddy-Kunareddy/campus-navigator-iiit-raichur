"""Map agent: draws the campus, the route and the user's position."""
import folium

from .models import OUTDOOR, floor_name


class MapAgent:
    def __init__(self, campus, net):
        self.campus, self.net = campus, net

    def _latlon(self, xy):
        lon, lat = self.campus.to_lonlat(*xy)
        return [lat, lon]

    def draw(self, floor=0, route=None, position=None, destination=None, gps=None):
        """floor: which indoor floor to show. Outdoor paths are always shown."""
        points = [p for line in self.campus.outdoor for p in line.coords]
        points += [p for line, _, _ in self.campus.indoor for p in line.coords]
        centre = [sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points)]
        fmap = folium.Map(location=self._latlon(centre), zoom_start=18, max_zoom=22,
                          tiles=None)
        folium.TileLayer("OpenStreetMap", max_native_zoom=19, max_zoom=22).add_to(fmap)
        for b in self.campus.buildings.values():
            for part in getattr(b["geom"], "geoms", [b["geom"]]):
                if part.geom_type == "Polygon":
                    folium.Polygon([self._latlon(c[:2]) for c in part.exterior.coords],
                                   color="#64748b", weight=1, fill=True, fill_opacity=0.25,
                                   tooltip=b["name"]).add_to(fmap)
        for line in self.campus.outdoor:
            folium.PolyLine([self._latlon(c[:2]) for c in line.coords], color="#94a3b8",
                            weight=3).add_to(fmap)
        for line, _, f in self.campus.indoor:
            if f == floor:
                folium.PolyLine([self._latlon(c[:2]) for c in line.coords], color="#a78bfa",
                                weight=2).add_to(fmap)
        for place in self.net.places:
            if place.kind == "room" and place.floor == floor:
                folium.CircleMarker(self._latlon(self.net.xy[place.nodes[0]]), radius=4,
                                    color="#7c3aed", fill=True,
                                    tooltip=place.name).add_to(fmap)
        if route:
            for i in range(1, len(route.points)):
                level = route.levels[i]
                here = level == floor or OUTDOOR in (level, route.levels[i - 1])
                folium.PolyLine([self._latlon(route.points[i - 1]), self._latlon(route.points[i])],
                                color="#2563eb" if here else "#93c5fd", weight=6,
                                dash_array=None if here else "4 8",
                                tooltip=floor_name(level)).add_to(fmap)
            if position:                        # join the user's dot to the route
                folium.PolyLine([self._latlon(position), self._latlon(route.points[0])],
                                color="#2563eb", weight=6).add_to(fmap)
            folium.CircleMarker(self._latlon(route.points[-1]), radius=9, color="#ffffff",
                                weight=3, fill=True, fill_color="#dc2626", fill_opacity=1,
                                tooltip=destination or "Destination").add_to(fmap)
            span = [self._latlon(p) for p in route.points]
            if position:
                span.append(self._latlon(position))
            fmap.fit_bounds(span, max_zoom=20)
        if position:
            folium.CircleMarker(self._latlon(position), radius=8, color="#ffffff", weight=3,
                                fill=True, fill_color="#16a34a", fill_opacity=1,
                                tooltip="You are here").add_to(fmap)
        if gps:                                 # the raw reading, before snapping to a path
            here = [gps["lat"], gps["lon"]]
            folium.Circle(here, radius=gps["accuracy"], color="#f97316", weight=1, fill=True,
                          fill_opacity=0.08).add_to(fmap)
            folium.CircleMarker(here, radius=6, color="#f97316", fill=True, fill_opacity=1,
                                tooltip="Raw GPS reading").add_to(fmap)
        return fmap.get_root().render()
