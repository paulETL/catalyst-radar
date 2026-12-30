"""Story-coherence checks.

A headline, summary and image may only be presented together when they are
demonstrably about the same story.  These checks are intentionally biased
toward omission: a plain headline-only summary or the branded image fallback
is always better than another story's facts or photograph.

The module is dependency-light and deterministic so it can run at read time
on rows that were merged/contaminated before these safeguards existed.
"""
from __future__ import annotations

import re
from functools import lru_cache
from urllib.parse import unquote, urlparse

from .geography import COUNTRIES, PLACES

_STOP = {
    "the", "a", "an", "in", "on", "of", "to", "and", "for", "with", "at",
    "by", "from", "after", "over", "as", "is", "are", "was", "were", "be",
    "been", "being", "has", "have", "had", "will", "would", "can", "could",
    "should", "may", "might", "this", "that", "these", "those", "it", "its",
    "he", "she", "they", "we", "you", "his", "her", "their", "our", "your",
    "who", "what", "when", "where", "why", "how", "than", "then", "there",
    "here", "into", "out", "up", "down", "about", "against", "between",
    "through", "during", "before", "under", "again", "further", "once",
    "says", "say", "said", "reveals", "revealed", "reports", "reported",
    "report", "according", "official", "officials", "new", "latest",
    "fresh", "final", "first", "second", "third", "major", "big",
}
# Words too broad to prove two Nigerian stories are the same story.
_GENERIC = {
    "nigeria", "nigerian", "government", "federal", "state", "states",
    "president", "minister", "ministry", "official", "officials", "people",
    "person", "community", "communities", "residents", "family", "families",
    "development", "infrastructure", "attention", "sense", "belonging",
    "restoring", "renewed", "commended", "commends", "administration",
    "house", "representative", "member", "members", "national", "assembly",
    "general", "public", "service", "services", "company", "limited",
    "commission", "agency", "authority", "council", "board", "management",
    "death", "deaths", "killed", "killing", "attack", "attacks", "crisis",
    "election", "elections", "court", "police", "security", "budget",
    "power", "energy", "health", "hospital", "hospitals", "road", "roads",
    "water", "food", "price", "prices", "market", "markets", "school",
    "schools", "home", "homes", "business", "businesses", "workers",
    "youth", "women", "children", "men", "man", "woman", "group", "groups",
    "party", "parties", "leader", "leaders", "chairman", "governor",
    "senator", "lawmaker", "lawmakers", "spokesman", "spokesperson",
}
_SYNONYMS = {
    "pilots": "pilot", "pilot's": "pilot", "aircraft": "plane",
    "aeroplane": "plane", "airplane": "plane", "crashed": "crash",
    "crashes": "crash", "runways": "runway", "communications": "communication",
    "deaths": "death", "died": "death", "dies": "death", "dead": "death",
    "fatalities": "death", "fatality": "death", "kills": "kill",
    "killed": "kill", "killing": "kill", "killings": "kill",
    "ambushed": "ambush", "attacked": "attack", "attacks": "attack",
    "outages": "outage", "electricity": "power", "electrical": "power",
    "blackout": "outage", "blackouts": "outage", "flooding": "flood",
    "floods": "flood", "flooded": "flood", "earthquakes": "earthquake",
    "quakes": "earthquake", "cases": "case", "infections": "infection",
    "infected": "infection", "voters": "voter", "voting": "vote",
    "votes": "vote", "collections": "collection", "deadlines": "deadline",
    "extensions": "extension", "extended": "extension", "extends": "extension",
    "reserves": "reserve", "prices": "price", "increases": "increase",
    "increased": "increase", "rises": "rise", "rose": "rise",
    "falls": "fall", "fell": "fall", "drops": "drop", "dropped": "drop",
    "soldiers": "soldier", "personnel": "personnel", "gunmen": "gunman",
    "terrorists": "terrorist", "militants": "militant", "bandits": "bandit",
    "kidnapped": "kidnap", "abducted": "kidnap", "abductees": "kidnap",
    "rescued": "rescue", "rescues": "rescue", "arrested": "arrest",
    "arrests": "arrest", "signed": "sign", "signs": "sign",
    "launched": "launch", "launches": "launch", "opened": "open",
    "opens": "open", "closed": "close", "closes": "close",
}
_TOPIC_GROUPS = {
    "aviation": {"plane", "aircraft", "pilot", "runway", "airport", "flight",
                 "aviation", "airline", "crash", "cockpit", "landing"},
    "electricity": {"aedc", "outage", "blackout", "electricity", "power",
                    "grid", "transformer", "feeder", "disco", "voltage"},
    "disease": {"lassa", "ebola", "cholera", "mpox", "fever", "outbreak",
                "epidemic", "infection", "virus", "disease"},
    "election": {"inec", "pvc", "voter", "vote", "election", "ballot",
                 "polling", "candidacy", "candidate"},
    "security": {"ambush", "gunman", "terrorist", "militant", "bandit",
                 "kidnap", "boko", "haram", "iswap", "soldier", "troops"},
    "flood": {"flood", "rainfall", "river", "dam", "submerged"},
    "earthquake": {"earthquake", "magnitude", "quake", "seismic"},
    "concert": {"concert", "stampede", "crowd", "venue", "promoter"},
    "budget": {"budget", "appropriation", "expenditure", "revenue"},
    "currency": {"naira", "dollar", "forex", "reserves", "cbn", "inflation"},
    "oil": {"oil", "crude", "opec", "refinery", "pipeline", "petrol",
            "diesel", "fuel"},
    "court": {"court", "judge", "judgment", "appeal", "lawsuit", "tribunal"},
}
_ORG_ACRONYMS = {
    "aedc", "nnpc", "cbn", "inec", "efcc", "ndlea", "ncdc", "ncc", "npa",
    "nimasa", "faac", "firs", "cac", "ndic", "sec", "nse", "dangote",
    "airtel", "mtn", "glo", "9mobile", "undp", "unicef", "who", "un",
}
_PLACE_SET = {p.lower() for p in set(PLACES) | set(COUNTRIES)}
_PLACE_ADJECTIVES = {
    "cameroonian": "cameroon", "chadian": "chad", "nigerien": "niger",
    "beninese": "benin", "ghanaian": "ghana", "malian": "mali",
    "libyan": "libya", "egyptian": "egypt", "sudanese": "sudan",
    "ethiopian": "ethiopia", "kenyan": "kenya", "somali": "somalia",
    "ukrainian": "ukraine", "russian": "russia", "israeli": "israel",
    "palestinian": "palestine", "iranian": "iran", "iraqi": "iraq",
    "afghan": "afghanistan", "pakistani": "pakistan", "indian": "india",
    "chinese": "china", "japanese": "japan", "korean": "south korea",
    "american": "united states", "british": "united kingdom",
    "french": "france", "german": "germany", "turkish": "türkiye",
    "cuban": "cuba", "mexican": "mexico", "brazilian": "brazil",
    "argentinian": "argentina", "australian": "australia",
}

