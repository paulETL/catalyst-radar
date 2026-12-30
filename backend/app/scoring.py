"""Transparent, rule-based scoring. No black box, no paid AI.

Every score can be explained from the rules below and is surfaced
in /api/methodology so users (and recruiters) can audit it.
"""
from __future__ import annotations
import re
from .editorial import specific_watch, specific_why

CATEGORIES: dict[str, list[str]] = {
    "energy": ["oil", "gas", "fuel", "petrol", "diesel", "pipeline", "refinery", "opec", "crude", "lng", "electricity", "power grid", "blackout", "power outage", "power supply"],
    "economy": ["naira", "inflation", "interest rate", "central bank", "currency", "forex", "fx", "debt", "tariff", "trade", "sanction", "recession", "gdp", "market crash"],
    "conflict": ["attack", "airstrike", "missile", "war", "troops", "militant", "terror", "bomb", "killed", "hostage", "insurgent", "bandit", "kidnap"],
    "disaster": ["earthquake", "flood", "wildfire", "volcano", "tsunami", "landslide", "drought", "storm", "hurricane", "cyclone", "explosion", "collapse"],
    "health": ["outbreak", "virus", "epidemic", "cholera", "ebola", "disease", "vaccine", "hospital", "fever", "mortality", "maternal", "lassa", "deaths"],
    "politics": ["election", "president", "parliament", "coup", "protest", "strike", "government", "policy", "court", "minister"],
    "transport": ["port", "shipping", "airport", "flight", "rail", "train", "road closure", "vessel", "canal", "blockade", "runway", "pilots", "plane crash", "aircraft"],
    "food": ["food", "wheat", "rice", "maize", "fertiliser", "fertilizer", "harvest", "famine", "grain", "agro-tech", "agriculture", "farmers"],
    "technology": ["cyber", "hack", "internet outage", "satellite", "semiconductor", "chip"],
}

NIGERIA_TERMS = ["nigeria", "nigerian", "lagos", "abuja", "naira", "dangote", "nnpc", "cbn", "port harcourt", "kano", "ibadan", "kaduna", "enugu", "niger delta"]
# Global shocks that reliably transmit to Nigeria even when Nigeria is unnamed.
TRANSMISSION_TERMS = {
    "oil": 3, "crude": 3, "opec": 3, "fuel": 2, "gas": 2, "wheat": 2, "grain": 2,
    "fertiliser": 2, "fertilizer": 2, "shipping": 2, "port": 1, "canal": 2,
    "dollar": 2, "interest rate": 2, "tariff": 1, "sanction": 1, "rice": 2,
}
SEVERE_TERMS = ["killed", "dead", "massive", "catastrophic", "emergency", "evacuat", "destroyed", "collapse", "explosion", "attack", "war", "crisis", "record", "severe", "major"]
SECTORS: dict[str, list[str]] = {
    "fuel_energy": ["oil", "fuel", "petrol", "diesel", "gas", "refinery", "pipeline", "electricity"],
    "fx_currency": ["naira", "dollar", "currency", "forex", "central bank", "interest rate", "inflation"],
    "food_prices": ["food", "wheat", "rice", "maize", "grain", "fertiliser", "fertilizer", "harvest", "flood", "drought"],
    "imports_shipping": ["port", "shipping", "vessel", "canal", "tariff", "trade", "import", "blockade"],
    "security": ["attack", "assault", "fight", "mass violence", "threat", "coercion", "militant", "terror", "kidnap", "bandit", "insurgent", "bomb", "troops"],
    "weather_flooding": ["flood", "storm", "rain", "drought", "wildfire", "heatwave"],
    "policy_government": ["election", "government", "policy", "protest", "strike", "court", "minister", "president"],
    "travel_diaspora": ["airport", "flight", "visa", "evacuat"],
    "health": ["fever", "mortality", "maternal", "outbreak", "cholera", "ebola", "disease", "hospital", "vaccine"],
}

_TERM_PATTERNS: dict[str, re.Pattern] = {}


def _term_pattern(term: str):
    # Compile each scoring term once; per-event recompilation thrashes the
    # re cache when combined with editorial/geography patterns.
    key = term.strip()
    pattern = _TERM_PATTERNS.get(key)
    if pattern is None:
        pattern = re.compile(r"\b" + re.escape(key) + r"\b")
        _TERM_PATTERNS[key] = pattern
    return pattern


def _hits(text: str, terms: list[str]) -> int:
    # Word-boundary match so e.g. "port" does not fire inside "reported".
    return sum(1 for t in terms if _term_pattern(t).search(text))

