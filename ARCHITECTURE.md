# Catalyst Radar — Architecture

## Design constraints (locked with the owner)

- Unfunded: free sources, free frontend hosting, no paid database.
  ClickHouse was evaluated and explicitly left out.
- Lean target: 1 CPU / 1GB RAM / 25GB disk Ubuntu server.
- Automated/API-fed data only. No crowdsourcing, no manual posting.
- Free launch first; custom domain only after the product is functional.

## Layers

1. **Ingestion** (`backend/app/sources.py`, `ingest.py`)
   - Nigerian publisher RSS (Premium Times, Punch, Vanguard, Daily Post,
     Channels TV, BusinessDay, ThisDay, Nairametrics), Al Jazeera/BBC/Guardian RSS,
     GDELT 2.0 15-minute export files, USGS GeoJSON, NASA EONET JSON.
   - RSS descriptions are the factual base. Thin main-briefing items and
     stories missing a report image may be enriched from article-page
     metadata only: robots-aware, sequential, byte-capped, seven-day disk
     cache, short attributed detail.
   - Report images (`backend/app/images.py`): RSS media:content/thumbnail,
     enclosures, embedded img/srcset, then og:image/twitter:image/JSON-LD.
     Validated (no logos/pixels/tiny thumbs), deduplicated, best rendition
     wins on merge. Only metadata is stored; images remain publisher-hosted
     and lazy-loaded, with a branded signal fallback in the frontend.
   - Parsers are pure functions (unit-tested without network); fetchers are
     thin. Per-source failure isolation: one source down never blocks others,
     and every run is recorded in `ingestion_runs` for the admin-only data-health endpoint (not reader-facing).
   - Editorial gate (`backend/app/editorial.py`): main briefing only for
     direct Nigeria consequence or high-transmission global stories (oil,
     food, shipping, money, regional security/disease). Opinion, lifestyle,
     entertainment, campaign noise and routine distant hazards are excluded;
     notable low-impact world items go to World Watch.

2. **Curation** (`backend/app/store.py`, `scoring.py`)
   - Corroboration merging: same article URL always merges; similar
     headlines from different publishers merge by token core, numbers/places
     and a 72-hour window. Publisher names/count drive confidence and the
     status label. Read-time merging also fixes older deployed rows.
   - Transparent rule-based scoring: severity, confidence, Nigeria impact
     (direct + transmission channels: oil/gas, food commodities, shipping,
     dollar/rates, tariffs/sanctions). Rules are published via
     `/api/methodology`. No paid AI, no black box.

3. **Presentation** (`backend/app/presentation.py`)
   - Plain-English layer between stored rows and the reader: readable
     headlines derived from article URL slugs, cleaned locations and country
     names, publisher attribution, reporting-strength status (official
     record / multiple outlets / one outlet / developing), human score
     labels, specific unknowns, and a concrete Nigeria consequence naming
     affected people/sectors and the transmission path.

4. **Serving** (`backend/app/main.py`)
   - FastAPI, one uvicorn worker, SQLite (WAL) operational store.
   - Feed ranking = Nigeria consequence + seriousness + corroboration + freshness. `/api/feed` returns main `events` plus separate `world_watch`.

5. **Lake** (`backend/app/parquet_export.py`)
   - Daily DuckDB export to Parquet partitioned by `event_date/category`.
   - Same layout syncs to Cloudflare R2 (S3-compatible, free tier) for
     off-server backup and heavier analytical scans off-box.

6. **Frontend** (`frontend/`)
   - Dependency-free editorial briefing (newsroom masthead, lead signal,
     ranked briefing list, Nigeria exposure rail) for the server or
     Static frontend: globe-first homepage, briefing, story detail, Nigeria exposure, worldwide heat globe (vendored Natural Earth boundaries, canvas orthographic projection)
     (no tiles/key), search/filters, watchlists, methodology. Data health is admin-only and has no reader page or link.
     Labelled demo fallback if the API is down.

7. **Scheduling** (`deploy/`)
   - systemd timer every 5 minutes for ingestion, daily Parquet timer.
   - No Airflow/Dagster resident; orchestration is deliberately boring
     until volume justifies more. Memory caps per unit protect the 1GB box.

## Data model

- `events` — one row per cluster: scores, sectors, sources JSON, timeline
  JSON, geo, first/last seen, demo flag.
- `ingestion_runs` — source, status, fetched/stored counts, error, timing.
- `watchlists` — name, optional email, keywords/categories/countries,
  minimum Nigeria impact; matching preview computed from live events.

## Next steps after v1

1. HTTPS API hostname (Cloudflare Tunnel or Caddy + domain when bought).
2. Cloudflare Pages deploy + CORS lock-down + R2 Parquet sync.
3. Email digest for watchlists (free-tier sender, after domain exists).
4. More free sources: ReliefWeb, weather alerts, official Nigerian agency feeds.
5. Retention policy: prune/roll up old low-impact events; Parquet is the
   long-term history.
6. Backfill/clustering jobs in free batch environments, results pushed back.
