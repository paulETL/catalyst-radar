from __future__ import annotations
import hashlib, json, re, secrets, sqlite3, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from .editorial import briefing_order
from .coherence import headlines_same_story, summary_coherent
from .images import choose_image
from .presentation import SECTOR_LABELS, _same_story, merge_presented, present_event, story_identity

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
  id TEXT PRIMARY KEY,
  cluster_key TEXT UNIQUE NOT NULL,
  title TEXT NOT NULL, summary TEXT DEFAULT '',
  category TEXT NOT NULL, country TEXT DEFAULT '', region TEXT DEFAULT '',
  latitude REAL, longitude REAL,
  occurred_at TEXT NOT NULL, first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL,
  severity REAL NOT NULL, confidence REAL NOT NULL, confidence_label TEXT NOT NULL,
  nigeria_impact REAL NOT NULL, rank_score REAL NOT NULL DEFAULT 0,
  source_count INTEGER NOT NULL DEFAULT 1, mentions INTEGER NOT NULL DEFAULT 1,
  sources_json TEXT NOT NULL DEFAULT '[]', sectors_json TEXT NOT NULL DEFAULT '[]',
  why_it_matters TEXT DEFAULT '', watch_next TEXT DEFAULT '',
  timeline_json TEXT NOT NULL DEFAULT '[]', is_demo INTEGER NOT NULL DEFAULT 0,
  image_url TEXT DEFAULT '', image_source TEXT DEFAULT '',
  image_alt TEXT DEFAULT '', image_caption TEXT DEFAULT '',
  image_width INTEGER DEFAULT 0, image_height INTEGER DEFAULT 0,
  published_at TEXT DEFAULT '', source_updated_at TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_events_rank ON events(rank_score DESC);
