"""SQLAlchemy models for the GhostHand data store."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from .database import Base


class Recipe(Base):
    __tablename__ = "recipes"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, unique=True)
    version = Column(String(32), nullable=False, default="1.0.0")
    _json = Column("json", Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    anchors = relationship("Anchor", back_populates="recipe", cascade="all, delete-orphan")
    runs = relationship("Run", back_populates="recipe", cascade="all, delete-orphan")
    params = relationship("Parameter", back_populates="recipe", cascade="all, delete-orphan")

    @property
    def json(self) -> str:
        from .security import security_manager

        return security_manager.decrypt(self._json)

    @json.setter
    def json(self, value: str) -> None:
        from .security import security_manager

        self._json = security_manager.encrypt(value)


class Anchor(Base):
    __tablename__ = "anchors"

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id"), nullable=False)
    step_id = Column(String(64), nullable=False)
    kind = Column(String(16), nullable=False)
    data_blob = Column(JSON, nullable=False)
    quality_score = Column(Integer, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    recipe = relationship("Recipe", back_populates="anchors")


class Run(Base):
    __tablename__ = "runs"

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id"), nullable=False)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    mode = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False)
    duration_ms = Column(Integer, nullable=False, default=0)
    steps_ok = Column(Integer, nullable=False, default=0)
    steps_fail = Column(Integer, nullable=False, default=0)
    log_path = Column(String(255), nullable=True)

    recipe = relationship("Recipe", back_populates="runs")


class Parameter(Base):
    __tablename__ = "params"

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id"), nullable=False)
    key = Column(String(255), nullable=False)
    _default_value = Column("default_value", String(255), nullable=True)

    recipe = relationship("Recipe", back_populates="params")

    @property
    def default_value(self) -> str | None:
        from .security import security_manager

        if self._default_value is None:
            return None
        return security_manager.decrypt(self._default_value)

    @default_value.setter
    def default_value(self, value: str | None) -> None:
        from .security import security_manager

        if value is None:
            self._default_value = None
        else:
            self._default_value = security_manager.encrypt(value)


class LocalePack(Base):
    __tablename__ = "locales"

    id = Column(Integer, primary_key=True, index=True)
    lang = Column(String(16), nullable=False, unique=True)
    synonyms_json = Column(JSON, nullable=False)


class DenyMask(Base):
    __tablename__ = "deny_masks"

    id = Column(Integer, primary_key=True, index=True)
    recipe_id = Column(Integer, ForeignKey("recipes.id"), nullable=False)
    name = Column(String(255), nullable=False)
    config_json = Column(JSON, nullable=False)

    recipe = relationship("Recipe", backref="deny_masks")


__all__ = [
    "Anchor",
    "DenyMask",
    "LocalePack",
    "Parameter",
    "Recipe",
    "Run",
]