def categorize(text: str, default: str = "world") -> str:
    t = text.lower()
    best, best_n = default, 0
    for cat, terms in CATEGORIES.items():
        n = _hits(t, terms)
        if n > best_n:
            best, best_n = cat, n
    return best

def affected_sectors(text: str) -> list[str]:
    t = text.lower()
    return [s for s, terms in SECTORS.items() if _hits(t, terms)]

def score_event(*, title: str, summary: str = "", category: str = "world",
                country: str = "", source_count: int = 1, mentions: int = 1,
                magnitude: float | None = None, goldstein: float | None = None,
                official_source: bool = False) -> dict:
    text = f"{title} {summary} {country}".lower()

    # --- Severity 0-10 ---
    sev = 3.0
    sev += min(3.0, _hits(text, SEVERE_TERMS) * 0.8)
    if magnitude is not None:  # earthquake magnitude maps directly
        sev = max(sev, min(10.0, magnitude * 1.25))
    if goldstein is not None:  # GDELT Goldstein -10..+10, negative = conflict
        sev += min(3.0, abs(min(goldstein, 0)) * 0.35)
    sev += min(2.0, mentions / 60.0)
    if category in {"conflict", "disaster"}:
        sev += 1.0
    severity = round(max(0.0, min(10.0, sev)), 1)

    # --- Confidence 0-1 ---
    conf = 0.35 + min(0.35, (source_count - 1) * 0.12) + min(0.15, mentions / 200.0)
    if official_source:
        conf += 0.45
    confidence = round(max(0.05, min(0.98, conf)), 2)
    conf_label = "high" if confidence >= 0.75 else "medium" if confidence >= 0.5 else "low"

    # --- Nigeria impact 0-10 ---
    if _hits(text, NIGERIA_TERMS) or country.upper() in {"NG", "NGA", "NIGERIA"}:
        impact = 6.0 + severity * 0.35
    else:
        impact = 1.0 + sum(w for term, w in TRANSMISSION_TERMS.items() if _hits(text, [term]))
        impact += severity * 0.15
        if category in {"energy", "economy", "food", "transport"}:
            impact += 1.0
    nigeria_impact = round(max(0.0, min(10.0, impact)), 1)

    sectors = affected_sectors(text)
    why = specific_why(headline=title, summary=summary, category=category,
                       country=country, location=country) or (
        "World Watch item: no direct Nigeria consequence has been established, "
        "so it is kept out of the main briefing.")
    watch = specific_watch(headline=title, category=category, location=country)
    return {
        "severity": severity, "confidence": confidence, "confidence_label": conf_label,
        "nigeria_impact": nigeria_impact, "affected_sectors": sectors,
        "why_it_matters": why, "watch_next": watch,
    }

def rank_score(severity: float, nigeria_impact: float, confidence: float, age_hours: float) -> float:
    """Feed ranking: importance first, recency as decay, not the other way round."""
    recency = max(0.2, 1.0 - age_hours / 72.0)
    return round((severity * 0.45 + nigeria_impact * 0.45 + confidence * 1.0) * recency, 3)

METHODOLOGY = {
    "severity": "How serious the event itself appears to be, from very low to very high. It considers the type of event, words indicating deaths or major damage, earthquake strength where relevant, and how widely it is being reported.",
    "confidence": "How well supported the report is so far. Official records and multiple independent outlets rank highest; one outlet is labelled plainly as one outlet reporting. We lead with the reported facts and name the specific details still to check.",
    "nigeria_impact": "How much the event could matter for people, prices, safety or services in Nigeria. A story enters the main briefing only when we can name the affected people or sector and the path by which Nigeria feels it. Events abroad must clear a transmission test: oil and fuel, food imports, shipping routes, the dollar and interest rates, tariffs, sanctions, regional security or disease spread.",
    "ranking": "The main briefing contains only Nigeria-relevant or high-transmission developments, ranked by Nigeria consequence, seriousness, corroboration and freshness. Routine distant hazards and low-impact world items are separated into World Watch or excluded.",
    "deduplication": "The same article, and similar stories from different publishers, are grouped into one briefing item. Publisher names and count are shown so readers can see whether one outlet or several outlets are reporting it.",
    "limits": [
        "News-derived events reflect reporting, not ground truth. Duplicate and syndicated stories are grouped, not counted as independent confirmation.",
        "Scores are transparent rules, not predictions. They prioritise attention; they do not forecast prices or outcomes.",
        "Not-found or low-confidence does not mean an event did not happen.",
    ],
}
