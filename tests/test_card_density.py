import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
FRONTEND = ROOT / "frontend"
APP = (FRONTEND / "app.js").read_text()
CSS = (FRONTEND / "styles.css").read_text()


def _fn(name):
    start = APP.index(f"function {name}(")
    nxt = APP.index("\nfunction ", start + 1)
    return APP[start:nxt]


def test_preview_text_truncates_to_short_paragraph():
    fn = _fn("previewText")
    script = fn + """
const long = "word ".repeat(80).trim();
const out = previewText(long);
console.log(JSON.stringify({len: out.length, ellipsis: out.endsWith("…"),
  short: previewText("Short summary."), lead: previewText(long, 260).length}));
"""
    r = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    import json
    d = json.loads(r.stdout)
    assert d["len"] <= 166 and d["ellipsis"]
    assert d["short"] == "Short summary."
    assert d["lead"] <= 261
    assert "limit = 165" in fn  # ~140-180 chars by default


def test_cards_show_headline_and_preview_only_by_default():
    for name in ("rankedStory", "storyBlock", "leadStory", "selectedPanel"):
        body = _fn(name)
        assert "previewText(e.summary" in body, name
        assert "cardBrief(e" in body, name
        assert "card-preview" in body, name
    # Full assessment/metrics no longer dumped on default cards.
    assert "mini-assessment" not in APP
    assert "assessment(e" not in _fn("storyBlock")
    assert "assessment(e" not in _fn("leadStory")
    # Compact meta: location, time, publisher on one line.
    assert "e.publisher" in _fn("metaLine")


def test_see_more_expands_to_full_brief_inline():
    brief = _fn("cardBrief")
    assert 'data-card-toggle' in brief
    assert 'aria-expanded="false"' in brief and "aria-controls" in brief
    assert ">See more</button>" in brief
    assert "hidden" in brief  # full brief hidden until asked
    for piece in ("esc(e.summary)", "Why Nigeria should care", "Watch next",
                  "reportingLine(e)", "Nigeria impact", "Seriousness",
                  "Support", "Read full report", "#/event/"):
        assert piece in brief, piece
    # Toggle handler flips state, label and tracks intent with labels.
    assert 'closest("[data-card-toggle]")' in APP
    assert '"Show less" : "See more"' in APP
    assert 'trackIntent(opening ? "see_more" : "show_less"' in APP


def test_all_list_surfaces_use_compact_cards():
    for section in ('"more_developments"', '"world_watch"', '"impact"',
                    '"map_continent"', '"related"', '"watchlist"',
                    '"selected_signal"'):
        assert section in APP, section
    # Section-level See more batching retained.
    assert "const SEE_MORE_BATCH = 6" in APP
    assert "initial: 4" in APP  # map continents


def test_compact_card_css():
    assert "-webkit-line-clamp:2" in CSS
    assert ".card-brief[hidden]{display:none}" in CSS
    assert ".card-preview" in CSS and ".card-toggle" in CSS


def test_intent_endpoint_accepts_card_sections(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_DB", str(tmp_path / "cards.db"))
    monkeypatch.setenv("CATALYST_INGEST_TOKEN", "test-admin-token")
    for mod in list(sys.modules):
        if mod.startswith("app"):
            del sys.modules[mod]
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app, headers={"X-Admin-Token": "test-admin-token"})
    for section in ("briefing", "related", "watchlist", "selected_signal"):
        r = client.post("/api/intent", json={
            "event_type": "see_more", "section": section,
            "continent": "Africa", "category": "energy"})
        assert r.status_code == 202, (section, r.text)
    intent = client.get("/api/data-health").json()["intent"]
    assert intent["by_section"]["related"] == 1
    assert intent["by_section"]["watchlist"] == 1
