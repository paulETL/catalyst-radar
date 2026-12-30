from __future__ import annotations
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, field_validator
import re
import secrets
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
    """Public liveness only: status, story count and freshness for the
    header. Operational detail lives behind the admin token below."""
    h = store.data_health()
    return {"status": "ok", "events_total": h["events_total"],
            "generated_at": h["generated_at"], "freshness": h["freshness"]}

@app.get("/api/feed")
def feed(q: str = "", category: str = "", country: str = "",
         min_impact: float = 0, min_severity: float = 0,
         hours: int = Query(168, ge=1, le=24 * 30),
         limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
         sort: str = "rank"):
    searching = bool(q or category or country)
    events = store.query_events(q=q, category=category, country=country, min_impact=min_impact,
                                min_severity=min_severity, hours=hours, limit=limit,
                                offset=offset, sort=sort,
                                scope="all" if searching else "main")
    world_watch = [] if searching else store.query_events(
        hours=hours, limit=12, sort=sort, scope="world")
    return {"count": len(events), "events": events, "freshness": store.freshness(),
            "world_watch": world_watch, "world_watch_count": len(world_watch),
            "briefing_scope": "search" if searching else "main"}

@app.get("/api/recent")
def recent(hours: int = Query(6, ge=1, le=72),
           limit: int = Query(60, ge=1, le=200), offset: int = Query(0, ge=0)):
    return store.recent_events(hours=hours, limit=limit, offset=offset)

@app.get("/api/search")
def search(q: str = Query(min_length=1), hours: int = Query(24 * 30, ge=1, le=24 * 90),
           limit: int = Query(50, ge=1, le=200)):
    events = store.query_events(q=q, hours=hours, limit=limit, sort="rank", scope="all")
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
    continents: dict[str, int] = {}
    for point in points:
        name = point.get("continent") or "World"
        continents[name] = continents.get(name, 0) + 1
    return {"count": len(points), "points": points, "continents": continents, "freshness": store.freshness(),
            "coverage": "worldwide: Nigeria briefing, World Watch and major global developments"}

def _check_admin_token(x_admin_token: str | None, x_ingest_token: str | None):
    """Operational data is admin-only. Fails closed: with no token
    configured the endpoint is unavailable rather than public."""
    expected = settings.ingest_token
    if not expected:
        raise HTTPException(503, "Admin access is not configured")
    supplied = x_admin_token or x_ingest_token or ""
    if not secrets.compare_digest(supplied, expected):
        raise HTTPException(401, "Invalid or missing admin token")

@app.get("/api/admin/data-health")
@app.get("/api/data-health")
def data_health(x_admin_token: str | None = Header(default=None),
                x_ingest_token: str | None = Header(default=None)):
    _check_admin_token(x_admin_token, x_ingest_token)
    return store.data_health()

@app.get("/api/methodology")
def methodology():
    return {"scores": METHODOLOGY,
            "sources": [
                {"name": "Nigerian publisher RSS", "type": "Premium Times, Punch, Vanguard, Daily Post, Channels TV, BusinessDay, ThisDay and Nairametrics headlines and descriptions, checked every 5 minutes", "cost": "free"},
                {"name": "Reuters via Google News", "type": "Reuters World, Business/Energy and Africa headlines and links from Google News section feeds, checked every 5 minutes; no Reuters article text is scraped", "cost": "free"},
                {"name": "Al Jazeera, BBC, Guardian, UN News, ReliefWeb, ABC Australia, CBC and Japan Times RSS", "type": "worldwide reporting for the globe and World Watch; only stories with a concrete Nigeria consequence enter the main briefing", "cost": "free"},
                {"name": "News reporting feed", "type": "global news signals grouped by article and matched across publishers so duplicates do not repeat", "cost": "free"},
                {"name": "USGS", "type": "official earthquake monitoring; routine distant quakes go to World Watch, not the main briefing", "cost": "free"},
                {"name": "NASA EONET", "type": "official natural-event tracking; only hazards with a Nigeria or regional path enter the main briefing", "cost": "free"},
            ],
            "storage": "Stories are stored on the small Catalyst Radar server, with compressed history files prepared for free object storage. No paid database is used."}


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
NEWSLETTER_INTERESTS = {"fuel_energy","food_prices","fx_currency","imports_shipping",
    "security","weather_flooding","policy_government","health","technology",
    "travel_diaspora","economy","politics","transport","world"}