_ENTITY_RE = re.compile(r"\b[A-Z][A-Za-z0-9]{2,}\b|\b[A-Z]{2,}\b")


def _normalise(token: str) -> str:
    token = token.lower().strip("'’")
    token = _SYNONYMS.get(token, token)
    if token.endswith("'s"):
        token = token[:-2]
    if len(token) > 4 and token.endswith("ies"):
        token = token[:-3] + "y"
    elif len(token) > 4 and token.endswith("es") and not token.endswith("ses"):
        token = token[:-2]
    elif len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        token = token[:-1]
    return _SYNONYMS.get(token, token)


def content_tokens(text: str = "") -> set[str]:
    tokens = set()
    for raw in re.findall(r"[A-Za-z][A-Za-z']*|\d+(?:\.\d+)?%?", str(text or "")):
        token = _normalise(raw.rstrip("%"))
        if token and token not in _STOP and len(token) > 2:
            tokens.add(token)
    return tokens


def distinctive_tokens(text: str = "") -> set[str]:
    return {t for t in content_tokens(text) if t not in _GENERIC}


def numbers(text: str = "") -> set[str]:
    return {n.rstrip("%") for n in re.findall(r"\b\d+(?:\.\d+)?%?\b", str(text or ""))}


_PLACE_ADJECTIVES = {
    "cameroonian": "cameroon", "chadian": "chad", "nigerien": "niger",
    "beninese": "benin", "ghanaian": "ghana", "malian": "mali",
    "libyan": "libya", "egyptian": "egypt", "sudanese": "sudan",
    "ethiopian": "ethiopia", "kenyan": "kenya", "somali": "somalia",
    "ukrainian": "ukraine", "russian": "russia", "israeli": "israel",
    "palestinian": "palestine", "iranian": "iran", "iraqi": "iraq",
    "afghan": "afghanistan", "pakistani": "pakistan", "indian": "india",
    "chinese": "china", "japanese": "japan", "korean": "south korea",
    "american": "united states", "british": "united kingdom",
    "french": "france", "german": "germany", "turkish": "türkiye",
    "cuban": "cuba", "mexican": "mexico", "brazilian": "brazil",
    "argentinian": "argentina", "australian": "australia",
}


