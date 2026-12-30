"""Free automated sources. Parsers are pure functions so they are unit-testable
without network. Fetchers raise on failure; ingestion isolates per-source errors.
"""
from __future__ import annotations
import csv, io, zipfile
from datetime import datetime, timezone
import httpx
from .presentation import clean_location, country_name, headline_from_url, publisher_name
from .scoring import categorize, score_event, rank_score

UA = {"User-Agent": "CatalystRadar/1.0 (Nigeria-impact event radar; contact via site)"}

def _age_hours(iso: str) -> float:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
    except Exception:
        return 0.0

def _finalise(ev: dict, **score_kw) -> dict:
    ev.update(score_event(title=ev["title"], summary=ev.get("summary", ""),
                          category=ev["category"], country=ev.get("country", ""), **score_kw))
    ev["rank_score"] = rank_score(ev["severity"], ev["nigeria_impact"], ev["confidence"],
                                  _age_hours(ev["occurred_at"]))
    return ev

# ---------------- USGS earthquakes (official) ----------------
def parse_usgs(payload: dict) -> list[dict]:
    out = []
    for f in payload.get("features", []):
        p, g = f.get("properties", {}), f.get("geometry", {}) or {}
        coords = g.get("coordinates") or [None, None]
        mag = p.get("mag") or 0
        when = datetime.fromtimestamp((p.get("time") or 0) / 1000, tz=timezone.utc).isoformat(timespec="seconds")
        place = p.get("place", "unknown location")
        location = clean_location(place, place.split(",")[-1].strip())
        ev = {"title": f"Magnitude {mag:.1f} earthquake near {location}",
              "summary": f"USGS recorded a magnitude {mag:.1f} earthquake near {location}. Damage and casualties, if any, are not shown by this feed.",
              "category": "disaster", "country": country_name(place.split(",")[-1].strip()) or place.split(",")[-1].strip(), "region": location,
              "latitude": coords[1], "longitude": coords[0], "occurred_at": when,
              "source": "USGS", "url": p.get("url", ""), "mentions": 1}
        out.append(_finalise(ev, magnitude=float(mag), official_source=True))
    return out

