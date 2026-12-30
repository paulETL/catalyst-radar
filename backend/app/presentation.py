"""Plain-English presentation layer.

Raw feeds are written for machines: event codes, country codes, duplicated
place strings and several coded rows for one news story.  This module turns a
stored event into something a non-technical reader can understand without
inventing facts.  It is deliberately pure and dependency-free so it can be
applied to events already in the database as well as to future ingestion.
"""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote, urlparse

from .editorial import (calibrate_scores, editorial_scope, is_truncated_headline,
                        repair_headline, specific_unknowns, specific_watch, specific_why)
from .scoring import affected_sectors, categorize
from .geography import locate_event
from .images import event_image
from .coherence import headlines_same_story, summary_coherent

# GDELT uses FIPS-style codes (NI = Nigeria, LY = Libya); other feeds may use
# ISO codes or names.  Cover the countries most likely to matter to this
# product and fall back gracefully for the rest.
COUNTRY_NAMES = {
    "NI": "Nigeria", "NG": "Nigeria", "NGA": "Nigeria",
    "CM": "Cameroon", "NE": "Niger", "NGER": "Niger", "CD": "Chad", "TD": "Chad",
    "BN": "Benin", "BJ": "Benin", "GH": "Ghana", "ML": "Mali", "UV": "Burkina Faso",
    "BF": "Burkina Faso", "LY": "Libya", "EG": "Egypt", "SU": "Sudan", "SD": "Sudan",
    "SS": "South Sudan", "ET": "Ethiopia", "KE": "Kenya", "SO": "Somalia",
    "ZA": "South Africa", "SF": "South Africa", "AO": "Angola", "DZ": "Algeria",
    "AG": "Algeria", "MA": "Morocco", "MO": "Morocco", "TN": "Tunisia", "TS": "Tunisia",
    "US": "United States", "USA": "United States", "UK": "United Kingdom",
    "GB": "United Kingdom", "FR": "France", "GM": "Germany", "DE": "Germany",
    "IT": "Italy", "SP": "Spain", "ES": "Spain", "RS": "Russia", "RU": "Russia",
    "UP": "Ukraine", "UA": "Ukraine", "TU": "Türkiye", "TR": "Türkiye",
    "IS": "Israel", "IL": "Israel", "GZ": "Gaza", "WE": "West Bank",
    "IR": "Iran", "IZ": "Iraq", "IQ": "Iraq", "SA": "Saudi Arabia",
    "AE": "United Arab Emirates", "QA": "Qatar", "KU": "Kuwait", "KW": "Kuwait",
    "YM": "Yemen", "YE": "Yemen", "AF": "Afghanistan", "PK": "Pakistan",
    "IN": "India", "CH": "China", "CN": "China", "JA": "Japan", "JP": "Japan",
    "KS": "South Korea", "KR": "South Korea", "ID": "Indonesia",
    "AS": "Australia", "AU": "Australia", "CA": "Canada", "MX": "Mexico",
    "BR": "Brazil", "AR": "Argentina", "CI": "Chile", "CL": "Chile",
    "PE": "Peru", "CO": "Colombia", "VE": "Venezuela",
}

CATEGORY_LABELS = {
    "energy": "Energy and fuel", "economy": "Money and economy",
    "conflict": "Security", "disaster": "Disaster and weather",
    "health": "Health", "politics": "Politics and government",
    "transport": "Transport and trade routes", "food": "Food and farming",
    "technology": "Technology", "world": "World",
}

SECTOR_LABELS = {
    "fuel_energy": "fuel and electricity", "fx_currency": "the naira and prices",
    "food_prices": "food prices", "imports_shipping": "imports and shipping",
    "security": "security", "weather_flooding": "weather and flooding",
    "policy_government": "government and policy",
    "travel_diaspora": "travel and Nigerians abroad", "health": "health and hospitals",
}

PUBLISHERS = {
    "premiumtimesng.com": "Premium Times", "punchng.com": "Punch",
    "vanguardngr.com": "Vanguard", "thisdaylive.com": "ThisDay",
    "thecable.ng": "TheCable", "dailypost.ng": "Daily Post",
    "saharareporters.com": "Sahara Reporters", "channelstv.com": "Channels TV",
    "bbc.com": "BBC", "bbc.co.uk": "BBC", "aljazeera.com": "Al Jazeera",
    "reuters.com": "Reuters", "apnews.com": "Associated Press",
    "earthquake.usgs.gov": "USGS", "usgs.gov": "USGS",
    "eonet.gsfc.nasa.gov": "NASA EONET", "nasa.gov": "NASA",
    "popsci.com": "Popular Science", "popularmechanics.com": "Popular Mechanics",
    "cdispatch.com": "Columbus Dispatch", "businessday.ng": "BusinessDay",
    "nairametrics.com": "Nairametrics", "dailytrust.com": "Daily Trust", "guardian.ng": "Guardian Nigeria",
    "dailypost.ng": "Daily Post",
}

