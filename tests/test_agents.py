"""Run with:  python -m pytest -q   (from the project folder)"""
from pathlib import Path

import pytest

from agents.coordinator_agent import Coordinator
from agents.data_agent import build_campus, load_file, read_layers
from agents.route_agent import find_route
from template import template_zip

SAMPLE = Path(__file__).parent.parent / "data" / "sample_campus.gpkg"


@pytest.fixture(scope="module")
def template():
    return Coordinator(build_campus(read_layers(template_zip(), "t.zip")))


def test_template_route_uses_stairs(template):
    fix = template.location.from_place(template.by_key["poi:0"])
    answer = template.navigate(template.intent.parse("take me to CS201").places, fix)
    assert answer.destination.floor == 1
    assert any(step.action == "stairs" for step in answer.steps)


def test_live_location(template):
    lon, lat = template.campus.to_lonlat(*template.net.xy[template.by_key["poi:0"].nodes[0]])
    fix = template.location.locate(lat, lon)
    assert fix.on_campus and fix.off_path < 3
    assert not template.location.locate(lat + 1, lon).on_campus


def test_unknown_room_is_not_guessed(template):
    assert template.intent.parse("go to CS999").places == []


@pytest.mark.skipif(not SAMPLE.exists(), reason="sample campus not included")
def test_every_sample_destination_is_reachable_and_astar_is_optimal():
    co = Coordinator(load_file(str(SAMPLE)))
    start = co.location.from_place(co.by_key["poi:0"]).sources
    for place in co.net.places:
        a = find_route(co.net, start, place.nodes)
        d = find_route(co.net, start, place.nodes, "dijkstra")
        assert a and d, place.label()
        assert a.length == pytest.approx(d.length, abs=0.5), place.label()


@pytest.mark.skipif(not SAMPLE.exists(), reason="sample campus not included")
@pytest.mark.parametrize("query, name", [
    ("i need to go to LH302", "LH302"),
    ("lecture hall three zero two", "LH302"),
    ("where is neha maam", "Neha Mam's Room"),
    ("harish kumar sardana", "Director's Office"),
    ("take me to the canteen", "Mess"),
])
def test_intent_on_sample(query, name):
    co = Coordinator(load_file(str(SAMPLE)))
    assert [p.name for p in co.intent.parse(query).places] == [name]


def test_route_starts_at_the_users_own_position(template):
    lon, lat = template.campus.to_lonlat(*template.net.xy[template.by_key["poi:0"].nodes[0]])
    fix = template.location.locate(lat - 0.0002, lon)          # about 22 m south of the path
    assert fix.xy == pytest.approx(template.campus.to_xy(lon, lat - 0.0002))
    answer = template.navigate(template.intent.parse("CS101").places, fix)
    plain = find_route(template.net, fix.sources, answer.destination.nodes)
    assert answer.route.length == pytest.approx(plain.length)
    assert answer.route.length > 22