CREATE INDEX IF NOT EXISTS idx_events_cat ON events(category, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_events_impact ON events(nigeria_impact DESC);
CREATE TABLE IF NOT EXISTS ingestion_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
  started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
  fetched INTEGER DEFAULT 0, stored INTEGER DEFAULT 0, error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS newsletter_subscribers (
  id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT NOT NULL UNIQUE,
  interests_json TEXT NOT NULL DEFAULT '[]', countries_json TEXT NOT NULL DEFAULT '[]',
  frequency TEXT NOT NULL DEFAULT 'daily', status TEXT NOT NULL DEFAULT 'active',
  unsubscribe_token_hash TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contact_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL,
  topic TEXT NOT NULL DEFAULT 'general', message TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS intent_counts (
  event_type TEXT NOT NULL, section TEXT NOT NULL DEFAULT '',
  continent TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
  day TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (event_type, section, continent, category, day)
);
CREATE TABLE IF NOT EXISTS watchlists (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT DEFAULT '',
  keywords_json TEXT NOT NULL DEFAULT '[]', categories_json TEXT NOT NULL DEFAULT '[]',
  countries_json TEXT NOT NULL DEFAULT '[]', min_impact REAL NOT NULL DEFAULT 6,
  created_at TEXT NOT NULL
);
"""

STOP = {"the","a","an","in","on","of","to","and","for","with","at","by","from","after","over","as","is","are","was","were","says","say","reported","reports"}

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def cluster_key(title: str, category: str, country: str, occurred_at: str, url: str = "", region: str = "") -> str:
    """One story = one cluster. Same article URL wins over coded verbs, so
    fight/assault/force-posture rows from one report merge into one event."""
    if url:
        identity = story_identity({"title": title, "url": url, "region": region,
                                   "country": country, "occurred_at": occurred_at})
        raw = f"{identity}|{occurred_at[:10]}"
        return hashlib.sha256(raw.encode()).hexdigest()[:24]
    tokens = [t for t in re.findall(r"[a-z0-9]+", title.lower())
              if t not in STOP and len(t) > 2
              and t not in {"fight", "assault", "posture", "force", "violence"}]
    try:
        hour = int(occurred_at[11:13]); bucket = f"{occurred_at[:10]}T{hour//6*6:02d}"
    except Exception:
        bucket = occurred_at[:13]
    raw = "|".join([" ".join(sorted(set(tokens))[:8]), category, country.upper(), bucket])
    return hashlib.sha256(raw.encode()).hexdigest()[:24]

class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        # Migrate databases created before report images existed.
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(events)")}
        for name, ddl in (
                ("image_url", "TEXT DEFAULT ''"), ("image_source", "TEXT DEFAULT ''"),
                ("image_alt", "TEXT DEFAULT ''"), ("image_caption", "TEXT DEFAULT ''"),
                ("image_width", "INTEGER DEFAULT 0"), ("image_height", "INTEGER DEFAULT 0"),
                ("published_at", "TEXT DEFAULT ''"), ("source_updated_at", "TEXT DEFAULT ''")):
            if name not in columns:
                self.conn.execute(f"ALTER TABLE events ADD COLUMN {name} {ddl}")
        self.conn.commit()
        # Presented/merged snapshot cache.  Presentation + corroboration is
        # the expensive read path; it only changes when ingestion writes.
        # Keyed by a DB version fingerprint (see _db_version) with a short
        # TTL for freshness decay, capped for the 1GB single-worker server.
        self._snapshot_cache: dict[tuple, tuple[float, int, list[dict]]] = {}
        self._local_version = 0

    def _db_version(self) -> tuple:
        """Fingerprint that changes when any process writes events.

        PRAGMA data_version moves when another connection commits (the
        ingestion timer is a separate process); count/last_seen/mentions
        and the latest ingestion run catch same-second writes.  The local
        counter covers writes through this connection.
        """
        try:
            data_version = self.conn.execute("PRAGMA data_version").fetchone()[0]
        except Exception:
            data_version = 0
        row = self.conn.execute(
            "SELECT COUNT(*) c, COALESCE(MAX(last_seen_at),'') m, "
            "COALESCE(SUM(mentions),0) s FROM events").fetchone()
        run = self.conn.execute(
            "SELECT COALESCE(MAX(id),0) r FROM ingestion_runs").fetchone()
        return (self._local_version, data_version, row["c"], row["m"],
                row["s"], run["r"])

    def _invalidate_cache(self) -> None:
        self._local_version += 1
        self._snapshot_cache.clear()

    def _merged_snapshot(self, key: tuple, load_rows, fetch: int = 0) -> list[dict]:
        """Merged/presented events for a query shape, cached by DB version.

        A snapshot fetched with a larger row limit satisfies smaller
        requests for the same shape, so the globe's 1500-row snapshot also
        serves the feed.  Returns shallow copies so callers may annotate
        top-level fields (heat, related) without polluting the cache.
        """
        cache_key = (self._db_version(), key)
        now = time.monotonic()
        hit = self._snapshot_cache.get(cache_key)
        if hit and now - hit[0] < 60 and hit[1] >= fetch:
            return [dict(e) for e in hit[2]]
        merged = merge_presented([self._raw(r) for r in load_rows()])
        # Drop stale-version entries, then cap memory: at most 4 snapshots
        # and ~2500 presented events total.
        self._snapshot_cache = {k: v for k, v in self._snapshot_cache.items()
                                if k[0] == cache_key[0] and now - v[0] < 60}
        self._snapshot_cache[cache_key] = (now, fetch, merged)
        while len(self._snapshot_cache) > 4 or \
                sum(len(v[2]) for v in self._snapshot_cache.values()) > 2500:
            oldest = min(self._snapshot_cache, key=lambda k: self._snapshot_cache[k][0])
            if oldest == cache_key:
                break
            del self._snapshot_cache[oldest]
        return [dict(e) for e in merged]

    def upsert_event(self, ev: dict) -> bool:
        """Insert or merge into an existing cluster. Returns True if new."""
        key = cluster_key(ev["title"], ev["category"], ev.get("country", ""), ev["occurred_at"], ev.get("url", ""), ev.get("region", ""))
        row = self.conn.execute("SELECT * FROM events WHERE cluster_key=?", (key,)).fetchone()
        if row is None:
            # Same readable story without/with a different link still merges.
            for cand in self.conn.execute(
                    "SELECT * FROM events WHERE title=? AND category=? ORDER BY rank_score DESC LIMIT 20",
                    (ev["title"], ev["category"])):
                if str(cand["occurred_at"])[:10] != str(ev["occurred_at"])[:10]:
                    continue
                # Identical generic titles are not proof of one story.
                cand_raw = self._raw(cand)
                same_url = bool(ev.get("url")) and any(
                    s.get("url") == ev["url"] for s in cand_raw.get("sources", []))
                if same_url or (
                        headlines_same_story(ev["title"], cand["title"],
                                             location_a=ev.get("region", ""),
                                             location_b=cand["region"])
                        and (summary_coherent(ev["title"], cand["summary"] or "",
                                              location=ev.get("region", ""))
                             or summary_coherent(cand["title"], ev.get("summary", ""),
                                                 location=cand["region"]))):
                    row = cand; key = cand["cluster_key"]; break
        if row is None:
            # Cross-publisher corroboration: similar headline, same story.
            for cand in self.conn.execute(
                    "SELECT * FROM events WHERE category=? AND occurred_at >= datetime(?, '-3 days') "
                    "AND occurred_at <= datetime(?, '+3 days') ORDER BY rank_score DESC LIMIT 100",
                    (ev["category"], ev["occurred_at"], ev["occurred_at"])):
                raw = self._raw(cand)
                if _same_story({**ev, "headline": ev["title"], "location_label": ev.get("region", "")},
                               {**raw, "headline": raw["title"], "location_label": raw.get("region", "")}):
                    row = cand; key = cand["cluster_key"]; break
        if row is None and ev.get("url"):
            # Older rows were keyed by coded title; merge into the same article.
            for cand in self.conn.execute(
                    "SELECT * FROM events WHERE sources_json LIKE ? ORDER BY rank_score DESC LIMIT 20",
                    (f"%{ev['url']}%",)):
                if story_identity(self._raw(cand)) == story_identity(ev):
                    row = cand; key = cand["cluster_key"]; break
        ts = now_iso()
        src = {"name": ev["source"], "url": ev.get("url", ""), "seen_at": ts, "publisher": ev.get("publisher", ""),
               "title": ev.get("title", ""), "summary": ev.get("summary", ""),
               "image_url": ev.get("image_url", ""), "image_source": ev.get("image_source", ""),
               "image_alt": ev.get("image_alt", ""), "image_caption": ev.get("image_caption", ""),
               "image_width": ev.get("image_width", 0), "image_height": ev.get("image_height", 0),
               "published_at": ev.get("published_at", ""), "source_updated_at": ev.get("source_updated_at", "")}
        if row is None:
            eid = hashlib.sha256(key.encode()).hexdigest()[:16]
            self.conn.execute(
                """INSERT INTO events (id,cluster_key,title,summary,category,country,region,latitude,longitude,
                   occurred_at,first_seen_at,last_seen_at,severity,confidence,confidence_label,nigeria_impact,
                   rank_score,source_count,mentions,sources_json,sectors_json,why_it_matters,watch_next,timeline_json,is_demo,
                   image_url,image_source,image_alt,image_caption,image_width,image_height,published_at,source_updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (eid, key, ev["title"], ev.get("summary", ""), ev["category"], ev.get("country", ""),
                 ev.get("region", ""), ev.get("latitude"), ev.get("longitude"), ev["occurred_at"], ts, ts,
                 ev["severity"], ev["confidence"], ev["confidence_label"], ev["nigeria_impact"], ev.get("rank_score", 0),
                 1, ev.get("mentions", 1), json.dumps([src]), json.dumps(ev.get("affected_sectors", [])),
                 ev.get("why_it_matters", ""), ev.get("watch_next", ""),
                 json.dumps([{"at": ts, "note": "First picked up from news reporting" if ev["source"] == "GDELT" else f"First recorded by {ev['source']}"}]),
                 1 if ev.get("is_demo") else 0,
                 ev.get("image_url", ""), ev.get("image_source", ""),
                 ev.get("image_alt", ""), ev.get("image_caption", ""),
                 int(ev.get("image_width") or 0), int(ev.get("image_height") or 0),
                 ev.get("published_at", ""), ev.get("source_updated_at", "")))
            self.conn.commit(); self._invalidate_cache(); return True
        sources = json.loads(row["sources_json"])
        existing_src = next((s for s in sources if src["url"] and s.get("url") == src["url"]), None)
        if existing_src is None:
            sources.append(src)
        elif src.get("image_url") and not existing_src.get("image_url"):
            # Backfill image metadata onto an already-known article.
            for field in ("image_url", "image_source", "image_alt",
                          "image_caption", "image_width", "image_height"):
                existing_src[field] = src.get(field, "")
        timeline = json.loads(row["timeline_json"])
        note = ("Another related news signal was grouped into this story"
                if ev["source"] == "GDELT" else f"Update recorded by {ev['source']}")
        if not timeline or timeline[-1].get("note") != note:
            timeline.append({"at": ts, "note": note})
        new_conf = min(0.98, row["confidence"] + 0.05)
        label = "high" if new_conf >= 0.75 else "medium" if new_conf >= 0.5 else "low"
        # Title and summary are chosen as a coherent pair, never independently
        # by length.  Independent longest-title/longest-summary selection is
        # how an Owerri headline acquired a Wike/Abuja summary.
        row_pair_ok = summary_coherent(row["title"], row["summary"] or "",
                                       location=row["region"])
        ev_pair_ok = summary_coherent(ev["title"], ev.get("summary", ""),
                                      location=ev.get("region", ""))
        if ev_pair_ok and (not row_pair_ok
                           or len(ev.get("summary", "")) > len(row["summary"] or "")):
            title, summary = ev["title"], ev.get("summary", "")
            chosen_why, chosen_watch = ev.get("why_it_matters", ""), ev.get("watch_next", "")
        elif row_pair_ok:
            title, summary = row["title"], row["summary"] or ""
            chosen_why, chosen_watch = row["why_it_matters"], row["watch_next"]
        elif ev_pair_ok:
            title, summary = ev["title"], ev.get("summary", "")
            chosen_why, chosen_watch = ev.get("why_it_matters", ""), ev.get("watch_next", "")
        else:
            # Neither pair is trustworthy: keep the stronger headline with no
            # borrowed summary; presentation will use a headline-only summary.
            title = ev["title"] if len(ev["title"]) >= len(row["title"]) else row["title"]
            summary = ""
            chosen_why = chosen_watch = ""
        category = ev["category"] if row["category"] in ("world", "politics") else row["category"]
        from .scoring import affected_sectors as _sectors_for
        sectors = sorted(set(_sectors_for(f"{title} {summary}")))
        # Backfill/upgrade the report image when a later fetch finds one.
        row_keys = row.keys()
        best_image = choose_image([
            {"url": row["image_url"] if "image_url" in row_keys else "",
             "credit": row["image_source"] if "image_source" in row_keys else "",
             "alt": row["image_alt"] if "image_alt" in row_keys else "",
             "caption": row["image_caption"] if "image_caption" in row_keys else "",
             "width": row["image_width"] if "image_width" in row_keys else 0,
             "height": row["image_height"] if "image_height" in row_keys else 0,
             "source": "media:content", "source_headline": row["title"]},
            {"url": ev.get("image_url", ""), "credit": ev.get("image_source", ""),
             "alt": ev.get("image_alt", ""), "caption": ev.get("image_caption", ""),
             "width": ev.get("image_width", 0), "height": ev.get("image_height", 0),
             "source": "og:image", "source_headline": ev["title"]}],
            publisher=ev.get("publisher", ""), headline=title,
            location=ev.get("region", ""))
        self.conn.execute(
            """UPDATE events SET title=?, summary=?, category=?, last_seen_at=?, source_count=?,
               mentions=mentions+?, severity=MAX(severity,?), nigeria_impact=MAX(nigeria_impact,?),
               rank_score=MAX(rank_score,?), confidence=?, confidence_label=?,
               sources_json=?, sectors_json=?, timeline_json=?, why_it_matters=?, watch_next=?,
               image_url=?, image_source=?, image_alt=?, image_caption=?,
               image_width=?, image_height=?,
               published_at=CASE WHEN published_at='' OR (?<>'' AND ?<published_at) THEN ? ELSE published_at END,
               source_updated_at=CASE WHEN ?<>'' AND ? > source_updated_at THEN ? ELSE source_updated_at END
               WHERE cluster_key=?""",
            (title, summary, category, ts, len(sources), ev.get("mentions", 1),
             ev["severity"], ev["nigeria_impact"], ev.get("rank_score", 0),
             round(new_conf, 2), label,
             json.dumps(sources[-20:]), json.dumps(sectors), json.dumps(timeline[-30:]),
             chosen_why, chosen_watch,
             best_image.get("image_url", ""), best_image.get("image_source", ""),
             best_image.get("image_alt", ""), best_image.get("image_caption", ""),
             int(best_image.get("image_width") or 0),
             int(best_image.get("image_height") or 0),
             ev.get("published_at", ""), ev.get("published_at", ""), ev.get("published_at", ""),
             ev.get("source_updated_at", ""), ev.get("source_updated_at", ""), ev.get("source_updated_at", ""), key))
        self.conn.commit(); self._invalidate_cache(); return False

    def query_events(self, *, q="", category="", country="", min_impact=0.0,
                     min_severity=0.0, hours=168, limit=50, offset=0, sort="rank",
                     scope="main") -> list[dict]:
        where, args = ["occurred_at >= datetime('now', ?)"], [f"-{int(hours)} hours"]
        if category: where.append("category=?"); args.append(category)
        if min_impact: where.append("nigeria_impact>=?"); args.append(min_impact)
        if min_severity: where.append("severity>=?"); args.append(min_severity)
        order = {"rank": "rank_score DESC", "impact": "nigeria_impact DESC, severity DESC",
                 "recent": "occurred_at DESC", "severity": "severity DESC"}.get(sort, "rank_score DESC")
        # Fetch extra rows: duplicates merge at read time and search matches
        # the plain-English headline, which old coded titles do not contain.
        fetch = min(max(limit + offset, 50) * 8, 1200)
        events = self._merged_snapshot(
            ("events", int(hours), category, float(min_impact),
             float(min_severity), order),
            lambda: self.conn.execute(
                f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?",
                (*args, fetch)).fetchall(), fetch=fetch)
        if q:
            needle = q.lower()
            events = [e for e in events if needle in " ".join([
                e["headline"], e["plain_summary"], e["location_label"],
                e["country_label"], e["category_label"],
                " ".join(e["affected_sector_labels"])]).lower()]
        if country:
            needle = country.lower()
            events = [e for e in events if needle in e["country_label"].lower()
                      or needle in e["location_label"].lower()]
        if scope in {"main", "world"}:
            events = [e for e in events if e.get("briefing_scope") == scope]
        elif scope == "briefing":
            events = [e for e in events if e.get("briefing_scope") in {"main", "world"}]
        # Editorial rank is computed at read time (corroboration + calibration).
        if sort == "rank":
            events.sort(key=lambda e: float(e.get("rank_score") or 0), reverse=True)
            if scope == "main" and not q and not category and not country:
                events = briefing_order(events, top_n=12)
        elif sort == "impact":
            events.sort(key=lambda e: (float(e.get("nigeria_impact") or 0),
                                       float(e.get("severity") or 0)), reverse=True)
        elif sort == "recent":
            events.sort(key=lambda e: str(e.get("latest_at") or e.get("occurred_at", "")), reverse=True)
        elif sort == "severity":
            events.sort(key=lambda e: float(e.get("severity") or 0), reverse=True)
        return events[offset:offset + limit]

    def get_event(self, eid: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        if not r: return None
        raw = self._raw(r)
        merged = self._merged_snapshot(
            ("detail", eid, r["occurred_at"]),
            lambda: self.conn.execute(
                "SELECT * FROM events WHERE occurred_at >= datetime(?, '-3 days') "
                "AND occurred_at <= datetime(?, '+3 days') ORDER BY rank_score DESC LIMIT 500",
                (r["occurred_at"], r["occurred_at"])).fetchall())
        raw_urls = {s.get("url") for s in raw.get("sources", []) if s.get("url")}
        ev = next((e for e in merged if e["id"] == eid or
                   raw_urls & {s.get("url") for s in e["sources"]}), None)
        if ev is None:
            ev = merge_presented([raw])[0]
        ev["related"] = [e for e in merged
                         if e["id"] != ev["id"] and e["category"] == ev["category"]
                         and e.get("briefing_scope") == "main"][:5]
        return ev

    def map_points(self, hours=168, min_impact=0.0) -> list[dict]:
        """Worldwide globe points under the same editorial gates as briefing.

        Only main-briefing and World Watch stories may plot.  There is no
        severity/mentions bypass: that bypass let truncated headlines and
        gossip onto the globe.  Uncertain locations are omitted rather than
        plotted at false coordinates.  Selection is continent-balanced with
        a Nigeria sub-cap so home volume cannot swamp the world.
        """
        merged = self._merged_snapshot(
            ("events", int(hours), "", float(min_impact), 0.0, "rank_score DESC"),
            lambda: self.conn.execute(
                """SELECT * FROM events
                   WHERE occurred_at >= datetime('now', ?) AND nigeria_impact>=?
                   ORDER BY rank_score DESC LIMIT 1500""",
                (f"-{int(hours)} hours", min_impact)).fetchall(), fetch=1500)
        eligible = []
        for e in merged:
            if e.get("latitude") is None or e.get("longitude") is None:
                continue
            if e.get("location_precision") == "unknown" or e.get("location_uncertain"):
                continue
            if str(e.get("location_label", "")).lower().startswith("location unclear"):
                continue
            scope = e.get("briefing_scope")
            if scope not in {"main", "world"}:
                continue
            # Heat blends seriousness, Nigeria consequence and corroboration.
            heat = round(min(10.0,
                             float(e.get("severity") or 0) * 0.60
                             + float(e.get("nigeria_impact") or 0) * 0.30
                             + min(int(e.get("publisher_count") or 1), 4) * 0.25), 2)
            e["heat"] = heat
            e["map_scope"] = "demo" if e.get("is_demo") else ("nigeria" if scope == "main" else "world")
            eligible.append(e)

        # Deduplicate by story identity and by normalised headline, keeping
        # the hottest version and combining publisher corroboration.
        deduped: dict[str, dict] = {}
        for e in sorted(eligible, key=lambda x: (float(x.get("heat") or 0),
                                                 float(x.get("rank_score") or 0)), reverse=True):
            headline_key = " ".join(re.findall(r"[a-z0-9]+", str(e.get("headline", "")).lower()))
            keys = [story_identity(e), f"headline:{headline_key}"]
            existing = next((deduped[k] for k in keys if k in deduped), None)
            if existing is None:
                for k in keys:
                    deduped[k] = e
            else:
                names = list(existing.get("publisher_names") or [])
                for name in e.get("publisher_names") or []:
                    if name not in names:
                        names.append(name)
                existing["publisher_names"] = names
                existing["publisher_count"] = len(names)
                existing["mentions"] = int(existing.get("mentions") or 0) + int(e.get("mentions") or 0)
        unique = []
        seen_ids = set()
        for e in deduped.values():
            if id(e) not in seen_ids:
                unique.append(e); seen_ids.add(id(e))
        unique.sort(key=lambda e: (float(e.get("heat") or 0),
                                   float(e.get("rank_score") or 0)), reverse=True)

        # Continent-balanced selection: highest heat per continent first,
        # Nigeria capped as a sub-quota of Africa, readable total.
        total_cap = 54
        nigeria_cap = 16
        continent_caps = {"Africa": 22, "Europe": 8, "Asia": 10,
                          "North America": 8, "South America": 6,
                          "Oceania": 4, "Antarctica": 1, "World": 0}
        selected: list[dict] = []
        selected_ids: set[int] = set()
        continent_counts: dict[str, int] = {}
        nigeria_count = 0

        def try_add(e: dict, *, respect_continent_cap: bool) -> bool:
            nonlocal nigeria_count
            if id(e) in selected_ids or len(selected) >= total_cap:
                return False
            continent = str(e.get("continent") or "World")
            if continent == "World":
                return False
            if respect_continent_cap and continent_counts.get(continent, 0) >= continent_caps.get(continent, 4):
                return False
            is_nigeria = str(e.get("country_label") or e.get("country") or "") == "Nigeria"
            if is_nigeria and nigeria_count >= nigeria_cap:
                return False
            selected.append(e); selected_ids.add(id(e))
            continent_counts[continent] = continent_counts.get(continent, 0) + 1
            if is_nigeria:
                nigeria_count += 1
            return True

        for continent in continent_caps:
            for e in unique:
                if str(e.get("continent") or "World") == continent:
                    try_add(e, respect_continent_cap=True)
        # Fill remaining room by heat; continent quotas are soft in the fill
        # pass, but the Nigeria cap and total cap are hard.
        for e in unique:
            try_add(e, respect_continent_cap=False)
        selected.sort(key=lambda e: (float(e.get("heat") or 0),
                                     float(e.get("rank_score") or 0)), reverse=True)

        points = []
        for e in selected:
            points.append({k: e.get(k) for k in (
                "id", "headline", "title", "plain_summary", "summary", "why_nigeria",
                "category", "category_label", "country", "country_label",
                "location_label", "continent", "location_precision",
                "latitude", "longitude", "severity", "severity_label",
                "nigeria_impact", "impact_label", "heat", "map_scope",
                "occurred_at", "published_at", "updated_at", "source_updated_at",
                "first_seen_at", "last_seen_at", "latest_at", "timestamp_at", "timestamp_label", "status_label", "publisher_names",
                "publisher_count", "briefing_scope", "mentions",
                "image_url", "image_source", "image_alt", "image_caption",
                "image_width", "image_height")})
        return points

    def recent_events(self, hours=6, limit=60, offset=0) -> dict:
        """Latest worldwide: main + World Watch, strictly newest first.

        Sorted by latest_at (source published/updated time, else recorded/
        first-seen), never by rank and never by routine feed re-seeing.
        """
        merged = self._merged_snapshot(
            ("recent-pool",),
            lambda: self.conn.execute(
                "SELECT * FROM events ORDER BY last_seen_at DESC LIMIT 1500").fetchall(),
            fetch=1500)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=int(hours))
        def parse(v):
            try:
                dt=datetime.fromisoformat(str(v or "").replace("Z","+00:00"))
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                return None
        recent=[]
        for e in merged:
            if e.get("briefing_scope") not in {"main","world"} or e.get("is_demo"):
                continue
            dt=parse(e.get("latest_at") or e.get("occurred_at"))
            if dt and dt>=cutoff:
                recent.append(e)
        recent.sort(key=lambda e: str(e.get("latest_at") or e.get("occurred_at","")), reverse=True)
        return {"window_hours": int(hours), "count": len(recent),
                "events": recent[offset:offset+limit],
                "freshness": self.freshness(recent_count=len(recent), window_hours=int(hours))}

    def freshness(self, recent_count=None, window_hours=6) -> dict:
        """Ingestion freshness: sources are checked every 5 minutes.
        Delayed when no source has succeeded for over 15 minutes."""
        row=self.conn.execute(
            "SELECT MAX(finished_at) t FROM ingestion_runs WHERE status='ok'").fetchone()
        last=row["t"] if row else None
        now=datetime.now(timezone.utc)
        last_dt=None
        if last:
            try:
                last_dt=datetime.fromisoformat(str(last).replace("Z","+00:00"))
                if not last_dt.tzinfo: last_dt=last_dt.replace(tzinfo=timezone.utc)
            except Exception:
                last_dt=None
        age_min=round((now-last_dt).total_seconds()/60) if last_dt else None
        status="unknown" if last_dt is None else ("delayed" if age_min>15 else "live")
        if recent_count is None:
            recent_count=self.recent_events(hours=window_hours, limit=1)["count"]
        return {"status": status, "is_live": status=="live",
                "last_ingestion_at": last or "",
                "last_updated_at": last or "",
                "minutes_ago": age_min,
                "next_expected_at": (last_dt+timedelta(minutes=5)).isoformat(timespec="seconds") if last_dt else "",
                "check_interval_minutes": 5,
                "recent_count": recent_count, "recent_window_hours": int(window_hours)}

    def impact_summary(self, hours=168) -> dict:
        events = self.query_events(hours=hours, sort="impact", limit=500)
        sectors = {}
        for e in events:  # merged events only: one story counts once
            for s in e["affected_sectors"]:
                cur = sectors.setdefault(s, {"sector": s, "sector_label": SECTOR_LABELS.get(s, s.replace("_", " ")),
                                             "events": 0, "max_impact": 0.0, "avg_severity": 0.0})
                cur["events"] += 1; cur["max_impact"] = max(cur["max_impact"], e["nigeria_impact"])
                cur["avg_severity"] += e["severity"]
        out = []
        for cur in sectors.values():
            cur["avg_severity"] = round(cur["avg_severity"] / cur["events"], 1)
            cur["status"] = ("critical" if cur["max_impact"] >= 8.5 else "elevated" if cur["max_impact"] >= 7
                             else "watch" if cur["max_impact"] >= 5 else "calm")
            cur["status_label"] = {"critical": "Needs close attention", "elevated": "Elevated",
                                   "watch": "Watch", "calm": "Calm"}[cur["status"]]
            out.append(cur)
        return {"window_hours": hours, "sectors": sorted(out, key=lambda x: -x["max_impact"]),
                "top_events": events[:20]}

    def record_run(self, source, status, fetched=0, stored=0, error="", started=None):
        self.conn.execute(
            "INSERT INTO ingestion_runs (source,started_at,finished_at,status,fetched,stored,error) VALUES (?,?,?,?,?,?,?)",
            (source, started or now_iso(), now_iso(), status, fetched, stored, error[:500]))
        self.conn.commit(); self._invalidate_cache()

    def data_health(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
        demo = self.conn.execute("SELECT COUNT(*) c FROM events WHERE is_demo=1").fetchone()["c"]
        runs = [dict(r) for r in self.conn.execute(
            "SELECT * FROM ingestion_runs ORDER BY id DESC LIMIT 20").fetchall()]
        last_ok = {}
        for r in self.conn.execute(
                "SELECT source, MAX(finished_at) t FROM ingestion_runs WHERE status='ok' GROUP BY source"):
            last_ok[r["source"]] = r["t"]
        # Per-source lag: newest source timestamp vs when we checked.
        newest_by_source: dict[str, str] = {}
        for r in self.conn.execute("SELECT sources_json FROM events"):
            try:
                srcs = json.loads(r["sources_json"] or "[]")
            except Exception:
                continue
            for s in srcs:
                name = s.get("name") or ""
                stamp = max(s.get("source_updated_at") or "", s.get("published_at") or "")
                if name and stamp and stamp > newest_by_source.get(name, ""):
                    newest_by_source[name] = stamp
        now_dt = datetime.now(timezone.utc)
        def _parse(v):
            try:
                dt = datetime.fromisoformat(str(v or "").replace("Z", "+00:00"))
                return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
            except Exception:
                return None
        source_freshness = {}
        for name in sorted(set(last_ok) | set(newest_by_source)):
            checked = _parse(last_ok.get(name)); newest = _parse(newest_by_source.get(name))
            checked_age = round((now_dt - checked).total_seconds() / 60) if checked else None
            lag = round((checked - newest).total_seconds() / 60) if (checked and newest) else None
            source_freshness[name] = {
                "last_success_at": last_ok.get(name, ""),
                "checked_minutes_ago": checked_age,
                "newest_source_at": newest_by_source.get(name, ""),
                "source_lag_minutes": lag,
                "stale": bool(checked_age is None or checked_age > 15),
                "lag_warning": bool(lag is not None and lag > 180),
            }
        subs = self.conn.execute(
            "SELECT COUNT(*) c FROM newsletter_subscribers WHERE status='active'").fetchone()["c"]
        msgs = self.conn.execute("SELECT COUNT(*) c FROM contact_messages").fetchone()["c"]
        return {"events_total": total, "demo_events": demo,
                "newsletter_subscribers": subs, "contact_messages": msgs,
                "intent": self.intent_summary(), "freshness": self.freshness(),
                "last_success_by_source": last_ok, "source_freshness": source_freshness,
                "recent_runs": runs, "generated_at": now_iso()}


    # ---- Reader intent (aggregate only, no personal data) ----
    def record_intent(self, event_type, section="", continent="", category="") -> dict:
        """Count what readers ask to see more of.  Only the allowlisted
        event/section/continent/category labels and the day are kept:
        no IP, email, user agent, cookie or per-reader row ever exists."""
        day = datetime.now(timezone.utc).date().isoformat()
        self.conn.execute(
            """INSERT INTO intent_counts (event_type,section,continent,category,day,count)
               VALUES (?,?,?,?,?,1)
               ON CONFLICT(event_type,section,continent,category,day)
               DO UPDATE SET count=count+1""",
            (event_type, section, continent, category, day))
        self.conn.commit()
        return {"status": "recorded"}

    def intent_summary(self) -> dict:
        def grouped(column):
            return {r["k"]: r["c"] for r in self.conn.execute(
                f"SELECT {column} k, SUM(count) c FROM intent_counts "
                f"WHERE {column}<>'' GROUP BY {column} ORDER BY c DESC")}
        total = self.conn.execute(
            "SELECT COALESCE(SUM(count),0) c FROM intent_counts").fetchone()["c"]
        return {"total": total, "by_event_type": grouped("event_type"),
                "by_section": grouped("section"),
                "by_continent": grouped("continent"),
                "by_category": grouped("category")}

    # ---- Newsletter + contact (footer) ----
    def subscribe_newsletter(self, email, interests, countries, frequency) -> dict:
        email = email.strip().lower()
        row = self.conn.execute(
            "SELECT * FROM newsletter_subscribers WHERE email=?", (email,)).fetchone()
        ts = now_iso()
        if row is None:
            token = secrets.token_urlsafe(32)
            self.conn.execute(
                """INSERT INTO newsletter_subscribers
                   (email,interests_json,countries_json,frequency,status,
                    unsubscribe_token_hash,created_at,updated_at)
                   VALUES (?,?,?,?, 'active', ?,?,?)""",
                (email, json.dumps(interests), json.dumps(countries), frequency,
                 hashlib.sha256(token.encode()).hexdigest(), ts, ts))
            self.conn.commit()
            return {"status": "subscribed", "email": email, "interests": interests,
                    "countries": countries, "frequency": frequency,
                    "unsubscribe_token": token}
        # Duplicate: update tailoring, reactivate if needed. Never hand the
        # unsubscribe token to whoever re-enters someone else's email.
        self.conn.execute(
            """UPDATE newsletter_subscribers SET interests_json=?, countries_json=?,
               frequency=?, status='active', updated_at=? WHERE email=?""",
            (json.dumps(interests), json.dumps(countries), frequency, ts, email))
        self.conn.commit()
        return {"status": "updated", "email": email, "interests": interests,
                "countries": countries, "frequency": frequency}

    def unsubscribe_newsletter(self, token: str) -> bool:
        if not token:
            return False
        digest = hashlib.sha256(token.strip().encode()).hexdigest()
        cur = self.conn.execute(
            "UPDATE newsletter_subscribers SET status='unsubscribed', updated_at=? "
            "WHERE unsubscribe_token_hash=? AND status='active'", (now_iso(), digest))
        self.conn.commit()
        return cur.rowcount > 0

    def create_contact_message(self, name, email, topic, message) -> dict:
        cur = self.conn.execute(
            "INSERT INTO contact_messages (name,email,topic,message,created_at) "
            "VALUES (?,?,?,?,?)",
            (name.strip(), email.strip().lower(), topic, message.strip(), now_iso()))
        self.conn.commit()
        return {"status": "received", "id": cur.lastrowid}

    def create_watchlist(self, name, email, keywords, categories, countries, min_impact) -> dict:
        cur = self.conn.execute(
            """INSERT INTO watchlists (name,email,keywords_json,categories_json,countries_json,min_impact,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (name, email, json.dumps(keywords), json.dumps(categories), json.dumps(countries), min_impact, now_iso()))
        self.conn.commit()
        return self.get_watchlist(cur.lastrowid)

    def get_watchlist(self, wid: int) -> dict | None:
        r = self.conn.execute("SELECT * FROM watchlists WHERE id=?", (wid,)).fetchone()
        if not r: return None
        d = dict(r)
        for k in ("keywords", "categories", "countries"):
            d[k] = json.loads(d.pop(f"{k}_json"))
        # Matching current events = the digest preview.
        evs = self.query_events(hours=168, min_impact=d["min_impact"], limit=100)
        def match(e):
            text = f"{e['headline']} {e['plain_summary']} {e['location_label']} {e['country_label']}".lower()
            return (not d["keywords"] or any(k.lower() in text for k in d["keywords"])) and \
                   (not d["categories"] or e["category"] in d["categories"]) and \
                   (not d["countries"] or any(c.lower() in e["country_label"].lower() or c.lower() in e["location_label"].lower() for c in d["countries"]))
        d["matching_events"] = [e for e in evs if match(e)][:20]
        return d

    def list_watchlists(self) -> list[dict]:
        return [self.get_watchlist(r["id"]) for r in
                self.conn.execute("SELECT id FROM watchlists ORDER BY id DESC").fetchall()]

    def delete_watchlist(self, wid: int) -> bool:
        cur = self.conn.execute("DELETE FROM watchlists WHERE id=?", (wid,))
        self.conn.commit(); return cur.rowcount > 0

    @staticmethod
    def _raw(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["sources"] = json.loads(d.pop("sources_json"))
        d["affected_sectors"] = json.loads(d.pop("sectors_json"))
        d["timeline"] = json.loads(d.pop("timeline_json"))
        d.pop("cluster_key", None)
        d["is_demo"] = bool(d["is_demo"])
        return d

    @classmethod
    def _row(cls, r: sqlite3.Row) -> dict:
        return present_event(cls._raw(r))
