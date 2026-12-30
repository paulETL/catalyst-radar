import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
FRONTEND = ROOT / "frontend"

def _ev(title, when, *, published=None, updated=None, country="Nigeria",
        region="Lagos, Nigeria", category="energy", source="RSS: Premium Times",
        url=None):
    return {"title": title,
            "summary": f"{title}. Officials gave details in {region}.",
            "category": category, "country": country, "region": region,
            "latitude": 6.5, "longitude": 3.4, "occurred_at": when,
            "published_at": published if published is not None else when,
            "source_updated_at": updated or "",
            "source": source, "url": url or f"https://example.com/{abs(hash(title))}",
            "mentions": 3, "severity": 7.0, "confidence": 0.7,
            "confidence_label": "medium", "nigeria_impact": 7.0,
            "rank_score": 5.0, "publisher": "Premium Times"}

def _iso(dt): return dt.astimezone(timezone.utc).isoformat(timespec="seconds")

def test_recent_sorting_count_and_honest_timestamps(tmp_path):
    from app.store import Store
    store = Store(tmp_path / "recent.db")
    now = datetime.now(timezone.utc)
    store.upsert_event(_ev("Fuel prices rise in Lagos after depot disruption",
                           _iso(now - timedelta(hours=2))))
    store.upsert_event(_ev("Shipping route through Suez canal disrupted by vessel grounding",
                           _iso(now - timedelta(hours=5)),
                           updated=_iso(now - timedelta(minutes=20)),
                           country="Egypt", region="Suez, Egypt",
                           category="transport", source="RSS: BBC"))
    store.upsert_event(_ev("Old malaria clinic report from Kano hospital",
                           _iso(now - timedelta(hours=10))))
    # Routine re-seeing an old item must not make it Recent or Updated.
    store.upsert_event(_ev("Old malaria clinic report from Kano hospital",
                           _iso(now - timedelta(hours=10))))
    recent = store.recent_events(hours=6, limit=10)
    titles = [e["headline"] for e in recent["events"]]
    assert recent["count"] == 2
    assert titles[0].startswith("Shipping route")  # updated 20m ago first
    assert titles[1].startswith("Fuel prices")
    ship, fuel = recent["events"]
    assert ship["timestamp_label"] == "Updated" and ship["updated_at"]
    assert fuel["timestamp_label"] == "Published" and fuel["published_at"]
    for e in recent["events"]:
        assert e["first_seen_at"] and e["last_seen_at"] and e["latest_at"]
    # Map points carry the same honest fields.
    points = store.map_points(hours=168)
    assert points and all("timestamp_label" in p and "latest_at" in p for p in points)

def test_freshness_live_and_delayed(tmp_path):
    from app.store import Store
    store = Store(tmp_path / "fresh.db")
    assert store.freshness(recent_count=0)["status"] == "unknown"
    store.record_run("RSS: Premium Times", "ok", fetched=1, stored=1)
    fresh = store.freshness(recent_count=0)
    assert fresh["status"] == "live" and fresh["is_live"]
    assert fresh["next_expected_at"] and fresh["check_interval_minutes"] == 15
    old = _iso(datetime.now(timezone.utc) - timedelta(minutes=45))
    store.conn.execute("UPDATE ingestion_runs SET finished_at=?", (old,))
    store.conn.commit()
    delayed = store.freshness(recent_count=0)
    assert delayed["status"] == "delayed" and delayed["minutes_ago"] >= 45

def test_recent_api_and_intent_section(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_DB", str(tmp_path / "api-recent.db"))
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from fastapi.testclient import TestClient
    from app.main import app, store
    now = datetime.now(timezone.utc)
    store.upsert_event(_ev("Naira strengthens in Lagos foreign exchange market",
                           _iso(now - timedelta(minutes=30)), category="economy"))
    store.record_run("RSS: Premium Times", "ok", fetched=1, stored=1)
    client = TestClient(app)
    data = client.get("/api/recent", params={"hours": 6}).json()
    assert data["count"] >= 1 and data["window_hours"] == 6
    assert data["freshness"]["status"] == "live"
    assert data["freshness"]["recent_count"] == data["count"]
    assert data["events"][0]["timestamp_label"] in {"Published", "Updated"}
    feed = client.get("/api/feed").json()
    assert feed["freshness"]["recent_count"] >= 1
    assert client.post("/api/intent", json={
        "event_type": "see_more", "section": "recent"}).status_code == 202

def test_recent_chip_and_view_frontend():
    app = (FRONTEND / "app.js").read_text()
    index = (FRONTEND / "index.html").read_text()
    assert 'data-recent-chip' in app and 'href="#/recent"' in app
    assert "in last ${freshness.recent_window_hours}h" in app
    assert 'data-nav="recent"' in index and "freshness-line" in index
    assert "async function viewRecent()" in app
    assert '"/api/recent?hours=6&limit=60"' in app
    assert 'section: "recent"' in app and "initial: 8" in app
    assert "Live · updated" in app and "Delayed · last updated" in app
    assert "timestampLabel" in app and "Published" in app and "Updated" in app
