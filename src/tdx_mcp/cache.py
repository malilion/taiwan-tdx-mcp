"""Static cache for stations and other rarely changing data."""

import json
import os
import time
from pathlib import Path
from typing import Any, Optional

CACHE_DIR = Path(__file__).parent.parent.parent / "cache"
CACHE_DIR.mkdir(exist_ok=True)
STATION_TTL = 30 * 24 * 3600  # 30 days


def _cache_path(name: str) -> Path:
    return CACHE_DIR / f"{name}.json"


def load_cache(name: str) -> Optional[Any]:
    path = _cache_path(name)
    if not path.exists():
        return None
    try:
        stat = path.stat()
        if time.time() - stat.st_mtime > STATION_TTL:
            return None
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def save_cache(name: str, data: Any) -> None:
    path = _cache_path(name)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def normalize_name(name: str) -> str:
    """Normalize station name: 台->臺, strip spaces and common suffixes."""
    if not name:
        return ""
    s = name.strip().replace("台", "臺").replace(" ", "")
    for suf in ["車站", "站", "高鐵站", "台鐵站"]:
        if s.endswith(suf):
            s = s[: -len(suf)]
    return s
