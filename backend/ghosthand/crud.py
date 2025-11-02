"""Persistence layer helpers."""
from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from . import models


def create_recipe(session: Session, *, name: str, version: str, json: str) -> models.Recipe:
    recipe = models.Recipe(name=name, version=version, json=json)
    session.add(recipe)
    session.flush()  # assign id
    recipe.created_at = datetime.utcnow()
    recipe.updated_at = recipe.created_at
    return recipe


def update_recipe(session: Session, recipe: models.Recipe, **fields) -> models.Recipe:
    for key, value in fields.items():
        if value is not None and hasattr(recipe, key):
            setattr(recipe, key, value)
    recipe.updated_at = datetime.utcnow()
    session.add(recipe)
    return recipe


def delete_recipe(session: Session, recipe: models.Recipe) -> None:
    session.delete(recipe)


def get_recipe_by_id(session: Session, recipe_id: int) -> Optional[models.Recipe]:
    return session.query(models.Recipe).filter(models.Recipe.id == recipe_id).first()


def get_recipe_by_name(session: Session, name: str) -> Optional[models.Recipe]:
    return session.query(models.Recipe).filter(models.Recipe.name == name).first()


def list_recipes(session: Session) -> List[models.Recipe]:
    return session.query(models.Recipe).order_by(models.Recipe.name).all()


def add_anchor(session: Session, recipe: models.Recipe, *, step_id: str, kind: str, data_blob, quality_score: int) -> models.Anchor:
    anchor = models.Anchor(
        recipe=recipe,
        step_id=step_id,
        kind=kind,
        data_blob=data_blob,
        quality_score=quality_score,
    )
    session.add(anchor)
    session.flush()
    return anchor


def list_anchors(session: Session, recipe: models.Recipe) -> List[models.Anchor]:
    return (
        session.query(models.Anchor)
        .filter(models.Anchor.recipe_id == recipe.id)
        .order_by(models.Anchor.step_id, models.Anchor.kind)
        .all()
    )


def add_parameter(session: Session, recipe: models.Recipe, *, key: str, default_value: Optional[str]) -> models.Parameter:
    param = models.Parameter(recipe=recipe, key=key, default_value=default_value)
    session.add(param)
    session.flush()
    return param


def list_parameters(session: Session, recipe: models.Recipe) -> List[models.Parameter]:
    return session.query(models.Parameter).filter(models.Parameter.recipe_id == recipe.id).all()


def create_run(
    session: Session,
    recipe: models.Recipe,
    *,
    mode: str,
    status: str,
    duration_ms: int,
    steps_ok: int,
    steps_fail: int,
    log_path: Optional[str],
) -> models.Run:
    run = models.Run(
        recipe=recipe,
        mode=mode,
        status=status,
        duration_ms=duration_ms,
        steps_ok=steps_ok,
        steps_fail=steps_fail,
        log_path=log_path,
    )
    session.add(run)
    session.flush()
    return run


def list_runs(session: Session, recipe: models.Recipe) -> List[models.Run]:
    return (
        session.query(models.Run)
        .filter(models.Run.recipe_id == recipe.id)
        .order_by(models.Run.started_at.desc())
        .all()
    )


def add_locale_pack(session: Session, *, lang: str, synonyms_json) -> models.LocalePack:
    pack = models.LocalePack(lang=lang, synonyms_json=synonyms_json)
    session.add(pack)
    session.flush()
    return pack


def list_locale_packs(session: Session) -> List[models.LocalePack]:
    return session.query(models.LocalePack).order_by(models.LocalePack.lang).all()


def add_deny_mask(session: Session, recipe: models.Recipe, *, name: str, config_json) -> models.DenyMask:
    mask = models.DenyMask(recipe=recipe, name=name, config_json=config_json)
    session.add(mask)
    session.flush()
    return mask


def list_deny_masks(session: Session, recipe: models.Recipe) -> List[models.DenyMask]:
    return session.query(models.DenyMask).filter(models.DenyMask.recipe_id == recipe.id).all()


__all__ = [
    "add_anchor",
    "add_deny_mask",
    "add_locale_pack",
    "add_parameter",
    "create_recipe",
    "create_run",
    "delete_recipe",
    "get_recipe_by_id",
    "get_recipe_by_name",
    "list_anchors",
    "list_deny_masks",
    "list_locale_packs",
    "list_parameters",
    "list_runs",
    "list_recipes",
    "update_recipe",
]
