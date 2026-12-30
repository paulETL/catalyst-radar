#!/usr/bin/env python3
"""Build lazy-loaded deep-zoom map data from Natural Earth GeoJSON.

Inputs are the public-domain Natural Earth 1:10m admin-1 states/provinces
and populated-places layers.  Output is one compact JS asset that the globe
loads only when the user zooms past country level or focuses an event, so
the homepage first paint stays lean.

Usage:
    python3 scripts/build_deep_map_data.py admin1.geojson places.geojson
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "deep-map-data.js"


def _perp_distance(point, start, end):
    if start == end:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    dx, dy = end[0] - start[0], end[1] - start[1]
    t = max(0.0, min(1.0, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(point[0] - (start[0] + t * dx), point[1] - (start[1] + t * dy))


def simplify(points, tolerance):
    """Iterative Douglas-Peucker; keeps ring closure."""
    if len(points) <= 4:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        worst, worst_index = tolerance, -1
        for i in range(first + 1, last):
            dist = _perp_distance(points[i], points[first], points[last])
            if dist > worst:
                worst, worst_index = dist, i
        if worst_index >= 0:
            keep[worst_index] = True
            stack.append((first, worst_index))
            stack.append((worst_index, last))
    return [p for p, kept in zip(points, keep) if kept]


def rings_of(geometry):
    if not geometry:
        return []
    if geometry["type"] == "Polygon":
        return geometry["coordinates"]
    if geometry["type"] == "MultiPolygon":
        return [ring for polygon in geometry["coordinates"] for ring in polygon]
    return []


def build_admin(path: Path):
    data = json.loads(path.read_text())
    features = []
    for feature in data["features"]:
        props = feature.get("properties") or {}
        name = props.get("name_en") or props.get("name")
        country = props.get("admin") or props.get("geonunit") or ""
        if not name or not country:
            continue
        # Nigeria is home base: keep its state boundaries noticeably finer.
        tolerance = 0.0016 if country == "Nigeria" else 0.02
        rings = []
        min_lon = min_lat = 999.0
        max_lon = max_lat = -999.0
        for ring in rings_of(feature.get("geometry")):
            points = [(float(x), float(y)) for x, y in ring]
            if len(points) < 4:
                continue
            simplified = simplify(points, tolerance)
            if len(simplified) < 4:
                simplified = simplify(points, 0.002)
            if len(simplified) < 4:
                continue
            # Delta-encoded integer thousandths: far smaller JSON than
            # repeated decimal coordinates, decoded by globe.js.
            flat = []
            prev_lon = prev_lat = 0
            for lon, lat in simplified:
                min_lon, max_lon = min(min_lon, lon), max(max_lon, lon)
                min_lat, max_lat = min(min_lat, lat), max(max_lat, lat)
                lon_i, lat_i = round(lon * 1000), round(lat * 1000)
                flat.extend((lon_i - prev_lon, lat_i - prev_lat))
                prev_lon, prev_lat = lon_i, lat_i
            rings.append(flat)
        if not rings:
            continue
        lon = props.get("longitude")
        lat = props.get("latitude")
        if lon is None or lat is None:
            lon, lat = (min_lon + max_lon) / 2, (min_lat + max_lat) / 2
        features.append([
            name, country, round(float(lon), 3), round(float(lat), 3),
            [round(min_lon, 3), round(min_lat, 3), round(max_lon, 3), round(max_lat, 3)],
            rings,
        ])
    features.sort(key=lambda item: (item[1], item[0]))
    return features


def build_places(path: Path):
    data = json.loads(path.read_text())
    places = []
    for feature in data["features"]:
        props = feature.get("properties") or {}
        name = props.get("name")
        coords = (feature.get("geometry") or {}).get("coordinates") or []
        if not name or len(coords) < 2:
            continue
        pop = float(props.get("pop_max") or 0)
        places.append([
            name,
            props.get("adm0name") or props.get("sov0name") or "",
            props.get("adm1name") or "",
            round(float(coords[0]), 3),
            round(float(coords[1]), 3),
            int(props.get("scalerank") or 10),
            int(math.log10(pop)) if pop > 0 else 0,
            1 if props.get("adm0cap") else 0,
        ])
    places.sort(key=lambda item: (item[5], -item[6], item[0]))
    return places


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    admin = build_admin(Path(sys.argv[1]))
    places = build_places(Path(sys.argv[2]))
    countries = sorted({f[1] for f in admin} | {p[1] for p in places})
    regions = sorted({p[2] for p in places if p[2]})
    country_index = {name: i for i, name in enumerate(countries)}
    region_index = {name: i for i, name in enumerate(regions)}
    for feature in admin:
        feature[1] = country_index[feature[1]]
    for place in places:
        place[1] = country_index[place[1]]
        place[2] = region_index[place[2]] if place[2] else -1
    payload = {"countries": countries, "regions": regions,
               "admin1": admin, "places": places}
    OUT.write_text(
        '"use strict";\n'
        "/* Lazy deep-zoom data: Natural Earth 1:10m admin-1 boundaries and\n"
        "   populated places (public domain), simplified for the browser.\n"
        "   Loaded only on deep zoom / event focus. Regenerate with\n"
        "   scripts/build_deep_map_data.py. */\n"
        "window.CATALYST_DEEP_MAP="
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n"
    )
    vertices = sum(len(ring) // 2 for feature in admin for ring in feature[5])
    nigeria = sum(1 for feature in admin if countries[feature[1]] == "Nigeria")
    print(f"admin1={len(admin)} nigeria_states={nigeria} vertices={vertices} "
          f"places={len(places)} bytes={OUT.stat().st_size}")


if __name__ == "__main__":
    main()