ACRONYMS = {
    "apc": "APC", "pdp": "PDP", "aedc": "AEDC", "fg": "FG", "undp": "UNDP",
    "cbn": "CBN", "nnpc": "NNPC", "inec": "INEC", "efcc": "EFCC",
    "ndlea": "NDLEA", "ncdc": "NCDC", "who": "WHO", "un": "UN",
    "eu": "EU", "uk": "UK", "us": "US", "uae": "UAE", "opec": "OPEC",
    "fx": "FX", "ai": "AI", "idp": "IDP", "idps": "IDPs",
}
PROPER = {
    "nigeria": "Nigeria", "nigerian": "Nigerian", "lagos": "Lagos",
    "abuja": "Abuja", "kaduna": "Kaduna", "jigawa": "Jigawa",
    "benue": "Benue", "sokoto": "Sokoto", "nasarawa": "Nasarawa",
    "owerri": "Owerri", "cameroonian": "Cameroonian", "cameroon": "Cameroon",
    "boko": "Boko", "haram": "Haram", "lassa": "Lassa", "africa": "Africa",
    "african": "African", "libya": "Libya", "ukraine": "Ukraine",
    "russia": "Russia", "china": "China", "america": "America",
    "american": "American", "israel": "Israel", "gaza": "Gaza",
}
GENERIC_TITLE = re.compile(
    r"^(statement|appeal|cooperation intent|consultation|diplomatic cooperation|"
    r"material cooperation|aid|yielding|investigation|demand|disapproval|rejection|"
    r"threat|protest|force posture|relations reduced|coercion|assault|fight|"
    r"mass violence|event) reported in\b", re.I)
JARGON = re.compile(r"GDELT event code|Goldstein|\btone\s+-?\d|\bmentions?\b", re.I)


def country_name(value: str = "") -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if raw.upper() in COUNTRY_NAMES:
        return COUNTRY_NAMES[raw.upper()]
    # A short all-caps token is a code we do not know; never show it raw.
    if re.fullmatch(r"[A-Z]{2,3}", raw):
        return ""
    return raw


def clean_location(region: str = "", country: str = "") -> str:
    """'Lake Chad, Nigeria (general), Nigeria' -> 'Lake Chad, Nigeria'."""
    parts: list[str] = []
    for part in (region or "").split(","):
        p = re.sub(r"\(\s*general\s*\)", "", part, flags=re.I).strip(" ,")
        p = re.sub(r"\s+", " ", p)
        if p.lower() == "abuja federal capital territory":
            p = "Federal Capital Territory"
        if not p:
            continue
        # Drop repeats and near-repeats: Kaduna / Kaduna State / Kaduna.
        key = re.sub(r"\b(state|region|general)\b", "", p.lower()).strip()
        existing = [re.sub(r"\b(state|region|general)\b", "", x.lower()).strip() for x in parts]
        if key in existing:
            # Prefer the fuller form ("Kaduna State" over "Kaduna").
            idx = existing.index(key)
            if len(p) > len(parts[idx]):
                parts[idx] = p
            continue
        parts.append(p)
    name = country_name(country)
    if name and name.lower() not in [p.lower() for p in parts]:
        # Only append the country when the place does not already end with it
        # and the place is not itself a country-level label.
        if parts and parts[-1].lower() != name.lower():
            parts.append(name)
    if not parts:
        return name or "Location not specified"
    return ", ".join(parts)


def publisher_name(url: str = "", fallback: str = "") -> str:
    host = urlparse(url or "").netloc.lower().removeprefix("www.")
    for domain, name in PUBLISHERS.items():
        if host == domain or host.endswith("." + domain):
            return name
    if host:
        stem = host.split(".")[0].replace("-", " ").strip()
        if stem and stem not in {"example", "localhost"}:
            return stem.title()
    return fallback or "Source"


