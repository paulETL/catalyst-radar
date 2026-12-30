#!/usr/bin/env python3
"""Benchmark Catalyst Radar read paths on a synthetic store.

Usage: .venv/bin/python scripts/benchmark_api.py [events]

Generates varied, mostly-unique stories (so corroboration merging cannot
collapse the dataset), then times cold (first call, snapshot cache empty
for that query shape) and warm (cached) reads.  Targets for the 1 CPU /
1GB live server: warm < 1s, cold < 3s at 500 stored events.  Exits
non-zero if a target is missed.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.store import Store  # noqa: E402

PLACES = [
    ("Lagos, Nigeria", "NG", 6.52, 3.37), ("Abuja, Nigeria", "NG", 9.06, 7.49),
    ("Kaduna, Nigeria", "NG", 10.52, 7.44), ("Nairobi, Kenya", "KE", -1.29, 36.82),
    ("Kyiv, Ukraine", "UA", 50.45, 30.52), ("Sydney, Australia", "AU", -33.87, 151.21),
    ("Houston, United States", "US", 29.76, -95.37), ("Santiago, Chile", "CL", -33.45, -70.67),
    ("Mumbai, India", "IN", 19.08, 72.88), ("London, United Kingdom", "GB", 51.51, -0.13),
    ("Cairo, Egypt", "EG", 30.04, 31.24), ("Jakarta, Indonesia", "ID", -6.21, 106.85),
]
TOPICS = [
    ("Floods displace {n} families in {place} district {i}", "disaster", 6.0),
    ("Power outage hits {place} feeder zone {i} after fault", "energy", 7.2),
    ("Officials confirm {n} fever cases near {place} ward {i}", "health", 7.8),
    ("Oil terminal maintenance in {place} sector {i} affects supply", "energy", 6.8),
    ("INEC voter registration opens in {place} centre {i}", "politics", 7.0),
    ("Shipping delays at {place} berth {i} raise freight costs", "transport", 6.4),
    ("Magnitude 6.{d} earthquake near {place} ridge {i}", "disaster", 3.0),
    ("Market prices rise in {place} as traders cite transport costs {i}", "economy", 6.6),
]


def make_store(count: int) -> Store:
    store = Store(Path(tempfile.mkdtemp()) / "bench.db")
    now = datetime.now(timezone.utc)
    rows = []
    for i in range(count):
        place, country, lat, lon = PLACES[i % len(PLACES)]
        template, category, impact = TOPICS[i % len(TOPICS)]
        title = template.format(n=3 + i % 40, d=i % 9, place=place.split(",")[0], i=i)
        occurred = (now - timedelta(hours=i % 120)).isoformat(timespec="seconds")
        rows.append((
            f"id{i}", f"key{i}", title,
            f"{title}. Officials gave details about the response and who is affected.",
            category, country, place, lat, lon, occurred, occurred, occurred,
            7.0, 0.6, "medium", impact, 5.0 - (i % 50) / 100, 1, 10,
            json.dumps([{"name": "RSS", "publisher": "Punch",
                         "url": f"https://punchng.com/story-{i}",
                         "seen_at": occurred}]),
            json.dumps([]), "", "",
            json.dumps([{"at": occurred, "note": "First recorded"}]), 0,
            f"https://cdn.punchng.com/uploads/story-{i}.jpg", "Punch",
            title, "Image: Punch", 1200, 675, occurred, ""))
    store.conn.executemany(
        "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    store.conn.commit()
    return store


def timed(label: str, fn) -> tuple[float, float]:
    start = time.perf_counter(); fn(); cold = time.perf_counter() - start
    warm = min(_once(fn) for _ in range(3))
    print(f"{label:16} cold {cold * 1000:8.1f} ms   warm {warm * 1000:8.1f} ms")
    return cold, warm


def _once(fn) -> float:
    start = time.perf_counter(); fn(); return time.perf_counter() - start


def main() -> int:
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    store = make_store(count)
    print(f"{count} stored events")
    results = [
        timed("map", lambda: store.map_points(hours=168)),
        timed("feed main", lambda: store.query_events(hours=168, limit=50, scope="main")),
        timed("feed world", lambda: store.query_events(hours=168, limit=12, scope="world")),
        timed("nigeria-impact", lambda: store.impact_summary(hours=168)),
        timed("search", lambda: store.query_events(q="Lagos", hours=720, limit=50, scope="all")),
        timed("event detail", lambda: store.get_event("id10")),
    ]
    failed = [r for r in results if r[0] >= 3.0 or r[1] >= 1.0]
    print("PASS: cold < 3s and warm < 1s" if not failed
          else "FAIL: a read path missed cold < 3s / warm < 1s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
