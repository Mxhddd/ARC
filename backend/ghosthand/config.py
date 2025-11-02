"""Configuration helpers for the GhostHand local service."""
from __future__ import annotations

import os
import base64
from pathlib import Path
from typing import Final, Optional

APP_NAME: Final = "GhostHand"
DATA_DIR_ENV: Final = "GHOSTHAND_DATA_DIR"
ENCRYPTION_KEY_ENV: Final = "GHOSTHAND_ENCRYPTION_KEY"
SEMANTIC_MODEL_ENV: Final = "GHOSTHAND_SEMANTIC_MODEL"


def _default_data_dir() -> Path:
    """Return the default directory for storing application data.

    The specification states that all data must live under
    ``%LOCALAPPDATA%\\GhostHand`` on Windows.  For cross-platform
    development and testing we derive a similar path using the
    ``LOCALAPPDATA`` environment variable when available and otherwise
    fall back to ``~/.local/share``.  Users can override the location by
    setting :data:`GHOSTHAND_DATA_DIR`.
    """

    override = os.getenv(DATA_DIR_ENV)
    if override:
        return Path(override).expanduser().resolve()

    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data)
    else:
        base = Path.home() / ".local" / "share"
    return (base / APP_NAME).resolve()


DATA_DIR: Final = _default_data_dir()
DB_PATH: Final = DATA_DIR / "ghosthand.db"
RECIPES_DIR: Final = DATA_DIR / "recipes"
LOG_DIR: Final = DATA_DIR / "logs"
CACHE_DIR: Final = DATA_DIR / "cache"
OCR_DATA_DIR: Final = CACHE_DIR / "ocr"
MODELS_DIR: Final = CACHE_DIR / "models"
SETTINGS_PATH: Final = DATA_DIR / "settings.json"


def _load_encryption_key() -> Optional[bytes]:
    """Decode the optional AES-GCM key from the environment."""

    key_b64 = os.getenv(ENCRYPTION_KEY_ENV)
    if not key_b64:
        return None
    data = base64.urlsafe_b64decode(key_b64)
    if len(data) not in (16, 24, 32):
        raise RuntimeError(
            "Invalid encryption key size. Provide a base64 encoded 128/192/256-bit key via "
            f"{ENCRYPTION_KEY_ENV}."
        )
    return data


ENCRYPTION_KEY: Final = _load_encryption_key()


def semantic_model_path() -> Optional[Path]:
    """Return the optional semantic model path if configured."""

    candidate = os.getenv(SEMANTIC_MODEL_ENV)
    if candidate:
        path = Path(candidate).expanduser()
        if path.exists():
            return path
    default = MODELS_DIR / "mobileclip.onnx"
    return default if default.exists() else None

__all__ = [
    "APP_NAME",
    "CACHE_DIR",
    "DATA_DIR",
    "DB_PATH",
    "ENCRYPTION_KEY",
    "ENCRYPTION_KEY_ENV",
    "LOG_DIR",
    "OCR_DATA_DIR",
    "RECIPES_DIR",
    "MODELS_DIR",
    "SEMANTIC_MODEL_ENV",
    "SETTINGS_PATH",
    "semantic_model_path",
]