def _slug_words(url: str) -> list[str]:
    path = unquote(urlparse(url or "").path).strip("/")
    if not path:
        return []
    slug = path.rsplit("/", 1)[-1]
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug, flags=re.I)
    words = [w for w in re.split(r"[-_]+", slug) if w]
    # Drop leading article IDs and date fragments.
    while words and (words[0].isdigit() and len(words[0]) >= 4):
        words.pop(0)
    if len(words) < 4:
        return []
    # A slug that is mostly numbers/ids is not a headline.
    alpha = sum(1 for w in words if any(c.isalpha() for c in w))
    if alpha < max(3, len(words) // 2):
        return []
    return words


def headline_from_url(url: str = "") -> str:
    """Derive a readable headline from a news URL slug, or '' if unsafe."""
    words = _slug_words(url)
    if not words:
        return ""
    # Re-join decimal fragments: 29-4 -> 29.4, 22-3 -> 22.3 (rates/percents).
    joined: list[str] = []
    i = 0
    while i < len(words):
        if (i + 1 < len(words) and words[i].isdigit() and words[i + 1].isdigit()
                and len(words[i + 1]) == 1 and len(words[i]) <= 3):
            joined.append(f"{words[i]}.{words[i + 1]}")
            i += 2
        else:
            joined.append(words[i]); i += 1
    words = joined
    out: list[str] = []
    for idx, word in enumerate(words):
        low = word.lower()
        if low in ACRONYMS:
            out.append(ACRONYMS[low])
        elif low in PROPER:
            out.append(PROPER[low])
        elif low == "cant":
            out.append("can't")
        elif low == "dont":
            out.append("don't")
        elif low == "didnt":
            out.append("didn't")
        elif low == "endsars":
            out.append("EndSARS")
        elif idx == 0:
            out.append(word[:1].upper() + word[1:])
        else:
            out.append(word)
    headline = " ".join(out)
    # Percentages: "records 27 drop" / "rises to 22.3" read as percents.
    headline = re.sub(r"\b(\d+(?:\.\d+)?) (drop|fall|decline|increase|rise)\b",
                      r"\1% \2", headline, flags=re.I)
    headline = re.sub(r"\b(rate|rates) (?:rises|rose|falls|fell) to (\d+(?:\.\d+)?)\b",
                      lambda m: m.group(0) + "%", headline, flags=re.I)
    headline = re.sub(r"^Ahead (\d{4})\b", r"Ahead of \1,", headline)
    headline = headline.replace("agro tech", "agro-tech").replace("jacksons", "Jackson's")
    headline = headline.replace("east asian", "East Asian").replace("pilots last", "pilot's last")
    headline = re.sub(r"\s+official$", ", official says", headline, flags=re.I)
    headline = re.sub(r"^(Lassa fever) Nigeria\b", r"\1: Nigeria", headline)
    headline = re.sub(r"\b(\d+(?:\.\d+)?) in under five\b", r"\1% in under-five", headline, flags=re.I)
    headline = re.sub(r"\s+", " ", headline).strip(" -")
    if len(headline) < 18 or len(headline) > 180:
        return ""
    return headline


def _is_generic_title(title: str) -> bool:
    return bool(GENERIC_TITLE.match(title or "")) or bool(JARGON.search(title or ""))


def readable_title(event: dict) -> str:
    title = (event.get("title") or "").strip()
    sources = event.get("sources") or []
    url = event.get("url") or (sources[0].get("url", "") if sources else "")
    if _is_generic_title(title) or not title:
        from_slug = headline_from_url(url)
        if from_slug:
            return from_slug
        location = clean_location(event.get("region", ""), event.get("country", ""))
        verb = title.split(" reported")[0].lower() if title else "development"
        plain = {
            "fight": "Fighting reported", "assault": "Attack reported",
            "force posture": "Security build-up reported",
            "mass violence": "Mass violence reported",
            "statement": "Official statement reported",
            "appeal": "Public appeal reported",
            "investigation": "Investigation reported",
            "protest": "Protest reported", "threat": "Threat reported",
            "coercion": "Pressure or coercion reported",
        }.get(verb, "Development reported")
        return f"{plain} in {location}" if location != "Location not specified" else plain
    # Earthquake titles: M6.0 -> Magnitude 6.0, em dash -> near.
    title = re.sub(r"^M(\d+(?:\.\d+)?) earthquake\s*[—-]\s*", r"Magnitude \1 earthquake near ", title)
    title = re.sub(r"^Demo:\s*", "", title)
    if is_truncated_headline(title):
        repaired = repair_headline(
            title, event.get("summary", ""),
            candidates=[headline_from_url(url)])
        # Keep the incomplete text only as an internal marker; editorial
        # scope excludes it from the main briefing when repair is unsafe.
        return repaired or title
    return title


def score_label(value: float, kind: str = "impact") -> str:
    if value >= 8.5: return "very high"
    if value >= 7: return "high"
    if value >= 5: return "moderate"
    if value >= 3: return "low"
    return "very low"


def confidence_label(value: float) -> str:
    if value >= 0.75: return "well supported"
    if value >= 0.5: return "partly supported"
    return "early report"


def _sector_phrase(sectors: list[str]) -> str:
    labels = [SECTOR_LABELS.get(s, s.replace("_", " ")) for s in sectors[:3]]
    if not labels:
        return "daily life and public services"
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]



def plain_why(event: dict, country: str, sectors: list[str]) -> str:
    return specific_why(headline=event.get("headline") or event.get("title", ""),
                        summary=event.get("summary", ""), category=event.get("category", "world"),
                        country=country, location=event.get("region", "")) or (
        "World Watch item: no direct Nigeria consequence has been established, "
        "so it is kept out of the main briefing.")


def plain_watch(event: dict) -> str:
    return specific_watch(headline=event.get("headline") or event.get("title", ""),
                          summary=event.get("summary", ""),
                          category=event.get("category", "world"),
                          location=event.get("region", ""))


def _publisher_names(sources: list[dict]) -> list[str]:
    names = []
    for source in sources:
        name = source.get("publisher") or publisher_name(source.get("url", ""), source.get("name", ""))
        # Feed machinery is not a publisher; GDELT/RSS labels do not corroborate.
        if name and name.upper() not in {"GDELT", "RSS", "SOURCE"} and name not in names:
            names.append(name)
    return names


