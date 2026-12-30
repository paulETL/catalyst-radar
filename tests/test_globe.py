from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.geography import continent_for, detect_place, locate_event
from app.presentation import present_event
from app.sources import parse_gdelt_tsv, parse_rss
from app.store import Store

ROOT = Path(__file__).resolve().parents[1]


def _event(**over):
    base = {
        "id": "x1", "title": "Major flood hits Brisbane after river bursts banks",
        "summary": "Emergency services rescued residents in Brisbane, Australia.",
        "category": "disaster", "country": "Australia", "region": "Brisbane, Australia",
        "latitude": None, "longitude": None,
        "occurred_at": "2026-12-30T10:00:00+00:00",
        "first_seen_at": "2026-12-30T10:00:00+00:00",
        "last_seen_at": "2026-12-30T10:00:00+00:00",
        "severity": 7.5, "confidence": 0.6, "confidence_label": "medium",
        "nigeria_impact": 1.5, "rank_score": 3, "source_count": 1, "mentions": 1,
        "sources": [{"name": "RSS: BBC", "publisher": "BBC",
                     "url": "https://www.bbc.com/news/articles/example"}],
        "affected_sectors": [], "why_it_matters": "", "watch_next": "",
        "timeline": [], "is_demo": False, "source": "RSS: BBC",
    }
    base.update(over)
    return base


def test_geography_places_worldwide_events():
    assert locate_event(headline="Flood in Brisbane", country="Australia")["continent"] == "Oceania"
    assert locate_event(headline="Election in Brazil", country="Brazil")["continent"] == "South America"
    assert locate_event(headline="Storm hits Texas", summary="Houston, United States")["continent"] == "North America"
    assert detect_place("Attack reported in Kyiv, Ukraine", "BBC") == ("Kyiv, Ukraine", "Ukraine")
    assert continent_for(35.7, 139.7, "Japan") == "Asia"


def test_presentation_fills_coordinates_and_continent():
    e = present_event(_event())
    assert e["latitude"] is not None and e["longitude"] is not None
    assert e["continent"] == "Oceania"
    assert e["briefing_scope"] == "world"  # globe yes, Nigeria briefing no


def test_map_points_include_world_watch_and_heat(tmp_path):
    store = Store(tmp_path / "map.db")
    store.upsert_event({**_event(), "source": "RSS: BBC",
                        "url": "https://www.bbc.com/news/articles/example",
                        "publisher": "BBC"})
    points = store.map_points(hours=24 * 365)
    assert len(points) == 1
    point = points[0]
    assert point["continent"] == "Oceania"
    assert point["map_scope"] == "world"
    assert point["heat"] >= 4.5
    for field in ("id", "headline", "category", "severity", "nigeria_impact",
                  "status_label", "country_label", "occurred_at", "latitude", "longitude"):
        assert point[field] not in (None, "")


def test_global_rss_story_is_kept_for_globe():
    xml = """<rss><channel><item>
      <title>Powerful earthquake strikes Japan, tsunami warning issued</title>
      <link>https://www.bbc.com/news/articles/japan-quake</link>
      <description>Officials in Tokyo warned residents after a powerful earthquake struck Japan.</description>
      <pubDate>Wed, 30 Dec 2026 10:00:00 GMT</pubDate>
    </item></channel></rss>"""
    events = parse_rss(xml, "BBC")
    assert len(events) == 1
    assert events[0]["country"] == "Japan"
    assert events[0]["latitude"] is not None
    assert events[0]["briefing_scope"] == "world"


def test_gdelt_major_global_event_not_filtered_to_nigeria_only():
    cols = [""] * 61
    cols[1] = "20261230"; cols[7] = "BR"; cols[17] = "BR"; cols[26] = "190"
    cols[30] = "-8"; cols[31] = "30"; cols[34] = "-6"
    cols[52] = "Sao Paulo, Sao Paulo, Brazil"; cols[53] = "BR"
    cols[56] = "-23.55"; cols[57] = "-46.63"; cols[59] = "20261230100000"
    cols[60] = "https://example.com/world/attack-kills-20-in-sao-paulo-brazil"
    events = parse_gdelt_tsv("\t".join(cols))
    assert len(events) == 1
    assert events[0]["country"] == "Brazil"


def test_vendored_globe_assets_and_homepage_order():
    world = (ROOT / "frontend" / "world-data.js").read_text()
    assert "Nigeria" in world and "United States of America" in world
    assert len(world) < 220_000  # lean static asset, ~52KB gzipped
    index = (ROOT / "frontend" / "index.html").read_text()
    assert index.index("world-data.js") < index.index("globe.js") < index.index("app.js")
    app = (ROOT / "frontend" / "app.js").read_text()
    feed = app[app.index("async function viewFeed"):]
    assert feed.index("globeHero(points") < feed.index("searchDesk()") < feed.index("What Nigeria should know now")
    globe = (ROOT / "frontend" / "globe.js").read_text()
    for token in ("clipHemisphere", "heatColor", "pointerdown", "wheel", "ResizeObserver"):
        assert token in globe


