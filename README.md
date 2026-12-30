# Catalyst Radar

**Know what is happening in the world, why it matters to Nigeria, and what to watch next.**

Catalyst Radar turns free global event feeds into structured signals: what
happened, where, how severe, how confident we are, Nigeria impact, affected
sectors, and what to watch next. It is built to run unfunded: a 1 CPU / 1GB
Ubuntu server, Cloudflare Pages for the frontend, and Parquet files that can
sync to Cloudflare R2 later. No ClickHouse, no paid database, no paid tiles,
no manual posting.

## What v1 does

- **Editorial briefing** — masthead, lead signal, ranked briefing list and
  Nigeria exposure rail. Only stories with a concrete Nigeria consequence
  enter the main briefing; routine distant hazards and low-impact world
  items are separated into World Watch or excluded.
- **Story detail** — reported facts first, publisher strength (official
  record / multiple outlets / one outlet / developing), specific Nigeria
  consequence, specific details still to check, what to watch next, timeline
  and publisher links.
- **Nigeria Impact** — sector exposure (fuel/energy, FX, food, shipping,
  security, weather, policy, travel) with calm/watch/elevated/critical status.
- **Worldwide globe first** — immersive rotating globe with recognisable
  continents, country borders, atmosphere, graticule and an event heat layer.
  Drag to rotate, scroll/pinch to zoom, click a glow or hottest-signal list
  item to inspect it. Nigeria is highlighted as home base; coverage is
  worldwide. Clicking a signal flies the globe to its reported location —
  country, state, city or community depth, matched to how precise the
  reporting actually is — with state/province boundaries and nearby place
  labels from a lazy-loaded Natural Earth admin-1 layer. Boundaries are
  vendored Natural Earth data: no tiles, no key,
  no CDN dependency.
- **Search & filters** — keyword, category, time window.
- **Watchlists** — keywords/categories/countries + minimum Nigeria impact,
  with live matching-event preview (email digest is the next step).
- **Methodology** — the exact scoring rules, public for readers. Scores
  are transparent, not predictions. Operational data health (ingestion
  runs, source lag, intent/newsletter/contact counts) is admin-only and
  not shown to readers.

## Data sources (all free, automated)

| Source | Type | Cadence |
|---|---|---|
| Nigerian publisher RSS | Premium Times, Punch, Vanguard, Daily Post, Channels TV, BusinessDay, ThisDay, Nairametrics | Every 5 minutes |
| Al Jazeera / BBC / Guardian RSS | Worldwide reporting for the globe and World Watch; Nigeria briefing remains consequence-gated | Every 5 minutes |
| Reuters via Google News | World, Business/Energy and Africa headline/link section feeds; no article scraping | Every 5 minutes |
| GDELT 2.0 | Media-derived global event signals | 15-minute files |
| USGS | Official earthquake feed | Polled each round |
| NASA EONET | Official natural events | Polled each round |

RSS descriptions provide factual detail. Report images come from RSS
media/enclosure tags and embedded images, or article `og:image` /
`twitter:image` / JSON-LD metadata during enrichment. Images stay
publisher-hosted (metadata + credit stored, lazy-loaded in the browser);
logos, tracking pixels and tiny thumbnails are rejected, and stories
without a usable image get a branded Catalyst Radar signal visual.
For main-briefing candidates with thin descriptions or no image,
article-page metadata may be fetched sequentially, robots-aware,
byte-capped and cached for seven days; only short attributed metadata
detail is used. `scripts/backfill_images.py` backfills older rows. Opinion, lifestyle, entertainment, campaign noise
and routine distant earthquakes are excluded from the main briefing. Similar
stories from different publishers are merged and shown with publisher names
and count, so corroboration is visible. If every source fails and the store is empty, clearly
labelled demo seed events load so the product is never a blank page.

## Architecture

```
Nigerian RSS / Al Jazeera / BBC / Guardian / GDELT / USGS / NASA EONET
        │  (systemd timer, every 5 min; one source failing never blocks others)
        ▼
Ingestion ──► editorial gate ──► corroboration merge ──► impact engine
        │                                      severity · confidence · Nigeria impact
        ▼
SQLite (operational store) ──► FastAPI ──► Cloudflare Pages frontend
        │
        └──► daily DuckDB export ──► partitioned Parquet (event_date/category)
                                      └──► sync to Cloudflare R2 later
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for design decisions and limits.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt

# Ingest once (live sources; falls back to labelled demo seed if all fail)
cd backend && ../.venv/bin/python -m app.ingest && cd ..

# API on http://127.0.0.1:8000  (docs at /docs)
cd backend && ../.venv/bin/uvicorn app.main:app --port 8000

# Frontend (separate terminal)
cd frontend && python3 -m http.server 8080   # http://127.0.0.1:8080

# Tests
.venv/bin/python -m pytest tests/ -q

# Parquet export
cd backend && ../.venv/bin/python -m app.parquet_export
```

