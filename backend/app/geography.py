"""Small offline gazetteer for the worldwide globe.

RSS stories rarely carry coordinates.  This module places a story from its
named city/state/country so the globe can show worldwide coverage without a
paid geocoding service.  Coordinates are representative points, not claims
that an event happened at an exact address; ``location_precision`` says so.
"""
from __future__ import annotations

import re

# name -> (latitude, longitude, continent)
COUNTRIES: dict[str, tuple[float, float, str]] = {
    "Nigeria": (9.08, 8.68, "Africa"), "Cameroon": (5.69, 12.35, "Africa"),
    "Niger": (17.61, 8.08, "Africa"), "Chad": (15.45, 18.73, "Africa"),
    "Benin": (9.31, 2.62, "Africa"), "Ghana": (7.95, -1.21, "Africa"),
    "Mali": (17.61, -4.0, "Africa"), "Burkina Faso": (12.24, -1.68, "Africa"),
    "Togo": (8.62, 0.82, "Africa"), "Senegal": (14.50, -14.45, "Africa"),
    "Guinea": (9.95, -11.70, "Africa"), "Sierra Leone": (8.46, -11.78, "Africa"),
    "Liberia": (6.43, -9.43, "Africa"), "Ivory Coast": (7.54, -5.55, "Africa"),
    "Côte d'Ivoire": (7.54, -5.55, "Africa"), "Libya": (26.34, 17.23, "Africa"),
    "Egypt": (26.82, 30.80, "Africa"), "Sudan": (12.86, 30.22, "Africa"),
    "South Sudan": (6.88, 31.31, "Africa"), "Ethiopia": (9.15, 40.49, "Africa"),
    "Kenya": (0.02, 37.91, "Africa"), "Somalia": (5.15, 46.20, "Africa"),
    "South Africa": (-30.56, 22.94, "Africa"), "Angola": (-12.30, 17.87, "Africa"),
    "Algeria": (28.03, 1.66, "Africa"), "Morocco": (31.79, -7.09, "Africa"),
    "Tunisia": (33.89, 9.56, "Africa"), "Tanzania": (-6.37, 34.89, "Africa"),
    "Uganda": (1.37, 32.29, "Africa"), "Rwanda": (-1.94, 29.87, "Africa"),
    "Mozambique": (-17.27, 35.53, "Africa"), "Zambia": (-13.13, 27.85, "Africa"),
    "Zimbabwe": (-19.02, 29.15, "Africa"), "Botswana": (-22.33, 24.68, "Africa"),
    "Namibia": (-22.96, 18.49, "Africa"), "Madagascar": (-18.77, 46.87, "Africa"),
    "Democratic Republic of the Congo": (-4.04, 21.76, "Africa"),
    "Congo": (-0.23, 15.83, "Africa"), "Gabon": (-0.80, 11.61, "Africa"),
    "Central African Republic": (6.61, 20.94, "Africa"),
    "Eritrea": (15.18, 39.78, "Africa"), "Djibouti": (11.59, 43.15, "Africa"),
    "Mauritania": (21.01, -10.94, "Africa"), "Gambia": (13.44, -15.31, "Africa"),
    "Guinea-Bissau": (11.80, -15.18, "Africa"), "Equatorial Guinea": (1.65, 10.27, "Africa"),
    "United Kingdom": (54.0, -2.55, "Europe"), "Ireland": (53.41, -8.24, "Europe"),
    "France": (46.60, 2.45, "Europe"), "Germany": (51.16, 10.45, "Europe"),
    "Italy": (42.83, 12.83, "Europe"), "Spain": (40.21, -3.57, "Europe"),
    "Portugal": (39.56, -7.85, "Europe"), "Netherlands": (52.24, 5.28, "Europe"),
    "Belgium": (50.64, 4.67, "Europe"), "Switzerland": (46.82, 8.23, "Europe"),
    "Austria": (47.59, 14.12, "Europe"), "Poland": (51.92, 19.15, "Europe"),
    "Ukraine": (48.38, 31.17, "Europe"), "Russia": (61.52, 105.32, "Europe"),
    "Belarus": (53.71, 27.95, "Europe"), "Romania": (45.94, 24.97, "Europe"),
    "Greece": (39.07, 21.82, "Europe"), "Sweden": (62.20, 15.0, "Europe"),
    "Norway": (60.47, 8.47, "Europe"), "Finland": (63.25, 25.92, "Europe"),
    "Denmark": (56.26, 9.50, "Europe"), "Czechia": (49.82, 15.47, "Europe"),
    "Hungary": (47.16, 19.50, "Europe"), "Serbia": (44.02, 20.80, "Europe"),
    "Croatia": (45.10, 15.20, "Europe"), "Bulgaria": (42.73, 25.49, "Europe"),
    "Türkiye": (38.96, 35.24, "Asia"), "Turkey": (38.96, 35.24, "Asia"),
    "Israel": (31.05, 34.85, "Asia"), "Gaza": (31.35, 34.31, "Asia"),
    "Palestine": (31.95, 35.30, "Asia"), "West Bank": (31.95, 35.30, "Asia"),
    "Lebanon": (33.85, 35.86, "Asia"), "Syria": (34.80, 38.99, "Asia"),
    "Jordan": (31.17, 36.35, "Asia"), "Iran": (32.43, 53.69, "Asia"),
    "Iraq": (33.22, 43.68, "Asia"), "Saudi Arabia": (24.63, 45.08, "Asia"),
    "United Arab Emirates": (24.23, 53.85, "Asia"), "Qatar": (25.35, 51.18, "Asia"),
    "Kuwait": (29.31, 47.48, "Asia"), "Yemen": (15.55, 47.57, "Asia"),
    "Oman": (21.47, 55.98, "Asia"), "Afghanistan": (33.94, 67.71, "Asia"),
    "Pakistan": (30.38, 69.35, "Asia"), "India": (21.13, 78.38, "Asia"),
    "Bangladesh": (23.68, 90.36, "Asia"), "Nepal": (28.39, 84.09, "Asia"),
    "Sri Lanka": (7.87, 80.77, "Asia"), "Myanmar": (21.92, 95.96, "Asia"),
    "Thailand": (15.87, 100.99, "Asia"), "Vietnam": (14.06, 108.28, "Asia"),
    "Cambodia": (12.57, 104.99, "Asia"), "Malaysia": (4.21, 101.98, "Asia"),
    "Singapore": (1.35, 103.82, "Asia"), "Indonesia": (-0.79, 113.92, "Asia"),
    "Philippines": (12.88, 121.77, "Asia"), "China": (35.86, 104.20, "Asia"),
    "Japan": (36.20, 138.25, "Asia"), "South Korea": (36.50, 127.87, "Asia"),
    "North Korea": (40.34, 127.51, "Asia"), "Taiwan": (23.70, 120.96, "Asia"),
    "Mongolia": (46.86, 103.85, "Asia"), "Kazakhstan": (48.02, 66.92, "Asia"),
    "Uzbekistan": (41.38, 64.59, "Asia"), "Georgia": (42.32, 43.69, "Asia"),
    "Armenia": (40.14, 44.95, "Asia"), "Azerbaijan": (40.14, 47.58, "Asia"),
    "United States": (39.83, -98.58, "North America"),
    "Canada": (56.13, -106.35, "North America"), "Mexico": (23.63, -102.55, "North America"),
    "Guatemala": (15.50, -90.25, "North America"), "Honduras": (15.20, -86.24, "North America"),
    "El Salvador": (13.79, -88.90, "North America"), "Nicaragua": (12.87, -85.21, "North America"),
    "Costa Rica": (9.75, -83.75, "North America"), "Panama": (8.54, -80.78, "North America"),
    "Cuba": (21.52, -77.78, "North America"), "Haiti": (18.97, -72.29, "North America"),
    "Dominican Republic": (18.74, -70.16, "North America"),
    "Jamaica": (18.11, -77.30, "North America"), "Greenland": (71.71, -42.60, "North America"),
    "Brazil": (-14.24, -51.93, "South America"), "Argentina": (-38.42, -63.62, "South America"),
    "Chile": (-35.68, -71.54, "South America"), "Peru": (-9.19, -75.02, "South America"),
    "Colombia": (4.57, -74.30, "South America"), "Venezuela": (6.42, -66.59, "South America"),
    "Ecuador": (-1.83, -78.18, "South America"), "Bolivia": (-16.29, -63.59, "South America"),
    "Paraguay": (-23.44, -58.44, "South America"), "Uruguay": (-32.52, -55.77, "South America"),
    "Guyana": (4.86, -58.93, "South America"), "Suriname": (3.92, -56.03, "South America"),
    "Australia": (-25.27, 133.78, "Oceania"), "New Zealand": (-40.90, 174.89, "Oceania"),
    "Papua New Guinea": (-6.31, 143.96, "Oceania"), "Fiji": (-17.68, 178.07, "Oceania"),
    "Solomon Islands": (-9.65, 160.16, "Oceania"), "Vanuatu": (-15.38, 166.96, "Oceania"),
    "Antarctica": (-82.86, 135.0, "Antarctica"),
}

