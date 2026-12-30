import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.images import choose_image, image_score, normalise_image
from app.presentation import present_event
from app.sources import enrich_rss_events, extract_article_image, parse_rss
from app.store import Store

ROOT = Path(__file__).resolve().parents[1]

RSS_MEDIA = """<?xml version="1.0"?>
<rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item>
<title>Lassa fever: Nigeria records 288 deaths, fatality rate rises to 22.3%</title>
<link>https://www.premiumtimesng.com/health/lassa-fever-deaths.html</link>
<description>Nigeria has recorded 288 Lassa fever deaths this year, health officials said.</description>
<category>Health</category>
<pubDate>Wed, 30 Dec 2026 12:00:00 +0000</pubDate>
<media:content url="https://cdn.premiumtimesng.com/wp-content/uploads/lassa-ward.jpg"
  medium="image" width="1200" height="675" />
<media:thumbnail url="https://cdn.premiumtimesng.com/wp-content/uploads/lassa-thumb.jpg"
  width="150" height="84" />
</item>
<item>
<title>INEC extends PVC collection deadline to January 7</title>
<link>https://dailypost.ng/2026/12/30/inec-extends-pvc/</link>
<description><![CDATA[<p>Voters gain more time.</p>
<img src="https://dailypost.ng/wp-content/uploads/pvc-queue-300.jpg" width="300" height="169" alt="Voters queuing">
<img srcset="https://dailypost.ng/wp-content/uploads/pvc-queue-600.jpg 600w,
             https://dailypost.ng/wp-content/uploads/pvc-queue-1200.jpg 1200w" alt="PVC queue">]]></description>
<category>Politics</category>
<pubDate>Wed, 30 Dec 2026 11:00:00 +0000</pubDate>
<enclosure url="https://dailypost.ng/wp-content/uploads/site-logo.png"
  type="image/png" length="4000" />
</item>
</channel></rss>"""


def test_rss_media_content_and_embedded_images():
    events = parse_rss(RSS_MEDIA, "Premium Times")
    assert len(events) == 2
    lassa, inec = events
    assert lassa["image_url"].endswith("lassa-ward.jpg")
    assert lassa["image_width"] == 1200
    assert lassa["image_source"] == "Premium Times"
    assert "Lassa fever" in lassa["image_alt"]
    # Largest srcset rendition wins; logo enclosure is rejected.
    assert inec["image_url"].endswith("pvc-queue-1200.jpg")
    assert inec["image_alt"] == "PVC queue"


def test_image_validation_rejects_pixels_logos_and_tiny_images():
    assert image_score("https://example.com/tracking-pixel.gif", 1, 1) == 0
    assert image_score("https://example.com/assets/logo.png", 800, 200) == 0
    assert image_score("https://example.com/photo.jpg", 120, 80) == 0
    assert image_score("data:image/png;base64,abc") == 0
    assert image_score("https://cdn.example.com/uploads/story.jpg", 1200, 675) > 0
    chosen = choose_image([
        {"url": "https://cdn.example.com/uploads/small.jpg", "width": 320, "height": 180},
        {"url": "https://cdn.example.com/uploads/large.jpg", "width": 1600, "height": 900,
         "source": "og:image"},
        {"url": "https://cdn.example.com/uploads/large.jpg", "width": 1600, "height": 900},
    ], publisher="Punch", headline="Flood in Lokoja", location="Lokoja, Nigeria")
    assert chosen["image_url"].endswith("large.jpg")
    assert chosen["image_caption"] == "Image: Punch"
    assert normalise_image({"url": "//cdn.example.com/uploads/a.jpg"})["image_url"].startswith("https://")


def test_article_og_twitter_and_jsonld_image_extraction():
    page = """
    <meta property="og:image" content="/images/ward.jpg">
    <meta property="og:image:width" content="1200">
    <meta property="og:image:height" content="630">
    <meta property="og:image:alt" content="Health workers in a treatment ward">
    <meta name="twitter:image" content="https://cdn.example.com/twitter.jpg">
    """
    image = extract_article_image(
        page, base_url="https://www.premiumtimesng.com/health/story.html",
        publisher="Premium Times", headline="Lassa fever deaths rise")
    assert image["image_url"] == "https://www.premiumtimesng.com/images/ward.jpg"
    assert image["image_alt"] == "Health workers in a treatment ward"
    assert image["image_width"] == 1200

    jsonld = ('<script type="application/ld+json">{"@type":"NewsArticle",'
              '"image":{"@type":"ImageObject","url":"https://cdn.example.com/story.jpg",'
              '"width":1600,"height":900,"caption":"Flooded street in Lokoja"}}</script>')
    image = extract_article_image(jsonld, publisher="Punch")
    assert image["image_url"].endswith("story.jpg")
    assert "Flooded street" in image["image_caption"]


class _Response:
    def __init__(self, text):
        self.text = text
    def raise_for_status(self):
        return None
    async def __aenter__(self):
        return self
    async def __aexit__(self, *args):
        return False
    async def aiter_bytes(self):
        yield self.text.encode()


