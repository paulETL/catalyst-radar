import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.editorial import editorial_scope, specific_why
from app.presentation import merge_presented, present_event
from app.sources import (
    enrich_rss_events, extract_article_description, parse_rss, robots_allows,
)
from app.store import Store

BANNED = ("not clear yet", "close to home", "worth following closely",
          "could affect security in Nigeria", "reported, not yet confirmed")


def event(headline, url, publisher="Premium Times", category="politics",
          country="Nigeria", region="Lagos, Nigeria", severity=5.0, impact=7.5):
    return {
        "id": headline[:8], "title": headline, "summary": headline + ".",
        "category": category, "country": country, "region": region,
        "latitude": 6.5, "longitude": 3.4,
        "occurred_at": "2026-12-30T12:00:00+00:00",
        "first_seen_at": "2026-12-30T12:05:00+00:00",
        "last_seen_at": "2026-12-30T12:05:00+00:00",
        "severity": severity, "confidence": 0.5, "confidence_label": "medium",
        "nigeria_impact": impact, "rank_score": 5.0, "source_count": 1,
        "mentions": 1, "sources": [{"name": f"RSS: {publisher}", "url": url,
                                     "publisher": publisher,
                                     "seen_at": "2026-12-30T12:05:00+00:00"}],
        "affected_sectors": [], "why_it_matters": "", "watch_next": "",
        "timeline": [], "is_demo": False,
    }


def test_specific_why_names_people_and_transmission_path():
    cases = [
        ("Boko Haram kills 12 Cameroonian soldiers in ambush near Nigerian border",
         "conflict", "Lake Chad, Nigeria", ("border communities", "trade routes")),
        ("Lassa fever: Nigeria records 288 deaths, fatality rate rises to 22.3%",
         "health", "Nigeria", ("hospitals", "households")),
        ("AEDC gives reason for power outage in parts of Abuja",
         "energy", "Abuja, Nigeria", ("homes and businesses", "generator")),
        ("Ahead of 2027, APC trains agents in Jigawa on amended Electoral Act 2026",
         "politics", "Jigawa, Nigeria", ("party agents", "2027 elections")),
        ("FG, UNDP launch agro-tech innovation hub in Benue",
         "food", "Benue, Nigeria", ("farmers", "food supply")),
        ("INEC extends PVC collection deadline to January 7",
         "politics", "Nigeria", ("voters", "card they need to vote")),
    ]
    for headline, category, location, expected in cases:
        why = specific_why(headline=headline, category=category,
                           country="Nigeria", location=location)
        assert why
        for phrase in expected:
            assert phrase.lower() in why.lower()
        assert not any(b in why.lower() for b in BANNED)


def test_noise_and_routine_distant_hazards_leave_main_briefing():
    lifestyle = editorial_scope(
        headline="At Jackson's only East Asian grocery store a community finds a taste of home",
        category="world", country="", location="Location unclear",
        publisher="Columbus Dispatch", severity=3.1, nigeria_impact=4.5)
    assert lifestyle[0] == "exclude"
    opinion = editorial_scope(
        headline="Reflections on pragmatic politics, By A Writer",
        category="politics", country="Nigeria", location="Nigeria",
        publisher="Premium Times", severity=3.0, nigeria_impact=7.0)
    assert opinion[0] == "exclude"
    quake = editorial_scope(
        headline="Magnitude 6.0 earthquake near Lata, Solomon Islands",
        category="disaster", country="Solomon Islands", location="Lata",
        publisher="USGS", source="USGS", severity=7.5, nigeria_impact=2.1)
    assert quake[0] == "world"
    small_quake = editorial_scope(
        headline="Magnitude 4.5 earthquake near Bonin Islands, Japan",
        category="disaster", country="Japan", location="Bonin Islands",
        publisher="USGS", source="USGS", severity=6.6, nigeria_impact=2.0)
    assert small_quake[0] == "exclude"


