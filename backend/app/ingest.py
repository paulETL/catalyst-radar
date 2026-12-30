from __future__ import annotations
import asyncio
import httpx
from .config import settings
from .sources import FETCHERS, seed_events
from .store import Store, now_iso

async def run_ingestion(store: Store, sources: list[str] | None = None) -> dict:
    """One ingestion round. A failing source never blocks the others.
    If every source fails and the store is empty, labelled demo seed is loaded
    so the product is never a blank page."""
    results = {}
    async with httpx.AsyncClient(timeout=settings.http_timeout, follow_redirects=True) as client:
        for name, fetch in FETCHERS.items():
            if sources and name not in sources:
                continue
            started = now_iso()
            try:
                events = await asyncio.wait_for(fetch(client), timeout=60)
                stored = sum(1 for e in events if store.upsert_event(e))
                store.record_run(name, "ok", fetched=len(events), stored=stored, started=started)
                results[name] = {"status": "ok", "fetched": len(events), "new": stored}
            except Exception as exc:  # isolate per-source failure
                store.record_run(name, "error", error=f"{type(exc).__name__}: {exc}", started=started)
                results[name] = {"status": "error", "error": str(exc)[:300]}
    health = store.data_health()
    if settings.seed_on_empty and health["events_total"] == 0:
        n = sum(1 for e in seed_events() if store.upsert_event(e))
        store.record_run("Demo seed", "ok", fetched=n, stored=n)
        results["Demo seed"] = {"status": "seeded", "new": n}
    return results

def main() -> None:
    store = Store(settings.db_path)
    print(asyncio.run(run_ingestion(store)))

if __name__ == "__main__":
    main()