class _Client:
    def stream(self, method, url, headers=None):
        if url.endswith("/robots.txt"):
            return _Response("User-agent: *\nAllow: /\\n")
        return _Response(
            '<meta property="og:description" content="Health officials said 288 people '
            'have died and hospitals in affected states are isolating suspected cases '
            'while contact tracing continues across communities.">'
            '<meta property="og:image" content="https://cdn.premiumtimesng.com/uploads/lassa.jpg">'
            '<meta property="og:image:width" content="1200">'
            '<meta property="og:image:height" content="675">')


def test_enrichment_backfills_image_from_article_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_ARTICLE_CACHE", str(tmp_path / "cache.json"))
    rss = RSS_MEDIA.replace(
        '<media:content url="https://cdn.premiumtimesng.com/wp-content/uploads/lassa-ward.jpg"\n  medium="image" width="1200" height="675" />', "")
    rss = rss.replace(
        '<media:thumbnail url="https://cdn.premiumtimesng.com/wp-content/uploads/lassa-thumb.jpg"\n  width="150" height="84" />', "")
    events = parse_rss(rss, "Premium Times")
    assert events[0]["image_url"] == ""
    enriched = asyncio.run(enrich_rss_events(_Client(), events))
    assert enriched[0]["image_url"].endswith("/uploads/lassa.jpg")
    assert enriched[0]["image_source"] == "Premium Times"


def _event(**overrides):
    event = {
        "id": "img1", "title": "Flooding reported in Lokoja after heavy rain",
        "summary": "Flooding was reported in Lokoja after heavy rain.",
        "category": "disaster", "country": "Nigeria", "region": "Lokoja, Nigeria",
        "latitude": 7.8, "longitude": 6.74,
        "occurred_at": "2026-12-30T12:00:00+00:00",
        "first_seen_at": "2026-12-30T12:05:00+00:00",
        "last_seen_at": "2026-12-30T12:05:00+00:00",
        "severity": 7.0, "confidence": 0.5, "confidence_label": "medium",
        "nigeria_impact": 8.0, "rank_score": 6.0, "source_count": 1,
        "mentions": 1, "affected_sectors": ["weather_flooding"],
        "why_it_matters": "", "watch_next": "", "timeline": [], "is_demo": False,
        "source": "RSS: Punch", "publisher": "Punch",
        "url": "https://punchng.com/flooding-lokoja/",
        "sources": [{"name": "RSS: Punch", "url": "https://punchng.com/flooding-lokoja/",
                     "publisher": "Punch", "seen_at": "2026-12-30T12:05:00+00:00",
                     "image_url": "https://cdn.punchng.com/uploads/lokoja-flood.jpg",
                     "image_source": "Punch", "image_alt": "Flooded road in Lokoja",
                     "image_caption": "Image: Punch",
                     "image_width": 1200, "image_height": 675}],
    }
    event.update(overrides)
    return event


def test_api_presentation_and_store_expose_image_fields(tmp_path):
    presented = present_event(_event())
    assert presented["image_url"].endswith("lokoja-flood.jpg")
    assert presented["image_alt"] == "Flooded road in Lokoja"
    assert presented["image_caption"] == "Image: Punch"

    store = Store(tmp_path / "images.db")
    event = _event(image_url="https://cdn.punchng.com/uploads/lokoja-flood.jpg",
                   image_source="Punch", image_alt="Flooded road in Lokoja",
                   image_caption="Image: Punch", image_width=1200, image_height=675)
    assert store.upsert_event(event) is True
    feed = store.query_events(hours=24 * 365)
    assert feed[0]["image_url"].endswith("lokoja-flood.jpg")
    points = store.map_points(hours=24 * 365)
    assert points and points[0]["image_url"].endswith("lokoja-flood.jpg")

    # Re-fetching the same story with an image backfills an imageless row.
    store2 = Store(tmp_path / "backfill.db")
    bare = _event()
    bare["sources"] = [{**bare["sources"][0], "image_url": ""}]
    store2.upsert_event(bare)
    assert store2.query_events(hours=24 * 365)[0]["image_url"] == ""
    store2.upsert_event(event)
    assert store2.query_events(hours=24 * 365)[0]["image_url"].endswith("lokoja-flood.jpg")


def test_frontend_image_rendering_and_fallback_hooks():
    app = (ROOT / "frontend" / "app.js").read_text()
    css = (ROOT / "frontend" / "styles.css").read_text()
    assert "function imageFigure" in app
    assert 'imageFigure(e, "lead", true)' in app
    assert 'imageFigure(e, "thumb")' in app
    assert 'imageFigure(e, "card")' in app
    assert 'imageFigure(e, "signal")' in app
    assert 'imageFigure(e, "article", true)' in app
    assert 'loading="${eager ? "eager" : "lazy"}"' in app
    assert 'referrerpolicy="no-referrer"' in app
    assert "report-image-fallback" in app
    assert "Catalyst Radar signal" in app
    assert ".report-image.image-failed .report-image-fallback" in css
    assert "aspect-ratio:16/10" in css
