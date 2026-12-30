from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]

@dataclass(frozen=True)
class Settings:
    db_path: Path = Path(os.getenv("CATALYST_DB", BASE / "data" / "catalyst.db"))
    parquet_dir: Path = Path(os.getenv("CATALYST_PARQUET_DIR", BASE / "data" / "parquet"))
    ingest_token: str = os.getenv("CATALYST_INGEST_TOKEN", "")
    cors_origins: tuple[str, ...] = tuple(
        o.strip() for o in os.getenv("CATALYST_CORS_ORIGINS", "*").split(",") if o.strip()
    )
    http_timeout: float = float(os.getenv("CATALYST_HTTP_TIMEOUT", "20"))
    seed_on_empty: bool = os.getenv("CATALYST_SEED_ON_EMPTY", "1") == "1"

settings = Settings()
