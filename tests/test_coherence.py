import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.coherence import headlines_same_story, image_coherent, summary_coherent
from app.images import choose_image, event_image, normalise_image
from app.presentation import merge_presented, present_event
from app.store import Store

OWERI_HEADLINE = ("'I can't see runway': Keyamo reveals pilot's final "
                  "communication before Owerri crash")
WIKE_SUMMARY = (
    "A member of the House of Representatives, Abdulmumin Jibrin, has "
    "commended President Bola Tinubu's administration and the Minister of "
    "the Federal Capital Territory (FCT), Barr. Nyesom Wike, for restoring "
    "a sense of belonging among Abuja indigenes through infrastructure "
    "development and renewed attention to satellite communities.")
AEDC_IMAGE = "https://cdn.example.com/uploads/AEDC.jpg"


def event(title, summary, url, *, publisher="Premium Times", category="transport",
          region="Owerri, Nigeria", image_url="", image_alt=""):
    source = {"name": f"RSS: {publisher}", "url": url, "publisher": publisher,
              "seen_at": "2026-12-30T12:00:00+00:00"}
    if image_url:
        source.update({"image_url": image_url, "image_source": publisher,
                       "image_alt": image_alt, "image_caption": f"Image: {publisher}",
                       "image_width": 1200, "image_height": 675})
    return {
        "id": title[:8], "title": title, "summary": summary,
        "category": category, "country": "Nigeria", "region": region,
        "latitude": 5.48, "longitude": 7.03,
        "occurred_at": "2026-12-30T12:00:00+00:00",
        "first_seen_at": "2026-12-30T12:05:00+00:00",
        "last_seen_at": "2026-12-30T12:05:00+00:00",
        "severity": 8.0, "confidence": 0.58, "confidence_label": "medium",
        "nigeria_impact": 8.5, "rank_score": 7.5, "source_count": 1,
        "mentions": 5, "affected_sectors": [], "why_it_matters": "",
        "watch_next": "", "timeline": [], "is_demo": False,
        "source": f"RSS: {publisher}", "publisher": publisher, "url": url,
        "sources": [source],
        "image_url": image_url, "image_source": publisher if image_url else "",
        "image_alt": image_alt, "image_caption": f"Image: {publisher}" if image_url else "",
        "image_width": 1200 if image_url else 0,
        "image_height": 675 if image_url else 0,
    }


def test_screenshot_contamination_summary_and_image_rejected_at_read_time():
    contaminated = event(
        OWERI_HEADLINE, WIKE_SUMMARY,
        "https://www.premiumtimesng.com/news/i-cant-see-runway-keyamo-reveals-pilots-final-communication-before-owerri-crash.html",
        image_url=AEDC_IMAGE,
        image_alt="AEDC Abuja Electricity Distribution Company")
    # Contaminated merged sources ride along in the stored row.
    contaminated["sources"] += [
        {"name": "RSS: Premium Times", "publisher": "Premium Times",
         "url": "https://www.premiumtimesng.com/news/aedc-gives-reason-for-power-outage-in-parts-of-abuja.html",
         "seen_at": "2026-12-30T12:00:00+00:00",
         "image_url": AEDC_IMAGE, "image_source": "Premium Times",
         "image_alt": "AEDC Abuja Electricity Distribution Company",
         "image_width": 1200, "image_height": 675},
        {"name": "RSS: Premium Times", "publisher": "Premium Times",
         "url": "https://www.premiumtimesng.com/news/jibrin-commends-tinubu-wike-for-restoring-belonging-among-abuja-indigenes.html",
         "seen_at": "2026-12-30T12:00:00+00:00"},
    ]
    presented = present_event(contaminated)
    assert "Wike" not in presented["plain_summary"]
    assert "Abuja indigenes" not in presented["plain_summary"]
    assert "Owerri crash" in presented["plain_summary"]
    assert presented["image_url"] == ""  # branded fallback, not AEDC logo
    assert presented["publisher_count"] == 1
    assert all("aedc" not in s["url"] and "wike" not in s["url"]
               for s in presented["sources"])


def test_summary_contradiction_rejection_and_legitimate_detail():
    assert not summary_coherent(OWERI_HEADLINE, WIKE_SUMMARY,
                                location="Owerri, Nigeria")
    assert not summary_coherent(
        "Kaduna 4 security personnel feared killed in ambush",
        "Boko Haram kills 12 Cameroonian soldiers in ambush near Nigerian border.",
        location="Kaduna, Nigeria")
    assert summary_coherent(
        "Lassa fever: Nigeria records 288 deaths; fatality rate rises to 22.3%",
        "Health officials said 288 people have died and hospitals in affected "
        "states are isolating suspected cases.", location="Nigeria")
    assert summary_coherent(
        "AEDC gives reason for power outage in parts of Abuja",
        "The Abuja Electricity Distribution Company said a fault caused the "
        "outage and engineers were working to restore supply.",
        location="Abuja, Nigeria")


