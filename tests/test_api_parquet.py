import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

def test_api_and_parquet(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_DB", str(tmp_path / "api.db"))
    monkeypatch.setenv("CATALYST_PARQUET_DIR", str(tmp_path / "parquet"))
    monkeypatch.setenv("CATALYST_INGEST_TOKEN", "test-admin-token")
    # Fresh import with env applied.
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from fastapi.testclient import TestClient
    from app.main import app, store
    from app.sources import seed_events
    from app.parquet_export import export_parquet

    for e in seed_events():
        store.upsert_event(e)
    client = TestClient(app)

    assert client.get("/health").json()["status"] == "ok"
    feed = client.get("/api/feed").json()
    assert feed["count"] >= 4
    first = feed["events"][0]
    detail = client.get(f"/api/events/{first['id']}").json()
    assert detail["id"] == first["id"] and "related" in detail
    assert client.get("/api/events/nope").status_code == 404
    impact = client.get("/api/nigeria-impact").json()
    assert impact["sectors"] and impact["top_events"]
    assert client.get("/api/map").json()["count"] >= 4
    assert client.get("/api/search", params={"q": "oil"}).json()["count"] >= 1
    assert client.get("/api/methodology").json()["sources"]
    assert client.get("/api/data-health").status_code == 401
    assert client.get("/api/admin/data-health",
                      headers={"X-Admin-Token": "test-admin-token"}).json()["events_total"] >= 4

    wl = client.post("/api/watchlists", json={"name": "FX", "keywords": ["naira"], "min_impact": 0})
    assert wl.status_code == 201
    wid = wl.json()["id"]
    assert client.get(f"/api/watchlists/{wid}").json()["matching_events"]
    assert client.delete(f"/api/watchlists/{wid}").status_code == 200

    out = export_parquet(tmp_path / "api.db", tmp_path / "parquet")
    assert out["rows"] >= 4 and out["files"] >= 1 and out["bytes"] > 0