async def fetch_usgs(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson", headers=UA)
    r.raise_for_status()
    return parse_usgs(r.json())

# ---------------- NASA EONET natural events (official) ----------------
EONET_CATEGORY = {"wildfires": "disaster", "severeStorms": "disaster", "volcanoes": "disaster",
                  "floods": "disaster", "drought": "disaster", "earthquakes": "disaster",
                  "seaLakeIce": "disaster", "snow": "disaster", "dustHaze": "health", "manmade": "world"}

def parse_eonet(payload: dict) -> list[dict]:
    out = []
    for e in payload.get("events", []):
        cats = e.get("categories") or [{}]
        cat_id = cats[0].get("id", "")
        title_l = (e.get("title") or "").lower()
        # Noise for a Nigeria-impact radar: icebergs, prescribed burns, snow/ice.
        if cat_id in {"seaLakeIce", "snow"} or "prescribed fire" in title_l or title_l.startswith("iceberg"):
            continue
        geoms = e.get("geometry") or [{}]
        g = geoms[-1]
        coords = g.get("coordinates") or [None, None]
        # Polygon geometries nest coordinates; take first point.
        while isinstance(coords, list) and coords and isinstance(coords[0], list):
            coords = coords[0]
        when = (g.get("date") or datetime.now(timezone.utc).isoformat()).replace("Z", "+00:00")
        title = e.get("title", "Natural event")
        kind = (cats[0].get("title") or "natural event").lower()
        ev = {"title": title,
              "summary": e.get("description") or f"NASA is tracking this {kind} event. Local damage and casualties are not shown by this feed.",
              "category": EONET_CATEGORY.get(cat_id, categorize(title)),
              "country": "", "region": title.split(",")[-1].strip() if "," in title else "", "latitude": coords[1] if len(coords) > 1 else None,
              "longitude": coords[0] if coords else None, "occurred_at": when,
              "source": "NASA EONET", "url": (e.get("sources") or [{}])[0].get("url", ""), "mentions": 1}
        out.append(_finalise(ev, official_source=True))
    return out

async def fetch_eonet(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get("https://eonet.gsfc.nasa.gov/api/v3/events",
                         params={"status": "open", "limit": 100, "days": 30}, headers=UA)
    r.raise_for_status()
    return parse_eonet(r.json())

# ---------------- GDELT 2.0 events (media-derived) ----------------
# Column indices in the GDELT 2.0 export file (61 cols, tab-separated, no header).
G = {"date": 1, "actor1_country": 7, "actor2_country": 17, "event_code": 26,
     "goldstein": 30, "mentions": 31, "tone": 34, "geo_name": 52, "geo_country": 53,
     "lat": 56, "lon": 57, "date_added": 59, "url": 60}
EVENT_VERB = {"01": "statement", "02": "appeal", "03": "cooperation intent", "04": "consultation",
              "05": "diplomatic cooperation", "06": "material cooperation", "07": "aid",
              "08": "yielding", "09": "investigation", "10": "demand", "11": "disapproval",
              "12": "rejection", "13": "threat", "14": "protest", "15": "force posture",
              "16": "relations reduced", "17": "coercion", "18": "assault", "19": "fight", "20": "mass violence"}

def parse_gdelt_tsv(text: str, *, min_mentions: int = 3, limit: int = 300) -> list[dict]:
    """Filter hard: Nigeria-relevant OR high-mention conflict/major events.
    The 1GB server never stores the raw global firehose."""
    out = []
    for row in csv.reader(io.StringIO(text), delimiter="\t"):
        if len(row) < 61:
            continue
        try:
            mentions = int(row[G["mentions"]] or 0)
            goldstein = float(row[G["goldstein"]] or 0)
        except ValueError:
            continue
        country = row[G["geo_country"]] or row[G["actor1_country"]]
        geo = row[G["geo_name"]].strip()
        slug = headline_from_url(row[G["url"]]).lower()
        nigeria_terms = ("nigeria", "nigerian", "lagos", "abuja", "kaduna", "kano",
                         "ibadan", "enugu", "port harcourt", "naira", "boko haram")
        # A bare "Nigeria" geocode on a foreign article with no Nigerian
        # subject is usually a mention, not a Nigerian event. Require a
        # specific place, a Nigerian subject, or a Nigerian publisher.
        specific_place = bool(geo) and geo.lower() not in {"nigeria", "nigeria (general)"}
        nigerian_publisher = publisher_name(row[G["url"]]) in {
            "Premium Times", "Punch", "Vanguard", "ThisDay", "TheCable",
            "Daily Post", "Sahara Reporters", "Channels TV"}
        nigeria = (country.upper() in {"NI", "NG", "NGA"} or "nigeria" in geo.lower()) and (
            specific_place or nigerian_publisher or any(t in slug for t in nigeria_terms))
        major = mentions >= 25 and goldstein <= -4
        if not nigeria and not (mentions >= min_mentions and major):
            continue
        verb = EVENT_VERB.get(row[G["event_code"]][:2], "event")
        place = clean_location(row[G["geo_name"]], country)
        country_label = country_name(country)
        slug_headline = headline_from_url(row[G["url"]])
        plain_verb = {"fight": "Fighting reported", "assault": "Attack reported",
                      "force posture": "Security build-up reported",
                      "mass violence": "Mass violence reported",
                      "statement": "Official statement reported",
                      "appeal": "Public appeal reported",
                      "investigation": "Investigation reported",
                      "protest": "Protest reported", "threat": "Threat reported",
                      "coercion": "Pressure or coercion reported"}.get(
                          verb, "Development reported")
        title = slug_headline or f"{plain_verb} in {place}"
        added = row[G["date_added"]]
        try:
            when = datetime.strptime(added, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            when = datetime.now(timezone.utc).isoformat(timespec="seconds")
        def _f(v):
            try: return float(v)
            except (TypeError, ValueError): return None
        publisher = publisher_name(row[G["url"]], "News reporting")
        summary = (f"{publisher} reports: {title[0].lower() + title[1:]}. "
                   "Details are provisional until stronger confirmation arrives.")
        ev = {"title": title, "summary": summary,
              "category": categorize(f"{title} {verb}"), "country": country_label or country, "region": place,
              "latitude": _f(row[G["lat"]]), "longitude": _f(row[G["lon"]]),
              "occurred_at": when, "source": "GDELT", "url": row[G["url"]], "mentions": mentions}
        verb_category = {
            "assault": "conflict", "fight": "conflict", "mass violence": "conflict",
            "threat": "conflict", "coercion": "conflict", "force posture": "conflict",
            "protest": "politics", "demand": "politics", "rejection": "politics",
            "disapproval": "politics", "investigation": "politics", "statement": "politics",
            "appeal": "politics", "aid": "politics", "yielding": "politics",
            "relations reduced": "politics",
        }
        if ev["category"] == "world" and verb in verb_category:
            ev["category"] = verb_category[verb]
        out.append(_finalise(ev, mentions=mentions, goldstein=goldstein))
        if len(out) >= limit:
            break
    return out

async def fetch_gdelt(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get("http://data.gdeltproject.org/gdeltv2/lastupdate.txt", headers=UA)
    r.raise_for_status()
    export_url = r.text.strip().splitlines()[0].split()[-1]
    z = await client.get(export_url, headers=UA)
    z.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(z.content)) as zf:
        name = zf.namelist()[0]
        text = zf.read(name).decode("utf-8", errors="replace")
    return parse_gdelt_tsv(text)

FETCHERS = {"GDELT": fetch_gdelt, "USGS": fetch_usgs, "NASA EONET": fetch_eonet}

# ---------------- Seed/demo fallback (clearly labelled) ----------------
def seed_events() -> list[dict]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    raw = [
        ("Oil terminal disruption reported in Libya", "energy", "Libya", 32.9, 13.2,
         "Example event shown only when live reporting cannot be loaded."),
        ("Naira moves after central bank liquidity operation", "economy", "Nigeria", 9.08, 8.68,
         "Example event shown only when live reporting cannot be loaded."),
        ("Flooding reported in Lokoja after heavy rain", "disaster", "Nigeria", 7.8, 6.74,
         "Example event shown only when live reporting cannot be loaded."),
        ("Wheat export corridor talks stall", "food", "Ukraine", 48.38, 31.17,
         "Example event shown only when live reporting cannot be loaded."),
    ]
    out = []
    for title, cat, country, lat, lon, summary in raw:
        ev = {"title": title, "summary": summary, "category": cat, "country": country,
              "region": country, "latitude": lat, "longitude": lon, "occurred_at": now,
              "source": "Demo seed", "url": "", "mentions": 5, "is_demo": True}
        out.append(_finalise(ev, mentions=5))
    return out