@lru_cache(maxsize=4096)
def _places_cached(text: str) -> frozenset:
    words = re.findall(r"[a-zà-ÿ']+", text.lower())
    found = set()
    for n in (3, 2, 1):
        for i in range(len(words) - n + 1):
            phrase = " ".join(words[i:i + n])
            if phrase in _PLACE_SET:
                found.add(phrase)
    found |= {_PLACE_ADJECTIVES[w] for w in words if w in _PLACE_ADJECTIVES}
    return frozenset(found - {"nigeria"})


def places(text: str = "") -> set[str]:
    return set(_places_cached(str(text or "")))


def entities(text: str = "") -> set[str]:
    out = set()
    for raw in _ENTITY_RE.findall(str(text or "")):
        token = _normalise(raw)
        if token not in _STOP and token not in _GENERIC and len(token) > 2:
            out.add(token)
    return out


def topic_groups(text: str = "") -> set[str]:
    tokens = content_tokens(text)
    return {name for name, terms in _TOPIC_GROUPS.items()
            if tokens & {_normalise(t) for t in terms}}


def _anchors(text: str) -> set[str]:
    return (distinctive_tokens(text) | entities(text) | places(text)
            | numbers(text))


def coherence(headline: str, candidate: str, *, location: str = "") -> dict:
    """Evidence for/against candidate text belonging to headline."""
    headline_text = f"{headline} {location}".strip()
    head_tokens = distinctive_tokens(headline_text)
    cand_tokens = distinctive_tokens(candidate)
    shared = head_tokens & cand_tokens
    shared_entities = entities(headline_text) & entities(candidate)
    shared_places = places(headline_text) & places(candidate)
    shared_numbers = numbers(headline) & numbers(candidate)
    head_topics = topic_groups(headline)
    cand_topics = topic_groups(candidate)
    shared_topics = head_topics & cand_topics
    # Strong anchors in candidate that headline does not explain.
    foreign_entities = entities(candidate) - entities(headline_text) - _GENERIC
    foreign_places = places(candidate) - places(headline_text)
    foreign_topics = cand_topics - head_topics
    score = (len(shared) * 2 + len(shared_entities) * 3
             + len(shared_places) * 3 + len(shared_numbers) * 2
             + len(shared_topics) * 2)
    return {
        "shared": shared, "shared_entities": shared_entities,
        "shared_places": shared_places, "shared_numbers": shared_numbers,
        "shared_topics": shared_topics, "foreign_entities": foreign_entities,
        "foreign_places": foreign_places, "foreign_topics": foreign_topics,
        "head_topics": head_topics, "cand_topics": cand_topics,
        "score": score,
    }