def test_different_stories_never_merge_on_vague_overlap():
    owerri = event(
        OWERI_HEADLINE,
        "The pilot told controllers he could not see the runway before the "
        "Owerri crash, Aviation Minister Festus Keyamo said.",
        "https://www.premiumtimesng.com/news/i-cant-see-runway-keyamo-reveals-pilots-final-communication-before-owerri-crash.html")
    aedc = event(
        "AEDC gives reason for power outage in parts of Abuja",
        "The Abuja Electricity Distribution Company said a fault caused the "
        "outage in parts of Abuja.",
        "https://www.premiumtimesng.com/news/aedc-gives-reason-for-power-outage-in-parts-of-abuja.html",
        category="energy", region="Abuja, Nigeria",
        image_url=AEDC_IMAGE,
        image_alt="AEDC Abuja Electricity Distribution Company")
    wike = event(
        "Jibrin commends Tinubu, Wike for restoring belonging among Abuja indigenes",
        WIKE_SUMMARY,
        "https://www.premiumtimesng.com/news/jibrin-commends-tinubu-wike-for-restoring-belonging-among-abuja-indigenes.html",
        category="politics", region="Abuja, Nigeria")
    merged = merge_presented([owerri, aedc, wike])
    assert len(merged) == 3
    by_headline = {e["headline"]: e for e in merged}
    assert "Wike" not in by_headline[OWERI_HEADLINE]["plain_summary"]
    assert by_headline[OWERI_HEADLINE]["image_url"] == ""
    assert not headlines_same_story(OWERI_HEADLINE, aedc["title"],
                                    location_a="Owerri, Nigeria",
                                    location_b="Abuja, Nigeria")
    # Genuine corroboration still merges.
    assert headlines_same_story(
        "INEC extends PVC collection deadline to January 7",
        "2027: INEC extends PVC collection by one week")


def test_wrong_image_and_company_logo_rejected():
    assert not image_coherent(
        OWERI_HEADLINE, url=AEDC_IMAGE,
        alt="AEDC Abuja Electricity Distribution Company",
        location="Owerri, Nigeria")
    assert normalise_image(
        {"url": AEDC_IMAGE, "width": 1200, "height": 675,
         "alt": "AEDC Abuja Electricity Distribution Company"},
        headline=OWERI_HEADLINE, location="Owerri, Nigeria")["image_url"] == ""
    # Even on an AEDC story, the company logo is not report photography.
    assert normalise_image(
        {"url": AEDC_IMAGE, "width": 1200, "height": 675,
         "alt": "AEDC Abuja Electricity Distribution Company"},
        headline="AEDC gives reason for power outage in parts of Abuja",
        location="Abuja, Nigeria")["image_url"] == ""
    chosen = choose_image([
        {"url": AEDC_IMAGE, "width": 1600, "height": 900, "source": "og:image",
         "alt": "AEDC Abuja Electricity Distribution Company",
         "source_headline": "AEDC gives reason for power outage in parts of Abuja"},
        {"url": "https://cdn.example.com/uploads/owerri-runway.jpg",
         "width": 1200, "height": 675, "alt": "Runway at Owerri airport",
         "source_headline": OWERI_HEADLINE},
    ], publisher="Premium Times", headline=OWERI_HEADLINE,
        location="Owerri, Nigeria")
    assert chosen["image_url"].endswith("owerri-runway.jpg")
    # Top-level image with only a mismatched source is not trusted.
    assert event_image(
        {"image_url": AEDC_IMAGE, "image_alt": "AEDC",
         "sources": [{"url": "https://example.com/aedc-power-outage-abuja",
                      "publisher": "Premium Times", "image_url": AEDC_IMAGE,
                      "image_alt": "AEDC", "image_width": 1200,
                      "image_height": 675}]},
        headline=OWERI_HEADLINE, location="Owerri, Nigeria")["image_url"] == ""


def test_store_write_never_pairs_title_with_other_story_summary_or_image(tmp_path):
    store = Store(tmp_path / "coherence.db")
    owerri = event(
        OWERI_HEADLINE,
        "The pilot told controllers he could not see the runway before the "
        "Owerri crash, Aviation Minister Festus Keyamo said.",
        "https://www.premiumtimesng.com/news/i-cant-see-runway-keyamo-reveals-pilots-final-communication-before-owerri-crash.html")
    aedc = event(
        "AEDC gives reason for power outage in parts of Abuja",
        "The Abuja Electricity Distribution Company said a fault caused the "
        "outage in parts of Abuja and engineers were restoring supply.",
        "https://www.premiumtimesng.com/news/aedc-gives-reason-for-power-outage-in-parts-of-abuja.html",
        category="transport", region="Abuja, Nigeria",
        image_url=AEDC_IMAGE,
        image_alt="AEDC Abuja Electricity Distribution Company")
    wike = event(
        "Jibrin commends Tinubu, Wike for restoring belonging among Abuja indigenes",
        WIKE_SUMMARY,
        "https://www.premiumtimesng.com/news/jibrin-commends-tinubu-wike-for-restoring-belonging-among-abuja-indigenes.html",
        category="transport", region="Abuja, Nigeria")
    assert store.upsert_event(owerri) is True
    assert store.upsert_event(aedc) is True
    assert store.upsert_event(wike) is True
    feed = store.query_events(hours=24 * 365, scope="all", limit=20)
    assert len(feed) == 3
    crash = next(e for e in feed if "Owerri crash" in e["headline"])
    assert "Wike" not in crash["plain_summary"]
    assert crash["image_url"] == ""
