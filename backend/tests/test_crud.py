import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

try:
    from ghosthand import crud
    from ghosthand.database import Base, get_engine, get_session_factory
except ModuleNotFoundError as exc:  # pragma: no cover - optional dependency
    pytest.skip(str(exc), allow_module_level=True)

from ghosthand import crud
from ghosthand.database import Base, get_engine, get_session_factory


def setup_function(function):
    engine = get_engine()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def test_create_and_list_recipe():
    SessionLocal = get_session_factory()
    with SessionLocal() as session:
        recipe = crud.create_recipe(session, name="Demo", version="1.0.0", json="{}")
        session.commit()
    with SessionLocal() as session:
        recipes = crud.list_recipes(session)
        assert len(recipes) == 1
        assert recipes[0].name == "Demo"