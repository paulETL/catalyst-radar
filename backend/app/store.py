from __future__ import annotations
import hashlib, json, re, sqlite3
from datetime import datetime, timezone
from pathlib import Path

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
  timeline_json TEXT NOT NULL DEFAULT '[]', is_demo INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_events_rank ON events(rank_score DESC);
CREATE INDEX IF NOT EXISTS idx_events_cat ON events(category, occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_events_impact ON events(nigeria_impact DESC);
CREATE TABLE IF NOT EXISTS ingestion_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL,
  started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL,
  fetched INTEGER DEFAULT 0, stored INTEGER DEFAULT 0, error TEXT DEFAULT ''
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

def cluster_key(title: str, category: str, country: str, occurred_at: str) -> str:
    tokens = [t for t in re.findall(r"[a-z0-9]+", title.lower()) if t not in STOP and len(t) > 2]
    bucket = occurred_at[:13]  # hour bucket; widened below to 6h
    try:
        hour = int(occurred_at[11:13]); bucket = f"{occurred_at[:10]}T{hour//6*6:02d}"
    except Exception:
        pass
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
        self.conn.commit()

    def upsert_event(self, ev: dict) -> bool:
        """Insert or merge into an existing cluster. Returns True if new."""
        key = cluster_key(ev["title"], ev["category"], ev.get("country", ""), ev["occurred_at"])
        row = self.conn.execute("SELECT * FROM events WHERE cluster_key=?", (key,)).fetchone()
        ts = now_iso()
        src = {"name": ev["source"], "url": ev.get("url", ""), "seen_at": ts}
        if row is None:
            eid = hashlib.sha256(key.encode()).hexdigest()[:16]
            self.conn.execute(
                """INSERT INTO events (id,cluster_key,title,summary,category,country,region,latitude,longitude,
                   occurred_at,first_seen_at,last_seen_at,severity,confidence,confidence_label,nigeria_impact,
                   rank_score,source_count,mentions,sources_json,sectors_json,why_it_matters,watch_next,timeline_json,is_demo)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (eid, key, ev["title"], ev.get("summary", ""), ev["category"], ev.get("country", ""),
                 ev.get("region", ""), ev.get("latitude"), ev.get("longitude"), ev["occurred_at"], ts, ts,
                 ev["severity"], ev["confidence"], ev["confidence_label"], ev["nigeria_impact"], ev.get("rank_score", 0),
                 1, ev.get("mentions", 1), json.dumps([src]), json.dumps(ev.get("affected_sectors", [])),
                 ev.get("why_it_matters", ""), ev.get("watch_next", ""),
                 json.dumps([{"at": ts, "note": f"First detected via {ev['source']}"}]),
                 1 if ev.get("is_demo") else 0))
            self.conn.commit(); return True
        sources = json.loads(row["sources_json"])
        if not any(s["url"] == src["url"] and src["url"] for s in sources):
            sources.append(src)
        timeline = json.loads(row["timeline_json"])
        timeline.append({"at": ts, "note": f"Update via {ev['source']}"})
        new_conf = min(0.98, row["confidence"] + 0.05)
        label = "high" if new_conf >= 0.75 else "medium" if new_conf >= 0.5 else "low"
        self.conn.execute(
            """UPDATE events SET last_seen_at=?, source_count=?, mentions=mentions+?,
               severity=MAX(severity,?), nigeria_impact=MAX(nigeria_impact,?),
               confidence=?, confidence_label=?, sources_json=?, timeline_json=?
               WHERE cluster_key=?""",
            (ts, len(sources), ev.get("mentions", 1), ev["severity"], ev["nigeria_impact"],
             round(new_conf, 2), label,
             json.dumps(sources[-20:]), json.dumps(timeline[-30:]), key))
        self.conn.commit(); return False

    def query_events(self, *, q="", category="", country="", min_impact=0.0,
                     min_severity=0.0, hours=168, limit=50, offset=0, sort="rank") -> list[dict]:
        where, args = ["occurred_at >= datetime('now', ?)"], [f"-{int(hours)} hours"]
        if q:
            where.append("(title LIKE ? OR summary LIKE ? OR country LIKE ?)")
            args += [f"%{q}%"] * 3
        if category: where.append("category=?"); args.append(category)
        if country: where.append("country LIKE ?"); args.append(f"%{country}%")
        if min_impact: where.append("nigeria_impact>=?"); args.append(min_impact)
        if min_severity: where.append("severity>=?"); args.append(min_severity)
        order = {"rank": "rank_score DESC", "impact": "nigeria_impact DESC, severity DESC",
                 "recent": "occurred_at DESC", "severity": "severity DESC"}.get(sort, "rank_score DESC")
        rows = self.conn.execute(
            f"SELECT * FROM events WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ? OFFSET ?",
            (*args, limit, offset)).fetchall()
        return [self._row(r) for r in rows]

    def get_event(self, eid: str) -> dict | None:
        r = self.conn.execute("SELECT * FROM events WHERE id=?", (eid,)).fetchone()
        if not r: return None
        ev = self._row(r)
        ev["related"] = [self._row(x) for x in self.conn.execute(
            "SELECT * FROM events WHERE category=? AND id!=? ORDER BY rank_score DESC LIMIT 5",
            (ev["category"], eid)).fetchall()]
        return ev

    def map_points(self, hours=168, min_impact=0.0) -> list[dict]:
        rows = self.conn.execute(
            """SELECT id,title,category,country,latitude,longitude,severity,nigeria_impact,occurred_at
               FROM events WHERE latitude IS NOT NULL AND longitude IS NOT NULL
               AND occurred_at >= datetime('now', ?) AND nigeria_impact>=?
               ORDER BY rank_score DESC LIMIT 500""", (f"-{int(hours)} hours", min_impact)).fetchall()
        return [dict(r) for r in rows]

    def impact_summary(self, hours=168) -> dict:
        sectors = {}
        for r in self.conn.execute(
                "SELECT sectors_json, nigeria_impact, severity FROM events WHERE occurred_at>=datetime('now',?)",
                (f"-{int(hours)} hours",)):
            for s in json.loads(r["sectors_json"]):
                cur = sectors.setdefault(s, {"sector": s, "events": 0, "max_impact": 0.0, "avg_severity": 0.0})
                cur["events"] += 1; cur["max_impact"] = max(cur["max_impact"], r["nigeria_impact"])
                cur["avg_severity"] += r["severity"]
        out = []
        for cur in sectors.values():
            cur["avg_severity"] = round(cur["avg_severity"] / cur["events"], 1)
            cur["status"] = ("critical" if cur["max_impact"] >= 8.5 else "elevated" if cur["max_impact"] >= 7
                             else "watch" if cur["max_impact"] >= 5 else "calm")
            out.append(cur)
        return {"window_hours": hours, "sectors": sorted(out, key=lambda x: -x["max_impact"]),
                "top_events": self.query_events(hours=hours, sort="impact", limit=20)}

    def record_run(self, source, status, fetched=0, stored=0, error="", started=None):
        self.conn.execute(
            "INSERT INTO ingestion_runs (source,started_at,finished_at,status,fetched,stored,error) VALUES (?,?,?,?,?,?,?)",
            (source, started or now_iso(), now_iso(), status, fetched, stored, error[:500]))
        self.conn.commit()

    def data_health(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"]
        demo = self.conn.execute("SELECT COUNT(*) c FROM events WHERE is_demo=1").fetchone()["c"]
        runs = [dict(r) for r in self.conn.execute(
            "SELECT * FROM ingestion_runs ORDER BY id DESC LIMIT 20").fetchall()]
        last_ok = {}
        for r in self.conn.execute(
                "SELECT source, MAX(finished_at) t FROM ingestion_runs WHERE status='ok' GROUP BY source"):
            last_ok[r["source"]] = r["t"]
        return {"events_total": total, "demo_events": demo, "last_success_by_source": last_ok,
                "recent_runs": runs, "generated_at": now_iso()}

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
            text = f"{e['title']} {e['summary']}".lower()
            return (not d["keywords"] or any(k.lower() in text for k in d["keywords"])) and \
                   (not d["categories"] or e["category"] in d["categories"]) and \
                   (not d["countries"] or any(c.lower() in e["country"].lower() for c in d["countries"]))
        d["matching_events"] = [e for e in evs if match(e)][:20]
        return d

    def list_watchlists(self) -> list[dict]:
        return [self.get_watchlist(r["id"]) for r in
                self.conn.execute("SELECT id FROM watchlists ORDER BY id DESC").fetchall()]

    def delete_watchlist(self, wid: int) -> bool:
        cur = self.conn.execute("DELETE FROM watchlists WHERE id=?", (wid,))
        self.conn.commit(); return cur.rowcount > 0

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        d["sources"] = json.loads(d.pop("sources_json"))
        d["affected_sectors"] = json.loads(d.pop("sectors_json"))
        d["timeline"] = json.loads(d.pop("timeline_json"))
        d.pop("cluster_key", None)
        d["is_demo"] = bool(d["is_demo"])
        return d
