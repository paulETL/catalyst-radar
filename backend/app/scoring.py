"""Transparent, rule-based scoring. No black box, no paid AI.

Every score can be explained from the rules below and is surfaced
in /api/methodology so users (and recruiters) can audit it.
"""
from __future__ import annotations
import re

CATEGORIES: dict[str, list[str]] = {
    "energy": ["oil", "gas", "fuel", "petrol", "diesel", "pipeline", "refinery", "opec", "crude", "lng", "electricity", "power grid", "blackout"],
    "economy": ["naira", "inflation", "interest rate", "central bank", "currency", "forex", "fx", "debt", "tariff", "trade", "sanction", "recession", "gdp", "market crash"],
    "conflict": ["attack", "airstrike", "missile", "war", "troops", "militant", "terror", "bomb", "killed", "hostage", "insurgent", "bandit", "kidnap"],
    "disaster": ["earthquake", "flood", "wildfire", "volcano", "tsunami", "landslide", "drought", "storm", "hurricane", "cyclone", "explosion", "collapse"],
    "health": ["outbreak", "virus", "epidemic", "cholera", "ebola", "disease", "vaccine", "hospital"],
    "politics": ["election", "president", "parliament", "coup", "protest", "strike", "government", "policy", "court", "minister"],
    "transport": ["port", "shipping", "airport", "flight", "rail", "train", "road closure", "vessel", "canal", "blockade"],
    "food": ["food", "wheat", "rice", "maize", "fertiliser", "fertilizer", "harvest", "famine", "grain"],
    "technology": ["cyber", "hack", "outage", "internet", "satellite", "ai ", "semiconductor", "chip"],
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
    "travel_diaspora": ["airport", "flight", "visa", "border", "evacuat"],
}

def _hits(text: str, terms: list[str]) -> int:
    # Word-boundary match so e.g. "port" does not fire inside "reported".
    return sum(1 for t in terms if re.search(r"\b" + re.escape(t.strip()) + r"\b", text))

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
    why = _why(category, nigeria_impact, sectors, country)
    watch = _watch_next(category, sectors)
    return {
        "severity": severity, "confidence": confidence, "confidence_label": conf_label,
        "nigeria_impact": nigeria_impact, "affected_sectors": sectors,
        "why_it_matters": why, "watch_next": watch,
    }

def _why(category: str, impact: float, sectors: list[str], country: str) -> str:
    sector_txt = ", ".join(s.replace("_", " ") for s in sectors[:3]) or "regional stability"
    if impact >= 7:
        return f"Direct or strong transmission to Nigeria via {sector_txt}. Treat as a live watch item."
    if impact >= 4:
        return f"Could reach Nigeria through {sector_txt} if it escalates or persists."
    return f"Limited direct Nigeria exposure for now; monitored for escalation in {sector_txt}."

def _watch_next(category: str, sectors: list[str]) -> str:
    table = {
        "energy": "Brent price, Nigerian pump price and FX pressure over the next 24-72 hours.",
        "economy": "Naira rate, CBN response and import-cost pass-through.",
        "conflict": "Casualty confirmation, official statements and spillover to neighbouring states.",
        "disaster": "Casualty/damage updates, aid response and secondary hazards.",
        "health": "Case counts, spread to new regions and official guidance.",
        "politics": "Official decisions, market reaction and protest/strike escalation.",
        "transport": "Route reopening, freight rates and Nigerian port congestion.",
        "food": "Commodity prices and Nigerian food inflation signals.",
        "technology": "Service restoration and whether Nigerian users/providers are affected.",
    }
    return table.get(category, "Source confirmation, escalation signals and any Nigeria-specific follow-up.")

def rank_score(severity: float, nigeria_impact: float, confidence: float, age_hours: float) -> float:
    """Feed ranking: importance first, recency as decay, not the other way round."""
    recency = max(0.2, 1.0 - age_hours / 72.0)
    return round((severity * 0.45 + nigeria_impact * 0.45 + confidence * 1.0) * recency, 3)

METHODOLOGY = {
    "severity": "0-10. Base 3 + severe-language signals + category weight; earthquake magnitude and GDELT Goldstein conflict score map in directly; mention volume adds up to +2.",
    "confidence": "0-1. Rises with independent source count and mention volume; official feeds (USGS, NASA EONET) start high. One weak source is never shown as confirmed.",
    "nigeria_impact": "0-10. Nigeria-named events start at 6+. Unnamed global events score through transmission channels: oil/gas, food commodities, shipping routes, dollar/rates, tariffs and sanctions.",
    "ranking": "Feed ranks by severity + Nigeria impact + confidence, decayed over 72 hours. Recency alone never tops the feed.",
    "deduplication": "Events are clustered by normalised title tokens + category + country + 6-hour bucket. Cluster members merge into one card with a source count and timeline.",
    "limits": [
        "GDELT reflects media reporting, not ground truth; duplicate and syndicated stories are clustered, not counted as independent confirmation.",
        "Scores are transparent rules, not predictions. They prioritise attention; they do not forecast prices or outcomes.",
        "Not-found or low-confidence does not mean an event did not happen.",
    ],
}
