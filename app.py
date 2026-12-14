"""Campus Navigator - run with:  streamlit run app.py"""
from html import escape
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from agents.coordinator_agent import Coordinator
from agents.data_agent import LAYER_ALIASES, build_campus, detect_mapping, read_layers
from agents.models import OUTDOOR, floor_name
from agents.route_agent import find_route
from template import template_zip

HERE = Path(__file__).parent
SAMPLE = HERE / "data" / "sample_campus.gpkg"

st.set_page_config(page_title="Campus Navigator", page_icon="🧭", layout="wide")
live_agent = components.declare_component("live_agent", path=str(HERE / "components" / "live_agent"))

STYLE = """
<style>
.block-container {padding-top: 4rem; max-width: 1300px;}
.hero {background: linear-gradient(120deg, #4f46e5, #7c3aed 55%, #db2777); color: #fff;
       border-radius: 20px; padding: 26px 32px; margin-bottom: 14px;
       box-shadow: 0 10px 30px rgba(99, 102, 241, .35);}
.hero h1 {color: #fff; margin: 0; padding: 0; font-size: 2.2rem;}
.hero p {margin: 4px 0 14px; opacity: .92;}
.pill {display: inline-block; background: rgba(255, 255, 255, .18); border-radius: 999px;
       padding: 4px 14px; margin: 0 8px 4px 0; font-size: .85rem;}
.dest {border: 1px solid rgba(128, 128, 160, .3); border-radius: 16px; padding: 16px 18px;
       background: rgba(124, 58, 237, .09); margin-bottom: 10px;}
.dest .name {font-size: 1.5rem; font-weight: 700;}
.dest .where {opacity: .7; margin-bottom: 10px;}
.stats {display: flex; gap: 28px;}
.stats b {font-size: 1.6rem; display: block; line-height: 1.2;}
.stats span {opacity: .65; font-size: .8rem;}
.next {display: flex; gap: 16px; align-items: center; border-radius: 16px; padding: 16px 18px;
       color: #fff; background: linear-gradient(120deg, #059669, #0d9488); margin-bottom: 14px;}
.next .arrow {font-size: 2.6rem; line-height: 1;}
.next small {opacity: .85; text-transform: uppercase; letter-spacing: .08em;}
.next div.text {font-size: 1.15rem; font-weight: 600;}
.step {display: flex; gap: 12px; align-items: flex-start; padding: 10px 12px; margin-bottom: 6px;
       border-radius: 12px; border: 1px solid rgba(128, 128, 160, .22);}
.step .icon {flex: 0 0 34px; height: 34px; border-radius: 50%; display: flex;
             align-items: center; justify-content: center; font-size: 1.1rem;
             background: rgba(124, 58, 237, .18);}
.step .words {padding-top: 5px;}
.empty {text-align: center; opacity: .65; padding: 22px; border-radius: 16px;
        border: 2px dashed rgba(128, 128, 160, .35);}
div.stButton > button, div.stFormSubmitButton > button, div.stDownloadButton > button
    {border-radius: 999px;}
iframe {border-radius: 16px;}
</style>
"""
ICONS = {"left": "⬅️", "right": "➡️", "back": "↩️", "stairs": "🪜", "enter": "🚪",
         "exit": "🚶", "arrive": "🏁"}
QUICK = [("🚻 Washroom", "nearest washroom"), ("💧 Water", "nearest water point"),
         ("📚 Library", "library"), ("🍽️ Canteen", "canteen")]
st.markdown(STYLE, unsafe_allow_html=True)



@st.cache_data(show_spinner="Reading campus data…")
def load_layers(data, filename):
    return read_layers(data, filename)


@st.cache_resource(show_spinner="Building the campus network…")
def load_coordinator(data, filename, mapping, max_gap):
    campus = build_campus(load_layers(data, filename), dict(mapping))
    return Coordinator(campus, max_outdoor_gap=max_gap)


