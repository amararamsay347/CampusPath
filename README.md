# CampusPath
Walking directions between buildings on the FIU MMC campus (FastAPI + OSMnx + Leaflet).

## Requirements
- Python 3.12
- Packages in `requirements.txt`: fastapi, uvicorn, osmnx, scikit-learn, httpx
- Internet connection (the map tiles load from the web; `download_campus.py` also needs it)
- Run all commands from the project root (the folder containing `backend`, `frontend` and `data`)

## Run
    python -m venv .venv && .venv\Scripts\activate
    pip install -r requirements.txt
    python scripts/download_campus.py   # once; creates data/campus.graphml
    uvicorn backend.main:app --reload
Open http://127.0.0.1:8000 (website) or http://127.0.0.1:8000/docs (API docs).
Keep the terminal open while using the site; closing it stops the server.

## Troubleshooting
- **`No module named 'backend'`**: you are in the wrong folder. `cd` into the project root, or run `python -m uvicorn backend.main:app --reload`.
- **`uvicorn` not recognized / missing module**: activate the venv and run `pip install -r requirements.txt`.
- **Activation blocked in PowerShell**: run `Set-ExecutionPolicy -Scope Process Bypass`, then activate again.
- **Port 8000 in use**: add `--port 8001` and open that port instead.
- **Blank map**: check your internet connection (tiles load online).

## Multi-stop trips
Pick **From** and **To**, then click **+ Add stop** for each errand in between (e.g. PG3 → MANGO → Green Library). Stops are visited in the order listed, and the map shows the start (green A), numbered colored stops, and the end (red B), plus the time for each leg.
- **Reorder:** use the ↑ / ↓ buttons on a stop, or drag it by the ⠿ handle. × removes a stop. Swap reverses the whole trip.
- **Optimize stop order:** tick the checkbox to keep From and To fixed and reorder the stops in between for the shortest total walk (exact, using real walking distances and your cut-through-buildings setting). The best order is written back into your stop list so you can keep editing it, and the result says how many minutes it saved. Needs at least 2 stops between From and To.
- API: `/trip?stops=PG3,MANGO,GL&optimize=true` returns `stops` in the visited order, `legs`, `optimized`, and `optimize_saved_minutes`.

## Look around
Click a building dot or a route marker and choose **Look around (Street View)** to open Google Street View at that spot in a new tab. No API key needed. If Google has no imagery there, Street View shows the nearest coverage or nothing.

## API
`/health` `/campuses` `/buildings` `/buildings/{id}` `/search?q=` `/nearest?lat=&lon=` `/route?origin=&destination=` `/trip?stops=PG3,MANGO,GL[&indoor=true][&optimize=true]` `/route_from?lat=&lon=&destination=[&indoor=true]` (`/trip` also accepts `from_lat=&from_lon=` to start from a GPS point; `stops` are then only the places to visit)

## Off-campus apartments
Six student apartments are in the From / To / stop lists under **Off-campus apartments** (teal dots on the map): Lapis, Terrazul, 109 Tower, The One at University City, Identity Miami and 4th Street Commons. They have `"category": "off-campus"` in `backend/buildings.json`; add more the same way.
Locations come from street-address geocoding, so they're approximate. Each apartment is linked to every mapped walkway within 60 m (`APT_ENTRANCE_M` in `backend/main.py`), because a complex has several entrances and its nearest walkway point can be on a footpath that only leads out the long way round.

## My schedule and next-class suggestions
- **Add classes** under **My schedule**: course, building, days, start/end (campus time, Eastern). Or **import a calendar (.ics)** exported from Google/Apple/Outlook/your university: recurring weekly events (with `UNTIL`), one-off events, and UTC times are handled; all-day events are skipped. The event's location text ("PCA 155", "SIPA 1 - Room 210", "Green Library") is matched to a building; any it can't match show a **Pick building** dropdown.
- **Use my location** tracks your position (browser permission required; works on `localhost`/HTTPS). The **Next class** card then shows the walk time from where you are and **when to leave** (walk time + a 5 min buffer, `BUFFER_MIN` in `frontend/index.html`), or how late you would be. **Show route on map** draws it. **Today** lists your classes and warns when the gap between two classes is shorter than the walk.
- **Walk somewhere now** (Now tab) is the same planner as the Plan tab, but starts from your location or the building you picked: add stops, tick **Allow cutting through buildings** and **Optimize stop order**. The Now tab's cut-through setting also applies to the next-class suggestions.
- **Not on campus?** If your GPS is more than 1 km from the mapped walkways (`OFF_CAMPUS_M`), the app says so; pick a building under "…or tell us where you are" to simulate. Use **Test with a different time** to try any day/time.
- **Privacy:** the schedule is stored only in your browser (localStorage), like Saved routes. Only your coordinates (when tracking) go to this app's own `/route_from` endpoint; nothing is stored server-side.

## Clear and saved routes
- **Clear** resets the form (removes all stops, resets From/To and the checkboxes) and wipes the route from the map.
- **★ Saved routes:** set up a route (with any stops), optionally type a name, and press **Save**. Click a saved route to load and run it; × deletes it. Saving under an existing name replaces it. Routes are stored in your browser (localStorage), so they stay on this device and browser only, up to 30. Both the Plan and Now tabs can save and show them: a route saved from Now (📍) starts at wherever you are when you open it, so it needs your location (or a chosen building).

## Route sanity checks
Each `/trip` leg reports `straight_m` and `detour_ratio` (walk length ÷ straight-line distance) and the response has a `warnings` list, shown under the result. A warning appears when a leg is over 2x the straight line (and longer than 150 m), which usually means a walkway is missing from the map, or when a building is over 50 m from the nearest mapped walkway (its start/end point is approximate).
Run `python scripts/sanity_check.py` to scan every building pair for unreachable pairs, indirect routes, far-from-walkway buildings, and any disagreement between Dijkstra and A*.
Walk times assume 1.4 m/s (~3.1 mph); change `WALK_MPS` in `backend/main.py`.

Add buildings in `backend/buildings.json`.

## Tests
    pip install -r requirements.txt
    python -m pytest            # 90 tests, ~8 s
`tests/` covers the buildings/search/nearest endpoints, `/route`, `/trip` (ordering, validation, indoor shortcuts, optimizer vs brute force, apartments, warnings) and unit tests for the helpers. `python scripts/test_api.py` is a quicker smoke test.
