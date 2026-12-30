"""Free automated sources. Parsers are pure functions so they are unit-testable
without network. Fetchers raise on failure; ingestion isolates per-source errors.
"""
from __future__ import annotations
import asyncio, base64, csv, html as html_lib, io, json, os, re, time, zipfile
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from datetime import datetime, timedelta, timezone
import httpx
from .presentation import clean_location, country_name, headline_from_url, publisher_name
from .editorial import (NIGERIA_PLACES, WEST_AFRICA, editorial_scope,
                        is_truncated_headline, repair_headline)
from .scoring import categorize, score_event, rank_score
from .geography import detect_place as _geo_detect_place, locate_event
from .coherence import headlines_same_story, summary_coherent
from .images import choose_image, normalise_image

UA = {"User-Agent": "CatalystRadar/1.0 (Nigeria-impact event radar; contact via site)"}

def _age_hours(iso: str) -> float:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
    except Exception:
        return 0.0

def clamp_future_iso(iso: str, *, now: datetime | None = None) -> tuple[str, bool]:
    """Clamp source timestamps more than 5 minutes in the future.

    Scheduled posts and timezone errors must not jump the Recent queue.
    Returns (iso, was_clamped)."""
    if not iso:
        return "", False
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    except Exception:
        return iso, False
    now = now or datetime.now(timezone.utc)
    if dt > now + timedelta(minutes=5):
        return now.astimezone(timezone.utc).isoformat(timespec="seconds"), True
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds"), False

def _finalise(ev: dict, **score_kw) -> dict:
    for field in ("image_url", "image_source", "image_alt", "image_caption"):
        ev.setdefault(field, "")
    for field in ("image_width", "image_height"):
        ev.setdefault(field, 0)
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
              "source_updated_at": datetime.fromtimestamp((p.get("updated") or 0)/1000,tz=timezone.utc).isoformat(timespec="seconds") if p.get("updated") else "",
              "source": "USGS", "url": p.get("url", ""), "mentions": 1,
              **normalise_image({"url": p.get("image") or p.get("imageUrl") or "",
                                 "source": "official", "credit": "USGS"},
                                publisher="USGS")}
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
              "source": "NASA EONET", "url": (e.get("sources") or [{}])[0].get("url", ""), "mentions": 1,
              **normalise_image({"url": e.get("image") or e.get("imageUrl") or "",
                                 "source": "official", "credit": "NASA EONET"},
                                publisher="NASA EONET")}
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
        major = (mentions >= 15 and goldstein <= -3) or mentions >= 40
        transmission_slug = any(t in slug for t in (
            "oil", "crude", "opec", "fuel", "wheat", "grain", "fertilizer",
            "fertiliser", "shipping", "canal", "suez", "red sea", "tariff",
            "sanction", "dollar", "interest rate", "africa", "cameroon",
            "chad", "niger", "ghana", "benin"))
        noise_slug = any(t in slug for t in (
            "grocery store", "taste of home", "second sleep", "middle ages",
            "celebrity", "lifestyle", "fashion", "movie", "album"))
        if noise_slug:
            continue
        if not nigeria and not (mentions >= min_mentions and major and
                                (transmission_slug or mentions >= 40 or goldstein <= -5)):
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
        summary = f"{publisher} reports: {title[0].lower() + title[1:]}."
        if place and place.lower() not in title.lower():
            summary += f" The reported location is {place}."
        when, future_clamped = clamp_future_iso(when)
        ev = {"title": title, "summary": summary,
              "category": categorize(f"{title} {verb}"), "country": country_label or country, "region": place,
              "latitude": _f(row[G["lat"]]), "longitude": _f(row[G["lon"]]),
              "occurred_at": when, "published_at": when, "source": "GDELT", "url": row[G["url"]], "mentions": mentions,
              "timestamp_warning": "future_clamped" if future_clamped else ""}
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
        _finalise(ev, mentions=mentions, goldstein=goldstein)
        ev["publisher"] = publisher
        scope, _reason, why = editorial_scope(
            headline=title, summary=summary, category=ev["category"],
            country=country_label or country, location=place, publisher=publisher,
            source="GDELT", severity=ev["severity"],
            nigeria_impact=ev["nigeria_impact"], mentions=mentions)
        ev["briefing_scope"] = scope
        if why:
            ev["why_it_matters"] = why
        if scope != "exclude":
            out.append(ev)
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
    events = parse_gdelt_tsv(text)
    # Article metadata supplies report images for GDELT stories, which
    # otherwise arrive pictureless.  Capped, cached and robots-aware.
    return await enrich_rss_events(client, events, max_articles=12)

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