# Nigerian states/cities and major world cities: (lat, lon, country)
PLACES: dict[str, tuple[float, float, str]] = {
    "Lagos": (6.52, 3.37, "Nigeria"), "Abuja": (9.06, 7.49, "Nigeria"),
    "Federal Capital Territory": (9.06, 7.49, "Nigeria"), "FCT": (9.06, 7.49, "Nigeria"),
    "Kaduna": (10.52, 7.44, "Nigeria"), "Kafanchan": (9.58, 8.30, "Nigeria"),
    "Southern Kaduna": (9.85, 8.10, "Nigeria"), "Kano": (12.00, 8.52, "Nigeria"),
    "Ibadan": (7.38, 3.95, "Nigeria"), "Enugu": (6.52, 7.51, "Nigeria"),
    "Port Harcourt": (5.02, 6.97, "Nigeria"), "Benue": (7.19, 8.13, "Nigeria"),
    "Makurdi": (7.73, 8.54, "Nigeria"), "Otukpo": (7.19, 8.13, "Nigeria"),
    "Jigawa": (12.23, 9.56, "Nigeria"), "Dutse": (11.76, 9.34, "Nigeria"),
    "Sokoto": (13.06, 5.25, "Nigeria"), "Nasarawa": (8.54, 8.32, "Nigeria"),
    "Lafia": (8.49, 8.52, "Nigeria"), "Owerri": (5.48, 7.03, "Nigeria"),
    "Imo": (5.49, 7.03, "Nigeria"), "Abia": (5.45, 7.52, "Nigeria"),
    "Anambra": (6.22, 7.07, "Nigeria"), "Awka": (6.21, 7.07, "Nigeria"),
    "Delta": (5.53, 5.90, "Nigeria"), "Asaba": (6.20, 6.73, "Nigeria"),
    "Edo": (6.63, 5.93, "Nigeria"), "Benin City": (6.34, 5.60, "Nigeria"),
    "Ekpoma": (6.75, 6.13, "Nigeria"), "Ondo": (7.10, 5.05, "Nigeria"),
    "Akure": (7.25, 5.20, "Nigeria"), "Osun": (7.63, 4.52, "Nigeria"),
    "Osogbo": (7.77, 4.56, "Nigeria"), "Oyo": (7.85, 3.93, "Nigeria"),
    "Kwara": (8.97, 4.39, "Nigeria"), "Ilorin": (8.50, 4.54, "Nigeria"),
    "Kogi": (7.80, 6.74, "Nigeria"), "Lokoja": (7.80, 6.74, "Nigeria"),
    "Niger State": (9.93, 5.60, "Nigeria"), "Minna": (9.61, 6.56, "Nigeria"),
    "Plateau": (9.22, 9.52, "Nigeria"), "Jos": (9.93, 8.89, "Nigeria"),
    "Bauchi": (10.32, 9.84, "Nigeria"), "Borno": (11.88, 13.15, "Nigeria"),
    "Maiduguri": (11.83, 13.15, "Nigeria"), "Adamawa": (9.33, 12.40, "Nigeria"),
    "Yola": (9.20, 12.48, "Nigeria"), "Taraba": (8.00, 10.77, "Nigeria"),
    "Jalingo": (8.89, 11.36, "Nigeria"), "Yobe": (12.29, 11.44, "Nigeria"),
    "Damaturu": (11.75, 11.97, "Nigeria"), "Zamfara": (12.17, 6.66, "Nigeria"),
    "Gusau": (12.17, 6.66, "Nigeria"), "Katsina": (12.99, 7.60, "Nigeria"),
    "Kebbi": (11.49, 4.20, "Nigeria"), "Birnin Kebbi": (12.45, 4.20, "Nigeria"),
    "Gombe": (10.29, 11.17, "Nigeria"), "Cross River": (5.87, 8.60, "Nigeria"),
    "Calabar": (4.98, 8.34, "Nigeria"), "Akwa Ibom": (5.01, 7.85, "Nigeria"),
    "Uyo": (5.04, 7.93, "Nigeria"), "Bayelsa": (4.77, 6.07, "Nigeria"),
    "Yenagoa": (4.93, 6.26, "Nigeria"), "Ebonyi": (6.26, 8.01, "Nigeria"),
    "Ekiti": (7.72, 5.31, "Nigeria"), "Ado Ekiti": (7.62, 5.22, "Nigeria"),
    "Ogun": (7.00, 3.35, "Nigeria"), "Abeokuta": (7.15, 3.35, "Nigeria"),
    "Rivers": (4.85, 6.90, "Nigeria"), "Lake Chad": (13.10, 14.50, "Nigeria"),
    "Niger Delta": (5.30, 6.40, "Nigeria"),
    "London": (51.51, -0.13, "United Kingdom"), "Paris": (48.86, 2.35, "France"),
    "Berlin": (52.52, 13.41, "Germany"), "Madrid": (40.42, -3.70, "Spain"),
    "Rome": (41.90, 12.50, "Italy"), "Kyiv": (50.45, 30.52, "Ukraine"),
    "Kiev": (50.45, 30.52, "Ukraine"), "Moscow": (55.76, 37.62, "Russia"),
    "Istanbul": (41.01, 28.98, "Türkiye"), "Ankara": (39.93, 32.86, "Türkiye"),
    "Jerusalem": (31.77, 35.21, "Israel"), "Tel Aviv": (32.09, 34.78, "Israel"),
    "Beirut": (33.89, 35.50, "Lebanon"), "Damascus": (33.51, 36.29, "Syria"),
    "Tehran": (35.69, 51.39, "Iran"), "Baghdad": (33.31, 44.36, "Iraq"),
    "Riyadh": (24.71, 46.68, "Saudi Arabia"), "Dubai": (25.20, 55.27, "United Arab Emirates"),
    "Doha": (25.29, 51.53, "Qatar"), "Cairo": (30.04, 31.24, "Egypt"),
    "Tripoli": (32.90, 13.19, "Libya"), "Khartoum": (15.50, 32.56, "Sudan"),
    "Addis Ababa": (8.98, 38.76, "Ethiopia"), "Nairobi": (-1.29, 36.82, "Kenya"),
    "Mogadishu": (2.05, 45.32, "Somalia"), "Johannesburg": (-26.20, 28.05, "South Africa"),
    "Cape Town": (-33.93, 18.42, "South Africa"), "Accra": (5.60, -0.19, "Ghana"),
    "Abidjan": (5.36, -4.01, "Ivory Coast"), "Dakar": (14.72, -17.47, "Senegal"),
    "Bamako": (12.64, -8.00, "Mali"), "Ouagadougou": (12.37, -1.52, "Burkina Faso"),
    "Niamey": (13.51, 2.11, "Niger"), "Yaoundé": (3.85, 11.50, "Cameroon"),
    "Yaounde": (3.85, 11.50, "Cameroon"), "Douala": (4.05, 9.77, "Cameroon"),
    "N'Djamena": (12.13, 15.04, "Chad"), "Algiers": (36.75, 3.06, "Algeria"),
    "Tunis": (36.81, 10.18, "Tunisia"), "Rabat": (33.97, -6.85, "Morocco"),
    "Kabul": (34.53, 69.17, "Afghanistan"), "Islamabad": (33.73, 73.09, "Pakistan"),
    "Karachi": (24.86, 67.00, "Pakistan"), "Delhi": (28.61, 77.21, "India"),
    "New Delhi": (28.61, 77.21, "India"), "Mumbai": (19.08, 72.88, "India"),
    "Dhaka": (23.81, 90.41, "Bangladesh"), "Kathmandu": (27.71, 85.32, "Nepal"),
    "Colombo": (6.93, 79.86, "Sri Lanka"), "Yangon": (16.84, 96.17, "Myanmar"),
    "Bangkok": (13.76, 100.50, "Thailand"), "Hanoi": (21.03, 105.85, "Vietnam"),
    "Kuala Lumpur": (3.14, 101.69, "Malaysia"), "Jakarta": (-6.21, 106.85, "Indonesia"),
    "Manila": (14.60, 120.98, "Philippines"), "Beijing": (39.90, 116.40, "China"),
    "Shanghai": (31.23, 121.47, "China"), "Hong Kong": (22.32, 114.17, "China"),
    "Taipei": (25.03, 121.57, "Taiwan"), "Tokyo": (35.68, 139.69, "Japan"),
    "Seoul": (37.57, 126.98, "South Korea"), "Pyongyang": (39.04, 125.75, "North Korea"),
    "Sydney": (-33.87, 151.21, "Australia"), "Melbourne": (-37.81, 144.96, "Australia"),
    "Perth": (-31.95, 115.86, "Australia"), "Auckland": (-36.85, 174.76, "Oceania"),
    "Wellington": (-41.29, 174.78, "Oceania"), "Port Moresby": (-9.44, 147.18, "Papua New Guinea"),
    "Washington": (38.91, -77.04, "United States"), "New York": (40.71, -74.01, "United States"),
    "Los Angeles": (34.05, -118.24, "United States"), "Chicago": (41.88, -87.63, "United States"),
    "Houston": (29.76, -95.37, "United States"), "Miami": (25.76, -80.19, "United States"),
    "Toronto": (43.65, -79.38, "Canada"), "Ottawa": (45.42, -75.70, "Canada"),
    "Vancouver": (49.28, -123.12, "Canada"), "Mexico City": (19.43, -99.13, "Mexico"),
    "Havana": (23.11, -82.37, "Cuba"), "Panama City": (8.98, -79.52, "Panama"),
    "Bogotá": (4.71, -74.07, "Colombia"), "Bogota": (4.71, -74.07, "Colombia"),
    "Lima": (-12.05, -77.04, "Peru"), "Santiago": (-33.45, -70.67, "Chile"),
    "Buenos Aires": (-34.60, -58.38, "Argentina"), "São Paulo": (-23.55, -46.63, "Brazil"),
    "Sao Paulo": (-23.55, -46.63, "Brazil"), "Brasília": (-15.79, -47.88, "Brazil"),
    "Brasilia": (-15.79, -47.88, "Brazil"), "Rio de Janeiro": (-22.91, -43.17, "Brazil"),
    "Caracas": (10.48, -66.90, "Venezuela"), "Quito": (-0.18, -78.47, "Ecuador"),
    "La Paz": (-16.49, -68.12, "Bolivia"), "Montevideo": (-34.90, -56.16, "Uruguay"),
    "Asunción": (-25.26, -57.58, "Paraguay"), "Asuncion": (-25.26, -57.58, "Paraguay"),
}

