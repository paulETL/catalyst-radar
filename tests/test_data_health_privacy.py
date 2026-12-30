import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
FRONTEND = ROOT / "frontend"

ADMIN = {"X-Admin-Token": "test-admin-token"}
OPERATIONAL_KEYS = {"intent", "newsletter_subscribers", "contact_messages",
                    "last_success_by_source", "source_freshness", "recent_runs",
                    "demo_events"}


def test_no_reader_facing_data_health():
    index = (FRONTEND / "index.html").read_text()
    app = (FRONTEND / "app.js").read_text()
    for text in (index, app):
        assert "Data health" not in text
        assert "#/health" not in text
        assert "/api/data-health" not in text
        assert "viewHealth" not in text
    # Methodology stays public and linked from menu + footer.
    assert index.count('href="#/methodology"') >= 2
    assert "viewMethodology" in app
    # Header freshness comes from the minimal public endpoint.
    assert 'api("/health")' in app


def _client(tmp_path, monkeypatch, token="test-admin-token"):
    monkeypatch.setenv("CATALYST_DB", str(tmp_path / "privacy.db"))
    if token is None:
        monkeypatch.delenv("CATALYST_INGEST_TOKEN", raising=False)
    else:
        monkeypatch.setenv("CATALYST_INGEST_TOKEN", token)
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_data_health_requires_admin_token(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    for path in ("/api/data-health", "/api/admin/data-health"):
        assert client.get(path).status_code == 401, path
        assert client.get(path, headers={"X-Admin-Token": "wrong"}).status_code == 401, path
        r = client.get(path, headers=ADMIN)
        assert r.status_code == 200, (path, r.text)
        body = r.json()
        assert OPERATIONAL_KEYS <= set(body), path
    # The ingest-token header name is accepted too (same configured token).
    assert client.get("/api/admin/data-health",
                      headers={"X-Ingest-Token": "test-admin-token"}).status_code == 200


def test_data_health_fails_closed_without_configured_token(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, token=None)
    for path in ("/api/data-health", "/api/admin/data-health"):
        assert client.get(path).status_code == 503, path
        assert client.get(path, headers=ADMIN).status_code == 503, path


def test_public_health_is_minimal(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"status", "events_total", "generated_at", "freshness"}
    assert body["status"] == "ok"
    assert not (OPERATIONAL_KEYS & set(body))
    # Methodology remains public, with no operational counts.
    m = client.get("/api/methodology")
    assert m.status_code == 200
    assert not (OPERATIONAL_KEYS & set(m.json()))
    assert "newsletter_subscribers" not in m.text
    assert "source_lag" not in m.text