@lru_cache(maxsize=8192)
def summary_coherent(headline: str, summary: str, *, location: str = "") -> bool:
    """True only when summary demonstrably belongs to headline.

    A summary may introduce new detail, but it must share a distinctive
    subject, entity, place, number or topic with the headline.  If it instead
    introduces a different cast/place/topic, it is contamination and must be
    discarded.  This catches Owerri-crash headline + Wike/Abuja summary and
    Kaduna headline + Lake Chad summary.
    """
    summary = re.sub(r"\s+", " ", str(summary or "")).strip()
    headline = re.sub(r"\s+", " ", str(headline or "")).strip()
    if not summary or not headline:
        return False
    # Strip a repeated headline/publisher prefix before judging the detail.
    detail = summary
    if detail.lower().startswith(headline.lower()):
        detail = detail[len(headline):].lstrip(" .:-")
        if not detail:
            return True
    detail = re.sub(r"^[A-Z][A-Za-z ]+ reports?:\s*", "", detail)
    if detail.lower().startswith(headline.lower()):
        detail = detail[len(headline):].lstrip(" .:-")
        if not detail:
            return True
    info = coherence(headline, detail, location=location)
    # Different named places + different topic is a hard contradiction unless
    # a distinctive entity/number also ties the texts together.
    if (info["foreign_places"] and info["foreign_topics"]
            and not info["shared_entities"] and not info["shared_numbers"]):
        return False
    if (info["head_topics"] and info["cand_topics"]
            and not info["shared_topics"]
            and not info["shared_entities"] and not info["shared_places"]):
        return False
    head_nums = {n for n in numbers(headline)
                 if not (n.isdigit() and 1900 <= int(n) <= 2100)}
    cand_nums = {n for n in numbers(detail)
                 if not (n.isdigit() and 1900 <= int(n) <= 2100)}
    if head_nums and cand_nums and not (head_nums & cand_nums) and (
            info["foreign_entities"] or info["foreign_places"]):
        return False
    if len(info["shared"]) >= 2:
        return True
    if info["shared_entities"] or info["shared_places"] or info["shared_numbers"]:
        # One strong anchor is enough only when candidate is not dominated by
        # a different cast of named people/organisations.
        return len(info["foreign_entities"]) <= 3 or bool(info["shared_topics"])
    if info["shared_topics"] and (info["shared"]
                                  or (not info["foreign_places"]
                                      and len(info["foreign_entities"]) <= 1)):
        return True
    # Generic coded headlines have few anchors; allow a specific summary only
    # when it shares the location or has no competing named cast/place/topic.
    if len(distinctive_tokens(headline)) <= 3:
        return not (info["foreign_places"] or info["foreign_topics"]
                    or len(info["foreign_entities"]) >= 2)
    return False


@lru_cache(maxsize=8192)
def headlines_same_story(a: str, b: str, *, location_a: str = "",
                         location_b: str = "") -> bool:
    """Strong headline agreement required for cross-publisher merging."""
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    if a.lower() == b.lower():
        return True
    info = coherence(a, b, location=location_a)
    reverse = coherence(b, a, location=location_b)
    ta, tb = distinctive_tokens(a), distinctive_tokens(b)
    if not ta or not tb:
        return False
    shared = ta & tb
    jaccard = len(shared) / len(ta | tb)
    containment = len(shared) / min(len(ta), len(tb))
    nums_a = {n for n in numbers(a)
              if not (n.isdigit() and 1900 <= int(n) <= 2100)}
    nums_b = {n for n in numbers(b)
              if not (n.isdigit() and 1900 <= int(n) <= 2100)}
    if nums_a and nums_b and not (nums_a & nums_b):
        # Different counts/magnitudes/amounts are different stories unless
        # the rest of the headline is near-identical (updated figure).
        if containment < 0.85:
            return False
    places_a, places_b = places(f"{a} {location_a}"), places(f"{b} {location_b}")
    if places_a and places_b and not (places_a & places_b):
        # Same event reported from neighbouring/border places is the narrow
        # exception; Owerri vs Abuja, Kaduna vs Lake Chad never merge.
        border = {"lake chad", "cameroon", "chad", "niger", "benin"}
        if not (places_a & border and places_b & border):
            return False
    topics_a, topics_b = topic_groups(a), topic_groups(b)
    if topics_a and topics_b and not (topics_a & topics_b):
        return False
    shared_entities = entities(a) & entities(b)
    # Near-identical headline core.
    if len(shared) >= 4 and (jaccard >= 0.42 or containment >= 0.72):
        return True
    if len(shared) >= 3 and containment >= 0.82:
        return True
    # Corroboration with rewording needs entity/place/number + topic/subject.
    strong_anchor = bool(shared_entities or (places_a & places_b)
                         or (nums_a & nums_b))
    if strong_anchor and len(shared) >= 3 and (topics_a & topics_b):
        return True
    if len(shared_entities) >= 2 and len(shared) >= 3 and containment >= 0.55:
        return True
    return False


