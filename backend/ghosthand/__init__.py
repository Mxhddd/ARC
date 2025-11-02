"""GhostHand local automation service package."""
from __future__ import annotations

from importlib import import_module

__all__ = [
    "crud",
    "database",
    "models",
    "schemas",
]


def __getattr__(name: str):  # pragma: no cover - thin import shim
    if name in __all__:
        return import_module(f"ghosthand.{name}")
    raise AttributeError(name)
