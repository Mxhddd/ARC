"""Local settings store handling update toggles and preferences."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..config import SETTINGS_PATH


@dataclass
class Settings:
    auto_update_enabled: bool = False


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = (path or SETTINGS_PATH).resolve()
        if not self.path.parent.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        with self.path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return Settings(auto_update_enabled=bool(payload.get("auto_update_enabled", False)))

    def save(self, settings: Settings) -> Settings:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("w", encoding="utf-8") as handle:
            json.dump({"auto_update_enabled": settings.auto_update_enabled}, handle, indent=2)
        return settings


__all__ = ["Settings", "SettingsStore"]