# ---------------- data ----------------
with st.sidebar:
    st.header("🗂️ Campus data")
    upload = st.file_uploader("Use your own college's data", type=["gpkg", "zip"])
    st.download_button("Download data template", template_zip(), "campus_template.zip")
    if upload:
        data, filename = upload.getvalue(), upload.name
    elif SAMPLE.exists():
        data, filename = SAMPLE.read_bytes(), SAMPLE.name
        st.caption("Showing the sample campus.")
    else:
        data, filename = template_zip(), "template.zip"

try:
    layers = load_layers(data, filename)
    mapping = detect_mapping(layers)
    with st.sidebar:
        with st.expander("Layer mapping and gap repair"):
            options = [None] + sorted(layers)
            for role in LAYER_ALIASES:
                mapping[role] = st.selectbox(role, options, index=options.index(mapping[role]),
                                             key=f"{filename}:{role}",
                                             format_func=lambda v: v or "(none)")
            max_gap = st.slider("Largest outdoor gap to repair (m)", 0, 100, 40)
    co = load_coordinator(data, filename, tuple(sorted(mapping.items())), max_gap)
except Exception as error:  # bad uploads should explain themselves, not crash
    st.error(f"Could not load this campus data: {error}")
    st.stop()

# forget the old destination when the dataset changes
if st.session_state.get("dataset") != (filename, len(data)):
    st.session_state.update(dataset=(filename, len(data)), candidates=[], start=None, pick=[])

# ---------------- page ----------------
rooms = sum(p.kind == "room" for p in co.net.places)
st.markdown(f"""<div class="hero"><h1>🧭 Campus Navigator</h1>
<p>Say or type where you want to go, and follow the directions.</p>
<span class="pill">🏢 {len(co.campus.buildings)} buildings</span>
<span class="pill">🚪 {rooms} rooms</span>
<span class="pill">📍 {len(co.net.places)} destinations</span></div>""", unsafe_allow_html=True)

speech_slot = st.session_state.get("speech")
live = live_agent(speech=speech_slot, key="live", default={}) or {}

floors = sorted({f for _, _, f in co.campus.indoor} | {p.floor for p in co.net.places
                                                        if p.floor is not None}) or [0]
left, right = st.columns([2, 3], gap="large")


def ask(text):
    """Send a request to the intent agent and remember what it found."""
    intent = co.intent.parse(text)
    keys = [p.key for p in intent.places]
    st.session_state.update(
        candidates=keys if intent.nearest else [], pick=[] if intent.nearest else keys,
        start=intent.origin[0].key if intent.origin else None)
    if intent.message:
        st.warning(intent.message)


with left:
    with st.container(border=True):
        mode = st.radio("📍 My location", ["Live GPS", "Choose a starting point"], horizontal=True)
        if mode == "Live GPS":
            here = st.selectbox("I am currently", [OUTDOOR] + floors,
                                format_func=lambda v: "Outdoors" if v == OUTDOOR
                                else f"Indoors, {floor_name(v)}",
                                help="GPS cannot detect floors, so tell the app when you are indoors.")
        else:
            keys = list(co.by_key)
            default = next((i for i, k in enumerate(keys) if k.startswith("poi:")), 0)
            start_key = st.selectbox("Start from", keys, index=default,
                                     format_func=lambda k: co.by_key[k].label())

    with st.form("ask"):
        query = st.text_input("🔎 Where do you want to go?", placeholder="I need to go to LH302")
        asked = st.form_submit_button("Navigate ➜", type="primary", use_container_width=True)

    # one-tap shortcuts, shown only if this campus has such a place
    quick = [(label, text) for label, text in QUICK if co.intent.match(text)[0]]
    if quick:
        grid = st.columns(2) + st.columns(2)      # two per row, so labels fit
        for column, (label, text) in zip(grid, quick):
            if column.button(label, use_container_width=True):
                query, asked = text, True

    spoken = live.get("transcript")
    if spoken and spoken["at"] != st.session_state.get("heard_at"):
        st.session_state.heard_at = spoken["at"]
        query, asked = spoken["text"], True

    if asked and query.strip():
        ask(query)

    if st.session_state.pick:
        st.info("Which one do you mean?")
        for key in st.session_state.pick[:8]:
            if st.button(co.by_key[key].label(), key=f"pick-{key}", use_container_width=True):
                st.session_state.update(candidates=[key], pick=[])
                st.rerun()

