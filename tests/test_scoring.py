import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.scoring import categorize, score_event, rank_score

def test_categorize():
    assert categorize("Oil pipeline explosion") == "energy"
    assert categorize("Naira falls as central bank holds rate") == "economy"
    assert categorize("Flood displaces families") == "disaster"

def test_nigeria_impact_direct_vs_transmission_vs_remote():
    direct = score_event(title="Fuel price rises in Lagos, Nigeria", category="energy", country="Nigeria")
    transmission = score_event(title="OPEC cuts crude oil output, shipping costs rise", category="energy", country="Saudi Arabia")
    remote = score_event(title="Local council opens library", category="world", country="Canada")
    assert direct["nigeria_impact"] >= 7
    assert transmission["nigeria_impact"] > remote["nigeria_impact"]
    assert remote["nigeria_impact"] < 4

def test_confidence_official_and_sources():
    one = score_event(title="Attack reported", category="conflict", source_count=1)
    many = score_event(title="Attack reported", category="conflict", source_count=6, mentions=100)
    official = score_event(title="M6.1 earthquake", category="disaster", magnitude=6.1, official_source=True)
    assert many["confidence"] > one["confidence"]
    assert official["confidence_label"] == "high"
    assert official["severity"] >= 7

def test_rank_decay():
    assert rank_score(8, 8, 0.8, 1) > rank_score(8, 8, 0.8, 70)
