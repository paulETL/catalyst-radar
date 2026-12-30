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
from datetime import datetime
from urllib.parse import unquote, urlparse

from .scoring import affected_sectors, categorize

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
    "cdispatch.com": "Columbus Dispatch",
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
    impact = float(event.get("nigeria_impact") or 0)
    category = event.get("category", "world")
    phrase = _sector_phrase(sectors)
    if country == "Nigeria" or impact >= 8.5:
        return (f"This is close to home. It could affect {phrase} in Nigeria, "
                "so it is worth following closely.")
    if impact >= 7:
        return (f"Nigeria could feel this through {phrase}. "
                "The effect depends on whether the situation grows or settles.")
    if impact >= 4.5:
        return (f"There is no direct hit to Nigeria yet, but {phrase} could be "
                "affected if this escalates or lasts.")
    if category == "disaster":
        return ("No direct effect on Nigeria is expected from what is known so far. "
                "It is being tracked in case the damage or knock-on effects grow.")
    return ("No direct effect on Nigeria is clear yet. It is on the radar in case "
            f"it begins to affect {phrase}.")


def plain_watch(event: dict) -> str:
    table = {
        "energy": "Watch fuel prices, supply news and any official Nigerian response over the next few days.",
        "economy": "Watch the naira, prices in markets and any statement from the Central Bank or government.",
        "conflict": "Watch for official confirmation, casualty figures that can be verified, and whether violence spreads to nearby communities.",
        "disaster": "Watch for confirmed damage, people displaced, aid efforts and any second hazard such as flooding or aftershocks.",
        "health": "Watch confirmed case numbers, where the illness spreads next, and guidance from health officials.",
        "politics": "Watch what officials decide, whether protests or strikes grow, and how markets and the public react.",
        "transport": "Watch whether routes reopen, freight costs change, and Nigerian ports or airports feel delays.",
        "food": "Watch food prices, harvest news and whether imports become harder or more expensive.",
        "technology": "Watch whether services are restored and whether Nigerian users or providers are affected.",
    }
    return table.get(event.get("category", "world"),
                     "Watch for stronger confirmation, new official information and any clear effect on Nigeria.")


def status_for(event: dict) -> tuple[str, str]:
    sources = event.get("sources") or []
    names = " ".join(str(s.get("name", "")) for s in sources).lower()
    source = str(event.get("source", "")).lower()
    if event.get("is_demo"):
        return "Demo example", "This is an example shown only because live data could not be loaded."
    if "usgs" in names + source or "nasa" in names + source:
        return "Officially recorded", "This comes from an official monitoring feed, so the basic event is well supported. Damage and human impact may still be unclear."
    if float(event.get("confidence") or 0) >= 0.75 and int(event.get("source_count") or 1) > 1:
        return "Widely reported", "Several reports point the same way, but details can still change as officials and reporters verify them."
    return "Reported, not yet confirmed", "This is based on news reporting picked up by the radar. Treat details as provisional until stronger confirmation arrives."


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
    # If region was only a code, location falls back to the country name.
    headline = readable_title({**e, "sources": presented_sources})
    # Old coded rows often say "politics" for health/power stories because the
    # stored title was generic. Re-derive from the readable headline.
    derived_category = categorize(headline)
    if e.get("category") in ("politics", "world") and derived_category != "world":
        e["category"] = derived_category
    sectors = sorted(set(e.get("affected_sectors") or []) |
                     set(affected_sectors(f"{headline} {e.get('summary','')}")))
    if not sectors:
        sectors = {"energy": ["fuel_energy"], "economy": ["fx_currency"],
                   "conflict": ["security"], "disaster": ["weather_flooding"],
                   "health": ["health"], "politics": ["policy_government"],
                   "transport": ["imports_shipping"], "food": ["food_prices"]}.get(e.get("category"), [])
    e["affected_sectors"] = sectors
    # Some foreign articles were geocoded only to "Nigeria" with no Nigerian
    # place or subject in the headline. Do not present that as close to home.
    nigeria_terms = ("nigeria", "nigerian", "lagos", "abuja", "kaduna", "kano",
                     "ibadan", "enugu", "port harcourt", "naira", "boko haram")
    publisher0 = presented_sources[0]["publisher"] if presented_sources else ""
    nigerian_publishers = {"Premium Times", "Punch", "Vanguard", "ThisDay", "TheCable",
                           "Daily Post", "Sahara Reporters", "Channels TV"}
    if (location == "Nigeria" and publisher0 not in nigerian_publishers
            and not any(t in headline.lower() for t in nigeria_terms)):
        e["nigeria_impact"] = min(float(e.get("nigeria_impact") or 0), 4.5)
        e["rank_score"] = min(float(e.get("rank_score") or 0), 3.5)
        location = "Location unclear"
        country = ""
        e["location_uncertain"] = True
    status, status_note = status_for(e)
    if e.get("location_uncertain"):
        status_note += " The feed placed this story in Nigeria, but the headline does not support that location, so treat the location as unclear."
    publisher = presented_sources[0]["publisher"] if presented_sources else "the source"
    raw_summary = (e.get("summary") or "").strip()
    if raw_summary and not JARGON.search(raw_summary) and not e.get("is_demo"):
        what = raw_summary
        # USGS summaries repeat the title; replace with a plain sentence.
        if re.match(r"^M\s*\d", what) or what.lower() in headline.lower():
            what = f"{publisher} recorded this event near {location}."
    elif e.get("is_demo"):
        what = "Example event used to show the layout when live reporting cannot be loaded."
    else:
        what = f"{publisher} reports: {headline}." if headline else f"{publisher} reports a new development."
        if location not in ("Location not specified", "Location unclear") and location.lower() not in headline.lower():
            what += f" The reported location is {location}."

    why = plain_why(e, country, sectors)
    watch = plain_watch(e)
    if status.startswith("Reported"):
        unconfirmed = ("The full details are not yet confirmed. Numbers, responsibility and "
                       "the exact scale may change as more reporting comes in.")
    elif status == "Officially recorded":
        unconfirmed = ("The event itself is recorded by an official feed. Casualties, damage "
                       "and local impact may not be known yet.")
    elif status == "Widely reported":
        unconfirmed = "The broad picture is supported, but exact figures and responsibility may still be revised."
    else:
        unconfirmed = "This is not a live report."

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
                           "meaning": "How well supported the report is so far. It is not a guarantee that every detail is correct."},
        },
        "impact_label": score_label(impact),
        "severity_label": score_label(severity),
        "confidence_label_plain": confidence_label(confidence),
        "source_label": publisher,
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


