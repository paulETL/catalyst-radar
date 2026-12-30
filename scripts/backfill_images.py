"""Opportunistic image backfill for events stored before image capture.

Fetches article metadata (robots-aware, cached, capped) for recent events
without an image and writes back only image fields.  Safe to run after
deploy; normal ingestion also backfills as stories are re-fetched.

Usage: .venv/bin/python scripts/backfill_images.py [max_articles]
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import httpx  # noqa: E402
from app.config import settings  # noqa: E402
from app.coherence import headlines_same_story  # noqa: E402
from app.presentation import headline_from_url  # noqa: E402
from app.sources import enrich_rss_events  # noqa: E402
from app.store import Store  # noqa: E402


async def main(max_articles: int = 60) -> dict:
    store = Store(settings.db_path)
    rows = store.conn.execute(
        """SELECT * FROM events
           WHERE COALESCE(image_url, '') = '' AND is_demo = 0
           ORDER BY rank_score DESC LIMIT ?""", (max_articles * 2,)).fetchall()
    events = []
    for row in rows:
        raw = store._raw(row)
        sources = raw.get("sources") or []
        # Only backfill from an article that is demonstrably this story.
        # A contaminated row may carry AEDC/Wike source links under an
        # Owerri headline; fetching the first link caused the wrong image.
        url = ""
        chosen_source = None
        for source in sources:
            candidate_url = source.get("url") or ""
            if not candidate_url:
                continue
            slug_headline = headline_from_url(candidate_url)
            source_title = source.get("title") or slug_headline
            if source_title and headlines_same_story(
                    raw.get("title", ""), source_title,
                    location_a=raw.get("region", "")):
                url = candidate_url
                chosen_source = source
                break
        if not url:
            continue
        events.append({
            **raw, "url": url, "briefing_scope": "main",
            "publisher": (chosen_source.get("publisher") if chosen_source else ""),
            "source": (chosen_source.get("name") if chosen_source else ""),
        })
    async with httpx.AsyncClient(timeout=settings.http_timeout,
                                 follow_redirects=True) as client:
        enriched = await enrich_rss_events(client, events,
                                           max_articles=max_articles)
    updated = 0
    for ev in enriched:
        if not ev.get("image_url"):
            continue
        sources = ev.get("sources") or []
        for source in sources:
            if source.get("url") == ev.get("url") and not source.get("image_url"):
                for field in ("image_url", "image_source", "image_alt",
                              "image_caption", "image_width", "image_height"):
                    source[field] = ev.get(field, "")
        cur = store.conn.execute(
            """UPDATE events SET image_url=?, image_source=?, image_alt=?,
               image_caption=?, image_width=?, image_height=?, sources_json=?
               WHERE id=? AND COALESCE(image_url, '') = ''""",
            (ev["image_url"], ev.get("image_source", ""), ev.get("image_alt", ""),
             ev.get("image_caption", ""), int(ev.get("image_width") or 0),
             int(ev.get("image_height") or 0), json.dumps(sources[-20:]), ev["id"]))
        updated += cur.rowcount
    store.conn.commit()
    store._invalidate_cache()
    result = {"candidates": len(events), "updated": updated}
    print(result)
    return result


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 60))