ALIASES = {
    "USA": "United States", "U.S.": "United States", "U.S": "United States",
    "America": "United States", "UK": "United Kingdom", "Britain": "United Kingdom",
    "England": "United Kingdom", "Scotland": "United Kingdom", "Wales": "United Kingdom",
    "UAE": "United Arab Emirates", "DRC": "Democratic Republic of the Congo",
    "DR Congo": "Democratic Republic of the Congo", "Korea": "South Korea",
    "Czech Republic": "Czechia", "Holland": "Netherlands",
}

def _combined(table: dict):
    """One precompiled alternation per gazetteer table.

    Compiling a fresh regex per place name (hundreds per event) thrashes
    Python's small re cache and was the dominant API cost: every lookup
    recompiled patterns instead of matching.  Longest names first so that
    e.g. "Niger State" wins over "Niger" at the same position.
    """
    names = sorted(table, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z])(" + "|".join(re.escape(n) for n in names) + r")(?![A-Za-z])",
        re.I)
    lookup = {name.lower(): name for name in table}
    return pattern, lookup


_COMBINED = {}


def _matcher(table: dict):
    key = id(table)
    if key not in _COMBINED:
        _COMBINED[key] = _combined(table)
    return _COMBINED[key]


def _find(text: str, table: dict) -> str:
    """Longest named place in text; word-boundary safe."""
    if not text:
        return ""
    pattern, lookup = _matcher(table)
    best = ""
    for match in pattern.finditer(text):
        name = lookup[match.group(1).lower()]
        if len(name) > len(best):
            best = name
    return best