def status_for(event: dict, publisher_names: list[str] | None = None) -> tuple[str, str]:
    sources = event.get("sources") or []
    names = publisher_names if publisher_names is not None else _publisher_names(sources)
    feed_names = " ".join(str(s.get("name", "")) for s in sources).lower()
    source = str(event.get("source", "")).lower()
    official = any(n in {"USGS", "NASA EONET", "NASA"} for n in names) or         "usgs" in feed_names + source or "nasa" in feed_names + source
    if event.get("is_demo"):
        return "Demo example", "Example shown only because live reporting could not be loaded."
    if official:
        return "Official record", "Recorded by an official monitoring feed. Local damage and human impact still need local reporting."
    if len(names) >= 2:
        return "Multiple outlets report", f"Reported by {', '.join(names[:4])}. Exact figures may still be revised."
    # Developing is a freshness/seriousness label, not a doubt label.
    try:
        occurred = datetime.fromisoformat(str(event.get("occurred_at", "")).replace("Z", "+00:00"))
        age_hours = (datetime.now(timezone.utc) - occurred).total_seconds() / 3600
    except Exception:
        age_hours = 999
    if age_hours <= 12 and float(event.get("severity") or 0) >= 7:
        who = names[0] if names else "One outlet"
        return "Developing", f"{who} is reporting this now; numbers and responsibility are still being checked."
    if len(names) == 1:
        return "One outlet reports", f"Reported by {names[0]}. A second independent report or named official source would strengthen it."
    return "One outlet reports", "Based on one news report so far; a second independent report would strengthen it."


