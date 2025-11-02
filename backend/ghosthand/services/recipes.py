"""Recipe management helpers for search, duplication, and import/export."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .. import crud
from ..config import RECIPES_DIR


@dataclass
class RecipeSearchResult:
    id: int
    name: str
    version: str
    score: float


class RecipeManager:
    """High-level utilities for managing recipe drafts and records."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or RECIPES_DIR).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    # Drafts -----------------------------------------------------------------
    def list_drafts(self) -> List[Path]:
        return sorted(self.base_dir.glob("*.ghosthand.json"))

    def load_draft(self, path: Path) -> dict:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def save_draft(self, draft_json: dict, *, filename: str | None = None) -> Path:
        name = filename or draft_json.get("name", "recipe").lower().replace(" ", "-")
        path = (self.base_dir / f"{name}.ghosthand.json").resolve()
        with path.open("w", encoding="utf-8") as handle:
            json.dump(draft_json, handle, indent=2)
        return path

    # Database operations -----------------------------------------------------
    def search(self, db, query: str, *, limit: int = 20) -> List[RecipeSearchResult]:
        terms = query.lower().split()
        results: List[RecipeSearchResult] = []
        for recipe in crud.list_recipes(db):
            haystack = f"{recipe.name.lower()} {recipe.version.lower()}"
            hits = sum(1 for term in terms if term in haystack)
            if hits == 0:
                continue
            score = hits / max(len(terms), 1)
            results.append(RecipeSearchResult(id=recipe.id, name=recipe.name, version=recipe.version, score=score))
        return sorted(results, key=lambda item: item.score, reverse=True)[:limit]

    def duplicate(self, db, recipe_id: int, *, name: str) -> Recipe:
        recipe = crud.get_recipe_by_id(db, recipe_id)
        if not recipe:
            raise ValueError("recipe not found")
        clone = crud.create_recipe(db, name=name, version=recipe.version, json=recipe.json)
        for anchor in recipe.anchors:
            crud.add_anchor(
                db,
                clone,
                step_id=anchor.step_id,
                kind=anchor.kind,
                data_blob=anchor.data_blob,
                quality_score=anchor.quality_score,
            )
        for param in recipe.params:
            crud.add_parameter(db, clone, key=param.key, default_value=param.default_value)
        db.commit()
        db.refresh(clone)
        return clone

    def export_recipe(self, db, recipe_id: int) -> dict:
        recipe = crud.get_recipe_by_id(db, recipe_id)
        if not recipe:
            raise ValueError("recipe not found")
        return {
            "name": recipe.name,
            "version": recipe.version,
            "json": recipe.json,
            "anchors": [
                {
                    "step_id": anchor.step_id,
                    "kind": anchor.kind,
                    "data_blob": anchor.data_blob,
                    "quality_score": anchor.quality_score,
                }
                for anchor in recipe.anchors
            ],
            "params": [{"key": param.key, "default_value": param.default_value} for param in recipe.params],
        }

    def import_recipe(self, db, payload: dict) -> Recipe:
        name = payload.get("name")
        version = payload.get("version", "1.0")
        json_payload = payload.get("json", {})
        anchors = payload.get("anchors", [])
        params = payload.get("params", [])
        recipe = crud.create_recipe(db, name=name, version=version, json=json_payload)
        for anchor in anchors:
            crud.add_anchor(
                db,
                recipe,
                step_id=anchor.get("step_id"),
                kind=anchor.get("kind"),
                data_blob=anchor.get("data_blob"),
                quality_score=anchor.get("quality_score", 0.0),
            )
        for param in params:
            crud.add_parameter(db, recipe, key=param.get("key"), default_value=param.get("default_value"))
        db.commit()
        db.refresh(recipe)
        return recipe


__all__ = ["RecipeManager", "RecipeSearchResult"]

