# Catalyst Radar — Architecture

## Design constraints (locked with the owner)

- Unfunded: free sources, free frontend hosting, no paid database.
  ClickHouse was evaluated and explicitly left out.
- Lean target: 1 CPU / 1GB RAM / 25GB disk Ubuntu server.
- Automated/API-fed data only. No crowdsourcing, no manual posting.
- Free launch first; custom domain only after the product is functional.

## Layers

1. **Ingestion** (`backend/app/sources.py`, `ingest.py`)
   - GDELT 2.0 15-minute export files, USGS GeoJSON, NASA EONET JSON.
   - Parsers are pure functions (unit-tested without network); fetchers are
     thin. Per-source failure isolation: one source down never blocks others,
     and every run is recorded in `ingestion_runs` for the data-health page.
   - GDELT filtering happens before storage: Nigeria-relevant OR
     high-mention major/conflict events. This is the single most important
     decision for the 1GB box — the raw firehose is never stored.

2. **Curation** (`backend/app/store.py`, `scoring.py`)
   - Deduplication/clustering by normalised title tokens + category +
     country + 6-hour bucket. Cluster members merge into one card with a
     source count, source list and timeline.
   - Transparent rule-based scoring: severity, confidence, Nigeria impact
     (direct + transmission channels: oil/gas, food commodities, shipping,
     dollar/rates, tariffs/sanctions). Rules are published via
     `/api/methodology`. No paid AI, no black box.

3. **Serving** (`backend/app/main.py`)
   - FastAPI, one uvicorn worker, SQLite (WAL) operational store.
   - Feed ranking = severity + Nigeria impact + confidence, 72-hour decay.

4. **Lake** (`backend/app/parquet_export.py`)
   - Daily DuckDB export to Parquet partitioned by `event_date/category`.
   - Same layout syncs to Cloudflare R2 (S3-compatible, free tier) for
     off-server backup and heavier analytical scans off-box.

5. **Frontend** (`frontend/`)
   - Dependency-free static app for Cloudflare Pages: feed, event detail,
     Nigeria Impact, canvas map (no tiles/key), search/filters, watchlists,
     methodology, data health. Labelled demo fallback if the API is down.

6. **Scheduling** (`deploy/`)
   - systemd timer every 15 minutes for ingestion, daily Parquet timer.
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
4. More free sources: ReliefWeb, weather alerts, official Nigerian feeds.
5. Retention policy: prune/roll up old low-impact events; Parquet is the
   long-term history.
6. Backfill/clustering jobs in free batch environments, results pushed back.
