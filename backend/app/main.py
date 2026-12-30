from __future__ import annotations
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from .config import settings
from .ingest import run_ingestion
from .parquet_export import export_parquet
from .scoring import METHODOLOGY
from .store import Store

app = FastAPI(title="Catalyst Radar API", version="1.0.0",
              description="Nigeria-impact global event intelligence. Free sources, transparent scores.")
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins),
                   allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])
store = Store(settings.db_path)

class WatchlistIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = ""
    keywords: list[str] = []
    categories: list[str] = []
    countries: list[str] = []
    min_impact: float = Field(default=6.0, ge=0, le=10)

@app.get("/health")
def health():
    h = store.data_health()
    return {"status": "ok", "events_total": h["events_total"], "generated_at": h["generated_at"]}

@app.get("/api/feed")
def feed(q: str = "", category: str = "", country: str = "",
         min_impact: float = 0, min_severity: float = 0,
         hours: int = Query(168, ge=1, le=24 * 30),
         limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
         sort: str = "rank"):
    events = store.query_events(q=q, category=category, country=country, min_impact=min_impact,
                                min_severity=min_severity, hours=hours, limit=limit,
                                offset=offset, sort=sort)
    return {"count": len(events), "events": events}

@app.get("/api/search")
def search(q: str = Query(min_length=1), hours: int = Query(24 * 30, ge=1, le=24 * 90),
           limit: int = Query(50, ge=1, le=200)):
    events = store.query_events(q=q, hours=hours, limit=limit, sort="rank")
    return {"query": q, "count": len(events), "events": events}

@app.get("/api/events/{event_id}")
def event_detail(event_id: str):
    ev = store.get_event(event_id)
    if not ev:
        raise HTTPException(404, "Event not found. Not-found does not mean it did not happen.")
    return ev

@app.get("/api/nigeria-impact")
def nigeria_impact(hours: int = Query(168, ge=1, le=24 * 30)):
    return store.impact_summary(hours=hours)

@app.get("/api/map")
def map_data(hours: int = Query(168, ge=1, le=24 * 30), min_impact: float = 0):
    points = store.map_points(hours=hours, min_impact=min_impact)
    return {"count": len(points), "points": points}

@app.get("/api/data-health")
def data_health():
    return store.data_health()

@app.get("/api/methodology")
def methodology():
    return {"scores": METHODOLOGY,
            "sources": [
                {"name": "News reporting feed", "type": "news stories checked every 15 minutes; grouped by article so duplicates do not repeat", "cost": "free"},
                {"name": "USGS", "type": "official earthquake monitoring", "cost": "free"},
                {"name": "NASA EONET", "type": "official natural-event tracking", "cost": "free"},
            ],
            "storage": "Stories are stored on the small Catalyst Radar server, with compressed history files prepared for free object storage. No paid database is used."}

@app.post("/api/watchlists", status_code=201)
def create_watchlist(body: WatchlistIn):
    return store.create_watchlist(body.name, body.email, body.keywords,
                                  body.categories, body.countries, body.min_impact)

@app.get("/api/watchlists")
def list_watchlists():
    return {"watchlists": store.list_watchlists()}

@app.get("/api/watchlists/{watchlist_id}")
def get_watchlist(watchlist_id: int):
    wl = store.get_watchlist(watchlist_id)
    if not wl:
        raise HTTPException(404, "Watchlist not found")
    return wl

@app.delete("/api/watchlists/{watchlist_id}")
def delete_watchlist(watchlist_id: int):
    if not store.delete_watchlist(watchlist_id):
        raise HTTPException(404, "Watchlist not found")
    return {"deleted": watchlist_id}

def _check_token(token: str | None):
    if settings.ingest_token and token != settings.ingest_token:
        raise HTTPException(401, "Invalid or missing ingest token")

@app.post("/api/ingest")
async def ingest(x_ingest_token: str | None = Header(default=None)):
    _check_token(x_ingest_token)
    return {"results": await run_ingestion(store)}

@app.post("/api/export-parquet")
def export(x_ingest_token: str | None = Header(default=None)):
    _check_token(x_ingest_token)
    return export_parquet()
