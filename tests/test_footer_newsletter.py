import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
FRONTEND = ROOT / "frontend"

def test_tagline_removed_everywhere_user_facing():
    for name in ("index.html", "app.js", "styles.css", "config.js"):
        assert "watchdog globe" not in (FRONTEND / name).read_text().lower(), name
    for name in ("README.md", "ARCHITECTURE.md"):
        f = ROOT / name
        if f.exists():
            assert "watchdog globe" not in f.read_text().lower(), name

def test_footer_sections_and_copyright():
    index = (FRONTEND / "index.html").read_text()
    for text in ("About us", "Vision", "Contact us", "Tailored newsletter",
                 "All rights reserved", 'id="copyright-year"',
                 'id="newsletter-form"', 'id="contact-form"',
                 "consequence, not noise", "Nigeria-impact global event intelligence"):
        assert text in index, text
    for href in ("#/", "#/map", "#/impact", "#/watchlists", "#/methodology"):
        assert f'href="{href}"' in index
    assert "#/health" not in index and "Data health" not in index
    assert 'src="logo.webp"' in index.split("site-footer")[1]
    app = (FRONTEND / "app.js").read_text()
    assert "initFooter" in app and "/api/newsletter" in app and "/api/contact" in app
    assert "getFullYear" in app
    # No invented contact email: configurable, empty by default.
    config = (FRONTEND / "config.js").read_text()
    assert 'CATALYST_CONTACT_EMAIL = ""' in config

def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_DB", str(tmp_path / "footer.db"))
    monkeypatch.setenv("CATALYST_INGEST_TOKEN", "test-admin-token")
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app, headers={"X-Admin-Token": "test-admin-token"})

def test_newsletter_signup_duplicate_unsubscribe(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    r = client.post("/api/newsletter", json={
        "email": "Reader@Example.com", "interests": ["fuel_energy", "fx_currency"],
        "countries": ["Ghana"], "frequency": "daily"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "subscribed" and body["email"] == "reader@example.com"
    token = body["unsubscribe_token"]
    assert len(token) >= 20

    # Duplicate updates preferences, does not leak a fresh token.
    r = client.post("/api/newsletter", json={
        "email": "reader@example.com", "interests": ["security"],
        "countries": [], "frequency": "weekly"})
    assert r.status_code == 201
    assert r.json()["status"] == "updated" and "unsubscribe_token" not in r.json()
    assert r.json()["interests"] == ["security"] and r.json()["frequency"] == "weekly"

    health = client.get("/api/data-health").json()
    assert health["newsletter_subscribers"] == 1
    assert "reader@example.com" not in str(health)

    # Bad token fails; real token unsubscribes once.
    assert client.post("/api/newsletter/unsubscribe",
                       json={"token": "not-a-real-token-123"}).status_code == 404
    assert client.post("/api/newsletter/unsubscribe",
                       json={"token": token}).json()["status"] == "unsubscribed"
    assert client.get("/api/newsletter/unsubscribe",
                      params={"token": token}).status_code == 404
    assert client.get("/api/data-health").json()["newsletter_subscribers"] == 0

    # Re-subscribing reactivates.
    r = client.post("/api/newsletter", json={"email": "reader@example.com"})
    assert r.json()["status"] == "updated"
    assert client.get("/api/data-health").json()["newsletter_subscribers"] == 1

def test_newsletter_and_contact_validation(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert client.post("/api/newsletter", json={"email": "nope"}).status_code == 422
    assert client.post("/api/newsletter", json={
        "email": "a@b.com", "interests": ["astrology"]}).status_code == 422
    assert client.post("/api/newsletter", json={
        "email": "a@b.com", "frequency": "hourly"}).status_code == 422

    r = client.post("/api/contact", json={
        "name": "Ada", "email": "ada@example.com", "topic": "correction",
        "message": "The Kaduna story location looks wrong, source attached."})
    assert r.status_code == 201 and r.json()["status"] == "received"
    assert client.post("/api/contact", json={
        "name": "Ada", "email": "bad", "message": "long enough message here"}).status_code == 422
    assert client.post("/api/contact", json={
        "name": "Ada", "email": "ada@example.com", "message": "short"}).status_code == 422
    health = client.get("/api/data-health").json()
    assert health["contact_messages"] == 1
    assert "ada@example.com" not in str(health)
