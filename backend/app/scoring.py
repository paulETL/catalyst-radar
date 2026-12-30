"""Transparent, rule-based scoring. No black box, no paid AI.

Every score can be explained from the rules below and is surfaced
in /api/methodology so users (and recruiters) can audit it.
"""
from __future__ import annotations
import re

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
    labels = {"fuel_energy":"fuel and electricity","fx_currency":"the naira and prices",
              "food_prices":"food prices","imports_shipping":"imports and shipping",
              "security":"security","weather_flooding":"weather and flooding",
              "policy_government":"government and policy","travel_diaspora":"travel and Nigerians abroad","health":"health and hospitals"}
    sector_txt = ", ".join(labels.get(s, s.replace("_", " ")) for s in sectors[:3]) or "daily life and public services"
    if impact >= 8.5:
        return f"This is close to home. It could affect {sector_txt} in Nigeria, so it is worth following closely."
    if impact >= 7:
        return f"Nigeria could feel this through {sector_txt}. The effect depends on whether the situation grows or settles."
    if impact >= 4:
        return f"There is no direct hit to Nigeria yet, but {sector_txt} could be affected if this escalates or lasts."
    return "No direct effect on Nigeria is clear yet. It is on the radar in case it begins to matter here."

def _watch_next(category: str, sectors: list[str]) -> str:
    table = {
        "energy": "Watch fuel prices, supply news and any official Nigerian response over the next few days.",
        "economy": "Watch the naira, prices in markets and any statement from the Central Bank or government.",
        "conflict": "Watch for official confirmation, casualty figures that can be verified, and whether violence spreads to nearby communities.",
        "disaster": "Watch for confirmed damage, people displaced, aid efforts and any second hazard such as flooding or aftershocks.",
        "health": "Watch confirmed case numbers, where the illness spreads next, and guidance from health officials.",
        "politics": "Watch what officials decide, whether protests or strikes grow, and how markets and the public react.",
        "transport": "Watch whether routes reopen, freight costs change, and Nigerian ports or airports feel delays.",
        "food": "Watch food prices, harvest news and whether imports become harder or more expensive.",
        "technology": "Watch whether services are restored and whether Nigerian users or providers are affected.",
    }
    return table.get(category, "Watch for stronger confirmation, new official information and any clear effect on Nigeria.")

def rank_score(severity: float, nigeria_impact: float, confidence: float, age_hours: float) -> float:
    """Feed ranking: importance first, recency as decay, not the other way round."""
    recency = max(0.2, 1.0 - age_hours / 72.0)
    return round((severity * 0.45 + nigeria_impact * 0.45 + confidence * 1.0) * recency, 3)

METHODOLOGY = {
    "severity": "How serious the event itself appears to be, from very low to very high. It considers the type of event, words indicating deaths or major damage, earthquake strength where relevant, and how widely it is being reported.",
    "confidence": "How well supported the report is so far. Official monitoring feeds start higher. More independent reporting raises it. A single news report is shown as reported, not confirmed.",
    "nigeria_impact": "How much the event could matter for people, prices, safety or services in Nigeria. Events in Nigeria score highest. Events abroad score through clear links such as oil and fuel, food imports, shipping routes, the dollar and interest rates, tariffs and sanctions.",
    "ranking": "The briefing puts the most serious and Nigeria-relevant developments first, then lets older items fade over three days. The newest item does not automatically come first.",
    "deduplication": "Several coded rows from the same article or story are grouped into one briefing item, with all source links and updates kept together.",
    "limits": [
        "News-derived events reflect reporting, not ground truth. Duplicate and syndicated stories are grouped, not counted as independent confirmation.",
        "Scores are transparent rules, not predictions. They prioritise attention; they do not forecast prices or outcomes.",
        "Not-found or low-confidence does not mean an event did not happen.",
    ],
}