def _iso_dt(value):
    try:
        dt=datetime.fromisoformat(str(value or "").replace("Z","+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def timestamp_fields(event: dict, sources: list[dict] | None = None) -> dict:
    """Honest story times: source publication/update beats ingestion.

    occurred_at is the source event/publication time for RSS/GDELT and the
    event time for official feeds.  last_seen_at is only when Catalyst last
    saw the item in a feed, so it is never labelled Published.  A later
    source update (or a genuinely newer corroborating report) is Updated.
    """
    sources = sources or event.get("sources") or []
    feed_names=" ".join(str(s.get("name","")) for s in sources).lower()
    official=any(x in feed_names for x in ("usgs","nasa")) or str(event.get("source","")).lower() in {"usgs","nasa eonet"}
    published=_iso_dt(event.get("published_at"))
    if published is None and not official:
        # Existing RSS/GDELT rows stored the article time in occurred_at.
        published=_iso_dt(event.get("occurred_at"))
    source_updated=_iso_dt(event.get("source_updated_at") or event.get("updated_at"))
    first_seen=_iso_dt(event.get("first_seen_at"))
    last_seen=_iso_dt(event.get("last_seen_at"))
    occurred=_iso_dt(event.get("occurred_at"))
    # Updated only when the source says so, or corroboration arrived after
    # first pickup.  Routine re-seeing the same RSS item is not an update.
    updated=source_updated
    if updated is None and first_seen and last_seen and last_seen>first_seen and len(sources)>1:
        updated=last_seen
    # Future source times (scheduled posts, timezone errors, GDELT quarter
    # stamps) are clamped to first pickup / now so they cannot jump Recent.
    now=datetime.now(timezone.utc)
    warning=str(event.get("timestamp_warning") or "")
    def clamp(dt):
        nonlocal warning
        if dt and dt>now+timedelta(minutes=5):
            warning="future_clamped"
            return min(first_seen,now) if first_seen else now
        return dt
    published,updated,source_updated,occurred=clamp(published),clamp(updated),clamp(source_updated),clamp(occurred)
    candidates=[(published,"Published"),(updated,"Updated")] if (published or updated) else [(occurred,"Recorded"),(first_seen,"First seen")]
    latest_at,latest_label=max(((dt,label) for dt,label in candidates if dt),key=lambda x:x[0],default=(None,"First seen"))
    fmt=lambda dt: dt.astimezone(timezone.utc).isoformat(timespec="seconds") if dt else ""
    return {"published_at":fmt(published),"updated_at":fmt(updated),
            "source_updated_at":fmt(source_updated),"first_seen_at":fmt(first_seen),
            "last_seen_at":fmt(last_seen),"latest_at":fmt(latest_at),
            "timestamp_at":fmt(latest_at),"timestamp_label":latest_label,
            "timestamp_warning":warning}

def present_event(event: dict) -> dict:
    """Return a copy enriched with plain-English fields for the UI/API."""
    e = deepcopy(event)
    sources = e.get("sources") or []
    if not sources and e.get("source"):
        sources = [{"name": e["source"], "url": e.get("url", ""), "seen_at": e.get("occurred_at", "")}]
    # Publisher names, not feed machinery, in primary attribution.
    presented_sources = []
    for s in sources:
        item = dict(s)
        url = item.get("url", "")
        feed = item.get("name", "")
        item["publisher"] = publisher_name(url, feed)
        item["feed"] = feed
        presented_sources.append(item)
    e["sources"] = presented_sources

    country = country_name(e.get("country", ""))
    location = clean_location(e.get("region", ""), e.get("country", ""))
    if e.get("location_uncertain") or location.lower().startswith("location unclear"):
        location, country = "Location unclear", ""
    # If region was only a code, location falls back to the country name.
    headline = readable_title({**e, "sources": presented_sources})
    # A merged/contaminated row can carry sources for entirely different
    # articles.  A source whose URL slug is a different story must not supply
    # attribution, corroboration, summary or image for this headline.
    coherent_sources = []
    for item in presented_sources:
        slug_headline = headline_from_url(item.get("url", ""))
        if slug_headline and not headlines_same_story(
                headline, slug_headline, location_a=location):
            continue
        coherent_sources.append(item)
    if coherent_sources:
        presented_sources = coherent_sources
        e["sources"] = presented_sources
    # Validate summary before it can drive category, sectors, geography,
    # scores or why-it-matters.  Contaminated copy is discarded outright.
    raw_summary_early = (e.get("summary") or "").strip()
    if raw_summary_early and not JARGON.search(raw_summary_early) and not e.get("is_demo"):
        if not summary_coherent(headline, raw_summary_early, location=location):
            e["summary"] = ""
    # Old coded rows often say "politics" for health/power stories because the
    # stored title was generic. Re-derive from the readable headline.
    derived_category = categorize(headline)
    if e.get("category") in ("politics", "world") and derived_category != "world":
        e["category"] = derived_category
    sectors = sorted(set(affected_sectors(f"{headline} {e.get('summary','')}")))
    if not sectors:
        sectors = {"energy": ["fuel_energy"], "economy": ["fx_currency"],
                   "conflict": ["security"], "disaster": ["weather_flooding"],
                   "health": ["health"], "politics": ["policy_government"],
                   "transport": ["imports_shipping"], "food": ["food_prices"]}.get(e.get("category"), [])
    e["affected_sectors"] = sectors
    # Some foreign articles were geocoded only to "Nigeria" with no Nigerian
    # place or subject in the headline. Do not present that as close to home.
    nigeria_terms = ("nigeria", "nigerian", "lagos", "abuja", "kaduna", "kano",
                     "ibadan", "enugu", "port harcourt", "naira", "boko haram",
                     "lokoja", "benue", "borno", "maiduguri", "jos", "owerri",
                     "sokoto", "nasarawa", "jigawa", "edo", "ondo", "osun",
                     "cbn", "inec", "nnpc", "aedc", "dangote", "endsars",
                     "federal government", "national assembly", "supreme court")
    evidence_text = f"{headline} {e.get('summary', '')}".lower()
    if (location == "Nigeria" and not e.get("is_demo")
            and not any(t in evidence_text for t in nigeria_terms)):
        # A generic Nigeria label with no Nigerian subject/place in the story
        # is a publisher/feed default, not evidence.  locate_event may still
        # find explicit foreign geography in the headline (e.g. Cuba); if it
        # cannot, the story stays unlocated and off the globe.
        e["nigeria_impact"] = min(float(e.get("nigeria_impact") or 0), 4.5)
        e["rank_score"] = min(float(e.get("rank_score") or 0), 3.5)
        e["location_uncertain"] = True
    geo = locate_event(headline=headline, summary=e.get("summary", ""), country=country,
                       location=location, latitude=e.get("latitude"), longitude=e.get("longitude"))
    if e.get("location_uncertain") and geo["country"] in {"", "Nigeria"}:
        geo = {**geo, "latitude": None, "longitude": None, "country": "", "continent": "World",
               "location_precision": "unknown"}
        location = "Location unclear"
        country = ""
    elif geo["country"] and geo["country"] != country:
        # Explicit foreign geography beats the stored/publisher country in
        # labels as well as coordinates.
        country = geo["country"]
        location = geo["country"]
        e["location_uncertain"] = False
    e["latitude"], e["longitude"] = geo["latitude"], geo["longitude"]
    e["continent"] = geo["continent"]
    e["location_precision"] = geo["location_precision"]
    if geo["country"] and not country:
        country = geo["country"]
    publisher_names = _publisher_names(presented_sources)
    publisher_count = len(publisher_names)
    # Corroboration is independent publishers, not coded mentions of one article.
    official = any(n in {"USGS", "NASA EONET", "NASA"} for n in publisher_names)
    if official:
        e["confidence"] = max(float(e.get("confidence") or 0), 0.92)
    elif publisher_count >= 3:
        e["confidence"] = max(float(e.get("confidence") or 0), 0.86)
    elif publisher_count == 2:
        e["confidence"] = max(float(e.get("confidence") or 0), 0.76)
    elif publisher_count == 1:
        e["confidence"] = min(max(float(e.get("confidence") or 0), 0.52), 0.68)
    status, status_note = status_for({**e, "headline": headline}, publisher_names)
    if e.get("location_uncertain"):
        status_note += " The feed placed this story in Nigeria, but the headline does not support that location."
    publisher = publisher_names[0] if publisher_names else "the source"
    raw_summary = (e.get("summary") or "").strip()
    # Guard against contaminated merged rows: a summary must demonstrably
    # belong to this headline (shared subject/entity/place/number/topic),
    # not merely avoid a number/border contradiction.  Owerri crash +
    # Wike/Abuja summary and Kaduna + Lake Chad summary are discarded.
    if raw_summary and not JARGON.search(raw_summary) and not e.get("is_demo"):
        if not summary_coherent(headline, raw_summary, location=location):
            raw_summary = ""
    raw_summary = re.sub(r"\s*Details are provisional until stronger confirmation arrives\.?$", "", raw_summary)
    raw_summary = re.sub(r"\s*The post .*? appeared first on .*?$", "", raw_summary, flags=re.I|re.S).strip()
    raw_summary = re.sub(r"\s*Read More:.*$", "", raw_summary, flags=re.I|re.S).strip()
    if len(raw_summary) > 340:
        cut = raw_summary[:340]
        raw_summary = cut[:cut.rfind(".") + 1] if "." in cut[180:] else cut.rsplit(" ", 1)[0] + "."
    if raw_summary and not JARGON.search(raw_summary) and not e.get("is_demo"):
        what = raw_summary
        # A bare quote is not a summary; anchor it to the reported fact.
        if what[:1] in {'"', "“"} and headline.lower() not in what.lower():
            what = f"{headline}. {what}"
        # USGS summaries repeat the title; replace with a plain sentence.
        if re.match(r"^M\s*\d", what) or what.lower() in headline.lower():
            what = f"{publisher} recorded this event near {location}."
    elif e.get("is_demo"):
        what = "Example event used to show the layout when live reporting cannot be loaded."
    else:
        what = f"{publisher} reports: {headline}." if headline else f"{publisher} reports a new development."
        if location not in ("Location not specified", "Location unclear") and location.lower() not in headline.lower():
            what += f" The reported location is {location}."

    e["severity"], e["nigeria_impact"] = calibrate_scores(
        headline=headline, summary=what, category=e.get("category", "world"),
        severity=float(e.get("severity") or 0), nigeria_impact=float(e.get("nigeria_impact") or 0))
    scope, scope_reason, editorial_why = editorial_scope(
        headline=headline, summary=what, category=e.get("category", "world"),
        country=country, location=location, publisher=publisher,
        source=str(e.get("source", "")), severity=float(e.get("severity") or 0),
        nigeria_impact=float(e.get("nigeria_impact") or 0), is_demo=bool(e.get("is_demo")),
        mentions=int(e.get("mentions") or 1))
    if scope == "main":
        why = editorial_why
    elif scope == "world" and scope_reason.startswith("global"):
        why = editorial_why
    else:
        why = ("World Watch item: no direct Nigeria consequence has been established, "
               "so it is kept out of the main briefing.")
    watch = specific_watch(headline=headline, summary=what,
                           category=e.get("category", "world"), location=location)
    unconfirmed = specific_unknowns(headline=headline, category=e.get("category", "world"),
                                    publisher_count=publisher_count, official=official)
    if e.get("is_demo"):
        unconfirmed = "This is an example, not a live report."
    # Editorial rank: consequence first, corroboration helps, World Watch sinks.
    try:
        occurred_dt = datetime.fromisoformat(str(e.get("occurred_at", "")).replace("Z", "+00:00"))
        age_h = max(0.0, (datetime.now(timezone.utc) - occurred_dt).total_seconds() / 3600)
    except Exception:
        age_h = 72.0
    freshness = max(0.25, 1.0 - age_h / 96.0)
    e["rank_score"] = round((float(e.get("nigeria_impact") or 0) * 0.52 +
                             float(e.get("severity") or 0) * 0.30 +
                             float(e.get("confidence") or 0) * 1.0 +
                             min(publisher_count, 3) * 0.2) * freshness, 3)
    if scope == "world":
        e["rank_score"] = round(e["rank_score"] * 0.45, 3)
    elif scope == "exclude":
        e["rank_score"] = round(e["rank_score"] * 0.1, 3)

    image = event_image({**e, "publisher_names": publisher_names},
                        headline=headline, location=location)
    impact = float(e.get("nigeria_impact") or 0)
    severity = float(e.get("severity") or 0)
    confidence = float(e.get("confidence") or 0)
    e.update({
        "headline": headline,
        "title": headline,
        "country_label": country or location,
        "country": country or e.get("country", ""),
        "location_label": location,
        "region": location,
        "category_label": CATEGORY_LABELS.get(e.get("category", "world"), "World"),
        "plain_summary": what,
        "summary": what,
        "what_happened": what,
        "why_nigeria": why,
        "why_it_matters": why,
        "what_is_unconfirmed": unconfirmed,
        "watch_next_plain": watch,
        "watch_next": watch,
        "status_label": status,
        "status_note": status_note,
        "affected_sector_labels": [SECTOR_LABELS.get(s, s.replace("_", " ")) for s in sectors],
        "assessment": {
            "nigeria_impact": {"value": impact, "label": score_label(impact),
                               "meaning": "How much this could matter for people, prices, safety or services in Nigeria."},
            "severity": {"value": severity, "label": score_label(severity),
                         "meaning": "How serious the event itself appears to be, wherever it happened."},
            "confidence": {"value": confidence, "label": confidence_label(confidence),
                           "meaning": "Based on official records and independent publishers reporting the same story, not on repeated copies of one article."},
        },
        "impact_label": score_label(impact),
        "severity_label": score_label(severity),
        "confidence_label_plain": confidence_label(confidence),
        "source_label": ", ".join(publisher_names[:3]) if publisher_names else publisher,
        "publisher_names": publisher_names,
        "publisher_count": publisher_count,
        "reporting_label": status,
        "briefing_scope": scope,
        "briefing_reason": scope_reason,
        **timestamp_fields(e, presented_sources),
        "editorial_why": why,
        **image,
    })
    # Timeline notes in plain English.
    timeline = []
    for item in e.get("timeline") or []:
        note = str(item.get("note", ""))
        note = note.replace("First detected via GDELT", "First picked up from news reporting")
        note = note.replace("Update via GDELT", "Another related news signal was grouped into this story")
        note = re.sub(r"First detected via (.+)", r"First recorded by \1", note)
        note = re.sub(r"Update via (.+)", r"Update recorded by \1", note)
        timeline.append({**item, "note": note})
    e["timeline"] = timeline
    return e


def story_identity(event: dict) -> str:
    """Identity used to merge coded rows that are really one story."""
    sources = event.get("sources") or []
    urls = [s.get("url", "") for s in sources if s.get("url")]
    if event.get("url"):
        urls.append(event["url"])
    for url in urls:
        parsed = urlparse(url)
        path = re.sub(r"/+$", "", parsed.path.lower())
        if parsed.netloc and len(path) > 12:
            # Same article = same story, even if coded as fight/assault/etc.
            return f"url:{parsed.netloc.lower().removeprefix('www.')}{path}"
    headline = readable_title(event).lower()
    tokens = [t for t in re.findall(r"[a-z0-9]+", headline)
              if t not in {"reported", "report", "the", "a", "an", "in", "on", "of", "to"}]
    location = clean_location(event.get("region", ""), event.get("country", "")).lower()
    day = str(event.get("occurred_at", ""))[:10]
    return "story:" + "|".join([" ".join(sorted(set(tokens))[:10]), location, day])


def _parse_dt(value: str):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None



_SIM_STOP = {"the","a","an","in","on","of","to","and","for","with","at","by","from",
             "after","over","as","is","are","was","were","says","say","said",
             "reported","reports","report","nigeria","nigerian","new","latest"}
_SIM_GENERIC = {"nigeria","lagos","abuja","crash","deaths","attack","election",
                "government","police","court","budget","fever","outage","inec",
                "pvc","governor","signs","billion","appeal","presidential",
                "collection","deadline","extends","2027","concert","fatal"}
_SIM_STATES = {"benue","nasarawa","kebbi","kaduna","kano","lagos","abuja","plateau",
               "bauchi","borno","katsina","sokoto","jigawa","zamfara","taraba"}
_ENTITY_RE = re.compile(r"\b[A-Z][A-Za-z0-9]{2,}\b|\b[A-Z]{2,}\b")
_MAGNITUDE_RE = re.compile(r"magnitude\s+(\d+(?:\.\d+)?)")

def _story_tokens(event: dict) -> set[str]:
    text = f"{event.get('headline') or event.get('title','')} {event.get('location_label') or event.get('region','')}"
    return {t for t in re.findall(r"[a-z0-9]+", text.lower())
            if t not in _SIM_STOP and len(t) > 2}

def _story_features(event: dict) -> dict:
    """Everything _same_story needs, computed once per event.

    The pair loop previously recomputed identity (URL parsing), tokens,
    entities and country for every one of O(n^2) pairs.
    """
    headline = str(event.get("headline") or event.get("title", ""))
    location = str(event.get("location_label") or event.get("region", ""))
    tokens = _story_tokens(event)
    entity_text = f"{headline} {event.get('plain_summary') or event.get('summary','')}"
    entities = {w.lower() for w in _ENTITY_RE.findall(entity_text)
                if w.lower() not in _SIM_GENERIC}
    magnitude = _MAGNITUDE_RE.search(headline.lower())
    return {
        "identity": story_identity(event),
        "tokens": tokens,
        "numbers": {t for t in tokens if any(c.isdigit() for c in t)},
        "states": tokens & _SIM_STATES,
        "entities": entities,
        "country": country_name(event.get("country_label") or event.get("country", "")),
        "headline_lower": headline.lower(),
        "text_lower": f"{headline} {location}".lower(),
        "occurred": _parse_dt(event.get("occurred_at", "")),
        "magnitude": magnitude.group(1) if magnitude else None,
    }

def _same_story(a: dict, b: dict, fa: dict | None = None, fb: dict | None = None) -> bool:
    """Cross-publisher corroboration match.

    Same article always matches.  Different publishers match when headlines
    share a strong token core (including numbers/places) within 72 hours.
    Distinct earthquakes with different magnitudes never merge.
    """
    fa = fa or _story_features(a)
    fb = fb or _story_features(b)
    if fa["identity"] == fb["identity"]:
        return True
    # Different explicit countries are different stories, however similar the
    # violence vocabulary.  The narrow exception is a shared border place
    # (e.g. Lake Chad reported from Nigeria and Cameroon).
    country_a, country_b = fa["country"], fb["country"]
    if country_a and country_b and country_a != country_b:
        shared_border_place = any(place in fa["text_lower"] and place in fb["text_lower"]
                                  for place in ("lake chad", "border", "frontier"))
        west_africa = {"Nigeria", "Cameroon", "Chad", "Niger", "Benin"}
        if not (shared_border_place and country_a in west_africa and country_b in west_africa):
            return False
    da, db = fa["occurred"], fb["occurred"]
    if da and db and abs((da - db).total_seconds()) > 72 * 3600:
        return False
    ha, hb = fa["headline_lower"], fb["headline_lower"]
    if "earthquake" in ha and "earthquake" in hb:
        if fa["magnitude"] and fb["magnitude"] and fa["magnitude"] != fb["magnitude"]:
            return False
    # Cross-publisher merging requires strong headline agreement: shared
    # distinctive subject plus entity/place/number/topic anchors.  Same
    # publisher, same country, vague politics/transport/security vocabulary
    # or a shared institution never merges different stories.
    return headlines_same_story(
        a.get("headline") or a.get("title", ""),
        b.get("headline") or b.get("title", ""),
        location_a=a.get("location_label") or a.get("region", ""),
        location_b=b.get("location_label") or b.get("region", ""))


def _candidate_pairs(features: list[dict]) -> set[tuple[int, int]]:
    """Blocking: only pairs that could possibly be the same story.

    A true match needs the same article identity, or >=2 shared headline
    tokens, or a shared named entity with violence vocabulary.  Indexing
    tokens/entities/identity turns O(n^2) comparisons into near-linear
    candidate generation.  Very common tokens (in >60 events) are skipped
    as blockers: corroboration always shares a rarer place/name/number
    token or entity as well.
    """
    pairs: set[tuple[int, int]] = set()
    by_identity: dict[str, list[int]] = {}
    for i, f in enumerate(features):
        by_identity.setdefault(f["identity"], []).append(i)
    for group in by_identity.values():
        for x in range(len(group)):
            for y in range(x + 1, len(group)):
                pairs.add((group[x], group[y]))
    for key in ("tokens", "entities"):
        postings: dict[str, list[int]] = {}
        for i, f in enumerate(features):
            for token in f[key]:
                postings.setdefault(token, []).append(i)
        shared_counts: dict[tuple[int, int], int] = {}
        for group in postings.values():
            if len(group) > 60:
                continue
            for x in range(len(group)):
                for y in range(x + 1, len(group)):
                    pair = (group[x], group[y])
                    shared_counts[pair] = shared_counts.get(pair, 0) + 1
        if key == "tokens":
            pairs.update(pair for pair, count in shared_counts.items() if count >= 2)
        else:
            # One shared entity can matter (entity + violence rule).
            pairs.update(shared_counts)
    return pairs


def merge_presented(events: list[dict]) -> list[dict]:
    """Merge duplicates and corroborating reports into one briefing item.

    Same-article coded rows and similar stories from different publishers
    become one event with combined publisher names, sources and timeline.
    """
    presented = [present_event(raw) for raw in events]
    features = [_story_features(e) for e in presented]
    parent = list(range(len(presented)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    def union(x, y):
        rx, ry = find(x), find(y)
        if rx != ry: parent[ry] = rx
    for i, j in _candidate_pairs(features):
        if _same_story(presented[i], presented[j], features[i], features[j]):
            union(i, j)
    groups: dict[int, list[dict]] = {}
    order: list[int] = []
    for i, event in enumerate(presented):
        root = find(i)
        if root not in groups:
            groups[root] = []; order.append(root)
        groups[root].append(event)

    out = []
    for root in order:
        group = groups[root]
        if len(group) == 1:
            # Already fully presented; re-presenting singletons doubled cost.
            out.append(group[0])
            continue
        # Base: main scope first, then strongest rank, then richest summary.
        group.sort(key=lambda e: (e.get("briefing_scope") == "main",
                                  float(e.get("rank_score") or 0),
                                  len(e.get("plain_summary", ""))), reverse=True)
        cur = deepcopy(group[0])
        all_sources, seen = [], set()
        for e in group:
            for source in e["sources"]:
                key = (source.get("url") or "", source.get("publisher") or source.get("name", ""))
                if key not in seen:
                    all_sources.append(source); seen.add(key)
        cur["sources"] = all_sources
        # Richest factual summary wins; clearest headline wins.
        richest = max(group, key=lambda e: len(e.get("plain_summary", "")))
        # Never borrow a summary across headlines unless it is coherent with
        # the chosen headline itself.
        summary_compatible = summary_coherent(
            cur.get("headline", ""), richest.get("plain_summary", ""),
            location=cur.get("location_label") or cur.get("region", ""))
        if summary_compatible and len(richest["plain_summary"]) > len(cur["plain_summary"]) + 30:
            cur["plain_summary"] = cur["summary"] = cur["what_happened"] = richest["plain_summary"]
        for field in ("severity", "nigeria_impact", "confidence"):
            cur[field] = max(float(e.get(field) or 0) for e in group)
        cur["mentions"] = sum(int(e.get("mentions") or 0) for e in group)
        cur["source_count"] = len(all_sources)
        timeline, notes = [], set()
        for e in group:
            for item in e["timeline"]:
                key = (item.get("at"), item.get("note"))
                if key not in notes:
                    timeline.append(item); notes.add(key)
        cur["timeline"] = sorted(timeline, key=lambda t: str(t.get("at", "")))
        cur["first_seen_at"] = min(str(e.get("first_seen_at") or e.get("occurred_at", "")) for e in group)
        cur["occurred_at"] = min(str(e.get("occurred_at", "")) for e in group)
        cur["last_seen_at"] = max(str(e.get("last_seen_at") or e.get("occurred_at", "")) for e in group)
        pubs=[str(e.get("published_at")) for e in group if e.get("published_at")]
        upds=[str(e.get("source_updated_at") or e.get("updated_at")) for e in group if e.get("source_updated_at") or e.get("updated_at")]
        if pubs: cur["published_at"]=min(pubs)
        if upds: cur["source_updated_at"]=max(upds)
        # Re-present with every publisher attached: status/confidence/scope refresh.
        refreshed = present_event(cur)
        refreshed["id"] = cur["id"]
        refreshed["timeline"] = cur["timeline"]
        refreshed["mentions"] = cur["mentions"]
        out.append(refreshed)
    return out