def _image_text(url: str = "", alt: str = "", caption: str = "") -> str:
    path = unquote(urlparse(url or "").path)
    filename = path.rsplit("/", 1)[-1]
    filename = re.sub(r"\.(jpe?g|png|webp|avif|gif)$", "", filename, flags=re.I)
    filename = re.sub(r"[-_]+", " ", filename)
    filename = re.sub(r"\b\d{2,4}x\d{2,4}\b", " ", filename)
    return f"{filename} {alt} {caption}".strip()


def is_logo_like_image(url: str = "", alt: str = "", caption: str = "",
                       headline: str = "") -> bool:
    """Company/brand logo artwork is not report photography.

    Rejects explicit logo markers in URL/alt/caption and filename/alt that is
    essentially an organisation name/acronym (e.g. AEDC) unless the story is
    specifically about that logo/brand.
    """
    text = _image_text(url, alt, caption)
    low = text.lower()
    headline_low = str(headline or "").lower()
    about_logo = bool(re.search(r"\b(logo|rebrand|brand identity|new identity)\b",
                                headline_low))
    if about_logo:
        return False
    if re.search(r"\b(logo|wordmark|brandmark|coat of arms|crest|emblem)\b", low):
        return True
    # Filename that is just an organisation acronym (AEDC.jpg, AEDC_1.jpeg,
    # CBN-2.png) is a brand plate, not a scene photograph.
    filename = unquote(urlparse(url or "").path).rsplit("/", 1)[-1]
    stem = re.sub(r"\.(jpe?g|png|webp|avif|gif)$", "", filename, flags=re.I)
    stem_tokens = [x for x in re.split(r"[-_ ]+", stem.lower()) if x]
    if stem_tokens and stem_tokens[0] in _ORG_ACRONYMS and all(
            x.isdigit() or x in _ORG_ACRONYMS
            or re.fullmatch(r"e\d{6,}", x) for x in stem_tokens):
        return True
    tokens = content_tokens(text)
    # Alt/caption naming a company in full, with no scene/event words.
    company_words = {"electricity", "distribution", "company", "corporation",
                     "commission", "authority", "agency", "bank", "group",
                     "limited", "plc", "holdings", "telecommunications"}
    if tokens and tokens <= (_ORG_ACRONYMS | company_words | _GENERIC):
        return True
    # Full organisation name as alt/caption ("AEDC Abuja Electricity
    # Distribution Company") is a logo/brand plate, not a scene photograph.
    if tokens & {"company", "corporation", "commission", "authority",
                 "agency", "bank", "group", "limited", "plc", "holdings"}:
        scene_words = {"outage", "fault", "fire", "flood", "crash", "protest",
                       "workers", "office", "building", "street", "road",
                       "queue", "hospital", "airport", "runway"}
        if not (tokens & scene_words):
            return True
    if tokens & _ORG_ACRONYMS and len(tokens) <= 6 and not (
            tokens & distinctive_tokens(headline)):
        # e.g. filename/alt is just AEDC or AEDC Abuja Electricity...
        scene_words = {"outage", "fault", "fire", "flood", "crash", "protest",
                       "workers", "office", "building", "street", "road"}
        if not (tokens & scene_words):
            return True
    return False


@lru_cache(maxsize=8192)
def image_coherent(headline: str, *, url: str = "", alt: str = "",
                   caption: str = "", location: str = "",
                   source_headline: str = "") -> bool:
    """Validate image provenance/metadata against the presented headline."""
    if is_logo_like_image(url, alt, caption, headline):
        return False
    if source_headline:
        # Image borrowed from another article only if that article is the
        # same story by strong headline agreement.
        if not headlines_same_story(headline, source_headline,
                                    location_a=location):
            return False
        return True
    text = _image_text(url, alt, caption)
    tokens = distinctive_tokens(text)
    if not tokens:
        # Neutral filename/no metadata: provenance must be established by the
        # caller (same-article source).  Without it, prefer fallback.
        return False
    info = coherence(headline, text, location=location)
    if info["foreign_places"] and not info["shared_places"] \
            and not info["shared_entities"]:
        return False
    if info["head_topics"] and info["cand_topics"] \
            and not info["shared_topics"] and not info["shared_entities"]:
        return False
    if info["shared"] or info["shared_entities"] or info["shared_places"]:
        return True
    # A descriptive alt/caption/filename about something else is wrong even
    # if it is a perfectly good photograph.
    return False
