"""Database helpers and session management."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from .config import CACHE_DIR, DATA_DIR, DB_PATH, LOG_DIR, MODELS_DIR, OCR_DATA_DIR, RECIPES_DIR

Base = declarative_base()

_engine = None
_SessionLocal = None


def _ensure_directories() -> None:
    for directory in (DATA_DIR, RECIPES_DIR, LOG_DIR, CACHE_DIR, OCR_DATA_DIR, MODELS_DIR):
        Path(directory).mkdir(parents=True, exist_ok=True)


def get_engine():
    global _engine
    if _engine is None:
        _ensure_directories()
        _engine = create_engine(f"sqlite:///{DB_PATH}", echo=False, future=True)
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), class_=Session, expire_on_commit=False)
    return _SessionLocal


def init_db() -> None:
    """Create database tables if they do not yet exist."""

    import ghosthand.models  # noqa: F401  # ensure models are registered

    Base.metadata.create_all(bind=get_engine())


@contextmanager
def session_scope() -> Iterator[Session]:
    """Provide a transactional scope around a series of operations."""

    SessionLocal = get_session_factory()
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:  # pragma: no cover - re-raise after rollback
        session.rollback()
        raise
    finally:
        session.close()


__all__ = ["Base", "get_engine", "get_session_factory", "init_db", "session_scope"]