def _clean_email(v: str) -> str:
    v = (v or "").strip().lower()
    if not EMAIL_RE.match(v):
        raise ValueError("Enter a valid email address")
    return v

class NewsletterIn(BaseModel):
    email: str = Field(max_length=254)
    interests: list[str] = Field(default_factory=list, max_length=20)
    countries: list[str] = Field(default_factory=list, max_length=20)
    frequency: str = "daily"
    @field_validator("email")
    @classmethod
    def check_email(cls, v): return _clean_email(v)
    @field_validator("interests")
    @classmethod
    def check_interests(cls, v):
        cleaned = [i.strip().lower() for i in v if i.strip()]
        bad = [i for i in cleaned if i not in NEWSLETTER_INTERESTS]
        if bad: raise ValueError(f"Unknown interest: {bad[0]}")
        return list(dict.fromkeys(cleaned))
    @field_validator("countries")
    @classmethod
    def check_countries(cls, v):
        return list(dict.fromkeys(c.strip()[:60] for c in v if c.strip()))[:10]
    @field_validator("frequency")
    @classmethod
    def check_frequency(cls, v):
        if v not in ("daily", "weekly", "breaking"): raise ValueError("Choose daily, weekly or breaking")
        return v

class UnsubscribeIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)

class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(max_length=254)
    topic: str = "general"
    message: str = Field(min_length=10, max_length=3000)
    @field_validator("email")
    @classmethod
    def check_email(cls, v): return _clean_email(v)
    @field_validator("topic")
    @classmethod
    def check_topic(cls, v):
        if v not in ("general","correction","partnership","press","technical"):
            raise ValueError("Choose a topic")
        return v

INTENT_EVENT_TYPES = {"see_more", "show_less", "signal_select", "signal_open"}
INTENT_SECTIONS = {"", "hottest_signals", "map_continent", "more_developments",
                   "world_watch", "briefing", "selected_signal", "impact",
                   "related", "watchlist", "recent"}
INTENT_CONTINENTS = {"", "Africa", "Asia", "Europe", "North America",
                     "South America", "Oceania", "Antarctica", "World"}
INTENT_CATEGORIES = {"", "energy", "economy", "conflict", "disaster", "health",
                     "politics", "transport", "food", "technology", "world"}

class IntentIn(BaseModel):
    """Privacy-light reader intent: allowlisted labels only.  Extra fields
    (email, IP, user agent, ids) are rejected, never stored."""
    model_config = ConfigDict(extra="forbid")
    event_type: str = Field(max_length=32)
    section: str = Field(default="", max_length=32)
    continent: str = Field(default="", max_length=32)
    category: str = Field(default="", max_length=32)
    @field_validator("event_type")
    @classmethod
    def check_event_type(cls, v):
        if v not in INTENT_EVENT_TYPES: raise ValueError("Unknown intent event")
        return v
    @field_validator("section")
    @classmethod
    def check_section(cls, v):
        if v not in INTENT_SECTIONS: raise ValueError("Unknown section")
        return v
    @field_validator("continent")
    @classmethod
    def check_continent(cls, v):
        if v not in INTENT_CONTINENTS: raise ValueError("Unknown continent")
        return v
    @field_validator("category")
    @classmethod
    def check_category(cls, v):
        if v not in INTENT_CATEGORIES: raise ValueError("Unknown category")
        return v

@app.post("/api/intent", status_code=202)
def record_intent(body: IntentIn):
    return store.record_intent(body.event_type, body.section,
                               body.continent, body.category)

@app.post("/api/newsletter", status_code=201)
def subscribe_newsletter(body: NewsletterIn):
    return store.subscribe_newsletter(body.email, body.interests, body.countries, body.frequency)

@app.post("/api/newsletter/unsubscribe")
def unsubscribe_newsletter(body: UnsubscribeIn):
    if not store.unsubscribe_newsletter(body.token):
        raise HTTPException(404, "That unsubscribe link is not active. You may already be unsubscribed.")
    return {"status": "unsubscribed"}

@app.get("/api/newsletter/unsubscribe")
def unsubscribe_newsletter_link(token: str = ""):
    if not store.unsubscribe_newsletter(token):
        raise HTTPException(404, "That unsubscribe link is not active. You may already be unsubscribed.")
    return {"status": "unsubscribed", "message": "You have been unsubscribed from Catalyst Radar."}

@app.post("/api/contact", status_code=201)
def contact(body: ContactIn):
    return store.create_contact_message(body.name, body.email, body.topic, body.message)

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