def _occurrences(text: str, table: dict) -> list[tuple[int, str]]:
    if not text:
        return []
    pattern, lookup = _matcher(table)
    return [(m.start(), lookup[m.group(1).lower()]) for m in pattern.finditer(text)]


def _explicit_headline_place(headline: str) -> tuple[str, str]:
    """Return (place, country) explicitly named as the event location.

    A headline such as "US military attack on Cuba ..." contains two
    geographies: the actor (US) and the place attacked (Cuba).  The target
    after a location preposition wins.  This explicit headline geography
    also wins over a stored country/coordinate pair, which may merely be a
    Nigerian publisher/feed default.
    """
    candidates: list[tuple[float, int, str, str]] = []
    tables = ((PLACES, "place"), (COUNTRIES, "country"), (ALIASES, "alias"))
    for table, kind in tables:
        for start, name in _occurrences(headline, table):
            if kind == "place":
                country = PLACES[name][2]
                country = country if country in COUNTRIES else "New Zealand"
                place = name
            elif kind == "country":
                country = name
                place = ""
            else:
                country = ALIASES[name]
                place = ""
            before = headline[max(0, start - 28):start].lower()
            after = headline[start + len(name):start + len(name) + 28].lower()
            score = len(name) / 100.0
            if re.search(r"\b(?:in|on|at|near|against|into|off|across|throughout)\s+(?:the\s+)?$", before):
                score += 6
            if re.search(r"^\s+(?:earthquake|flood|attack|strike|election|crisis|war|outbreak)\b", after):
                score += 3
            if start <= 2 and re.search(r"^\s+(?:military|government|president|army|forces|officials?)\b", after):
                score -= 5  # actor, not event location
            candidates.append((score, start, place, country))
    if not candidates:
        return "", ""
    # Highest score; earliest occurrence breaks ties deterministically.
    candidates.sort(key=lambda item: (-item[0], item[1]))
    _score, _start, place, country = candidates[0]
    return place, country

