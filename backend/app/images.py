"""Report-image selection and validation.

Catalyst Radar stays lean and rights-aware: it stores image metadata and
renders publisher-hosted images, rather than downloading or re-hosting
publisher photography.  This module is the single gatekeeper for what may
be shown, so tracking pixels, logos, avatars and tiny thumbnails never
reach a report card.
"""
from __future__ import annotations

import html as html_lib
import re
from urllib.parse import unquote, urljoin, urlparse

from .coherence import image_coherent, is_logo_like_image

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif")
_BAD_MARKERS = (
    "favicon", "logo", "avatar", "icon", "sprite", "tracking", "tracker",
    "pixel", "beacon", "spacer", "blank", "placeholder", "default-image",
    "default_image", "no-image", "no_image", "gravatar", "profile-pic",
    "author-photo", "watermark-only",
)
# Query parameters that request a specific rendition size on common CDNs.
_WIDTH_PARAMS = ("w", "width", "maxwidth", "max_width", "resize", "size")
_HEIGHT_PARAMS = ("h", "height", "maxheight", "max_height")


def _int(value) -> int:
    try:
        return int(float(str(value).strip().rstrip("px")))
    except (TypeError, ValueError):
        return 0


def _dimension_from_url(url: str, names: tuple[str, ...]) -> int:
    parsed = urlparse(url)
    query = dict(
        pair.split("=", 1) if "=" in pair else (pair, "")
        for pair in parsed.query.split("&") if pair
    )
    for name in names:
        value = _int(query.get(name, ""))
        if value:
            return value
    # Common path renditions: /800x450/, _800x450., -800x450.
    match = re.search(r"(?:^|[/_-])(\d{2,4})x(\d{2,4})(?:[/_.-]|$)", parsed.path)
    if match:
        return _int(match.group(1 if names is _WIDTH_PARAMS else 2))
    return 0


def clean_image_url(url: str = "", base_url: str = "") -> str:
    """Resolve and lightly normalise an image URL, or return ''."""
    raw = html_lib.unescape(str(url or "")).strip().strip("\"'")
    if not raw or raw.lower().startswith(("data:", "blob:", "javascript:")):
        return ""
    if raw.startswith("//"):
        raw = "https:" + raw
    if base_url:
        raw = urljoin(base_url, raw)
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    # Upgrade plain-http publisher images where the host is a normal web
    # host; the frontend is HTTPS-ready and mixed content would be blocked.
    if parsed.scheme == "http":
        raw = "https://" + raw[len("http://"):]
    return raw


