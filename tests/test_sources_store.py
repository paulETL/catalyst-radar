import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.sources import parse_usgs, parse_eonet, parse_gdelt_tsv, seed_events
from app.store import Store, cluster_key

def gdelt_row(country="NI", geo="Lagos, Nigeria", mentions="40", goldstein="-6.0", code="190", url="https://example.com/a"):
    row = [""] * 61
    row[7] = country; row[26] = code; row[30] = goldstein; row[31] = mentions
    row[34] = "-3.5"; row[52] = geo; row[53] = country; row[56] = "6.5"; row[57] = "3.4"
    row[59] = "20261230120000"; row[60] = url
    return "\t".join(row)

def test_parse_usgs():
    payload = {"features": [{"properties": {"mag": 6.2, "place": "10km S of Testville, Nigeria",
              "time": 1767096000000, "url": "https://usgs.example/1", "title": "M 6.2 - Testville"},
              "geometry": {"coordinates": [3.4, 6.5, 10]}}]}
    evs = parse_usgs(payload)
    assert len(evs) == 1 and evs[0]["severity"] >= 7 and evs[0]["latitude"] == 6.5

def test_parse_eonet():
    payload = {"events": [{"title": "Wildfire Alpha", "description": "Burning",
              "categories": [{"id": "wildfires", "title": "Wildfires"}],
              "geometry": [{"date": "2026-12-30T10:00:00Z", "coordinates": [8.0, 9.0]}],
              "sources": [{"url": "https://example.com/fire"}]}]}
    evs = parse_eonet(payload)
    assert evs[0]["category"] == "disaster" and evs[0]["longitude"] == 8.0

def test_gdelt_filter_keeps_nigeria_and_major_drops_noise():
    text = "\n".join([
        gdelt_row(),  # Nigeria, keep
        gdelt_row(country="US", geo="Ohio, United States", mentions="2", goldstein="1.0", url="https://example.com/b"),  # noise, drop
        gdelt_row(country="LY", geo="Tripoli, Libya", mentions="80", goldstein="-8.0", url="https://example.com/c"),  # major, keep
    ])
    evs = parse_gdelt_tsv(text)
    assert len(evs) == 2
    assert any(e["country"] == "Nigeria" for e in evs)

def test_store_dedupe_cluster_merge(tmp_path):
    store = Store(tmp_path / "t.db")
    ev = seed_events()[0]
    assert store.upsert_event(ev) is True
    ev2 = dict(ev, source="GDELT", url="https://example.com/other", mentions=10)
    assert store.upsert_event(ev2) is False  # same cluster merges
    events = store.query_events(hours=24 * 30)
    assert len(events) == 1 and events[0]["source_count"] == 2
    assert cluster_key("Oil attack in Lagos", "energy", "NI", "2026-12-30T12:00:00+00:00") == \
           cluster_key("Oil attack in Lagos", "energy", "NI", "2026-12-30T13:00:00+00:00")

def test_watchlist_matching(tmp_path):
    store = Store(tmp_path / "t.db")
    for e in seed_events():
        store.upsert_event(e)
    wl = store.create_watchlist("Oil watch", "", ["oil"], [], [], 0)
    assert wl["matching_events"] and "Oil" in wl["matching_events"][0]["title"]
    assert store.delete_watchlist(wl["id"]) is True
