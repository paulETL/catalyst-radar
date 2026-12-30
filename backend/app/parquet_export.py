"""Export curated events to partitioned Parquet via DuckDB.
Local dir today; same layout syncs to Cloudflare R2 (S3-compatible) later.
Partitioned by event_date/category for cheap analytical scans.
No DuckDB extensions are downloaded — rows move via stdlib sqlite3,
which keeps this reliable on a lean/offline-ish server.
"""
from __future__ import annotations
import sqlite3
from pathlib import Path
import duckdb
from .config import settings

def export_parquet(db_path: Path | None = None, out_dir: Path | None = None) -> dict:
    db_path = Path(db_path or settings.db_path)
    out_dir = Path(out_dir or settings.parquet_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    src = sqlite3.connect(db_path)
    src.row_factory = sqlite3.Row
    cols = [r[1] for r in src.execute("PRAGMA table_info(events)")]
    rows = [dict(r) for r in src.execute("SELECT * FROM events")]
    src.close()
    for r in rows:
        r["event_date"] = (r.get("occurred_at") or "")[:10]
    all_cols = cols + ["event_date"]

    con = duckdb.connect()
    con.execute("CREATE TABLE events (" + ", ".join(f'"{c}" VARCHAR' for c in all_cols) + ")")
    if rows:
        placeholders = ", ".join("?" * len(all_cols))
        con.executemany(
            f"INSERT INTO events VALUES ({placeholders})",
            [[None if r.get(c) is None else str(r.get(c)) for c in all_cols] for r in rows],
        )
    con.execute(f"""
        COPY (SELECT * FROM events)
        TO '{out_dir}' (FORMAT PARQUET, PARTITION_BY (event_date, category),
                        OVERWRITE_OR_IGNORE, FILENAME_PATTERN 'events_{{i}}')
    """)
    con.close()
    files = list(out_dir.rglob("*.parquet"))
    return {"rows": len(rows), "files": len(files),
            "bytes": sum(f.stat().st_size for f in files), "out_dir": str(out_dir)}

def main() -> None:
    print(export_parquet())

if __name__ == "__main__":
    main()