# ---------------- location and route ----------------
fix = None
if st.session_state.start:                       # "from X to Y" overrides location
    fix = co.location.from_place(co.by_key[st.session_state.start])
elif mode == "Choose a starting point":
    fix = co.location.from_place(co.by_key[start_key])
elif live.get("position"):
    position = live["position"]
    fix = co.location.locate(position["lat"], position["lon"], here)

answer = None
if st.session_state.candidates:
    answer = co.navigate([co.by_key[k] for k in st.session_state.candidates], fix)

speech = answer.speech if answer else None
if speech != st.session_state.get("speech"):
    st.session_state.speech = speech
    st.rerun()                                   # hand the new sentence to the voice agent

with left:
    if mode == "Live GPS" and live.get("position"):
        inside = fix.building if fix else ""
        if inside and here == OUTDOOR:
            st.caption(f"GPS places you in {inside}. If you are inside, select your floor above.")
        if live["position"]["accuracy"] > 25:
            st.caption("⚠️ GPS accuracy is low, so your position may be off.")
    if answer and answer.message:
        st.warning(answer.message)
    elif answer and answer.route:
        place = answer.destination
        where = f"{place.building}, {floor_name(place.floor)}" if place.kind == "room" else ""
        st.markdown(f"""<div class="dest"><div class="name">🎯 {escape(place.name)}</div>
<div class="where">{escape(where)}</div><div class="stats">
<div><b>{answer.route.length:.0f} m</b><span>distance</span></div>
<div><b>{max(1, round(answer.route.length / 75))} min</b><span>walking</span></div>
<div><b>{len(answer.steps)}</b><span>steps</span></div></div></div>""", unsafe_allow_html=True)
        first = answer.steps[0]
        st.markdown(f"""<div class="next"><div class="arrow">{ICONS.get(first.action, "⬆️")}</div>
<div><small>Next</small><div class="text">{escape(first.text)}</div></div></div>""",
                    unsafe_allow_html=True)
        st.markdown("".join(
            f'<div class="step"><div class="icon">{ICONS.get(step.action, "⬆️")}</div>'
            f'<div class="words">{escape(step.text)}</div></div>'
            for step in answer.steps), unsafe_allow_html=True)
    elif not st.session_state.pick:
        st.markdown('<div class="empty">🗺️<br>Your directions will appear here.</div>',
                    unsafe_allow_html=True)

with right:
    default_floor = 0
    if answer and answer.destination and answer.destination.floor is not None:
        default_floor = answer.destination.floor
    floor = st.radio("Indoor floor on map", floors, horizontal=True,
                     index=floors.index(default_floor) if default_floor in floors else 0,
                     format_func=lambda f: floor_name(f).replace(" floor", "").title())
    html = co.map.draw(floor, answer.route if answer else None, fix.xy if fix else None,
                       answer.destination.name if answer and answer.destination else None,
                       gps=live.get("position") if mode == "Live GPS" else None)
    if hasattr(st, "iframe"):               # newer Streamlit versions
        st.iframe(html, height=560)
    else:
        components.html(html, height=560)
    st.caption("Solid blue: route outdoors or on this floor. Dashed: route on another floor.")

# ---------------- extras ----------------
if answer and answer.route:
    with st.expander("Compare search algorithms"):
        goals = [n for k in st.session_state.candidates for n in co.by_key[k].nodes]
        results = [find_route(co.net, fix.sources, goals, a) for a in ("astar", "dijkstra")]
        st.table([{"Algorithm": name, "Distance (m)": f"{r.length:.1f}", "Nodes explored": r.expanded}
                  for name, r in zip(("A*", "Dijkstra"), results)])

with st.expander(f"Data check: {len(co.net.places)} destinations, {len(co.net.notes)} notes"):
    st.caption("Links the app had to assume. Check these on the ground and fix them in your data.")
    for note in co.net.notes:
        st.write("- " + note)
