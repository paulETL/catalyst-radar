import importlib.util
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import app.store as store_module
from app.store import Store

ROOT = Path(__file__).resolve().parents[1]


def _benchmark_store(count):
    spec = importlib.util.spec_from_file_location(
        "benchmark_api", ROOT / "scripts" / "benchmark_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.make_store(count)


def _event(title, url):
    return {
        "title": title, "summary": f"{title}. Officials gave details.",
        "category": "health", "country": "Nigeria", "region": "Lagos, Nigeria",
        "latitude": 6.52, "longitude": 3.37,
        "occurred_at": "2026-12-30T10:00:00+00:00",
        "severity": 7.0, "confidence": 0.6, "confidence_label": "medium",
        "nigeria_impact": 8.0, "rank_score": 6.0, "mentions": 5,
        "source": "RSS", "url": url, "publisher": "Punch",
        "affected_sectors": ["health"], "why_it_matters": "", "watch_next": "",
    }


def test_snapshot_cache_reused_and_shared_with_feed(tmp_path, monkeypatch):
    store = Store(tmp_path / "cache.db")
    store.upsert_event(_event(
        "Lassa fever cases rise in Lagos hospitals",
        "https://punchng.com/lassa-lagos"))
    calls = []
    original = store_module.merge_presented

    def counting_merge(rows):
        calls.append(len(rows))
        return original(rows)

    monkeypatch.setattr(store_module, "merge_presented", counting_merge)
    store.query_events(hours=24 * 365, scope="main")
    store.query_events(hours=24 * 365, scope="world")
    assert len(calls) == 1  # same snapshot serves main + World Watch
    store.map_points(hours=24 * 365)  # larger fetch recomputes once
    store.query_events(hours=24 * 365, scope="main")
    assert len(calls) == 2  # feed then reuses the globe snapshot


def test_snapshot_cache_invalidates_on_external_write(tmp_path):
    path = tmp_path / "shared.db"
    reader = Store(path)
    reader.upsert_event(_event(
        "Lassa fever cases rise in Lagos hospitals",
        "https://punchng.com/lassa-lagos"))
    assert len(reader.query_events(hours=24 * 365, scope="all")) == 1
    # Ingestion runs in a separate process/connection on the live server.
    writer = Store(path)
    writer.upsert_event(_event(
        "Cholera outbreak confirmed in Kano communities",
        "https://punchng.com/cholera-kano"))
    headlines = [e["headline"] for e in
                 reader.query_events(hours=24 * 365, scope="all")]
    assert any("Cholera" in h for h in headlines)


def test_read_paths_meet_timing_targets_at_500_events():
    store = _benchmark_store(500)
    start = time.perf_counter()
    points = store.map_points(hours=168)
    cold = time.perf_counter() - start
    start = time.perf_counter()
    store.map_points(hours=168)
    store.query_events(hours=168, limit=50, scope="main")
    warm = time.perf_counter() - start
    assert points
    assert cold < 3.0, f"cold map took {cold:.2f}s"
    assert warm < 1.0, f"warm map+feed took {warm:.2f}s"