def merge_presented(events: list[dict]) -> list[dict]:
    """Merge duplicate stored rows (same article/story) into one briefing item.

    This fixes already-deployed data at read time: three coded Lake Chad rows
    from one Premium Times article become one event with combined sources,
    timeline and the strongest assessment.
    """
    merged: dict[str, dict] = {}
    order: list[str] = []
    for raw in events:
        e = present_event(raw)
        key = story_identity(raw)
        if key not in merged:
            merged[key] = e
            order.append(key)
            continue
        cur = merged[key]
        # Keep the clearer headline / earlier first-seen, strongest scores.
        if len(e["headline"]) > len(cur["headline"]) and not _is_generic_title(e["headline"]):
            cur["headline"] = cur["title"] = e["headline"]
            cur["plain_summary"] = cur["summary"] = cur["what_happened"] = e["plain_summary"]
        for field in ("severity", "nigeria_impact", "rank_score", "confidence"):
            if float(e.get(field) or 0) > float(cur.get(field) or 0):
                cur[field] = e[field]
        cur["mentions"] = int(cur.get("mentions") or 0) + int(e.get("mentions") or 0)
        seen_urls = {s.get("url") for s in cur["sources"]}
        for s in e["sources"]:
            if s.get("url") not in seen_urls:
                cur["sources"].append(s); seen_urls.add(s.get("url"))
        cur["source_count"] = max(len(cur["sources"]), int(cur.get("source_count") or 1))
        notes = {(t.get("at"), t.get("note")) for t in cur["timeline"]}
        for t in e["timeline"]:
            if (t.get("at"), t.get("note")) not in notes:
                cur["timeline"].append(t)
        cur["timeline"].sort(key=lambda t: str(t.get("at", "")))
        for field in ("first_seen_at", "occurred_at"):
            if str(e.get(field, "")) < str(cur.get(field, "")):
                cur[field] = e[field]
        if str(e.get("last_seen_at", "")) > str(cur.get("last_seen_at", "")):
            cur["last_seen_at"] = e["last_seen_at"]
        # Re-derive assessment labels after taking strongest scores.
        refreshed = present_event(cur)
        for field in ("assessment", "impact_label", "severity_label",
                      "confidence_label_plain", "status_label", "status_note",
                      "why_nigeria", "why_it_matters"):
            cur[field] = refreshed[field]
    return [merged[k] for k in order]
