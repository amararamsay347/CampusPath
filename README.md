# CampusPath
Walking directions between buildings on the FIU MMC campus (FastAPI + OSMnx + Leaflet).

## Run
    python -m venv .venv && .venv\Scripts\activate
    pip install -r requirements.txt
    python scripts/download_campus.py   # once; creates data/campus.graphml
    uvicorn backend.main:app --reload
Open http://127.0.0.1:8000 (website) or http://127.0.0.1:8000/docs (API docs).

## API
`/health` `/campuses` `/buildings` `/buildings/{id}` `/search?q=` `/nearest?lat=&lon=` `/route?origin=&destination=`

Add buildings in `backend/buildings.json`. Test: `python scripts/test_api.py`
