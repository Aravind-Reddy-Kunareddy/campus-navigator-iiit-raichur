# Campus Navigator (multi-agent, no API keys)

## Run it
    pip install -r requirements.txt
    streamlit run app.py
Open the address it prints (http://localhost:8501) in Chrome or Edge.

Try it without being on campus: choose **Choose a starting point**, then type
`I need to go to LH302`.

**On a phone:** browsers only share location over HTTPS (or on localhost), so put the project on
a host that gives HTTPS, such as Streamlit Community Cloud, before using live GPS on a phone.
The sample data holds staff names, so get permission before publishing it.

## The website version (full-screen map)
    python web.py
Then open http://localhost:8000. It uses the same agents, needs nothing extra installed, and lets
you tap the map to set your exact position. `web.py` is the server and `web/index.html` the page.

## The agents
| File | Job |
|---|---|
| `agents/coordinator_agent.py` | Runs the others in order |
| `agents/data_agent.py` | Reads any campus file |
| `agents/graph_agent.py` | Builds the walking network and repairs gaps |
| `agents/location_agent.py` | Places the live GPS position on the network |
| `agents/intent_agent.py` | Works out which room or place you asked for |
| `agents/route_agent.py` | A* and Dijkstra shortest path |
| `agents/direction_agent.py` | "Walk 25 metres, then turn right" |
| `agents/voice_agent.py` | Decides what to speak and when |
| `agents/map_agent.py` | Draws the map |
| `components/live_agent/` | Browser side: GPS, speech output, microphone |

These are rule-based and search-based agents, not large language models, which is why no API key
is needed. The map background (OpenStreetMap) and voice input need internet. Voice input uses the
browser's own speech service, which may process the audio online.

## Data format for another college
Upload a `.gpkg`, or a `.zip` of GeoJSON files (use **Download data template** in the app).
GeoJSON must be in latitude/longitude. Only `paths` is mandatory.

| Layer | Geometry | Columns |
|---|---|---|
| `paths` | line | - |
| `buildings` | polygon | `building_id`, `building_name` |
| `entrances` | point | `entrance_id`, `entrance_name`, `building_id` |
| `indoor_paths` | line | `building_id`, `floor_number` (0 = ground) |
| `rooms` | point or polygon | `room_id`, `room_name`, `room_type`, `description`, `building_id`, `floor_number` |
| `stairs` | point | `facility_id`, `building_id`, `floor_number` |
| `floor_connections` | none | `facility_id`, `to_facility_id` |
| `pois` | point | `poi_name`, `category`, `description` |

Layers with other names can be picked under **Layer mapping** in the sidebar.

## Limits
- GPS is often 5-30 m off, especially indoors, and cannot detect floors.
- Some walkways are assumed where the data had gaps. See **Data check** in the app and verify
  them on the ground.
- The app recomputes the route from your new position each time you move more than 3 m.
