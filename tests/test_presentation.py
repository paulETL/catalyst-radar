import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.presentation import (
    clean_location, country_name, headline_from_url, merge_presented,
    present_event, score_label, confidence_label,
)
from app.sources import parse_gdelt_tsv
from app.store import Store

LAKE_CHAD_URL = ("https://www.premiumtimesng.com/foreign/world-foreign/"
                 "935758-boko-haram-kills-12-cameroonian-soldiers-in-ambush-near-nigerian-border.html")

def old_event(title, summary, url=LAKE_CHAD_URL, **kw):
    ev = {"id": kw.pop("id", title[:6]), "title": title, "summary": summary,
          "category": "conflict", "country": "NI",
          "region": "Lake Chad, Nigeria (general), Nigeria",
          "latitude": 13.3, "longitude": 14.1,
          "occurred_at": "2026-12-30T14:15:00+00:00",
          "first_seen_at": "2026-12-30T14:20:00+00:00",
          "last_seen_at": "2026-12-30T14:20:00+00:00",
          "severity": 7.1, "confidence": 0.58, "confidence_label": "medium",
          "nigeria_impact": 8.5, "rank_score": 7.4, "source_count": 1,
          "mentions": 15, "sources": [{"name": "GDELT", "url": url,
                                       "seen_at": "2026-12-30T14:20:00+00:00"}],
          "affected_sectors": ["security"],
          "why_it_matters": "Direct or strong transmission to Nigeria via security.",
          "watch_next": "Casualty confirmation.", "timeline": [], "is_demo": False}
    ev.update(kw)
    return ev

def test_headline_from_url_slug():
    assert headline_from_url(LAKE_CHAD_URL) == \
        "Boko Haram kills 12 Cameroonian soldiers in ambush near Nigerian border"
    kaduna = headline_from_url(
        "https://www.premiumtimesng.com/health/health-news/935772-kaduna-records-27-drop-in-maternal-mortality-29-4-in-under-five-deaths-official.html")
    assert "27% drop" in kaduna and "29.4% in under-five deaths" in kaduna
    assert headline_from_url("https://example.com/a") == ""
    assert headline_from_url("https://example.com/123456") == ""

def test_clean_location_and_country():
    assert clean_location("Lake Chad, Nigeria (general), Nigeria", "NI") == "Lake Chad, Nigeria"
    assert clean_location("Kaduna State, Kaduna, Nigeria", "NI") == "Kaduna State, Nigeria"
    assert clean_location("Abuja, Abuja Federal Capital Territory, Nigeria", "NI") == \
        "Abuja, Federal Capital Territory, Nigeria"
    assert country_name("NI") == "Nigeria"
    assert country_name("LY") == "Libya"
    assert country_name("ZZ") == ""  # unknown codes are never shown raw

def test_old_event_presentation_is_plain_english():
    e = present_event(old_event("Fight reported in Lake Chad, Nigeria (general), Nigeria",
                                "GDELT event code 190, tone -10, 5 mentions."))
    assert e["headline"].startswith("Boko Haram kills 12")
    assert e["location_label"] == "Lake Chad, Nigeria"
    assert e["country_label"] == "Nigeria"
    assert "event code" not in e["plain_summary"] and "tone" not in e["plain_summary"]
    assert "Premium Times reports" in e["plain_summary"]
    assert e["status_label"] in {"One outlet reports", "Developing"}
    assert e["impact_label"] == "very high"
    assert e["assessment"]["nigeria_impact"]["label"] == "very high"
    assert "transmission" not in e["why_nigeria"]
    assert e["what_is_unconfirmed"]
    assert e["sources"][0]["publisher"] == "Premium Times"

def test_score_and_confidence_labels():
    assert score_label(8.5) == "very high"
    assert score_label(7.1) == "high"
    assert score_label(2.3) == "very low"
    assert confidence_label(0.58) == "partly supported"
    assert confidence_label(0.8) == "well supported"
    assert confidence_label(0.35) == "early report"

def test_same_article_coded_rows_merge_into_one_story():
    rows = [
        old_event("Fight reported in Lake Chad, Nigeria (general), Nigeria",
                  "GDELT event code 190, tone -10, 5 mentions.", id="a"),
        old_event("Assault reported in Lake Chad, Nigeria (general), Nigeria",
                  "GDELT event code 180, tone -10, 6 mentions.", id="b"),
        old_event("Force posture reported in Lake Chad, Nigeria (general), Nigeria",
                  "GDELT event code 154, tone -10, 2 mentions.", id="c", severity=6.6),
    ]
    merged = merge_presented(rows)
    assert len(merged) == 1
    assert merged[0]["headline"].startswith("Boko Haram kills 12")
    assert merged[0]["mentions"] == 45

def test_store_merges_same_article_on_write(tmp_path):
    store = Store(tmp_path / "t.db")
    base = {"title": "Boko Haram kills 12 Cameroonian soldiers in ambush near Nigerian border",
            "summary": "Premium Times reports the ambush. Details are provisional.",
            "category": "conflict", "country": "Nigeria", "region": "Lake Chad, Nigeria",
            "latitude": 13.3, "longitude": 14.1,
            "occurred_at": "2026-12-30T14:15:00+00:00", "source": "GDELT",
            "url": LAKE_CHAD_URL, "mentions": 5, "severity": 7.1, "confidence": 0.58,
            "confidence_label": "medium", "nigeria_impact": 8.5, "rank_score": 7.4,
            "affected_sectors": ["security"], "why_it_matters": "Security near Nigeria.",
            "watch_next": "Watch for confirmation."}
    assert store.upsert_event(base) is True
    assert store.upsert_event(dict(base, mentions=6)) is False
    assert store.upsert_event(dict(base, title="Attack reported in Lake Chad, Nigeria",
                                   mentions=2)) is False
    events = store.query_events(hours=24 * 365)
    assert len(events) == 1
    assert events[0]["headline"].startswith("Boko Haram")

def test_gdelt_new_events_have_readable_headline_and_summary():
    row = [""] * 61
    row[7] = "NI"; row[26] = "190"; row[30] = "-6.0"; row[31] = "40"
    row[34] = "-3.5"; row[52] = "Lake Chad, Nigeria (general), Nigeria"
    row[53] = "NI"; row[56] = "13.3"; row[57] = "14.1"
    row[59] = "20261230120000"; row[60] = LAKE_CHAD_URL
    evs = parse_gdelt_tsv("\t".join(row))
    assert len(evs) == 1
    assert evs[0]["title"].startswith("Boko Haram kills 12")
    assert evs[0]["country"] == "Nigeria"
    assert evs[0]["region"] == "Lake Chad, Nigeria"
    assert "event code" not in evs[0]["summary"]
    assert "Premium Times reports" in evs[0]["summary"]

def test_foreign_article_geocoded_only_to_nigeria_is_not_close_to_home():
    e = present_event(old_event(
        "Statement reported in Nigeria", "GDELT event code 010, tone 1, 4 mentions.",
        url="https://www.popsci.com/health/second-sleep-middle-ages/",
        region="Nigeria", category="politics", severity=3.1, nigeria_impact=7.1,
        affected_sectors=[]))
    assert e["location_label"] == "Location unclear"
    assert e["nigeria_impact"] <= 4.5
    assert e["briefing_scope"] == "exclude"