def image_score(url: str, width=0, height=0, *, source: str = "") -> int:
    """Score an image candidate; 0 means reject."""
    clean = clean_image_url(url)
    if not clean:
        return 0
    parsed = urlparse(clean)
    haystack = f"{parsed.netloc}{parsed.path}".lower()
    if any(marker in haystack for marker in _BAD_MARKERS):
        return 0
    if parsed.path.lower().endswith(".svg"):
        return 0  # report photography only; brand SVGs are the fallback
    width = _int(width) or _dimension_from_url(clean, _WIDTH_PARAMS)
    height = _int(height) or _dimension_from_url(clean, _HEIGHT_PARAMS)
    if width and width < 300:
        return 0
    if height and height < 150:
        return 0
    if width and height:
        ratio = width / height
        if ratio < 0.55 or ratio > 3.4:
            return 0
    path = parsed.path.lower()
    has_extension = path.endswith(IMAGE_EXTENSIONS)
    # Extensionless CDN URLs are common (WordPress/Cloudinary/imgix style);
    # accept them only with image-ish path/query evidence.
    imageish = any(token in haystack for token in (
        "/image", "images/", "/media/", "uploads/", "cdn", "img", "photo",
        "thumbnail", "wp-content", "cloudinary", "imgix", "akamai",
    )) or any(token in parsed.query.lower() for token in ("format=jpg", "format=png", "format=webp", "fm=jpg", "fm=png", "fm=webp"))
    if not has_extension and not imageish:
        return 0
    score = 40
    if has_extension:
        score += 10
    if width:
        score += min(30, width // 40)
    if height:
        score += min(12, height // 60)
    if width >= 800 and height >= 420:
        score += 18
    source_bonus = {
        "og:image": 22, "twitter:image": 20, "media:content": 18,
        "media:thumbnail": 8, "enclosure": 14, "content": 10,
        "json-ld": 20, "official": 16,
    }
    score += source_bonus.get(source, 0)
    if "thumbnail" in haystack or "/thumb" in haystack:
        score -= 12
    return max(0, score)


def normalise_image(candidate: dict | None, *, base_url: str = "",
                    publisher: str = "", headline: str = "",
                    location: str = "") -> dict:
    """Return validated image fields or empty fields."""
    empty = {"image_url": "", "image_source": "", "image_alt": "",
             "image_caption": "", "image_width": 0, "image_height": 0}
    if not candidate:
        return empty
    url = clean_image_url(candidate.get("url") or candidate.get("image_url") or "", base_url)
    width = _int(candidate.get("width") or candidate.get("image_width"))
    height = _int(candidate.get("height") or candidate.get("image_height"))
    source = str(candidate.get("source") or candidate.get("image_source") or "")
    if image_score(url, width, height, source=source) <= 0:
        return empty
    alt_raw = str(candidate.get("alt") or candidate.get("image_alt") or "")
    caption_raw = str(candidate.get("caption") or candidate.get("image_caption") or "")
    if is_logo_like_image(url, alt_raw, caption_raw, headline):
        return empty
    # When caller knows the story, descriptive metadata/filename must not
    # describe a different story.  Neutral metadata is allowed here because
    # provenance is checked by event_image/choose_image callers that know
    # which article supplied the candidate.
    if headline and (alt_raw or caption_raw) and not candidate.get("source_headline"):
        if not image_coherent(headline, url=url, alt=alt_raw,
                              caption=caption_raw, location=location):
            return empty
    width = width or _dimension_from_url(url, _WIDTH_PARAMS)
    height = height or _dimension_from_url(url, _HEIGHT_PARAMS)
    alt = re.sub(r"\s+", " ", html_lib.unescape(str(
        candidate.get("alt") or candidate.get("image_alt") or ""))).strip()
    caption = re.sub(r"\s+", " ", html_lib.unescape(str(
        candidate.get("caption") or candidate.get("image_caption") or ""))).strip()
    # Generic alt text is worse than a factual fallback.
    if alt.lower() in {"image", "photo", "picture", "thumbnail", "featured image"}:
        alt = ""
    if not alt and headline:
        alt = headline
        if location and location.lower() not in headline.lower():
            alt = f"{headline} — {location}"
    credit = str(candidate.get("credit") or publisher or "").strip()
    if caption and credit and credit.lower() not in caption.lower():
        caption = f"{caption} · {credit}"
    elif not caption and credit:
        caption = f"Image: {credit}"
    return {
        "image_url": url,
        "image_source": credit or source,
        "image_alt": alt[:240],
        "image_caption": caption[:240],
        "image_width": width,
        "image_height": height,
    }


def choose_image(candidates: list[dict], *, base_url: str = "",
                 publisher: str = "", headline: str = "",
                 location: str = "") -> dict:
    """Pick the strongest validated candidate, deduplicated by URL."""
    best: dict = {}
    best_score = 0
    seen: set[str] = set()
    for candidate in candidates or []:
        if not candidate:
            continue
        raw_url = clean_image_url(candidate.get("url") or candidate.get("image_url") or "", base_url)
        if not raw_url or raw_url in seen:
            continue
        seen.add(raw_url)
        if headline and candidate.get("source_headline"):
            if not image_coherent(
                    headline, url=raw_url,
                    alt=str(candidate.get("alt") or candidate.get("image_alt") or ""),
                    caption=str(candidate.get("caption") or candidate.get("image_caption") or ""),
                    location=location,
                    source_headline=str(candidate.get("source_headline") or "")):
                continue
        normalised = normalise_image(
            candidate, base_url=base_url, publisher=publisher,
            headline=headline, location=location)
        if not normalised["image_url"]:
            continue
        score = image_score(normalised["image_url"], normalised["image_width"],
                            normalised["image_height"],
                            source=str(candidate.get("source") or ""))
        if score > best_score:
            best, best_score = normalised, score
    return best or normalise_image(None)


def _slug_headline(url: str = "") -> str:
    """Readable-ish headline text from an article URL slug, or ''."""
    path = unquote(urlparse(url or "").path).strip("/")
    if not path:
        return ""
    slug = path.rsplit("/", 1)[-1]
    slug = re.sub(r"\.(html?|php|aspx?)$", "", slug, flags=re.I)
    words = [w for w in re.split(r"[-_]+", slug) if w]
    while words and words[0].isdigit() and len(words[0]) >= 4:
        words.pop(0)
    alpha = [w for w in words if any(c.isalpha() for c in w)]
    if len(alpha) < 4:
        return ""
    return " ".join(words)


def event_image(event: dict, *, headline: str = "", location: str = "") -> dict:
    """Best image for a presented event, tied to a coherent source article.

    An image may only be borrowed from a source whose article slug is the
    same story as the presented headline.  A top-level image with no matching
    coherent source is rejected when sources exist: that is exactly how a
    merged row ended up showing an AEDC logo on an Owerri crash story.
    Prefer the branded fallback over a wrong photograph.
    """
    headline = headline or event.get("headline") or event.get("title", "")
    location = location or event.get("location_label") or event.get("region", "")
    sources = event.get("sources") or []
    candidates: list[dict] = []
    source_image_urls: set[str] = set()
    for source in sources:
        if not source.get("image_url"):
            continue
        clean = clean_image_url(source.get("image_url"))
        if clean:
            source_image_urls.add(clean)
        candidates.append({
            "url": source.get("image_url"), "source": source.get("image_kind", ""),
            "credit": source.get("publisher") or source.get("image_source", ""),
            "alt": source.get("image_alt", ""),
            "caption": source.get("image_caption", ""),
            "width": source.get("image_width"), "height": source.get("image_height"),
            "source_headline": _slug_headline(source.get("url", "")),
            "source_url": source.get("url", ""),
        })
    if event.get("image_url"):
        top_url = clean_image_url(event.get("image_url"))
        matching = next((c for c in candidates
                         if clean_image_url(c.get("url", "")) == top_url), None)
        if matching is None:
            # No provenance in sources.  Only trust it when there are no
            # sources to contradict it and its metadata is coherent.
            if not sources:
                candidates.append({
                    "url": event.get("image_url"),
                    "source": event.get("image_source", ""),
                    "credit": event.get("image_source", ""),
                    "alt": event.get("image_alt", ""),
                    "caption": event.get("image_caption", ""),
                    "width": event.get("image_width"),
                    "height": event.get("image_height"),
                })
        # If matching exists it is already a candidate with provenance.
    publisher = ""
    if event.get("publisher_names"):
        publisher = event["publisher_names"][0]
    # Final gate: every candidate must be coherent with the headline.
    gated = []
    for candidate in candidates:
        if image_coherent(
                headline, url=candidate.get("url", ""),
                alt=candidate.get("alt", ""), caption=candidate.get("caption", ""),
                location=location,
                source_headline=candidate.get("source_headline", "")):
            gated.append(candidate)
        elif not candidate.get("source_headline") and not sources:
            # Neutral-metadata image with no sources: metadata coherence was
            # already checked in normalise_image; allow only if not logo-like
            # and alt/caption do not describe another story.
            if not is_logo_like_image(candidate.get("url", ""),
                                      candidate.get("alt", ""),
                                      candidate.get("caption", ""), headline):
                gated.append(candidate)
    return choose_image(gated, publisher=publisher,
                        headline=headline, location=location)