# ---------------- Reputable RSS feeds (free, no key) ----------------
# Verified live 2026-12-30.  Nigerian publishers carry the main briefing;
# Al Jazeera is filtered hard to high-transmission global stories.
RSS_FEEDS = [
    ("Premium Times", "https://www.premiumtimesng.com/feed"),
    ("Punch", "https://punchng.com/feed/"),
    ("Vanguard", "https://www.vanguardngr.com/feed/"),
    ("Daily Post", "https://dailypost.ng/feed/"),
    ("Channels TV", "https://www.channelstv.com/feed/"),
    ("BusinessDay", "https://businessday.ng/feed/"),
    ("ThisDay", "https://www.thisdaylive.com/feed/"),
    ("Nairametrics", "https://nairametrics.com/feed/"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("BBC", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("Guardian", "https://www.theguardian.com/world/rss"),
    ("UN News", "https://news.un.org/feed/subscribe/en/news/all/rss.xml"),
    ("ReliefWeb", "https://reliefweb.int/updates/rss.xml"),
    ("ABC Australia", "https://www.abc.net.au/news/feed/51120/rss.xml"),
    ("CBC", "https://www.cbc.ca/webfeed/rss/rss-world"),
    ("Japan Times", "https://www.japantimes.co.jp/feed/"),
]
# Reuters has no public RSS.  Google News section search feeds carry
# Reuters headlines + links only; we never fetch Reuters article bodies.
REUTERS_FEEDS = [
    ("Reuters World", "https://news.google.com/rss/search?q=site%3Areuters.com%2Fworld+when%3A1d&hl=en-US&gl=US&ceid=US%3Aen", 50),
    ("Reuters Business Energy", "https://news.google.com/rss/search?q=site%3Areuters.com%2Fbusiness%2Fenergy+when%3A1d&hl=en-US&gl=US&ceid=US%3Aen", 25),
    ("Reuters Africa", "https://news.google.com/rss/search?q=site%3Areuters.com%2Fworld%2Fafrica+when%3A1d&hl=en-US&gl=US&ceid=US%3Aen", 25),
]
_RSS_CATEGORY = [
    ("health", ("health", "medical", "disease")),
    ("energy", ("energy", "oil", "power", "electricity")),
    ("economy", ("business", "economy", "finance", "insurance", "banking", "markets")),
    ("transport", ("aviation", "transport", "maritime", "shipping")),
    ("food", ("agriculture", "food", "farming")),
    ("technology", ("technology", "telecom", "digital")),
    ("conflict", ("security", "crime", "terror", "military")),
    ("disaster", ("disaster", "weather", "flood", "climate")),
    ("politics", ("politics", "government", "election", "policy")),
]

def _clean_text(value: str = "") -> str:
    text = re.sub(r"<[^>]+>", " ", value or "")
    text = html_lib.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s*The post .*? appeared first on .*?$", "", text, flags=re.I)
    text = re.sub(r"\s*Read More:.*$", "", text, flags=re.I)
    text = re.sub(r"\s*read more\s*$", "", text, flags=re.I)
    text = re.sub(r"\bread more\b.*$", "", text, flags=re.I)
    text = re.sub(r"^[•·-]\s*", "", text)
    return text.strip(" \t\r\n-–—")

def _clean_url(url: str = "") -> str:
    parsed = urlparse(url or "")
    query = [(k, v) for k, v in parse_qsl(parsed.query)
             if not k.lower().startswith(("utm_", "traffic_"))]
    return urlunparse(parsed._replace(query=urlencode(query), fragment=""))

def _rss_date(value: str = "") -> str:
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except Exception:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat(timespec="seconds")
        except Exception:
            return ""

def _detect_place(text: str, publisher: str) -> tuple[str, str]:
    return _geo_detect_place(text, publisher)

def _local_name(tag: str) -> str:
    return str(tag).rsplit("}", 1)[-1].lower()

def _rss_image_candidates(item, raw_html: str = "") -> list[dict]:
    """Image candidates from media RSS, enclosures and embedded HTML."""
    candidates: list[dict] = []
    for el in item.iter():
        name = _local_name(el.tag)
        attrs = {str(k).lower(): str(v) for k, v in el.attrib.items()}
        url = attrs.get("url") or attrs.get("href") or attrs.get("src") or ""
        if name == "content" and url:
            medium = attrs.get("medium", "").lower()
            mime = attrs.get("type", "").lower()
            if medium == "image" or mime.startswith("image/") or not (medium or mime):
                candidates.append({
                    "url": url, "source": "media:content",
                    "width": attrs.get("width"), "height": attrs.get("height"),
                    "alt": attrs.get("alt", ""), "caption": attrs.get("caption", ""),
                })
        elif name == "thumbnail" and url:
            candidates.append({
                "url": url, "source": "media:thumbnail",
                "width": attrs.get("width"), "height": attrs.get("height"),
                "alt": attrs.get("alt", ""),
            })
        elif name == "enclosure" and url:
            mime = attrs.get("type", "").lower()
            if mime.startswith("image/") or re.search(
                    r"\.(?:jpe?g|png|webp|avif)(?:\?|$)", url, re.I):
                candidates.append({"url": url, "source": "enclosure"})
        elif name == "image":
            # iTunes-style <itunes:image href="..."> and Atom image links.
            if url:
                candidates.append({"url": url, "source": "media:content"})
            elif (el.text or "").strip():
                candidates.append({"url": el.text.strip(), "source": "media:content"})
        elif name == "link" and url:
            rel = attrs.get("rel", "").lower()
            mime = attrs.get("type", "").lower()
            if rel in {"enclosure", "image"} and mime.startswith("image/"):
                candidates.append({"url": url, "source": "enclosure"})
        # media:description / media:title can caption the image.
        if name in {"description", "title"} and candidates and (el.text or "").strip():
            # Only use short media captions; article descriptions are handled
            # separately and would duplicate the summary.
            parent_hint = str(el.tag).lower()
            if "media" in parent_hint or "search.yahoo.com/mrss" in parent_hint:
                caption = _clean_text(el.text)
                if 8 <= len(caption) <= 240 and not candidates[-1].get("caption"):
                    candidates[-1]["caption"] = caption
    # Embedded <img> in description/content:encoded, including srcset.
    for match in re.finditer(r"<img\b[^>]*>", raw_html or "", re.I):
        tag = match.group(0)
        def attr(name: str) -> str:
            m = re.search(rf"\b{name}\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            return html_lib.unescape(m.group(1)) if m else ""
        srcset = attr("srcset")
        srcset_urls = []
        for part in srcset.split(","):
            bits = part.strip().split()
            if bits:
                width = 0
                if len(bits) > 1 and bits[1].endswith("w"):
                    try: width = int(bits[1][:-1])
                    except ValueError: width = 0
                srcset_urls.append((width, bits[0]))
        if srcset_urls:
            width, url = max(srcset_urls)
            candidates.append({"url": url, "source": "content", "width": width,
                               "alt": attr("alt")})
        elif attr("src"):
            candidates.append({"url": attr("src"), "source": "content",
                               "width": attr("width"), "height": attr("height"),
                               "alt": attr("alt")})
    return candidates

def parse_rss(xml_text: str, publisher: str, *, limit: int = 25) -> list[dict]:
    """Parse RSS/Atom, keep only editorially useful items."""
    root = ET.fromstring(xml_text)
    items = root.findall(".//item") or root.findall(".//{*}entry")
    def _item_date(item):
        for name in ("pubDate", "published", "updated"):
            el = item.find(name)
            if el is None:
                el = item.find(f"{{*}}{name}")
            if el is not None and (el.text or "").strip():
                return _rss_date(el.text.strip())
        return ""
    # Some feeds (Google News especially) are not newest-first.  Freshness
    # must not depend on feed order: sort before applying the limit.
    items = sorted(items, key=_item_date, reverse=True)
    out = []
    for item in items[:limit]:
        def field(*names):
            for name in names:
                el = item.find(name)
                if el is None:
                    el = item.find(f"{{*}}{name}")
                if el is not None and (el.text or "").strip():
                    return el.text.strip()
                if el is not None and el.get("href"):
                    return el.get("href")
            return ""
        title = _clean_text(field("title"))
        if publisher == "Reuters":
            title = re.sub(r"\s+-\s+Reuters$", "", title).strip()
        url = _clean_url(field("link"))
        # Older Google News links embed the canonical URL in the guid;
        # newer ones are opaque.  Extract when present, never scrape to resolve.
        if "news.google.com" in url:
            guid = field("guid")
            try:
                decoded = base64.urlsafe_b64decode(guid + "=" * (-len(guid) % 4))
                m = re.search(rb"https://(?:www\.)?reuters\.com/[^\s\x00-\x1f\"']+", decoded)
                if m:
                    url = _clean_url(m.group(0).decode("utf-8", "replace"))
            except Exception:
                pass
        raw_html = " ".join(field(name) for name in
                            ("description", "summary", "content", "encoded"))
        description = _clean_text(field("description", "summary", "content"))
        if publisher == "Reuters" and description.lower().startswith(title.lower()):
            # Google News description is just headline + "Reuters": no summary.
            description = ""
        categories = [_clean_text(c.text or "") for c in item.findall("category")]
        categories += [_clean_text(c.get("term", "")) for c in item.findall("{*}category")]
        if not title or not url:
            continue
        if len(description) > 420:
            description = description[:417].rsplit(" ", 1)[0].rstrip(",;:") + "."
        if is_truncated_headline(title):
            title = repair_headline(title, description,
                                    candidates=[headline_from_url(url)])
            if not title:
                continue  # incomplete headline: never enter the briefing
        summary = description
        if not summary or len(summary) < 45 or summary[:1] in {'"', "“"}:
            summary = f"{publisher} reports: {title[0].lower() + title[1:]}." + (
                f" {description}" if description else "")
        elif title.lower() not in summary.lower() and len(summary) < 180:
            summary = f"{title}. {summary}"
        if summary and not summary_coherent(title, summary, location=""):
            summary = f"{publisher} reports: {title[0].lower() + title[1:]}."
        category = categorize(f"{title} {summary} {' '.join(categories)}")
        if category == "world":
            cat_text = " ".join(categories).lower()
            for cat, terms in _RSS_CATEGORY:
                if any(t in cat_text for t in terms):
                    category = cat; break
        region, country = _detect_place(f"{title} {summary} {' '.join(categories)}", publisher)
        geo = locate_event(headline=title, summary=summary, country=country, location=region)
        published_at, pub_clamped = clamp_future_iso(_rss_date(field("pubDate", "published")))
        source_updated_at, upd_clamped = clamp_future_iso(_rss_date(field("updated")))
        occurred_at = published_at or source_updated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
        ev = {"title": title, "summary": summary, "category": category,
              "country": geo["country"] or country, "region": region,
              "latitude": geo["latitude"], "longitude": geo["longitude"],
              "occurred_at": occurred_at,
              "published_at": published_at,
              "source_updated_at": source_updated_at,
              "timestamp_warning": "future_clamped" if (pub_clamped or upd_clamped) else "",
              "source": f"RSS: {publisher}", "url": url, "mentions": 1,
              "publisher": publisher, "feed_categories": categories}
        ev.update(choose_image(
            [{**c, "source_headline": title}
             for c in _rss_image_candidates(item, raw_html)], base_url=url,
            publisher=publisher, headline=title, location=region))
        _finalise(ev, mentions=1)
        scope, _reason, why = editorial_scope(
            headline=title, summary=summary, category=category, country=country,
            location=region, publisher=publisher, source=ev["source"],
            severity=ev["severity"], nigeria_impact=ev["nigeria_impact"], mentions=1)
        if scope == "exclude":
            continue
        ev["briefing_scope"] = scope
        if why:
            ev["why_it_matters"] = why
        out.append(ev)
    return out

# Article-page enrichment: metadata only, robots-aware, cached, capped.
def extract_article_description(page_html: str) -> str:
    patterns = [
        r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']',
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
        r'"description"\s*:\s*"([^"]{40,500})"',
    ]
    for pattern in patterns:
        m = re.search(pattern, page_html or "", re.I | re.S)
        if m:
            text = _clean_text(m.group(1).replace("\\/", "/"))
            if 40 <= len(text) <= 500:
                return text
    return ""

def extract_article_title(page_html: str) -> str:
    patterns = [
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
        r'"headline"\s*:\s*"([^"]{18,220})"',
        r"<title[^>]*>([^<]{18,220})</title>",
    ]
    for pattern in patterns:
        m = re.search(pattern, page_html or "", re.I | re.S)
        if m:
            text = _clean_text(m.group(1).replace("\\/", "/"))
            text = re.sub(r"\s+[-|]\s+[^-|]{2,40}$", "", text).strip()
            if text and not is_truncated_headline(text):
                return text
    return ""

def _meta_content(page_html: str, key: str) -> str:
    patterns = [
        rf'<meta[^>]+(?:property|name)=["\']{re.escape(key)}["\'][^>]+content=["\']([^"\']+)["\']',
        rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{re.escape(key)}["\']',
    ]
    for pattern in patterns:
        m = re.search(pattern, page_html or "", re.I | re.S)
        if m:
            return html_lib.unescape(m.group(1).replace("\\/", "/")).strip()
    return ""

def extract_article_image(page_html: str, base_url: str = "",
                          publisher: str = "", headline: str = "",
                          location: str = "") -> dict:
    """Best report image from og/twitter/JSON-LD metadata, validated."""
    candidates = []
    og_url = _meta_content(page_html, "og:image") or _meta_content(page_html, "og:image:url")
    if og_url:
        candidates.append({
            "url": og_url, "source": "og:image",
            "alt": _meta_content(page_html, "og:image:alt"),
            "width": _meta_content(page_html, "og:image:width"),
            "height": _meta_content(page_html, "og:image:height"),
        })
    twitter_url = (_meta_content(page_html, "twitter:image")
                   or _meta_content(page_html, "twitter:image:src"))
    if twitter_url:
        candidates.append({
            "url": twitter_url, "source": "twitter:image",
            "alt": _meta_content(page_html, "twitter:image:alt"),
        })
    # JSON-LD image: string, list, or ImageObject with url/width/height.
    for match in re.finditer(r'"image"\s*:\s*(\[[^\]]{0,1200}\]|"[^"]+"|\{[^}]{0,800}\})',
                             page_html or "", re.I | re.S):
        blob = match.group(1)
        urls = re.findall(r'"(?:url|contentUrl)"\s*:\s*"([^"]+)"', blob)
        if not urls and blob.startswith('"'):
            urls = [blob.strip('"')]
        width = re.search(r'"width"\s*:\s*"?(\d+)', blob)
        height = re.search(r'"height"\s*:\s*"?(\d+)', blob)
        caption = re.search(r'"caption"\s*:\s*"([^"]{8,240})"', blob)
        for url in urls[:4]:
            candidates.append({
                "url": url.replace("\\/", "/"), "source": "json-ld",
                "width": width.group(1) if width else "",
                "height": height.group(1) if height else "",
                "caption": caption.group(1) if caption else "",
            })
    return choose_image(
        [{**c, "source_headline": headline} for c in candidates],
        base_url=base_url, publisher=publisher,
        headline=headline, location=location)

def robots_allows(robots_text: str, path: str, agent: str = "CatalystRadar") -> bool:
    """Small robots.txt check for our agent / wildcard groups."""
    groups, current = [], []
    for raw in (robots_text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if ":" not in line:
            continue
        key, value = [x.strip() for x in line.split(":", 1)]
        if key.lower() == "user-agent":
            if current and any(k == "rule" for k, _ in current):
                groups.append(current); current = []
            current.append(("agent", value.lower()))
        elif key.lower() in {"disallow", "allow"}:
            current.append(("rule", (key.lower(), value)))
    if current:
        groups.append(current)
    applicable = []
    for group in groups:
        agents = [v for k, v in group if k == "agent"]
        if agent.lower() in agents or "*" in agents:
            applicable.extend(v for k, v in group if k == "rule")
    best_len, allowed = -1, True
    for kind, rule in applicable:
        if rule and path.startswith(rule) and len(rule) > best_len:
            best_len, allowed = len(rule), kind == "allow"
    return allowed

def _article_cache_path() -> Path:
    return Path(os.getenv("CATALYST_ARTICLE_CACHE",
                          Path(__file__).resolve().parents[2] / "data" / "article_cache.json"))

def _load_article_cache() -> dict:
    try:
        return json.loads(_article_cache_path().read_text())
    except Exception:
        return {}

def _save_article_cache(cache: dict) -> None:
    try:
        path = _article_cache_path(); path.parent.mkdir(parents=True, exist_ok=True)
        # Keep the cache lean on a 1GB server.
        items = sorted(cache.items(), key=lambda kv: kv[1].get("fetched_at", 0), reverse=True)[:500]
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(items)))
        tmp.replace(path)
    except Exception:
        pass

async def _fetch_capped(client: httpx.AsyncClient, url: str, cap: int = 300_000) -> str:
    async with client.stream("GET", url, headers=UA) as response:
        response.raise_for_status()
        chunks, total = [], 0
        async for chunk in response.aiter_bytes():
            chunks.append(chunk); total += len(chunk)
            if total >= cap:
                break
        return b"".join(chunks)[:cap].decode("utf-8", errors="replace")

async def enrich_rss_events(client: httpx.AsyncClient, events: list[dict],
                            *, max_articles: int = 14) -> list[dict]:
    """Add article metadata details to main-briefing candidates.

    RSS descriptions are the fallback.  Article pages are fetched only when
    robots.txt allows it, sequentially, with a byte cap and a 7-day disk cache.
    Only short metadata descriptions are used, attributed to the publisher.
    """
    cache = _load_article_cache()
    robots_cache: dict[str, str] = {}
    fetched = 0
    # Main-briefing stories first, then World Watch; within each, stories
    # missing an image or with thin copy get the enrichment budget.
    def _priority(ev):
        scope_rank = {"main": 0, "world": 1}.get(ev.get("briefing_scope"), 2)
        return (scope_rank, bool(ev.get("image_url")),
                -float(ev.get("rank_score") or 0))
    for ev in sorted(events, key=_priority):
        if fetched >= max_articles:
            break
        truncated = is_truncated_headline(ev.get("title", ""))
        thin_main = ev.get("briefing_scope") == "main" and len(ev.get("summary", "")) < 260
        needs_image = (not ev.get("image_url")
                       and ev.get("briefing_scope") in {"main", "world"})
        if not (truncated or thin_main or needs_image):
            continue
        url = ev.get("url", "")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        cached = cache.get(url)
        description = ""
        article_title = ""
        article_image: dict = {}
        cache_fresh = bool(cached and time.time() - float(cached.get("fetched_at", 0)) < 7 * 86400)
        # Old cache entries predate image capture; refetch once for images.
        if cache_fresh and ("image" in cached or not needs_image):
            description = cached.get("description", "")
            article_title = cached.get("title", "")
            article_image = cached.get("image") or {}
        else:
            try:
                origin = f"{parsed.scheme}://{parsed.netloc}"
                if origin not in robots_cache:
                    try:
                        robots_cache[origin] = await _fetch_capped(client, origin + "/robots.txt", 60_000)
                    except Exception:
                        robots_cache[origin] = ""
                if not robots_allows(robots_cache[origin], parsed.path or "/"):
                    continue
                page = await _fetch_capped(client, url)
                fetched += 1
                description = extract_article_description(page)
                article_title = extract_article_title(page)
                article_image = extract_article_image(
                    page, base_url=url,
                    publisher=ev.get("publisher") or publisher_name(url),
                    headline=ev.get("title", ""), location=ev.get("region", ""))
                cache[url] = {"description": description, "title": article_title,
                              "image": article_image, "fetched_at": time.time()}
                await asyncio.sleep(0.2)  # polite, sequential fetching
            except Exception:
                continue  # enrichment failure never loses the RSS item
        # Article metadata must belong to this story.  A redirect, wrong
        # cache entry or mismatched og:title must not supply summary/image.
        if article_title and not is_truncated_headline(ev.get("title", "")) and not headlines_same_story(
                ev.get("title", ""), article_title, location_a=ev.get("region", "")):
            description = ""
            article_image = {}
        if description and not summary_coherent(
                ev.get("title", ""), description, location=ev.get("region", "")):
            description = ""
        if article_image.get("image_url"):
            best = choose_image(
                [{"url": ev.get("image_url", ""), "source": "media:content",
                  "source_headline": ev.get("title", ""),
                  "credit": ev.get("image_source", ""), "alt": ev.get("image_alt", ""),
                  "caption": ev.get("image_caption", ""),
                  "width": ev.get("image_width"), "height": ev.get("image_height")},
                 {"url": article_image["image_url"], "source": "og:image",
                  "source_headline": article_title or ev.get("title", ""),
                  "credit": article_image.get("image_source", ""),
                  "alt": article_image.get("image_alt", ""),
                  "caption": article_image.get("image_caption", ""),
                  "width": article_image.get("image_width"),
                  "height": article_image.get("image_height")}],
                publisher=ev.get("publisher") or publisher_name(url),
                headline=ev.get("title", ""), location=ev.get("region", ""))
            if best.get("image_url"):
                ev.update(best)
        if truncated:
            repaired = repair_headline(ev["title"], description or ev.get("summary", ""),
                                       candidates=[article_title, headline_from_url(url)])
            if repaired:
                ev["title"] = repaired
                truncated = False
                _finalise(ev, mentions=1)
                scope, _reason, why = editorial_scope(
                    headline=ev["title"], summary=ev.get("summary", ""),
                    category=ev["category"], country=ev.get("country", ""),
                    location=ev.get("region", ""), publisher=ev.get("publisher", ""),
                    source=ev["source"], severity=ev["severity"],
                    nigeria_impact=ev["nigeria_impact"])
                ev["briefing_scope"] = scope
                if why:
                    ev["why_it_matters"] = why
            else:
                ev["briefing_scope"] = "exclude"
                continue
        if description and len(description) > len(ev.get("summary", "")) + 25:
            # Short attributed factual detail, not article reproduction.
            detail = description[:360].rsplit(" ", 1)[0].rstrip(",;:") + "."
            if ev["title"].lower() not in detail.lower():
                ev["summary"] = f"{ev['title']}. {detail}"
            else:
                ev["summary"] = detail
            _finalise(ev, mentions=1)
            scope, _reason, why = editorial_scope(
                headline=ev["title"], summary=ev["summary"], category=ev["category"],
                country=ev.get("country", ""), location=ev.get("region", ""),
                publisher=ev.get("publisher", ""), source=ev["source"],
                severity=ev["severity"], nigeria_impact=ev["nigeria_impact"], mentions=1)
            ev["briefing_scope"] = scope
            if why:
                ev["why_it_matters"] = why
    _save_article_cache(cache)
    return [e for e in events if e.get("briefing_scope") != "exclude"]

def _feed_cache_path() -> Path:
    return Path(os.getenv("CATALYST_FEED_CACHE",
                          Path(__file__).resolve().parents[2] / "data" / "feed_cache.json"))

def _make_rss_fetcher(publisher: str, feed_url: str, *, enrich: bool = True,
                      limit: int = 25, delay: float = 0.0, source_name: str = ""):
    async def fetch_rss(client: httpx.AsyncClient) -> list[dict]:
        if delay:
            await asyncio.sleep(delay)  # stagger Google News section feeds
        cache = {}
        try:
            cache = json.loads(_feed_cache_path().read_text())
        except Exception:
            cache = {}
        headers = dict(UA)
        entry = cache.get(feed_url) or {}
        if entry.get("etag"):
            headers["If-None-Match"] = entry["etag"]
        if entry.get("last_modified"):
            headers["If-Modified-Since"] = entry["last_modified"]
        response = None
        for attempt in range(3):
            response = await client.get(feed_url, headers=headers)
            if response.status_code not in (429, 503) or attempt == 2:
                break
            retry_after = response.headers.get("retry-after", "")
            try:
                wait = min(float(retry_after), 10.0)
            except ValueError:
                wait = 2.0 * (attempt + 1)
            await asyncio.sleep(wait)  # backoff, never hammer a limited feed
        if response.status_code == 304:
            return []  # unchanged feed: no duplicate load or re-seeing
        response.raise_for_status()
        cache[feed_url] = {"etag": response.headers.get("etag", ""),
                           "last_modified": response.headers.get("last-modified", ""),
                           "fetched_at": time.time()}
        try:
            path = _feed_cache_path(); path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(cache)); tmp.replace(path)
        except Exception:
            pass
        events = parse_rss(response.text, publisher, limit=limit)
        if source_name:
            for ev in events:
                ev["source"] = source_name
        return await enrich_rss_events(client, events) if enrich else events
    fetch_rss.__name__ = f"fetch_rss_{publisher.lower().replace(' ', '_')}"
    return fetch_rss

FETCHERS.update({f"RSS: {publisher}": _make_rss_fetcher(publisher, url)
                 for publisher, url in RSS_FEEDS})
# Reuters: headline/link only via Google News, no article enrichment.
FETCHERS.update({f"RSS: {name}": _make_rss_fetcher(
                     "Reuters", url, enrich=False, limit=limit,
                     delay=1.5 * i, source_name=f"RSS: {name}")
                 for i, (name, url, limit) in enumerate(REUTERS_FEEDS)})
