import sys
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def _ev(title, when, *, country="Nigeria", region="Lagos, Nigeria",
        category="energy", source="RSS: Premium Times"):
    return {"title": title, "summary": f"{title}. Officials gave details in {region}.",
            "category": category, "country": country, "region": region,
            "latitude": 6.5, "longitude": 3.4, "occurred_at": when,
            "published_at": when, "source_updated_at": "", "source": source,
            "url": f"https://example.com/{abs(hash(title))}", "mentions": 3,
            "severity": 7.0, "confidence": 0.7, "confidence_label": "medium",
            "nigeria_impact": 7.0, "rank_score": 5.0, "publisher": "Premium Times"}

def _iso(dt): return dt.astimezone(timezone.utc).isoformat(timespec="seconds")

def _google_rss(items):
    body = "".join(
        f"<item><title>{t} - Reuters</title>"
        f"<link>https://news.google.com/rss/articles/{g}?oc=5</link>"
        f"<guid isPermaLink=\"false\">{g}</guid>"
        f"<pubDate>{format_datetime(when)}</pubDate>"
        f"<description>&lt;a href=\"https://news.google.com/rss/articles/{g}\"&gt;{t}&lt;/a&gt;&amp;nbsp;&amp;nbsp;&lt;font&gt;Reuters&lt;/font&gt;</description>"
        f"<source url=\"https://www.reuters.com\">Reuters</source></item>"
        for t, g, when in items)
    return f"<?xml version=\"1.0\"?><rss><channel>{body}</channel></rss>"

def test_reuters_google_news_parsing_newest_first_and_labelled():
    from app.sources import parse_rss, REUTERS_FEEDS, FETCHERS
    now = datetime.now(timezone.utc)
    xml = _google_rss([
        ("Oil falls as inventories rise", "AAA", now - timedelta(hours=3)),
        ("Israel strikes Hezbollah weapons shipment in north Lebanon", "BBB", now - timedelta(minutes=20)),
        ("Nigeria inflation eases as food prices slow", "CCC", now - timedelta(hours=1)),
    ])
    events = parse_rss(xml, "Reuters", limit=2)
    # Newest first despite feed order; limit keeps freshest, not first listed.
    assert events[0]["title"].startswith("Israel strikes")
    assert all(e["publisher"] == "Reuters" for e in events)
    assert all(not e["title"].endswith("- Reuters") for e in events)
    assert events[0]["published_at"] == _iso(now - timedelta(minutes=20))
    assert "Reuters reports:" in events[0]["summary"]
    assert len(REUTERS_FEEDS) == 3
    assert {"RSS: Reuters World", "RSS: Reuters Business Energy",
            "RSS: Reuters Africa"} <= set(FETCHERS)

def test_reuters_dedupe_across_sections(tmp_path):
    from app.sources import parse_rss
    from app.store import Store
    now = datetime.now(timezone.utc)
    xml = _google_rss([("Oil prices jump after Red Sea shipping attack",
                        "SAME", now - timedelta(minutes=10))])
    store = Store(tmp_path / "reuters.db")
    first = parse_rss(xml, "Reuters")[0]; first["source"] = "RSS: Reuters World"
    second = parse_rss(xml, "Reuters")[0]; second["source"] = "RSS: Reuters Business Energy"
    assert store.upsert_event(first) is True
    assert store.upsert_event(second) is False
    assert store.data_health()["events_total"] == 1

def test_future_timestamp_clamped_and_recent_ordering(tmp_path):
    from app.store import Store
    store = Store(tmp_path / "future.db")
    now = datetime.now(timezone.utc)
    store.upsert_event(_ev("Fuel prices rise in Lagos after depot disruption",
                           _iso(now - timedelta(minutes=30))))
    future = _ev("Shipping route through Suez canal disrupted by vessel grounding",
                 _iso(now + timedelta(hours=2)),
                 country="Egypt", region="Suez, Egypt",
                 category="transport", source="RSS: BBC")
    store.upsert_event(future)
    recent = store.recent_events(hours=6, limit=10)["events"]
    ship = next(e for e in recent if e["headline"].startswith("Shipping"))
    assert ship["timestamp_warning"] == "future_clamped"
    assert ship["latest_at"] <= _iso(now + timedelta(minutes=5))
    # Clamped to pickup (~now), so it may lead, but never by its fake +2h.
    assert recent[0]["latest_at"] <= _iso(now + timedelta(minutes=5))

def test_source_lag_diagnostics(tmp_path):
    from app.store import Store
    store = Store(tmp_path / "lag.db")
    now = datetime.now(timezone.utc)
    store.upsert_event(_ev("Fuel prices rise in Lagos after depot disruption",
                           _iso(now - timedelta(hours=4))))
    store.record_run("RSS: Premium Times", "ok", fetched=1, stored=1)
    health = store.data_health()
    diag = health["source_freshness"]["RSS: Premium Times"]
    assert diag["stale"] is False
    assert diag["source_lag_minutes"] >= 230
    assert diag["lag_warning"] is True
    assert health["freshness"]["check_interval_minutes"] == 5

def test_timer_is_five_minutes():
    timer = (ROOT / "deploy" / "catalyst-radar-ingest.timer").read_text()
    assert "OnUnitActiveSec=5min" in timer