def test_cuba_headline_wins_over_nigerian_publisher_geocode(tmp_path):
    event = _event(
        id="cuba1",
        title="US military attack on Cuba violates international law says UN chief",
        summary="The UN chief condemned the attack on Cuba.",
        category="conflict", country="Nigeria", region="Nigeria",
        latitude=9.08, longitude=8.68, severity=8.4, nigeria_impact=2.0,
        mentions=60,
        sources=[{"name": "RSS: Premium Times", "publisher": "Premium Times",
                  "url": "https://www.premiumtimesng.com/world/us-military-attack-on-cuba"}],
        source="RSS: Premium Times")
    presented = present_event(event)
    assert presented["country_label"] == "Cuba"
    assert presented["continent"] == "North America"
    assert presented["latitude"] < 30 and presented["longitude"] < -70

    store = Store(tmp_path / "cuba.db")
    store.upsert_event({**event, "url": event["sources"][0]["url"],
                        "publisher": "Premium Times"})
    points = store.map_points(hours=24 * 365)
    assert len(points) == 1
    assert points[0]["country_label"] == "Cuba"
    assert points[0]["continent"] == "North America"


def test_publisher_alone_never_assigns_location():
    assert detect_place("Major development announced today", "Premium Times") == ("", "")
    located = locate_event(headline="Major development announced today",
                           country="", location="")
    assert located["latitude"] is None
    assert located["location_precision"] == "unknown"


def test_map_excludes_truncated_and_gossip_even_when_hot(tmp_path):
    store = Store(tmp_path / "gates.db")
    store.upsert_event({**_event(
        id="trunc1", title="I didnt instruct endsars protesters to",
        summary="A truncated feed headline.", category="politics",
        country="Nigeria", region="Lagos, Nigeria", severity=9.5,
        nigeria_impact=9.0, mentions=500,
        sources=[{"name": "RSS: Punch", "publisher": "Punch",
                  "url": "https://punchng.com/i-didnt-instruct-endsars-protesters-to"}],
        source="RSS: Punch"),
        "url": "https://punchng.com/i-didnt-instruct-endsars-protesters-to",
        "publisher": "Punch"})
    store.upsert_event({**_event(
        id="gossip1",
        title="How i hugged man WHO slapped me at quilox, Davido reveals",
        summary="Celebrity gossip from a Lagos nightclub.", category="world",
        country="Nigeria", region="Lagos, Nigeria", severity=9.0,
        nigeria_impact=8.0, mentions=500,
        sources=[{"name": "RSS: Vanguard", "publisher": "Vanguard",
                  "url": "https://www.vanguardngr.com/how-i-hugged-man-who-slapped-me-at-quilox"}],
        source="RSS: Vanguard"),
        "url": "https://www.vanguardngr.com/how-i-hugged-man-who-slapped-me-at-quilox",
        "publisher": "Vanguard"})
    assert store.map_points(hours=24 * 365) == []


def test_map_balance_caps_nigeria_and_total(tmp_path):
    store = Store(tmp_path / "balance.db")
    for i in range(30):
        store.upsert_event({**_event(
            id=f"ng{i}", title=f"Lassa fever deaths rise in Lagos hospital ward {100 + i}",
            summary=f"Health officials in Lagos reported Lassa fever deaths in ward {100 + i}.",
            category="health", country="Nigeria", region="Lagos, Nigeria",
            severity=7.5, nigeria_impact=8.5, mentions=10,
            sources=[{"name": "RSS: Premium Times", "publisher": "Premium Times",
                      "url": f"https://www.premiumtimesng.com/health/lassa-ward-{i}"}],
            source="RSS: Premium Times"),
            "url": f"https://www.premiumtimesng.com/health/lassa-ward-{i}",
            "publisher": "Premium Times"})
    globals_ = [
        ("Brazil flood kills residents in Sao Paulo", "Brazil", "Sao Paulo, Brazil", "disaster"),
        ("Ukraine missile attack kills residents in Kyiv", "Ukraine", "Kyiv, Ukraine", "conflict"),
        ("Magnitude 7.1 earthquake strikes Japan", "Japan", "Japan", "disaster"),
        ("Cuba attack condemned after military strike", "Cuba", "Cuba", "conflict"),
        ("Australia flood hits Brisbane homes", "Australia", "Brisbane, Australia", "disaster"),
        ("Ecuador earthquake damages homes in Quito", "Ecuador", "Quito, Ecuador", "disaster"),
        ("Gaza airstrike kills residents", "Gaza", "Gaza", "conflict"),
    ]
    for i, (title, country, region, category) in enumerate(globals_):
        store.upsert_event({**_event(
            id=f"g{i}", title=title, summary=f"Officials reported the event in {region}.",
            category=category, country=country, region=region,
            severity=8.5, nigeria_impact=2.0, mentions=80,
            sources=[{"name": "RSS: BBC", "publisher": "BBC",
                      "url": f"https://www.bbc.com/news/articles/global-{i}"}],
            source="RSS: BBC"),
            "url": f"https://www.bbc.com/news/articles/global-{i}",
            "publisher": "BBC"})
    points = store.map_points(hours=24 * 365)
    assert 0 < len(points) <= 54
    nigeria = [p for p in points if p["country_label"] == "Nigeria"]
    assert len(nigeria) <= 16
    continents = {p["continent"] for p in points}
    assert {"Africa", "Europe", "Asia", "North America", "South America", "Oceania"} <= continents
    headlines = [p["headline"] for p in points]
    assert len(headlines) == len(set(headlines))