## API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Public liveness: status, event count, freshness only |
| `GET /api/feed?q=&category=&country=&min_impact=&hours=&sort=` | Ranked feed / filters, with freshness |
| `GET /api/recent?hours=6&limit=` | Latest worldwide (main + World Watch), newest published/updated first, with freshness |
| `GET /api/search?q=` | Keyword search |
| `GET /api/events/{id}` | Event detail + related |
| `GET /api/nigeria-impact` | Sector status + top impact events |
| `GET /api/map` | Worldwide globe points with heat, continent, status and Nigeria impact |
| `GET/POST/DELETE /api/watchlists` | Watchlists with matching preview |
| `GET /api/admin/data-health` | Admin only (`X-Admin-Token` header): ingestion runs, source lag, intent/newsletter/contact counts. `/api/data-health` is the same protected endpoint |
| `GET /api/methodology` | Scoring rules, sources, limits |
| `POST /api/ingest` | Manual ingestion (token header if configured) |
| `POST /api/export-parquet` | Manual Parquet export (token header if configured) |

## Deploy (free-first)

1. Copy/clone this repo to `/opt/catalyst-radar` on the Ubuntu server.
2. `sudo bash deploy/install.sh` — creates the `catalyst` user, venv,
   systemd API service (1 worker, memory-capped), 15-minute ingestion timer,
   daily Parquet timer, and runs a first ingestion.
3. Edit `/opt/catalyst-radar/.env`: set a long random `CATALYST_INGEST_TOKEN`.
4. Put HTTPS in front of `127.0.0.1:8000` (Caddy example in
   `deploy/Caddyfile.example`, or Cloudflare Tunnel for a free hostname).
5. Deploy `frontend/` to Cloudflare Pages; set `CATALYST_API_BASE` in
   `frontend/config.js` to the public API origin, and restrict
   `CATALYST_CORS_ORIGINS` to the Pages origin.
6. Domain comes after the product is functional, per plan.

## Resource budget (1 CPU / 1GB RAM / 25GB disk)

- One uvicorn worker, systemd `MemoryMax=450M`; ingestion is a short-lived
  oneshot (`MemoryMax=400M`), never resident alongside heavy jobs.
- SQLite in WAL mode; no Kafka/Flink/Airflow/ClickHouse/Grafana resident.
- Dependencies: FastAPI, uvicorn, httpx, DuckDB only.
- Disk growth is bounded by GDELT filtering; Parquet export is compressed
  and partitioned for later R2 sync and off-server backup.

## Honest limits

- News-derived stories reflect reporting, not ground truth. Duplicate and
  syndicated stories are grouped, not counted as independent confirmation.
- Scores prioritise attention; they do not forecast prices or outcomes.
- One outlet is labelled as one outlet reporting; multiple independent
  outlets and official records rank higher. Specific unknowns are named per
  story instead of a blanket uncertainty warning.

## Footer, newsletter and contact

The footer carries About us, Vision, Contact us and a tailored newsletter
signup. Newsletter subscribers choose Nigeria-impact interests, optional
countries and frequency (daily, weekly or breaking); preferences are stored
in SQLite (`newsletter_subscribers`) via `POST /api/newsletter`, duplicates
update preferences instead of creating a second row, and every subscriber
gets an unsubscribe token (`POST`/`GET /api/newsletter/unsubscribe`). Email
sending is not wired yet; the stored preferences are the tailoring source
when it is. Contact-form messages are stored via `POST /api/contact`
(`contact_messages`). Subscriber/message counts are visible only in the
admin-only data-health endpoint, never to readers and never with email
addresses.

No public contact email is invented: set `window.CATALYST_CONTACT_EMAIL`
in `frontend/config.js` once a real Catalyst Radar mailbox exists and the
footer will show it as a mailto link alongside the form.

## See more sections and reader intent

Long lists never render in full: Hottest signals shows 6, each continent
section on the world map shows 4, and More developments / World Watch show
6, each expanding in batches of 6 via See more (Show less collapses).
Expansions and signal opens post allowlisted labels only
(event type, section, continent, category) to `POST /api/intent`, stored as
daily aggregate counters in `intent_counts` — no IP, email, cookie or
reader id. Aggregates appear only in the admin-only data-health endpoint
(`intent`), showing what readers actually ask to see.