def continent_for(latitude: float | None, longitude: float | None, country: str = "") -> str:
    if country in COUNTRIES:
        return COUNTRIES[country][2]
    if latitude is None or longitude is None:
        return "World"
    lat, lon = float(latitude), float(longitude)
    if lat < -60:
        return "Antarctica"
    if lon < -30:
        return "South America" if lat < 12 else "North America"
    if lon > 110 and lat < 0:
        return "Oceania"
    if -25 <= lon <= 55 and lat <= 37:
        return "Africa"
    if -25 <= lon <= 45 and lat > 35:
        return "Europe"
    return "Asia"

def locate_event(*, headline: str = "", summary: str = "", country: str = "",
                 location: str = "", latitude=None, longitude=None) -> dict:
    """Return globe coordinates + continent.

    Explicit geography in the headline/location wins over stored country and
    coordinates.  Stored coordinates are often a publisher-country centroid
    (especially Nigeria for Nigerian RSS), so trusting them blindly plots a
    Cuba story in Africa.  When no geography is actually evidenced, return
    unknown coordinates rather than inventing a point.
    """
    named_country = country if country in COUNTRIES else ALIASES.get(country, "")
    headline_place, headline_country = _explicit_headline_place(headline)
    location_place = _find(location, PLACES)
    location_country = _find(location, COUNTRIES)
    if location_place:
        place_country = PLACES[location_place][2]
        location_country = place_country if place_country in COUNTRIES else "New Zealand"

    # A specific location label that contradicts the stored country is also
    # stronger evidence than the stored country/coordinate pair.
    explicit_place, explicit_country = headline_place, headline_country
    if location_country and location_country != named_country:
        explicit_place, explicit_country = location_place, location_country
    elif not explicit_country and location_place:
        explicit_place, explicit_country = location_place, location_country

    if explicit_country and explicit_country != named_country:
        if explicit_place:
            lat, lon, _place_country = PLACES[explicit_place]
            precision = "named place"
        else:
            lat, lon, _continent = COUNTRIES[explicit_country]
            precision = "country"
        return {"latitude": lat, "longitude": lon, "country": explicit_country,
                "continent": continent_for(lat, lon, explicit_country),
                "location_precision": precision}

    place = location_place or headline_place
    if latitude is not None and longitude is not None and named_country:
        return {"latitude": float(latitude), "longitude": float(longitude),
                "country": named_country,
                "continent": continent_for(latitude, longitude, named_country),
                "location_precision": "reported coordinates"}
    if place:
        lat, lon, place_country = PLACES[place]
        resolved = named_country or (place_country if place_country in COUNTRIES else "New Zealand")
        return {"latitude": lat, "longitude": lon, "country": resolved,
                "continent": continent_for(lat, lon, resolved),
                "location_precision": "named place"}
    found_country = named_country or location_country or headline_country
    if not found_country:
        # Summary-only country mentions are weaker; use them only when the
        # story has no other geography (typical global RSS).
        found_country = _find(summary, COUNTRIES)
    if found_country in COUNTRIES:
        lat, lon, continent = COUNTRIES[found_country]
        return {"latitude": lat, "longitude": lon, "country": found_country,
                "continent": continent, "location_precision": "country"}
    return {"latitude": None, "longitude": None, "country": "",
            "continent": "World", "location_precision": "unknown"}

def detect_place(text: str, publisher: str = "") -> tuple[str, str]:
    """(location label, country) for RSS ingestion, worldwide.

    Publisher identity is deliberately not geography: a Nigerian outlet
    reporting on Cuba is a Cuba story, and a story with no evidenced place
    stays unlocated instead of inheriting the publisher's country.
    """
    place, country = _explicit_headline_place(text)
    if country:
        if place:
            return (f"{place}, {country}" if place != country else country), country
        return country, country
    place = _find(text, PLACES)
    if place:
        country = PLACES[place][2]
        if country == "Nigeria":
            return (place if place in {"Nigeria"} else f"{place}, Nigeria"), "Nigeria"
        if country in COUNTRIES:
            return f"{place}, {country}", country
        return place, "New Zealand"
    country = _find(text, COUNTRIES)
    if country:
        return country, country
    alias = _find(text, ALIASES)
    if alias:
        return ALIASES[alias], ALIASES[alias]
    return "", ""
