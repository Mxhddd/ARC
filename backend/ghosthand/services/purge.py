"""Utilities for wiping all persisted GhostHand data."""
from __future__ import annotations

import shutil
from pathlib import Path

from ..config import CACHE_DIR, DATA_DIR, DB_PATH, LOG_DIR, RECIPES_DIR


def purge_all_data() -> None:
    for directory in (RECIPES_DIR, LOG_DIR, CACHE_DIR):
        path = Path(directory)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
    db_path = Path(DB_PATH)
    if db_path.exists():
        db_path.unlink()
    Path(DATA_DIR).mkdir(parents=True, exist_ok=True)


__all__ = ["purge_all_data"]