def test_cross_publisher_corroboration_merges_and_labels_status():
    rows = [
        event("INEC extends PVC collection deadline to January 7",
              "https://dailypost.ng/2026/12/30/inec-extends-pvc-collection/",
              publisher="Daily Post"),
        event("2027: INEC extends PVC collection by one week",
              "https://www.channelstv.com/2026/12/30/inec-extends-pvc-collection/",
              publisher="Channels TV"),
        event("2027 election: INEC extends PVC collection deadline to January 7",
              "https://nairametrics.com/2026/12/30/inec-extends-pvc-collection/",
              publisher="Nairametrics", category="economy"),
    ]
    merged = merge_presented(rows)
    assert len(merged) == 1
    assert merged[0]["status_label"] == "Multiple outlets report"
    assert merged[0]["publisher_count"] == 3
    assert set(merged[0]["publisher_names"]) == {"Daily Post", "Channels TV", "Nairametrics"}
    assert merged[0]["confidence"] >= 0.86
    assert "voters" in merged[0]["why_nigeria"].lower()


def test_single_outlet_and_official_status_language():
    single = present_event(event(
        "AEDC gives reason for power outage in parts of Abuja",
        "https://www.premiumtimesng.com/aedc-power-outage-abuja.html",
        category="energy", region="Abuja, Nigeria"))
    assert single["status_label"] in {"One outlet reports", "Developing"}
    assert "not yet confirmed" not in single["status_label"].lower()
    assert "restoration" in single["what_is_unconfirmed"].lower()

    official = present_event(event(
        "Magnitude 6.0 earthquake near San Antonio de los Cobres, Argentina",
        "https://earthquake.usgs.gov/earthquakes/eventpage/test",
        publisher="USGS", category="disaster", country="Argentina",
        region="San Antonio de los Cobres, Argentina", severity=8.5, impact=2.3))
    assert official["status_label"] == "Official record"
    assert official["briefing_scope"] == "world"


RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Lassa fever: Nigeria records 288 deaths, fatality rate rises to 22.3%</title>
<link>https://www.premiumtimesng.com/health/lassa-fever-deaths.html?utm_source=rss</link>
<description>Nigeria has recorded 288 Lassa fever deaths this year, health officials said.
The post Lassa fever appeared first on Premium Times.</description>
<category>Health</category><pubDate>Wed, 30 Dec 2026 12:00:00 +0000</pubDate></item>
<item><title>Reflections on politics, By A Writer</title>
<link>https://www.premiumtimesng.com/opinion/reflections.html</link>
<description>An opinion column.</description><category>Opinion</category>
<pubDate>Wed, 30 Dec 2026 11:00:00 +0000</pubDate></item>
</channel></rss>"""


def test_rss_parsing_filters_opinion_and_keeps_specifics():
    events = parse_rss(RSS, "Premium Times")
    assert len(events) == 1
    assert events[0]["briefing_scope"] == "main"
    assert "288" in events[0]["summary"]
    assert "appeared first" not in events[0]["summary"]
    assert "utm_source" not in events[0]["url"]
    assert "hospitals" in events[0]["why_it_matters"].lower()


def test_article_metadata_and_robots_helpers():
    page = '<html><head><meta property="og:description" content="Health officials said 288 people have died and hospitals in affected states are isolating new cases."></head></html>'
    assert "288 people" in extract_article_description(page)
    assert robots_allows("User-agent: *\nDisallow: /private/\n", "/news/story") is True
    assert robots_allows("User-agent: *\nDisallow: /private/\n", "/private/story") is False
    assert robots_allows(
        "User-agent: CatalystRadar\nDisallow: /news/\n\nUser-agent: *\nAllow: /\n",
        "/news/story") is False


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
            return _Response("User-agent: *\nAllow: /\n")
        return _Response(
            '<meta property="og:description" content="Health officials said 288 people '
            'have died, the fatality rate is 22.3 percent, and hospitals in affected '
            'states are isolating suspected cases while contact tracing continues.">')


def test_enrichment_uses_metadata_and_falls_back_cleanly(tmp_path, monkeypatch):
    monkeypatch.setenv("CATALYST_ARTICLE_CACHE", str(tmp_path / "cache.json"))
    events = parse_rss(RSS, "Premium Times")
    enriched = asyncio.run(enrich_rss_events(_Client(), events))
    assert len(enriched) == 1
    assert "contact tracing" in enriched[0]["summary"]
    assert enriched[0]["briefing_scope"] == "main"


def test_store_default_feed_is_main_only(tmp_path):
    store = Store(tmp_path / "t.db")
    base = event("Lassa fever: Nigeria records 288 deaths",
                 "https://www.premiumtimesng.com/health/lassa.html",
                 category="health", region="Nigeria", severity=8.0, impact=8.8)
    base.update({"source": "RSS: Premium Times", "publisher": "Premium Times",
                 "confidence_label": "medium", "affected_sectors": ["health"],
                 "why_it_matters": "Hospitals and households are affected.",
                 "watch_next": "Watch cases by state."})
    store.upsert_event(base)
    quake = event("Magnitude 6.0 earthquake near Lata, Solomon Islands",
                  "https://earthquake.usgs.gov/test", publisher="USGS",
                  category="disaster", country="Solomon Islands",
                  region="Lata, Solomon Islands", severity=7.4, impact=2.1)
    quake.update({"source": "USGS", "publisher": "USGS",
                  "confidence_label": "high", "affected_sectors": ["weather_flooding"],
                  "why_it_matters": "", "watch_next": "Watch damage reports."})
    store.upsert_event(quake)
    assert [e["headline"] for e in store.query_events(hours=24 * 365)] == [base["title"]]
    assert store.query_events(hours=24 * 365, scope="world")[0]["headline"].startswith("Magnitude")


def test_kaduna_ambush_uses_actual_place_not_border_template():
    headline = "Kaduna: 4 security personnel feared killed in ambush"
    summary = ("Four security personnel were feared killed when gunmen ambushed "
               "a patrol near Kafanchan in Kaduna State.")
    why = specific_why(headline=headline, summary=summary, category="conflict",
                       country="Nigeria", location="Kaduna, Nigeria")
    assert why
    assert "Kafanchan in Kaduna State" in why
    assert "security personnel" in why.lower()
    assert "patrol" in why.lower()
    assert "Lake Chad" not in why
    assert "Cameroon" not in why
    assert "border" not in why.lower()
    assert "cross-border trade" not in why.lower()


def test_border_language_requires_explicit_border_story():
    inland = specific_why(
        headline="Boko Haram ambush kills soldiers in Borno",
        summary="Soldiers were ambushed on a road in Borno State.",
        category="conflict", country="Nigeria", location="Borno, Nigeria")
    assert inland
    assert "Lake Chad" not in inland
    assert "Cameroon frontier" not in inland
    border = specific_why(
        headline="Boko Haram kills soldiers in ambush near Nigerian border",
        summary="The ambush happened near Lake Chad and the Cameroon frontier.",
        category="conflict", country="Nigeria", location="Lake Chad, Nigeria")
    assert border and "Lake Chad" in border and "Cameroon frontier" in border


def test_truncated_endsars_headline_repaired_or_excluded():
    from app.editorial import is_truncated_headline, repair_headline
    bad = "I didnt instruct endsars protesters to"
    assert is_truncated_headline(bad)
    assert repair_headline(bad, "") == ""
    scope, reason, why = editorial_scope(
        headline=bad, summary="", category="conflict", country="Nigeria",
        location="Lagos, Nigeria", publisher="Daily Post", severity=6.0,
        nigeria_impact=7.5)
    assert scope == "exclude"
    assert "truncated" in reason
    assert why is None

    repaired = repair_headline(
        bad,
        "A former official said he did not instruct EndSARS protesters to be "
        "shot and called for the inquiry records to be published.")
    assert repaired
    assert not is_truncated_headline(repaired)
    why = specific_why(headline=repaired, summary=repaired, category="politics",
                       country="Nigeria", location="Lagos, Nigeria")
    assert why
    assert "accountability" in why.lower()
    assert "farms" not in why.lower()
    assert "schools" not in why.lower()


def test_truncated_rss_item_without_repair_is_dropped():
    rss = """<?xml version="1.0"?><rss><channel>
    <item><title>I didnt instruct endsars protesters to</title>
    <link>https://dailypost.ng/2026/12/30/endsars/</link>
    <description>Short.</description><category>Politics</category>
    <pubDate>Wed, 30 Dec 2026 12:00:00 +0000</pubDate></item>
    </channel></rss>"""
    assert parse_rss(rss, "Daily Post") == []


def test_security_why_varies_by_event_type_and_place():
    cases = [
        ("Gunmen attack village in Benue, many feared dead",
         "Armed men attacked a village in Benue State.", "Benue, Nigeria"),
        ("Kidnapped students rescued in Kaduna",
         "Security operatives rescued kidnapped students near Kaduna.", "Kaduna, Nigeria"),
        ("Traders kidnapped on Abuja highway",
         "Gunmen kidnapped traders travelling on the Abuja highway.", "Abuja, Nigeria"),
        ("Court orders compensation for EndSARS protesters in Lagos",
         "The court ordered compensation for EndSARS protesters.", "Lagos, Nigeria"),
        ("Four security personnel feared killed in Kaduna ambush",
         "A patrol was ambushed near Kafanchan, Kaduna State.", "Kaduna, Nigeria"),
    ]
    whys = [specific_why(headline=h, summary=s, category="conflict",
                         country="Nigeria", location=loc) for h, s, loc in cases]
    assert all(whys)
    assert len(set(whys)) == len(whys)
    assert "flight from their homes" in whys[0]
    assert "medical" in whys[1] and "trauma" in whys[1]
    assert "ransom" in whys[2]
    assert "accountability" in whys[3]
    assert "farms" not in whys[3].lower()
    assert "Kafanchan" in whys[4]


def test_briefing_order_balances_top_twelve():
    from app.editorial import briefing_order
    events = []
    for i in range(10):
        events.append({"headline": f"Gunmen ambush travellers in Kaduna {i}",
                       "category": "conflict", "rank_score": 9.0 - i * 0.05,
                       "nigeria_impact": 7.8})
    for headline, category, rank in [
        ("Lassa fever deaths rise across Nigeria", "health", 8.1),
        ("Naira weakens as inflation pressures households", "economy", 8.0),
        ("Fuel price rise hits transport fares", "energy", 7.9),
        ("INEC extends PVC collection deadline", "politics", 7.7),
        ("Flooding cuts Lokoja highway", "disaster", 7.6),
        ("Rice prices rise in Nigerian markets", "food", 7.5),
        ("Port congestion delays imports into Lagos", "transport", 7.4),
        ("Telecom outage disrupts mobile banking", "technology", 7.3),
        ("Hospitals warn over medicine shortages", "health", 7.2),
        ("Government budget faces revenue shortfall", "economy", 7.1),
    ]:
        events.append({"headline": headline, "category": category,
                       "rank_score": rank, "nigeria_impact": 8.0})
    ordered = briefing_order(events, top_n=12)
    top = ordered[:12]
    assert len(top) == 12
    assert sum(e["category"] == "conflict" for e in top) <= 5
    assert {"health", "economy", "energy", "politics", "disaster", "food"} <= {
        e["category"] for e in top}
    assert len(ordered) == len(events)


def test_contaminated_kaduna_row_does_not_inherit_border_summary():
    row = event(
        "Kaduna 4 security personnel feared killed in ambush",
        "https://dailytrust.com/kaduna-4-security-personnel-feared-killed-in-ambush/",
        publisher="Daily Trust", category="conflict",
        region="Kafanchan, Kaduna, Nigeria", severity=7.5, impact=8.5)
    row["summary"] = ("Boko Haram kills 12 Cameroonian soldiers in ambush near "
                      "Nigerian border. A patrol was deployed near Lake Chad.")
    presented = present_event(row)
    assert presented["briefing_scope"] == "main"
    assert "Lake Chad" not in presented["plain_summary"]
    assert "Cameroonian" not in presented["plain_summary"]
    assert "Kafanchan in Kaduna State" in presented["why_nigeria"]
    assert "border" not in presented["why_nigeria"].lower()
