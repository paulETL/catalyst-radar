import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
FRONTEND = ROOT / "frontend"

def test_see_more_sections_batch_render():
    app = (FRONTEND / "app.js").read_text()
    # Batching helper: initial slice only, +6 per click, show less collapses.
    assert "const SEE_MORE_BATCH = 6" in app
    assert "items.slice(0, shown)" in app
    assert "state.shown + state.batch" in app
    assert 'aria-expanded="false"' in app and "aria-controls" in app
    assert "Showing ${shown} of ${items.length}" in app
    assert "more)" in app  # remaining count on the button
    # Hottest signals: 6 first, not all points.
    assert 'section: "hottest_signals"' in app and "initial: 6" in app
    assert "slice(0,8)" not in app.split("function globeHero")[1].split("function mountGlobe")[0]
    # Map continents: sectioned, 4 first per continent, no slice(0,10) dump.
    assert 'section: "map_continent"' in app and "initial: 4" in app
    assert "items.slice(0,10)" not in app
    # Other long lists batched too.
    assert 'section: "more_developments"' in app
    assert 'section: "world_watch"' in app
    # Newly revealed signal buttons still bind for globe zoom.
    assert "bindSignalButtons(list)" in app
    assert "globeInstance.focusPoint(e)" in app

def test_intent_tracking_is_privacy_light_frontend():
    app = (FRONTEND / "app.js").read_text()
    assert '"/api/intent"' in app
    for event in ('"see_more"', '"show_less"', '"signal_select"', '"signal_open"'):
        assert event in app, event
    # Only allowlisted labels are sent.
    assert "JSON.stringify({event_type, section, continent, category})" in app
    for personal in ("userAgent", "document.cookie"):
        assert personal not in app.split("function trackIntent")[1].split("}")[0]

def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_DB", str(tmp_path / "intent.db"))
    monkeypatch.setenv("CATALYST_INGEST_TOKEN", "test-admin-token")
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app, headers={"X-Admin-Token": "test-admin-token"})

def test_intent_endpoint_validation_and_aggregation(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    r = client.post("/api/intent", json={
        "event_type": "see_more", "section": "map_continent",
        "continent": "Africa", "category": ""})
    assert r.status_code == 202, r.text
    assert r.json() == {"status": "recorded"}
    client.post("/api/intent", json={
        "event_type": "see_more", "section": "map_continent",
        "continent": "Africa", "category": ""})
    client.post("/api/intent", json={
        "event_type": "signal_open", "section": "hottest_signals",
        "continent": "Europe", "category": "energy"})

    intent = client.get("/api/data-health").json()["intent"]
    assert intent["total"] == 3
    assert intent["by_event_type"] == {"see_more": 2, "signal_open": 1}
    assert intent["by_section"] == {"map_continent": 2, "hottest_signals": 1}
    assert intent["by_continent"] == {"Africa": 2, "Europe": 1}
    assert intent["by_category"] == {"energy": 1}

    # Unknown labels rejected.
    for bad in ({"event_type": "click"},
                {"event_type": "see_more", "section": "footer"},
                {"event_type": "see_more", "continent": "Atlantis"},
                {"event_type": "see_more", "category": "gossip"}):
        assert client.post("/api/intent", json=bad).status_code == 422, bad
    # Personal data fields are refused outright, never stored.
    for personal in ("email", "ip", "user_agent", "reader_id"):
        r = client.post("/api/intent", json={
            "event_type": "see_more", "section": "map_continent",
            personal: "someone@example.com"})
        assert r.status_code == 422, personal
    assert client.get("/api/data-health").json()["intent"]["total"] == 3

def test_intent_table_has_no_personal_columns(tmp_path):
    sys.path.insert(0, str(ROOT / "backend"))
    from app.store import Store
    store = Store(tmp_path / "intent2.db")
    cols = {row[1] for row in store.conn.execute("PRAGMA table_info(intent_counts)")}
    assert cols == {"event_type", "section", "continent", "category", "day", "count"}
    store.record_intent("see_more", "hottest_signals")
    store.record_intent("see_more", "hottest_signals")
    summary = store.intent_summary()
    assert summary["total"] == 2
    assert summary["by_section"] == {"hottest_signals": 2}
